import { defineStore } from 'pinia'
import {
  GUIDE_STEP_KEY,
  guideSteps,
  hasSeenGuide,
  markGuideSeen,
} from '../data/guide'

const LAST = guideSteps.length - 1

// index 越界一律夹回合法区间：localStorage 可能被手改或残留旧值
function clampIndex(value) {
  const n = Number(value)
  if (!Number.isFinite(n)) return 0
  return Math.min(Math.max(Math.round(n), 0), LAST)
}

// 开屏恢复「上次看到第几步」，没存过就从第 1 步开始
function storedIndex() {
  return clampIndex(localStorage.getItem(GUIDE_STEP_KEY))
}

// 指引的唯一状态源：顶栏菜单、工作台卡片、首次自动弹出都从这里开同一个浮窗
export const useGuideStore = defineStore('guide', {
  state: () => ({
    open: false, // false=完全隐藏；true=显示浮窗（展开或胶囊）
    collapsed: false, // true=右下角小胶囊，false=展开卡片
    index: storedIndex(),
    seen: hasSeenGuide(),
  }),
  getters: {
    step: (s) => guideSteps[s.index] || guideSteps[0],
    total: () => guideSteps.length,
    // 当前步之前的都算走过，直接用 index 当「已完成 N 步」
    done: (s) => s.index,
    pct: (s) => Math.round((s.index / guideSteps.length) * 100),
  },
  actions: {
    expand(index) {
      this.open = true
      this.collapsed = false
      this.seen = hasSeenGuide()
      if (index !== undefined) this.setIndex(index)
    },
    collapse() {
      this.open = true
      this.collapsed = true
    },
    close() {
      this.open = false
    },
    setIndex(index) {
      this.index = clampIndex(index)
      localStorage.setItem(GUIDE_STEP_KEY, String(this.index))
    },
    next() {
      if (this.index < LAST) this.setIndex(this.index + 1)
    },
    prev() {
      if (this.index > 0) this.setIndex(this.index - 1)
    },
    markSeen() {
      markGuideSeen()
      this.seen = true
    },
  },
})
