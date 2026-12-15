# -*- coding: utf-8 -*-
"""型号库接口：读取 / 整表保存（导入导出走 xlsx_io / model_store，后续页面用）。"""

from fastapi import APIRouter, Request

import model_store

router = APIRouter(prefix='/api/models', tags=['models'])


@router.get('')
def list_models(request: Request):
    st = request.app.state.ztp
    return {
        'models': st.models,
        'names': model_store.model_names(st.models),
        'fields': list(model_store.MODEL_FIELDS),
        'headers': list(model_store.EXPORT_HEADERS),
    }


@router.put('')
def save_models(request: Request, body: dict):
    return request.app.state.ztp.update_models((body or {}).get('models') or {})


@router.post('/import')
def import_models(request: Request, body: dict):
    return request.app.state.ztp.import_models_file((body or {}).get('path') or '')


@router.post('/template')
def model_template(body: dict = None):
    """型号导入模板：列名取自 model_store.EXPORT_HEADERS；传 path 则直接落盘，否则返回内容供浏览器下载。"""
    import csv
    import io
    import os

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(model_store.EXPORT_HEADERS)
    writer.writerow(['S5560X-30C-EI', 'S5560X', 'S5560X-CMW710-R7624P03.ipe',
                     'boot-loader file flash:/{version} all main', '', 'reboot force',
                     '', '', 'install commit'])
    content = '\ufeff' + buf.getvalue()
    path = ((body or {}).get('path') or '').strip()
    if path:
        try:
            folder = os.path.dirname(os.path.abspath(path))
            if folder:
                os.makedirs(folder, exist_ok=True)
            with open(path, 'w', encoding='utf-8-sig', newline='') as f:
                f.write(content.lstrip('\ufeff'))
        except Exception as e:
            return {'ok': False, 'message': '写入模板失败：%s' % e}
        return {'ok': True, 'message': '模板已保存：%s' % path}
    return {'ok': True, 'filename': '型号导入模板.csv', 'content': content}


@router.post('/export')
def export_models(request: Request, body: dict):
    return request.app.state.ztp.export_models_file((body or {}).get('path') or '')


@router.post('/restore-defaults')
def restore_defaults(request: Request):
    return request.app.state.ztp.restore_default_models()
