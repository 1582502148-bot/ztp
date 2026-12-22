<script setup>
import { computed } from 'vue'
import Icon from '../../components/Icon.vue'
import { useAppStore } from '../../stores/app'

const props = defineProps({
  overview: { type: Object, default: () => ({}) },
})

const app = useAppStore()
const kpis = computed(() => props.overview.kpis || {})
const counts = computed(() => props.overview.status_counts || {})
const missing = computed(() => props.overview.missing || {})
const failedToday = computed(() => props.overview.failed_today || 0)
</script>

<template>
  <div class="kpi-grid">
    <button class="kpi" type="button" @click="app.go('/devices')">
      <div class="kpi-main">
        <div class="kpi-label">设备总数</div>
        <div class="kpi-value">{{ kpis.devices ?? 0 }}</div>
        <div class="kpi-foot">
          <span>待开局 <b>{{ counts['待开局'] || 0 }}</b></span>
          <span>已下发 <b>{{ counts['已下发配置'] || 0 }}</b></span>
        </div>
      </div>
      <span class="kpi-icon blue"><Icon name="devices" :size="17" /></span>
    </button>
    <button class="kpi" type="button" @click="app.go('/monitor')">
      <div class="kpi-main">
        <div class="kpi-label">今日下发</div>
        <div class="kpi-value">{{ kpis.deployed_today ?? 0 }}</div>
        <div class="kpi-foot">
          <span>失败 <b>{{ failedToday }}</b> 次</span>
          <span>升级中 <b>{{ counts['升级中'] || 0 }}</b></span>
        </div>
      </div>
      <span class="kpi-icon green"><Icon name="download" :size="17" /></span>
    </button>
    <button class="kpi" type="button" @click="app.go('/models')">
      <div class="kpi-main">
        <div class="kpi-label">型号库</div>
        <div class="kpi-value">{{ kpis.models ?? 0 }}</div>
        <div class="kpi-foot">
          <span>版本文件 <b>{{ kpis.versions || 0 }}</b></span>
          <span>缺失 <b>{{ missing.version || 0 }}</b> 台</span>
        </div>
      </div>
      <span class="kpi-icon violet"><Icon name="box" :size="17" /></span>
    </button>
    <button class="kpi" type="button" @click="app.go('/devices')">
      <div class="kpi-main">
        <div class="kpi-label">配置库</div>
        <div class="kpi-value">{{ kpis.configs ?? 0 }}</div>
        <div class="kpi-foot">
          <span>缺失 <b>{{ missing.config || 0 }}</b> 台</span>
          <span>已拉取 <b>{{ counts['已拉取配置'] || 0 }}</b></span>
        </div>
      </div>
      <span class="kpi-icon amber"><Icon name="server" :size="17" /></span>
    </button>
  </div>
</template>

<style scoped>
.kpi {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 12px 15px 10px;
}
.kpi-main {
  min-width: 0;
}
.kpi-value {
  font-size: 22px;
  margin-top: 2px;
}
.kpi-icon {
  flex: none;
  margin-left: auto;
  width: 34px;
  height: 34px;
  border-radius: 10px;
  display: grid;
  place-items: center;
  background: var(--brand-soft);
  color: var(--brand);
}
.kpi-icon.green {
  background: rgba(53, 211, 155, 0.13);
  color: var(--ok);
}
.kpi-icon.violet {
  background: rgba(146, 122, 255, 0.14);
  color: #927aff;
}
.kpi-icon.amber {
  background: rgba(245, 181, 68, 0.14);
  color: var(--warn);
}
</style>
