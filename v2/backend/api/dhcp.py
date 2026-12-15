# -*- coding: utf-8 -*-
"""DHCP 页接口：一屏数据（配置/池水位/租约/报文）、启停、参数保存、清空会话。"""

from fastapi import APIRouter, Request

router = APIRouter(prefix='/api/dhcp', tags=['dhcp'])


@router.get('')
def dhcp_view(request: Request):
    return request.app.state.ztp.dhcp_view()


@router.put('')
def save_config(request: Request, body: dict):
    return request.app.state.ztp.update_dhcp_config(body)


@router.post('/start')
def start(request: Request):
    return request.app.state.ztp.start_dhcp()


@router.post('/stop')
def stop(request: Request):
    return request.app.state.ztp.stop_dhcp()


@router.get('/packets')
def packets(request: Request):
    return {'packets': request.app.state.ztp.dhcp_tracker.packets(200)}


@router.post('/clear')
def clear_sessions(request: Request):
    """清空会话/报文显示（只清本模块的展示状态，不动服务的 leases）。"""
    request.app.state.ztp.dhcp_tracker.clear()
    return {'ok': True, 'message': '已清空报文与租约显示（不影响服务已分配的地址）'}
