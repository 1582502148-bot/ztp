# -*- coding: utf-8 -*-
"""设备资产接口：设备列表 + 推导状态 + 磁盘缺文件标记。"""

from collections import Counter

from fastapi import APIRouter, Request

from ..state import STATUS_ORDER
from model_store import model_names

router = APIRouter(prefix='/api/devices', tags=['devices'])


@router.get('')
def list_devices(request: Request):
    st = request.app.state.ztp
    rows = st.devices_view()
    counts = Counter(r['status'] for r in rows)
    return {
        'devices': rows,
        'summary': {k: counts.get(k, 0) for k in STATUS_ORDER},
        'missing': {
            'config': sum(1 for r in rows if r['config_missing']),
            'version': sum(1 for r in rows if r['version_missing']),
        },
        'models': model_names(st.models),
        'config_dir': st.config_dir,
        'version_dir': st.version_dir,
    }


@router.put('')
def save_devices(request: Request, body: dict):
    return request.app.state.ztp.update_devices((body or {}).get('devices') or {})


@router.post('/batch')
def batch_add(request: Request, body: dict):
    body = body or {}
    return request.app.state.ztp.batch_add_devices(body.get('sns') or [], body.get('model') or '')


@router.post('/scan-config')
def scan_config(request: Request):
    """扫描 configuration 目录：文件名去后缀即 SN，前端据此按序自动建行。"""
    return request.app.state.ztp.scan_config_dir()


@router.post('/import')
def import_devices(request: Request, body: dict):
    return request.app.state.ztp.import_devices_file((body or {}).get('path') or '')


@router.post('/template')
def device_template(body: dict = None):
    """导入模板：列名与 import_devices_file 的别名表一致；传 path 则直接落盘，否则返回内容供浏览器下载。"""
    import csv
    import io
    import os

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['设备名称', 'SN序列号', '设备型号', '版本文件', '配置文件', '补丁文件'])
    writer.writerow(['示例-汇聚交换机', '219801A0W8208E000001', 'S5560X-30C-EI',
                     'S5560X-CMW710-R7624P03.ipe', '219801A0W8208E000001.cfg', ''])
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
    return {'ok': True, 'filename': '设备导入模板.csv', 'content': content}


@router.get('/config')
def get_config(request: Request, file: str = ''):
    return request.app.state.ztp.read_config_file(file)


@router.put('/config')
def save_config(request: Request, body: dict):
    return request.app.state.ztp.save_config_file(body or {})
