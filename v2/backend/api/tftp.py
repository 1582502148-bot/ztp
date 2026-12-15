# -*- coding: utf-8 -*-
"""TFTP 页接口：参数读写、模板参数、活动传输列表。"""

from fastapi import APIRouter, Request

router = APIRouter(prefix='/api/tftp', tags=['tftp'])


@router.get('/config')
def get_config(request: Request):
    st = request.app.state.ztp
    return {
        'tftp': st.status()['tftp'],
        'template': st.tftp_template_config(),
    }


@router.put('/config')
def save_config(request: Request, body: dict):
    return request.app.state.ztp.update_tftp_config(body)


@router.get('/template')
def get_template(request: Request):
    return request.app.state.ztp.tftp_template_config()


@router.put('/template')
def save_template(request: Request, body: dict):
    return request.app.state.ztp.update_template_config(body)


@router.get('/transfers')
def transfers(request: Request):
    return {'transfers': request.app.state.ztp.active_transfers_view()}
