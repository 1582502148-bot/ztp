<script setup>
import { computed } from 'vue'
import { NButton } from 'naive-ui'
import { guideSteps } from '../data/guide'
import { useAppStore } from '../stores/app'
import { useGuideStore } from '../stores/guide'

const app = useAppStore()
const guide = useGuideStore()

const step = computed(() => guide.step)
const extraRoutes = computed(() => step.value.extraRoutes || [])

// 跳页后不关闭浮窗：用户要边看说明边操作。被别的页面「离开前确认」拦下时保持原样
async function go(path) {
  if (path === app.route) return
  const ok = await app.go(path)
  if (ok === false) return
}

function close() {
  if (!guide.seen) guide.markSeen()
  guide.close()
}
</script>

<template>
  <div v-if="guide.open" class="guide-panel">
    <button
      v-if="guide.collapsed"
      class="gp-pill"
      type="button"
      title="展开新手指引"
      @click="guide.expand()"
    >
      <span class="gp-pill-dot" />
      新手指引
      <span class="mono">{{ guide.index + 1 }}/{{ guide.total }}</span>
    </button>

    <div v-else class="gp-card">
      <div class="gp-head">
        <span class="gp-title">新手指引</span>
        <span class="gp-count mono faint">{{ guide.index + 1 }} / {{ guide.total }}</span>
        <div class="grow" />
        <button class="link-btn" type="button" title="收起成右下角小胶囊" @click="guide.collapse()">
          收起
        </button>
        <button class="gp-x" type="button" title="关闭指引" @click="close">×</button>
      </div>

      <div class="gp-dots">
        <button
          v-for="(s, i) in guideSteps"
          :key="s.key"
          class="gp-dot"
          :class="{ on: i === guide.index, done: i < guide.index }"
          type="button"
          :title="`第 ${i + 1} 步：${s.title}`"
          @click="guide.setIndex(i)"
        />
      </div>

      <div class="gp-body">
        <div class="gp-step-title">{{ step.title }}</div>
        <div class="gp-desc">{{ step.desc }}</div>
        <div class="gp-done">
          <div class="gp-done-label">怎么算做完</div>
          <div>{{ step.done }}</div>
        </div>
        <div class="gp-jump">
          <n-button type="primary" size="small" @click="go(step.route)">
            {{ step.routeLabel }}
          </n-button>
          <n-button
            v-for="r in extraRoutes"
            :key="r.path"
            size="small"
            @click="go(r.path)"
          >
            {{ r.label }}
          </n-button>
        </div>
      </div>

      <div class="gp-foot">
        <n-button quaternary size="small" :disabled="guide.index === 0" @click="guide.prev()">
          上一步
        </n-button>
        <n-button
          quaternary
          size="small"
          :disabled="guide.index >= guide.total - 1"
          @click="guide.next()"
        >
          下一步
        </n-button>
        <div class="grow" />
        <span class="faint small">跳页后浮窗保留</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.guide-panel {
  position: fixed;
  right: 18px;
  bottom: 18px;
  z-index: 1200;
}
.gp-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  width: 356px;
  max-width: calc(100vw - 36px);
  padding: 14px 16px;
  border: 1px solid var(--line);
  border-radius: 14px;
  background: var(--elev);
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.22);
}
.gp-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--text-dim);
}
.gp-title {
  font-size: 13px;
  font-weight: 650;
  color: var(--text);
}
.gp-count {
  font-size: 11.5px;
}
.gp-x {
  border: 0;
  background: none;
  padding: 0 2px;
  font-size: 16px;
  line-height: 1;
  color: var(--text-faint);
  cursor: pointer;
}
.gp-x:hover {
  color: var(--text);
}
.gp-dots {
  display: flex;
  gap: 4px;
}
.gp-dot {
  flex: 1;
  height: 4px;
  padding: 0;
  border: 0;
  border-radius: 2px;
  background: var(--line-soft);
  cursor: pointer;
}
.gp-dot.done {
  background: color-mix(in srgb, var(--ok) 60%, transparent);
}
.gp-dot.on {
  background: var(--brand);
}
.gp-body {
  display: flex;
  flex-direction: column;
  gap: 9px;
  max-height: min(52vh, 420px);
  overflow-y: auto;
}
.gp-step-title {
  font-size: 14px;
  font-weight: 650;
}
.gp-desc {
  font-size: 12.5px;
  line-height: 1.75;
  color: var(--text-dim);
}
.gp-done {
  padding: 8px 10px;
  border: 1px dashed var(--line-soft);
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-dim);
}
.gp-done-label {
  font-size: 11px;
  color: var(--text-faint);
  letter-spacing: 0.5px;
  margin-bottom: 2px;
}
.gp-jump {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.gp-foot {
  display: flex;
  align-items: center;
  gap: 6px;
}
.gp-pill {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 14px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--elev);
  color: var(--text-dim);
  font: inherit;
  font-size: 12.5px;
  cursor: pointer;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.18);
}
.gp-pill:hover {
  color: var(--brand);
  border-color: color-mix(in srgb, var(--brand) 45%, transparent);
}
.gp-pill-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--brand);
}
@media (max-width: 640px) {
  .guide-panel {
    right: 10px;
    bottom: 10px;
    left: 10px;
  }
  .gp-card {
    width: auto;
  }
}
</style>
