<script setup>
import { computed, ref } from 'vue'
import { useAppStore } from '../../stores/app'
import { useEventsStore } from '../../stores/events'
import { useEventsTick } from '../../composables/useEventsTick'
import { describeEvent, fmtTime, topicLabel } from '../../utils/format'

defineProps({
  transfers: { type: Array, default: () => [] },
})

const app = useAppStore()
const events = useEventsStore()
const tab = ref('transfer')

// 只订阅日志桶：日志只做展示，不参与接口刷新节流
useEventsTick('log')

const stream = computed(() => events.events.slice(-120).reverse())
const logs = computed(() => events.logs.slice(-160).reverse())
</script>

<template>
  <section class="card">
    <div class="card-head">
      <span class="card-title">最近传输事件</span>
      <div class="grow" />
      <div class="tabs">
        <button class="tab" :class="{ active: tab === 'transfer' }" type="button" @click="tab = 'transfer'">
          传输 {{ transfers.length }}
        </button>
        <button class="tab" :class="{ active: tab === 'events' }" type="button" @click="tab = 'events'">
          事件 {{ events.events.length }}
        </button>
        <button class="tab" :class="{ active: tab === 'logs' }" type="button" @click="tab = 'logs'">
          日志 {{ events.logs.length }}
        </button>
      </div>
      <button class="link-btn" type="button" @click="app.go('/connections')">查看完整连接记录</button>
    </div>

    <template v-if="tab === 'transfer'">
      <div class="tf-table">
        <div class="tf-row head"><span>时间</span><span>客户端 IP</span><span>请求文件</span><span>状态</span></div>
        <div v-if="!transfers.length" class="pf-empty">暂无 TFTP/DHCP 拉取记录，可在 TFTP 页做「模拟拉取」测试</div>
        <div v-for="(t, i) in transfers" :key="i" class="tf-row">
          <span class="mono faint">{{ t.timestamp ? t.timestamp.slice(5) : '—' }}</span>
          <span class="mono">{{ t.ip || t.client || '—' }}</span>
          <span class="mono ellipsis" :title="t.filename">{{ t.filename }}</span>
          <span :class="{ 'fail-text': !t.ok }">{{ t.status }}</span>
        </div>
      </div>
    </template>

    <div v-else-if="tab === 'events'" class="stream">
      <div v-if="!stream.length" class="stream-empty">
        暂无事件——启动 TFTP / DHCP 或让设备拉取文件后会实时出现在这里
      </div>
      <div v-for="(ev, i) in stream" :key="ev.seq || i" class="stream-row">
        <span class="stream-time mono">{{ fmtTime(ev.ts) }}</span>
        <span class="stream-tag" :class="(ev.topic || '').split('.')[0]">{{ topicLabel(ev.topic) }}</span>
        <span class="stream-text">{{ describeEvent(ev) }}</span>
      </div>
    </div>

    <div v-else class="stream">
      <div v-if="!logs.length" class="stream-empty">暂无日志</div>
      <div v-for="(ev, i) in logs" :key="ev.seq || i" class="stream-row">
        <span class="stream-time mono">{{ fmtTime(ev.ts) }}</span>
        <span class="stream-tag">{{ (ev.payload && ev.payload.level) || 'INFO' }}</span>
        <span class="stream-text" :class="{ err: (ev.payload && ev.payload.level) === 'ERROR' }">
          {{ (ev.payload && ev.payload.text) || '' }}
        </span>
      </div>
    </div>
  </section>
</template>

<style scoped>
.tf-table {
  flex: 1;
  min-height: 0;
  max-height: none;
  overflow-y: auto;
}
.tf-row {
  display: grid;
  grid-template-columns: 104px minmax(90px, 0.9fr) minmax(120px, 1.7fr) 72px;
  gap: 10px;
  align-items: center;
  padding: 6px 2px;
  border-bottom: 1px dashed var(--line-soft);
  font-size: 12px;
}
.tf-row > span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.tf-row.head {
  position: sticky;
  top: 0;
  background: var(--elev);
  color: var(--text-faint);
  font-size: 11px;
  border-bottom: 1px solid var(--line);
}
.fail-text {
  color: var(--err);
}
.stream {
  flex: 1;
  min-height: 0;
  max-height: none;
}
</style>
