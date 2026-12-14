# -*- coding: utf-8 -*-
"""v1.0.1 冒烟：脚本生成页手动挑选网卡地址作为 ZTP_FILE_SERVER_IP。

三段：
  S1 静态断言（UI 方法、优先级 0、配置持久化字段、纯 CRLF）
  S2 真实例化 + mock 网卡（下拉内容/物理网卡排序/手动压过 option66/切回自动/回填）
  S3 配置落盘（临时 config_file 验证 'script' 节点，不碰真实 ztp_config.json）
"""
import io
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tkinter as tk
from tkinter import ttk

import ztp_integrated_tool as zit

PASS = []
FAIL = []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, (' | ' + str(detail)) if detail else ''))


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = io.open(os.path.join(ROOT, 'ztp_integrated_tool.py'), encoding='utf-8', newline='').read()

# ---------------------------------------------------------------- S1 静态断言
check('S1 UI 方法存在',
      all(('def %s(' % m) in SRC for m in
          ('_build_script_ip_panel', 'refresh_script_ip_options', '_on_script_ip_picked',
           '_apply_script_ip_choice', '_nic_sort_key')))
check('S1 脚本页已插入分区', 'self._build_script_ip_panel(script_frame)' in SRC)
check('S1 自动项常量', "AUTO_SCRIPT_IP_LABEL = '自动（option66 → DHCP 页本机 IP）'" in SRC)
check('S1 手动 IP 优先级为 0（压过 option66）',
      SRC.find('_manual = (getattr(self, \'script_server_ip\', \'\') or \'\').strip()')
      < SRC.find('for attr, desc in self._TFTP_IP_SOURCES:'))
check('S1 来源文案含「手动指定」', '脚本生成页手动指定%s = %s' in SRC)
check('S1 __init__ 已初始化字段',
      "self.script_server_ip = ''" in SRC and "self.script_server_nic = ''" in SRC)
check('S1 save_config 落盘 script 节点',
      "'server_ip': getattr(self, 'script_server_ip', '')," in SRC)
check('S1 load_config 读回 script 节点', "scr = config.get('script', {})" in SRC)
check('S1 无裸 LF（纯 CRLF）', SRC.count('\n') == SRC.count('\r\n'))

# ---------------------------------------------------------------- S2 实例化 + mock 网卡
root = tk.Tk()
root.withdraw()
app = zit.ZTPIntegratedTool(root)
check('S2 主程序实例化 OK', app is not None)

# 脚本生成页是懒构建：显式构建一份到临时 frame（不依赖导航切页）
host = ttk.Frame(root)
app.script_server_ip = ''
app.script_server_nic = ''
app._enumerate_nics = lambda: [
    ('以太网', '10.20.30.40'),
    ('WLAN', '10.20.30.41'),
    ('VMware Network Adapter VMnet8', '192.168.244.1'),
]
_saved = {'n': 0}
app.save_config = lambda: _saved.__setitem__('n', _saved['n'] + 1)
app.create_script_tab(host)
check('S2 下拉框已建', getattr(app, 'script_ip_cb', None) is not None)

vals = list(app.script_ip_cb['values'])
check('S2 首项是「自动」', vals[0] == app.AUTO_SCRIPT_IP_LABEL, vals[:2])
check('S2 三块网卡都进下拉', len(vals) == 4, vals)
check('S2 物理网卡排在虚拟网卡前',
      vals.index('10.20.30.40   ·   以太网') < vals.index('192.168.244.1   ·   VMware Network Adapter VMnet8'),
      vals)
check('S2 默认选「自动」', app.script_ip_var.get() == app.AUTO_SCRIPT_IP_LABEL
      and app.script_server_ip == '', (app.script_ip_var.get(), app.script_server_ip))
check('S2 提示行显示当前生效', '当前生效' in app.script_ip_hint_var.get(),
      app.script_ip_hint_var.get())

# 手动选一块网卡：即便 option66 有值，也必须用手动 IP
app.dhcp_tftp_var = tk.StringVar(value='10.9.9.9')
app.script_ip_var.set('10.20.30.40   ·   以太网')
app._on_script_ip_picked()
ip, src = app._tftp_server_ip_with_source()
check('S2 手动网卡压过 option66', ip == '10.20.30.40', (ip, src))
check('S2 来源说明含网卡名', '手动指定' in src and '以太网' in src, src)
check('S2 _get_tftp_server_ip 同步', app._get_tftp_server_ip() == '10.20.30.40')
check('S2 选择后已落配置（save_config 被调）', _saved['n'] >= 1, _saved['n'])
check('S2 提示行实时更新', '10.20.30.40' in app.script_ip_hint_var.get(),
      app.script_ip_hint_var.get())

# 切回自动 → 回到 option66
app.script_ip_var.set(app.AUTO_SCRIPT_IP_LABEL)
app._on_script_ip_picked()
ip2, src2 = app._tftp_server_ip_with_source()
check('S2 切回自动恢复 option66', ip2 == '10.9.9.9' and '手动指定' not in src2, (ip2, src2))
check('S2 切回自动清空字段', app.script_server_ip == '' and app.script_server_nic == '')

# 回填：配置里存了 IP，刷新后应选中对应网卡项
app.script_server_ip = '10.20.30.41'
app.script_server_nic = 'WLAN'
app.refresh_script_ip_options()
check('S2 刷新后回填上次选择', app.script_ip_var.get() == '10.20.30.41   ·   WLAN',
      app.script_ip_var.get())

# 网卡消失（换机器/拔 USB 网卡）：IP 不在列表 → 回「自动」且不残留
app.script_server_ip = '172.31.99.99'
app.refresh_script_ip_options()
check('S2 网卡消失时回退自动', app.script_ip_var.get() == app.AUTO_SCRIPT_IP_LABEL
      and app.script_server_ip == '', app.script_ip_var.get())

# ---------------------------------------------------------------- S3 配置落盘
tmp = tempfile.mkdtemp(prefix='ztp_v101_cfg_')
try:
    # 恢复被 mock 的 save_config（实例属性删掉即回落类方法），才能验证真实落盘
    app.__dict__.pop('save_config', None)
    old_cfg = app.config_file
    app.config_file = os.path.join(tmp, 'ztp_config.json')
    app.script_server_ip = '10.20.30.40'
    app.script_server_nic = '以太网'
    app.save_config()
    with io.open(app.config_file, encoding='utf-8') as f:
        cfg = json.load(f)
    check('S3 config 有 script 节点',
          isinstance(cfg.get('script'), dict)
          and cfg['script'].get('server_ip') == '10.20.30.40'
          and cfg['script'].get('server_nic') == '以太网', cfg.get('script'))
    check('S3 原有 dhcp/tftp 节点未被破坏',
          'server_ip' in (cfg.get('dhcp') or {}) and 'root_dir' in (cfg.get('tftp') or {}))
    app.config_file = old_cfg
finally:
    shutil.rmtree(tmp, ignore_errors=True)

root.destroy()

print()
if FAIL:
    print('FAIL %d 项: %s' % (len(FAIL), FAIL))
    sys.exit(1)
print('ALL PASS v1.0.1 网卡选择冒烟（%d 项）' % len(PASS))
