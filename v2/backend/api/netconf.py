# -*- coding: utf-8 -*-
"""NETCONF 接口：连接管理 + 操作分发 + 订阅。

所有会阻塞 SSH 通道的调用一律 run_in_threadpool——NETCONF 是同步 IO，
直接在协程里调会把 uvicorn 事件循环卡死，拖慢 TFTP/DHCP 的 WS 推送。
"""

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool

router = APIRouter(prefix='/api/netconf', tags=['netconf'])


@router.get('/status')
def status(request: Request):
    return request.app.state.ztp.netconf.status()


@router.post('/connect')
async def connect(request: Request, body: dict):
    body = body or {}
    st = request.app.state.ztp.netconf
    return await run_in_threadpool(
        st.connect, body.get('host') or '', body.get('port') or 830,
        body.get('username') or '', body.get('password') or '', body.get('timeout') or 15)


@router.post('/close')
async def close(request: Request):
    st = request.app.state.ztp.netconf
    await run_in_threadpool(st.close)
    return {'ok': True, 'message': '会话已关闭'}


@router.post('/call')
async def call(request: Request, body: dict):
    body = body or {}
    st = request.app.state.ztp.netconf
    return await run_in_threadpool(st.call, body.get('op') or '', body.get('params') or {})


@router.post('/subscribe')
async def subscribe(request: Request, body: dict):
    body = body or {}
    st = request.app.state.ztp.netconf
    return await run_in_threadpool(st.subscribe, body.get('stream') or 'NETCONF',
                                   body.get('filter_xml') or None)


@router.post('/unsubscribe')
async def unsubscribe(request: Request):
    st = request.app.state.ztp.netconf
    return await run_in_threadpool(st.unsubscribe)
