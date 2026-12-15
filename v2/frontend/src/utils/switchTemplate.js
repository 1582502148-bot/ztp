// 交换机配置模板（与 v1 refresh_switch_template 逐字一致）
// 用途：交换机自己发 DHCP，本机只做 TFTP 文件服务器（H3C Comware V7）

export function maskToPrefix(mask) {
  const parts = String(mask || '').split('.').map(Number)
  if (parts.length !== 4 || parts.some((n) => Number.isNaN(n) || n < 0 || n > 255)) {
    return mask || ''
  }
  const bits = parts.reduce((acc, n) => (acc << 8) | n, 0) >>> 0
  // 必须是连续 1 前缀，否则原样返回（让用户看到掩码写错了）
  const inv = (~bits) >>> 0
  if ((inv & (inv + 1)) !== 0) return mask
  return String(32 - Math.log2(inv + 1))
}

const ph = (v) => (v && String(v).trim() ? String(v).trim() : 'X.X.X.X')

export function buildSwitchTemplate({ pcIp = '', gateway = '', network = '', mask = '255.255.255.0', bootfile = 'scripts/ztp_script.py' } = {}) {
  let gw = gateway.trim()
  const net = network.trim()
  if (!gw && net) {
    const parts = net.split('.')
    if (parts.length === 4) gw = `${parts.slice(0, 3).join('.')}.1`
  }
  const prefix = maskToPrefix(mask)
  const ts = new Date()
  const p = (n) => String(n).padStart(2, '0')
  const stamp = `${ts.getFullYear()}-${p(ts.getMonth() + 1)}-${p(ts.getDate())} ${p(ts.getHours())}:${p(ts.getMinutes())}:${p(ts.getSeconds())}`

  return [
    '# ============================================',
    `# 交换机配置模板（DHCP 服务模式）  生成时间 ${stamp}`,
    '# 说明：工具内置 DHCP 已关闭，由交换机自己发地址；',
    '#       PC（本机）仅作为 TFTP 文件服务器。',
    '# ============================================',
    '',
    '# 1) DHCP 必须先有 SVI 网关；这里把 VLAN 1 当默认网关接口',
    'interface Vlan-interface1',
    ` ip address ${ph(gw)} ${mask}`,
    ' quit',
    '',
    '# 2) 全局启用 DHCP server，定义「ztp」地址池',
    'dhcp enable',
    'dhcp server ip-pool ztp',
    ` network ${ph(net)} ${prefix}`,
    ` gateway-list ${ph(gw)}`,
    ` tftp-server ip-address ${ph(pcIp)}`,
    ` bootfile-name ${bootfile}`,
    ' dns-list 8.8.8.8',
    ' quit',
    '',
    '# 3) 保存',
    'save force',
    '',
    '# 4) 验收命令',
    '#   display dhcp server ip-pool ztp',
    '#   display dhcp server conflict all',
    '#   <H3C> reset dhcp server ip-in-use all      # 强制清掉旧分配',
    '# 5) 把脚本/配置丢到 TFTP 根目录（自动创建）：',
    '#   <根目录>/scripts/ztp_script.py',
    '#   <根目录>/configuration/<设备SN>.cfg',
    '#   <根目录>/version/<型号>.ipe（启动文件）',
    '',
  ].join('\n')
}
