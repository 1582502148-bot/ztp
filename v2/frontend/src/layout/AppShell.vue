<script setup>
import { computed, onMounted, ref } from 'vue'
import SideBar from './SideBar.vue'
import TopBar from './TopBar.vue'
import GuideDialog from '../components/GuideDialog.vue'
import { findRoute } from '../router'
import { hasSeenGuide } from '../data/guide'
import { useAppStore } from '../stores/app'
import { useEventsStore } from '../stores/events'

const app = useAppStore()
const events = useEventsStore()
const current = computed(() => findRoute(app.route))
const guideOpen = ref(false)
// 独立窗口（?popout=1）只显示页面本身：没有侧边栏和顶栏，真正的全宽视图
const popout = new URLSearchParams(location.search).has('popout')

onMounted(() => {
  app.init()
  events.connect()
  app.refreshOverview().catch(() => {})
  app.refreshInfo()
  // 等首屏与 /api/system/info 落地后再弹，避免弹窗和首屏渲染抢焦点
  if (!popout) {
    setTimeout(() => {
      if (!hasSeenGuide()) guideOpen.value = true
    }, 800)
  }
})
</script>

<template>
  <div class="shell" :class="{ popout }">
    <SideBar v-if="!popout" />
    <div class="main">
      <TopBar v-if="!popout" :title="current.title" :subtitle="current.subtitle" />
      <div class="content">
        <component :is="current.component" />
      </div>
    </div>
    <GuideDialog v-if="!popout" v-model:show="guideOpen" />
  </div>
</template>
