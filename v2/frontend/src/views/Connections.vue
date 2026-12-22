<script setup>
import { computed, onMounted, ref } from 'vue'
import { NButton, NInput, NSelect, NTag, useMessage } from 'naive-ui'
import DataGrid from '../components/DataGrid.vue'
import { get, native } from '../api'
import { fmtBytes, fmtSpeed } from '../utils/format'
import { downloadBlob } from '../utils/download'

const message = useMessage()

const rows = ref([])
const logPath = ref('')
const keyword = ref('')
const statusFilter = ref('')
const typeFilter = ref('')
const loading = ref(true)

const columns = [
  { key: 'timestamp', label: '时间', width: '110px' },
  { key: 'ip', label: '客户端IP', width: 'minmax(90px, 1fr)' },
  { key: 'sn', label: '设备SN', width: 'minmax(110px, 1.1fr)', class: 'ellipsis' },
  { key: 'device_name', label: '设备名称', width: 'minmax(80px, 0.9fr)', class: 'ellipsis' },
  { key: 'filename', label: '文件名', width: 'minmax(140px, 1.6fr)', class: 'ellipsis' },
  { key: 'type', label: '类型', width: '52px' },
  { key: 'filesize', label: '大小', width: '76px' },
  { key: 'status', label: '状态', width: 'minmax(70px, 0.8fr)' },
  { key: 'elapsed_sec', label: '耗时', width: '60px' },
  { key: 'speed_bps', label: '速度', width: '84px' },
]

const statusOptions = [
  { label: '全部状态', value: '' },
  { label: '完成', value: '完成' },
  { label: '失败/异常', value: '__fail__' },
]
const typeOptions = [
  { label: '全部类型', value: '' },
  ...['配置', '版本', '补丁', '脚本', '其他'].map((t) => ({ label: t, value: t })),
]
const filtered = computed(() => {
  const kw = keyword.value.toLowerCase()
  return rows.value.filter((r) => {
    if (statusFilter.value === '__fail__' && r.ok) return false
    if (statusFilter.value && statusFilter.value !== '__fail__' && r.status !== statusFilter.value) return false
    if (typeFilter.value && r.type !== typeFilter.value) return false
    if (!kw) return true
    return [r.ip, r.sn, r.device_name, r.filename, r.client].some((v) => String(v || '').toLowerCase().includes(kw))
  })
})
const failCount = computed(() => rows.value.filter((r) => !r.ok).length)

async function load() {
  loading.value = true
  try {
    const data = await get('/api/connections')
    rows.value = data.connections || []
    logPath.value = data.log_path || ''
  } catch (e) {
    message.error(`读取连接记录失败：${e.message}`)
  } finally {
    loading.value = false
  }
}

function reset() {
  keyword.value = ''
  statusFilter.value = ''
  typeFilter.value = ''
}

function openLog() {
  const bridge = native()
  if (bridge && bridge.open_path) bridge.open_path(logPath.value)
  else message.info(`日志路径：${logPath.value}`)
}

function exportCsv() {
  const header = '时间,客户端IP,设备SN,设备名称,文件名,类型,文件大小,状态,总耗时(秒),平均速度(B/s)'
  const lines = filtered.value.map((r) =>
    [r.timestamp, r.ip, r.sn, r.device_name, r.filename, r.type, r.filesize, r.status,
     r.elapsed_sec ?? '', r.speed_bps].map((v) => `"${String(v ?? '').replace(/"/g, '""')}"`).join(','))
  downloadBlob(
    '﻿' + [header, ...lines].join('\r\n'),
    `ztp_connections_${new Date().toISOString().slice(0, 10)}.csv`,
    'text/csv;charset=utf-8',
  )
  message.success(`已导出 ${filtered.value.length} 条记录`)
}

onMounted(load)
</script>

<template>
  <div class="page">
    <section class="card">
      <div class="row" style="flex-wrap: wrap; margin-bottom: 12px">
        <n-input v-model:value="keyword" size="small" placeholder="搜索 IP / SN / 设备名 / 文件名" clearable style="width: 280px" />
        <n-select v-model:value="statusFilter" :options="statusOptions" size="small" style="width: 120px" />
        <n-select v-model:value="typeFilter" :options="typeOptions" size="small" style="width: 110px" />
        <n-button size="small" quaternary @click="reset">重置</n-button>
        <div class="grow" />
        <span class="faint small">{{ filtered.length }} / {{ rows.length }} 条</span>
        <n-tag v-if="failCount" size="small" type="error">失败 {{ failCount }}</n-tag>
        <n-button size="small" secondary :disabled="!filtered.length" @click="exportCsv">导出 CSV</n-button>
        <n-button size="small" quaternary @click="load">刷新</n-button>
      </div>

      <DataGrid
        class="conn-grid"
        :columns="columns"
        :rows="filtered"
        :row-class="(r) => (r.ok ? '' : 'failed')"
        :empty="rows.length ? '没有匹配的记录' : '暂无连接记录——设备来 TFTP 拉文件后会显示在这里'"
        min-width="1080px"
      >
        <template #cell-timestamp="{ row }">
          <span class="mono faint">{{ row.timestamp ? row.timestamp.slice(5) : '—' }}</span>
        </template>
        <template #cell-ip="{ row }">
          <span class="mono">{{ row.ip || row.client || '—' }}</span>
        </template>
        <template #cell-sn="{ row }">
          <span class="mono ellipsis" :title="row.sn">{{ row.sn || '—' }}</span>
        </template>
        <template #cell-device_name="{ row }">
          <span class="ellipsis" :title="row.device_name">{{ row.device_name || '—' }}</span>
        </template>
        <template #cell-filename="{ row }">
          <span class="mono ellipsis" :title="row.filename">{{ row.filename }}</span>
        </template>
        <template #cell-type="{ row }">{{ row.type }}</template>
        <template #cell-filesize="{ row }">
          <span class="mono">{{ fmtBytes(row.filesize, '—') }}</span>
        </template>
        <template #cell-status="{ row }">
          <span :class="{ 'fail-text': !row.ok }">{{ row.status }}</span>
        </template>
        <template #cell-elapsed_sec="{ row }">
          <span class="mono faint">{{ row.elapsed_sec != null ? row.elapsed_sec + 's' : '—' }}</span>
        </template>
        <template #cell-speed_bps="{ row }">
          <span class="mono faint">{{ fmtSpeed(row.speed_bps) }}</span>
        </template>
      </DataGrid>

      <div class="row small" style="margin-top: 12px">
        <span class="faint">传输日志：</span>
        <button class="link-btn mono log-link" type="button" :title="logPath" @click="openLog">{{ logPath }}</button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.conn-grid :deep(.dg-row.failed) {
  background: rgba(255, 107, 107, 0.05);
}
.fail-text {
  color: var(--err);
}
.log-link {
  font-size: 11.5px;
  text-align: left;
  word-break: break-all;
}
</style>
