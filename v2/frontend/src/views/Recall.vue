<script setup>
import { computed, onMounted, ref } from 'vue'
import { NButton, NInput, NInputNumber, NModal, NSelect, NSwitch, NTag, useMessage } from 'naive-ui'
import DataGrid from '../components/DataGrid.vue'
import DiffBox from '../components/DiffBox.vue'
import Icon from '../components/Icon.vue'
import { get, post, put } from '../api'
import { useAppStore } from '../stores/app'
import { useEventsTick } from '../composables/useEventsTick'

const app = useAppStore()
const message = useMessage()

const COLUMNS = [
  { key: 'device_name', label: '设备名称', width: 'minmax(110px, 1fr)' },
  { key: 'base', label: '基础配置', width: 'minmax(150px, 1.25fr)' },
  { key: 'ip', label: '管理IP', width: 'minmax(126px, 1fr)' },
  { key: 'user', label: 'SSH账号', width: 'minmax(104px, 0.85fr)' },
  { key: 'pwd', label: 'SSH密码', width: 'minmax(118px, 0.95fr)' },
  { key: 'result', label: '比对结果', width: 'minmax(108px, 0.95fr)' },
  { key: 'ops', label: '操作', width: '84px' },
]

const devices = ref([])
const commands = ref(['dis cur', 'dis version', 'dis dev man', 'dis ll ne l'])
const totalTimeout = ref(120)
const readTimeout = ref(8)
const concurrency = ref(10)
// 管理 IP 的「优先接口」：从下发配置解析到多个三层口地址时，按这个倾向挑一个
const ipPrefer = ref('auto')
const IP_PREFER_OPTIONS = [
  { label: '自动（管理口 > Vlan-interface1 > loopback > 其他）', value: 'auto' },
  { label: '优先 MGT 管理口（M-GE / M-Gigabit / OOB）', value: 'mgt' },
  { label: '优先 Vlan-interface1', value: 'vlan1' },
  { label: '优先 LoopBack', value: 'loopback' },
  { label: '优先其他 Vlan-interface', value: 'vlan' },
]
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
    ipPrefer.value = data.ip_prefer || 'auto'
    running.value = !!data.running
    outDir.value = data.out_dir || ''
  } catch (e) {
    message.error(`读取回采配置失败：${e.message}`)
  }
}

async function saveSettings() {
  const res = await put('/api/recall/settings', {
    commands: cmdText.value.split('\n').map((s) => s.trim()).filter(Boolean),
    total_timeout: totalTimeout.value, read_timeout: readTimeout.value, concurrency: concurrency.value,
    ip_prefer: ipPrefer.value,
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

// 批量：把下发的配置文件里能解析出的账号/密码/管理IP 一次填到所有设备
async function extractAll() {
  if (!devices.value.length) {
    message.warning('设备表为空')
    return
  }
  await saveSettings()
  extracting.value = true
  let ok = 0
  let ip = 0
  try {
    for (const d of devices.value) {
      try {
        const res = await post('/api/recall/extract', { device: d.device_name })
        if (res.ok) {
          ok += 1
          if (res.updated && res.updated.ip) ip += 1
        }
      } catch (e) { /* 单台失败继续下一台 */ }
    }
    message[ok ? 'success' : 'warning'](`已从下发配置提取 ${ok}/${devices.value.length} 台的凭据，其中 ${ip} 台带管理IP`)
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

function diffSummary(d) {
  const r = d.result
  if (!r) return ''
  const miss = (r.missing || []).length
  const extra = (r.extra_real || []).length
  if (!miss && !extra) return '配置一致'
  return `漏刷 ${miss} · 多余 ${extra}`
}

// 只订阅回采相关桶：进度事件合并 500ms 后刷新一次
useEventsTick(['recall', 'autorecall'], () => {
  load()
  loadAuto()
}, { wait: 500 })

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
          <Icon name="download" :size="13" style="margin-right: 4px" />从下发配置提取凭据与管理IP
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
              <label>管理IP 优先接口（提取时从下发配置的多个三层口里挑一个）</label>
              <n-select v-model:value="ipPrefer" size="small" :options="IP_PREFER_OPTIONS" />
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
      <DataGrid
        :columns="COLUMNS"
        :rows="devices"
        row-key="device_name"
        selectable
        check-width="30px"
        :selected="selected"
        empty="暂无设备，请先在「设备」页添加设备或导入表格。"
        min-width="1060px"
        @update:selected="selected = $event"
      >
        <template #cell-device_name="{ row }">
          <span class="dev-name">
            <span class="ellipsis" :title="row.device_name">{{ row.device_name }}</span>
            <span class="faint small ellipsis">{{ row.state || '待回采' }}</span>
          </span>
        </template>
        <template #cell-base="{ row }">
          <span class="faint small ellipsis" :title="`${row.sn || ''} ${row.model || ''}`">
            {{ row.sn || '—' }} · {{ row.model || '—' }}
          </span>
        </template>
        <template #cell-ip="{ row }">
          <n-input v-model:value="row.ip" size="tiny" placeholder="管理IP" @blur="saveDevice(row)" />
        </template>
        <template #cell-user="{ row }">
          <n-input v-model:value="row.user" size="tiny" placeholder="账号" @blur="saveDevice(row)" />
        </template>
        <template #cell-pwd="{ row }">
          <n-input
            :value="pwdValue(row)"
            :type="pwdShown[row.device_name] ? 'text' : 'password'"
            size="tiny"
            placeholder="密码"
            @update:value="(v) => { pwdDraft[row.device_name] = v }"
            @blur="saveDevice(row)"
          >
            <template #suffix>
              <button
                class="eye-btn"
                type="button"
                :title="pwdShown[row.device_name] ? '隐藏密码' : '查看密码'"
                @mousedown.prevent
                @click="togglePwd(row)"
              >
                <Icon :name="pwdShown[row.device_name] ? 'eye-off' : 'eye'" :size="13" />
              </button>
            </template>
          </n-input>
        </template>
        <template #cell-result="{ row }">
          <span class="diff-cell">
            <button v-if="row.result" class="link-btn" type="button" @click="openDiff(row)">{{ diffSummary(row) }}</button>
            <span v-else class="faint small">—</span>
          </span>
        </template>
        <template #cell-ops="{ row }">
          <span class="ops">
            <button class="link-btn" type="button" title="从下发配置提取 SSH 凭据与管理IP" @click="extractCreds(row)">提取</button>
            <button class="link-btn" type="button" @click="openDiff(row)">Diff</button>
          </span>
        </template>
      </DataGrid>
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
.dev-name {
  display: flex;
  flex-direction: column;
  gap: 2px;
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
