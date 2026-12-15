<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { NAlert, NButton, NModal, NProgress, NSpin, NTag, useDialog, useMessage } from 'naive-ui'
import { get, native, post } from '../api'

const props = defineProps({ show: { type: Boolean, default: false } })
const emit = defineEmits(['update:show'])
const dialog = useDialog()
const message = useMessage()

const visible = computed({
  get: () => props.show,
  set: (value) => emit('update:show', value),
})
const state = ref({
  phase: 'idle', current_version: '', can_apply: false, has_update: false,
  release: null, progress: { done: 0, total: 0, percent: 0 }, error: '', message: '',
})
const busy = ref(false)
let timer = null

const release = computed(() => state.value.release || {})
const progress = computed(() => state.value.progress || { done: 0, total: 0, percent: 0 })
const publishedAt = computed(() => (release.value.published_at || '').slice(0, 10))
const progressText = computed(() => {
  const done = (progress.value.done || 0) / 1048576
  const total = (progress.value.total || 0) / 1048576
  return total ? `${done.toFixed(1)} / ${total.toFixed(1)} MB` : `${done.toFixed(1)} MB`
})

function localError(error) {
  state.value = { ...state.value, ok: false, phase: 'error', error: error.message, message: '更新请求失败' }
}

function scheduleRefresh() {
  if (timer || !props.show) return
  timer = setTimeout(() => {
    timer = null
    refresh()
  }, 700)
}

async function refresh() {
  try {
    state.value = await get('/api/system/update/status')
    if (state.value.phase === 'downloading') scheduleRefresh()
  } catch (e) {
    localError(e)
  }
}

async function check() {
  if (busy.value) return
  busy.value = true
  try {
    state.value = await post('/api/system/update/check', {})
  } catch (e) {
    localError(e)
  } finally {
    busy.value = false
  }
}

async function download() {
  if (busy.value) return
  busy.value = true
  try {
    state.value = await post('/api/system/update/download', {})
    if (state.value.phase === 'downloading') scheduleRefresh()
  } catch (e) {
    localError(e)
  } finally {
    busy.value = false
  }
}

async function applyUpdate() {
  busy.value = true
  try {
    const data = await post('/api/system/update/apply', {})
    state.value = data
    if (!data.ok) return false
    message.success(data.message)
    const bridge = native()
    if (bridge && typeof bridge.quit === 'function') {
      setTimeout(() => bridge.quit(), 600)
    }
    return true
  } catch (e) {
    localError(e)
    return false
  } finally {
    busy.value = false
  }
}

function confirmApply() {
  dialog.warning({
    title: '应用更新并重启',
    content: `将更新到 v${release.value.version}。TFTP / DHCP 会先停止，程序关闭后替换目录并自动重启，设备与配置数据保留。`,
    positiveText: '应用并重启',
    negativeText: '取消',
    onPositiveClick: () => applyUpdate(),
  })
}

watch(() => props.show, (show) => {
  if (show) {
    if (state.value.phase === 'idle') check()
    else refresh()
  } else if (timer) {
    clearTimeout(timer)
    timer = null
  }
})
onBeforeUnmount(() => {
  if (timer) clearTimeout(timer)
})
</script>

<template>
  <n-modal v-model:show="visible" preset="card" title="检查更新" style="width: 560px; max-width: 92vw">
    <div class="update-body">
      <div class="version-line">
        <span class="muted">当前版本</span>
        <n-tag size="small">v{{ state.current_version || '—' }}</n-tag>
        <template v-if="state.has_update">
          <span class="faint">→</span>
          <n-tag size="small" type="success">v{{ release.version }}</n-tag>
        </template>
        <a v-if="release.url" class="release-link" :href="release.url" target="_blank" rel="noreferrer">
          Release 页面
        </a>
      </div>

      <div v-if="state.phase === 'checking'" class="checking">
        <n-spin size="small" />
        <span>正在查询更新源（GitHub → Gitee）…</span>
      </div>
      <n-alert v-else-if="state.phase === 'latest'" type="success" :show-icon="false">
        当前已是最新版本。
      </n-alert>
      <n-alert v-if="state.error" type="error" :show-icon="false" class="update-alert">
        {{ state.error }}
      </n-alert>

      <template v-if="state.has_update && release.version">
        <div class="release-head">
          <div>
            <div class="release-name">{{ release.name || `v${release.version}` }}</div>
            <div v-if="publishedAt" class="faint small">
              发布于 {{ publishedAt }}<span v-if="release.source"> · 来源 {{ release.source }}</span>
            </div>
          </div>
          <span v-if="release.asset_name" class="faint small mono">{{ release.asset_name }}</span>        </div>
        <pre v-if="release.notes" class="release-notes">{{ release.notes }}</pre>

        <n-alert v-if="!state.can_apply" type="info" :show-icon="false" class="update-alert">
          源码运行模式只允许检查更新。请打开 Release 页面下载目录包，解压后替换程序目录。
        </n-alert>
        <n-alert v-else-if="!release.asset_url" type="warning" :show-icon="false" class="update-alert">
          此版本没有 v2 目录 zip 资产，无法自动更新。
        </n-alert>

        <div v-if="state.phase === 'downloading'" class="download-progress">
          <div class="row">
            <span>正在下载更新包</span>
            <span class="faint small mono">{{ progressText }}</span>
          </div>
          <n-progress type="line" :percentage="progress.percent" :show-indicator="true" processing />
        </div>
        <n-alert v-if="state.phase === 'ready'" type="success" :show-icon="false" class="update-alert">
          更新包已下载并通过校验。应用后会自动关闭、替换目录并重启。
        </n-alert>
        <n-alert v-if="state.phase === 'applying'" type="success" :show-icon="false" class="update-alert">
          更新脚本已启动。程序关闭后将完成替换并自动重启。
        </n-alert>
      </template>
    </div>

    <template #footer>
      <div class="update-footer">
        <n-button @click="visible = false">关闭</n-button>
        <div class="grow" />
        <n-button
          v-if="['idle', 'latest', 'available', 'error'].includes(state.phase)"
          :loading="busy"
          @click="check"
        >
          重新检查
        </n-button>
        <n-button
          v-if="state.has_update && state.can_apply && release.asset_url && ['available', 'error'].includes(state.phase)"
          type="primary"
          :loading="busy"
          @click="download"
        >
          下载更新
        </n-button>
        <n-button v-if="state.phase === 'ready'" type="primary" :loading="busy" @click="confirmApply">
          应用并重启
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<style scoped>
.update-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.version-line,
.row,
.update-footer,
.release-head {
  display: flex;
  align-items: center;
  gap: 10px;
}
.release-link {
  margin-left: auto;
  color: var(--primary, #4d8dff);
  font-size: 13px;
  text-decoration: none;
}
.checking {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  min-height: 88px;
  color: var(--muted);
}
.release-head {
  justify-content: space-between;
  align-items: flex-start;
}
.release-name {
  font-size: 16px;
  font-weight: 600;
}
.release-notes {
  max-height: 220px;
  margin: 0;
  padding: 12px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-word;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--panel-soft, rgba(127, 127, 127, 0.06));
  color: var(--text);
  font: 12px/1.6 inherit;
}
.update-alert {
  margin-top: 2px;
}
.download-progress {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.update-footer {
  width: 100%;
}
.grow {
  flex: 1;
}
</style>
