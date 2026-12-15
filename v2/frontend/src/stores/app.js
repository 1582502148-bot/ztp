import { defineStore } from 'pinia'
import { get, native, post } from '../api'

const THEME_KEY = 'ztp.v2.theme'
const SIDEBAR_KEY = 'ztp.v2.sidebar'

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
    tick: 0,
    lastError: '',
    // 页面注册的「离开前确认」回调（如设备表有未保存修改时）：返回 false 表示取消跳转
    leaveGuard: null,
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
      window.addEventListener('hashchange', () => {
        this.route = hashPath()
      })
    },
    setLeaveGuard(fn) {
      this.leaveGuard = typeof fn === 'function' ? fn : null
    },
    clearLeaveGuard() {
      this.leaveGuard = null
    },
    async go(path) {
      if (!path || path === this.route) return false
      if (this.leaveGuard && (await this.leaveGuard(path)) === false) return false
      this.route = path
      location.hash = '#' + path
      return true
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
    async refreshServices() {
      this.services = await get('/api/services')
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
