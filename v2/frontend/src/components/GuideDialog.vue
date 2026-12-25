<script setup>
import { computed, ref, watch } from 'vue'
import { NButton, NModal, useMessage } from 'naive-ui'
import { useAppStore } from '../stores/app'
import {
  guideSteps,
  hasSeenGuide,
  markGuideSeen,
  readDoneCount,
  writeDoneCount,
} from '../data/guide'

const props = defineProps({ show: { type: Boolean, default: false } })
const emit = defineEmits(['update:show'])

const app = useAppStore()
const message = useMessage()
const index = ref(0)
const seen = ref(true)

const step = computed(() => guideSteps[index.value] || guideSteps[0])

// 每次打开都从「上次走到的那一步」继续，进度用 index 记，回头看前面几步也方便
watch(
  () => props.show,
  (show) => {
    if (show) {
      seen.value = hasSeenGuide()
      index.value = Math.min(readDoneCount(), guideSteps.length - 1)
    } else if (!seen.value) {
      // 看过一次就不再自动弹；想回看可从工具菜单「新手引导」重新打开
      markGuideSeen()
    }
  },
)

function close() {
  emit('update:show', false)
}

function prev() {
  if (index.value > 0) index.value -= 1
}

function next() {
  if (index.value >= guideSteps.length - 1) return
  writeDoneCount(index.value + 1)
  index.value += 1
}

function stopAuto() {
  markGuideSeen()
  seen.value = true
  message.success('已关闭自动弹出，随时可从工具菜单「新手引导」重新打开')
  close()
}

// 跳转会被其他页面的「离开前确认」拦下，拦下时保持弹窗打开，避免用户以为按钮没反应
async function go(path) {
  writeDoneCount(index.value + 1)
  const ok = await app.go(path)
  if (ok === false) return
  close()
  message.success('已跳转，完成后可从工具菜单「新手引导」重新打开')
}
</script>

<template>
  <n-modal
    :show="show"
    preset="card"
    title="新手使用指引"
    style="width: 760px; max-width: 94vw"
    @update:show="emit('update:show', $event)"
  >
    <div class="gd-body">
      <div class="gd-nav">
        <button
          v-for="(s, i) in guideSteps"
          :key="s.key"
          class="gd-nav-item"
          :class="{ on: i === index, done: i < index }"
          type="button"
          @click="index = i"
        >
          <span class="gd-idx mono">{{ i < index ? '✓' : i + 1 }}</span>
          <span class="ellipsis">{{ s.title }}</span>
        </button>
      </div>
      <div class="gd-main">
        <div class="gd-no faint small">
          第 {{ index + 1 }} / {{ guideSteps.length }} 步
        </div>
        <div class="gd-title">{{ step.title }}</div>
        <div class="gd-desc">{{ step.desc }}</div>
        <div class="gd-done">
          <div class="gd-done-label">怎么算做完</div>
          <div>{{ step.done }}</div>
        </div>
        <div class="gd-jump">
          <n-button type="primary" size="small" @click="go(step.route)">
            {{ step.routeLabel }}
          </n-button>
          <n-button
            v-for="r in step.extraRoutes || []"
            :key="r.path"
            size="small"
            @click="go(r.path)"
          >
            {{ r.label }}
          </n-button>
        </div>
      </div>
    </div>

    <template #footer>
      <div class="gd-foot">
        <n-button quaternary size="small" :disabled="index === 0" @click="prev">上一步</n-button>
        <n-button
          quaternary
          size="small"
          :disabled="index >= guideSteps.length - 1"
          @click="next"
        >
          下一步
        </n-button>
        <div class="grow" />
        <n-button v-if="!seen" quaternary size="small" @click="stopAuto">不再自动弹出</n-button>
        <n-button @click="close">关闭</n-button>
      </div>
    </template>
  </n-modal>
</template>

<style scoped>
.gd-body {
  display: grid;
  grid-template-columns: 172px minmax(0, 1fr);
  gap: 14px;
  min-height: 268px;
}
.gd-nav {
  display: flex;
  flex-direction: column;
  gap: 2px;
  border-right: 1px solid var(--line-soft);
  padding-right: 8px;
}
.gd-nav-item {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 7px 8px;
  border: 0;
  border-radius: 8px;
  background: none;
  color: var(--text-dim);
  font: inherit;
  font-size: 12.5px;
  text-align: left;
  cursor: pointer;
}
.gd-nav-item:hover {
  background: var(--brand-soft);
}
.gd-nav-item.on {
  background: var(--brand-soft);
  color: var(--brand);
  font-weight: 600;
}
.gd-nav-item.done {
  color: var(--text-dim);
}
.gd-idx {
  flex: none;
  width: 18px;
  height: 18px;
  display: grid;
  place-items: center;
  border: 1px solid var(--line);
  border-radius: 50%;
  font-size: 11px;
}
.gd-nav-item.on .gd-idx {
  border-color: var(--brand);
  color: var(--brand);
}
.gd-nav-item.done .gd-idx {
  border-color: color-mix(in srgb, var(--ok) 55%, transparent);
  color: var(--ok);
}
.gd-main {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}
.gd-title {
  font-size: 15px;
  font-weight: 650;
}
.gd-desc {
  font-size: 13px;
  line-height: 1.75;
  color: var(--text-dim);
}
.gd-done {
  padding: 10px 12px;
  border: 1px dashed var(--line-soft);
  border-radius: 8px;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--text-dim);
}
.gd-done-label {
  font-size: 11.5px;
  color: var(--text-faint);
  letter-spacing: 0.5px;
  margin-bottom: 2px;
}
.gd-jump {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: auto;
}
.gd-foot {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
}
</style>
