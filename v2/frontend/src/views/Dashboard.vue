<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useMessage } from 'naive-ui'
import { get, post } from '../api'
import { useAppStore } from '../stores/app'
import { useEventsTick } from '../composables/useEventsTick'
import KpiGrid from './dashboard/KpiGrid.vue'
import GuideCard from './dashboard/GuideCard.vue'
import NicCard from './dashboard/NicCard.vue'
import PreflightCard from './dashboard/PreflightCard.vue'
import StreamCard from './dashboard/StreamCard.vue'

const app = useAppStore()
const message = useMessage()

const preflight = ref([])
const preflightBusy = ref(false)
const acting = ref('')
const nics = ref([])
const nicBusy = ref(false)
const transfers = ref([])
const busySvc = ref('')

const ov = computed(() => app.overview || {})
const counts = computed(() => ov.value.status_counts || {})

async function loadPreflight() {
  preflightBusy.value = true
  try {
    const data = await get('/api/preflight')
    preflight.value = data.items || []
  } catch (e) {
    message.error(`预检失败：${e.message}`)
  } finally {
    preflightBusy.value = false
  }
}

async function loadNics() {
  nicBusy.value = true
  try {
    nics.value = await app.loadNics(true)
  } catch (e) {
    /* 网卡枚举失败不阻塞工作台 */
  } finally {
    nicBusy.value = false
  }
}

async function loadTransfers() {
  try {
    const data = await get('/api/connections?limit=30')
    transfers.value = data.connections || []
  } catch (e) { /* 传输记录读不到不影响其他卡片 */ }
}

// 事件驱动的轻量刷新：网卡列表不跟着事件走，只在 tick / 手动刷新时重新枚举
async function refreshLight() {
  try {
    await app.refreshOverview()
  } catch (e) {
    message.error(e.message)
  }
  await Promise.all([loadPreflight(), loadTransfers()])
}

async function refreshAll() {
  await refreshLight()
  await loadNics()
}

async function runAction(item, action) {
  acting.value = `${item.id}:${action.kind}`
  try {
    const res = await post('/api/preflight/action', { kind: action.kind })
    if (res.navigate) {
      app.go(res.navigate)
    } else {
      message[res.ok ? 'success' : 'error'](res.message || (res.ok ? '已完成' : '执行失败'))
    }
  } catch (e) {
    message.error(e.message)
  } finally {
    acting.value = ''
    refreshAll()
  }
}

async function syncIp() {
  nicBusy.value = true
  try {
    const res = await post('/api/system/sync-nic-ip')
    message[res.ok ? 'success' : 'error'](res.message)
  } catch (e) {
    message.error(e.message)
  } finally {
    nicBusy.value = false
    refreshAll()
  }
}

async function toggleService(kind) {
  busySvc.value = kind
  try {
    const running = kind === 'tftp' ? app.tftp.running : app.dhcp.running
    let res
    if (kind === 'tftp') res = running ? await app.stopTftp() : await app.startTftp()
    else res = running ? await app.stopDhcp() : await app.startDhcp()
    message[res && res.ok ? 'success' : 'error']((res && res.message) || '操作未完成')
  } catch (e) {
    message.error(e.message)
  } finally {
    busySvc.value = ''
    refreshAll()
  }
}

// 工作台依赖 tftp/dhcp/回采事件，但不订阅 netconf：通知刷屏不会挤掉这里的事件流
useEventsTick(['tftp', 'dhcp', 'recall', 'autorecall'], refreshLight, { wait: 500 })
watch(() => app.tick, refreshAll)

onMounted(refreshAll)
</script>

<template>
  <div class="page dash-page">
    <KpiGrid :overview="ov" />
    <GuideCard />
    <PreflightCard
      :items="preflight"
      :busy="preflightBusy"
      :acting="acting"
      @action="runAction"
      @refresh="refreshAll"
    />
    <div class="dash-grid">
      <NicCard
        :nics="nics"
        :busy="nicBusy"
        :service-busy="busySvc"
        :counts="counts"
        @sync="syncIp"
        @toggle="toggleService"
      />
      <StreamCard :transfers="transfers" />
    </div>
  </div>
</template>

<style scoped>
/* 小窗口自适应：整页不再纵向溢出，卡片内部各自滚动，避免下排卡片被窗口裁掉 */
.dash-page {
  height: 100%;
  min-height: 0;
}
.dash-page > .kpi-grid {
  flex: none;
}
.dash-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.45fr);
  gap: 12px;
  flex: 1 1 auto;
  min-height: 238px;
}
@media (min-width: 1001px) {
  .dash-grid {
    grid-template-rows: minmax(0, 1fr);
  }
}
.dash-grid > .card {
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow-y: auto;
}
@media (max-width: 1000px) {
  .dash-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
