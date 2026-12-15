<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { NButton, useMessage } from 'naive-ui'
import Icon from '../components/Icon.vue'
import { get, post } from '../api'
import { useAppStore } from '../stores/app'
import { useEventsStore } from '../stores/events'
import { LEVEL_LABEL, describeEvent, fmtTime, topicLabel } from '../utils/format'

const app = useAppStore()
const events = useEventsStore()
const message = useMessage()

const preflight = ref([])
const preflightBusy = ref(false)
const acting = ref('')
const nics = ref([])
const nicBusy = ref(false)
const transfers = ref([])
const tab = ref('transfer')
const ready = ref(false)
const busySvc = ref('')

const ov = computed(() => app.overview || {})
const kpis = computed(() => ov.value.kpis || {})
const counts = computed(() => ov.value.status_counts || {})
const missing = computed(() => ov.value.missing || {})
const pfSummary = computed(() => {
  const acc = { ok: 0, warn: 0, error: 0, idle: 0 }
  preflight.value.forEach((i) => {
    acc[i.level] = (acc[i.level] || 0) + 1
  })
  return acc
})
const pfAttention = computed(() => pfSummary.value.warn + pfSummary.value.error + pfSummary.value.idle)
// 先显示需要关注的项，通过项默认折叠：小窗口下也能把下排卡片留在首屏
const pfOkOpen = ref(false)
const pfAttentionItems = computed(() => preflight.value.filter((i) => i.level !== 'ok'))
const pfOkItems = computed(() => preflight.value.filter((i) => i.level === 'ok'))
const stream = computed(() => events.events.slice(-120).reverse())
const logs = computed(() => events.logs.slice(-160).reverse())
const primaryIp = computed(() => app.info?.primary_ip || '—')
const activeNic = computed(() => nics.value.find((n) => n.ip === primaryIp.value) || nics.value[0] || {})

// 设备状态分布：堆叠条 + 图例，和预检一起构成首屏的判断依据
const DIST = [
  { key: '已下发配置', cls: 'ok' },
  { key: '升级中', cls: 'warn' },
  { key: '已拉取配置', cls: 'info' },
  { key: '待开局', cls: 'idle' },
  { key: '传输失败', cls: 'err' },
]
const distRows = computed(() => DIST.map((d) => ({ ...d, count: counts.value[d.key] || 0 })))
const distTotal = computed(() => distRows.value.reduce((sum, d) => sum + d.count, 0))

async function loadPreflight() {
  preflightBusy.value = true
  try {
    const data = await get('/api/preflight')
    preflight.value = data.items || []
  } catch (e) {
    message.error(`预检失败：${e.message}`)
  } finally {
    preflightBusy.value = false
  }
}

async function loadNics() {
  nicBusy.value = true
  try {
    const data = await get('/api/system/nic')
    nics.value = data.nics || []
  } catch (e) {
    /* 网卡枚举失败不阻塞工作台 */
  } finally {
    nicBusy.value = false
  }
}

async function loadTransfers() {
  try {
    const data = await get('/api/connections?limit=30')
    transfers.value = data.connections || []
  } catch (e) { /* 传输记录读不到不影响其他卡片 */ }
}

async function refreshAll() {
  try {
    await app.refreshOverview()
  } catch (e) {
    message.error(e.message)
  }
  await Promise.all([loadPreflight(), loadNics(), loadTransfers()])
  ready.value = true
}

async function runAction(item, action) {
  acting.value = `${item.id}:${action.kind}`
  try {
    const res = await post('/api/preflight/action', { kind: action.kind })
    if (res.navigate) {
      app.go(res.navigate)
    } else {
      message[res.ok ? 'success' : 'error'](res.message || (res.ok ? '已完成' : '执行失败'))
    }
  } catch (e) {
    message.error(e.message)
  } finally {
    acting.value = ''
    refreshAll()
  }
}

async function syncIp() {
  nicBusy.value = true
  try {
    const res = await post('/api/system/sync-nic-ip')
    message[res.ok ? 'success' : 'error'](res.message)
  } catch (e) {
    message.error(e.message)
  } finally {
    nicBusy.value = false
    refreshAll()
  }
}

async function toggleService(kind) {
  busySvc.value = kind
  try {
    const running = kind === 'tftp' ? app.tftp.running : app.dhcp.running
    let res
    if (kind === 'tftp') res = running ? await app.stopTftp() : await app.startTftp()
    else res = running ? await app.stopDhcp() : await app.startDhcp()
    message[res && res.ok ? 'success' : 'error']((res && res.message) || '操作未完成')
  } catch (e) {
    message.error(e.message)
  } finally {
    busySvc.value = ''
    refreshAll()
  }
}

let timer = null
function scheduleRefresh() {
  if (timer) return
  timer = setTimeout(() => {
    timer = null
    refreshAll()
  }, 1200)
}

watch(
  () => events.events.length,
  (n, o) => {
    if (ready.value && n !== o) scheduleRefresh()
  },
)
watch(() => app.tick, () => refreshAll())

onMounted(refreshAll)
onBeforeUnmount(() => {
  if (timer) clearTimeout(timer)
})
</script>

<template>
  <div class="page dash-page">
    <div class="kpi-grid">
      <button class="kpi" type="button" @click="app.go('/devices')">
        <div class="kpi-main">
          <div class="kpi-label">设备总数</div>
          <div class="kpi-value">{{ kpis.devices ?? 0 }}</div>
          <div class="kpi-foot">
            <span>待开局 <b>{{ counts['待开局'] || 0 }}</b></span>
            <span>已下发 <b>{{ counts['已下发配置'] || 0 }}</b></span>
          </div>
        </div>
        <span class="kpi-icon blue"><Icon name="devices" :size="17" /></span>
      </button>
      <button class="kpi" type="button" @click="app.go('/monitor')">
        <div class="kpi-main">
          <div class="kpi-label">今日下发</div>
          <div class="kpi-value">{{ kpis.deployed_today ?? 0 }}</div>
          <div class="kpi-foot">
            <span>失败 <b>{{ ov.failed_today || 0 }}</b> 次</span>
            <span>升级中 <b>{{ counts['升级中'] || 0 }}</b></span>
          </div>
        </div>
        <span class="kpi-icon green"><Icon name="download" :size="17" /></span>
      </button>
      <button class="kpi" type="button" @click="app.go('/models')">
        <div class="kpi-main">
          <div class="kpi-label">型号库</div>
          <div class="kpi-value">{{ kpis.models ?? 0 }}</div>
          <div class="kpi-foot">
            <span>版本文件 <b>{{ kpis.versions || 0 }}</b></span>
            <span>缺失 <b>{{ missing.version || 0 }}</b> 台</span>
          </div>
        </div>
        <span class="kpi-icon violet"><Icon name="box" :size="17" /></span>
      </button>
      <button class="kpi" type="button" @click="app.go('/devices')">
        <div class="kpi-main">
          <div class="kpi-label">配置库</div>
          <div class="kpi-value">{{ kpis.configs ?? 0 }}</div>
          <div class="kpi-foot">
            <span>缺失 <b>{{ missing.config || 0 }}</b> 台</span>
            <span>已拉取 <b>{{ counts['已拉取配置'] || 0 }}</b></span>
          </div>
        </div>
        <span class="kpi-icon amber"><Icon name="server" :size="17" /></span>
      </button>
    </div>

    <section class="card pf-card">
      <div class="card-head">
        <span class="dot" :class="pfSummary.error ? 'err' : pfSummary.warn ? 'warn' : 'on'" />
        <span class="card-title">部署预检</span>
        <span class="card-sub">
          {{ pfSummary.error ? '发现阻断项' : pfAttention ? '基本就绪' : '全部通过' }} ·
          {{ pfAttention ? `${pfAttention} 项需要关注` : '无需处理' }}
        </span>
        <div class="grow" />
        <n-button size="tiny" secondary :loading="preflightBusy" @click="refreshAll">
          <Icon name="refresh" :size="13" style="margin-right: 4px" />重新检测
        </n-button>
      </div>
      <div v-if="!preflight.length" class="pf-empty">正在执行检测…</div>
      <div v-else class="pf-list">
        <div v-for="item in pfAttentionItems" :key="item.id" class="pf-row">
          <span class="pf-badge" :class="item.level">{{ LEVEL_LABEL[item.level] || item.level }}</span>
          <div class="pf-text">{{ item.text }}</div>
          <div v-if="item.actions.length" class="pf-actions">
            <n-button
              v-for="a in item.actions"
              :key="a.kind"
              size="tiny"
              secondary
              type="primary"
              :loading="acting === `${item.id}:${a.kind}`"
              @click="runAction(item, a)"
            >
              {{ a.label }}
            </n-button>
          </div>
        </div>
        <div v-if="pfOkItems.length" class="pf-ok-toggle">
          <button class="link-btn" type="button" @click="pfOkOpen = !pfOkOpen">
            {{ pfOkOpen ? '收起' : '展开' }} {{ pfOkItems.length }} 项已通过
          </button>
        </div>
        <template v-if="pfOkOpen">
          <div v-for="item in pfOkItems" :key="item.id" class="pf-row">
            <span class="pf-badge" :class="item.level">{{ LEVEL_LABEL[item.level] || item.level }}</span>
            <div class="pf-text faint">{{ item.text }}</div>
            <div v-if="item.actions.length" class="pf-actions">
              <n-button
                v-for="a in item.actions"
                :key="a.kind"
                size="tiny"
                secondary
                type="primary"
                :loading="acting === `${item.id}:${a.kind}`"
                @click="runAction(item, a)"
              >
                {{ a.label }}
              </n-button>
            </div>
          </div>
        </template>
      </div>
    </section>

    <div class="dash-grid">
      <section class="card">
        <div class="card-head">
          <span class="card-title">本机网卡与 67/69 端口体检</span>
          <div class="grow" />
          <n-button size="tiny" quaternary :loading="nicBusy" @click="syncIp">
            <Icon name="refresh" :size="13" style="margin-right: 4px" />同步本机 IP
          </n-button>
        </div>

        <div class="nic-scroll">
          <div class="port-tiles">
          <div class="port-tile" :class="{ on: app.dhcp.running }">
            <div class="port-tile-top">
              <span class="port-kicker mono">UDP 67 · DHCP</span>
              <button class="link-btn" type="button" :disabled="busySvc === 'dhcp'" @click="toggleService('dhcp')">
                {{ app.dhcp.running ? '停止服务' : '启动服务' }}
              </button>
            </div>
            <div class="port-tile-value mono">67</div>
            <div class="port-tile-foot">
              <span class="dot" :class="{ on: app.dhcp.running }" />
              {{ app.dhcp.running ? `运行中 · ${app.dhcp.server_ip || '—'}` : '未启动' }}
            </div>
          </div>
          <div class="port-tile" :class="{ on: app.tftp.running }">
            <div class="port-tile-top">
              <span class="port-kicker mono">UDP {{ app.tftp.port || 69 }} · TFTP</span>
              <button class="link-btn" type="button" :disabled="busySvc === 'tftp'" @click="toggleService('tftp')">
                {{ app.tftp.running ? '停止服务' : '启动服务' }}
              </button>
            </div>
            <div class="port-tile-value mono">{{ app.tftp.port || 69 }}</div>
            <div class="port-tile-foot">
              <span class="dot" :class="{ on: app.tftp.running }" />
              {{ app.tftp.running ? '监听中' : '未启动' }}
            </div>
          </div>
        </div>

        <div class="nic-table">
          <div class="nic-row head"><span>网卡</span><span>IP 地址</span><span>MAC</span></div>
          <div v-if="!nics.length" class="pf-empty">未检测到可用网卡</div>
          <div v-for="n in nics.slice(0, 4)" :key="n.name + n.ip" class="nic-row">
            <span class="nic-name" :title="n.name">
              <span class="dot" :class="{ on: n.up }" />{{ n.name }}
            </span>
            <span class="mono">{{ n.ip }}</span>
            <span class="mono faint">{{ n.mac || '—' }}</span>
          </div>
        </div>
        </div>

        <div class="dist">
          <div class="dist-head">
            <span class="small muted">设备状态分布</span>
            <span class="faint small">共 {{ distTotal }} 台</span>
          </div>
          <div class="dist-bar">
            <span
              v-for="d in distRows"
              v-show="d.count"
              :key="d.key"
              class="dist-seg"
              :class="d.cls"
              :style="{ width: (distTotal ? (d.count / distTotal) * 100 : 0) + '%' }"
              :title="`${d.key} ${d.count}`"
            />
            <span v-if="!distTotal" class="dist-empty">暂无设备</span>
          </div>
          <div class="dist-legend">
            <span v-for="d in distRows" :key="d.key" class="legend-item">
              <i class="legend-dot" :class="d.cls" />{{ d.key }} <b>{{ d.count }}</b>
            </span>
          </div>
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <span class="card-title">最近传输事件</span>
          <div class="grow" />
          <div class="tabs">
            <button class="tab" :class="{ active: tab === 'transfer' }" type="button" @click="tab = 'transfer'">
              传输 {{ transfers.length }}
            </button>
            <button class="tab" :class="{ active: tab === 'events' }" type="button" @click="tab = 'events'">
              事件 {{ events.events.length }}
            </button>
            <button class="tab" :class="{ active: tab === 'logs' }" type="button" @click="tab = 'logs'">
              日志 {{ events.logs.length }}
            </button>
          </div>
          <button class="link-btn" type="button" @click="app.go('/connections')">查看完整连接记录</button>
        </div>

        <template v-if="tab === 'transfer'">
          <div class="tf-table">
            <div class="tf-row head"><span>时间</span><span>客户端 IP</span><span>请求文件</span><span>状态</span></div>
            <div v-if="!transfers.length" class="pf-empty">暂无 TFTP/DHCP 拉取记录，可在 TFTP 页做「模拟拉取」测试</div>
            <div v-for="(t, i) in transfers" :key="i" class="tf-row">
              <span class="mono faint">{{ t.timestamp ? t.timestamp.slice(5) : '—' }}</span>
              <span class="mono">{{ t.ip || t.client || '—' }}</span>
              <span class="mono ellipsis" :title="t.filename">{{ t.filename }}</span>
              <span :class="{ 'fail-text': !t.ok }">{{ t.status }}</span>
            </div>
          </div>
        </template>

        <div v-else-if="tab === 'events'" class="stream">
          <div v-if="!stream.length" class="stream-empty">
            暂无事件——启动 TFTP / DHCP 或让设备拉取文件后会实时出现在这里
          </div>
          <div v-for="(ev, i) in stream" :key="ev.seq || i" class="stream-row">
            <span class="stream-time mono">{{ fmtTime(ev.ts) }}</span>
            <span class="stream-tag" :class="(ev.topic || '').split('.')[0]">{{ topicLabel(ev.topic) }}</span>
            <span class="stream-text">{{ describeEvent(ev) }}</span>
          </div>
        </div>

        <div v-else class="stream">
          <div v-if="!logs.length" class="stream-empty">暂无日志</div>
          <div v-for="(ev, i) in logs" :key="ev.seq || i" class="stream-row">
            <span class="stream-time mono">{{ fmtTime(ev.ts) }}</span>
            <span class="stream-tag">{{ (ev.payload && ev.payload.level) || 'INFO' }}</span>
            <span class="stream-text" :class="{ err: (ev.payload && ev.payload.level) === 'ERROR' }">
              {{ (ev.payload && ev.payload.text) || '' }}
            </span>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
/* 小窗口自适应：整页不再纵向溢出，卡片内部各自滚动，避免下排卡片被窗口裁掉 */
.dash-page {
  height: 100%;
  min-height: 0;
}
.dash-page > .kpi-grid {
  flex: none;
}
.pf-card {
  display: flex;
  flex-direction: column;
  flex: none;
}
.pf-card .pf-list {
  min-height: 0;
}
.dash-grid {
  flex: 1 1 auto;
  min-height: 238px;
}
/* 压缩纵向占用：小窗口下把预检和下排卡片都留在首屏 */
.dash-page .kpi {
  padding: 12px 15px 10px;
}
.dash-page .kpi-value {
  font-size: 22px;
  margin-top: 2px;
}
.pf-card {
  padding: 13px 18px 11px;
}
.pf-card .card-head {
  margin-bottom: 6px;
}
.pf-card .pf-row {
  padding: 6px 0;
}
.pf-card .pf-row:first-child {
  padding-top: 1px;
}
.pf-ok-toggle {
  padding: 4px 0 1px 34px;
}
/* 端口卡与网卡行再瘦一点：卡片较矮时也能完整显示一块端口卡 */
.dash-page .port-tile {
  padding: 7px 10px 6px;
}
.dash-page .port-tile-value {
  font-size: 18px;
  line-height: 1.25;
}
.dash-page .nic-row {
  padding: 5px 11px;
}
@media (min-width: 1001px) {
  .dash-grid {
    grid-template-rows: minmax(0, 1fr);
  }
}
.dash-grid > .card {
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow-y: auto;
}
.nic-scroll {
  flex: none;
}
.dist {
  flex: none;
  margin-top: 10px;
  gap: 5px;
}
.tf-table {
  flex: 1;
  min-height: 0;
  max-height: none;
}
.stream {
  flex: 1;
  min-height: 0;
  max-height: none;
}

.kpi {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}
.kpi-main {
  min-width: 0;
}
.kpi-icon {
  flex: none;
  margin-left: auto;
  width: 34px;
  height: 34px;
  border-radius: 10px;
  display: grid;
  place-items: center;
  background: var(--brand-soft);
  color: var(--brand);
}
.kpi-icon.green {
  background: rgba(53, 211, 155, 0.13);
  color: var(--ok);
}
.kpi-icon.violet {
  background: rgba(146, 122, 255, 0.14);
  color: #927aff;
}
.kpi-icon.amber {
  background: rgba(245, 181, 68, 0.14);
  color: var(--warn);
}

.port-tiles {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  margin-bottom: 14px;
}
.port-tile {
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--bg-soft);
  padding: 9px 11px 8px;
}
.port-tile.on {
  border-color: rgba(53, 211, 155, 0.28);
}
.port-tile-top {
  display: flex;
  align-items: center;
  gap: 8px;
}
.port-kicker {
  font-size: 10.5px;
  letter-spacing: 0.4px;
  color: var(--text-dim);
}
.port-tile-top .link-btn {
  margin-left: auto;
}
.port-tile-value {
  font-size: 20px;
  font-weight: 600;
  line-height: 1.3;
}
.port-tile-foot {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--text-faint);
}

.nic-table {
  border: 1px solid var(--line-soft);
  border-radius: 10px;
  overflow: hidden;
}
.nic-row {
  display: grid;
  grid-template-columns: minmax(80px, 1.1fr) minmax(90px, 1fr) minmax(120px, 1.3fr);
  gap: 10px;
  align-items: center;
  padding: 6px 11px;
  font-size: 12px;
  border-bottom: 1px dashed var(--line-soft);
}
.nic-row:last-child {
  border-bottom: 0;
}
.nic-row.head {
  background: var(--elev-2);
  color: var(--text-faint);
  font-size: 11px;
  border-bottom: 1px solid var(--line);
}
.nic-name {
  display: flex;
  align-items: center;
  gap: 7px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dist {
  margin-top: 14px;
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.dist-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.dist-bar {
  display: flex;
  height: 8px;
  border-radius: 6px;
  overflow: hidden;
  background: var(--elev-2);
}
.dist-seg.ok {
  background: var(--ok);
}
.dist-seg.warn {
  background: var(--warn);
}
.dist-seg.info {
  background: var(--brand);
}
.dist-seg.idle {
  background: var(--line);
}
.dist-seg.err {
  background: var(--err);
}
.dist-empty {
  font-size: 11px;
  color: var(--text-faint);
  padding-left: 8px;
  line-height: 8px;
}
.dist-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  font-size: 11px;
  color: var(--text-faint);
}
.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.legend-item b {
  color: var(--text);
  font-weight: 600;
}
.legend-dot {
  width: 7px;
  height: 7px;
  border-radius: 2px;
  display: inline-block;
}
.legend-dot.ok {
  background: var(--ok);
}
.legend-dot.warn {
  background: var(--warn);
}
.legend-dot.info {
  background: var(--brand);
}
.legend-dot.idle {
  background: var(--line);
}
.legend-dot.err {
  background: var(--err);
}

.tf-table {
  max-height: 380px;
  overflow-y: auto;
}
.tf-row {
  display: grid;
  grid-template-columns: 104px minmax(90px, 0.9fr) minmax(120px, 1.7fr) 72px;
  gap: 10px;
  align-items: center;
  padding: 6px 2px;
  border-bottom: 1px dashed var(--line-soft);
  font-size: 12px;
}
.tf-row > span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.tf-row.head {
  position: sticky;
  top: 0;
  background: var(--elev);
  color: var(--text-faint);
  font-size: 11px;
  border-bottom: 1px solid var(--line);
}
.fail-text {
  color: var(--err);
}
.link-btn {
  background: none;
  border: none;
  padding: 0;
  color: var(--brand);
  font-size: 11.5px;
}
.link-btn:hover {
  text-decoration: underline;
}
.link-btn:disabled {
  color: var(--text-faint);
  cursor: default;
}
</style>
