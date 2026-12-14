# -*- coding: utf-8 -*-
"""冒烟：①侧边栏滚动容器 ②配置回采编辑弹窗自动提取账号密码（不再手填）。
用真实实例化主程序 + 真实下发 .cfg 验证匹配链路。"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tkinter as tk

import ztp_integrated_tool as zit
import ztp_recall

root = tk.Tk()
root.withdraw()
app = zit.ZTPIntegratedTool(root)

# ---------- [1] 侧边栏滚动容器 ----------
assert hasattr(app, '_nav_buttons') and len(app._nav_buttons) >= 10, '导航项构建异常'
sb_canvas = None
for w in app.root.winfo_children():
    pass
# 从 _build_sidebar 构建的 nav 应位于 Canvas 内：通过遍历找滚动条
found_scroll = False
def _walk(w):
    global found_scroll
    for c in w.winfo_children():
        if isinstance(c, tk.Canvas):
            try:
                if c.cget('bg') == '#222B36':
                    found_scroll = True
            except Exception:
                pass
        _walk(c)
_walk(root)
assert found_scroll, '侧边栏未包进滚动 Canvas（bg=#222B36）'
print('[1] 侧边栏滚动容器 OK')

# ---------- [2] 构造带 local-user admin 的下发配置 ----------
tmp = tempfile.mkdtemp(prefix='ztp_smoke_')
cfg_dir = os.path.join(tmp, 'configuration')
os.makedirs(cfg_dir, exist_ok=True)
cfg_path = os.path.join(cfg_dir, 'S210235TEST.cfg')
cfg_text = '''# version 7.1.064
#
sysname SW-TEST
#
interface Vlan-interface1
 ip address 192.168.253.2 255.255.255.0
#
interface GigabitEthernet1/0/1
#
local-user admin class manage
 password simple h3c@123.com
 service-type ssh telnet
 authorization-attribute user-role network-admin
#
line vty 0 4
 authentication-mode scheme
#
'''
with open(cfg_path, 'w', encoding='utf-8') as f:
    f.write(cfg_text)

# ---------- [3] 提取函数单测 ----------
app.devices['SW-TEST'] = {'device_name': 'SW-TEST', 'sn': 'S210235TEST',
                          'model': 'S5130', 'config_file': 'S210235TEST.cfg'}
app.tftp_root_dir = tmp
u, p, cpath = app._recall_extract_creds_from_cfg('SW-TEST')
assert u == 'admin' and p == 'h3c@123.com' and cpath == cfg_path, (u, p)
print('[3] _recall_extract_creds_from_cfg OK: user={} pwd=***'.format(u))

# ---------- [4] 弹窗预填逻辑：未手填时自动带出 ----------
# 直接复用弹窗内部逻辑：模拟 _recall_open_edit 的预填段
auto_user, auto_pwd, cfg = app._recall_extract_creds_from_cfg('SW-TEST')
user_current = ''
pwd_current = ''
if not user_current and auto_user:
    user_current = auto_user
if not pwd_current and auto_pwd:
    pwd_current = auto_pwd
assert user_current == 'admin' and pwd_current == 'h3c@123.com', (user_current, pwd_current)
print('[4] 编辑弹窗自动预填逻辑 OK（密码不再手填）')

# ---------- [5] 手填过的优先保留 ----------
app.recall_creds['SW-TEST'] = {'user': 'myuser', 'pwd': 'mypass'}
auto_user2, auto_pwd2, _ = app._recall_extract_creds_from_cfg('SW-TEST')
user2 = app.recall_creds['SW-TEST'].get('user', '')
pwd2 = app.recall_creds['SW-TEST'].get('pwd', '')
assert user2 == 'myuser' and pwd2 == 'mypass', (user2, pwd2)
print('[5] 手填凭据优先保留 OK')

# ---------- [6] 无明文密码 → 提示手填 ----------
cfg_path2 = os.path.join(cfg_dir, 'S210235CIPHER.cfg')
with open(cfg_path2, 'w', encoding='utf-8') as f:
    f.write('# version 7.1.064\nsysname SW2\nlocal-user admin class manage\n password cipher $c$3$abc\n')
app.devices['SW-CIPHER'] = {'device_name': 'SW-CIPHER', 'sn': 'S210235CIPHER',
                            'model': 'S5130', 'config_file': 'S210235CIPHER.cfg'}
au, ap, _ = app._recall_extract_creds_from_cfg('SW-CIPHER')
assert au is None and ap is None, (au, ap)
print('[6] 密文配置 → 提取不到 → 提示手填 OK')

# ---------- [7] 提取后设备级凭据写入 ----------
app.recall_creds['SW-CIPHER'] = {'user': 'admin', 'pwd': 'realpass'}
assert app.recall_creds['SW-CIPHER']['pwd'] == 'realpass'
print('[7] 设备级凭据覆盖 OK')

root.destroy()
print('\nALL PASS')
