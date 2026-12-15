<script setup>
import { computed, onMounted, ref } from 'vue'
import { NButton, NInput, NSelect, NTag, useMessage } from 'naive-ui'
import { get, native } from '../api'
import { useEventsStore } from '../stores/events'

const events = useEventsStore()
const message = useMessage()

const rows = ref([])
const logPath = ref('')
const keyword = ref('')
const statusFilter = ref('')
const typeFilter = ref('')
const loading = ref(true)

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

function fmtBytes(n) {
  if (!n) return '—'
  if (n < 1024) return `${n} B`
  if (n < 1048576) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / 1048576).toFixed(2)} MB`
}
function fmtSpeed(bps) {
  if (!bps) return '—'
  return bps > 1048576 ? `${(bps / 1048576).toFixed(2)} MB/s` : `${Math.round(bps / 1024)} KB/s`
}

function exportCsv() {
  const header = '时间,客户端IP,设备SN,设备名称,文件名,类型,文件大小,状态,总耗时(秒),平均速度(B/s)'
  const lines = filtered.value.map((r) =>
    [r.timestamp, r.ip, r.sn, r.device_name, r.filename, r.type, r.filesize, r.status,
     r.elapsed_sec ?? '', r.speed_bps].map((v) => `"${String(v ?? '').replace(/"/g, '""')}"`).join(','))
  const blob = new Blob(['﻿' + [header, ...lines].join('\r\n')], { type: 'text/csv;charset=utf-8' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `ztp_connections_${new Date().toISOString().slice(0, 10)}.csv`
  a.click()
  URL.revokeObjectURL(a.href)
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

      <div class="conn-table">
        <div class="conn-row head">
          <span>时间</span><span>客户端IP</span><span>设备SN</span><span>设备名称</span>
          <span>文件名</span><span>类型</span><span>大小</span><span>状态</span><span>耗时</span><span>速度</span>
        </div>
        <div v-if="!filtered.length" class="pf-empty">
          {{ rows.length ? '没有匹配的记录' : '暂无连接记录——设备来 TFTP 拉文件后会显示在这里' }}
        </div>
        <div v-for="(r, i) in filtered" :key="i" class="conn-row" :class="{ failed: !r.ok }">
          <span class="mono faint">{{ r.timestamp ? r.timestamp.slice(5) : '—' }}</span>
          <span class="mono">{{ r.ip || r.client || '—' }}</span>
          <span class="mono ellipsis" :title="r.sn">{{ r.sn || '—' }}</span>
          <span class="ellipsis" :title="r.device_name">{{ r.device_name || '—' }}</span>
          <span class="mono ellipsis" :title="r.filename">{{ r.filename }}</span>
          <span>{{ r.type }}</span>
          <span class="mono">{{ fmtBytes(r.filesize) }}</span>
          <span :class="{ 'fail-text': !r.ok }">{{ r.status }}</span>
          <span class="mono faint">{{ r.elapsed_sec != null ? r.elapsed_sec + 's' : '—' }}</span>
          <span class="mono faint">{{ fmtSpeed(r.speed_bps) }}</span>
        </div>
      </div>

      <div class="row small" style="margin-top: 12px">
        <span class="faint">传输日志：</span>
        <button class="link-btn mono" type="button" :title="logPath" @click="openLog">{{ logPath }}</button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.conn-table {
  border: 1px solid var(--line-soft);
  border-radius: 10px;
  overflow-x: auto;
}
.conn-row {
  display: grid;
  grid-template-columns: 110px minmax(90px, 1fr) minmax(110px, 1.1fr) minmax(80px, 0.9fr) minmax(140px, 1.6fr) 52px 76px minmax(70px, 0.8fr) 60px 84px;
  gap: 10px;
  align-items: center;
  padding: 7px 12px;
  border-bottom: 1px dashed var(--line-soft);
  font-size: 12px;
  min-width: 1080px;
}
.conn-row.head {
  background: var(--elev-2);
  color: var(--text-faint);
  font-size: 11px;
  border-bottom: 1px solid var(--line);
}
.conn-row.failed {
  background: rgba(255, 107, 107, 0.05);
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
  text-align: left;
  word-break: break-all;
}
.link-btn:hover {
  text-decoration: underline;
}
</style>
