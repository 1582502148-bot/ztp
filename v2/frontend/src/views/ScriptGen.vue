<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { NSelect, NTag, useDialog, useMessage } from 'naive-ui'
import Icon from '../components/Icon.vue'
import MonacoBox from '../components/MonacoBox.vue'
import { get, native, post, put } from '../api'
import { useAppStore } from '../stores/app'
import { confirmUnsaved } from '../utils/leaveConfirm'

const app = useAppStore()
const message = useMessage()
const dialog = useDialog()

const tab = ref('unified')
const serverIp = ref('')
const ipSource = ref('')
const manualIp = ref('')
const deviceCount = ref(0)
const devices = ref({})
const outDir = ref('')
const scriptPath = ref('')
const scriptMtime = ref(0)
const metaIp = ref('')
const ipMismatch = ref(false)
const content = ref('')
const nics = ref([])
const selectedDevice = ref('')
const generating = ref(false)
const saving = ref(false)
const currentFile = ref('')
// 磁盘上的版本：content 与它不一致即视为有未保存修改
const savedContent = ref('')
let removeLeaveGuard = null

const editorDirty = computed(() => content.value !== savedContent.value)

const deviceOptions = computed(() =>
  Object.keys(devices.value).sort().map((n) => ({ label: `${n}（${devices.value[n].sn || '无SN'}）`, value: n })),
)
const nicOptions = computed(() => [
  { label: '自动（option66 → DHCP 本机IP）', value: '' },
  ...nics.value.map((n) => ({ label: `${n.ip} · ${n.name}`, value: n.ip })),
])
const mtimeText = computed(() =>
  scriptMtime.value ? new Date(scriptMtime.value * 1000).toLocaleString('zh-CN', { hour12: false }) : '',
)
const fileName = computed(() => {
  const base = (currentFile.value || 'scripts/ztp_script.py').split(/[\\/]/).pop()
  return base || 'ztp_script.py'
})
const generateLabel = computed(() => (tab.value === 'unified' ? '生成并应用统一脚本' : '生成单设备脚本'))

async function load() {
  try {
    const data = await get('/api/script')
    serverIp.value = data.server_ip || ''
    ipSource.value = data.source || ''
    manualIp.value = data.manual_ip || ''
    deviceCount.value = data.device_count || 0
    devices.value = data.devices || {}
    outDir.value = data.out_dir || ''
    scriptPath.value = data.script_path || ''
    scriptMtime.value = data.script_mtime || 0
    metaIp.value = data.meta_ip || ''
    ipMismatch.value = !!data.ip_mismatch
    if (!selectedDevice.value) {
      const names = Object.keys(devices.value).sort()
      if (names.length) selectedDevice.value = names[0]
    }
    if (data.content) {
      content.value = data.content
      currentFile.value = data.script_path || ''
    }
    savedContent.value = content.value
  } catch (e) {
    message.error(`读取脚本页数据失败：${e.message}`)
  }
}

async function loadNics() {
  try {
    const data = await get('/api/system/nic')
    nics.value = data.nics || []
  } catch (e) { /* 网卡枚举失败不阻断 */ }
}

async function onManualIp(ip) {
  try {
    const res = await put('/api/script/config', { server_ip: ip })
    message[res.ok ? 'success' : 'error'](res.message)
    if (res.ok) {
      manualIp.value = ip
      serverIp.value = res.server_ip || ''
      ipSource.value = res.source || ''
      await app.refreshOverview()
    }
  } catch (e) {
    message.error(e.message)
  }
}

async function generate() {
  if (tab.value === 'single' && !selectedDevice.value) {
    message.warning('请先选择一台设备')
    return
  }
  generating.value = true
  try {
    const res = tab.value === 'unified'
      ? await post('/api/script/unified')
      : await post('/api/script/single', { device: selectedDevice.value })
    message[res.ok ? 'success' : 'error'](res.message)
    if (res.ok) {
      // 先刷新摘要/mismatch（load 会回填统一脚本内容），再覆盖成本次生成的内容，
      // 否则单设备脚本会被 load() 读回的 ztp_script.py 冲掉
      await load()
      content.value = res.content || ''
      currentFile.value = res.path || ''
      savedContent.value = content.value
      scriptMtime.value = Date.now() / 1000
      await app.refreshOverview()
    }
  } catch (e) {
    message.error(e.message)
  } finally {
    generating.value = false
  }
}

function openDir() {
  const bridge = native()
  if (bridge && bridge.open_path) bridge.open_path(outDir.value)
  else message.info(`输出目录：${outDir.value}`)
}

function copyScript() {
  navigator.clipboard?.writeText(content.value).then(
    () => message.success('脚本已复制到剪贴板'),
    () => message.error('复制失败'),
  )
}

function downloadScript() {
  if (!content.value) return
  const blob = new Blob([content.value], { type: 'text/x-python;charset=utf-8' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = fileName.value
  a.click()
  URL.revokeObjectURL(a.href)
  message.success(`已下载 ${fileName.value}`)
}

// 编辑器里 Ctrl+S 或点「保存到磁盘」都走这里：写回 scripts/ 下的同名 .py
async function saveToDisk(value) {
  const text = typeof value === 'string' ? value : content.value
  if (!text) return false
  // 记住这次真正写盘的文件：load() 只会读回统一脚本，不能把编辑目标切走
  const savedPath = currentFile.value
  saving.value = true
  try {
    const res = await post('/api/script/save', { file: fileName.value, content: text })
    message[res.ok ? 'success' : 'error'](res.message)
    if (res.ok) {
      content.value = text
      scriptMtime.value = Date.now() / 1000
      await load()
      content.value = text
      currentFile.value = savedPath
      savedContent.value = text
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

function confirmLeave() {
  if (!editorDirty.value) return Promise.resolve(true)
  return confirmUnsaved({
    dialog,
    title: '脚本编辑器有未保存的修改',
    content: `「${fileName.value}」的修改还没写回磁盘，直接离开会丢失。`,
    save: () => saveToDisk(),
  })
}

onMounted(() => {
  load()
  loadNics()
  removeLeaveGuard = app.addLeaveGuard(confirmLeave)
})
onBeforeUnmount(() => {
  if (removeLeaveGuard) removeLeaveGuard()
  removeLeaveGuard = null
})
</script>

<template>
  <div class="page script-page">
    <div v-if="ipMismatch" class="warn-strip">
      现有脚本烤的是 <span class="mono">{{ metaIp }}</span>，与当前服务器 IP
      <span class="mono">{{ serverIp }}</span> 不一致——请重新生成，否则设备会拉到旧地址导致假成功。
    </div>

    <section class="card top-card">
      <div class="toolbar">
        <div class="tabs">
          <button class="tab" :class="{ active: tab === 'unified' }" type="button" @click="tab = 'unified'">
            多型号统一脚本
          </button>
          <button class="tab" :class="{ active: tab === 'single' }" type="button" @click="tab = 'single'">
            单设备脚本
          </button>
        </div>
        <n-select
          v-if="tab === 'single'"
          v-model:value="selectedDevice"
          :options="deviceOptions"
          size="small"
          filterable
          style="width: 220px"
          placeholder="选择设备"
        />
        <span class="faint small">覆盖设备：{{ deviceCount }} 台</span>
        <div class="grow" />
        <button class="primary-btn" type="button" :disabled="generating" @click="generate">
          <Icon name="code" :size="14" />{{ generating ? '生成中…' : generateLabel }}
        </button>
        <button class="ghost-btn" type="button" :disabled="!content || saving" @click="saveToDisk()">
          <Icon name="folder" :size="14" />{{ saving ? '保存中…' : '保存到磁盘' }}
        </button>
        <button class="ghost-btn" type="button" :disabled="!content" @click="copyScript">复制脚本</button>
        <button class="ghost-btn" type="button" :disabled="!content" @click="downloadScript">
          <Icon name="download" :size="14" />下载 .py
        </button>
        <button class="icon-btn" type="button" title="打开输出目录" @click="openDir">
          <Icon name="folder" :size="15" />
        </button>
      </div>

      <div class="summary-line">
        <span class="mono">FILE_SERVER_IP = {{ serverIp || '未配置' }}</span>
        <span class="sep" />
        <span>覆盖设备数：{{ deviceCount }}</span>
        <span class="sep" />
        <span>输出路径：<button class="link-btn mono" type="button" :title="outDir" @click="openDir">{{ currentFile || 'scripts/ztp_script.py' }}</button></span>
        <span class="sep" />
        <span>IP 来源：{{ ipSource || '—' }}</span>
        <div class="grow" />
        <n-tag v-if="mtimeText" size="tiny" :bordered="false">更新于 {{ mtimeText }}</n-tag>
        <n-select
          :value="manualIp"
          :options="nicOptions"
          size="tiny"
          style="width: 210px"
          @update:value="onManualIp"
        />
      </div>
    </section>

    <section class="card editor-card">
      <MonacoBox
        v-if="content"
        v-model="content"
        language="python"
        :dark="app.theme === 'dark'"
        :read-only="false"
        class="script-editor"
        @save="saveToDisk"
      />
      <div v-else class="pf-empty" style="padding: 72px 0">
        还没有脚本——点击「{{ generateLabel }}」生成，或先到设备页录入设备
      </div>
      <div v-if="content" class="editor-foot faint small">
        {{ tab === 'unified' ? 'scripts/ztp_script.py：按 SN 匹配各设备的配置/版本/补丁命令，DHCP option67 必须指向它。' : `scripts/ztp_${selectedDevice || '<SN>'}.py：只含所选设备的开局逻辑，适合单台补刷或验证。` }}
      </div>
    </section>
  </div>
</template>

<style scoped>
.script-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: calc(100vh - 58px - 46px);
}
.warn-strip {
  flex: none;
  font-size: 12px;
  line-height: 1.5;
  padding: 7px 12px;
  border-radius: 8px;
  color: var(--warn);
  background: rgba(245, 181, 68, 0.1);
  border: 1px solid rgba(245, 181, 68, 0.22);
}
.top-card {
  flex: none;
  padding: 12px 16px;
}
.toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.primary-btn {
  height: 30px;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 0 13px;
  border: 0;
  border-radius: 8px;
  background: var(--brand);
  color: #fff;
  font-size: 12px;
  font-weight: 500;
}
.primary-btn:disabled {
  opacity: 0.6;
  cursor: default;
}
.ghost-btn {
  height: 30px;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 0 11px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--elev-2);
  color: var(--text-dim);
  font-size: 12px;
}
.ghost-btn:hover:not(:disabled) {
  color: var(--text);
  border-color: var(--text-faint);
}
.ghost-btn:disabled {
  opacity: 0.5;
  cursor: default;
}
.summary-line {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--line-soft);
  font-size: 12px;
  color: var(--text-dim);
}
.sep {
  width: 1px;
  height: 12px;
  background: var(--line);
}
.editor-card {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  padding: 10px 12px 6px;
}
.script-editor {
  flex: 1;
  min-height: 0;
}
.editor-foot {
  flex: none;
  padding-top: 6px;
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
</style>
