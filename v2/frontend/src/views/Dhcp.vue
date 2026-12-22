<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { NAlert, NButton, NCheckbox, NInput, NInputNumber, NSelect, NTag, useDialog, useMessage } from 'naive-ui'
import Icon from '../components/Icon.vue'
import { get, post, put } from '../api'
import { useAppStore } from '../stores/app'
import { useEventsStore } from '../stores/events'
import { fmtTime } from '../utils/format'
import { validateDhcpForm } from '../utils/dhcpValidate'
import { ipToInt, poolStats } from '../utils/dhcpPool'
import { confirmUnsaved } from '../utils/leaveConfirm'

const app = useAppStore()
const events = useEventsStore()
const message = useMessage()
const dialog = useDialog()

const form = reactive({
  server_ip: '', pool_start: '', pool_end: '', subnet: '255.255.255.0',
  gateway: '', lease: 3600, tftp: '', bootfile: 'scripts/ztp_script.py',
})
const pool = ref({ size: 0, used: 0, offered: 0, free: 0, usage: 0 })
const sessions = ref([])
const nics = ref([])
const loading = ref(true)
const saving = ref(false)
const nicBusy = ref(false)
const tab = ref('leases')
const now = ref(Date.now())
const dirty = ref(false)
const serverWarnings = ref([])
const paused = ref(false)
const packetFilter = ref('')
const frozenPackets = ref([])

const svc = computed(() => app.dhcp || {})
const running = computed(() => !!svc.value.running)
// 用快照对比判定脏状态：初始化/保存成功后对齐快照，避免加载赋值被误判为修改
const savedSnapshot = ref('')
const snapshot = () => JSON.stringify(form)
const nicOptions = computed(() =>
  nics.value.map((n) => ({ label: `${n.ip} · ${n.name}`, value: n.ip })),
)

// 地址池水位按表单里的起止地址实时算：改完立刻能看到空闲数，不用等保存/刷新
const poolView = computed(() => {
  const start = ipToInt(form.pool_start)
  const end = ipToInt(form.pool_end)
  if (start === null || end === null || end < start) return pool.value
  return poolStats({ size: end - start + 1, used: pool.value.used, offered: pool.value.offered })
})
const local = computed(() => validateDhcpForm(form))
const errors = computed(() => local.value.errors)
const warnings = computed(() => [...local.value.warnings, ...serverWarnings.value])

// 后端返回的报文回放（刷新页面后仍有历史），与 WS 增量去重后合并
const serverPackets = ref([])
function normalizePackets(list) {
  return (list || []).map((p) => {
    if (p && p.payload) return p
    const state = String((p && p.state) || '').toUpperCase()
    return {
      ts: (p && p.ts) || 0,
      topic: (p && p.topic) || `dhcp.${state.toLowerCase()}`,
      payload: { mac: (p && p.mac) || '', ip: (p && p.ip) || '', state },
    }
  })
}
const livePackets = computed(() => {
  const seen = new Set()
  const merged = []
  for (const p of [...serverPackets.value, ...events.events]) {
    if (!(p.topic || '').startsWith('dhcp.')) continue
    const payload = p.payload || {}
    const key = `${p.ts || 0}|${payload.mac || ''}|${(payload.state || p.topic).toUpperCase()}`
    if (seen.has(key)) continue
    seen.add(key)
    merged.push(p)
  }
  return merged.sort((a, b) => (b.ts || 0) - (a.ts || 0)).slice(0, 100)
})
const packets = computed(() => {
  const src = paused.value ? frozenPackets.value : livePackets.value
  if (!packetFilter.value) return src
  const want = packetFilter.value.toUpperCase()
  return src.filter((p) => {
    const state = (((p.payload || {}).state || p.topic.split('.')[1] || '') + '').toUpperCase()
    return state === want || p.topic.endsWith(want.toLowerCase())
  })
})

// 倒计时 = 服务端 remaining（拉取时刻） - 本地已流逝秒数
const fetchedAt = ref(Date.now())
const leaseRows = computed(() =>
  sessions.value.map((s) => {
    const elapsed = Math.floor((now.value - fetchedAt.value) / 1000)
    const remaining = Math.max(0, (s.remaining || 0) - elapsed)
    return { ...s, remaining, expired: remaining <= 0 && s.state === 'ACK' }
  }),
)

function fmtDuration(sec) {
  if (sec <= 0) return '已过期'
  const h = Math.floor(sec / 3600)
  const m = Math.floor((sec % 3600) / 60)
  const s = sec % 60
  if (h > 0) return `${h}h ${String(m).padStart(2, '0')}m`
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

function stateType(state) {
  return { ACK: 'success', OFFER: 'info', NAK: 'error', INFORM: 'warning' }[state] || 'default'
}

async function loadAll() {
  loading.value = true
  try {
    const data = await get('/api/dhcp')
    Object.assign(form, {
      server_ip: data.dhcp.server_ip || '',
      pool_start: data.dhcp.pool_start || '',
      pool_end: data.dhcp.pool_end || '',
      subnet: data.dhcp.subnet || '255.255.255.0',
      gateway: data.dhcp.gateway || '',
      lease: data.dhcp.lease || 3600,
      tftp: data.dhcp.tftp_server || '',
      bootfile: data.dhcp.bootfile || 'scripts/ztp_script.py',
    })
    pool.value = data.pool ? poolStats(data.pool) : pool.value
    sessions.value = data.sessions || []
    serverPackets.value = normalizePackets(data.packets)
    fetchedAt.value = Date.now()
    savedSnapshot.value = snapshot()
    dirty.value = false
    serverWarnings.value = []
  } catch (e) {
    message.error(`读取 DHCP 配置失败：${e.message}`)
  } finally {
    loading.value = false
  }
}

async function loadNics() {
  nicBusy.value = true
  try {
    const data = await get('/api/system/nic')
    nics.value = data.nics || []
  } catch (e) {
    message.error(`网卡枚举失败：${e.message}`)
  } finally {
    nicBusy.value = false
  }
}

async function save() {
  if (errors.value.length) {
    message.error(errors.value[0])
    return false
  }
  saving.value = true
  try {
    const res = await put('/api/dhcp', {
      server_ip: form.server_ip, pool_start: form.pool_start, pool_end: form.pool_end,
      subnet: form.subnet, gateway: form.gateway, lease: form.lease,
      tftp: form.tftp, bootfile: form.bootfile,
    })
    message[res.ok ? 'success' : 'error'](res.message)
    serverWarnings.value = res.warnings || []
    if (res.ok) {
      savedSnapshot.value = snapshot()
      dirty.value = false
      await app.refreshOverview()
      return true
    }
    return false
  } catch (e) {
    message.error(e.message)
    return false
  } finally {
    saving.value = false
  }
}

async function toggle() {
  if (!running.value && dirty.value) {
    message.warning('有未保存的参数，启动将使用旧配置；已为你先保存')
    await save()
    if (errors.value.length || dirty.value) return
  }
  try {
    const res = running.value ? await app.stopDhcp() : await app.startDhcp()
    message[res.ok ? 'success' : 'error'](res.message)
  } catch (e) {
    message.error(e.message)
  }
}

function togglePause() {
  if (!paused.value) {
    frozenPackets.value = [...livePackets.value]
    paused.value = true
  } else {
    paused.value = false
    frozenPackets.value = []
  }
}

function applyPoolFromIp(ip) {
  // 选中网卡后按 /24 给出地址池建议（不覆盖用户已改过的值）
  if (!ip || ip.split('.').length !== 4) return
  const prefix = ip.split('.').slice(0, 3).join('.')
  if (!form.gateway) form.gateway = `${prefix}.1`
  if (!form.pool_start) form.pool_start = `${prefix}.100`
  if (!form.pool_end) form.pool_end = `${prefix}.200`
}

function onSelectNic(ip) {
  form.server_ip = ip
  applyPoolFromIp(ip)
}

async function clearSessions() {
  try {
    const res = await post('/api/dhcp/clear')
    message.success(res.message)
    sessions.value = []
    serverPackets.value = []
  } catch (e) {
    message.error(e.message)
  }
}

function confirmLeave() {
  if (!dirty.value) return Promise.resolve(true)
  return confirmUnsaved({
    dialog,
    title: 'DHCP 配置有未保存的修改',
    content: '直接离开会丢掉刚才改动的地址池 / option66 等参数。要保存后再离开吗？',
    save: () => save(),
  })
}

let tick = null
let removeLeaveGuard = null
let refreshTimer = null
watch(
  () => events.events.length,
  (n, o) => {
    if (n === o || refreshTimer) return
    refreshTimer = setTimeout(async () => {
      refreshTimer = null
      try {
        const data = await get('/api/dhcp')
        pool.value = data.pool ? poolStats(data.pool) : pool.value
        sessions.value = data.sessions || []
        serverPackets.value = normalizePackets(data.packets)
        fetchedAt.value = Date.now()
      } catch (e) { /* 忽略单次刷新失败 */ }
    }, 700)
  },
)
watch(() => app.tick, loadAll)
watch(form, () => {
  dirty.value = savedSnapshot.value !== '' && snapshot() !== savedSnapshot.value
})

onMounted(() => {
  loadAll()
  loadNics()
  tick = setInterval(() => {
    now.value = Date.now()
  }, 1000)
  removeLeaveGuard = app.addLeaveGuard(confirmLeave)
})
onBeforeUnmount(() => {
  if (tick) clearInterval(tick)
  if (refreshTimer) clearTimeout(refreshTimer)
  if (removeLeaveGuard) removeLeaveGuard()
  removeLeaveGuard = null
})
</script>

<template>
  <div class="page">
    <n-alert v-if="!running" type="info" :show-icon="false" class="dhcp-alert">
      内置 DHCP 未启动。A 方案（交换机自己发地址）请保持关闭；只有「本机直接发地址」时才需要启动，并确保网络里没有其他 DHCP 竞争。
    </n-alert>
    <n-alert v-else type="warning" :show-icon="false" class="dhcp-alert">
      内置 DHCP 运行中：<span class="mono">{{ svc.server_ip }}</span>，地址池
      <span class="mono">{{ svc.pool_start }} ~ {{ svc.pool_end }}</span>。注意与同网段其他 DHCP 冲突。
    </n-alert>

    <div class="dhcp-grid">
      <section class="card">
        <div class="card-head">
          <span class="card-title">DHCP 服务配置</span>
          <div class="grow" />
          <n-tag size="small" :type="running ? 'success' : 'default'" round>
            {{ running ? '运行中' : '未启动' }}
          </n-tag>
        </div>

        <div class="form-row">
          <label>服务器IP(本机)</label>
          <n-select
            :value="form.server_ip"
            :options="nicOptions"
            size="small"
            filterable
            tag
            placeholder="选择或输入本机 IP"
            @update:value="onSelectNic"
          />
          <button class="icon-btn" type="button" title="刷新网卡" :disabled="nicBusy" @click="loadNics">
            <Icon name="refresh" :size="14" />
          </button>
        </div>
        <div class="form-row">
          <label>地址池开始</label>
          <n-input v-model:value="form.pool_start" size="small" placeholder="192.168.1.100" />
        </div>
        <div class="form-row">
          <label>地址池结束</label>
          <n-input v-model:value="form.pool_end" size="small" placeholder="192.168.1.200" />
        </div>
        <div class="form-row">
          <label>子网掩码</label>
          <n-input v-model:value="form.subnet" size="small" placeholder="255.255.255.0" />
        </div>
        <div class="form-row">
          <label>网关</label>
          <n-input v-model:value="form.gateway" size="small" placeholder="192.168.1.1" />
        </div>
        <div class="form-row">
          <label>租期(秒)</label>
          <n-input-number v-model:value="form.lease" size="small" :min="60" :step="60" style="width: 100%" />
        </div>
        <div class="form-row">
          <label>option66</label>
          <n-input v-model:value="form.tftp" size="small" placeholder="留空 = 用上面的服务器IP" />
        </div>
        <div class="form-row">
          <label>option67</label>
          <n-input v-model:value="form.bootfile" size="small" placeholder="scripts/ztp_script.py" />
        </div>
        <div class="faint small" style="margin: 2px 0 12px">
          option67 必须是 <span class="mono">scripts/ztp_script.py</span>，否则交换机拿到脚本名对不上会假成功。
        </div>

        <div v-if="errors.length" class="msg-list">
          <div v-for="e in errors" :key="e" class="msg err">{{ e }}</div>
        </div>
        <div v-else-if="warnings.length" class="msg-list">
          <div v-for="w in warnings" :key="w" class="msg warn">{{ w }}</div>
        </div>

        <div class="row" style="flex-wrap: wrap">
          <n-button
            type="primary"
            size="small"
            :loading="saving"
            :disabled="errors.length > 0"
            :secondary="!dirty"
            @click="save"
          >
            {{ dirty ? '保存配置 ●' : '保存配置' }}
          </n-button>
          <n-button size="small" :type="running ? 'error' : 'primary'" secondary @click="toggle">
            {{ running ? '停止 DHCP' : '启动 DHCP' }}
          </n-button>
        </div>
        <div v-if="running && dirty" class="faint small" style="margin-top: 6px">
          服务运行中：保存后新参数在下次启动时生效。
        </div>

        <div class="pool-box">
          <div class="row" style="justify-content: space-between">
            <span class="small muted">地址池水位</span>
            <span class="small mono">{{ poolView.used }}/{{ poolView.size }}（{{ poolView.usage }}%）</span>
          </div>
          <div class="pool-bar">
            <div class="pool-fill" :class="{ hot: poolView.usage > 80 }" :style="{ width: poolView.usage + '%' }" />
          </div>
          <div class="faint small">空闲 {{ poolView.free }} · 待确认 {{ poolView.offered }}</div>
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <span class="card-title">实时租约与报文监控</span>
          <div class="grow" />
          <div class="tabs">
            <button class="tab" :class="{ active: tab === 'leases' }" type="button" @click="tab = 'leases'">
              租约 {{ leaseRows.length }}
            </button>
            <button class="tab" :class="{ active: tab === 'packets' }" type="button" @click="tab = 'packets'">
              报文流 {{ packets.length }}
            </button>
          </div>
          <button class="icon-btn" type="button" title="清空显示" @click="clearSessions">
            <Icon name="refresh" :size="14" />
          </button>
        </div>

        <template v-if="tab === 'leases'">
          <div v-if="!leaseRows.length" class="pf-empty">
            暂无租约——设备发出 DISCOVER 后，OFFER/ACK 会实时出现在这里
          </div>
          <div v-else class="lease-table">
            <div class="lease-row head">
              <span>MAC 地址</span><span>分配 IP</span><span>状态</span><span>最近活动</span><span>剩余租期</span>
            </div>
            <div v-for="s in leaseRows" :key="s.mac" class="lease-row">
              <span class="mono">{{ s.mac }}</span>
              <span class="mono">{{ s.ip || '—' }}</span>
              <span><n-tag size="tiny" :type="stateType(s.state)">{{ s.state }}</n-tag></span>
              <span class="mono faint">{{ fmtTime(s.ts) }}</span>
              <span class="mono" :class="{ expired: s.expired }">
                {{ s.state === 'ACK' ? fmtDuration(s.remaining) : '—' }}
              </span>
            </div>
          </div>
        </template>

        <template v-else>
          <div class="packet-toolbar">
            <div class="tabs">
              <button
                v-for="t in ['', 'OFFER', 'ACK', 'NAK', 'INFORM']"
                :key="t || 'all'"
                class="tab"
                :class="{ active: packetFilter === t }"
                type="button"
                @click="packetFilter = t"
              >
                {{ t || '全部' }}
              </button>
            </div>
            <div class="grow" />
            <n-checkbox :checked="paused" size="small" @update:checked="togglePause">暂停滚屏</n-checkbox>
          </div>
          <div v-if="!packets.length" class="pf-empty">
            {{ packetFilter ? `暂无 ${packetFilter} 报文` : '暂无报文' }}
          </div>
          <div v-else class="packet-list" :class="{ paused }">
            <div v-for="(p, i) in packets" :key="p.seq || i" class="packet-row">
              <span class="stream-time mono">{{ fmtTime(p.ts) }}</span>
              <n-tag size="tiny" :type="stateType(((p.payload || {}).state || p.topic.split('.')[1] || '').toUpperCase())">
                {{ ((p.payload || {}).state || p.topic.split('.')[1] || '').toUpperCase() }}
              </n-tag>
              <span class="mono">{{ (p.payload || {}).mac || '' }}</span>
              <span class="mono muted">{{ (p.payload || {}).ip || '' }}</span>
            </div>
          </div>
        </template>
      </section>
    </div>
  </div>
</template>

<style scoped>
.dhcp-alert {
  border-radius: 10px;
}
.dhcp-grid {
  display: grid;
  grid-template-columns: minmax(0, 10fr) minmax(0, 14fr);
  gap: 12px;
  align-items: start;
}
.form-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.form-row label {
  flex: none;
  width: 96px;
  font-size: 12px;
  color: var(--text-dim);
}
.pool-box {
  margin-top: 14px;
  border-top: 1px dashed var(--line);
  padding-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.pool-bar {
  height: 6px;
  border-radius: 6px;
  background: var(--elev-2);
  overflow: hidden;
}
.pool-fill {
  height: 100%;
  background: var(--ok);
  transition: width 0.3s ease;
}
.pool-fill.hot {
  background: var(--warn);
}
.lease-table {
  display: flex;
  flex-direction: column;
  max-height: 460px;
  overflow-y: auto;
}
.lease-row {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr) 64px 72px 82px;
  gap: 8px;
  align-items: center;
  padding: 7px 0;
  border-bottom: 1px dashed var(--line-soft);
  font-size: 12px;
}
.lease-row.head {
  color: var(--text-faint);
  font-size: 11px;
  border-bottom: 1px solid var(--line);
  position: sticky;
  top: 0;
  background: var(--elev);
}
.expired {
  color: var(--err);
}
.packet-list {
  max-height: 420px;
  overflow-y: auto;
}
.packet-list.paused {
  opacity: 0.75;
}
.packet-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--line-soft);
}
.msg-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-bottom: 10px;
}
.msg {
  font-size: 11.5px;
  line-height: 1.5;
  padding: 5px 9px;
  border-radius: 7px;
}
.msg.err {
  color: var(--err);
  background: rgba(255, 107, 107, 0.1);
}
.msg.warn {
  color: var(--warn);
  background: rgba(245, 181, 68, 0.1);
}
.packet-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 5px 0;
  border-bottom: 1px dashed var(--line-soft);
  font-size: 12px;
}
.stream-time {
  width: 62px;
  flex: none;
  color: var(--text-faint);
  font-size: 11px;
}
@media (max-width: 1100px) {
  .dhcp-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
