# -*- coding: utf-8 -*-
"""部署文件浏览：configuration / scripts / version 三个目录的清单与文本预览。"""

from fastapi import APIRouter, Request

router = APIRouter(prefix='/api/files', tags=['files'])


@router.get('')
def list_files(request: Request, kind: str = 'config'):
    return request.app.state.ztp.files_view(kind)


@router.get('/read')
def read_file(request: Request, kind: str = 'config', name: str = ''):
    return request.app.state.ztp.read_deploy_file(kind, name)
