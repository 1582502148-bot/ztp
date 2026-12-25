<script setup>
import { computed, onMounted, ref } from 'vue'
import { NButton } from 'naive-ui'
import GuideDialog from '../../components/GuideDialog.vue'
import { guideSteps, hasSeenGuide, readDoneCount } from '../../data/guide'

const open = ref(false)
const seen = ref(true)
const done = ref(0)
const total = guideSteps.length
const pct = computed(() => Math.round((done.value / total) * 100))

// 弹窗里点过「下一步」或「去这个页面」都会写进度，关窗后重新读一次即可
function refresh() {
  seen.value = hasSeenGuide()
  done.value = readDoneCount()
}
onMounted(refresh)
</script>

<template>
  <div class="card guide-card">
    <div class="card-head">
      <span class="card-title">新手入门</span>
      <span class="faint small">按 {{ total }} 步走完就能开局</span>
      <div class="grow" />
      <span class="faint small mono">已完成 {{ done }}/{{ total }}</span>
      <n-button size="small" type="primary" secondary @click="open = true">查看指引</n-button>
    </div>
    <div class="gc-bar"><span :style="{ width: `${pct}%` }" /></div>
    <div class="gc-note small faint">
      <template v-if="!seen">
        首次使用建议先看一遍：启动服务 → 放文件 → 建设备 → 配型号 → 预检 → 下发 → 回采。
      </template>
      <template v-else>
        忘了某一步怎么做？打开指引随时回看，每一步都能「去这个页面」直达。
      </template>
    </div>
    <GuideDialog v-model:show="open" @update:show="refresh" />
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
