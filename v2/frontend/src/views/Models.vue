<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { NButton, NDrawer, NDrawerContent, NInput, NSelect, useDialog, useMessage } from 'naive-ui'
import Icon from '../components/Icon.vue'
import { get, native, post, put } from '../api'
import { useAppStore } from '../stores/app'
import { renderCommand, validateModel } from '../utils/modelValidate'
import { confirmUnsaved } from '../utils/leaveConfirm'

const EMPTY = {
  series: '', default_version: '', default_patch: '',
  upgrade_command: 'boot-loader file flash:/{ipe} main',
  upgrade_with_patch_command: 'boot-loader file flash:/{ipe} patch flash:/{patch} main',
  patch_command: 'install activate patch flash:/{patch} all main',
  reboot_command: 'reboot force', commit_command: 'install commit',
}
const COMMAND_FIELDS = [
  { key: 'upgrade_command', label: '升级命令', tags: ['{ipe}'] },
  { key: 'upgrade_with_patch_command', label: '升级+补丁命令', tags: ['{ipe}', '{patch}'] },
  { key: 'patch_command', label: '补丁命令', tags: ['{patch}'] },
]

const app = useAppStore()
const message = useMessage()
const dialog = useDialog()

const models = ref({})
const keyword = ref('')
const seriesFilter = ref('')
const selected = ref(new Set())
const dirty = ref(false)
const saving = ref(false)
const loading = ref(true)
const drawerOpen = ref(false)
const editingName = ref('')
const isNew = ref(false)
const draft = reactive({ ...EMPTY })
const importInput = ref(null)
const draftSnapshot = ref('')
let removeLeaveGuard = null
const draftState = computed(() => validateModel(editingName.value, draft))
const draftDirty = computed(() =>
  draftSnapshot.value !== '' &&
  draftSnapshot.value !== JSON.stringify({ name: editingName.value, ...draft }),
)
const previewVersion = computed(() => draft.default_version || '')
const previewPatch = computed(() => draft.default_patch || '')

const names = computed(() => Object.keys(models.value).sort())
const seriesOptions = computed(() => {
  const set = new Set(Object.values(models.value).map((m) => m.series).filter(Boolean))
  return [{ label: '全部系列', value: '' }, ...[...set].map((s) => ({ label: s, value: s }))]
})
const filtered = computed(() => {
  const kw = keyword.value.toLowerCase()
  return names.value.filter((n) => {
    const m = models.value[n]
    if (seriesFilter.value && m.series !== seriesFilter.value) return false
    if (!kw) return true
    return [n, m.series, m.default_version, m.default_patch].some((v) => String(v || '').toLowerCase().includes(kw))
  })
})
const allChecked = computed(() => filtered.value.length > 0 && filtered.value.every((n) => selected.value.has(n)))

async function load() {
  loading.value = true
  try {
    const data = await get('/api/models')
    models.value = data.models || {}
    dirty.value = false
    selected.value = new Set()
  } catch (e) {
    message.error(`读取型号库失败：${e.message}`)
  } finally {
    loading.value = false
  }
}

function toggleAll() {
  const next = new Set(selected.value)
  if (allChecked.value) filtered.value.forEach((n) => next.delete(n))
  else filtered.value.forEach((n) => next.add(n))
  selected.value = next
}
function toggleOne(name) {
  const next = new Set(selected.value)
  if (next.has(name)) next.delete(name)
  else next.add(name)
  selected.value = next
}

function takeDraftSnapshot() {
  draftSnapshot.value = JSON.stringify({ name: editingName.value, ...draft })
}
function openEdit(name) {
  isNew.value = false
  editingName.value = name
  Object.assign(draft, EMPTY, models.value[name] || {})
  takeDraftSnapshot()
  drawerOpen.value = true
}
function openNew() {
  isNew.value = true
  editingName.value = ''
  Object.assign(draft, EMPTY, { series: seriesFilter.value || 'H3C' })
  takeDraftSnapshot()
  drawerOpen.value = true
}
function applyDraft() {
  const { errors } = draftState.value
  if (errors.length) {
    message.error(errors[0])
    return
  }
  const name = editingName.value.trim()
  if (!name) {
    message.error('型号名称不能为空')
    return
  }
  if (isNew.value && models.value[name]) {
    message.error(`型号 ${name} 已存在，请换个名称或直接编辑`)
    return
  }
  models.value = { ...models.value, [name]: { ...draft } }
  dirty.value = true
  drawerOpen.value = false
  takeDraftSnapshot()
  message.success(isNew.value ? `已添加 ${name}（记得保存）` : `已更新 ${name}（记得保存）`)
}

function closeDrawer() {
  if (!draftDirty.value) {
    drawerOpen.value = false
    return
  }
  dialog.warning({
    title: '放弃未应用的修改？',
    content: '抽屉里的修改还没「应用到列表」，关闭后将丢失。',
    positiveText: '放弃修改',
    negativeText: '继续编辑',
    onPositiveClick: () => {
      drawerOpen.value = false
    },
  })
}

function removeNames(list) {
  if (!list.length) return
  dialog.warning({
    title: `删除 ${list.length} 个型号？`,
    content: list.length <= 3 ? `将删除：${list.join('、')}（保存配置后才真正落盘）` : '删除后在保存配置前仍可通过重新加载恢复。',
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: () => {
      const next = { ...models.value }
      list.forEach((n) => delete next[n])
      models.value = next
      selected.value = new Set()
      dirty.value = true
      message.success(`已删除 ${list.length} 个型号（记得保存）`)
    },
  })
}

async function restoreDefaults() {
  try {
    const res = await post('/api/models/restore-defaults')
    message[res.ok ? 'success' : 'error'](res.message)
    if (res.ok) {
      models.value = res.models
      dirty.value = false
      await app.refreshOverview()
    }
  } catch (e) {
    message.error(e.message)
  }
}

function insertTag(field, tag) {
  draft[field] = `${draft[field] || ''} ${tag}`.trim()
}

async function save() {
  saving.value = true
  try {
    const res = await put('/api/models', { models: models.value })
    message[res.ok ? 'success' : 'error'](res.message)
    if (res.ok) {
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

// 型号表的改动能直接保存；抽屉里未「应用到列表」的草稿无法自动落盘，只给两个选项
function confirmLeave() {
  const tableDirty = dirty.value
  const draftLeft = drawerOpen.value && draftDirty.value
  if (!tableDirty && !draftLeft) return Promise.resolve(true)
  return confirmUnsaved({
    dialog,
    title: '型号库有未保存的修改',
    content: draftLeft && tableDirty
      ? '型号表有未保存的改动，抽屉里还有未应用到列表的编辑，直接离开都会丢失。'
      : draftLeft
        ? '抽屉里的修改还没「应用到列表」，直接离开会丢失。'
        : '直接离开会丢掉刚才对型号库的修改。要保存后再离开吗？',
    save: tableDirty ? () => save() : undefined,
  })
}

async function importModels() {
  const bridge = native()
  if (bridge && bridge.pick_file) {
    const path = await bridge.pick_file('选择型号文件', '型号文件 (*.xlsx;*.csv;*.json)\0*.xlsx;*.csv;*.json\0')
    if (!path) return
    const res = await post('/api/models/import', { path })
    message[res.ok ? 'success' : 'error'](res.message)
    if (res.ok) {
      models.value = res.models
      await app.refreshOverview()
    }
  } else {
    importInput.value?.click()
  }
}
function onBrowserImport(ev) {
  const file = ev.target.files?.[0]
  if (!file) return
  const reader = new FileReader()
  reader.onload = async () => {
    try {
      const data = JSON.parse(reader.result)
      const next = { ...models.value }
      let imported = 0
      let skipped = 0
      for (const [name, info] of Object.entries(data)) {
        if (next[name]) skipped += 1
        else {
          next[name] = { ...EMPTY, ...info }
          imported += 1
        }
      }
      models.value = next
      dirty.value = true
      message.success(`已读入 ${imported} 个型号，跳过 ${skipped} 个（浏览器模式仅支持 JSON，记得保存）`)
    } catch (e) {
      message.error(`JSON 解析失败：${e.message}`)
    }
  }
  reader.readAsText(file)
  ev.target.value = ''
}

async function exportModels() {
  const bridge = native()
  if (bridge && bridge.save_file) {
    const path = await bridge.save_file('导出型号库', `models_${new Date().toISOString().slice(0, 10)}.xlsx`,
      'Excel (*.xlsx)\0*.xlsx\0CSV (*.csv)\0*.csv\0JSON (*.json)\0*.json\0')
    if (!path) return
    const res = await post('/api/models/export', { path })
    message[res.ok ? 'success' : 'error'](res.message)
  } else {
    const blob = new Blob([JSON.stringify(models.value, null, 2)], { type: 'application/json' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `models_${new Date().toISOString().slice(0, 10)}.json`
    a.click()
    URL.revokeObjectURL(a.href)
    message.success('已导出 JSON（浏览器模式）')
  }
}

async function saveTemplate() {
  const bridge = native()
  let path = ''
  if (bridge && bridge.save_file) {
    path = await bridge.save_file('保存型号导入模板', '型号导入模板.csv', 'CSV 模板 (*.csv)\0*.csv\0')
    if (!path) return
  }
  const res = await post('/api/models/template', path ? { path } : {})
  if (res.content) {
    const blob = new Blob([res.content], { type: 'text/csv;charset=utf-8' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = res.filename || '型号导入模板.csv'
    a.click()
    URL.revokeObjectURL(a.href)
    message.success('已下载型号导入模板')
    return
  }
  message[res.ok ? 'success' : 'error'](res.message || '模板生成失败')
}

onMounted(() => {
  load()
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
      <div class="row" style="flex-wrap: wrap; margin-bottom: 12px">
        <n-input v-model:value="keyword" size="small" placeholder="搜索型号 / 版本 / 补丁" clearable style="width: 230px" />
        <n-select v-model:value="seriesFilter" :options="seriesOptions" size="small" style="width: 140px" />
        <div class="grow" />
        <n-button size="small" type="primary" @click="openNew">+ 添加型号</n-button>
        <n-button size="small" secondary @click="importModels">导入</n-button>
        <n-button size="small" secondary @click="exportModels">导出</n-button>
        <n-button size="small" secondary @click="saveTemplate">导入模板</n-button>
        <n-button size="small" quaternary title="把默认型号库里缺失的型号补回来（不覆盖已修改的）" @click="restoreDefaults">
          恢复默认
        </n-button>
        <n-button size="small" secondary type="error" :disabled="!selected.size" @click="removeNames([...selected])">
          删除选中{{ selected.size ? ` (${selected.size})` : '' }}
        </n-button>
        <n-button size="small" :type="dirty ? 'primary' : 'default'" :secondary="!dirty" :loading="saving" @click="save">
          保存配置{{ dirty ? ' ●' : '' }}
        </n-button>
      </div>

      <div class="model-table">
        <div class="model-row head">
          <span class="chk"><input type="checkbox" :checked="allChecked" @change="toggleAll" /></span>
          <span>型号名称</span><span>系列</span><span>默认版本</span><span>默认补丁</span><span>操作</span>
        </div>
        <div v-if="!filtered.length" class="pf-empty">
          {{ keyword || seriesFilter ? '没有匹配的型号' : '型号库为空——点击「添加型号」或「导入」' }}
        </div>
        <div
          v-for="n in filtered"
          :key="n"
          class="model-row"
          :class="{ checked: selected.has(n) }"
          @dblclick="openEdit(n)"
        >
          <span class="chk" @click.stop><input type="checkbox" :checked="selected.has(n)" @change="toggleOne(n)" /></span>
          <span class="model-name ellipsis" :title="n" @click="openEdit(n)">{{ n }}</span>
          <span class="muted ellipsis">{{ models[n].series || '—' }}</span>
          <span class="mono ellipsis" :title="models[n].default_version">{{ models[n].default_version || '—' }}</span>
          <span class="mono ellipsis" :title="models[n].default_patch">{{ models[n].default_patch || '—' }}</span>
          <span class="ops">
            <button class="link-btn" type="button" @click="openEdit(n)">编辑</button>
            <button class="link-btn danger" type="button" @click="removeNames([n])">删除</button>
          </span>
        </div>
      </div>
      <div class="faint small" style="margin-top: 10px">
        共 {{ names.length }} 个型号 · 点击型号名或双击行打开编辑抽屉 · 修改后记得点「保存配置」落盘
      </div>
    </section>

    <n-drawer
      :show="drawerOpen"
      :width="480"
      placement="right"
      :mask-closable="false"
      @update:show="(v) => { if (!v) closeDrawer() }"
    >
      <n-drawer-content :title="isNew ? '添加型号' : `编辑型号 · ${editingName}`" closable>
        <div class="drawer-form">
          <div class="df-row">
            <label>型号名称</label>
            <n-input v-model:value="editingName" size="small" :disabled="!isNew" placeholder="如 H3C S5560" />
          </div>
          <div class="df-row">
            <label>系列</label>
            <n-input v-model:value="draft.series" size="small" placeholder="如 H3C / H3C 防火墙" />
          </div>
          <div class="df-row">
            <label>默认版本文件</label>
            <n-input v-model:value="draft.default_version" size="small" placeholder="如 S5560-CMW710-Rxxxx.ipe" />
          </div>
          <div class="df-row">
            <label>默认补丁文件</label>
            <n-input v-model:value="draft.default_patch" size="small" placeholder="可留空" />
          </div>

          <div v-for="f in COMMAND_FIELDS" :key="f.key" class="df-block">
            <div class="row" style="justify-content: space-between; margin-bottom: 5px">
              <label>{{ f.label }}</label>
              <span>
                <button
                  v-for="t in f.tags"
                  :key="t"
                  class="tag-btn"
                  type="button"
                  :title="`插入 ${t}`"
                  @click="insertTag(f.key, t)"
                >{{ t }}</button>
              </span>
            </div>
            <n-input v-model:value="draft[f.key]" type="textarea" size="small" :rows="2" class="mono-input" />
            <div v-if="draft[f.key]" class="cmd-preview" :class="{ bad: draftState.errors.length }">
              <span class="preview-label">预览</span>
              <span class="mono">{{ renderCommand(draft[f.key], previewVersion, previewPatch) }}</span>
            </div>
          </div>

          <div class="df-row">
            <label>重启命令</label>
            <n-input v-model:value="draft.reboot_command" size="small" />
          </div>
          <div class="df-row">
            <label>提交命令</label>
            <n-input v-model:value="draft.commit_command" size="small" />
          </div>

          <div class="faint small" style="margin-top: 8px">
            {ipe} 会被替换成设备的版本文件名，{patch} 替换成补丁文件名；介质路径 flash:/ 与 cfa0:/ 按设备系列区分。
          </div>

          <div v-if="draftState.errors.length" class="msg-list">
            <div v-for="e in draftState.errors" :key="e" class="msg err">{{ e }}</div>
          </div>
          <div v-else-if="draftState.warnings.length" class="msg-list">
            <div v-for="w in draftState.warnings" :key="w" class="msg warn">{{ w }}</div>
          </div>

          <div class="row" style="margin-top: 16px; justify-content: flex-end">
            <n-button size="small" quaternary @click="closeDrawer">取消</n-button>
            <n-button size="small" type="primary" :disabled="draftState.errors.length > 0" @click="applyDraft">
              {{ isNew ? '添加' : '应用到列表' }}
            </n-button>
          </div>
        </div>
      </n-drawer-content>
    </n-drawer>
    <input ref="importInput" type="file" accept=".json" style="display: none" @change="onBrowserImport" />
  </div>
</template>

<style scoped>
.model-table {
  border: 1px solid var(--line-soft);
  border-radius: 10px;
  overflow: hidden;
}
.model-row {
  display: grid;
  grid-template-columns: 36px minmax(0, 1.2fr) minmax(0, 0.8fr) minmax(0, 1.5fr) minmax(0, 1.5fr) 96px;
  gap: 10px;
  align-items: center;
  padding: 8px 12px;
  border-bottom: 1px dashed var(--line-soft);
  font-size: 12px;
  cursor: default;
}
.model-row:last-child {
  border-bottom: none;
}
.model-row.head {
  background: var(--elev-2);
  color: var(--text-faint);
  font-size: 11px;
  border-bottom: 1px solid var(--line);
}
.model-row:not(.head):hover {
  background: var(--hover);
}
.model-row.checked {
  background: var(--brand-soft);
}
.chk {
  display: flex;
  align-items: center;
}
.model-name {
  color: var(--brand);
  cursor: pointer;
  font-weight: 500;
}
.ops {
  display: flex;
  gap: 10px;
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
.drawer-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.df-row {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.df-row label,
.df-block label {
  font-size: 12px;
  color: var(--text-dim);
}
.df-block {
  display: flex;
  flex-direction: column;
}
.tag-btn {
  font-family: var(--mono);
  font-size: 11px;
  padding: 1px 8px;
  margin-left: 5px;
  border-radius: 6px;
  border: 1px solid var(--line);
  background: var(--elev-2);
  color: var(--brand);
}
.tag-btn:hover {
  background: var(--brand-soft);
}
:deep(.mono-input textarea) {
  font-family: var(--mono) !important;
  font-size: 12px !important;
}
.cmd-preview {
  display: flex;
  gap: 8px;
  align-items: baseline;
  margin-top: 5px;
  padding: 5px 9px;
  border-radius: 7px;
  background: var(--bg-soft);
  border: 1px dashed var(--line-soft);
  font-size: 11px;
  color: var(--text-dim);
  word-break: break-all;
}
.preview-label {
  flex: none;
  color: var(--text-faint);
  font-size: 10px;
}
.msg-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 10px;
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
</style>
