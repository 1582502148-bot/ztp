<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { NButton, NInput, NSplit, NTag, useMessage } from 'naive-ui'
import Icon from '../components/Icon.vue'
import { get, native } from '../api'
import { useAppStore } from '../stores/app'
import { useEventsStore } from '../stores/events'
import { fmtTime } from '../utils/format'

const STATUS_TABS = ['全部', '待开局', '已拉取配置', '升级中', '已下发配置', '传输失败']
const STATUS_TYPE = { 待开局: 'default', 已拉取配置: 'info', 升级中: 'warning', 已下发配置: 'success', 传输失败: 'error' }
const LOG_LEVELS = ['', 'INFO', 'WARN', 'ERROR']

const app = useAppStore()
const events = useEventsStore()
const message = useMessage()

const devices = ref([])
const connections = ref([])
const active = ref([])
const summary = ref({})
const statusFilter = ref('全部')
const topTab = ref('devices')
const levelFilter = ref('')
const keyword = ref('')
const paused = ref(false)
const frozenLogs = ref([])
const logBox = ref(null)
const deviceTab = ref('devices')
const loading = ref(true)

const counts = computed(() => {
  const acc = { 全部: devices.value.length }
  for (const d of devices.value) acc[d.status] = (acc[d.status] || 0) + 1
  return acc
})
const filteredDevices = computed(() =>
  statusFilter.value === '全部' ? devices.value : devices.value.filter((d) => d.status === statusFilter.value),
)

// 活动传输按 SN 匹配设备：文件名通常就是 <SN>.cfg / <SN>.ipe
const progressMap = computed(() => {
  const map = {}
  for (const t of active.value) {
    const base = String(t.filename || '').split('/').pop().split('\\').pop()
    const sn = base.replace(/^end_/i, '').replace(/\.(cfg|txt|ipe|bin|pat)$/i, '').toUpperCase()
    const pct = t.filesize ? Math.min(100, Math.round((t.sent / t.filesize) * 100)) : 0
    map[sn] = { pct, status: t.status || '传输中', filename: t.filename }
  }
  return map
})
function deviceProgress(d) {
  return progressMap.value[String(d.sn || '').toUpperCase()]
}

const liveLogs = computed(() => events.logs.slice(-400))
const logs = computed(() => {
  const src = paused.value ? frozenLogs.value : liveLogs.value
  return src.filter((ev) => {
    const p = ev.payload || {}
    if (levelFilter.value && p.level !== levelFilter.value) return false
    if (keyword.value && !(p.text || '').toLowerCase().includes(keyword.value.toLowerCase())) return false
    return true
  })
})

async function loadAll() {
  try {
    const data = await get('/api/monitor')
    devices.value = data.devices || []
    connections.value = data.connections || []
    active.value = data.active || []
    summary.value = data.summary || {}
  } catch (e) {
    message.error(`读取监控数据失败：${e.message}`)
  } finally {
    loading.value = false
  }
}

function togglePause() {
  if (!paused.value) {
    frozenLogs.value = [...liveLogs.value]
    paused.value = true
  } else {
    paused.value = false
    frozenLogs.value = []
  }
}

function exportLogs() {
  const text = logs.value
    .map((ev) => {
      const p = ev.payload || {}
      return `${new Date(ev.ts * 1000).toISOString()} [${p.level || 'INFO'}] ${p.text || ''}`
    })
    .join('\n')
  if (!text) {
    message.warning('当前没有可导出的日志')
    return
  }
  const blob = new Blob([text], { type: 'text/plain;charset=utf-8' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `ztp_monitor_${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}.log`
  a.click()
  URL.revokeObjectURL(a.href)
  message.success(`已导出 ${logs.value.length} 行日志`)
}

function popout() {
  const bridge = native()
  if (bridge && bridge.popout) {
    bridge.popout('/monitor', 'ZTP · 下发监控')
    message.success('已弹出独立监控窗口')
  } else {
    window.open(`${location.origin}${location.pathname}#/monitor`, '_blank', 'width=1180,height=800')
    message.info('浏览器模式：已在新标签页打开')
  }
}

function fmtBytes(n) {
  if (!n) return '0 B'
  if (n < 1024) return `${n} B`
  if (n < 1048576) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / 1048576).toFixed(2)} MB`
}

let refreshTimer = null
watch(
  () => events.events.length,
  (n, o) => {
    if (n === o || refreshTimer) return
    refreshTimer = setTimeout(() => {
      refreshTimer = null
      loadAll()
    }, 900)
  },
)
watch(() => app.tick, loadAll)
watch(logs, async () => {
  if (paused.value) return
  await nextTick()
  if (logBox.value) logBox.value.scrollTop = logBox.value.scrollHeight
})

onMounted(loadAll)
onBeforeUnmount(() => {
  if (refreshTimer) clearTimeout(refreshTimer)
})
</script>

<template>
  <div class="page monitor-page">
    <section class="card filter-card">
      <div class="row" style="flex-wrap: wrap">
        <span class="card-title">下发状态</span>
        <button
          v-for="s in STATUS_TABS"
          :key="s"
          class="status-tag"
          :class="[STATUS_TYPE[s] || 'all', { active: statusFilter === s }]"
          type="button"
          @click="statusFilter = s"
        >
          {{ s }} <b>{{ counts[s] || 0 }}</b>
        </button>
        <div class="grow" />
        <span class="ws-chip">
          <span class="dot" :class="{ on: events.connected }" />
          {{ events.connected ? '实时' : '重连中' }}
        </span>
        <n-button size="tiny" secondary @click="popout">
          <Icon name="monitor" :size="13" style="margin-right: 4px" />独立窗口
        </n-button>
      </div>
    </section>

    <n-split direction="vertical" :default-size="0.55" :min="0.2" :max="0.85" class="monitor-split">
      <template #1>
        <section class="card pane">
          <div class="card-head">
            <div class="tabs">
              <button class="tab" :class="{ active: deviceTab === 'devices' }" type="button" @click="deviceTab = 'devices'">
                设备下发状态 {{ filteredDevices.length }}
              </button>
              <button class="tab" :class="{ active: deviceTab === 'connections' }" type="button" @click="deviceTab = 'connections'">
                设备连接记录 {{ connections.length }}
              </button>
            </div>
            <div class="grow" />
            <span v-if="active.length" class="card-sub">{{ active.length }} 个传输进行中</span>
          </div>

          <div v-if="deviceTab === 'devices'" class="table-wrap">
            <div v-if="!filteredDevices.length" class="pf-empty">
              {{ devices.length ? '该状态下没有设备' : '设备表为空——先到「设备」页添加设备' }}
            </div>
            <template v-else>
              <div class="dev-row head">
                <span>设备</span><span>SN</span><span>型号</span><span>状态</span><span>配置文件</span><span>实时进度</span>
              </div>
              <div v-for="d in filteredDevices" :key="d.key" class="dev-row">
                <span class="ellipsis" :title="d.device_name">{{ d.device_name }}</span>
                <span class="mono ellipsis" :title="d.sn">{{ d.sn || '—' }}</span>
                <span class="ellipsis muted">{{ d.model || '—' }}</span>
                <span><n-tag size="tiny" :type="STATUS_TYPE[d.status] || 'default'">{{ d.status }}</n-tag></span>
                <span class="mono ellipsis" :class="{ 'missing-text': d.config_missing }" :title="d.config_file">
                  {{ d.config_file || '未指定' }}
                </span>
                <span class="prog-cell">
                  <template v-if="deviceProgress(d)">
                    <span class="mini-bar"><i :style="{ width: deviceProgress(d).pct + '%' }" /></span>
                    <span class="mono small">{{ deviceProgress(d).pct }}%</span>
                  </template>
                  <span v-else class="faint small">—</span>
                </span>
              </div>
            </template>
          </div>

          <div v-else class="table-wrap">
            <div v-if="!connections.length" class="pf-empty">暂无连接记录</div>
            <template v-else>
              <div class="conn-row head">
                <span>时间</span><span>客户端</span><span>文件</span><span>大小</span><span>状态</span><span>耗时/速率</span>
              </div>
              <div v-for="(c, i) in connections" :key="i" class="conn-row">
                <span class="mono faint">{{ c.timestamp ? c.timestamp.slice(5) : '—' }}</span>
                <span class="mono">{{ c.client || '—' }}</span>
                <span class="mono ellipsis" :title="c.filename">{{ c.filename }}</span>
                <span class="mono">{{ fmtBytes(c.filesize) }}</span>
                <span :class="{ 'missing-text': c.status !== '完成' }">{{ c.status }}</span>
                <span class="mono faint">
                  {{ c.elapsed_sec != null ? c.elapsed_sec + 's' : '—' }}
                  {{ c.speed_bps ? '· ' + Math.round(c.speed_bps / 1024) + ' KB/s' : '' }}
                </span>
              </div>
            </template>
          </div>
        </section>
      </template>

      <template #2>
        <section class="card pane log-pane">
          <div class="card-head">
            <span class="card-title">系统日志</span>
            <div class="tabs">
              <button
                v-for="l in LOG_LEVELS"
                :key="l || 'all'"
                class="tab"
                :class="{ active: levelFilter === l }"
                type="button"
                @click="levelFilter = l"
              >
                {{ l || '全部' }}
              </button>
            </div>
            <n-input v-model:value="keyword" size="tiny" placeholder="搜索日志关键词" style="width: 180px" clearable />
            <n-button size="tiny" :type="paused ? 'warning' : 'default'" secondary @click="togglePause">
              {{ paused ? '继续滚屏' : '暂停滚屏' }}
            </n-button>
            <n-button size="tiny" quaternary @click="exportLogs">导出</n-button>
          </div>
          <div ref="logBox" class="log-box" :class="{ paused }">
            <div v-if="!logs.length" class="pf-empty">没有匹配的日志</div>
            <div v-for="(ev, i) in logs" :key="ev.seq || i" class="log-line">
              <span class="log-time mono">{{ fmtTime(ev.ts) }}</span>
              <span class="log-level" :class="(ev.payload || {}).level">{{ (ev.payload || {}).level || 'INFO' }}</span>
              <span class="log-text">{{ (ev.payload || {}).text || '' }}</span>
            </div>
          </div>
        </section>
      </template>
    </n-split>
  </div>
</template>

<style scoped>
.monitor-page {
  height: calc(100vh - 58px - 46px);
  display: flex;
  flex-direction: column;
}
.filter-card {
  padding: 10px 14px;
  flex: none;
}
.status-tag {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 11px;
  border-radius: 999px;
  border: 1px solid var(--line);
  background: var(--elev-2);
  color: var(--text-dim);
  font-size: 12px;
  transition: all 0.14s ease;
}
.status-tag b {
  font-weight: 600;
  color: var(--text);
}
.status-tag:hover {
  border-color: var(--text-faint);
}
.status-tag.active {
  background: var(--brand-soft);
  border-color: var(--brand);
  color: var(--brand);
}
.status-tag.active b {
  color: var(--brand);
}
.status-tag.success.active { border-color: var(--ok); color: var(--ok); background: rgba(53, 211, 155, 0.12); }
.status-tag.success.active b { color: var(--ok); }
.status-tag.error.active { border-color: var(--err); color: var(--err); background: rgba(255, 107, 107, 0.12); }
.status-tag.error.active b { color: var(--err); }
.status-tag.warning.active { border-color: var(--warn); color: var(--warn); background: rgba(245, 181, 68, 0.12); }
.status-tag.warning.active b { color: var(--warn); }

.monitor-split {
  flex: 1;
  min-height: 0;
}
.pane {
  height: 100%;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.table-wrap {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}
.dev-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.4fr) minmax(0, 0.9fr) 86px minmax(0, 1.3fr) minmax(0, 1fr);
  gap: 10px;
  align-items: center;
  padding: 6px 0;
  border-bottom: 1px dashed var(--line-soft);
  font-size: 12px;
}
.dev-row.head,
.conn-row.head {
  color: var(--text-faint);
  font-size: 11px;
  border-bottom: 1px solid var(--line);
  position: sticky;
  top: 0;
  background: var(--elev);
  z-index: 1;
}
.conn-row {
  display: grid;
  grid-template-columns: 118px minmax(0, 1fr) minmax(0, 1.6fr) 76px minmax(0, 0.9fr) minmax(0, 1fr);
  gap: 10px;
  align-items: center;
  padding: 6px 0;
  border-bottom: 1px dashed var(--line-soft);
  font-size: 12px;
}
.missing-text {
  color: var(--err);
}
.prog-cell {
  display: flex;
  align-items: center;
  gap: 6px;
}
.mini-bar {
  flex: 1;
  height: 4px;
  border-radius: 4px;
  background: var(--elev-2);
  overflow: hidden;
  display: inline-block;
}
.mini-bar i {
  display: block;
  height: 100%;
  background: var(--brand);
  transition: width 0.25s ease;
}
.log-pane {
  min-height: 0;
}
.log-box {
  flex: 1;
  min-height: 90px;
  overflow-y: auto;
  background: var(--bg-soft);
  border: 1px solid var(--line-soft);
  border-radius: 10px;
  padding: 8px 10px;
}
.log-box.paused {
  opacity: 0.8;
}
.log-line {
  display: flex;
  align-items: baseline;
  gap: 10px;
  font-size: 12px;
  line-height: 1.65;
}
.log-time {
  flex: none;
  color: var(--text-faint);
  font-size: 11px;
  width: 62px;
}
.log-level {
  flex: none;
  width: 44px;
  font-size: 10.5px;
  font-weight: 600;
  color: var(--text-dim);
}
.log-level.WARN { color: var(--warn); }
.log-level.ERROR { color: var(--err); }
.log-text {
  flex: 1;
  min-width: 0;
  word-break: break-all;
  color: var(--text-dim);
  font-family: var(--mono);
  font-size: 11.5px;
}
</style>
