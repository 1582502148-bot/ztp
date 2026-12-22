<script setup>
import { computed } from 'vue'
import { NButton } from 'naive-ui'
import Icon from '../../components/Icon.vue'
import { useAppStore } from '../../stores/app'

const props = defineProps({
  nics: { type: Array, default: () => [] },
  busy: { type: Boolean, default: false },
  serviceBusy: { type: String, default: '' },
  counts: { type: Object, default: () => ({}) },
})
defineEmits(['sync', 'toggle'])

const app = useAppStore()

// 设备状态分布：堆叠条 + 图例，和预检一起构成首屏的判断依据
const DIST = [
  { key: '已下发配置', cls: 'ok' },
  { key: '升级中', cls: 'warn' },
  { key: '已拉取配置', cls: 'info' },
  { key: '待开局', cls: 'idle' },
  { key: '传输失败', cls: 'err' },
]
const distRows = computed(() => DIST.map((d) => ({ ...d, count: props.counts[d.key] || 0 })))
const distTotal = computed(() => distRows.value.reduce((sum, d) => sum + d.count, 0))
</script>

<template>
  <section class="card">
    <div class="card-head">
      <span class="card-title">本机网卡与 67/69 端口体检</span>
      <div class="grow" />
      <n-button size="tiny" quaternary :loading="busy" @click="$emit('sync')">
        <Icon name="refresh" :size="13" style="margin-right: 4px" />同步本机 IP
      </n-button>
    </div>

    <div class="nic-scroll">
      <div class="port-tiles">
        <div class="port-tile" :class="{ on: app.dhcp.running }">
          <div class="port-tile-top">
            <span class="port-kicker mono">UDP 67 · DHCP</span>
            <button class="link-btn" type="button" :disabled="serviceBusy === 'dhcp'" @click="$emit('toggle', 'dhcp')">
              {{ app.dhcp.running ? '停止服务' : '启动服务' }}
            </button>
          </div>
          <div class="port-tile-value mono">67</div>
          <div class="port-tile-foot">
            <span class="dot" :class="{ on: app.dhcp.running }" />
            {{ app.dhcp.running ? `运行中 · ${app.dhcp.server_ip || '—'}` : '未启动' }}
          </div>
        </div>
        <div class="port-tile" :class="{ on: app.tftp.running }">
          <div class="port-tile-top">
            <span class="port-kicker mono">UDP {{ app.tftp.port || 69 }} · TFTP</span>
            <button class="link-btn" type="button" :disabled="serviceBusy === 'tftp'" @click="$emit('toggle', 'tftp')">
              {{ app.tftp.running ? '停止服务' : '启动服务' }}
            </button>
          </div>
          <div class="port-tile-value mono">{{ app.tftp.port || 69 }}</div>
          <div class="port-tile-foot">
            <span class="dot" :class="{ on: app.tftp.running }" />
            {{ app.tftp.running ? '监听中' : '未启动' }}
          </div>
        </div>
      </div>

      <div class="nic-table">
        <div class="nic-row head"><span>网卡</span><span>IP 地址</span><span>MAC</span></div>
        <div v-if="!nics.length" class="pf-empty">未检测到可用网卡</div>
        <div v-for="n in nics.slice(0, 4)" :key="n.name + n.ip" class="nic-row">
          <span class="nic-name" :title="n.name">
            <span class="dot" :class="{ on: n.up }" />{{ n.name }}
          </span>
          <span class="mono">{{ n.ip }}</span>
          <span class="mono faint">{{ n.mac || '—' }}</span>
        </div>
      </div>
    </div>

    <div class="dist">
      <div class="dist-head">
        <span class="small muted">设备状态分布</span>
        <span class="faint small">共 {{ distTotal }} 台</span>
      </div>
      <div class="dist-bar">
        <span
          v-for="d in distRows"
          v-show="d.count"
          :key="d.key"
          class="dist-seg"
          :class="d.cls"
          :style="{ width: (distTotal ? (d.count / distTotal) * 100 : 0) + '%' }"
          :title="`${d.key} ${d.count}`"
        />
        <span v-if="!distTotal" class="dist-empty">暂无设备</span>
      </div>
      <div class="dist-legend">
        <span v-for="d in distRows" :key="d.key" class="legend-item">
          <i class="legend-dot" :class="d.cls" />{{ d.key }} <b>{{ d.count }}</b>
        </span>
      </div>
    </div>
  </section>
</template>

<style scoped>
.nic-scroll {
  flex: none;
}
.port-tiles {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  margin-bottom: 14px;
}
.port-tile {
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--bg-soft);
  padding: 7px 10px 6px;
}
.port-tile.on {
  border-color: rgba(53, 211, 155, 0.28);
}
.port-tile-top {
  display: flex;
  align-items: center;
  gap: 8px;
}
.port-kicker {
  font-size: 10.5px;
  letter-spacing: 0.4px;
  color: var(--text-dim);
}
.port-tile-top .link-btn {
  margin-left: auto;
}
.port-tile-value {
  font-size: 18px;
  font-weight: 600;
  line-height: 1.25;
}
.port-tile-foot {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--text-faint);
}

.nic-table {
  border: 1px solid var(--line-soft);
  border-radius: 10px;
  overflow: hidden;
}
.nic-row {
  display: grid;
  grid-template-columns: minmax(80px, 1.1fr) minmax(90px, 1fr) minmax(120px, 1.3fr);
  gap: 10px;
  align-items: center;
  padding: 5px 11px;
  font-size: 12px;
  border-bottom: 1px dashed var(--line-soft);
}
.nic-row:last-child {
  border-bottom: 0;
}
.nic-row.head {
  background: var(--elev-2);
  color: var(--text-faint);
  font-size: 11px;
  border-bottom: 1px solid var(--line);
}
.nic-name {
  display: flex;
  align-items: center;
  gap: 7px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dist {
  flex: none;
  margin-top: 14px;
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.dist-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.dist-bar {
  display: flex;
  height: 8px;
  border-radius: 6px;
  overflow: hidden;
  background: var(--elev-2);
}
.dist-seg.ok {
  background: var(--ok);
}
.dist-seg.warn {
  background: var(--warn);
}
.dist-seg.info {
  background: var(--brand);
}
.dist-seg.idle {
  background: var(--line);
}
.dist-seg.err {
  background: var(--err);
}
.dist-empty {
  font-size: 11px;
  color: var(--text-faint);
  padding-left: 8px;
  line-height: 8px;
}
.dist-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  font-size: 11px;
  color: var(--text-faint);
}
.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.legend-item b {
  color: var(--text);
  font-weight: 600;
}
.legend-dot {
  width: 7px;
  height: 7px;
  border-radius: 2px;
  display: inline-block;
}
.legend-dot.ok {
  background: var(--ok);
}
.legend-dot.warn {
  background: var(--warn);
}
.legend-dot.info {
  background: var(--brand);
}
.legend-dot.idle {
  background: var(--line);
}
.legend-dot.err {
  background: var(--err);
}
</style>
