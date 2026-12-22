<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { NButton, NInput, NInputNumber, NSelect, NSplit, NTag, useMessage } from 'naive-ui'
import MonacoBox from '../components/MonacoBox.vue'
import { get, post } from '../api'
import { useAppStore } from '../stores/app'
import { useEventsStore } from '../stores/events'
import { useEventsTick } from '../composables/useEventsTick'
import { fmtTime } from '../utils/format'

const OPS = [
  { key: 'query', label: '查询' },
  { key: 'edit', label: 'edit-config' },
  { key: 'cli', label: 'CLI' },
  { key: 'file', label: '配置/回滚' },
  { key: 'tx', label: '事务' },
  { key: 'raw', label: '原始 RPC' },
  { key: 'sub', label: '订阅' },
]

const app = useAppStore()
const events = useEventsStore()
const message = useMessage()

const conn = reactive({ host: '', port: 830, username: '', password: '', timeout: 15 })
const status = ref({ connected: false, capabilities: [], history: [] })
const connecting = ref(false)
const op = ref('query')
const queryType = ref('get_config')
const source = ref('running')
const subtree = ref('<top><Ifmgr><Interfaces><Interface/></Interfaces></Ifmgr></top>')
const editTarget = ref('candidate')
const configXml = ref('<top xmlns="http://www.h3c.com/netconf/config:1.0">\n  <!-- 在此粘贴配置子树 -->\n</top>')
const cliMode = ref('exec')
const cliText = ref('display version')
const fileAction = ref('save')
const fileName = ref('')
const txAction = ref('lock')
const rawRpc = ref('<get-config><source><running/></source><filter type="subtree"><top/></filter></get-config>')
const subStream = ref('NETCONF')
const subFilter = ref('')
const rightTab = ref('reply')
const running = ref(false)
const reply = ref('')
const requestXml = ref('')

// 订阅通知走 WS 实时推送，只订阅 netconf 桶（通知刷屏不会影响其他页面）
useEventsTick('netconf')
const notifications = computed(() =>
  events.bucket('netconf')
    .filter((e) => e.topic === 'netconf.notification')
    .slice(-60)
    .reverse()
    .map((e) => ({ ts: e.ts, xml: (e.payload || {}).xml || '' })),
)

const connected = computed(() => !!status.value.connected)
const history = computed(() => (status.value.history || []).slice().reverse())
const helloText = computed(() => {
  const caps = status.value.capabilities || []
  if (!caps.length && !status.value.hello_client) return ''
  return `# 客户端 <hello>\n${status.value.hello_client || ''}\n\n# 设备能力（${caps.length} 条）\n` + caps.map((c) => c).join('\n')
})
const displayReply = computed(() => {
  if (rightTab.value === 'request') return requestXml.value
  if (rightTab.value === 'hello') return helloText.value
  return reply.value
})
const monacoLang = computed(() => (rightTab.value === 'hello' ? 'comware' : 'xml'))

async function refreshStatus() {
  try {
    status.value = await get('/api/netconf/status')
  } catch (e) { /* 状态刷新失败不阻断 */ }
}

async function connect() {
  if (connected.value) {
    await post('/api/netconf/close')
    reply.value = ''
    requestXml.value = ''
    await refreshStatus()
    message.info('会话已断开')
    return
  }
  if (!conn.host) {
    message.error('请填写设备地址')
    return
  }
  connecting.value = true
  try {
    const res = await post('/api/netconf/connect', { ...conn })
    message[res.ok ? 'success' : 'error'](res.message)
    if (res.status) status.value = res.status
  } catch (e) {
    message.error(e.message)
  } finally {
    connecting.value = false
  }
}

async function call(opName, params = {}) {
  if (!connected.value) {
    message.warning('请先连接设备')
    return
  }
  running.value = true
  try {
    const res = await post('/api/netconf/call', { op: opName, params })
    message[res.ok ? 'success' : 'error'](res.message)
    if (res.status) status.value = res.status
    if (res.request) requestXml.value = res.request
    if (res.reply !== undefined) {
      reply.value = res.text || res.reply
      rightTab.value = 'reply'
    }
  } catch (e) {
    message.error(e.message)
  } finally {
    running.value = false
  }
}

function runQuery() {
  const params = { subtree: subtree.value }
  if (queryType.value.includes('config')) params.source = source.value
  call(queryType.value, params)
}
function runEdit() {
  call('edit_config', { target: editTarget.value, config_xml: configXml.value })
}
function runCli() {
  const commands = cliText.value.split('\n').map((s) => s.trim()).filter(Boolean)
  call(cliMode.value === 'exec' ? 'cli_exec' : 'cli_config', { commands })
}
function runFile() {
  if (fileAction.value === 'copy') return call('copy_config', { target: 'running', source: 'candidate' })
  call(fileAction.value, { file: fileName.value || null })
}
function runTx() {
  call(txAction.value, txAction.value === 'lock' || txAction.value === 'unlock' ? { target: editTarget.value } : {})
}
function runRaw() {
  call('raw_rpc', { rpc: rawRpc.value })
}

async function toggleSubscribe() {
  if (status.value.subscribing) {
    const res = await post('/api/netconf/unsubscribe')
    message[res.ok ? 'success' : 'error'](res.message)
    if (res.status) status.value = res.status
  } else {
    const res = await post('/api/netconf/subscribe', { stream: subStream.value, filter_xml: subFilter.value || null })
    message[res.ok ? 'success' : 'error'](res.message)
    if (res.status) status.value = res.status
  }
}

function pickHistory(item) {
  requestXml.value = item.request || ''
  reply.value = item.reply || ''
  rightTab.value = 'reply'
}

onMounted(refreshStatus)
</script>

<template>
  <div class="page netconf-page">
    <section class="card conn-card">
      <div class="row" style="flex-wrap: wrap">
        <span class="conn-badge" :class="{ on: connected }">
          <span class="dot" :class="{ on: connected }" />
          {{ connected ? `已连接 ${status.host}` : '未连接' }}
        </span>
        <n-input v-model:value="conn.host" size="small" placeholder="设备地址" style="width: 150px" :disabled="connected" />
        <n-input-number v-model:value="conn.port" size="small" :min="1" :max="65535" style="width: 96px" :disabled="connected" />
        <n-input v-model:value="conn.username" size="small" placeholder="用户名" style="width: 120px" :disabled="connected" />
        <n-input v-model:value="conn.password" type="password" size="small" placeholder="密码" show-password-on="click" style="width: 140px" :disabled="connected" />
        <div class="grow" />
        <n-tag v-if="status.subscribing" size="small" type="warning">订阅中</n-tag>
        <n-tag v-if="status.has_candidate" size="small" type="info">candidate</n-tag>
        <span class="faint small">{{ (status.capabilities || []).length }} 条能力</span>
        <n-button size="small" :type="connected ? 'error' : 'primary'" :loading="connecting" @click="connect">
          {{ connected ? '断开连接' : '连接设备' }}
        </n-button>
      </div>
    </section>

    <n-split direction="horizontal" :default-size="0.45" :min="0.3" :max="0.65" class="nc-split">
      <template #1>
        <section class="card pane">
          <div class="tabs" style="flex-wrap: wrap; margin-bottom: 12px">
            <button v-for="t in OPS" :key="t.key" class="tab" :class="{ active: op === t.key }" type="button" @click="op = t.key">
              {{ t.label }}
            </button>
          </div>

          <div class="op-body">
            <template v-if="op === 'query'">
              <div class="op-grid">
                <div class="field">
                  <label>操作类型</label>
                  <n-select v-model:value="queryType" size="small" :options="[
                    { label: 'get（运行状态+配置）', value: 'get' },
                    { label: 'get-config（配置）', value: 'get_config' },
                    { label: 'get-bulk（批量）', value: 'get_bulk' },
                    { label: 'get-bulk-config', value: 'get_bulk_config' },
                  ]" />
                </div>
                <div v-if="queryType.includes('config')" class="field">
                  <label>数据仓</label>
                  <n-select v-model:value="source" size="small" :options="[{ label: 'running', value: 'running' }, { label: 'candidate', value: 'candidate' }]" />
                </div>
                <div class="field full">
                  <label>子树过滤（subtree）</label>
                  <n-input v-model:value="subtree" type="textarea" :rows="7" class="mono-input" size="small" />
                </div>
              </div>
              <div class="op-foot">
                <n-button type="primary" size="small" :loading="running" @click="runQuery">执行查询</n-button>
              </div>
            </template>

            <template v-else-if="op === 'edit'">
              <div class="op-grid">
                <div class="field">
                  <label>目标库</label>
                  <n-select v-model:value="editTarget" size="small" :options="[{ label: 'candidate（可回滚）', value: 'candidate' }, { label: 'running（直接生效）', value: 'running' }]" />
                </div>
                <div class="field full">
                  <label>配置 XML</label>
                  <n-input v-model:value="configXml" type="textarea" :rows="11" class="mono-input" size="small" />
                </div>
              </div>
              <div class="op-foot">
                <n-button type="primary" size="small" :loading="running" @click="runEdit">下发 edit-config</n-button>
              </div>
            </template>

            <template v-else-if="op === 'cli'">
              <div class="op-grid">
                <div class="field">
                  <label>模式</label>
                  <n-select v-model:value="cliMode" size="small" :options="[{ label: 'Execution（用户视图）', value: 'exec' }, { label: 'Configuration（系统视图）', value: 'config' }]" />
                </div>
                <div class="field full">
                  <label>命令（每行一条）</label>
                  <n-input v-model:value="cliText" type="textarea" :rows="9" class="mono-input" size="small" />
                </div>
              </div>
              <div class="op-foot">
                <n-button type="primary" size="small" :loading="running" @click="runCli">执行 CLI</n-button>
              </div>
            </template>

            <template v-else-if="op === 'file'">
              <div class="op-grid">
                <div class="field">
                  <label>操作</label>
                  <n-select v-model:value="fileAction" size="small" :options="[
                    { label: 'save（保存配置到文件）', value: 'save' },
                    { label: 'rollback（回滚）', value: 'rollback' },
                    { label: 'copy（candidate→running）', value: 'copy' },
                  ]" />
                </div>
                <div v-if="fileAction !== 'copy'" class="field">
                  <label>文件名</label>
                  <n-input v-model:value="fileName" size="small" placeholder="如 backup.cfg（留空用设备默认）" />
                </div>
              </div>
              <div class="op-foot">
                <n-button type="primary" size="small" :loading="running" @click="runFile">执行</n-button>
              </div>
            </template>

            <template v-else-if="op === 'tx'">
              <div class="op-grid">
                <div class="field">
                  <label>事务动作</label>
                  <n-select v-model:value="txAction" size="small" :options="[
                    { label: 'lock（锁定配置库）', value: 'lock' },
                    { label: 'unlock（解锁）', value: 'unlock' },
                    { label: 'commit（提交 candidate）', value: 'commit' },
                    { label: 'discard-changes（放弃修改）', value: 'discard_changes' },
                    { label: 'validate（校验）', value: 'validate' },
                  ]" />
                </div>
              </div>
              <div class="op-foot">
                <n-button type="primary" size="small" :loading="running" @click="runTx">执行</n-button>
                <span class="faint small">lock → edit-config(candidate) → validate → commit，改一批配置要么全成要么全不成。</span>
              </div>
            </template>

            <template v-else-if="op === 'raw'">
              <div class="op-grid">
                <div class="field full">
                  <label>原始 RPC 内部 XML（不含 &lt;rpc&gt; 与 message-id）</label>
                  <n-input v-model:value="rawRpc" type="textarea" :rows="13" class="mono-input" size="small" />
                </div>
              </div>
              <div class="op-foot">
                <n-button type="primary" size="small" :loading="running" @click="runRaw">发送 RPC</n-button>
              </div>
            </template>

            <template v-else-if="op === 'sub'">
              <div class="op-grid">
                <div class="field">
                  <label>事件流</label>
                  <n-select v-model:value="subStream" size="small" :options="[
                    { label: 'NETCONF（Syslog）', value: 'NETCONF' },
                    { label: 'NETCONF_MONITOR_EXTENSION（监控）', value: 'NETCONF_MONITOR_EXTENSION' },
                  ]" />
                </div>
                <div class="field full">
                  <label>过滤（可选）</label>
                  <n-input v-model:value="subFilter" type="textarea" :rows="5" class="mono-input" size="small" placeholder="<filter type=&quot;subtree&quot;>...</filter>" />
                </div>
              </div>
              <div class="op-foot">
                <n-button :type="status.subscribing ? 'error' : 'primary'" size="small" @click="toggleSubscribe">
                  {{ status.subscribing ? '停止订阅' : '创建订阅' }}
                </n-button>
                <span class="faint small">订阅期间会话被 reader 线程独占，其它 RPC 请等停止后再发。</span>
              </div>
            </template>
          </div>
        </section>
      </template>

      <template #2>
        <section class="card pane">
          <div class="card-head">
            <div class="tabs">
              <button class="tab" :class="{ active: rightTab === 'reply' }" type="button" @click="rightTab = 'reply'">返回报文</button>
              <button class="tab" :class="{ active: rightTab === 'request' }" type="button" @click="rightTab = 'request'">发送 RPC</button>
              <button class="tab" :class="{ active: rightTab === 'hello' }" type="button" @click="rightTab = 'hello'">能力协商</button>
              <button class="tab" :class="{ active: rightTab === 'history' }" type="button" @click="rightTab = 'history'">历史 {{ history.length }}</button>
              <button class="tab" :class="{ active: rightTab === 'notice' }" type="button" @click="rightTab = 'notice'">通知 {{ notifications.length }}</button>
            </div>
          </div>

          <template v-if="rightTab === 'history'">
            <div v-if="!history.length" class="pf-empty">暂无操作记录</div>
            <div v-else class="history-list">
              <div v-for="(h, i) in history" :key="i" class="history-row" @click="pickHistory(h)">
                <span class="mono faint">{{ fmtTime(h.ts) }}</span>
                <n-tag size="tiny" :type="h.ok ? 'success' : 'error'">{{ h.op }}</n-tag>
                <span class="ellipsis">{{ (h.reply || '').slice(0, 80) }}</span>
              </div>
            </div>
          </template>

          <template v-else-if="rightTab === 'notice'">
            <div v-if="!notifications.length" class="pf-empty">暂无订阅通知</div>
            <div v-else class="notice-list">
              <div v-for="(n, i) in notifications" :key="i" class="notice-item">
                <div class="faint small">{{ fmtTime(n.ts) }}</div>
                <pre class="mono">{{ n.xml }}</pre>
              </div>
            </div>
          </template>

          <MonacoBox
            v-else
            :model-value="displayReply"
            :language="monacoLang"
            :dark="app.theme === 'dark'"
            :read-only="true"
            :word-wrap="true"
            class="nc-editor"
          />
        </section>
      </template>
    </n-split>
  </div>
</template>

<style scoped>
.netconf-page {
  height: calc(100vh - 58px - 46px);
  display: flex;
  flex-direction: column;
}
.conn-card {
  padding: 10px 14px;
  flex: none;
}
.conn-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 26px;
  padding: 0 10px;
  border: 1px solid var(--line);
  border-radius: 7px;
  background: var(--elev-2);
  font-size: 11.5px;
  color: var(--text-dim);
  min-width: 108px;
}
.conn-badge.on {
  border-color: rgba(53, 211, 155, 0.28);
  color: var(--ok);
}
.nc-split {
  flex: 1;
  min-height: 0;
}
.pane {
  height: 100%;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.op-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
  overflow-y: auto;
}
.op-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 12px;
}
.field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}
.field.full {
  grid-column: 1 / -1;
}
.field > label {
  font-size: 11px;
  color: var(--text-faint);
}
.op-foot {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
:deep(.mono-input textarea) {
  font-family: var(--mono) !important;
  font-size: 12px !important;
}
.nc-editor {
  flex: 1;
  min-height: 0;
}
.history-list,
.notice-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}
.history-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 0;
  border-bottom: 1px dashed var(--line-soft);
  font-size: 12px;
  cursor: pointer;
}
.history-row:hover {
  background: var(--hover);
}
.notice-item {
  border-bottom: 1px dashed var(--line-soft);
  padding: 6px 0;
}
.notice-item pre {
  white-space: pre-wrap;
  word-break: break-all;
  font-size: 11px;
  color: var(--text-dim);
  margin: 4px 0 0;
}
</style>
