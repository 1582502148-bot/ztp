import { describe, expect, it } from 'vitest'
import { fmtBytes, fmtSpeed } from '../utils/format'

describe('fmtBytes', () => {
  it('空值按调用方给的占位符返回', () => {
    expect(fmtBytes(0)).toBe('0 B')
    expect(fmtBytes(null, '—')).toBe('—')
    expect(fmtBytes(undefined, '')).toBe('')
  })

  it('按 B / KB / MB / GB 分档', () => {
    expect(fmtBytes(512)).toBe('512 B')
    expect(fmtBytes(2048)).toBe('2.0 KB')
    expect(fmtBytes(3 * 1024 * 1024)).toBe('3.00 MB')
    expect(fmtBytes(2 * 1024 * 1024 * 1024)).toBe('2.00 GB')
  })
})

describe('fmtSpeed', () => {
  it('空速率返回占位符', () => {
    expect(fmtSpeed(0)).toBe('—')
  })

  it('KB/s 与 MB/s 分档', () => {
    expect(fmtSpeed(2048)).toBe('2 KB/s')
    expect(fmtSpeed(2 * 1024 * 1024 + 1)).toBe('2.00 MB/s')
  })
})
