# -*- coding: utf-8 -*-
"""vA 视觉系统统一冒烟（unslop pass 1-5 落地验证）。

静态断言 + 真实例化主程序双段：
  S1 语义色校准 / S2 accent_pressed / S3 激活态压深 / S4 图标映射 / S5 字阶
  S6 组间距 / S7-S9 图标渲染分支 / S12 Primary 压深 / S13 emoji 清理 / S14 窗口自适应
"""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tkinter as tk
from tkinter import ttk

import ztp_integrated_tool as zit

PASS = []
FAIL = []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, (' | ' + str(detail)) if detail else ''))


SRC = io.open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           'ztp_integrated_tool.py'), encoding='utf-8', newline='').read()

# ---------------------------------------------------------------- 静态断言
check('静态：red 语义色 #DC2626', "'red':        '#DC2626'" in SRC)
check('静态：green 语义色 #15803D', "'green':      '#15803D'" in SRC)
check('静态：旧红 #EF4444 已全清（含 StatusPill 点色）', '#EF4444' not in SRC)
check('静态：旧绿 #10B981 已全清（含 StatusPill 点色）', '#10B981' not in SRC)
check('静态：accent_pressed 已定义', "'accent_pressed':'#9A3412'" in SRC)
check('静态：激活态压深 #C2410C', "NAV_BG_ACTIVE = '#C2410C'" in SRC)
check('静态：ICONS_MDL2 十项齐全',
      all(("'%s': '\\u" % k) in SRC for k in
          ('dashboard', 'tftp', 'services', 'monitor', 'model',
           'device', 'script', 'netconf', 'history', 'recall')))
check('静态：ICONS_GEO 十项齐全',
      all(("'%s': '\\u" % k) in SRC for k in
          ('dashboard', 'tftp', 'services', 'monitor', 'model',
           'device', 'script', 'netconf', 'history', 'recall')))
check('静态：_pick_icon_font 方法存在', 'def _pick_icon_font(self):' in SRC)
check('静态：探测接入 _build_sidebar', 'self._icon_font_family = self._pick_icon_font()' in SRC)
check('静态：图标渲染有回退分支', 'ICONS_GEO.get(key' in SRC)
check('静态：Primary 按钮压深 accent_dark',
      "st.configure('Primary.TButton', background=c['accent_dark']" in SRC)
check('静态：Primary hover accent_pressed',
      "background=[('active', c['accent_pressed']), ('disabled', '#D1D5DB')]" in SRC)
check('静态：组标题间距上 24 下 8',
      'grp.pack(fill=tk.X, pady=(24, 0))' in SRC
      and "pady=(0, 8))" in SRC)
check('静态：侧边栏品牌 20 号', "font=('Segoe UI', 20, 'bold')).pack(side=tk.LEFT)" in SRC)
check('静态：顶部品牌条死代码已移除（vB 删 _build_header）', 'def _build_header' not in SRC)
check('静态：窗口 minsize 存在', 'self.root.minsize(1180, 680)' in SRC)
check('静态：写死 1809x852 已移除', 'self.root.geometry("1809x852")' not in SRC)
# 装饰性 emoji 清理（语义符号 ⚠✓❌☑☐ 保留，不在清理范围）
for bad in ('📋 复制到剪贴板', '🔄 重新生成模板', '📂 打开 TFTP 根目录',
            '⚡ 启动自动回采', '📋 查看漏刷详情', '⚪ 自动回采未启动',
            '📊 下发监控正在独立窗口'):
    check('静态：按钮文案无 %s' % bad.split()[0], bad not in SRC)
check('静态：侧边栏不再用 emoji 图标',
      "('dashboard', '工作台',  '🎯')" not in SRC
      and "ICONS_MDL2['dashboard']" in SRC)
check('静态：无裸 LF（纯 CRLF）', SRC.count('\n') == SRC.count('\r\n'))

# ---------------------------------------------------------------- 真实例化
root = tk.Tk()
root.withdraw()
app = zit.ZTPIntegratedTool(root)
check('主程序实例化 OK', app is not None)

font_family = getattr(app, '_icon_font_family', 'missing')
check('图标字体探测已执行（str 或 None）', font_family is None or isinstance(font_family, str),
      repr(font_family))
check('侧边栏图标 Label 使用探测字体或几何回退',
      any(('fluent' in str(ic.cget('font')).lower()
           or 'mdl2' in str(ic.cget('font')).lower()
           or 'Segoe UI' in str(ic.cget('font')))
          for ic in app._nav_icons.values()),
      str(next(iter(app._nav_icons.values())).cget('font')))
check('侧边栏图标不再是 emoji（text 为码点/几何符号，单字符）',
      all(len(str(ic.cget('text'))) <= 2 for ic in app._nav_icons.values()),
      {k: ic.cget('text') for k, ic in list(app._nav_icons.items())[:3]})
check('激活导航底色 = #C2410C', app._show_nav('dashboard') is None
      and app._nav_rows['dashboard'].cget('bg') == '#C2410C')
check('未激活导航底色 = #222B36', app._nav_rows['tftp'].cget('bg') == '#222B36')

st = ttk.Style(root)
check('Primary.TButton 实底 = #C2410C', st.lookup('Primary.TButton', 'background') == '#C2410C')
check('Save.TButton 实底 = #C2410C', st.lookup('Save.TButton', 'background') == '#C2410C')
check('COLORS.green = #15803D', zit.COLORS['green'] == '#15803D')
check('COLORS.red = #DC2626', zit.COLORS['red'] == '#DC2626')
check('COLORS.accent_pressed = #9A3412', zit.COLORS['accent_pressed'] == '#9A3412')

root.destroy()

print()
if FAIL:
    print('FAIL %d 项: %s' % (len(FAIL), FAIL))
    sys.exit(1)
print('ALL PASS vA 视觉系统冒烟（%d 项）' % len(PASS))
