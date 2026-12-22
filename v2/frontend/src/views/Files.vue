<script setup>
import { computed, onMounted, ref } from 'vue'
import { NButton, NInput, NModal, NTag, useMessage } from 'naive-ui'
import DataGrid from '../components/DataGrid.vue'
import Icon from '../components/Icon.vue'
import MonacoBox from '../components/MonacoBox.vue'
import { get, post } from '../api'
import { useAppStore } from '../stores/app'
import { fmtBytes, fmtDateTime } from '../utils/format'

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
const columns = [
  { key: 'name', label: '名称', width: 'minmax(0, 2.4fr)' },
  { key: 'label', label: '类型', width: '110px' },
  { key: 'size', label: '大小', width: '110px' },
  { key: 'mtime', label: '修改时间', width: '150px' },
  { key: 'ops', label: '操作', width: '90px' },
]
const emptyText = computed(() => {
  if (loading.value) return '正在读取目录…'
  return keyword.value ? '没有匹配的文件' : '该目录为空——可把文件直接拷进去，或用其他页面生成/导入'
})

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

      <DataGrid
        :columns="columns"
        :rows="entries"
        row-key="name"
        :row-class="(e) => (e.preview ? '' : 'dim')"
        :empty="emptyText"
      >
        <template #cell-name="{ row }">
          <span class="ellipsis" :title="row.name">
            <button class="file-name" type="button" @click="preview(row)">{{ row.name }}</button>
          </span>
        </template>
        <template #cell-label="{ row }">
          <n-tag size="tiny" :type="row.preview ? 'success' : 'default'">{{ row.label }}</n-tag>
        </template>
        <template #cell-size="{ row }">
          <span class="mono muted">{{ row.dir ? '—' : fmtBytes(row.size) }}</span>
        </template>
        <template #cell-mtime="{ row }">
          <span class="mono muted">{{ fmtDateTime(row.mtime) }}</span>
        </template>
        <template #cell-ops="{ row }">
          <span class="ops">
            <button class="link-btn" type="button" @click="preview(row)">{{ row.preview ? '预览' : '仅目录' }}</button>
            <button class="link-btn" type="button" title="复制文件名" @click="copyName(row)">复制</button>
          </span>
        </template>
      </DataGrid>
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
.file-dir {
  font-size: 11px;
  color: var(--text-faint);
  padding: 0 2px 8px;
}
.dim .file-name {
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
.file-editor {
  height: 66vh;
}
</style>
