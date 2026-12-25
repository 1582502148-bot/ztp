// 新手使用指引：按真实部署业务流程排的 7 步，弹窗与工作台卡片共用这一份数据
// route 必须是 router.js 里真实存在的 path（由 guide.test.js 校验）
export const GUIDE_STORAGE_KEY = 'ztp.guide.seen'
export const GUIDE_STEP_KEY = 'ztp.guide.step'

export const guideSteps = [
  {
    key: 'services',
    title: '启动部署服务',
    route: '/tftp',
    routeLabel: '去 TFTP 服务',
    desc:
      '设备上电后先找 TFTP 拿配置和镜像。到 TFTP 服务页点「启动」，端口保持 69 即可；' +
      '需要给设备自动分配临时管理地址时，再去 DHCP 服务页把 DHCP 也启动起来。',
    done: '顶栏的 TFTP / DHCP 徽标变成运行中，就说明服务已经就绪。',
    extraRoutes: [{ path: '/dhcp', label: '去 DHCP 服务' }],
  },
  {
    key: 'files',
    title: '放好部署文件',
    route: '/files',
    routeLabel: '去部署文件',
    desc:
      '把每台设备的配置放到 configuration/<SN>.cfg（文件名就是设备序列号），' +
      '要升级的镜像放到 version/ 下。目录位置以页面顶部显示的路径为准，也可以从工具菜单直接打开目录。',
    done: '在部署文件页能看到 configuration 下的 .cfg 与 version 下的镜像文件。',
  },
  {
    key: 'devices',
    title: '建设备（建台账）',
    route: '/devices',
    routeLabel: '去设备',
    desc:
      '在设备页新增或批量导入设备，至少填序列号、管理IP 与型号。' +
      '台账是后面预检、下发和回采的依据，序列号必须与设备实际 SN 一致。',
    done: '设备表里有行，且「配置文件」列不显示红色缺失。',
  },
  {
    key: 'models',
    title: '配型号 / 生成引导脚本',
    route: '/models',
    routeLabel: '去型号',
    desc:
      '在型号库维护该型号的升级、补丁命令模板；需要设备自动开局时，' +
      '再到脚本生成页生成 ztp_script.py 并放进部署文件。型号留空的设备只做开局、不升级。',
    done: '型号库里有对应型号；需要自动开局时，引导脚本已生成并放进 scripts 目录。',
    extraRoutes: [{ path: '/script', label: '去脚本生成' }],
  },
  {
    key: 'preflight',
    title: '跑部署预检',
    route: '/',
    routeLabel: '回工作台',
    desc:
      '工作台的预检卡片会一次性检查服务状态、目录、设备与版本文件是否齐备，' +
      '缺什么就在卡片上点对应的操作按钮直接修复。',
    done: '预检项全部通过，或剩余项都已按提示处理。',
  },
  {
    key: 'monitor',
    title: '开局并看下发监控',
    route: '/monitor',
    routeLabel: '去下发监控',
    desc:
      '设备上电后按 DHCP option66/67 找到 TFTP，拉取引导脚本与配置。' +
      '下发监控页能看到每台设备的连接记录与下发结果。',
    done: '设备出现在连接记录里，状态推进到已下发配置 / 升级完成。',
  },
  {
    key: 'recall',
    title: '配置回采与比对',
    route: '/recall',
    routeLabel: '去配置回采',
    desc:
      '开局后把设备实际配置采回来做比对。先选「管理IP 优先接口」，' +
      '再点「从下发配置提取」，管理IP 与登录凭据会自动填好（v1.1.3 起支持），不必逐台手输。',
    done: '回采成功并看到 Diff，差异符合预期。',
  },
]

// 「看过一次就不再自动弹」的标记；换机器/清缓存会重看一遍，对新人不是坏事
export function hasSeenGuide() {
  return localStorage.getItem(GUIDE_STORAGE_KEY) === '1'
}

export function markGuideSeen() {
  localStorage.setItem(GUIDE_STORAGE_KEY, '1')
}

// 只记「走到第几步」，不做严格业务校验：严格校验要读各页状态，容易误判反而误导新人
export function readDoneCount() {
  const n = Number(localStorage.getItem(GUIDE_STEP_KEY))
  if (!Number.isInteger(n) || n < 0) return 0
  return Math.min(n, guideSteps.length)
}

export function writeDoneCount(n) {
  const next = Math.max(readDoneCount(), Math.min(Math.max(n, 0), guideSteps.length))
  localStorage.setItem(GUIDE_STEP_KEY, String(next))
  return next
}
