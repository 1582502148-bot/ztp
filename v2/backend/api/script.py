# -*- coding: utf-8 -*-
"""脚本生成接口：一屏摘要、统一/单设备生成、手动指定网卡 IP。"""

from fastapi import APIRouter, Request

router = APIRouter(prefix='/api/script', tags=['script'])


@router.get('')
def script_view(request: Request):
    return request.app.state.ztp.script_view()


@router.post('/unified')
def unified(request: Request):
    return request.app.state.ztp.generate_unified()


@router.post('/single')
def single(request: Request, body: dict):
    return request.app.state.ztp.generate_single((body or {}).get('device') or '')


@router.put('/config')
def config(request: Request, body: dict):
    return request.app.state.ztp.update_script_config(body or {})


@router.post('/save')
def save_script(request: Request, body: dict):
    return request.app.state.ztp.save_script(body or {})
