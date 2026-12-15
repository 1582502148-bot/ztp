# -*- coding: utf-8 -*-
"""部署预检接口：GET 取 7 条结构化结果，POST 执行条目上的动作按钮。

动作分两类：
  · 后端可执行（启停服务、同步网卡 IP、打开目录、查端口占用）→ 直接返回执行结果；
  · 纯导航（去 DHCP / 脚本 / 设备页）→ 返回 navigate，由前端路由跳转。
"""

from fastapi import APIRouter, Request

from ..nets import port_owner

router = APIRouter(prefix='/api/preflight', tags=['preflight'])

# kind -> 前端路由
NAV_ACTIONS = {
    'open_dhcp_page': '/dhcp',
    'open_script_page': '/script',
    'open_devices_page': '/devices',
}


@router.get('')
def get_preflight(request: Request):
    st = request.app.state.ztp
    items = st.preflight()
    summary = {
        'ok': len([i for i in items if i['level'] == 'ok']),
        'warn': len([i for i in items if i['level'] == 'warn']),
        'error': len([i for i in items if i['level'] == 'error']),
        'idle': len([i for i in items if i['level'] == 'idle']),
    }
    return {'items': items, 'summary': summary}


@router.post('/action')
def run_action(request: Request, body: dict):
    st = request.app.state.ztp
    kind = ((body or {}).get('kind') or '').strip()
    if kind == 'start_tftp':
        return st.start_tftp()
    if kind == 'start_dhcp':
        return st.start_dhcp()
    if kind == 'stop_dhcp':
        return st.stop_dhcp()
    if kind == 'sync_nic_ip':
        return st.sync_nic_ip()
    if kind == 'open_config_dir':
        return st.open_in_explorer(st.config_dir)
    if kind == 'open_version_dir':
        return st.open_in_explorer(st.version_dir)
    if kind == 'port_owner':
        return port_owner(st.tftp_port)
    if kind in NAV_ACTIONS:
        return {'ok': True, 'message': '已为你跳转', 'navigate': NAV_ACTIONS[kind]}
    return {'ok': False, 'message': '未知动作：%s' % (kind or '(空)')}
