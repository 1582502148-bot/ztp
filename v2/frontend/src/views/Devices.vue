<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { NButton, NDropdown, NInput, NModal, NSelect, useDialog, useMessage } from 'naive-ui'
import DataGrid from '../components/DataGrid.vue'
import MonacoBox from '../components/MonacoBox.vue'
import { get, native, post, put } from '../api'
import { useAppStore } from '../stores/app'
import { useDirty } from '../composables/useDirty'
import { STATUS_CLASS, STATUS_ORDER } from '../constants/status'
import { downloadBlob } from '../utils/download'
import { confirmUnsaved } from '../utils/leaveConfirm'

const IMPORT_OPTIONS = [
  { label: '粘贴 SN 批量添加', key: 'paste' },
  { label: '从文件导入（xlsx/csv/json）', key: 'file' },
]

const DEVICE_COLUMNS = [
  { key: 'device_name', label: '设备名称', width: 'minmax(110px, 1.1fr)' },
  { key: 'sn', label: 'SN 序列号', width: 'minmax(155px, 1.45fr)' },
  { key: 'model', label: '设备型号', width: 'minmax(90px, 0.9fr)' },
  { key: 'config_file', label: '配置文件', width: 'minmax(165px, 1.5fr)' },
  { key: 'version_file', label: '版本文件', width: 'minmax(140px, 1.3fr)' },
  { key: 'patch_file', label: '补丁文件', width: 'minmax(90px, 0.8fr)' },
  { key: 'status', label: '状态', width: '78px' },
  { key: 'ops', label: '操作', width: '90px' },
]

const app = useAppStore()
const message = useMessage()
const dialog = useDialog()

const rows = ref([])
const models = ref([])
const missing = ref({ config: 0, version: 0 })
const configDir = ref('')
const keyword = ref('')
const statusFilter = ref('')
const selected = ref(new Set())
const saving = ref(false)
const loading = ref(true)
const pasteOpen = ref(false)
const pasteText = ref('')
const pasteModel = ref('')
const serverErrors = ref([])
const cfgOpen = ref(false)
const cfgFile = ref('')
const cfgPath = ref('')
const cfgContent = ref('')
const cfgLoading = ref(false)
const cfgSaving = ref(false)
// 扫描 configuration：目录里的 cfg 文件名（去后缀）就是 SN，表里已有的自动跳过
const scanOpen = ref(false)
const scanning = ref(false)
const scanItems = ref([])
const scanDir = ref('')
const scanSkipped = ref(0)
const scanModel = ref('')

let keySeq = 0
const nextKey = () => `k${++keySeq}`
let removeLeaveGuard = null

const modelOptions = computed(() => models.value.map((m) => ({ label: m, value: m })))
const statusOptions = computed(() => [
  { label: '全部状态', value: '' },
  ...STATUS_ORDER.map((s) => ({ label: s, value: s })),
])
const filtered = computed(() => {
  const kw = keyword.value.toLowerCase()
  return rows.value.filter((r) => {
    if (statusFilter.value && r.status !== statusFilter.value) return false
    if (!kw) return true
    return [r.device_name, r.sn, r.model, r.config_file].some((v) => String(v || '').toLowerCase().includes(kw))
  })
})
const dupNames = computed(() => {
  const seen = new Set()
  const dup = new Set()
  for (const r of rows.value) {
    // 空名行（刚点「添加设备」还没填）不算重复，否则连点两次就保存不了
    const name = String(r.device_name || '').trim()
    if (!name) continue
    if (seen.has(name)) dup.add(name)
    seen.add(name)
  }
  return dup
})

const snapshot = () => JSON.stringify(rows.value.map((r) => ({
  device_name: r.device_name, sn: r.sn, model: r.model,
  config_file: r.config_file, version_file: r.version_file, patch_file: r.patch_file,
})))
const { dirty, mark: markDirty, reset: resetDirty } = useDirty(snapshot)

async function load() {
  loading.value = true
  try {
    const data = await get('/api/devices')
    rows.value = (data.devices || []).map((d) => ({ ...d, _key: nextKey() }))
    models.value = data.models || []
    missing.value = data.missing || { config: 0, version: 0 }
    configDir.value = data.config_dir || ''
    selected.value = new Set()
    resetDirty()
    serverErrors.value = []
  } catch (e) {
    message.error(`读取设备表失败：${e.message}`)
  } finally {
    loading.value = false
  }
}

function addRow() {
  rows.value.unshift({
    _key: nextKey(), key: '', device_name: '', sn: '', model: models.value[0] || '',
    config_file: '', version_file: '', patch_file: '', status: '待开局',
    config_missing: true, version_missing: false, _new: true,
  })
  markDirty()
}

function removeRows(list) {
  if (!list.length) return
  dialog.warning({
    title: `删除 ${list.length} 台设备？`,
    content: '只从设备表移除，不会删除磁盘上的配置/版本文件（保存后生效）。',
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: () => {
      const keys = new Set(list.map((r) => r._key))
      rows.value = rows.value.filter((r) => !keys.has(r._key))
      selected.value = new Set()
      markDirty()
      message.success(`已删除 ${list.length} 台（记得保存）`)
    },
  })
}

function onSnBlur(row) {
  // SN 归一化 + 未填配置时按 SN 自动匹配（与 v1 on_sn_changed 一致）
  row.sn = String(row.sn || '').toUpperCase().replace(/:/g, '').replace(/-/g, '')
  markDirty()
}

async function save() {
  if (dupNames.value.size) {
    message.error(`设备名称重复：${[...dupNames.value].join('、')}`)
    return false
  }
  const devices = {}
  for (const r of rows.value) {
    if (!r.device_name && !r.sn) continue
    devices[r.device_name || r.sn] = {
      device_name: r.device_name || r.sn, sn: r.sn, model: r.model,
      config_file: r.config_file, version_file: r.version_file, patch_file: r.patch_file,
    }
  }
  saving.value = true
  try {
    const res = await put('/api/devices', { devices })
    message[res.ok ? 'success' : 'error'](res.message)
    if (res.ok) {
      if (res.warnings?.length) message.warning(res.warnings[0])
      await load()
      await app.refreshOverview()
      return true
    }
    serverErrors.value = res.errors || [res.message]
    return false
  } catch (e) {
    message.error(e.message)
    return false
  } finally {
    saving.value = false
  }
}

// 切走页面时如果设备表有未保存改动，问一句再走（否则新加的设备会直接丢）
function confirmLeave() {
  if (!dirty.value) return Promise.resolve(true)
  return confirmUnsaved({
    dialog,
    title: '设备表有未保存的修改',
    content: '直接离开会丢掉刚才添加或修改的设备。要保存后再离开吗？',
    save: () => save(),
  })
}

// 导入模板：桌面模式弹保存对话框直接落盘，浏览器模式走 Blob 下载
async function saveTemplate() {
  const bridge = native()
  let path = ''
  if (bridge && bridge.save_file) {
    path = await bridge.save_file('保存设备导入模板', '设备导入模板.csv', 'CSV 模板 (*.csv)\0*.csv\0')
    if (!path) return
  }
  const res = await post('/api/devices/template', path ? { path } : {})
  if (res.content) {
    downloadBlob(res.content, res.filename || '设备导入模板.csv', 'text/csv;charset=utf-8')
    message.success('已下载设备导入模板')
    return
  }
  message[res.ok ? 'success' : 'error'](res.message || '模板生成失败')
}

async function onImport(key) {
  if (key === 'paste') {
    pasteOpen.value = true
    return
  }
  const bridge = native()
  if (!bridge || !bridge.pick_file) {
    message.warning('文件导入需要桌面模式；浏览器调试请用「粘贴 SN」')
    return
  }
  const path = await bridge.pick_file('选择设备文件', '设备文件 (*.xlsx;*.csv;*.json)\0*.xlsx;*.csv;*.json\0')
  if (!path) return
  const res = await post('/api/devices/import', { path })
  message[res.ok ? 'success' : 'error'](res.message)
  if (res.ok) {
    await load()
    await app.refreshOverview()
  }
}

async function applyPaste() {
  const sns = pasteText.value.split(/[\s,;，；\r\n]+/).map((s) => s.trim()).filter(Boolean)
  if (!sns.length) {
    message.error('请粘贴至少一个 SN')
    return
  }
  const res = await post('/api/devices/batch', { sns, model: pasteModel.value })
  message[res.ok ? 'success' : 'error'](res.message)
  if (res.ok) {
    pasteOpen.value = false
    pasteText.value = ''
    await load()
    await app.refreshOverview()
  }
}

// 扫描 configuration 目录：cfg 文件名即 SN，已存在的设备直接跳过
async function scanConfig() {
  scanning.value = true
  try {
    const res = await post('/api/devices/scan-config', {})
    if (!res.ok) {
      message.error(res.message)
      return
    }
    const known = new Set(rows.value.map((r) => String(r.sn || '').toUpperCase()).filter(Boolean))
    const fresh = (res.items || []).filter((it) => !known.has(it.sn.toUpperCase()))
    scanDir.value = res.dir || ''
    scanSkipped.value = (res.items || []).length - fresh.length
    scanItems.value = fresh
    scanModel.value = ''
    scanOpen.value = true
    if (!fresh.length) message.warning('配置目录里的配置都已存在设备表中，无需新增')
  } catch (e) {
    message.error(e.message)
  } finally {
    scanning.value = false
  }
}

// 确认添加：设备名称 = SW-<SN 后 6 位>，配置文件用目录里的真实文件名，型号可留空（留空则不升级）
function applyScan() {
  const used = new Set(rows.value.map((r) => r.device_name).filter(Boolean))
  const added = scanItems.value.map((it) => {
    let name = `SW-${it.sn.slice(-6).toUpperCase()}`
    let i = 1
    while (used.has(name)) {
      i += 1
      name = `SW-${it.sn.slice(-6).toUpperCase()}_${i}`
    }
    used.add(name)
    return {
      _key: nextKey(), key: '', device_name: name, sn: it.sn,
      model: scanModel.value || '', config_file: it.file,
      version_file: '', patch_file: '', status: '待开局',
      config_missing: false, version_missing: false, _new: true,
    }
  })
  rows.value = [...added, ...rows.value]
  markDirty()
  scanOpen.value = false
  message.success(`已添加 ${added.length} 台${scanModel.value ? `（型号 ${scanModel.value}）` : '（未选型号：只下发配置，不升级）'}，记得保存配置`)
}

function openConfigDir() {
  const bridge = native()
  if (bridge && bridge.open_path) bridge.open_path(configDir.value)
  else message.info(`配置目录：${configDir.value}`)
}

// 在线编辑配置文件：读 configuration/<file> → Monaco → 写回（Ctrl+S 或按钮）
async function openConfig(row) {
  const name = (row.config_file || '').trim()
  if (!name) {
    message.warning('这台设备还没指定配置文件')
    return
  }
  cfgFile.value = name
  cfgOpen.value = true
  cfgLoading.value = true
  cfgContent.value = ''
  cfgPath.value = ''
  try {
    const res = await get(`/api/devices/config?file=${encodeURIComponent(name)}`)
    if (res.ok) {
      cfgContent.value = res.content || ''
      cfgPath.value = res.path || ''
    } else {
      message.error(res.message)
      cfgOpen.value = false
    }
  } catch (e) {
    message.error(e.message)
    cfgOpen.value = false
  } finally {
    cfgLoading.value = false
  }
}

async function saveConfig(value) {
  const text = typeof value === 'string' ? value : cfgContent.value
  cfgSaving.value = true
  try {
    const res = await put('/api/devices/config', { file: cfgFile.value, content: text })
    message[res.ok ? 'success' : 'error'](res.message)
    if (res.ok) {
      cfgContent.value = text
      await load()
    }
  } catch (e) {
    message.error(e.message)
  } finally {
    cfgSaving.value = false
  }
}

onMounted(async () => {
  await load()
  removeLeaveGuard = app.addLeaveGuard(confirmLeave)
})
onBeforeUnmount(() => {
  if (removeLeaveGuard) removeLeaveGuard()
  removeLeaveGuard = null
})
</script>

<template>
  <div class="page">
    <section class="card">
      <div class="row" style="flex-wrap: wrap; margin-bottom: 10px">
        <n-input v-model:value="keyword" size="small" placeholder="搜索设备 / SN / 配置文件" clearable style="width: 230px" />
        <n-select v-model:value="statusFilter" :options="statusOptions" size="small" style="width: 130px" />
        <div class="grow" />
        <n-button size="small" type="primary" @click="addRow">+ 添加设备</n-button>
        <n-button size="small" secondary :loading="scanning" @click="scanConfig">扫描配置目录</n-button>
        <n-dropdown :options="IMPORT_OPTIONS" trigger="click" @select="onImport">
          <n-button size="small" secondary>批量导入 ▾</n-button>
        </n-dropdown>
        <n-button size="small" secondary @click="saveTemplate">导入模板</n-button>
        <n-button size="small" secondary type="error" :disabled="!selected.size" @click="removeRows(rows.filter(r => selected.has(r._key)))">
          批量删除{{ selected.size ? ` (${selected.size})` : '' }}
        </n-button>
        <n-button size="small" :type="dirty ? 'primary' : 'default'" :secondary="!dirty" :loading="saving" @click="save">
          保存配置{{ dirty ? ' ●' : '' }}
        </n-button>
      </div>

      <div class="row small" style="margin-bottom: 10px; flex-wrap: wrap">
        <span v-if="missing.config" class="miss-sum err">缺失配置 {{ missing.config }} 台</span>
        <span v-if="missing.version" class="miss-sum warn">缺失版本 {{ missing.version }} 台</span>
        <span v-if="!missing.config && !missing.version" class="faint">磁盘资产校验通过</span>
        <button class="link-btn" type="button" @click="openConfigDir">打开 configuration 目录</button>
      </div>

      <div v-if="serverErrors.length" class="msg-list">
        <div v-for="e in serverErrors" :key="e" class="msg err">{{ e }}</div>
      </div>
      <div v-if="dupNames.size" class="msg-list">
        <div class="msg err">设备名称重复：{{ [...dupNames].join('、') }}</div>
      </div>

      <DataGrid
        class="dev-grid"
        :columns="DEVICE_COLUMNS"
        :rows="filtered"
        row-key="_key"
        selectable
        :selected="selected"
        :empty="rows.length ? '没有匹配的设备' : '设备表为空——点击「添加设备」或「批量导入」'"
        min-width="1180px"
        @update:selected="selected = $event"
      >
        <template #cell-device_name="{ row }">
          <n-input v-model:value="row.device_name" size="tiny" placeholder="设备名" @update:value="markDirty" />
        </template>
        <template #cell-sn="{ row }">
          <n-input
            v-model:value="row.sn"
            size="tiny"
            class="sn-input"
            placeholder="SN"
            :title="row.sn"
            @blur="onSnBlur(row)"
            @update:value="markDirty"
          />
        </template>
        <template #cell-model="{ row }">
          <n-select
            v-model:value="row.model"
            :options="modelOptions"
            size="tiny"
            filterable
            placeholder="选型号"
            @update:value="markDirty"
          />
        </template>
        <template #cell-config_file="{ row }">
          <span class="cell-file">
            <n-input v-model:value="row.config_file" size="tiny" placeholder="SN.cfg" @update:value="markDirty" />
            <span v-if="row.config_missing" class="miss-text err">缺失配置</span>
          </span>
        </template>
        <template #cell-version_file="{ row }">
          <span class="cell-file">
            <n-input v-model:value="row.version_file" size="tiny" placeholder="可留空" @update:value="markDirty" />
            <span v-if="row.version_missing" class="miss-text warn">缺失版本</span>
          </span>
        </template>
        <template #cell-patch_file="{ row }">
          <n-input v-model:value="row.patch_file" size="tiny" placeholder="可留空" @update:value="markDirty" />
        </template>
        <template #cell-status="{ row }">
          <span class="status-text" :class="STATUS_CLASS[row.status] || 'idle'">{{ row.status }}</span>
        </template>
        <template #cell-ops="{ row }">
          <span class="ops-cell">
            <button class="link-btn" type="button" title="在线编辑该设备的配置文件" @click="openConfig(row)">配置</button>
            <button class="link-btn danger" type="button" @click="removeRows([row])">删除</button>
          </span>
        </template>
      </DataGrid>
      <div class="faint small" style="margin-top: 10px">
        共 {{ rows.length }} 台 · 型号严格关联型号库 · SN 失焦自动归一化 · 红色「缺失配置」表示磁盘上找不到对应 .cfg/.txt
      </div>
    </section>

    <n-modal v-model:show="cfgOpen" preset="card" :title="`配置文件 · ${cfgFile || '未指定'}`" style="width: 88vw; max-width: 1200px">
      <div class="cfg-toolbar">
        <span class="faint small mono ellipsis" :title="cfgPath">{{ cfgPath }}</span>
        <div class="grow" />
        <span class="faint small">Ctrl+S 保存 · 支持查找替换与折叠</span>
        <n-button size="small" type="primary" :loading="cfgSaving" :disabled="cfgLoading" @click="saveConfig()">保存到磁盘</n-button>
      </div>
      <div v-if="cfgLoading" class="pf-empty">正在读取 {{ cfgFile }} …</div>
      <MonacoBox
        v-else
        v-model="cfgContent"
        language="comware"
        :dark="app.theme === 'dark'"
        :read-only="false"
        class="cfg-editor"
        @save="saveConfig"
      />
    </n-modal>

    <n-modal v-model:show="pasteOpen" preset="card" title="粘贴 SN 批量添加" style="width: 480px">
      <div class="df-block">
        <n-input
          v-model:value="pasteText"
          type="textarea"
          :rows="7"
          placeholder="每行一个 SN，或用空格/逗号分隔；已存在的 SN 自动跳过，配置文件按 SN 自动匹配"
        />
        <div style="margin-top: 10px">
          <n-select v-model:value="pasteModel" :options="modelOptions" size="small" clearable placeholder="统一指定型号（可留空后补）" />
        </div>
        <div class="row" style="margin-top: 14px; justify-content: flex-end">
          <n-button size="small" quaternary @click="pasteOpen = false">取消</n-button>
          <n-button size="small" type="primary" @click="applyPaste">添加</n-button>
        </div>
      </div>
    </n-modal>

    <n-modal v-model:show="scanOpen" preset="card" title="扫描配置目录自动建设备" style="width: 560px">
      <div class="scan-body">
        <div class="faint small mono ellipsis" :title="scanDir">{{ scanDir }}</div>
        <div class="row small" style="flex-wrap: wrap">
          <span>待新增 <b>{{ scanItems.length }}</b> 台</span>
          <span v-if="scanSkipped" class="faint">· 跳过 {{ scanSkipped }} 个（SN 已在设备表中）</span>
        </div>
        <div class="scan-list mono small">
          <div v-for="(it, i) in scanItems" :key="it.file" class="scan-item">
            <span class="faint">{{ i + 1 }}</span>
            <span>{{ it.sn }}</span>
            <span class="faint">→ SW-{{ it.sn.slice(-6).toUpperCase() }} / {{ it.file }}</span>
          </div>
        </div>
        <div class="df-block">
          <label>统一型号（可留空）</label>
          <n-select
            v-model:value="scanModel"
            :options="modelOptions"
            size="small"
            clearable
            placeholder="留空 = 只下发配置、不升级版本"
          />
          <div class="faint small" style="margin-top: 6px">
            设备名称取 SN 后 6 位（如 SW-L0004T），SN 取 cfg 文件名（去后缀），配置文件用真实文件名；不选型号则不做升级，直接开局
          </div>
        </div>
        <div class="row" style="justify-content: flex-end">
          <n-button size="small" quaternary @click="scanOpen = false">取消</n-button>
          <n-button size="small" type="primary" :disabled="!scanItems.length" @click="applyScan">
            添加 {{ scanItems.length }} 台
          </n-button>
        </div>
      </div>
    </n-modal>
  </div>
</template>

<style scoped>
/* 列多、SN 又长：编辑框字号调小，SN 列右对齐让尾部（后 6 位）默认可见 */
.dev-grid :deep(.n-input__input-el) {
  font-size: 11px;
  font-family: var(--mono);
}
.sn-input :deep(.n-input__input-el) {
  text-align: right;
}
.cell-file {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.ops-cell {
  display: flex;
  gap: 10px;
}
/* 状态与缺失提示都用纯文字着色（型号页不用胶囊标签） */
.status-text {
  font-size: 12px;
}
.status-text.idle {
  color: var(--text-dim);
}
.status-text.info {
  color: var(--brand);
}
.status-text.warn {
  color: var(--warn);
}
.status-text.ok {
  color: var(--ok);
}
.status-text.err {
  color: var(--err);
}
.miss-text,
.miss-sum {
  font-size: 11px;
  line-height: 1.4;
}
.miss-text.err,
.miss-sum.err {
  color: var(--err);
}
.miss-text.warn,
.miss-sum.warn {
  color: var(--warn);
}
.scan-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.scan-list {
  max-height: 240px;
  overflow-y: auto;
  border: 1px solid var(--line-soft);
  border-radius: 8px;
  padding: 6px 10px;
}
.scan-item {
  display: grid;
  grid-template-columns: 26px 200px minmax(0, 1fr);
  gap: 8px;
  padding: 3px 0;
}
.cfg-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}
.cfg-editor {
  height: 66vh;
}
</style>
