import { ref, watch } from 'vue'

/**
 * 以「加载/保存时的快照」为基线判断脏状态。
 * getValue 返回待比较的值（对象或已序列化字符串），reset() 后重新取基线，
 * 避免页面加载时的赋值被误判成用户修改。
 */
export function useDirty(getValue, options = {}) {
  const dirty = ref(false)
  const baseline = ref('')
  const serialize = (v) => (typeof v === 'string' ? v : JSON.stringify(v))

  function mark() {
    if (baseline.value === '') return
    dirty.value = serialize(getValue()) !== baseline.value
  }
  function reset() {
    baseline.value = serialize(getValue())
    dirty.value = false
  }
  if (typeof getValue === 'function') {
    watch(getValue, mark, { deep: !!options.deep })
  }
  return { dirty, mark, reset }
}
