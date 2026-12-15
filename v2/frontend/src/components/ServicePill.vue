<script setup>
import { computed, ref } from 'vue'
import { NButton, NPopover, useMessage } from 'naive-ui'
import { useAppStore } from '../stores/app'

const props = defineProps({ kind: { type: String, required: true } })

const app = useAppStore()
const message = useMessage()
const busy = ref(false)

const svc = computed(() => (props.kind === 'tftp' ? app.tftp : app.dhcp) || {})
const running = computed(() => !!svc.value.running)
const label = computed(() => (props.kind === 'tftp' ? 'TFTP' : 'DHCP'))
const detail = computed(() =>
  props.kind === 'tftp'
    ? `UDP ${svc.value.port || 69}`
    : `${svc.value.server_ip || '-'} · UDP 67`,
)
const extra = computed(() =>
  props.kind === 'tftp'
    ? `根目录 ${svc.value.root_dir || '—'}`
    : `地址池 ${svc.value.pool_start || '—'} ~ ${svc.value.pool_end || '—'}`,
)

async function toggle() {
  busy.value = true
  try {
    let res
    if (props.kind === 'tftp') res = running.value ? await app.stopTftp() : await app.startTftp()
    else res = running.value ? await app.stopDhcp() : await app.startDhcp()
    message[res && res.ok ? 'success' : 'error']((res && res.message) || '操作未完成')
  } catch (e) {
    message.error(e.message)
  } finally {
    busy.value = false
    app.refreshOverview().catch(() => {})
  }
}
</script>

<template>
  <n-popover trigger="click" placement="bottom-end" :show-arrow="false" raw>
    <template #trigger>
      <button class="pill" :class="{ on: running }" type="button" :title="`${label} 快速启停`">
        <span class="dot" :class="{ on: running }" />
        <span class="pill-label">{{ label }}</span>
        <span class="pill-detail mono">{{ running ? detail : '未启动' }}</span>
      </button>
    </template>
    <div class="pop">
      <div class="pop-head">
        <span class="dot" :class="{ on: running }" />
        <strong>{{ label }} · {{ running ? '运行中' : '已停止' }}</strong>
      </div>
      <div class="pop-row mono">{{ extra }}</div>
      <div v-if="kind === 'dhcp'" class="pop-row mono">option66 {{ svc.tftp_server || '(取本机)' }}</div>
      <n-button size="small" block :type="running ? 'error' : 'primary'" :loading="busy" @click="toggle">
        {{ running ? '停止服务' : '立即启动' }}
      </n-button>
    </div>
  </n-popover>
</template>
