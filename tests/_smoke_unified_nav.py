# -*- coding: utf-8 -*-
"""侧边栏"整块统一"改后冒烟测试：
- 启动 GUI（root.withdraw 隐藏）
- 构造一个有 9 个 nav 项的占位结构（不依赖真实业务页）
- 验证 _show_nav / _nav_hover 同步 row + inner + button + icon 四处底色
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 只 import 需要用到的常量
import ztp_integrated_tool as m
NAV_BG_IDLE   = m.NAV_BG_IDLE
NAV_BG_ACTIVE = m.NAV_BG_ACTIVE
NAV_HOVER_BG  = m.NAV_HOVER_BG
NAV_FG_IDLE   = m.NAV_FG_IDLE
NAV_FG_ACTIVE = m.NAV_FG_ACTIVE
NAV_FONT_IDLE = m.NAV_FONT_IDLE
NAV_FONT_ACT  = m.NAV_FONT_ACT
NAV_ICON_FONT = m.NAV_ICON_FONT

import tkinter as tk
from tkinter import ttk

class FakeApp:
    """最小化复刻 _build_sidebar / _show_nav / _nav_hover 所需的接口"""
    def __init__(self, root):
        c = {'header_bg': '#222B36', 'app_bg': '#F7F8FA', 'panel': '#FFFFFF',
             'border': '#E5E7EB', 'text': '#1F2A36', 'muted': '#6B7785', 'accent': '#E8832A'}
        self._nav_buttons = {}
        self._nav_rows = {}
        self._nav_inners = {}
        self._nav_icons = {}
        self._nav_titles = {}
        self._current_nav = None
        # 真实 _show_nav 会遍历 _nav_frames 做显隐，并读写 D 档新增的 content/indicator；
        # 本测试只关心配色联动，给占位即可（断言不涉及这两项）。
        self._nav_frames = {}
        self._nav_contents = {}
        self._nav_indicators = {}

        sb = tk.Frame(root, bg=c['header_bg'], width=212)
        sb.pack(side=tk.LEFT, fill=tk.Y)
        sb.pack_propagate(False)
        nav = tk.Frame(sb, bg=c['header_bg'])
        nav.pack(fill=tk.X, padx=0, pady=(4, 0))

        groups = [
            ('概览',     [('dashboard','工作台','🎯')]),
            ('部署服务', [('tftp','TFTP','📡'),('services','DHCP','🌐')]),
            ('设备资产', [('model','型号','🖥'),('device','设备','📋'),('monitor','监控','📊')]),
            ('工具',     [('script','脚本生成','🔧'),('netconf','NETCONF','🛰'),('history','连接记录','📜')]),
        ]
        for g_label, items in groups:
            tk.Label(nav, text=g_label, bg=c['header_bg'], fg='#94A3B8',
                     font=('Segoe UI', 10, 'bold')).pack(anchor='w', padx=16, pady=(16, 6))
            for key, label, icon in items:
                row = tk.Frame(nav, bg=NAV_BG_IDLE)
                row.pack(fill=tk.X, padx=8, pady=2)
                inner = tk.Frame(row, bg=NAV_BG_IDLE)
                inner.pack(fill=tk.X, expand=True)
                ic = tk.Label(inner, text=icon, bg=NAV_BG_IDLE, fg=NAV_FG_IDLE,
                              font=NAV_ICON_FONT, width=2, anchor='w')
                ic.pack(side=tk.LEFT, padx=(13, 4))
                self._nav_icons[key] = ic
                btn = tk.Button(inner, text=label, bg=NAV_BG_IDLE, fg=NAV_FG_IDLE,
                                font=NAV_FONT_IDLE, bd=0, highlightthickness=0,
                                relief=tk.FLAT, overrelief=tk.FLAT,
                                anchor='w', padx=13, pady=9, cursor='hand2')
                btn.pack(side=tk.LEFT, fill=tk.X, expand=True)
                self._nav_rows[key] = row
                self._nav_inners[key] = inner
                self._nav_buttons[key] = btn
                self._nav_titles[key] = label

        # 真实 _show_nav 操作的 content 就是本测试自建的 inner，直接指过去
        self._nav_contents = self._nav_inners

        # 页面容器占位：真实实例里由 _new_page 注册到 content_area（grid 管理），
        # 这里用独立的 host 容器顶上（root 已被 pack 占用，不能直接 grid）
        page_host = tk.Frame(root)
        page_host.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._nav_frames = {key: tk.Frame(page_host) for key in self._nav_buttons}

        # 复用真实工具类方法
        self._show_nav = m.ZTPIntegratedTool._show_nav.__get__(self)
        self._nav_hover = m.ZTPIntegratedTool._nav_hover.__get__(self)

    def bg_of(self, key):
        return {
            'row':   self._nav_rows[key].cget('bg'),
            'inner': self._nav_inners[key].cget('bg'),
            'btn':   self._nav_buttons[key].cget('bg'),
            'icon':  self._nav_icons[key].cget('bg'),
            'btn_fg': self._nav_buttons[key].cget('fg'),
            'icon_fg': self._nav_icons[key].cget('fg'),
            'btn_font': self._nav_buttons[key].cget('font'),
        }

root = tk.Tk()
root.withdraw()
app = FakeApp(root)


def _tk_font(t):
    """Tk 会把 font 元组规范化成 '{Segoe UI} 11 bold' 这样的字符串，两种写法都算相等。"""
    if isinstance(t, (tuple, list)):
        return ' '.join(('{%s}' % x) if ' ' in str(x) else str(x) for x in t)
    return str(t)


def font_eq(actual, expected):
    return str(actual) == str(expected) or str(actual) == _tk_font(expected)

# ---- 初始：所有项都是 IDLE
for k in app._nav_buttons:
    s = app.bg_of(k)
    assert s['row']==NAV_BG_IDLE and s['inner']==NAV_BG_IDLE and s['btn']==NAV_BG_IDLE and s['icon']==NAV_BG_IDLE, f"{k} init not idle: {s}"
    assert s['btn_fg']==NAV_FG_IDLE and s['icon_fg']==NAV_FG_IDLE
    assert font_eq(s['btn_font'], NAV_FONT_IDLE), f"{k} btn_font {s['btn_font']!r} != {NAV_FONT_IDLE!r}"
print("[1/4] 初始全 IDLE  ✓")

# ---- 激活 dashboard：row+inner+btn+icon 同步变 ACTIVE，白字粗体
app._show_nav('dashboard')
for k in app._nav_buttons:
    s = app.bg_of(k)
    expected_bg = NAV_BG_ACTIVE if k=='dashboard' else NAV_BG_IDLE
    expected_fg = NAV_FG_ACTIVE if k=='dashboard' else NAV_FG_IDLE
    expected_font = NAV_FONT_ACT if k=='dashboard' else NAV_FONT_IDLE
    assert s['row']==expected_bg,   f"{k} row bg {s['row']} != {expected_bg}"
    assert s['inner']==expected_bg, f"{k} inner bg {s['inner']} != {expected_bg}"
    assert s['btn']==expected_bg,   f"{k} btn bg {s['btn']} != {expected_bg}"
    assert s['icon']==expected_bg,  f"{k} icon bg {s['icon']} != {expected_bg}"
    assert s['btn_fg']==expected_fg,  f"{k} btn_fg {s['btn_fg']} != {expected_fg}"
    assert s['icon_fg']==expected_fg, f"{k} icon_fg {s['icon_fg']} != {expected_fg}"
    assert font_eq(s['btn_font'], expected_font), f"{k} btn_font {s['btn_font']!r} != {expected_font!r}"
print("[2/4] 激活 dashboard 四处同步 ACTIVE  ✓")

# ---- hover 一项未激活的：整行变 HOVER_BG
app._nav_hover('tftp', True)
s = app.bg_of('tftp')
assert s['row']==NAV_HOVER_BG and s['inner']==NAV_HOVER_BG and s['btn']==NAV_HOVER_BG and s['icon']==NAV_HOVER_BG, f"hover tftp not all hover: {s}"
# dashboard 仍是 ACTIVE（hover 跳过当前激活）
s = app.bg_of('dashboard')
assert s['row']==NAV_BG_ACTIVE and s['btn']==NAV_BG_ACTIVE, f"hover should not change active: {s}"
print("[3/4] hover 整行变 HOVER_BG，激活项不变  ✓")

# ---- 切换激活到 tftp：dashboard 回 IDLE，tftp 变 ACTIVE
app._show_nav('tftp')
s = app.bg_of('dashboard')
assert s['row']==NAV_BG_IDLE and s['inner']==NAV_BG_IDLE and s['btn']==NAV_BG_IDLE and s['icon']==NAV_BG_IDLE
assert s['btn_fg']==NAV_FG_IDLE
s = app.bg_of('tftp')
assert s['row']==NAV_BG_ACTIVE and s['inner']==NAV_BG_ACTIVE and s['btn']==NAV_BG_ACTIVE and s['icon']==NAV_BG_ACTIVE
print("[4/4] 切换激活态两边同步  ✓")

root.destroy()
print("\n所有冒烟测试通过：激活项是一整块连续橙色卡片，无拼贴。")
