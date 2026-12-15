<script setup>
import { computed, onMounted, ref } from 'vue'
import { NButton, NInput, NModal, NTag, useMessage } from 'naive-ui'
import Icon from '../components/Icon.vue'
import MonacoBox from '../components/MonacoBox.vue'
import { get, post } from '../api'
import { useAppStore } from '../stores/app'
import { fmtDateTime } from '../utils/format'

const TABS = [
  { key: 'config', label: 'configuration', hint: '设备配置文件（.cfg / .txt），TFTP 按设备名下发' },
  { key: 'scripts', label: 'scripts', hint: '引导脚本 ztp_script.py，交换机首次启动时拉取执行' },
  { key: 'version', label: 'version', hint: '版本 .ipe 与补丁 .bin，升级阶段由脚本拉取' },
]

const app = useAppStore()
const message = useMessage()

const kind = ref('config')
const data = ref({ entries: [], dir: '', count: 0, total_size: 0 })
const keyword = ref('')
const loading = ref(true)

const previewOpen = ref(false)
const previewLoading = ref(false)
const previewName = ref('')
const previewPath = ref('')
const previewContent = ref('')
const previewLanguage = ref('comware')

const activeTab = computed(() => TABS.find((t) => t.key === kind.value) || TABS[0])
const entries = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  const list = data.value.entries || []
  return kw ? list.filter((e) => e.name.toLowerCase().includes(kw)) : list
})
const stats = computed(() => {
  const list = data.value.entries || []
  const preview = list.filter((e) => e.preview).length
  return { total: list.length, preview, size: data.value.total_size || 0 }
})

function fmtBytes(n) {
  if (!n) return '0 B'
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(2)} MB`
  return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`
}

async function load() {
  loading.value = true
  try {
    const res = await get(`/api/files?kind=${kind.value}`)
    if (res.ok) data.value = res
    else {
      data.value = { entries: [], dir: '', count: 0, total_size: 0 }
      message.error(res.message)
    }
  } catch (e) {
    message.error(`读取目录失败：${e.message}`)
  } finally {
    loading.value = false
  }
}

function switchTab(key) {
  if (kind.value === key) return
  kind.value = key
  keyword.value = ''
  load()
}

async function openDir() {
  try {
    const nativeKind = { config: 'config_dir', scripts: 'scripts_dir', version: 'version_dir' }[kind.value]
    const res = await post('/api/system/open', { kind: nativeKind })
    if (!res.ok) message.error(res.message)
  } catch (e) {
    message.error(e.message)
  }
}

async function preview(row) {
  if (!row.preview) {
    message.info(`${row.name} 是二进制文件，不在线预览，已为你打开所在目录`)
    openDir()
    return
  }
  previewName.value = row.name
  previewPath.value = ''
  previewContent.value = ''
  previewOpen.value = true
  previewLoading.value = true
  try {
    const res = await get(`/api/files/read?kind=${kind.value}&name=${encodeURIComponent(row.name)}`)
    if (res.ok) {
      previewContent.value = res.content || ''
      previewPath.value = res.path || ''
      previewLanguage.value = res.language || 'comware'
    } else {
      message.error(res.message)
      previewOpen.value = false
    }
  } catch (e) {
    message.error(e.message)
    previewOpen.value = false
  } finally {
    previewLoading.value = false
  }
}

// 复制文件名：设备配置（.cfg/.txt）只复制 SN 本身，其他类型保留完整文件名
async function copyName(row) {
  const lower = row.name.toLowerCase()
  const text = lower.endsWith('.cfg') || lower.endsWith('.txt')
    ? row.name.slice(0, -4)
    : row.name
  try {
    await navigator.clipboard.writeText(text)
    message.success(`已复制：${text}`)
  } catch (e) {
    message.error('复制失败，请检查剪贴板权限')
  }
}

async function copyContent() {
  try {
    await navigator.clipboard.writeText(previewContent.value)
    message.success('已复制文件内容')
  } catch (e) {
    message.error('复制失败，请检查剪贴板权限')
  }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <section class="card">
      <div class="row" style="flex-wrap: wrap; margin-bottom: 10px">
        <div class="tabs">
          <button
            v-for="t in TABS"
            :key="t.key"
            class="tab"
            :class="{ active: kind === t.key }"
            type="button"
            @click="switchTab(t.key)"
          >
            <Icon name="folder" :size="14" />
            {{ t.label }}
          </button>
        </div>
        <div class="grow" />
        <n-input v-model:value="keyword" size="small" placeholder="搜索文件名" clearable style="width: 200px" />
        <n-button size="small" secondary :loading="loading" @click="load">
          <template #icon><Icon name="refresh" :size="14" /></template>
          刷新
        </n-button>
        <n-button size="small" secondary @click="openDir">打开目录</n-button>
      </div>

      <div class="row small" style="flex-wrap: wrap; margin-bottom: 10px">
        <span class="faint">{{ activeTab.hint }}</span>
        <div class="grow" />
        <span class="faint mono">{{ stats.total }} 个文件 · 可预览 {{ stats.preview }} · 合计 {{ fmtBytes(stats.size) }}</span>
      </div>

      <div class="file-dir mono ellipsis" :title="data.dir">{{ data.dir || '—' }}</div>

      <div class="file-table">
        <div class="file-row head">
          <span>名称</span><span>类型</span><span>大小</span><span>修改时间</span><span>操作</span>
        </div>
        <div v-if="loading" class="pf-empty">正在读取目录…</div>
        <div v-else-if="!entries.length" class="pf-empty">
          {{ keyword ? '没有匹配的文件' : '该目录为空——可把文件直接拷进去，或用其他页面生成/导入' }}
        </div>
        <div v-for="e in entries" :key="e.name" class="file-row" :class="{ dim: !e.preview }">
          <span class="ellipsis" :title="e.name">
            <button class="file-name" type="button" @click="preview(e)">{{ e.name }}</button>
          </span>
          <span><n-tag size="tiny" :type="e.preview ? 'success' : 'default'">{{ e.label }}</n-tag></span>
          <span class="mono muted">{{ e.dir ? '—' : fmtBytes(e.size) }}</span>
          <span class="mono muted">{{ fmtDateTime(e.mtime) }}</span>
          <span class="ops">
            <button class="link-btn" type="button" @click="preview(e)">{{ e.preview ? '预览' : '仅目录' }}</button>
            <button class="link-btn" type="button" title="复制文件名" @click="copyName(e)">复制</button>
          </span>
        </div>
      </div>
      <div class="faint small" style="margin-top: 10px">
        configuration / scripts / version 就是 TFTP 实际服务的三个目录；点文件名可直接预览文本内容
      </div>
    </section>

    <n-modal
      v-model:show="previewOpen"
      preset="card"
      :title="`预览 · ${previewName}`"
      style="width: 88vw; max-width: 1200px"
    >
      <div class="row small" style="margin-bottom: 8px">
        <span class="faint mono ellipsis" :title="previewPath">{{ previewPath }}</span>
        <div class="grow" />
        <span class="faint">只读预览 · 支持 Ctrl+F 查找与折叠</span>
        <n-button size="tiny" secondary :disabled="previewLoading" @click="copyContent">复制内容</n-button>
      </div>
      <div v-if="previewLoading" class="pf-empty">正在读取 {{ previewName }} …</div>
      <MonacoBox
        v-else
        v-model="previewContent"
        :language="previewLanguage"
        :dark="app.dark"
        :read-only="true"
        :minimap="false"
        class="file-editor"
      />
    </n-modal>
  </div>
</template>

<style scoped>
.tabs {
  display: flex;
  gap: 6px;
}
.tab {
  height: 28px;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 0 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--elev-2);
  color: var(--text-dim);
  font-size: 12px;
  font-family: var(--mono);
}
.tab:hover {
  border-color: var(--text-faint);
  color: var(--text);
}
.tab.active {
  background: var(--brand-soft);
  border-color: color-mix(in srgb, var(--brand) 55%, var(--line));
  color: var(--brand);
  font-weight: 600;
}
.file-dir {
  font-size: 11px;
  color: var(--text-faint);
  padding: 0 2px 8px;
}
.file-table {
  border: 1px solid var(--line-soft);
  border-radius: 10px;
  overflow: hidden;
}
.file-row {
  display: grid;
  grid-template-columns: minmax(0, 2.4fr) 110px 110px 150px 90px;
  gap: 10px;
  align-items: center;
  padding: 8px 12px;
  border-bottom: 1px dashed var(--line-soft);
  font-size: 12px;
}
.file-row:last-child {
  border-bottom: none;
}
.file-row.head {
  background: var(--elev-2);
  color: var(--text-faint);
  font-size: 11px;
  border-bottom: 1px solid var(--line);
}
.file-row:not(.head):hover {
  background: var(--hover);
}
.file-row.dim .file-name {
  color: var(--text-dim);
}
.file-name {
  border: none;
  background: none;
  padding: 0;
  color: var(--brand);
  font-size: 12px;
  text-align: left;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.file-name:hover {
  text-decoration: underline;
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
.file-editor {
  height: 66vh;
}
</style>
