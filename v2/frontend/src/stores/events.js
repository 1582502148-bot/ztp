import { defineStore } from 'pinia'

const MAX_LOGS = 400
const MAX_EVENTS = 300
// NETCONF 通知会刷屏，单独给一个更小的环，避免把 tftp 事件挤出去
const MAX_NETCONF = 200
const PING_MS = 10000
const STALE_MS = 30000
const MAX_GAP = 3000

// topic 前缀 → 订阅桶：页面只订阅自己关心的桶，后端按 topics 过滤推送
export const TOPIC_BUCKETS = {
  tftp: ['tftp.*'],
  dhcp: ['dhcp.*'],
  netconf: ['netconf.*'],
  recall: ['recall.*'],
  autorecall: ['autorecall.*'],
  log: ['log'],
}

// 扁平事件流（不含 log）的拼接顺序；按 seq 再排一次，跨桶也保持时间顺序
const EVENT_BUCKETS = ['tftp', 'dhcp', 'recall', 'autorecall', 'netconf', 'other']

// WebSocket 实例与定时器不放进 store（避免被 Vue 做成响应式代理）
let socket = null
let retryTimer = null
let pingTimer = null
let lastSeenAt = 0
let lastPingAt = 0
// bucket -> 引用计数：多个页面同时订阅同一个桶时只退订一次
const subCounts = new Map()

export function bucketOf(topic = '') {
  if (topic === 'log') return 'log'
  const head = String(topic).split('.')[0]
  return Object.prototype.hasOwnProperty.call(TOPIC_BUCKETS, head) ? head : 'other'
}

function pushRing(list, ev, max) {
  list.push(ev)
  if (list.length > max) list.splice(0, list.length - max)
}

export const useEventsStore = defineStore('events', {
  state: () => ({
    connected: false,
    // 非 log 事件按 topic 分桶保存：任一桶刷屏只影响自己
    buckets: { tftp: [], dhcp: [], netconf: [], recall: [], autorecall: [], other: [] },
    logs: [],
    // 每个桶的递增版本号：页面 watch 它做节流刷新，不必全量比较数组
    versions: { tftp: 0, dhcp: 0, netconf: 0, recall: 0, autorecall: 0, other: 0, log: 0 },
    attempts: 0,
    lastSeen: 0,
    rtt: null,
    subscribed: [],
  }),
  getters: {
    // 兼容旧用法：所有非 log 事件的时间顺序扁平数组
    events: (s) => {
      const out = []
      for (const key of EVENT_BUCKETS) out.push(...(s.buckets[key] || []))
      return out.sort((a, b) => (a.seq || 0) - (b.seq || 0))
    },
    bucket: (s) => (name) => (name === 'log' ? s.logs : s.buckets[name] || []),
  },
  actions: {
    connect() {
      if (socket) return
      const proto = location.protocol === 'https:' ? 'wss' : 'ws'
      const ws = new WebSocket(`${proto}://${location.host}/ws`)
      socket = ws
      ws.onopen = () => {
        this.connected = true
        this.attempts = 0
        lastSeenAt = Date.now()
        this.lastSeen = lastSeenAt
        // 断线重连后要把当前页面还在订阅的 topic 重新挂上
        this.syncTopics()
        this.startHeartbeat()
      }
      ws.onmessage = (evt) => {
        lastSeenAt = Date.now()
        this.lastSeen = lastSeenAt
        try {
          this.ingest(JSON.parse(evt.data))
        } catch (e) {
          /* 单条坏报文忽略 */
        }
      }
      ws.onerror = () => {
        try {
          ws.close()
        } catch (e) {
          /* ignore */
        }
      }
      ws.onclose = () => {
        // 已被新连接替换时不再处理，避免旧连接的 onclose 把新 socket 清掉
        if (socket !== ws) return
        socket = null
        this.connected = false
        this.stopHeartbeat()
        this.retryLater()
      }
    },
    retryLater() {
      this.attempts += 1
      if (retryTimer) return
      retryTimer = setTimeout(() => {
        retryTimer = null
        this.connect()
      }, Math.min(1000 * this.attempts, MAX_GAP))
    },
    // 心跳：定期 ping，超时没有任何回包就判定半开并主动断开重连
    startHeartbeat() {
      this.stopHeartbeat()
      pingTimer = setInterval(() => {
        if (!socket || socket.readyState !== 1) return
        if (Date.now() - lastSeenAt > STALE_MS) {
          this.connected = false
          try {
            socket.close()
          } catch (e) {
            socket = null
            this.stopHeartbeat()
            this.retryLater()
          }
          return
        }
        lastPingAt = Date.now()
        try {
          socket.send(JSON.stringify({ type: 'ping' }))
        } catch (e) {
          /* 发送失败交给 onclose / 看门狗 */
        }
      }, PING_MS)
    },
    stopHeartbeat() {
      if (pingTimer) clearInterval(pingTimer)
      pingTimer = null
    },
    ping() {
      lastPingAt = Date.now()
      if (socket && socket.readyState === 1) socket.send(JSON.stringify({ type: 'ping' }))
    },
    // 页面订阅自己的桶，返回退订函数（mount 时调用，unmount 时注销）
    subscribe(buckets) {
      const list = (Array.isArray(buckets) ? buckets : [buckets]).filter((b) => TOPIC_BUCKETS[b])
      let changed = false
      for (const b of list) {
        const n = (subCounts.get(b) || 0) + 1
        subCounts.set(b, n)
        if (n === 1) changed = true
      }
      if (changed) this.syncTopics()
      let active = true
      return () => {
        if (!active) return
        active = false
        let dirty = false
        for (const b of list) {
          const n = (subCounts.get(b) || 0) - 1
          if (n <= 0) {
            subCounts.delete(b)
            dirty = true
          } else {
            subCounts.set(b, n)
          }
        }
        if (dirty) this.syncTopics()
      }
    },
    topicsList() {
      const set = new Set()
      for (const [b, n] of subCounts) {
        if (n <= 0) continue
        for (const pattern of TOPIC_BUCKETS[b] || []) set.add(pattern)
      }
      return [...set]
    },
    // 没有页面订阅时退回「全收」，避免初始阶段丢事件；有订阅则按桶过滤
    syncTopics() {
      this.subscribed = this.topicsList()
      if (!socket || socket.readyState !== 1) return
      try {
        socket.send(JSON.stringify({ type: 'subscribe', topics: this.subscribed }))
      } catch (e) {
        /* 重连后会再同步一次 */
      }
    },
    pushEvent(ev) {
      if (!ev || !ev.topic) return
      if (ev.topic === 'log') {
        pushRing(this.logs, ev, MAX_LOGS)
        this.versions.log += 1
        return
      }
      const name = bucketOf(ev.topic)
      if (!this.buckets[name]) this.buckets[name] = []
      pushRing(this.buckets[name], ev, name === 'netconf' ? MAX_NETCONF : MAX_EVENTS)
      this.versions[name] = (this.versions[name] || 0) + 1
    },
    ingest(msg) {
      if (!msg || !msg.type) return
      if (msg.type === 'snapshot') {
        for (const key of Object.keys(this.buckets)) this.buckets[key] = []
        this.logs = []
        for (const ev of msg.logs || []) this.pushEvent(ev)
        for (const ev of msg.events || []) this.pushEvent(ev)
        return
      }
      if (msg.type === 'pong') {
        if (lastPingAt) this.rtt = Math.max(0, Date.now() - lastPingAt)
        return
      }
      if (msg.type !== 'events') return
      for (const ev of msg.items || []) this.pushEvent(ev)
    },
  },
})
