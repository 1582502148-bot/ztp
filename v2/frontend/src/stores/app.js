import { defineStore } from 'pinia'
import { get, native, post } from '../api'

const THEME_KEY = 'ztp.v2.theme'
const SIDEBAR_KEY = 'ztp.v2.sidebar'

// 「离开前确认」注册表：不放进 state（函数不需要响应式），支持多页各注册一条
const guards = []
let guardSeq = 0
// 导航互斥：确认框未关闭时忽略新的跳转，避免叠出多个确认框 / URL 与界面错位
let navBusy = false
// go() 自己写 hash 时会触发一次 hashchange，用它吞掉，避免重复确认
let suppressHash = false

function hashPath() {
  return (location.hash || '').replace(/^#/, '') || '/'
}

// 以 index.html 首帧前写好的 data-theme 为准，避免状态与 DOM 不一致（默认浅色）
function initialTheme() {
  const fromDom = document.documentElement.dataset.theme
  if (fromDom === 'light' || fromDom === 'dark') return fromDom
  return localStorage.getItem(THEME_KEY) === 'dark' ? 'dark' : 'light'
}

export const useAppStore = defineStore('app', {
  state: () => ({
    theme: initialTheme(),
    collapsed: localStorage.getItem(SIDEBAR_KEY) === '1',
    route: '/',
    overview: null,
    info: null,
    services: { tftp: { running: false, port: 69 }, dhcp: { running: false } },
    nics: [],
    nicsAt: 0,
    tick: 0,
    lastError: '',
  }),
  getters: {
    dark: (s) => s.theme === 'dark',
    tftp: (s) => s.services.tftp || {},
    dhcp: (s) => s.services.dhcp || {},
    kpis: (s) => (s.overview && s.overview.kpis) || {
      devices: 0, deployed_today: 0, models: 0, configs: 0, versions: 0,
    },
    statusCounts: (s) => (s.overview && s.overview.status_counts) || {},
  },
  actions: {
    syncNativeTheme() {
      const bridge = native()
      if (!bridge || !bridge.set_theme) return
      Promise.resolve(bridge.set_theme(this.dark)).catch(() => {})
    },
    init() {
      document.documentElement.dataset.theme = this.theme
      this.syncNativeTheme()
      window.addEventListener('pywebviewready', () => this.syncNativeTheme(), { once: true })
      if (!location.hash) location.hash = '#/'
      this.route = hashPath()
      // 浏览器前进/后退、手改地址、外链同样要过「离开前确认」，不能只拦侧栏点击
      window.addEventListener('hashchange', () => {
        if (suppressHash) {
          suppressHash = false
          return
        }
        const path = hashPath()
        if (path === this.route) return
        this.navigate(path, true)
      })
    },
    // 注册离开前确认，返回注销函数；回调返回 false 表示取消跳转
    addLeaveGuard(fn) {
      if (typeof fn !== 'function') return () => {}
      const token = ++guardSeq
      guards.push({ token, fn })
      return () => {
        const i = guards.findIndex((g) => g.token === token)
        if (i >= 0) guards.splice(i, 1)
      }
    },
    async confirmLeave(path) {
      for (const g of [...guards]) {
        if ((await g.fn(path)) === false) return false
      }
      return true
    },
    // fromHash=true 表示路径已经由浏览器写进地址栏，被拦截时要把它拨回去
    async navigate(path, fromHash = false) {
      if (!path || path === this.route) return true
      const revert = () => {
        if (!fromHash) return
        suppressHash = true
        location.hash = '#' + this.route
      }
      if (navBusy) {
        revert()
        return false
      }
      navBusy = true
      try {
        if (!(await this.confirmLeave(path))) {
          revert()
          return false
        }
        this.route = path
        if (!fromHash) {
          suppressHash = true
          location.hash = '#' + path
        }
        return true
      } finally {
        navBusy = false
      }
    },
    async go(path) {
      return this.navigate(path, false)
    },
    bump() {
      this.tick += 1
    },
    toggleTheme() {
      this.theme = this.theme === 'dark' ? 'light' : 'dark'
      localStorage.setItem(THEME_KEY, this.theme)
      document.documentElement.dataset.theme = this.theme
      this.syncNativeTheme()
    },
    toggleSidebar() {
      this.collapsed = !this.collapsed
      localStorage.setItem(SIDEBAR_KEY, this.collapsed ? '1' : '0')
    },
    async refreshOverview() {
      const data = await get('/api/overview')
      this.overview = data
      this.services = data.services || this.services
      return data
    },
    async refreshInfo() {
      try {
        this.info = await get('/api/system/info')
      } catch (e) {
        /* 后端刚起时可能还没就绪，忽略 */
      }
    },
    // 网卡枚举结果在多个页面共用：默认 60s 内复用缓存，force=true 用于「刷新网卡」
    async loadNics(force = false) {
      if (!force && this.nics.length && Date.now() - this.nicsAt < 60000) return this.nics
      const data = await get('/api/system/nic')
      this.nics = data.nics || []
      this.nicsAt = Date.now()
      return this.nics
    },
    async startTftp(port) {
      const r = await post('/api/services/tftp/start', port ? { port } : {})
      await this.refreshOverview()
      return r
    },
    async stopTftp() {
      const r = await post('/api/services/tftp/stop')
      await this.refreshOverview()
      return r
    },
    async startDhcp() {
      const r = await post('/api/services/dhcp/start')
      await this.refreshOverview()
      return r
    },
    async stopDhcp() {
      const r = await post('/api/services/dhcp/stop')
      await this.refreshOverview()
      return r
    },
  },
})
