import { defineStore } from 'pinia'

const MAX_LOGS = 400
const MAX_EVENTS = 300
const MAX_GAP = 3000

// WebSocket 实例不放进 store（避免被 Vue 做成响应式代理）
let socket = null
let retryTimer = null

export const useEventsStore = defineStore('events', {
  state: () => ({
    connected: false,
    logs: [],
    events: [],
    attempts: 0,
  }),
  actions: {
    connect() {
      if (socket) return
      const proto = location.protocol === 'https:' ? 'wss' : 'ws'
      socket = new WebSocket(`${proto}://${location.host}/ws`)
      socket.onopen = () => {
        this.connected = true
        this.attempts = 0
      }
      socket.onmessage = (evt) => {
        try {
          this.ingest(JSON.parse(evt.data))
        } catch (e) {
          /* 单条坏报文忽略 */
        }
      }
      socket.onerror = () => {
        try {
          socket.close()
        } catch (e) {
          /* ignore */
        }
      }
      socket.onclose = () => {
        this.connected = false
        socket = null
        this.attempts += 1
        if (retryTimer) return
        retryTimer = setTimeout(() => {
          retryTimer = null
          this.connect()
        }, Math.min(1000 * this.attempts, MAX_GAP))
      }
    },
    ingest(msg) {
      if (!msg || !msg.type) return
      if (msg.type === 'snapshot') {
        this.logs = (msg.logs || []).slice(-MAX_LOGS)
        this.events = (msg.events || []).slice(-MAX_EVENTS)
        return
      }
      if (msg.type !== 'events') return
      for (const ev of msg.items || []) {
        if (ev.topic === 'log') {
          this.logs.push(ev)
          if (this.logs.length > MAX_LOGS) this.logs.splice(0, this.logs.length - MAX_LOGS)
        } else {
          this.events.push(ev)
          if (this.events.length > MAX_EVENTS) this.events.splice(0, this.events.length - MAX_EVENTS)
        }
      }
    },
    ping() {
      if (socket && socket.readyState === 1) socket.send(JSON.stringify({ type: 'ping' }))
    },
  },
})
