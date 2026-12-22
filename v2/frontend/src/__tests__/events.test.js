import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { bucketOf, useEventsStore } from '../stores/events'

function event(seq, topic, payload = {}) {
  return { seq, topic, ts: 1000 + seq, payload }
}

describe('events store 事件归并', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('按 topic 分桶，NETCONF 刷屏不会挤掉 TFTP 事件', () => {
    const store = useEventsStore()
    store.ingest({ type: 'events', items: [event(1, 'tftp.transfer', { filename: 'a.cfg' })] })
    const flood = []
    for (let i = 0; i < 500; i += 1) flood.push(event(10 + i, 'netconf.notification', { xml: '<x/>' }))
    store.ingest({ type: 'events', items: flood })

    expect(store.bucket('tftp')).toHaveLength(1)
    expect(store.bucket('netconf')).toHaveLength(200)
    expect(store.versions.tftp).toBe(1)
    expect(store.versions.netconf).toBe(500)
    // 扁平事件流仍按 seq 排序
    const seqs = store.events.map((e) => e.seq)
    expect(seqs).toEqual([...seqs].sort((a, b) => a - b))
  })

  it('log 与结构化事件分开存放', () => {
    const store = useEventsStore()
    store.ingest({
      type: 'events',
      items: [event(1, 'log', { level: 'INFO', text: 'hello' }), event(2, 'dhcp.ack', { mac: 'aa' })],
    })
    expect(store.logs).toHaveLength(1)
    expect(store.bucket('dhcp')).toHaveLength(1)
    expect(store.events).toHaveLength(1)
  })

  it('snapshot 重建时清空旧数据并按 topic 重新分桶', () => {
    const store = useEventsStore()
    store.ingest({ type: 'events', items: [event(1, 'tftp.transfer')] })
    store.ingest({
      type: 'snapshot',
      logs: [event(2, 'log', { level: 'WARN' })],
      events: [event(3, 'tftp.transfer_start'), event(4, 'recall.progress')],
    })
    expect(store.bucket('tftp')).toHaveLength(1)
    expect(store.bucket('tftp')[0].seq).toBe(3)
    expect(store.bucket('recall')).toHaveLength(1)
    expect(store.logs).toHaveLength(1)
    expect(store.events).toHaveLength(2)
  })

  it('topic 归类覆盖已知域与兜底桶', () => {
    expect(bucketOf('log')).toBe('log')
    expect(bucketOf('tftp.transfer')).toBe('tftp')
    expect(bucketOf('autorecall.counts')).toBe('autorecall')
    expect(bucketOf('unknown.thing')).toBe('other')
  })
})
