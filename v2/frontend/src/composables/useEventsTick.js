import { computed, onBeforeUnmount, onMounted, watch } from 'vue'
import { useEventsStore } from '../stores/events'

/**
 * 事件驱动的节流刷新：页面只订阅自己的 topic 桶，约 500ms 合并一批再拉接口。
 * 页面不可见（窗口最小化/切到后台）时跳过刷新，重新可见时补一次。
 */
export function useEventsTick(buckets, run, options = {}) {
  const events = useEventsStore()
  const list = (Array.isArray(buckets) ? buckets : [buckets]).filter(Boolean)
  const wait = options.wait ?? 500
  // versions 是数字，watch 它比逐个比较事件数组便宜
  const version = computed(() => list.reduce((sum, b) => sum + (events.versions[b] || 0), 0))
  let timer = null
  let off = null

  function invoke() {
    if (typeof run !== 'function') return
    if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return
    Promise.resolve()
      .then(run)
      .catch(() => {
        /* 单次刷新失败不打断后续节流 */
      })
  }
  function schedule() {
    if (timer) return
    timer = setTimeout(() => {
      timer = null
      invoke()
    }, wait)
  }
  function onVisible() {
    if (typeof document !== 'undefined' && document.visibilityState === 'visible') invoke()
  }

  watch(version, (n, o) => {
    if (n !== o) schedule()
  })
  onMounted(() => {
    off = events.subscribe(list)
    document.addEventListener('visibilitychange', onVisible)
  })
  onBeforeUnmount(() => {
    if (timer) clearTimeout(timer)
    if (off) off()
    document.removeEventListener('visibilitychange', onVisible)
  })
  return { refresh: invoke }
}
