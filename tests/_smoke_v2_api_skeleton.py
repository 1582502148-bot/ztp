# -*- coding: utf-8 -*-
"""v2 骨架冒烟：FastAPI + WebSocket + 静态托管 + 桌面壳（不碰真实配置/真实端口）。

四段：
  S1 静态：v2 目录结构齐备、后端无 tkinter、只绑 127.0.0.1、文件为 LF
  S2 状态：AppState 在临时目录里装载配置、设备状态/缺文件标记、预检 7 条、型号保存
  S3 接口：真起 uvicorn（随机端口）跑 health/overview/preflight/devices/models/services
  S4 事件：WebSocket 连上先收 snapshot，再收到 bus 增量（100ms 合并批）

全程使用 tempfile 临时根目录 + 随机端口，TFTP 用高位端口（免管理员）。
"""
import asyncio
import json
import os
import shutil
import socket
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V2 = os.path.join(ROOT, 'v2')
sys.path.insert(0, ROOT)
sys.path.insert(0, V2)

PASS, FAIL = [], []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, (' | ' + str(detail)) if detail else ''))


def read_raw(path):
    with open(path, 'r', encoding='utf-8', newline='') as f:
        return f.read()


def free_udp_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]
    finally:
        s.close()


def http_json(url, method='GET', payload=None, timeout=8):
    data = json.dumps(payload).encode('utf-8') if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode('utf-8'))


# ------------------------------------------------------------------ S1 静态
for rel in ('backend/__init__.py', 'backend/app.py', 'backend/server.py', 'backend/state.py',
            'backend/ws.py', 'backend/nets.py', 'backend/api/__init__.py',
            'backend/api/system.py', 'backend/api/dashboard.py', 'backend/api/preflight.py',
            'backend/api/services.py', 'backend/api/devices.py', 'backend/api/models.py',
            'backend/update_manager.py', 'desktop.py'):
    check('S1 v2/%s 存在' % rel, os.path.isfile(os.path.join(V2, rel)))

bad = []
for dirpath, _dirs, files in os.walk(os.path.join(V2, 'backend')):
    for fn in files:
        if not fn.endswith('.py'):
            continue
        p = os.path.join(dirpath, fn)
        src = read_raw(p)
        if src.count('\r\n'):
            bad.append(os.path.relpath(p, V2) + ':CRLF')
        for line in src.splitlines():
            s = line.strip()
            if s.startswith(('import tkinter', 'from tkinter')):
                bad.append(os.path.relpath(p, V2) + ':tkinter')
check('S1 后端全 LF 且无 tkinter', not bad, bad[:3])

app_src = read_raw(os.path.join(V2, 'backend', 'app.py'))
srv_src = read_raw(os.path.join(V2, 'backend', 'server.py'))
ws_src = read_raw(os.path.join(V2, 'backend', 'ws.py'))
desk_src = read_raw(os.path.join(V2, 'desktop.py'))
check('S1 有 SPA fallback 与静态托管', 'DIST_DIR' in app_src and 'index.html' in app_src
      and '@app.get(\'/{path:path}\'' in app_src)
check('S1 只绑 127.0.0.1', "host='127.0.0.1'" in srv_src and '127.0.0.1' in srv_src)
check('S1 WS 先快照后增量', "'type': 'snapshot'" in ws_src and "'type': 'events'" in ws_src
      and 'interval=0.1' in ws_src)
check('S1 桌面壳走 pywebview 且关闭前停服务',
      'webview.create_window' in desk_src and 'state.stop_tftp()' in desk_src
      and 'window.events.closing' in desk_src)
check('S1 桌面壳有 WebView2 预检与原生引导',
      'def webview2_available' in desk_src and 'MessageBoxW' in desk_src
      and 'EdgeUpdate' in desk_src
      and 'developer.microsoft.com/microsoft-edge/webview2' in desk_src)
check('S1 桌面窗口失败自动转浏览器兜底',
      'def run_browser_mode' in desk_src and 'def guide_webview2_missing' in desk_src
      and '已转用系统浏览器' in desk_src)


# ------------------------------------------------------------------ 夹具
tmp = tempfile.mkdtemp(prefix='v2_api_')
for d in ('configuration', 'version', 'scripts', 'logs'):
    os.makedirs(os.path.join(tmp, d), exist_ok=True)
open(os.path.join(tmp, 'configuration', 'SN1.cfg'), 'w').close()
open(os.path.join(tmp, 'version', 'V1.ipe'), 'w').close()
open(os.path.join(tmp, 'scripts', 'ztp_script.py'), 'w', encoding='utf-8').write(
    "FILE_SERVER_IP = '192.168.1.9'\n")
json.dump({
    'devices': {
        'SW1': {'device_name': 'SW1', 'sn': 'SN1', 'model': 'H3C S5560',
                'config_file': 'SN1.cfg', 'version_file': 'V1.ipe', 'patch_file': ''},
        'SW2': {'device_name': 'SW2', 'sn': 'SN2', 'model': 'H3C S5560',
                'config_file': '', 'version_file': 'NOPE.ipe', 'patch_file': ''},
    },
    'device_models': {'H3C S5560': {'series': 'H3C', 'default_version': '',
                                    'upgrade_command': 'boot-loader file flash:/{ipe} main',
                                    'upgrade_with_patch_command': '', 'reboot_command': 'reboot force',
                                    'default_patch': '', 'patch_command': '', 'commit_command': ''}},
    'version_dir': os.path.join(tmp, 'version'),
    'config_dir': os.path.join(tmp, 'configuration'),
    'dhcp': {'server_ip': '192.168.1.9', 'pool_start': '192.168.1.100',
             'pool_end': '192.168.1.200', 'subnet': '255.255.255.0',
             'gateway': '192.168.1.1', 'lease': 3600, 'tftp': '192.168.1.9',
             'bootfile': 'scripts/ztp_script.py'},
    'tftp': {'root_dir': tmp, 'port': 69, 'blksize': 1468},
}, open(os.path.join(tmp, 'ztp_config.json'), 'w', encoding='utf-8'), ensure_ascii=False)

handle = None
try:
    from backend.state import AppState
    from backend.server import start as start_server

    st = AppState(app_root=tmp)
    check('S2 装载配置', len(st.devices) == 2 and len(st.models) == 1, len(st.devices))
    check('S2 目录解析到临时根', st.tftp_root == os.path.normpath(tmp)
          and st.config_dir == os.path.normpath(os.path.join(tmp, 'configuration')))

    rows = dict((r['device_name'], r) for r in st.devices_view())
    check('S2 设备状态推导', rows['SW1']['status'] == '待开局'
          and rows['SW2']['status'] == '待开局', [r['status'] for r in rows.values()])
    check('S2 磁盘缺文件标记', rows['SW1']['config_missing'] is False
          and rows['SW2']['config_missing'] is True
          and rows['SW2']['version_missing'] is True)

    ov = st.overview()
    check('S2 KPI 汇总', ov['kpis']['devices'] == 2 and ov['kpis']['configs'] == 1
          and ov['kpis']['versions'] == 1, ov['kpis'])
    check('S2 状态分布键固定', list(ov['status_counts'].keys()) ==
          ['待开局', '已拉取配置', '升级中', '已下发配置', '传输失败'], ov['status_counts'])

    items = st.preflight()
    check('S2 预检 7 条且顺序固定', [i['id'] for i in items] ==
          ['tftp', 'option66', 'option67', 'boot_script', 'config_files', 'version_files', 'dhcp'])
    check('S2 预检用的是临时根', 'SW2' in items[4]['text'], items[4]['text'][:40])
    check('S2 脚本 IP 已被识别', st.script_meta_ip() == '192.168.1.9', st.script_meta_ip())

    r = st.update_models({'X1': {'series': 'nan', 'reboot_command': 'reboot force'}})
    check('S2 型号保存并清洗空值', r['ok'] and r['models']['X1']['series'] == '', r['models'])
    check('S2 配置已落盘', json.load(open(os.path.join(tmp, 'ztp_config.json'), encoding='utf-8'))
          ['device_models']['X1']['series'] == '')

    check('S2 打开不存在目录被拒绝', st.open_in_explorer(os.path.join(tmp, 'nope'))['ok'] is False)
    sync = st.sync_nic_ip()
    check('S2 同步网卡 IP 有明确结果', isinstance(sync, dict) and 'message' in sync, sync)
    # sync 会按本机真实网卡改写 dhcp，后续断言统一回到夹具值
    st.config['dhcp']['server_ip'] = '192.168.1.9'
    st.config['dhcp']['tftp'] = '192.168.1.9'
    st.apply_services()

    # ---------------------------------------------------- S2 onedir 更新脚本
    import updater
    check('S2 updater 提供 onedir 三函数', all(hasattr(updater, f) for f in
          ('current_app_dir', 'pick_dir_asset', 'build_dir_update_cmd', 'apply_dir_update')))
    cmd = updater.build_dir_update_cmd(r'C:\App\ZTP_Tool', r'C:\Temp\newpkg', 'ZTP_Tool.exe', pid=1234)
    check('S2 目录更新脚本含 robocopy 与回滚', 'robocopy' in cmd and ':rollback' in cmd
          and 'ZTP_Tool.exe' in cmd and '_internal.old' in cmd)
    check('S2 目录更新脚本等旧进程退出后启动新 exe', 'tasklist' in cmd and 'start' in cmd)
    name, url = updater.pick_dir_asset([{'name': 'ZTP_Tool.zip', 'browser_download_url': 'u1'},
                                        {'name': 'ZTP_Integrated_Tool.exe', 'browser_download_url': 'u2'}])
    check('S2 目录资产优先选目录 zip', name == 'ZTP_Tool.zip' and url == 'u1')
    check('S2 源码模式 current_app_dir 为 None', updater.current_app_dir() is None)
    check('S2 正式版高于同核心 alpha', updater.is_newer('2.0.0', '2.0.0-alpha.1') is True)
    check('S2 预发布序号与阶段可比较', updater.is_newer('2.0.0-alpha.2', '2.0.0-alpha.1') is True
          and updater.is_newer('2.0.0-beta.1', '2.0.0-alpha.2') is True)

    # ---------------------------------------------------- S2 WebView2 探测
    import desktop as _desktop
    check('S2 WebView2 探测返回布尔不抛异常', isinstance(_desktop.webview2_available(), bool))

    # -------------------------------------------------------------- S3 HTTP
    handle = start_server(state=st)
    base = handle.base_url
    check('S3 绑定 127.0.0.1 随机端口', handle.port > 0 and '127.0.0.1' in base, base)

    h = http_json(base + '/api/health')
    check('S3 /api/health', h.get('ok') is True and h.get('version'))

    o = http_json(base + '/api/overview')
    check('S3 /api/overview 一屏取完', o['kpis']['devices'] == 2
          and 'services' in o and 'paths' in o and o['server']['ws_clients'] >= 0)

    p = http_json(base + '/api/preflight')
    check('S3 /api/preflight 结构', len(p['items']) == 7 and set(p['summary']) ==
          {'ok', 'warn', 'error', 'idle'}, p['summary'])

    d = http_json(base + '/api/devices')
    check('S3 /api/devices 带模型下拉与缺失统计', len(d['devices']) == 2
          and d['models'] == ['X1'] and d['missing']['config'] == 1, d['missing'])

    # ---------------------------------------------------------- S3 设备写操作
    res = http_json(base + '/api/devices', 'PUT', {'devices': {
        'A': {'sn': 'DUP1', 'model': 'X1'}, 'B': {'sn': 'dup:1', 'model': 'X1'}}})
    check('S3 重复 SN（归一化后）被拒绝', res['ok'] is False and 'SN 重复' in res['message'], res['message'])
    res = http_json(base + '/api/devices', 'PUT', {'devices': {'A': {'sn': 'S1', 'model': 'NoSuchModel'}}})
    check('S3 未知型号被拒绝', res['ok'] is False and '不在型号库' in res['message'], res['message'])
    res = http_json(base + '/api/devices', 'PUT', {'devices': {
        'SW1': {'sn': 'sn1', 'model': 'X1', 'config_file': 'SN1.cfg'},
        'SW9': {'sn': 'sn:9', 'model': 'X1'}}})
    check('S3 SN 归一化保存', res['ok'] is True and res['devices']['SW9']['sn'] == 'SN9', res.get('devices'))
    check('S3 空配置自动按 SN 匹配并告警',
          res['devices']['SW9']['config_file'] == '' and any('未指定配置文件' in w for w in res['warnings']))

    res = http_json(base + '/api/devices/batch', 'POST', {'sns': ['SN4', 'sn5', 'SN1', ''], 'model': 'X1'})
    check('S3 批量添加去重并归一化', res['ok'] is True and res['added'] == ['SN4', 'SN5']
          and res['skipped'] == ['SN1'], (res['added'], res['skipped']))

    dev_csv = os.path.join(tmp, 'devices_in.csv')
    with open(dev_csv, 'w', encoding='utf-8-sig', newline='') as f:
        f.write('设备名称,SN序列号,设备型号,配置文件,版本文件,补丁文件\n')
        f.write('SW100,sn100,X1,,,\n')
        f.write('缺型号,sn101,,,,\n')
        f.write('SW1,sn102,X1,,,\n')
    res = http_json(base + '/api/devices/import', 'POST', {'path': dev_csv})
    check('S3 文件导入：合法 1 台、缺字段/同名跳过', res['ok'] is True and '导入 1 台，跳过 2 台' in res['message'],
          res['message'])
    check('S3 导入设备 SN 归一化', res['devices']['SW100']['sn'] == 'SN100')
    # 还原夹具设备表，避免影响后续状态推导断言
    http_json(base + '/api/devices', 'PUT', {'devices': {
        'SW1': {'device_name': 'SW1', 'sn': 'SN1', 'model': 'X1', 'config_file': 'SN1.cfg',
                'version_file': 'V1.ipe', 'patch_file': ''},
        'SW2': {'device_name': 'SW2', 'sn': 'SN2', 'model': 'X1', 'config_file': '',
                'version_file': 'NOPE.ipe', 'patch_file': ''}}})

    m = http_json(base + '/api/models')
    check('S3 /api/models 字段口径', m['fields'][0] == 'series'
          and m['headers'][0] == '型号名称' and 'X1' in m['models'])

    xlsx_path = os.path.join(tmp, 'models_out.xlsx')
    res = http_json(base + '/api/models/export', 'POST', {'path': xlsx_path})
    check('S3 导出 xlsx 落盘', res['ok'] is True and os.path.isfile(xlsx_path), res['message'])
    csv_path = os.path.join(tmp, 'models_out.csv')
    res = http_json(base + '/api/models/export', 'POST', {'path': csv_path})
    check('S3 导出 csv 落盘', res['ok'] is True and os.path.isfile(csv_path))
    res = http_json(base + '/api/models/export', 'POST', {'path': os.path.join(tmp, 'models.txt')})
    check('S3 不支持的导出格式被拒绝', res['ok'] is False)
    res = http_json(base + '/api/models/import', 'POST', {'path': csv_path})
    check('S3 同名导入跳过不覆盖', res['ok'] is True and '导入 0 个型号，跳过 1 个' in res['message'],
          res['message'])
    json_path = os.path.join(tmp, 'models_new.json')
    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump({'H3C S9820': {'series': 'H3C', 'upgrade_command': 'boot-loader file flash:/{ipe} main'}}, f)
    res = http_json(base + '/api/models/import', 'POST', {'path': json_path})
    check('S3 JSON 导入新型号并补缺省字段', res['ok'] is True
          and res['models']['H3C S9820']['reboot_command'] == 'reboot force', res['message'])
    res = http_json(base + '/api/models/import', 'POST', {'path': os.path.join(tmp, 'nope.xlsx')})
    check('S3 导入不存在的文件返回错误', res['ok'] is False)
    res = http_json(base + '/api/models/import', 'POST', {'path': json_path})
    check('S3 重复导入同 JSON 幂等全跳过', '导入 0 个型号，跳过 1 个' in res['message'], res['message'])

    # ------------------------------------------------------ S3 型号校验/恢复默认
    from backend.state import validate_model
    e, w = validate_model('H3C S5560', {'upgrade_command': 'boot-loader file flash:/{ipe} main',
                                        'reboot_command': 'reboot force'})
    check('S3 合法型号无错误', e == [], e)
    e, w = validate_model('X', {'upgrade_command': 'boot-loader file flash:/fixed.ipe main'})
    check('S3 升级命令缺 {ipe} 被拦截', any('{ipe}' in x for x in e), e)
    e, w = validate_model('X', {'upgrade_command': 'boot-loader file flash:/{ipe} main',
                                'upgrade_with_patch_command': 'boot-loader file flash:/{ipe} main'})
    check('S3 升级+补丁命令缺 {patch} 被拦截', any('{patch}' in x for x in e), e)
    e, w = validate_model('X', {'upgrade_command': 'boot-loader file flash:/{ipe} main',
                                'patch_command': 'install activate patch flash:/p.bin'})
    check('S3 补丁命令缺 {patch} 被拦截', any('{patch}' in x for x in e), e)
    e, w = validate_model('X', {'upgrade_command': 'boot-loader file flash:/{ipe} main # {version}'})
    check('S3 未知占位符仅告警', e == [] and any('未知占位符' in x for x in w), (e, w))
    e, w = validate_model('X', {})
    check('S3 空升级命令只告警不拦截', e == [] and any('升级命令为空' in x for x in w))
    e, w = validate_model('bad/name', {})
    check('S3 型号名特殊字符被拦截', any('特殊字符' in x for x in e), e)

    bad = http_json(base + '/api/models', 'PUT', {'models': {'B1': {'upgrade_command': 'no placeholder'}}})
    check('S3 保存时缺 {ipe} 整表拒绝', bad['ok'] is False and '{ipe}' in bad['message'], bad['message'])
    good = http_json(base + '/api/models', 'PUT', {'models': {'B1': {
        'series': 'H3C', 'upgrade_command': 'boot-loader file flash:/{ipe} main',
        'upgrade_with_patch_command': '', 'patch_command': '', 'default_patch': '',
        'default_version': '', 'reboot_command': 'reboot force', 'commit_command': 'install commit'}}})
    check('S3 合法保存返回 warnings', good['ok'] is True and 'warnings' in good)
    res = http_json(base + '/api/models/restore-defaults', 'POST', {})
    check('S3 恢复默认补齐型号', res['ok'] is True and len(res['added']) >= 3
          and 'B1' in res['models'], res.get('added'))
    res2 = http_json(base + '/api/models/restore-defaults', 'POST', {})
    check('S3 重复恢复默认幂等', res2['added'] == [])

    s = http_json(base + '/api/services')
    check('S3 /api/services 状态形状', s['tftp']['running'] is False
          and s['dhcp']['running'] is False and 'leases' in s['dhcp'])

    lz = http_json(base + '/api/services/dhcp/leases')
    check('S3 租约接口可用', lz['leases'] == [] and lz['lease_time'] == 3600)

    bad_action = http_json(base + '/api/preflight/action', 'POST', {'kind': 'nope'})
    check('S3 未知动作被拒绝', bad_action['ok'] is False and '未知动作' in bad_action['message'])

    nav = http_json(base + '/api/preflight/action', 'POST', {'kind': 'open_dhcp_page'})
    check('S3 导航型动作返回路由', nav['ok'] and nav['navigate'] == '/dhcp')

    port = free_udp_port()
    on = http_json(base + '/api/services/tftp/start', 'POST', {'port': port})
    check('S3 TFTP 可启动（高位端口）', on['ok'] is True and on['running'] is True, on['message'])
    st2 = http_json(base + '/api/services')
    check('S3 状态随启动更新', st2['tftp']['running'] is True and st2['tftp']['port'] == port)
    off = http_json(base + '/api/services/tftp/stop', 'POST', {})
    check('S3 TFTP 可停止', off['ok'] is True and off['running'] is False)

    cfg = http_json(base + '/api/services/dhcp', 'PUT', {'lease': 1800, 'gateway': '192.168.1.254'})
    check('S3 DHCP 参数保存', cfg['ok'] and cfg['dhcp']['lease'] == 1800
          and cfg['dhcp']['gateway'] == '192.168.1.254', cfg['dhcp'])

    info = http_json(base + '/api/system/info')
    check('S3 系统信息', info['version'] and info['tftp_root'] == os.path.normpath(tmp)
          and info['config_path'].endswith('ztp_config.json'))

    nic = http_json(base + '/api/system/nic')
    check('S3 网卡枚举结构', isinstance(nic['nics'], list) and 'primary' in nic)

    # ---------------------------------------------------------- S3 在线更新（全 mock，不触网/不执行替换）
    us = http_json(base + '/api/system/update/status')
    check('S3 更新初始状态且源码禁替换', us['phase'] == 'idle' and us['can_apply'] is False, us)
    import zipfile
    from backend.update_manager import EXE_NAME as UPDATE_EXE
    old_fetch = updater.fetch_latest_release
    old_download = updater.download_file
    old_app_dir = updater.current_app_dir
    old_apply_dir = updater.apply_dir_update
    update_applied = {}
    update_work_dir = ''
    try:
        updater.fetch_latest_release = lambda *a, **kw: {
            'version': '9.9.0', 'tag': 'v9.9.0', 'name': 'v9.9.0', 'notes': 'mock update',
            'url': 'https://example.invalid/release', 'published_at': '2026-12-15',
            'assets': [{'name': 'ZTP_Tool.zip', 'browser_download_url': 'https://example.invalid/app.zip'}],
        }
        res = http_json(base + '/api/system/update/check', 'POST', {})
        check('S3 检查发现新版并选择 v2 zip', res['phase'] == 'available' and res['has_update'] is True
              and res['release']['asset_name'] == 'ZTP_Tool.zip', res)
        res = http_json(base + '/api/system/update/download', 'POST', {})
        check('S3 源码模式拒绝自动下载替换', res['ok'] is False and '源码' in res['message'], res['message'])

        fake_app_dir = os.path.join(tmp, 'fake_app')
        os.makedirs(fake_app_dir, exist_ok=True)
        updater.current_app_dir = lambda: fake_app_dir

        def fake_download(url, dest, progress=None, **kwargs):
            with zipfile.ZipFile(dest, 'w') as zf:
                zf.writestr('ZTP_Tool/' + UPDATE_EXE, b'MZ' + b'\0' * 70000)
                zf.writestr('ZTP_Tool_v2/_internal/backend/app.py', '# mock\n')
            if progress:
                progress(70002, 70002)
            return dest

        def fake_apply_dir(app_dir, new_dir, exe_name, pid=0):
            update_applied.update({'app_dir': app_dir, 'new_dir': new_dir, 'exe_name': exe_name, 'pid': pid})
            return os.path.join(app_dir, 'update_dir.cmd')

        updater.download_file = fake_download
        updater.apply_dir_update = fake_apply_dir
        res = http_json(base + '/api/system/update/download', 'POST', {})
        deadline = time.time() + 5
        while time.time() < deadline:
            us = http_json(base + '/api/system/update/status')
            if us['phase'] in ('ready', 'error'):
                break
            time.sleep(0.05)
        check('S3 目录包下载校验后进入 ready', us['phase'] == 'ready' and us['progress']['percent'] == 100,
              us.get('error') or us['phase'])
        res = http_json(base + '/api/system/update/apply', 'POST', {})
        update_work_dir = update_applied.get('new_dir') or ''
        check('S3 应用更新交给 onedir 替换器', res['ok'] is True and res['requires_quit'] is True
              and update_applied.get('app_dir') == fake_app_dir
              and update_applied.get('exe_name') == UPDATE_EXE, update_applied)

        bad_zip = os.path.join(tmp, 'bad_update.zip')
        with zipfile.ZipFile(bad_zip, 'w') as zf:
            zf.writestr('../escape.txt', 'bad')
        rejected = False
        try:
            from backend.update_manager import UpdateManager
            UpdateManager._extract_package(bad_zip, os.path.join(tmp, 'bad_update_extract'))
        except updater.UpdateError:
            rejected = True
        check('S3 更新包路径穿越被拒绝', rejected and not os.path.isfile(os.path.join(tmp, 'escape.txt')))
    finally:
        updater.fetch_latest_release = old_fetch
        updater.download_file = old_download
        updater.current_app_dir = old_app_dir
        updater.apply_dir_update = old_apply_dir
        if update_work_dir:
            shutil.rmtree(update_work_dir, ignore_errors=True)

    # ---------------------------------------------------------- S3 TFTP 页
    tc = http_json(base + '/api/tftp/config')
    check('S3 TFTP 配置读取', tc['tftp']['port'] == 69
          and tc['tftp']['root_dir'] == os.path.normpath(tmp)
          and tc['template']['mask'] == '255.255.255.0')
    check('S3 模板自动跟随 DHCP 的 option66',
          tc['template']['auto_follow'] is True and tc['template']['pc_ip'] == '192.168.1.9'
          and tc['template']['gateway'] == '192.168.1.1' and tc['template']['network'] == '192.168.1.0',
          tc['template'])

    up = http_json(base + '/api/tftp/template', 'PUT', {'auto_follow': False, 'pc_ip': '10.9.8.7'})
    check('S3 切手动后 PC IP 用表单值',
          up['ok'] and up['template']['auto_follow'] is False and up['template']['pc_ip'] == '10.9.8.7'
          and up['template']['gateway'] == '10.9.8.1' and up['template']['network'] == '10.9.8.0')
    back = http_json(base + '/api/tftp/template', 'PUT', {'auto_follow': True})
    check('S3 切回跟随立即还原 option66', back['template']['pc_ip'] == '192.168.1.9')

    bad = http_json(base + '/api/tftp/config', 'PUT', {'blksize': 4096})
    check('S3 块大小越界被拒绝', bad['ok'] is False and '1468' in bad['message'])
    bad = http_json(base + '/api/tftp/config', 'PUT', {'root_dir': os.path.join(tmp, 'nope')})
    check('S3 不存在的根目录被拒绝', bad['ok'] is False)
    good = http_json(base + '/api/tftp/config', 'PUT', {'blksize': 1024})
    check('S3 合法块大小保存', good['ok'] and good['tftp']['blksize'] == 1024)

    tr = http_json(base + '/api/tftp/transfers')
    check('S3 活动传输列表结构', 'transfers' in tr and isinstance(tr['transfers'], list))

    # ---------------------------------------------------------- S3 DHCP 页
    dv = http_json(base + '/api/dhcp')
    check('S3 DHCP 一屏结构', set(dv.keys()) == {'dhcp', 'pool', 'sessions', 'packets'})
    check('S3 地址池水位计算（100~200 含两端 = 101）',
          dv['pool']['size'] == 101 and dv['pool']['free'] == 101 and dv['pool']['usage'] == 0,
          dv['pool'])

    from bus import bus as _bus
    _bus.emit('dhcp.offer', {'mac': 'aa:bb:cc:00:11:22', 'ip': '192.168.1.100', 'state': 'OFFER'},
              source='SMOKE')
    _bus.emit('dhcp.ack', {'mac': 'AA:BB:CC:00:11:22', 'ip': '192.168.1.100', 'state': 'ACK',
                           'lease_time': 1800}, source='SMOKE')
    dv = http_json(base + '/api/dhcp')
    check('S3 追踪器合并同 MAC 的 OFFER→ACK', len(dv['sessions']) == 1
          and dv['sessions'][0]['state'] == 'ACK' and dv['sessions'][0]['mac'] == 'AA:BB:CC:00:11:22',
          dv['sessions'])
    check('S3 租约倒计时已盖戳（1800 秒内）',
          1700 <= dv['sessions'][0]['remaining'] <= 1800 and dv['sessions'][0]['expired'] is False,
          dv['sessions'][0]['remaining'])
    check('S3 报文流水含 OFFER 与 ACK', [p['state'] for p in dv['packets']] == ['OFFER', 'ACK'],
          dv['packets'])

    save = http_json(base + '/api/dhcp', 'PUT', {'pool_start': '192.168.1.50', 'pool_end': '192.168.1.60'})
    check('S3 修改地址池后水位重算', save['ok'] and save['dhcp']['pool_start'] == '192.168.1.50')
    dv = http_json(base + '/api/dhcp')
    check('S3 新池容量 11', dv['pool']['size'] == 11, dv['pool'])

    cleared = http_json(base + '/api/dhcp/clear', 'POST', {})
    check('S3 清空会话显示', cleared['ok'] is True)
    dv = http_json(base + '/api/dhcp')
    check('S3 清空后 sessions/packets 为空', dv['sessions'] == [] and dv['packets'] == [])
    # 还原夹具，避免影响后续断言
    http_json(base + '/api/dhcp', 'PUT', {'pool_start': '192.168.1.100', 'pool_end': '192.168.1.200'})

    # ------------------------------------------------------ S3 DHCP 校验
    from backend.state import validate_dhcp
    base_cfg = {'server_ip': '192.168.1.9', 'pool_start': '192.168.1.100',
                'pool_end': '192.168.1.200', 'subnet': '255.255.255.0',
                'gateway': '192.168.1.1', 'tftp': '', 'bootfile': 'scripts/ztp_script.py'}
    errs, warns = validate_dhcp(base_cfg)
    check('S3 合法配置无错误', errs == [], errs)
    check('S3 非法 IP 被拦截', validate_dhcp(dict(base_cfg, server_ip='abc'))[0])
    check('S3 地址池顺序被拦截', validate_dhcp(dict(base_cfg, pool_start='192.168.1.200',
                                                   pool_end='192.168.1.100'))[0])
    check('S3 非连续掩码被拦截', validate_dhcp(dict(base_cfg, subnet='255.0.255.0'))[0])
    check('S3 服务器IP为空被拦截', validate_dhcp(dict(base_cfg, server_ip=''))[0])
    e2, w2 = validate_dhcp(dict(base_cfg, server_ip='192.168.1.150'))
    check('S3 服务器IP落在池内仅告警不拦截', e2 == [] and any('落在地址池内' in w for w in w2), w2)
    e3, w3 = validate_dhcp(dict(base_cfg, pool_start='10.0.0.100', pool_end='10.0.0.200'))
    check('S3 跨子网地址池给出告警', e3 == [] and any('不在同一子网' in w for w in w3), w3)
    e4, w4 = validate_dhcp(dict(base_cfg, bootfile='ztp.py'))
    check('S3 option67 偏离给出告警', any('option67' in w for w in w4), w4)

    bad = http_json(base + '/api/dhcp', 'PUT', {'server_ip': 'not-an-ip'})
    check('S3 接口拒绝非法服务器IP', bad['ok'] is False and 'IPv4' in bad['message'], bad['message'])
    bad = http_json(base + '/api/dhcp', 'PUT', {'pool_start': '192.168.1.200',
                                                'pool_end': '192.168.1.100'})
    check('S3 接口拒绝地址池倒序', bad['ok'] is False)
    good = http_json(base + '/api/dhcp', 'PUT', {'server_ip': '192.168.1.9'})
    check('S3 合法保存返回 warnings 字段', good['ok'] is True and 'warnings' in good)

    # ---------------------------------------------------------- S3 下发监控
    log_path = os.path.join(tmp, 'logs', 'tftp_transfers.log')
    with open(log_path, 'w', encoding='utf-8') as f:
        for i in range(5):
            f.write(json.dumps({'client': '192.168.1.100:2000', 'filename': 'SN1.cfg',
                                'filesize': 1024 * (i + 1), 'sent': 1024 * (i + 1),
                                'status': '完成' if i % 2 == 0 else '传输中断',
                                'elapsed_sec': i, 'speed_bps': 1000,
                                'timestamp': '2026-12-15 08:00:0%d' % i}, ensure_ascii=False) + '\n')
    mv = http_json(base + '/api/monitor')
    check('S3 监控一屏结构', set(mv.keys()) == {'devices', 'summary', 'connections', 'active', 'services'})
    check('S3 连接记录新的在前', len(mv['connections']) == 5
          and mv['connections'][0]['filesize'] == 5120
          and mv['connections'][-1]['filesize'] == 1024)
    check('S3 状态汇总键固定', list(mv['summary'].keys()) ==
          ['待开局', '已拉取配置', '升级中', '已下发配置', '传输失败'])
    limited = http_json(base + '/api/monitor/connections?limit=2')
    check('S3 连接记录支持 limit', len(limited['connections']) == 2)

    # ---------------------------------------------------------- S3 脚本生成
    sv = http_json(base + '/api/script')
    check('S3 脚本页摘要结构', sv['device_count'] == 2 and sv['server_ip'] == '192.168.1.9'
          and sv['source'] == 'option66' and sv['script_exists'] is True, (sv['server_ip'], sv['source']))
    res = http_json(base + '/api/script/config', 'PUT', {'server_ip': 'not-an-ip'})
    check('S3 手动指定非法 IP 被拒绝', res['ok'] is False)
    res = http_json(base + '/api/script/config', 'PUT', {'server_ip': '10.9.8.7'})
    check('S3 手动指定 IP 优先级最高', res['ok'] is True and res['server_ip'] == '10.9.8.7'
          and res['source'] == '脚本生成页手动指定')
    res = http_json(base + '/api/script/unified', 'POST', {})
    check('S3 生成统一脚本', res['ok'] is True and 'FILE_SERVER_IP' in res['content']
          and '10.9.8.7' in res['content'], res['message'])
    check('S3 统一脚本落盘', os.path.isfile(os.path.join(tmp, 'scripts', 'ztp_script.py')))
    check('S3 脚本 meta 记录烤的 IP', os.path.isfile(os.path.join(tmp, 'scripts', '.ztp_script.meta.json')))
    res = http_json(base + '/api/script/single', 'POST', {'device': 'SW1'})
    check('S3 生成单设备脚本', res['ok'] is True and 'ztp_SN1.py' in res['path'], res['message'])
    res = http_json(base + '/api/script/single', 'POST', {'device': '不存在'})
    check('S3 单设备脚本拒绝未知设备', res['ok'] is False)
    sv = http_json(base + '/api/script')
    check('S3 烤的 IP 与当前一致则无 mismatch', sv['script_exists'] is True and sv['ip_mismatch'] is False)
    res = http_json(base + '/api/script/config', 'PUT', {'server_ip': ''})
    check('S3 清空手动 IP 回到 option66', res['ok'] is True and res['server_ip'] == '192.168.1.9')
    sv = http_json(base + '/api/script')
    check('S3 IP 变化后检出 mismatch', sv['ip_mismatch'] is True and sv['meta_ip'] == '10.9.8.7',
          (sv['meta_ip'], sv['server_ip']))

    # ---------------------------------------------------------- S3 NETCONF
    ns = http_json(base + '/api/netconf/status')
    check('S3 NETCONF 初始未连接', ns['connected'] is False and ns['capabilities'] == []
          and 'password' not in json.dumps(ns))
    res = http_json(base + '/api/netconf/call', 'POST', {'op': 'get_config', 'params': {}})
    check('S3 未连接时操作被友好拒绝', res['ok'] is False and '尚未连接' in res['message'])
    res = http_json(base + '/api/netconf/call', 'POST', {'op': 'no_such_op', 'params': {}})
    check('S3 未知操作返回错误', res['ok'] is False)
    res = http_json(base + '/api/netconf/connect', 'POST',
                    {'host': '127.0.0.1', 'port': 1, 'username': 'u', 'password': 'p', 'timeout': 2})
    check('S3 连接不可达地址快速失败不崩溃', res['ok'] is False and '连接失败' in res['message'])
    res = http_json(base + '/api/netconf/subscribe', 'POST', {'stream': 'NETCONF'})
    check('S3 未连接时订阅被拒绝', res['ok'] is False)
    res = http_json(base + '/api/netconf/close', 'POST', {})
    check('S3 关闭会话幂等', res['ok'] is True)
    ns = http_json(base + '/api/netconf/status')
    check('S3 状态接口不泄漏密码字段', 'password' not in json.dumps(ns) and 'history' in ns)

    # ---------------------------------------------------------- S3 连接记录
    cn = http_json(base + '/api/connections')
    check('S3 连接记录 enrich（SN 反推 + 类型）', len(cn['connections']) == 5
          and cn['connections'][0]['sn'] == 'SN1' and cn['connections'][0]['type'] == '配置'
          and cn['connections'][0]['ip'] == '192.168.1.100', cn['connections'][0] if cn['connections'] else None)
    check('S3 连接记录带日志路径', cn['log_path'].endswith('tftp_transfers.log'))

    # ---------------------------------------------------------- S3 配置回采
    rv = http_json(base + '/api/recall')
    check('S3 回采视图结构', 'devices' in rv and 'commands' in rv and rv['running'] is False)
    check('S3 回采视图不回传密码', all('pwd' not in d and 'has_pwd' in d for d in rv['devices']))
    res = http_json(base + '/api/recall/settings', 'PUT',
                    {'commands': ['dis cur'], 'concurrency': 3, 'total_timeout': 60, 'read_timeout': 5})
    check('S3 保存回采参数', res['ok'] is True)
    res = http_json(base + '/api/recall/device', 'PUT',
                    {'device': 'SW1', 'ip': '192.168.1.100', 'user': 'admin', 'pwd': 'secret1'})
    check('S3 保存设备凭据', res['ok'] is True)
    rv = http_json(base + '/api/recall')
    sw1 = [d for d in rv['devices'] if d['device_name'] == 'SW1'][0]
    check('S3 凭据已保存且密码不回传', sw1['ip'] == '192.168.1.100' and sw1['user'] == 'admin'
          and sw1['has_pwd'] is True)
    res = http_json(base + '/api/recall/device', 'PUT', {'device': 'SW1', 'user': 'admin2', 'pwd': ''})
    rv = http_json(base + '/api/recall')
    sw1 = [d for d in rv['devices'] if d['device_name'] == 'SW1'][0]
    check('S3 pwd 传空保留旧密码', sw1['user'] == 'admin2' and sw1['has_pwd'] is True)

    # 提取凭据：造一台带 local-user simple 密码的设备配置
    with open(os.path.join(tmp, 'configuration', 'SN2.cfg'), 'w', encoding='utf-8') as f:
        f.write('sysname SW2\nlocal-user netops class manage\n'
                ' password simple PlainText#123\n service-type ssh\n authorization-attribute user-role network-admin\n')
    res = http_json(base + '/api/recall/extract', 'POST', {'device': 'SW2'})
    check('S3 从配置提取明文凭据', res['ok'] is True and res['updated'].get('user') == 'netops',
          res['message'])
    res = http_json(base + '/api/recall/run', 'POST', {'devices': ['SW2'], 'compare': True})
    check('S3 缺管理IP的设备回采被标记缺凭据', res['ok'] is True)
    import time as _t
    _t.sleep(1.5)
    rv = http_json(base + '/api/recall')
    sw2 = [d for d in rv['devices'] if d['device_name'] == 'SW2'][0]
    check('S3 缺凭据状态落位', sw2['state'] == '缺凭据', sw2['state'])
    df = http_json(base + '/api/recall/diff?device=SW1')
    check('S3 Diff 数据含左右两侧', df['ok'] is True and 'issued' in df and 'running' in df)
    check('S3 Diff has_result 未回采为 False', df.get('has_result') is False, df.get('has_result'))
    # 有存档但运行配置为空：has_result 必须为 True，running 文本语义不变（空串）
    os.makedirs(os.path.join(tmp, 'recall_outputs'), exist_ok=True)
    with open(os.path.join(tmp, 'recall_outputs', 'SW1.txt'), 'w', encoding='utf-8') as f:
        f.write('')
    df = http_json(base + '/api/recall/diff?device=SW1')
    check('S3 Diff 空运行配置仍判为已有结果',
          df.get('has_result') is True and df.get('running') == '', (df.get('has_result'), df.get('running')))
    os.remove(os.path.join(tmp, 'recall_outputs', 'SW1.txt'))

    # ---------------------------------------------------------- S3 自动回采
    au = http_json(base + '/api/recall/auto/status')
    check('S3 自动回采初始未启动', au['running'] is False and 'counts' in au)
    res = http_json(base + '/api/recall/auto/start', 'POST', {'concurrency': 2, 'probe_total_timeout': 30})
    check('S3 自动回采启动', res['ok'] is True)
    au = http_json(base + '/api/recall/auto/status')
    check('S3 启动后 running=True', au['running'] is True)
    # 事件驱动：TFTP 配置下载事件经 bus → 引擎；SW2 无管理IP，应快速落入失败清单
    from bus import bus as _bus
    _bus.emit('tftp.config_downloaded', {'filename': 'SN2.cfg'}, source='test')
    import time as _t2
    _t2.sleep(2.0)
    au = http_json(base + '/api/recall/auto/status')
    check('S3 下载事件驱动回采（无IP设备落失败清单）', len(au['failed']) >= 1, au['counts'])
    res = http_json(base + '/api/recall/auto/stop', 'POST', {})
    au = http_json(base + '/api/recall/auto/status')
    check('S3 自动回采停止', res['ok'] is True and au['running'] is False)

    # 模板纯函数与 v1 输出一致性（关键行逐项比对）
    sys.path.insert(0, os.path.join(V2, 'frontend', 'src', 'utils'))
    tpl_src = open(os.path.join(V2, 'frontend', 'src', 'utils', 'switchTemplate.js'),
                   encoding='utf-8').read()
    for needle in ('interface Vlan-interface1', 'dhcp server ip-pool ztp',
                   'tftp-server ip-address', 'bootfile-name', 'save force',
                   'X.X.X.X', 'display dhcp server conflict all'):
        check('S3 模板包含 %s' % needle, needle in tpl_src)

    not_found = None
    try:
        http_json(base + '/api/nope')
    except Exception as e:
        not_found = e
    check('S3 未知接口 404', not_found is not None, not_found)

    # -------------------------------------------------------------- S4 WS
    async def ws_probe():
        import websockets
        seen = {'snapshot': False, 'event': False}
        async with websockets.connect('ws://127.0.0.1:%d/ws' % handle.port) as sock:
            first = json.loads(await asyncio.wait_for(sock.recv(), 6))
            seen['snapshot'] = (first.get('type') == 'snapshot'
                                and 'logs' in first and 'events' in first)
            from bus import bus as shared_bus
            shared_bus.log('INFO', 'SMOKE-WS-PROBE', source='SMOKE')
            deadline = time.time() + 4
            while time.time() < deadline:
                try:
                    msg = json.loads(await asyncio.wait_for(sock.recv(), 2))
                except Exception:
                    break
                if msg.get('type') != 'events':
                    continue
                for ev in msg.get('items') or []:
                    if 'SMOKE-WS-PROBE' in ((ev.get('payload') or {}).get('text') or ''):
                        seen['event'] = True
                        return seen
        return seen

    seen = asyncio.run(ws_probe())
    check('S4 连上先推 snapshot', seen['snapshot'])
    check('S4 增量事件 100ms 合并后到达', seen['event'])

    html = urllib.request.urlopen(base + '/', timeout=8).read().decode('utf-8', 'ignore')
    dist_index = os.path.join(V2, 'frontend', 'dist', 'index.html')
    if os.path.isfile(dist_index):
        check('S4 有 dist 时直接托管 SPA 首页', 'id="app"' in html and '/assets/' in html,
              html[:60])
    else:
        check('S4 无 dist 时回退占位页', 'ZTP Tool v2' in html and 'npm run build' in html)
finally:
    if handle is not None:
        handle.stop()
    shutil.rmtree(tmp, ignore_errors=True)

print('\n%d passed, %d failed' % (len(PASS), len(FAIL)))
sys.exit(1 if FAIL else 0)
