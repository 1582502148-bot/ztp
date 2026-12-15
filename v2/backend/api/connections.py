# -*- coding: utf-8 -*-
"""连接记录接口：传输日志（含 SN 反推与文件类型）。"""

from fastapi import APIRouter, Request

router = APIRouter(prefix='/api/connections', tags=['connections'])


@router.get('')
def connections(request: Request, limit: int = 500):
    limit = max(1, min(int(limit or 500), 2000))
    return request.app.state.ztp.connections_view(limit)
