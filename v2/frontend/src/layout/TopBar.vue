<script setup>
import { computed, onMounted, ref } from 'vue'
import { NDropdown, useMessage } from 'naive-ui'
import Icon from '../components/Icon.vue'
import ServicePill from '../components/ServicePill.vue'
import UpdateDialog from '../components/UpdateDialog.vue'
import ChangelogDialog from '../components/ChangelogDialog.vue'
import GuideDialog from '../components/GuideDialog.vue'
import { useAppStore } from '../stores/app'
import { useEventsStore } from '../stores/events'
import { post } from '../api'

defineProps({
  title: { type: String, default: '' },
  subtitle: { type: String, default: '' },
})

const app = useAppStore()
const events = useEventsStore()
const message = useMessage()
const updateOpen = ref(false)
const logOpen = ref(false)
const guideOpen = ref(false)

// 版本以后端 /api/system/info 为准；未取到时不猜版本号，避免界面显示过期版本
const version = computed(() => `v${app.info?.version || '—'}`)
const tools = computed(() => [
  { label: `当前版本 ${version.value}`, key: 'version', disabled: true },
  { label: '检查更新', key: 'update' },
  { label: '更新日志', key: 'changelog' },
  { label: '新手引导', key: 'guide' },
  { type: 'divider', key: 'd0' },
  { label: app.dark ? '切换浅色主题' : '切换深色主题', key: 'theme' },
  { label: '打开 configuration 目录', key: 'open:config_dir' },
  { label: '打开 version 目录', key: 'open:version_dir' },
  { label: '打开传输日志目录', key: 'open:logs_dir' },
  { type: 'divider', key: 'd1' },
  { label: '重新检测部署预检', key: 'recheck' },
])

// 启动后静默查一次更新：只有「打包运行 + 发现新版」才弹窗，源码模式/网络失败都不打扰
onMounted(() => {
  setTimeout(async () => {
    try {
      const res = await post('/api/system/update/check', {})
      if (res && res.has_update && res.can_apply) updateOpen.value = true
    } catch (e) {
      /* 自动检查失败保持静默，用户仍可从菜单手动检查 */
    }
  }, 8000)
})

async function onSelect(key) {
  if (key === 'theme') {
    app.toggleTheme()
    return
  }
  if (key === 'update') {
    updateOpen.value = true
    return
  }
  if (key === 'changelog') {
    logOpen.value = true
    return
  }
  if (key === 'guide') {
    guideOpen.value = true
    return
  }
  if (key === 'recheck') {
    app.bump()
    message.success('已触发重新检测')
    return
  }
  if (key.startsWith('open:')) {
    try {
      const res = await post('/api/system/open', { kind: key.slice(5) })
      message[res.ok ? 'success' : 'error'](res.message)
    } catch (e) {
      message.error(e.message)
    }
  }
}
</script>

<template>
  <header class="topbar">
    <div style="min-width: 0">
      <div class="page-title">{{ title }}</div>
      <div class="page-sub ellipsis">{{ subtitle }}</div>
    </div>
    <div class="top-right">
      <span class="ws-chip">
        <span class="dot" :class="{ on: events.connected }" />
        {{ events.connected ? '实时' : '重连中' }}
      </span>
      <ServicePill kind="tftp" />
      <ServicePill kind="dhcp" />
      <span class="ver-chip mono" :title="`ZTP 部署工具 ${version}`">{{ version }}</span>
      <button
        class="icon-btn"
        type="button"
        :title="app.dark ? '切换浅色主题' : '切换深色主题'"
        @click="app.toggleTheme()"
      >
        <Icon :name="app.dark ? 'sun' : 'moon'" :size="16" />
      </button>
      <n-dropdown trigger="click" :options="tools" placement="bottom-end" @select="onSelect">
        <button class="icon-btn" type="button" title="工具菜单">
          <Icon name="settings" :size="16" />
        </button>
      </n-dropdown>
    </div>
  </header>
  <UpdateDialog v-model:show="updateOpen" />
  <ChangelogDialog v-model:show="logOpen" />
  <GuideDialog v-model:show="guideOpen" />
</template>
