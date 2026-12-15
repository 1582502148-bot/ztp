export function fmtTime(ts) {
  if (!ts) return ''
  const d = new Date(typeof ts === 'number' ? ts * 1000 : Date.parse(ts))
  if (Number.isNaN(d.getTime())) return String(ts)
  const p = (n) => String(n).padStart(2, '0')
  return `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
}

export function fmtDateTime(ts) {
  if (!ts) return ''
  const d = typeof ts === 'number' ? new Date(ts * 1000) : new Date(ts)
  if (Number.isNaN(d.getTime())) return String(ts)
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

export const LEVEL_LABEL = { ok: '通过', warn: '注意', error: '异常', idle: '待处理' }

export function topicLabel(topic = '') {
  if (topic.startsWith('tftp.')) return 'TFTP'
  if (topic.startsWith('dhcp.')) return 'DHCP'
  if (topic === 'log') return 'LOG'
  return 'EVT'
}

export function describeEvent(ev) {
  const p = ev.payload || {}
  const topic = ev.topic || ''
  if (topic === 'tftp.transfer') {
    return `${p.filename || '?'} · ${p.status || '完成'} · ${p.client || ''}${p.speed_bps ? ' · ' + Math.round(p.speed_bps / 1024) + ' KB/s' : ''}`
  }
  if (topic === 'tftp.transfer_start') {
    return `${p.filename || '?'} 开始拉取 · ${p.client || ''}`
  }
  if (topic === 'tftp.config_downloaded') {
    return `${p.filename || '?'} 已被设备拉走`
  }
  if (topic.startsWith('dhcp.')) {
    return `${topic.split('.')[1].toUpperCase()} ${p.mac || ''} → ${p.ip || ''}`
  }
  try {
    return JSON.stringify(p).slice(0, 180)
  } catch (e) {
    return String(p)
  }
}
