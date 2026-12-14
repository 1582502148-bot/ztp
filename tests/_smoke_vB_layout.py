# -*- coding: utf-8 -*-
"""vB 冒烟：布局重构（全局服务状态胶囊 / 死代码清理 / 表单统一）。"""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tkinter as tk

import ztp_integrated_tool as zit

PASS = []
FAIL = []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, (' | ' + str(detail)) if detail else ''))


SRC = io.open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           'ztp_integrated_tool.py'), encoding='utf-8', newline='').read()

# ---------------------------------------------------------------- 静态断言
check('静态：StatusPill 支持 pill_bg', 'def __init__(self, parent, textvariable=None, initial="", pill_bg=None, **kw):' in SRC)
check('静态：标题条挂 TFTP 胶囊', 'self._nav_tftp_pill = StatusPill(title_bar' in SRC)
check('静态：标题条挂 DHCP 胶囊', 'self._nav_dhcp_pill = StatusPill(title_bar' in SRC)
check('静态：胶囊走 pill_bg=panel', "pill_bg=c['panel']" in SRC)
check('静态：3 秒节拍同步胶囊（return 前）',
      SRC.find('TFTP 运行中' + "' if self.tftp_running") < SRC.find("if not getattr(self, 'device_tree', None):")
      and "_nav_tftp_status_var.set('TFTP 运行中' if self.tftp_running else 'TFTP 未启动')" in SRC)
check('静态：死方法 _build_header 已删除', 'def _build_header' not in SRC)
check('静态：无 _build_header 调用残留', '_build_header(' not in SRC)
check('静态：DHCP 表单行距 pady=4', 'row.pack(fill=tk.X, padx=5, pady=4)' in SRC)
check('静态：旧 pady=2 表单行已清', 'row.pack(fill=tk.X, padx=5, pady=2)' not in SRC)
check('静态：输入框宽度统一 20',
      'textvariable=self.dhcp_pool_start_var, width=20' in SRC
      and 'textvariable=self.dhcp_pool_start_var, width=18' not in SRC)
check('静态：无裸 LF（纯 CRLF）', SRC.count('\n') == SRC.count('\r\n'))

# ---------------------------------------------------------------- 真实例化
root = tk.Tk()
root.withdraw()
app = zit.ZTPIntegratedTool(root)
check('主程序实例化 OK', app is not None)
check('全局胶囊 var 存在', getattr(app, '_nav_tftp_status_var', None) is not None
      and getattr(app, '_nav_dhcp_status_var', None) is not None)
check('胶囊控件存在（StatusPill 实例）', app._nav_tftp_pill is not None
      and app._nav_dhcp_pill is not None)
check('胶囊底色 = panel 白', app._nav_tftp_pill.cget('bg') == '#FFFFFF')

# 3 秒节拍同步：直接调 refresh_device_statuses（无需设备页）
app.refresh_device_statuses()
check('节拍同步：TFTP 未启动文案', app._nav_tftp_status_var.get() == 'TFTP 未启动')
check('节拍同步：DHCP 未启动文案', app._nav_dhcp_status_var.get() == 'DHCP 未启动')
app.tftp_running = True
app.dhcp_running = True
app.refresh_device_statuses()
check('节拍同步：服务运行后文案翻转', app._nav_tftp_status_var.get() == 'TFTP 运行中'
      and app._nav_dhcp_status_var.get() == 'DHCP 运行中')
app.tftp_running = False
app.dhcp_running = False

root.destroy()

print()
if FAIL:
    print('FAIL %d 项: %s' % (len(FAIL), FAIL))
    sys.exit(1)
print('ALL PASS vB 布局冒烟（%d 项）' % len(PASS))
