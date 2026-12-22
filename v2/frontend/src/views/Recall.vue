<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { NButton, NInput, NInputNumber, NModal, NSwitch, NTag, useMessage } from 'naive-ui'
import DiffBox from '../components/DiffBox.vue'
import Icon from '../components/Icon.vue'
import { get, native, post, put } from '../api'
import { useAppStore } from '../stores/app'
import { useEventsStore } from '../stores/events'

const app = useAppStore()
const events = useEventsStore()
const message = useMessage()

const devices = ref([])
const commands = ref(['dis cur', 'dis version', 'dis dev man', 'dis ll ne l'])
const totalTimeout = ref(120)
const readTimeout = ref(8)
const concurrency = ref(10)
const running = ref(false)
const outDir = ref('')
const selected = ref(new Set())
const cfgOpen = ref(true)
const cmdText = ref('')
const diffOpen = ref(false)
const diffDevice = ref('')
const diffData = ref({ issued: '', running: '', result: null })
const sideBySide = ref(true)
const pwdDraft = ref({})
const pwdShown = ref({})
const pwdReal = ref({})
const autoRunning = ref(false)
const autoCounts = ref({ probing: 0, pending: 0, done: 0, failed: 0 })
const extracting = ref(false)

async function loadAuto() {
  try {
    const data = await get('/api/recall/auto/status')
    autoRunning.value = !!data.running
    autoCounts.value = data.counts || { probing: 0, pending: 0, done: 0, failed: 0 }
  } catch (e) { /* 状态刷新失败不阻断 */ }
}

async function toggleAuto(val) {
  const res = await post(val ? '/api/recall/auto/start' : '/api/recall/auto/stop', {})
  message[res.ok ? 'success' : 'error'](res.message)
  await loadAuto()
}

const selectedCount = computed(() => selected.value.size)
const doneCount = computed(() => devices.value.filter((d) => d.state === '完成').length)
const failCount = computed(() => devices.value.filter((d) => ['失败', '缺凭据'].includes(d.state)).length)
const diffReady = computed(() => devices.value.some((d) => d.result))

async function load() {
  try {
    const data = await get('/api/recall')
    devices.value = data.devices || []
    commands.value = data.commands || []
    cmdText.value = (data.commands || []).join('\n')
    totalTimeout.value = data.total_timeout || 120
    readTimeout.value = data.read_timeout || 8
    concurrency.value = data.concurrency || 10
    running.value = !!data.running
    outDir.value = data.out_dir || ''
  } catch (e) {
    message.error(`读取回采配置失败：${e.message}`)
  }
}

function toggleOne(name) {
  const next = new Set(selected.value)
  if (next.has(name)) next.delete(name)
  else next.add(name)
  selected.value = next
}
function toggleAll() {
  if (selected.value.size === devices.value.length) selected.value = new Set()
  else selected.value = new Set(devices.value.map((d) => d.device_name))
}

async function saveSettings() {
  const res = await put('/api/recall/settings', {
    commands: cmdText.value.split('\n').map((s) => s.trim()).filter(Boolean),
    total_timeout: totalTimeout.value, read_timeout: readTimeout.value, concurrency: concurrency.value,
  })
  message[res.ok ? 'success' : 'error'](res.message)
  return res
}

async function saveDevice(d) {
  const res = await put('/api/recall/device', {
    device: d.device_name, ip: d.ip, user: d.user, pwd: pwdDraft.value[d.device_name] || '',
  })
  message[res.ok ? 'success' : 'error'](res.message)
  if (res.ok) {
    pwdDraft.value[d.device_name] = ''
    pwdShown.value[d.device_name] = false
    pwdReal.value[d.device_name] = ''
    await load()
  }
}

// 密码框显示值：正在输入的草稿优先；点开小眼睛后显示后端回显的明文；否则显示掩码
function pwdValue(d) {
  const draft = pwdDraft.value[d.device_name]
  if (draft) return draft
  if (pwdShown.value[d.device_name]) return pwdReal.value[d.device_name] ?? ''
  return d.has_pwd ? '••••••••' : ''
}

async function togglePwd(d) {
  const name = d.device_name
  if (pwdShown.value[name]) {
    pwdShown.value = { ...pwdShown.value, [name]: false }
    return
  }
  if (!d.has_pwd && !pwdDraft.value[name]) {
    message.warning(`${name} 还没有保存密码`)
    return
  }
  try {
    const res = await get(`/api/recall/device/secret?device=${encodeURIComponent(name)}`)
    if (!res.ok) {
      message.warning(res.message || '读取密码失败')
      return
    }
    // 眼睛的语义是「看已保存的密码」：不清掉草稿的话，草稿会一直盖住回显的明文
    if (d.has_pwd) pwdDraft.value = { ...pwdDraft.value, [name]: '' }
    pwdReal.value = { ...pwdReal.value, [name]: res.pwd || '' }
    pwdShown.value = { ...pwdShown.value, [name]: true }
  } catch (e) {
    message.error(e.message)
  }
}

async function extractCreds(d) {
  const res = await post('/api/recall/extract', { device: d.device_name })
  message[res.ok ? 'success' : 'error'](res.message)
  if (res.ok) await load()
}

// 批量：把下发的配置文件里能解析出的账号/密码一次填到所有设备
async function extractAll() {
  if (!devices.value.length) {
    message.warning('设备表为空')
    return
  }
  extracting.value = true
  let ok = 0
  try {
    for (const d of devices.value) {
      try {
        const res = await post('/api/recall/extract', { device: d.device_name })
        if (res.ok) ok += 1
      } catch (e) { /* 单台失败继续下一台 */ }
    }
    message[ok ? 'success' : 'warning'](`已从下发配置提取 ${ok}/${devices.value.length} 台设备的凭据`)
  } finally {
    extracting.value = false
    await load()
  }
}

async function run(compare = true) {
  if (!selected.value.size) {
    message.warning('请先勾选要回采的设备')
    return
  }
  await saveSettings()
  const res = await post('/api/recall/run', { devices: [...selected.value], compare })
  message[res.ok ? 'success' : 'error'](res.message)
  if (res.ok) running.value = true
}

async function stop() {
  const res = await post('/api/recall/stop')
  message.info(res.message)
}

async function openDiff(d) {
  const data = await get(`/api/recall/diff?device=${encodeURIComponent(d.device_name)}`)
  if (!data.ok) {
    message.error(data.message)
    return
  }
  // 新后端返回 has_result 布尔；旧后端没有该字段时按 running 文本 / result 兜底
  const hasResult = typeof data.has_result === 'boolean'
    ? data.has_result
    : !!(data.result || data.running)
  if (!hasResult) {
    message.warning('还没有该设备的回采结果，请先回采')
    return
  }
  diffDevice.value = d.device_name
  diffData.value = data
  diffOpen.value = true
}

function openReport() {
  const target = devices.value.find((d) => d.result && selected.value.has(d.device_name))
    || devices.value.find((d) => d.result)
  if (!target) {
    message.warning('还没有回采结果——先选设备开始回采')
    return
  }
  openDiff(target)
}

function stateType(s) {
  return { 完成: 'success', 失败: 'error', 缺凭据: 'error', 回采中: 'warning', 已回采: 'info', 已跳过: 'default' }[s] || 'default'
}
function diffSummary(d) {
  const r = d.result
  if (!r) return ''
  const miss = (r.missing || []).length
  const extra = (r.extra_real || []).length
  if (!miss && !extra) return '配置一致'
  return `漏刷 ${miss} · 多余 ${extra}`
}

let refreshTimer = null
watch(
  () => events.events.filter((e) => (e.topic || '').startsWith('recall.') || (e.topic || '').startsWith('autorecall.')).length,
  (n, o) => {
    if (n === o || refreshTimer) return
    refreshTimer = setTimeout(() => {
      refreshTimer = null
      load()
      loadAuto()
    }, 600)
  },
)

onMounted(() => {
  load()
  loadAuto()
})
</script>

<template>
  <div class="page recall-page">
    <section class="card cfg-card">
      <div class="cfg-head">
        <span class="card-title">回采命令与 SSH 凭据配置</span>
        <span class="faint small">
          命令: {{ commands.length }} 条 | SSH 端口: 22 | 并发: {{ concurrency }}
        </span>
        <div class="grow" />
        <n-button size="tiny" secondary :loading="extracting" @click="extractAll">
          <Icon name="download" :size="13" style="margin-right: 4px" />从下发配置提取凭据
        </n-button>
        <button class="link-btn" type="button" @click="cfgOpen = !cfgOpen">
          {{ cfgOpen ? '收起设置' : '展开设置' }}
        </button>
      </div>

      <div v-show="cfgOpen" class="cfg-body">
        <div class="cfg-grid">
          <div class="cfg-cmd">
            <label class="op-label">回采命令（每行一条，结束符 #9999 自动追加）</label>
            <n-input v-model:value="cmdText" type="textarea" :rows="6" class="mono-input" size="small" />
          </div>
          <div class="cfg-fields">
            <div class="cfg-field">
              <label>总超时(s)</label>
              <n-input-number v-model:value="totalTimeout" size="small" :min="10" :max="1800" />
            </div>
            <div class="cfg-field">
              <label>读超时(s)</label>
              <n-input-number v-model:value="readTimeout" size="small" :min="1" :max="120" />
            </div>
            <div class="cfg-field">
              <label>并发数</label>
              <n-input-number v-model:value="concurrency" size="small" :min="1" :max="50" />
            </div>
            <div class="cfg-field cfg-wide">
              <label>输出目录</label>
              <div class="cfg-static mono ellipsis" :title="outDir || 'recall_outputs/'">{{ outDir || 'recall_outputs/' }}</div>
            </div>
          </div>
        </div>
        <div class="cfg-foot">
          <span class="faint small">修改后保存，立即作用于下一次回采</span>
          <n-button type="primary" size="small" @click="saveSettings">保存回采设置</n-button>
        </div>
      </div>
    </section>

    <section class="card dev-card">
      <div class="dev-table">
        <div class="dev-row head">
          <span class="chk"><input type="checkbox" :checked="selected.size === devices.length && devices.length > 0" @change="toggleAll" /></span>
          <span>设备名称</span><span>基础配置</span><span>管理IP</span><span>SSH账号</span><span>SSH密码</span>
          <span>比对结果</span><span>操作</span>
        </div>
        <div v-if="!devices.length" class="pf-empty">暂无设备，请先在「设备」页添加设备或导入表格。</div>
        <div v-for="d in devices" :key="d.device_name" class="dev-row" :class="{ checked: selected.has(d.device_name) }">
          <span class="chk"><input type="checkbox" :checked="selected.has(d.device_name)" @change="toggleOne(d.device_name)" /></span>
          <span class="dev-name">
            <span class="ellipsis" :title="d.device_name">{{ d.device_name }}</span>
            <span class="faint small ellipsis">{{ d.state || '待回采' }}</span>
          </span>
          <span class="faint small ellipsis" :title="`${d.sn || ''} ${d.model || ''}`">{{ d.sn || '—' }} · {{ d.model || '—' }}</span>
          <n-input v-model:value="d.ip" size="tiny" placeholder="管理IP" @blur="saveDevice(d)" />
          <n-input v-model:value="d.user" size="tiny" placeholder="账号" @blur="saveDevice(d)" />
          <n-input
            :value="pwdValue(d)"
            :type="pwdShown[d.device_name] ? 'text' : 'password'"
            size="tiny"
            placeholder="密码"
            @update:value="(v) => { pwdDraft[d.device_name] = v }"
            @blur="saveDevice(d)"
          >
            <template #suffix>
              <button
                class="eye-btn"
                type="button"
                :title="pwdShown[d.device_name] ? '隐藏密码' : '查看密码'"
                @mousedown.prevent
                @click="togglePwd(d)"
              >
                <Icon :name="pwdShown[d.device_name] ? 'eye-off' : 'eye'" :size="13" />
              </button>
            </template>
          </n-input>
          <span class="diff-cell">
            <button v-if="d.result" class="link-btn" type="button" @click="openDiff(d)">{{ diffSummary(d) }}</button>
            <span v-else class="faint small">—</span>
          </span>
          <span class="ops">
            <button class="link-btn" type="button" title="从下发配置提取 SSH 凭据" @click="extractCreds(d)">提取</button>
            <button class="link-btn" type="button" @click="openDiff(d)">Diff</button>
          </span>
        </div>
      </div>
    </section>

    <section class="card run-bar">
      <span class="small">已选 <b>{{ selectedCount }}</b> 台设备</span>
      <span v-if="doneCount || failCount" class="faint small">完成 {{ doneCount }} · 失败 {{ failCount }}</span>
      <span class="sep" />
      <n-switch :value="autoRunning" size="small" @update:value="toggleAuto" />
      <span class="small">自动回采</span>
      <span class="faint small">
        {{ autoRunning ? `进行中 · 采集 ${autoCounts.probing + autoCounts.pending} · 完成 ${autoCounts.done} · 失败 ${autoCounts.failed}` : '未开启' }}
      </span>
      <div class="grow" />
      <n-button size="small" type="primary" :disabled="running || !selectedCount" @click="run(true)">开始回采</n-button>
      <n-button size="small" secondary :disabled="running || !selectedCount" @click="run(false)">仅回采</n-button>
      <n-button size="small" secondary :disabled="!diffReady" @click="openReport">查看差异报告</n-button>
      <n-button v-if="running" size="small" secondary type="error" @click="stop">停止</n-button>
    </section>

    <n-modal v-model:show="diffOpen" preset="card" :title="`配置差异 · ${diffDevice}`" style="width: 92vw; max-width: 1400px">
      <div class="diff-summary small" v-if="diffData.result">
        <n-tag size="small" :type="(diffData.result.missing || []).length ? 'error' : 'success'">
          漏刷 {{ (diffData.result.missing || []).length }}
        </n-tag>
        <n-tag size="small" :type="(diffData.result.extra_real || []).length ? 'warning' : 'success'">
          真多余 {{ (diffData.result.extra_real || []).length }}
        </n-tag>
        <n-tag size="small" type="info">干扰项 {{ (diffData.result.extra_interference || []).length }}</n-tag>
        <n-tag v-if="diffData.result.identity_ok === false" size="small" type="error">身份不符</n-tag>
        <span class="faint">左：下发配置 · 右：回采运行配置（dis cur）</span>
        <div class="grow" />
        <n-button size="tiny" quaternary @click="sideBySide = !sideBySide">
          {{ sideBySide ? '切换内联视图' : '切换双栏对比' }}
        </n-button>
      </div>
      <DiffBox
        :original="diffData.issued || ''"
        :modified="diffData.running || ''"
        :dark="app.theme === 'dark'"
        :side-by-side="sideBySide"
        language="comware"
        class="diff-editor"
      />
    </n-modal>
  </div>
</template>

<style scoped>
.recall-page {
  padding-bottom: 0;
}
.cfg-card {
  padding: 12px 16px;
}
.cfg-head {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.cfg-body {
  margin-top: 12px;
}
.cfg-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.45fr) minmax(0, 1fr);
  gap: 18px;
  align-items: start;
}
.cfg-fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 12px;
  align-content: start;
}
.cfg-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
}
.cfg-field > label {
  font-size: 11.5px;
  color: var(--text-dim);
}
.cfg-field :deep(.n-input-number) {
  width: 100%;
}
.eye-btn {
  display: grid;
  place-items: center;
  width: 18px;
  height: 18px;
  border: 0;
  padding: 0;
  background: transparent;
  color: var(--text-faint);
  cursor: pointer;
}
.eye-btn:hover {
  color: var(--brand);
}
.cfg-wide {
  grid-column: 1 / -1;
}
.cfg-static {
  font-size: 11.5px;
  color: var(--text-dim);
  background: var(--bg-soft);
  border: 1px solid var(--line-soft);
  border-radius: 6px;
  padding: 5px 8px;
  min-width: 0;
}
.cfg-foot {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px dashed var(--line-soft);
}
.op-label {
  display: block;
  font-size: 12px;
  color: var(--text-dim);
  margin-bottom: 5px;
}
.dev-table {
  overflow-x: auto;
}
.dev-row {
  display: grid;
  grid-template-columns: 30px minmax(110px, 1fr) minmax(150px, 1.25fr) minmax(126px, 1fr) minmax(104px, 0.85fr) minmax(118px, 0.95fr) minmax(108px, 0.95fr) 84px;
  gap: 8px;
  align-items: center;
  padding: 7px 4px;
  border-bottom: 1px dashed var(--line-soft);
  font-size: 12px;
  min-width: 1060px;
}
.dev-row.head {
  color: var(--text-faint);
  font-size: 11px;
  border-bottom: 1px solid var(--line);
}
.dev-row.checked {
  background: var(--brand-soft);
}
.dev-name {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.ops {
  display: flex;
  gap: 8px;
}
.link-btn {
  background: none;
  border: none;
  padding: 0;
  color: var(--brand);
  font-size: 12px;
}
.link-btn:hover {
  text-decoration: underline;
}
.sep {
  width: 1px;
  height: 12px;
  background: var(--line);
}
.run-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 16px;
  flex-wrap: wrap;
}
.diff-summary {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}
.diff-editor {
  height: 66vh;
}
:deep(.mono-input textarea) {
  font-family: var(--mono) !important;
  font-size: 12px !important;
}
</style>
