# -*- coding: utf-8 -*-
"""配置回采接口：参数/凭据、执行控制、结果与 Diff。"""

from fastapi import APIRouter, Request

router = APIRouter(prefix='/api/recall', tags=['recall'])


@router.get('')
def view(request: Request):
    return request.app.state.ztp.recall.view()


@router.put('/settings')
def settings(request: Request, body: dict):
    return request.app.state.ztp.recall.update_settings(body or {})


@router.get('/device/secret')
def device_secret(request: Request, device: str = ''):
    return request.app.state.ztp.recall.reveal_pwd(device)


@router.put('/device')
def device(request: Request, body: dict):
    body = body or {}
    return request.app.state.ztp.recall.update_device(body.get('device') or '', body)


@router.post('/extract')
def extract(request: Request, body: dict):
    return request.app.state.ztp.recall.extract_creds((body or {}).get('device') or '')


@router.post('/run')
def run(request: Request, body: dict):
    body = body or {}
    return request.app.state.ztp.recall.run(body.get('devices') or [], body.get('compare', True))


@router.post('/stop')
def stop(request: Request):
    return request.app.state.ztp.recall.stop()


@router.get('/diff')
def diff(request: Request, device: str = ''):
    return request.app.state.ztp.recall.diff(device)


# ---------------------------------------------------------------- 自动回采
@router.get('/auto/status')
def auto_status(request: Request):
    return request.app.state.ztp.autorecall.status()


@router.post('/auto/start')
def auto_start(request: Request, body: dict):
    body = body or {}
    cfg = request.app.state.ztp.recall.load()
    return request.app.state.ztp.autorecall.start(
        concurrency=body.get('concurrency') or cfg.get('concurrency') or 10,
        probe_total_timeout=body.get('probe_total_timeout') or 600,
        user=body.get('user') or '', pwd=body.get('pwd') or '',
        port=body.get('port') or 22, cmds=cfg.get('commands'),
        cred_extract=body.get('cred_extract', True))


@router.post('/auto/stop')
def auto_stop(request: Request):
    return request.app.state.ztp.autorecall.stop()
