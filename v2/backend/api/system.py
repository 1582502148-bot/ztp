# -*- coding: utf-8 -*-
"""系统级接口：运行信息 / 网卡枚举 / 打开目录 / 端口占用 / 同步本机 IP。"""

import os
import platform
import sys
import time

from fastapi import APIRouter, Request

from .. import BUNDLE_ROOT, APP_ROOT, VERSION
from ..nets import list_ipv4, port_owner, primary_ip

router = APIRouter(prefix='/api/system', tags=['system'])

_CHANGELOG_NAMES = ('CHANGELOG.md', 'changelog.md')


def _changelog_text():
    """更新日志：源码在仓库根、打包后在 _MEIPASS 根（build.spec 已作为 datas 收集）。"""
    for root in (APP_ROOT, BUNDLE_ROOT):
        for name in _CHANGELOG_NAMES:
            path = os.path.join(root, name)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, 'r', encoding='utf-8', errors='replace') as f:
                    return f.read()
            except Exception:
                continue
    return ''


def _parse_changelog(text):
    """把 CHANGELOG.md 解析成 [{version, date, sections:[{title, items[]}]}]。"""
    versions, cur, section = [], None, None
    for raw in (text or '').splitlines():
        line = raw.rstrip()
        if line.startswith('## '):
            title = line[3:].strip()
            head, _, date = title.partition(']')
            cur = {'version': head.lstrip('[').strip(), 'date': date.lstrip(' -').strip(),
                   'sections': []}
            versions.append(cur)
            section = None
        elif line.startswith('### ') and cur is not None:
            section = {'title': line[4:].strip(), 'items': []}
            cur['sections'].append(section)
        elif line.startswith('- ') and cur is not None:
            if section is None:
                section = {'title': '其他', 'items': []}
                cur['sections'].append(section)
            section['items'].append(line[2:].strip())
    return versions


@router.get('/changelog')
def changelog():
    versions = _parse_changelog(_changelog_text())
    return {'ok': True, 'current': VERSION, 'versions': versions,
            'message': '' if versions else '未找到 CHANGELOG.md'}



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
            'scripts_dir': st.file_dir('scripts'),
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
