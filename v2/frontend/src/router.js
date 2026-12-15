import Connections from './views/Connections.vue'
import Dashboard from './views/Dashboard.vue'
import Devices from './views/Devices.vue'
import Dhcp from './views/Dhcp.vue'
import Files from './views/Files.vue'
import Models from './views/Models.vue'
import Monitor from './views/Monitor.vue'
import Netconf from './views/Netconf.vue'
import Recall from './views/Recall.vue'
import ScriptGen from './views/ScriptGen.vue'
import Tftp from './views/Tftp.vue'

// 路由表即侧边栏分组（十页与 v1 截图一一对应）
export const routes = [
  {
    path: '/', group: '总览', title: '工作台', icon: 'gauge',
    subtitle: '部署健康度 · 预检项一键修复',
    component: Dashboard,
  },
  {
    path: '/tftp', group: '部署服务', title: 'TFTP 服务', icon: 'server',
    subtitle: '启动文件与配置下发',
    component: Tftp,
  },
  {
    path: '/dhcp', group: '部署服务', title: 'DHCP 服务', icon: 'router',
    subtitle: '地址池、option66/67 与实时租约',
    component: Dhcp,
  },
  {
    path: '/monitor', group: '部署服务', title: '下发监控', icon: 'monitor',
    subtitle: '设备连接记录与下发状态',
    component: Monitor,
  },
  {
    path: '/files', group: '部署服务', title: '部署文件', icon: 'folder',
    subtitle: 'configuration / scripts / version 目录',
    component: Files,
  },
  {
    path: '/devices', group: '资产', title: '设备', icon: 'devices',
    subtitle: '设备表、型号关联与磁盘资产校验',
    component: Devices,
  },
  {
    path: '/models', group: '资产', title: '型号', icon: 'box',
    subtitle: '升级/补丁命令模板库',
    component: Models,
  },
  {
    path: '/script', group: '工具', title: '脚本生成', icon: 'code',
    subtitle: '引导脚本 ztp_script.py',
    component: ScriptGen,
  },
  {
    path: '/netconf', group: '工具', title: 'NETCONF', icon: 'terminal',
    subtitle: '分栏 IDE：操作表单 + XML 报文',
    component: Netconf,
  },
  {
    path: '/connections', group: '工具', title: '连接记录', icon: 'list',
    subtitle: 'tftp_transfers.log 检索',
    component: Connections,
  },
  {
    path: '/recall', group: '工具', title: '配置回采', icon: 'download',
    subtitle: 'SSH 回采 + Monaco Diff 比对',
    component: Recall,
  },
]

export const groups = routes.reduce((acc, r) => {
  let g = acc.find((x) => x.title === r.group)
  if (!g) {
    g = { title: r.group, routes: [] }
    acc.push(g)
  }
  g.routes.push(r)
  return acc
}, [])

export function findRoute(path) {
  return routes.find((r) => r.path === path) || routes[0]
}
