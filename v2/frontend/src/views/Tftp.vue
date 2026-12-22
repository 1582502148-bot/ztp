<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { NAlert, NButton, NInput, NSwitch, NTag, useDialog, useMessage } from 'naive-ui'
import Icon from '../components/Icon.vue'
import MonacoBox from '../components/MonacoBox.vue'
import { get, post, put } from '../api'
import { useAppStore } from '../stores/app'
import { useEventsStore } from '../stores/events'
import { buildSwitchTemplate } from '../utils/switchTemplate'
import { confirmUnsaved } from '../utils/leaveConfirm'

const app = useAppStore()
const events = useEventsStore()
const message = useMessage()
const dialog = useDialog()

const cfg = reactive({ root_dir: '', port: 69, blksize: 1468 })
const tpl = reactive({ auto_follow: true, pc_ip: '', gateway: '', network: '', mask: '255.255.255.0', bootfile: 'scripts/ztp_script.py', followed_ip: '' })
const transfers = ref([])
const loading = ref(true)
const saving = ref(false)
const savingTpl = ref(false)
const cfgDirty = ref(false)

const svc = computed(() => app.tftp || {})
const running = computed(() => !!svc.value.running)
const template = computed(() =>
  buildSwitchTemplate({
    pcIp: tpl.pc_ip,
    gateway: tpl.gateway,
    network: tpl.network,
    mask: tpl.mask,
    bootfile: tpl.bootfile,
  }),
)
const lineCount = computed(() => template.value.split('\n').filter(Boolean).length)

async function loadAll() {
  loading.value = true
  try {
    const data = await get('/api/tftp/config')
    Object.assign(cfg, {
      root_dir: data.tftp.root_dir || '',
      port: data.tftp.port || 69,
      blksize: data.tftp.blksize || 1468,
    })
    Object.assign(tpl, data.template || {})
    cfgDirty.value = false
  } catch (e) {
    message.error(`读取 TFTP 配置失败：${e.message}`)
  } finally {
    loading.value = false
  }
  await loadTransfers()
}

async function loadTransfers() {
  try {
    const data = await get('/api/tftp/transfers')
    transfers.value = data.transfers || []
  } catch (e) {
    /* 传输列表失败不阻塞页面 */
  }
}

async function saveCfg() {
  saving.value = true
  try {
    const res = await put('/api/tftp/config', { root_dir: cfg.root_dir, port: cfg.port, blksize: cfg.blksize })
    message[res.ok ? 'success' : 'error'](res.message)
    if (res.ok) {
      cfgDirty.value = false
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

async function toggleService() {
  try {
    const res = running.value ? await app.stopTftp() : await app.startTftp(cfg.port)
    message[res.ok ? 'success' : 'error'](res.message)
  } catch (e) {
    message.error(e.message)
  }
}

async function saveTemplate(patch) {
  savingTpl.value = true
  try {
    const res = await put('/api/tftp/template', patch)
    if (res.ok && res.template) Object.assign(tpl, res.template)
    else message.error(res.message)
  } catch (e) {
    message.error(e.message)
  } finally {
    savingTpl.value = false
  }
}

function onFollowChange(v) {
  saveTemplate({ auto_follow: v })
}

function onTplBlur(key) {
  saveTemplate({ [key]: tpl[key] })
}

async function copyTemplate() {
  try {
    await navigator.clipboard.writeText(template.value)
    message.success(`已复制 ${lineCount.value} 行到剪贴板`)
  } catch (e) {
    message.error('复制失败，请检查剪贴板权限')
  }
}

async function openRoot() {
  try {
    const res = await post('/api/system/open', { kind: 'tftp_root' })
    message[res.ok ? 'success' : 'error'](res.message)
  } catch (e) {
    message.error(e.message)
  }
}

function fmtBytes(n) {
  if (!n) return '0 B'
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / 1024 / 1024).toFixed(2)} MB`
}
function progress(t) {
  if (!t.filesize) return 0
  return Math.min(100, Math.round((t.sent / t.filesize) * 100))
}

function confirmLeave() {
  if (!cfgDirty.value) return Promise.resolve(true)
  return confirmUnsaved({
    dialog,
    title: 'TFTP 参数有未保存的修改',
    content: '直接离开会丢掉刚才改动的根目录 / 端口 / 块大小。要保存后再离开吗？',
    save: () => saveCfg(),
  })
}

let timer = null
let removeLeaveGuard = null
watch(
  () => events.events.length,
  () => {
    if (timer) return
    timer = setTimeout(() => {
      timer = null
      loadTransfers()
    }, 800)
  },
)
watch(() => app.tick, loadAll)

onMounted(() => {
  loadAll()
  removeLeaveGuard = app.addLeaveGuard(confirmLeave)
})
onBeforeUnmount(() => {
  if (timer) clearTimeout(timer)
  if (removeLeaveGuard) removeLeaveGuard()
  removeLeaveGuard = null
})
</script>

<template>
  <div class="page">
    <n-alert v-if="!running" type="warning" :show-icon="false" class="tftp-alert">
      TFTP 服务未启动，设备将无法拉取启动脚本与版本文件。确认下方参数后点击「启动 TFTP」（UDP 69 需要管理员权限）。
    </n-alert>
    <n-alert v-else type="success" :show-icon="false" class="tftp-alert">
      TFTP 运行中：监听 <span class="mono">0.0.0.0:{{ svc.port }}</span>，根目录 <span class="mono">{{ svc.root_dir }}</span>。
      设备通过 DHCP option66/67 找到本机拉取文件。
    </n-alert>

    <div class="tftp-grid">
      <div class="tftp-left">
        <section class="card">
          <div class="card-head">
            <span class="card-title">TFTP 服务配置</span>
            <div class="grow" />
            <n-tag size="small" :type="running ? 'success' : 'default'" round>
              {{ running ? '运行中' : '未启动' }}
            </n-tag>
          </div>

          <div class="form-row">
            <label>根目录</label>
            <n-input v-model:value="cfg.root_dir" size="small" placeholder="TFTP 根目录" @update:value="cfgDirty = true" />
          </div>
          <div class="form-inline">
            <div class="form-row">
              <label>端口</label>
              <n-input v-model:value="cfg.port" size="small" style="width: 90px" @update:value="cfgDirty = true" />
            </div>
            <div class="form-row">
              <label>最大块大小</label>
              <n-input v-model:value="cfg.blksize" size="small" style="width: 90px" @update:value="cfgDirty = true" />
            </div>
          </div>
          <div class="faint small" style="margin: 4px 0 12px">
            块大小建议 1468（千兆不分片），设备不协商时回退 512。
          </div>

          <div class="row" style="flex-wrap: wrap">
            <n-button type="primary" size="small" :loading="saving" :disabled="!cfgDirty" @click="saveCfg">
              保存配置
            </n-button>
            <n-button size="small" :type="running ? 'error' : 'primary'" secondary @click="toggleService">
              {{ running ? '停止 TFTP' : '启动 TFTP' }}
            </n-button>
            <n-button size="small" quaternary @click="openRoot">
              <Icon name="folder" :size="14" style="margin-right: 4px" />打开根目录
            </n-button>
          </div>
        </section>

        <section class="card">
          <div class="card-head">
            <span class="card-title">活动传输</span>
            <span class="card-sub">{{ transfers.length }} 个会话</span>
            <div class="grow" />
            <button class="icon-btn" type="button" title="刷新" @click="loadTransfers">
              <Icon name="refresh" :size="14" />
            </button>
          </div>
          <div v-if="!transfers.length" class="pf-empty">暂无传输——设备发起 RRQ 后会实时出现在这里</div>
          <div v-else class="transfer-list">
            <div v-for="t in transfers" :key="t.key" class="transfer-row">
              <div class="transfer-head">
                <span class="mono ellipsis" style="max-width: 55%">{{ t.filename }}</span>
                <span class="faint small mono">{{ t.addr }}</span>
                <n-tag size="tiny" :type="t.status === '传输中' ? 'info' : 'default'">{{ t.status }}</n-tag>
              </div>
              <div class="bar">
                <div class="bar-fill" :style="{ width: progress(t) + '%' }" />
              </div>
              <div class="faint small mono">
                {{ fmtBytes(t.sent) }} / {{ fmtBytes(t.filesize) }} · {{ progress(t) }}% · blksize {{ t.blksize }}
              </div>
            </div>
          </div>
        </section>
      </div>

      <section class="card tftp-template">
        <div class="card-head">
          <span class="card-title">交换机配置模板</span>
          <span class="card-sub">DHCP 服务模式（内置 DHCP 关闭时用）</span>
          <div class="grow" />
          <n-button size="tiny" type="primary" secondary @click="copyTemplate">复制配置</n-button>
        </div>

        <div class="tpl-form">
          <div class="form-row">
            <label>本机 IP(TFTP)</label>
            <n-input v-model:value="tpl.pc_ip" size="small" :disabled="tpl.auto_follow" @blur="onTplBlur('pc_ip')" />
            <n-switch :value="tpl.auto_follow" size="small" :loading="savingTpl" @update:value="onFollowChange" />
            <span class="small muted" style="white-space: nowrap">自动跟随 DHCP</span>
          </div>
          <div class="form-row">
            <label>网关 SVI IP</label>
            <n-input v-model:value="tpl.gateway" size="small" @blur="onTplBlur('gateway')" />
          </div>
          <div class="form-row">
            <label>设备网段</label>
            <n-input v-model:value="tpl.network" size="small" @blur="onTplBlur('network')" />
          </div>
          <div class="form-row">
            <label>掩码</label>
            <n-input v-model:value="tpl.mask" size="small" @blur="onTplBlur('mask')" />
          </div>
        </div>
        <div v-if="tpl.auto_follow && tpl.followed_ip" class="faint small" style="margin-bottom: 8px">
          当前跟随 DHCP 的 option66 / 服务器 IP：<span class="mono">{{ tpl.followed_ip }}</span>，改 DHCP 后这里自动同步。
        </div>

        <div class="tpl-editor">
          <MonacoBox :model-value="template" language="comware" :dark="app.dark" :read-only="true" :minimap="false" />
        </div>
        <div class="faint small" style="margin-top: 8px">
          逐字粘贴到 H3C Comware V7；X.X.X.X 占位表示该字段还没填。bootfile 为
          <span class="mono">{{ tpl.bootfile }}</span>。
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.tftp-alert {
  border-radius: 10px;
}
.tftp-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.25fr);
  gap: 12px;
  align-items: start;
}
.tftp-left {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}
.form-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.form-row label {
  flex: none;
  width: 82px;
  font-size: 12px;
  color: var(--text-dim);
}
.form-inline {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
}
.tpl-form {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 18px;
}
.tpl-editor {
  height: 400px;
}
.transfer-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: 260px;
  overflow-y: auto;
}
.transfer-row {
  border: 1px solid var(--line-soft);
  border-radius: 10px;
  padding: 8px 10px;
  background: var(--bg-soft);
}
.transfer-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
  font-size: 12px;
}
.bar {
  height: 4px;
  border-radius: 4px;
  background: var(--elev-2);
  overflow: hidden;
  margin-bottom: 4px;
}
.bar-fill {
  height: 100%;
  background: var(--brand);
  transition: width 0.3s ease;
}
@media (max-width: 1200px) {
  .tftp-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
