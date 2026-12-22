// DHCP 地址池：前后端共用一套口径，避免「表单预览」与「保存后刷新」数字不一致
// 后端 state.dhcp_view() 的算法：free = size - used（offered 待确认不占池），usage = used / size
export function poolStats({ size, used, offered } = {}) {
  const total = Math.max(0, Number(size) || 0)
  const taken = Math.max(0, Number(used) || 0)
  return {
    size: total,
    used: taken,
    offered: Math.max(0, Number(offered) || 0),
    free: Math.max(0, total - taken),
    usage: total ? Math.round((taken * 1000) / total) / 10 : 0,
  }
}

export function ipToInt(ip) {
  const parts = String(ip || '').trim().split('.')
  if (parts.length !== 4) return null
  if (!parts.every((p) => /^\d{1,3}$/.test(p) && Number(p) >= 0 && Number(p) <= 255)) return null
  return parts.reduce((acc, p) => acc * 256 + Number(p), 0)
}
