// DHCP 表单的前端即时校验（与后端 validate_dhcp 同口径的轻量版，权威判定仍在后端）
export function isIPv4(text) {
  const parts = String(text || '').trim().split('.')
  if (parts.length !== 4) return false
  return parts.every((p) => /^\d{1,3}$/.test(p) && Number(p) >= 0 && Number(p) <= 255)
}

function ipToInt(ip) {
  return ip.split('.').reduce((acc, p) => acc * 256 + Number(p), 0)
}

function maskToInt(mask) {
  if (!isIPv4(mask)) return null
  const bits = ipToInt(mask) >>> 0
  const inv = ~bits >>> 0
  if ((inv & (inv + 1)) !== 0) return null
  return bits
}

function sameSubnet(a, b, mask) {
  const m = maskToInt(mask)
  if (m === null || !isIPv4(a) || !isIPv4(b)) return false
  return (ipToInt(a) & m) === (ipToInt(b) & m)
}

export function validateDhcpForm(form) {
  const errors = []
  const warnings = []
  const labels = {
    server_ip: '服务器IP', pool_start: '地址池开始', pool_end: '地址池结束',
    gateway: '网关', tftp: 'option66',
  }
  for (const [key, label] of Object.entries(labels)) {
    const v = (form[key] || '').trim()
    if (v && !isIPv4(v)) errors.push(`${label} 不是合法 IPv4 地址：${v}`)
  }
  const mask = (form.subnet || '').trim() || '255.255.255.0'
  if (maskToInt(mask) === null) errors.push(`子网掩码不合法：${mask}`)
  if (errors.length) return { errors, warnings }

  if (!form.server_ip) errors.push('服务器IP(本机) 不能为空')
  const start = (form.pool_start || '').trim()
  const end = (form.pool_end || '').trim()
  if (!start) errors.push('地址池开始不能为空')
  if (!end) errors.push('地址池结束不能为空')
  if (start && end && isIPv4(start) && isIPv4(end)) {
    if (ipToInt(start) > ipToInt(end)) errors.push(`地址池开始 ${start} 不能大于结束 ${end}`)
    if (!sameSubnet(start, end, mask)) errors.push('地址池开始与结束不在同一子网')
    if (form.server_ip && !sameSubnet(form.server_ip, start, mask)) {
      warnings.push(`地址池与服务器IP ${form.server_ip} 不在同一子网，设备可能拿不到地址`)
    }
    const s = ipToInt(start)
    const e = ipToInt(end)
    const srv = ipToInt(form.server_ip || '0.0.0.0')
    if (srv >= s && srv <= e) warnings.push(`服务器IP ${form.server_ip} 落在地址池内，建议排除在池外`)
  }
  if (form.gateway && form.server_ip && !sameSubnet(form.server_ip, form.gateway, mask)) {
    warnings.push(`网关 ${form.gateway} 与服务器IP ${form.server_ip} 不在同一子网`)
  }
  if (form.bootfile && form.bootfile !== 'scripts/ztp_script.py') {
    warnings.push(`option67 当前为 ${form.bootfile}，推荐 scripts/ztp_script.py`)
  }
  return { errors, warnings }
}
