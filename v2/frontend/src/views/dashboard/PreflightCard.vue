<script setup>
import { computed, ref } from 'vue'
import { NButton } from 'naive-ui'
import Icon from '../../components/Icon.vue'
import { LEVEL_LABEL } from '../../utils/format'

const props = defineProps({
  items: { type: Array, default: () => [] },
  busy: { type: Boolean, default: false },
  acting: { type: String, default: '' },
})
defineEmits(['action', 'refresh'])

const pfOkOpen = ref(false)
const pfSummary = computed(() => {
  const acc = { ok: 0, warn: 0, error: 0, idle: 0 }
  props.items.forEach((i) => {
    acc[i.level] = (acc[i.level] || 0) + 1
  })
  return acc
})
const pfAttention = computed(() => pfSummary.value.warn + pfSummary.value.error + pfSummary.value.idle)
// 先显示需要关注的项，通过项默认折叠：小窗口下也能把下排卡片留在首屏
const pfAttentionItems = computed(() => props.items.filter((i) => i.level !== 'ok'))
const pfOkItems = computed(() => props.items.filter((i) => i.level === 'ok'))
</script>

<template>
  <section class="card pf-card">
    <div class="card-head">
      <span class="dot" :class="pfSummary.error ? 'err' : pfSummary.warn ? 'warn' : 'on'" />
      <span class="card-title">部署预检</span>
      <span class="card-sub">
        {{ pfSummary.error ? '发现阻断项' : pfAttention ? '基本就绪' : '全部通过' }} ·
        {{ pfAttention ? `${pfAttention} 项需要关注` : '无需处理' }}
      </span>
      <div class="grow" />
      <n-button size="tiny" secondary :loading="busy" @click="$emit('refresh')">
        <Icon name="refresh" :size="13" style="margin-right: 4px" />重新检测
      </n-button>
    </div>
    <div v-if="!items.length" class="pf-empty">正在执行检测…</div>
    <div v-else class="pf-list">
      <div v-for="item in pfAttentionItems" :key="item.id" class="pf-row">
        <span class="pf-badge" :class="item.level">{{ LEVEL_LABEL[item.level] || item.level }}</span>
        <div class="pf-text">{{ item.text }}</div>
        <div v-if="item.actions.length" class="pf-actions">
          <n-button
            v-for="a in item.actions"
            :key="a.kind"
            size="tiny"
            secondary
            type="primary"
            :loading="acting === `${item.id}:${a.kind}`"
            @click="$emit('action', item, a)"
          >
            {{ a.label }}
          </n-button>
        </div>
      </div>
      <div v-if="pfOkItems.length" class="pf-ok-toggle">
        <button class="link-btn" type="button" @click="pfOkOpen = !pfOkOpen">
          {{ pfOkOpen ? '收起' : '展开' }} {{ pfOkItems.length }} 项已通过
        </button>
      </div>
      <template v-if="pfOkOpen">
        <div v-for="item in pfOkItems" :key="item.id" class="pf-row">
          <span class="pf-badge" :class="item.level">{{ LEVEL_LABEL[item.level] || item.level }}</span>
          <div class="pf-text faint">{{ item.text }}</div>
          <div v-if="item.actions.length" class="pf-actions">
            <n-button
              v-for="a in item.actions"
              :key="a.kind"
              size="tiny"
              secondary
              type="primary"
              :loading="acting === `${item.id}:${a.kind}`"
              @click="$emit('action', item, a)"
            >
              {{ a.label }}
            </n-button>
          </div>
        </div>
      </template>
    </div>
  </section>
</template>

<style scoped>
.pf-card {
  display: flex;
  flex-direction: column;
  flex: none;
  padding: 13px 18px 11px;
}
.pf-card .pf-list {
  min-height: 0;
}
.pf-card .card-head {
  margin-bottom: 6px;
}
.pf-card .pf-row {
  padding: 6px 0;
}
.pf-card .pf-row:first-child {
  padding-top: 1px;
}
.pf-ok-toggle {
  padding: 4px 0 1px 34px;
}
</style>
