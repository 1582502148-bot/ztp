<script setup>
import { computed, h, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { NButton, NDropdown, NInput, NModal, NSelect, useDialog, useMessage } from 'naive-ui'
import { get, native, post, put } from '../api'
import MonacoBox from '../components/MonacoBox.vue'
import { useAppStore } from '../stores/app'

const STATUS_TYPE = { 待开局: 'default', 已拉取配置: 'info', 升级中: 'warning', 已下发配置: 'success', 传输失败: 'error' }
// 状态用纯文字着色（与型号页一致，不用胶囊标签）
const STATUS_CLASS = { 待开局: 'idle', 已拉取配置: 'info', 升级中: 'warn', 已下发配置: 'ok', 传输失败: 'err' }
const IMPORT_OPTIONS = [
  { label: '粘贴 SN 批量添加', key: 'paste' },
  { label: '从文件导入（xlsx/csv/json）', key: 'file' },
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
const dirty = ref(false)
const saving = ref(false)
const loading = ref(true)
const savedSnapshot = ref('')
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

const modelOptions = computed(() => models.value.map((m) => ({ label: m, value: m })))
const statusOptions = computed(() => [
  { label: '全部状态', value: '' },
  ...Object.keys(STATUS_TYPE).map((s) => ({ label: s, value: s })),
])
const filtered = computed(() => {
  const kw = keyword.value.toLowerCase()
  return rows.value.filter((r) => {
    if (statusFilter.value && r.status !== statusFilter.value) return false
    if (!kw) return true
    return [r.device_name, r.sn, r.model, r.config_file].some((v) => String(v || '').toLowerCase().includes(kw))
  })
})
const allChecked = computed(() => filtered.value.length > 0 && filtered.value.every((r) => selected.value.has(r._key)))
const dupNames = computed(() => {
  const seen = new Set()
  const dup = new Set()
  for (const r of rows.value) {
    if (seen.has(r.device_name)) dup.add(r.device_name)
    seen.add(r.device_name)
  }
  return dup
})

const snapshot = () => JSON.stringify(rows.value.map((r) => ({
  device_name: r.device_name, sn: r.sn, model: r.model,
  config_file: r.config_file, version_file: r.version_file, patch_file: r.patch_file,
})))
function markDirty() {
  dirty.value = savedSnapshot.value !== '' && snapshot() !== savedSnapshot.value
}

async function load() {
  loading.value = true
  try {
    const data = await get('/api/devices')
    rows.value = (data.devices || []).map((d) => ({ ...d, _key: nextKey() }))
    models.value = data.models || []
    missing.value = data.missing || { config: 0, version: 0 }
    configDir.value = data.config_dir || ''
    selected.value = new Set()
    savedSnapshot.value = snapshot()
    dirty.value = false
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

function toggleAll() {
  const next = new Set(selected.value)
  if (allChecked.value) filtered.value.forEach((r) => next.delete(r._key))
  else filtered.value.forEach((r) => next.add(r._key))
  selected.value = next
}
function toggleOne(key) {
  const next = new Set(selected.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  selected.value = next
}

function onSnBlur(row) {
  // SN 归一化 + 未填配置时按 SN 自动匹配（与 v1 on_sn_changed 一致）
  row.sn = String(row.sn || '').toUpperCase().replace(/:/g, '').replace(/-/g, '')
  markDirty()
}

async function save() {
  if (dupNames.size) {
    message.error(`设备名称重复：${[...dupNames].join('、')}`)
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
  return new Promise((resolve) => {
    let settled = false
    const finish = (ok) => {
      if (settled) return
      settled = true
      dlg.destroy()
      resolve(ok)
    }
    const dlg = dialog.warning({
      title: '设备表有未保存的修改',
      content: '直接离开会丢掉刚才添加或修改的设备。要保存后再离开吗？',
      maskClosable: false,
      closeOnEsc: false,
      action: () => h('div', { class: 'leave-actions' }, [
        h(NButton, { size: 'small', quaternary: true, onClick: () => finish(false) }, () => '取消'),
        h(NButton, { size: 'small', secondary: true, onClick: () => finish(true) }, () => '不保存，直接离开'),
        h(NButton, {
          size: 'small',
          type: 'primary',
          loading: saving.value,
          onClick: async () => {
            if (await save()) finish(true)
          },
        }, () => '保存并离开'),
      ]),
      onClose: () => finish(false),
    })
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
    const blob = new Blob([res.content], { type: 'text/csv;charset=utf-8' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = res.filename || '设备导入模板.csv'
    a.click()
    URL.revokeObjectURL(a.href)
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
    if (!fresh.length) message.warning('configuration 里的配置都已存在设备表中，无需新增')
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
  app.setLeaveGuard(confirmLeave)
})
onBeforeUnmount(() => app.clearLeaveGuard())
</script>

<template>
  <div class="page">
    <section class="card">
      <div class="row" style="flex-wrap: wrap; margin-bottom: 10px">
        <n-input v-model:value="keyword" size="small" placeholder="搜索设备 / SN / 配置文件" clearable style="width: 230px" />
        <n-select v-model:value="statusFilter" :options="statusOptions" size="small" style="width: 130px" />
        <div class="grow" />
        <n-button size="small" type="primary" @click="addRow">+ 添加设备</n-button>
        <n-button size="small" secondary :loading="scanning" @click="scanConfig">扫描 configuration</n-button>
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

      <div class="dev-table">
        <div class="dev-row head">
          <span class="chk"><input type="checkbox" :checked="allChecked" @change="toggleAll" /></span>
          <span>设备名称</span><span>SN 序列号</span><span>设备型号</span>
          <span>配置文件</span><span>版本文件</span><span>补丁文件</span><span>状态</span><span>操作</span>
        </div>
        <div v-if="!filtered.length" class="pf-empty">
          {{ rows.length ? '没有匹配的设备' : '设备表为空——点击「添加设备」或「批量导入」' }}
        </div>
        <div v-for="r in filtered" :key="r._key" class="dev-row" :class="{ checked: selected.has(r._key) }">
          <span class="chk"><input type="checkbox" :checked="selected.has(r._key)" @change="toggleOne(r._key)" /></span>
          <n-input v-model:value="r.device_name" size="tiny" placeholder="设备名" @update:value="markDirty" />
          <n-input v-model:value="r.sn" size="tiny" class="sn-input" placeholder="SN" :title="r.sn" @blur="onSnBlur(r)" @update:value="markDirty" />
          <n-select
            v-model:value="r.model"
            :options="modelOptions"
            size="tiny"
            filterable
            placeholder="选型号"
            @update:value="markDirty"
          />
          <span class="cell-file">
            <n-input v-model:value="r.config_file" size="tiny" placeholder="SN.cfg" @update:value="markDirty" />
            <span v-if="r.config_missing" class="miss-text err">缺失配置</span>
          </span>
          <span class="cell-file">
            <n-input v-model:value="r.version_file" size="tiny" placeholder="可留空" @update:value="markDirty" />
            <span v-if="r.version_missing" class="miss-text warn">缺失版本</span>
          </span>
          <n-input v-model:value="r.patch_file" size="tiny" placeholder="可留空" @update:value="markDirty" />
          <span class="status-text" :class="STATUS_CLASS[r.status] || 'idle'">{{ r.status }}</span>
          <span class="ops-cell">
            <button class="link-btn" type="button" title="在线编辑该设备的配置文件" @click="openConfig(r)">配置</button>
            <button class="link-btn danger" type="button" @click="removeRows([r])">删除</button>
          </span>
        </div>
      </div>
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

    <n-modal v-model:show="scanOpen" preset="card" title="扫描 configuration 自动建设备" style="width: 560px">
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
.dev-table {
  border: 1px solid var(--line-soft);
  border-radius: 10px;
  overflow-x: auto;
}
/* 列宽/行高与「型号」页表格保持同一套度量，两个资产页看起来才是一致的 */
.dev-row {
  display: grid;
  grid-template-columns: 36px minmax(110px, 1.1fr) minmax(155px, 1.45fr) minmax(90px, 0.9fr) minmax(165px, 1.5fr) minmax(140px, 1.3fr) minmax(90px, 0.8fr) 78px 90px;
  gap: 10px;
  align-items: center;
  padding: 8px 12px;
  border-bottom: 1px dashed var(--line-soft);
  font-size: 12px;
  min-width: 1180px;
}
/* 列多、SN 又长：编辑框字号调小，SN 列右对齐让尾部（后 6 位）默认可见 */
.dev-row :deep(.n-input__input-el) {
  font-size: 11px;
  font-family: var(--mono);
}
.sn-input :deep(.n-input__input-el) {
  text-align: right;
}
.dev-row.head {
  background: var(--elev-2);
  color: var(--text-faint);
  font-size: 11px;
  border-bottom: 1px solid var(--line);
}
.dev-row.checked {
  background: var(--brand-soft);
}
.chk {
  display: flex;
  align-items: center;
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
.leave-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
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
.link-btn.danger {
  color: var(--err);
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
</style>
