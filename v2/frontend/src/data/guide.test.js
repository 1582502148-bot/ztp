import { describe, expect, it } from 'vitest'
import { findRoute } from '../router'
import { guideSteps } from './guide'

describe('guideSteps', () => {
  it('按业务流程排满 7 步', () => {
    expect(guideSteps).toHaveLength(7)
  })

  it('key 不重复', () => {
    const keys = guideSteps.map((s) => s.key)
    expect(new Set(keys).size).toBe(keys.length)
  })

  it('每步的 route / extraRoutes 都是真实页面，避免点到空白页', () => {
    for (const step of guideSteps) {
      expect(findRoute(step.route).path).toBe(step.route)
      for (const extra of step.extraRoutes || []) {
        expect(findRoute(extra.path).path).toBe(extra.path)
      }
    }
  })

  it('文案字段齐全', () => {
    for (const step of guideSteps) {
      for (const field of ['key', 'title', 'route', 'routeLabel', 'desc', 'done']) {
        expect(String(step[field] || '').trim().length).toBeGreaterThan(0)
      }
    }
  })
})
