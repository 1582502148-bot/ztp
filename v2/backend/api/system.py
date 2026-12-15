# -*- coding: utf-8 -*-
"""系统级接口：运行信息 / 网卡枚举 / 打开目录 / 端口占用 / 同步本机 IP。"""

import platform
import sys
import time

from fastapi import APIRouter, Request

from .. import VERSION
from ..nets import list_ipv4, port_owner, primary_ip

router = APIRouter(prefix='/api/system', tags=['system'])


@router.get('/info')
def info(request: Request):
    st = request.app.state.ztp
    ip, nic = primary_ip()
    return {
        'version': VERSION,
        'ts': time.time(),
        'platform': platform.platform(),
        'python': sys.version.split()[0],
        'app_root': st.app_root,
        'config_path': st.config_path,
        'tftp_root': st.tftp_root,
        'config_dir': st.config_dir,
        'version_dir': st.version_dir,
        'primary_ip': ip,
        'primary_nic': nic,
        'session_start': st.session_start.strftime('%Y-%m-%d %H:%M:%S'),
        'ws_clients': request.app.state.ws.count(),
    }


@router.get('/nic')
def nic():
    ip, name = primary_ip()
    return {'nics': list_ipv4(), 'primary': {'ip': ip, 'name': name}}


@router.post('/open')
def open_path(request: Request, body: dict):
    st = request.app.state.ztp
    target = (body or {}).get('path') or ''
    if (body or {}).get('kind'):
        # 允许按语义打开（配置目录 / 版本目录 / 日志文件），前端不必硬编码路径
        kind = body.get('kind')
        target = {
            'config_dir': st.config_dir,
            'version_dir': st.version_dir,
            'tftp_root': st.tftp_root,
            'logs_dir': st.tftp_root + '/logs',
        }.get(kind, target)
    return st.open_in_explorer(target)


@router.get('/port-owner')
def owner(port: int = 69, proto: str = 'udp'):
    return port_owner(port, proto)


@router.post('/sync-nic-ip')
def sync_nic_ip(request: Request):
    return request.app.state.ztp.sync_nic_ip()


@router.get('/update/status')
def update_status(request: Request):
    return request.app.state.updates.snapshot()


@router.post('/update/check')
def update_check(request: Request):
    return request.app.state.updates.check()


@router.post('/update/download')
def update_download(request: Request):
    return request.app.state.updates.start_download()


@router.post('/update/apply')
def update_apply(request: Request):
    return request.app.state.updates.apply()
