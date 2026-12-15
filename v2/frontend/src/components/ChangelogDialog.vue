<script setup>
import { ref, watch } from 'vue'
import { NModal, NSpin, useMessage } from 'naive-ui'
import { get } from '../api'

const props = defineProps({ show: { type: Boolean, default: false } })
const emit = defineEmits(['update:show'])

const message = useMessage()
const loading = ref(false)
const loaded = ref(false)
const versions = ref([])
const current = ref('')

async function load() {
  loading.value = true
  try {
    const res = await get('/api/system/changelog')
    versions.value = res.versions || []
    current.value = res.current || ''
    loaded.value = true
    if (!versions.value.length && res.message) message.warning(res.message)
  } catch (e) {
    message.error(e.message)
  } finally {
    loading.value = false
  }
}

watch(
  () => props.show,
  (v) => {
    if (v && !loaded.value) load()
  },
)
</script>

<template>
  <n-modal
    :show="show"
    preset="card"
    title="更新日志"
    style="width: 660px"
    @update:show="emit('update:show', $event)"
  >
    <div class="cl-head">
      <span>当前版本</span>
      <b class="mono">v{{ current || '—' }}</b>
      <div class="grow" />
      <button class="link-btn" type="button" @click="load">刷新</button>
    </div>
    <n-spin :show="loading">
      <div class="cl-body">
        <div v-for="v in versions" :key="v.version" class="cl-item">
          <div class="cl-ver">
            <span class="mono">v{{ v.version }}</span>
            <span v-if="v.version === current" class="cl-cur">当前</span>
            <span class="faint small">{{ v.date }}</span>
          </div>
          <div v-for="s in v.sections" :key="s.title" class="cl-sec">
            <div class="cl-sec-title">{{ s.title }}</div>
            <ul class="cl-list">
              <li v-for="(it, i) in s.items" :key="i">{{ it }}</li>
            </ul>
          </div>
        </div>
        <div v-if="!loading && !versions.length" class="pf-empty">没有读取到更新日志</div>
      </div>
    </n-spin>
  </n-modal>
</template>

<style scoped>
.cl-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--text-dim);
  margin-bottom: 10px;
}
.cl-body {
  max-height: 60vh;
  overflow-y: auto;
  padding-right: 4px;
}
.cl-item {
  padding: 12px 0;
  border-top: 1px dashed var(--line-soft);
}
.cl-item:first-child {
  border-top: 0;
  padding-top: 0;
}
.cl-ver {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 650;
}
.cl-cur {
  font-size: 10px;
  font-weight: 600;
  color: var(--brand);
  border: 1px solid color-mix(in srgb, var(--brand) 45%, transparent);
  border-radius: 6px;
  padding: 0 5px;
  line-height: 16px;
}
.cl-sec {
  margin-top: 8px;
}
.cl-sec-title {
  font-size: 11.5px;
  color: var(--text-faint);
  letter-spacing: 0.5px;
}
.cl-list {
  margin: 4px 0 0;
  padding-left: 18px;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--text-dim);
}
.link-btn {
  border: 0;
  background: transparent;
  color: var(--brand);
  font-size: 12px;
  padding: 0;
}
</style>
