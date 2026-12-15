# -*- coding: utf-8 -*-
"""工作台聚合接口：KPI、状态分布、路径、服务状态（一屏一次取完，避免首屏瀑布请求）。"""

import os
import time

from fastapi import APIRouter, Request

from .. import VERSION

router = APIRouter(prefix='/api', tags=['dashboard'])


@router.get('/overview')
def overview(request: Request):
    st = request.app.state.ztp
    data = st.overview()
    data['services'] = st.status()
    data['server'] = {
        'version': VERSION,
        'ts': time.time(),
        'ws_clients': request.app.state.ws.count(),
        'logs_path': os.path.join(st.tftp_root, 'logs', 'tftp_transfers.log'),
    }
    return data
