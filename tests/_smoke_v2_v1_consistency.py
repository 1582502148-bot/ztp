# -*- coding: utf-8 -*-
"""v1↔v2 并行一致性回归：同一份 ztp_config.json，两边逐项对齐。

双轨场景：用户可能先用 v1（tkinter）录设备/生成脚本，再切 v2（FastAPI）继续用，
或反过来。两版共享 deploy_preflight / device_assets / ztp_script_integration /
model_store，分歧风险只在「上下文收集」与「配置读写」，本冒烟盯住这四处：

  C1 配置装载一致：v1 load_config 后的设备/型号/DHCP/TFTP/script 属性 == 夹具
  C2 资产扫描一致：v1 _scan_device_*_files 与 v2 devices_view 缺失统计同口径
  C3 预检一致：v1 GUI 上下文 run_preflight 结果 == v2 st.preflight() 结果（逐字）
  C4 统一脚本一致：v1 generate_unified_script 与 v2 generate_unified 内容逐字节相同
  C5 配置互写无损：v2 save() 不丢 v1 的 script/version_dir 等键，v1 重载后原样可见

全程临时目录 + 真实实例化（v1 用 withdrawn root，不开服务不碰真实端口）。
"""
import json
import os
import shutil
import sys
import tempfile
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V2 = os.path.join(ROOT, 'v2')
sys.path.insert(0, ROOT)
sys.path.insert(0, V2)

import ztp_integrated_tool as zit
from deploy_preflight import PreflightContext, run_preflight
import model_store

PASS, FAIL = [], []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, (' | ' + str(detail)) if detail else ''))


# ------------------------------------------------------------------ 夹具（v1 风格全键）
tmp = tempfile.mkdtemp(prefix='v1v2_consistency_')
for d in ('configuration', 'version', 'scripts', 'logs'):
    os.makedirs(os.path.join(tmp, d), exist_ok=True)
open(os.path.join(tmp, 'configuration', 'SN1.cfg'), 'w', encoding='utf-8').write('sysname SW1\n')
open(os.path.join(tmp, 'version', 'V1.ipe'), 'w', encoding='utf-8').close()

DEVICES = {
    'SW1': {'device_name': 'SW1', 'sn': 'SN1', 'model': 'H3C S5560',
            'config_file': 'SN1.cfg', 'version_file': 'V1.ipe', 'patch_file': ''},
    'SW2': {'device_name': 'SW2', 'sn': 'SN2', 'model': 'H3C S5560',
            'config_file': '', 'version_file': 'V1.ipe', 'patch_file': ''},
}
MODELS = model_store.default_models()
FIXTURE = {
    'devices': DEVICES,
    'device_models': MODELS,
    'version_dir': os.path.join(tmp, 'version'),
    'config_dir': os.path.join(tmp, 'configuration'),
    'dhcp': {'server_ip': '192.168.1.9', 'pool_start': '192.168.1.100',
             'pool_end': '192.168.1.200', 'subnet': '255.255.255.0',
             'gateway': '192.168.1.1', 'lease': 3600, 'tftp': '192.168.1.9',
             'bootfile': 'scripts/ztp_script.py'},
    'tftp': {'root_dir': tmp, 'port': 69, 'blksize': 1468},
    'script': {'server_ip': '192.168.1.9', 'server_nic': ''},
}
CONFIG_PATH = os.path.join(tmp, 'ztp_config.json')
with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
    json.dump(FIXTURE, f, ensure_ascii=False, indent=2)

# ---------------------------------------------------------------- v1 侧：真实 GUI 实例
root = tk.Tk()
root.withdraw()
app = zit.ZTPIntegratedTool(root)
app.config_file = CONFIG_PATH
app.device_models = {}  # v1 init 会预种默认模板并合并真实配置；清空后让夹具唯一定源
app.load_config()

check('C1 v1 设备表与夹具一致', app.devices == DEVICES, sorted(app.devices))
check('C1 v1 型号库与夹具一致', getattr(app, 'device_models', {}) == MODELS,
      sorted(getattr(app, 'device_models', {})))
check('C1 v1 DHCP 属性一致',
      (app.dhcp_server_ip, app.dhcp_pool_start, app.dhcp_pool_end, app.dhcp_subnet,
       app.dhcp_gateway, app.dhcp_lease, app.dhcp_tftp, app.dhcp_bootfile)
      == ('192.168.1.9', '192.168.1.100', '192.168.1.200', '255.255.255.0',
          '192.168.1.1', 3600, '192.168.1.9', 'scripts/ztp_script.py'),
      (app.dhcp_server_ip, app.dhcp_tftp, app.dhcp_bootfile))
check('C1 v1 TFTP 属性一致', (app.tftp_root_dir, app.tftp_port, app.tftp_blksize)
      == (tmp, 69, 1468), (app.tftp_root_dir, app.tftp_port, app.tftp_blksize))
check('C1 v1 目录与脚本 IP 一致', (app.version_dir, app.config_dir, app.script_server_ip)
      == (os.path.join(tmp, 'version'), os.path.join(tmp, 'configuration'), '192.168.1.9'),
      (app.version_dir, app.config_dir, app.script_server_ip))

# v1 侧统一脚本（首次无 meta，不弹 IP 变更确认）
app.generate_unified_script()
V1_SCRIPT = os.path.join(tmp, 'scripts', 'ztp_script.py')
v1_content = open(V1_SCRIPT, encoding='utf-8').read() if os.path.isfile(V1_SCRIPT) else ''
check('C4 v1 统一脚本已落盘', bool(v1_content), len(v1_content))
v1_meta = dict(app._read_script_meta())  # v2 覆写前先取 v1 的 meta 快照

# v1 侧预检上下文（与 run_deploy_preflight 的装配逐字段一致；放在脚本生成之后，
# 与 v2 侧 st.preflight() 同状态——meta 已存在，boot_script 文案才可比）
v1_report = run_preflight(PreflightContext(
    root_dir=app.tftp_root_dir,
    config_dir=app.config_dir,
    version_dir=app.version_dir,
    config_subdir=zit.ZTP_TFTP_CONFIG_SUBDIR,
    devices=app.devices,
    tftp_running=app.tftp_running,
    tftp_port=app.tftp_port,
    dhcp_running=app.dhcp_running,
    option66=app._preflight_option66(),
    bootfile=app._preflight_bootfile(),
    script_server_ip=app._preflight_server_ip(),
    script_meta_ip=app._preflight_meta_ip(),
    expected_bootfile=app.PREFLIGHT_BOOTFILE,
    logger=app.log_message,
    port_probe=app._udp_port_free,
))

v1_cfg_missing, v1_deployed, v1_total = app._scan_device_cfg_files()
v1_ver_missing = app._scan_device_version_files()

# ---------------------------------------------------------------- v2 侧：AppState
from backend.state import AppState

st = AppState(app_root=tmp)

check('C1 v2 设备表与 v1 一致', st.devices == app.devices, sorted(st.devices))
check('C1 v2 型号库与 v1 一致', st.models == app.device_models, sorted(st.models))
check('C1 v2 DHCP/TFTP 口径一致',
      (st.config['dhcp']['server_ip'], st.config['dhcp']['tftp'],
       st.config['tftp']['root_dir'], st.config['tftp']['port'])
      == (app.dhcp_server_ip, app.dhcp_tftp, app.tftp_root_dir, app.tftp_port),
      (st.config['dhcp']['server_ip'], st.config['tftp']['root_dir']))

# C2 资产扫描一致
rows = dict((r['device_name'], r) for r in st.devices_view())
check('C2 缺配置清单一致（SW2 缺、SW1 齐）',
      v1_cfg_missing == [name for name, r in rows.items() if r['config_missing']] == ['SW2'],
      (v1_cfg_missing, [n for n, r in rows.items() if r['config_missing']]))
check('C2 缺版本清单一致（全部齐备）',
      v1_ver_missing == [name for name, r in rows.items() if r['version_missing']] == [],
      (v1_ver_missing, [n for n, r in rows.items() if r['version_missing']]))
check('C2 end_ 归档计数一致（无归档 2 台全计）',
      (v1_deployed, v1_total) == (0, 2), (v1_deployed, v1_total))
check('C2 状态推导一致（无传输记录均为待开局）',
      all(r['status'] == '待开局' for r in rows.values()), {n: r['status'] for n, r in rows.items()})

# C3 预检逐字一致
v2_report = st.preflight()
check('C3 预检条数一致（7 项）', len(v1_report) == len(v2_report) == 7,
      (len(v1_report), len(v2_report)))
check('C3 预检逐项逐字一致', v1_report == v2_report,
      [(a.get('id'), a.get('level')) for a in v1_report] if v1_report != v2_report else '')
ids = [item.get('id') for item in v2_report]
check('C3 预检 id 顺序固定', ids == ['tftp', 'option66', 'option67', 'boot_script',
                                     'config_files', 'version_files', 'dhcp'], ids)

# C4 统一脚本一致（头部「生成时间」是每次调用即时打点，归一后再逐字节比）
res = st.generate_unified()
check('C4 v2 统一脚本生成成功', res.get('ok') is True, res.get('message'))
import hashlib
import re

def _norm_script(text):
    return re.sub(r'生成时间: .*', '生成时间: <TS>', text or '')

TS_RE = re.compile(r'生成时间: \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}')
v2_content = res.get('content') or ''
# 两次生成可能落在同一秒（时间戳相同则逐字节相等），也可能跨秒（仅头行不同）——两种都算一致
check('C4 两版脚本除时间戳外逐字节一致',
      _norm_script(v2_content) == _norm_script(v1_content),
      (len(v2_content), len(v1_content)))
check('C4 两版时间戳格式合法', bool(TS_RE.search(v1_content)) and bool(TS_RE.search(v2_content)))
check('C4 脚本 meta 记录同一 IP 与各自 sha1',
      st.script_meta_ip() == '192.168.1.9'
      and v1_meta.get('sha1') == hashlib.sha1(v1_content.encode('utf-8')).hexdigest()
      and (app._read_script_meta().get('sha1')
           == hashlib.sha1(v2_content.encode('utf-8')).hexdigest()),
      (st.script_meta_ip(), v1_meta.get('sha1')))

# ---------------------------------------------------------------- C5 配置互写无损
st.save()
raw = json.load(open(CONFIG_PATH, encoding='utf-8'))
check('C5 v2 保存保留 v1 全部键',
      all(k in raw for k in ('devices', 'device_models', 'version_dir', 'config_dir',
                             'dhcp', 'tftp', 'script')),
      sorted(raw))
check('C5 script/version_dir 原样保留',
      raw.get('script') == FIXTURE['script']
      and raw.get('version_dir') == FIXTURE['version_dir']
      and raw.get('config_dir') == FIXTURE['config_dir'],
      (raw.get('script'), raw.get('version_dir')))

app.load_config()  # v1 重读 v2 保存后的同一份文件
check('C5 v1 重读 v2 产物后设备不变', app.devices == DEVICES, sorted(app.devices))
check('C5 v1 重读后手动脚本 IP 仍在', (app.script_server_ip or '').strip() == '192.168.1.9',
      app.script_server_ip)

# ---------------------------------------------------------------- 清理
root.destroy()
shutil.rmtree(tmp, ignore_errors=True)

print()
if FAIL:
    print('FAIL %d 项: %s' % (len(FAIL), FAIL))
    sys.exit(1)
print('ALL PASS v1↔v2 一致性冒烟（%d 项）' % len(PASS))
