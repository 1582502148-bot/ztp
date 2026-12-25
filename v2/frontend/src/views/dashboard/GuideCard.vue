<script setup>
import { NButton } from 'naive-ui'
import { useGuideStore } from '../../stores/guide'

const guide = useGuideStore()
</script>

<template>
  <div class="card guide-card">
    <div class="card-head">
      <span class="card-title">新手入门</span>
      <span class="faint small">按 {{ guide.total }} 步走完就能开局</span>
      <div class="grow" />
      <span class="faint small mono">已完成 {{ guide.done }}/{{ guide.total }}</span>
      <n-button size="small" type="primary" secondary @click="guide.expand()">查看指引</n-button>
    </div>
    <div class="gc-bar"><span :style="{ width: `${guide.pct}%` }" /></div>
    <div class="gc-note small faint">
      <template v-if="!guide.seen">
        首次使用建议先看一遍：启动服务 → 放文件 → 建设备 → 配型号 → 预检 → 下发 → 回采。
      </template>
      <template v-else>
        忘了某一步怎么做？点开指引随时回看，浮窗会一直留在右下角。
      </template>
    </div>
  </div>
</template>

<style scoped>
.gc-bar {
  height: 5px;
  border-radius: 3px;
  background: var(--line-soft);
  overflow: hidden;
}
.gc-bar > span {
  display: block;
  height: 100%;
  border-radius: 3px;
  background: var(--brand);
  transition: width 0.2s;
}
.gc-note {
  margin-top: 8px;
  line-height: 1.6;
}
</style>
