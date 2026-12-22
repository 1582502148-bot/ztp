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

// 字节 / 速率统一口径，避免各页各写一份 fmtBytes 后单位不一致
export function fmtBytes(n, empty = '0 B') {
  const v = Number(n) || 0
  if (!v) return empty
  if (v < 1024) return `${v} B`
  if (v < 1024 * 1024) return `${(v / 1024).toFixed(1)} KB`
  if (v < 1024 * 1024 * 1024) return `${(v / 1024 / 1024).toFixed(2)} MB`
  return `${(v / 1024 / 1024 / 1024).toFixed(2)} GB`
}

export function fmtSpeed(bps, empty = '—') {
  const v = Number(bps) || 0
  if (!v) return empty
  if (v > 1024 * 1024) return `${(v / 1024 / 1024).toFixed(2)} MB/s`
  return `${Math.round(v / 1024)} KB/s`
}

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
