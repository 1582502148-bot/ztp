# -*- coding: utf-8 -*-
"""下发监控接口：设备状态 + 连接记录 + 活动传输（WS 负责增量，这里给全量底稿）。"""

from fastapi import APIRouter, Request

router = APIRouter(prefix='/api/monitor', tags=['monitor'])


@router.get('')
def monitor(request: Request):
    return request.app.state.ztp.monitor_view()


@router.get('/connections')
def connections(request: Request, limit: int = 200):
    limit = max(1, min(int(limit or 200), 1000))
    return {'connections': request.app.state.ztp.recent_transfers(limit)}
