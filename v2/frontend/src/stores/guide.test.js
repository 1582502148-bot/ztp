import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useGuideStore } from './guide'

// node 环境没有 localStorage，用 Map 顶一个最小实现（store 的 state() 会读它）
const bag = new Map()
globalThis.localStorage = {
  getItem: (key) => (bag.has(key) ? bag.get(key) : null),
  setItem: (key, value) => bag.set(key, String(value)),
  removeItem: (key) => bag.delete(key),
  clear: () => bag.clear(),
}

describe('guide store', () => {
  beforeEach(() => {
    bag.clear()
    setActivePinia(createPinia())
  })

  it('默认隐藏、从第 1 步开始、未标记已看过', () => {
    const guide = useGuideStore()
    expect(guide.open).toBe(false)
    expect(guide.collapsed).toBe(false)
    expect(guide.index).toBe(0)
    expect(guide.seen).toBe(false)
    expect(guide.total).toBeGreaterThan(1)
  })

  it('expand 打开浮窗、退出收起态，并把指定步骤写进 localStorage', () => {
    const guide = useGuideStore()
    guide.collapse()
    guide.expand(3)
    expect(guide.open).toBe(true)
    expect(guide.collapsed).toBe(false)
    expect(guide.index).toBe(3)
    expect(localStorage.getItem('ztp.guide.step')).toBe('3')
  })

  it('收起再展开保持当前步骤', () => {
    const guide = useGuideStore()
    guide.expand(4)
    guide.collapse()
    expect(guide.collapsed).toBe(true)
    expect(guide.index).toBe(4)
    guide.expand()
    expect(guide.collapsed).toBe(false)
    expect(guide.index).toBe(4)
  })

  it('next / prev 不越界', () => {
    const guide = useGuideStore()
    guide.prev()
    expect(guide.index).toBe(0)
    guide.setIndex(guide.total - 1)
    guide.next()
    expect(guide.index).toBe(guide.total - 1)
  })

  it('setIndex 夹住越界值', () => {
    const guide = useGuideStore()
    guide.setIndex(99)
    expect(guide.index).toBe(guide.total - 1)
    guide.setIndex(-5)
    expect(guide.index).toBe(0)
  })

  it('close 只隐藏浮窗，当前进度保留', () => {
    const guide = useGuideStore()
    guide.expand(2)
    guide.close()
    expect(guide.open).toBe(false)
    expect(guide.index).toBe(2)
  })

  it('markSeen 之后不再自动弹出', () => {
    const guide = useGuideStore()
    guide.markSeen()
    expect(guide.seen).toBe(true)
    expect(localStorage.getItem('ztp.guide.seen')).toBe('1')
  })
})
