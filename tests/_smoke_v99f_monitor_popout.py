# -*- coding: utf-8 -*-
"""v9.9f 冒烟：下发监控「弹出独立窗口 / 收回主界面」全链路。

真实实例化主程序，跑完整往返：
  初始(主界面) -> 弹出(独立窗口) -> 期间写日志/刷看板 -> 收回 -> 校验回填 -> 再往返一次
"""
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
check('静态：面板工厂方法存在', 'def _monitor_build_panel(self, body):' in SRC)
check('静态：弹窗/收回方法存在',
      'def _monitor_pop_out(self):' in SRC and 'def _monitor_dock_back(self):' in SRC)
check('静态：主界面按钮接上弹窗', 'command=self._monitor_pop_out' in SRC)
check('静态：提示条按钮接上收回', 'command=self._monitor_dock_back' in SRC)
check('静态：默认置顶变量初值为 True',
      "self._monitor_topmost_var = tk.BooleanVar(value=True)" in SRC)
check('静态：关窗协议已接管', 'win.protocol("WM_DELETE_WINDOW", self._monitor_on_window_close)' in SRC)
check('静态：teardown 会置 None（不留悬空引用）',
      "self.connection_tree = None" in SRC and "self.log_text = None" in SRC)
check('静态：无裸 hasattr(self, \'log_text\') 残留',
      "hasattr(self, 'log_text')" not in SRC)
check('静态：无裸 hasattr(self, \'dispatch_summary_var\') 残留',
      "hasattr(self, 'dispatch_summary_var')" not in SRC)
check('静态：update_transfer_tree 有 None 守卫',
      "if getattr(self, 'connection_tree', None) is None:" in SRC)
check('静态：log_message 走内存缓冲', 'buf = self._monitor_get_log_buffer()' in SRC)

# ---------------------------------------------------------------- 真实实例化
root = tk.Tk()
root.withdraw()
app = zit.ZTPIntegratedTool(root)

check('主程序实例化 OK', app is not None)

# [初始态] 主界面页签实例
check('初始：_monitor_body 存在', getattr(app, '_monitor_body', None) is not None)
check('初始：面板控件已创建',
      getattr(app, 'connection_tree', None) is not None
      and getattr(app, 'log_text', None) is not None
      and getattr(app, 'dispatch_tree', None) is not None)
check('初始：无独立窗口', getattr(app, '_monitor_win', None) is None)
check('初始：提示条未显示', (app._monitor_hint.winfo_manager() or '') == '',
      'manager=%r' % app._monitor_hint.winfo_manager())
check('初始：面板挂在主窗口内',
      str(app.connection_tree.winfo_toplevel()) == str(root),
      app.connection_tree.winfo_toplevel())
check('初始：body 下有面板子控件', len(app._monitor_body.winfo_children()) > 0)

# 记一条基线日志，稍后校验跨窗口回填
app.log_message('V99F-基线日志-跨窗口回填校验')
check('初始：日志写入缓冲', any('V99F-基线日志' in s for s in app._log_buffer))

# ---------------------------------------------------------------- 弹出
app._monitor_pop_out()
root.update()

win = getattr(app, '_monitor_win', None)
check('弹出：独立窗口已创建', win is not None and isinstance(win, tk.Toplevel))
check('弹出：面板已移入独立窗口',
      str(app.connection_tree.winfo_toplevel()) == str(win),
      app.connection_tree.winfo_toplevel())
check('弹出：独立窗口是新实例（非主界面那棵）',
      str(app.connection_tree.winfo_toplevel()) != str(root))
check('弹出：主界面 body 已清空', len(app._monitor_body.winfo_children()) == 0,
      len(app._monitor_body.winfo_children()))
check('弹出：提示条已显示', (app._monitor_hint.winfo_manager() or '') == 'pack',
      'manager=%r' % app._monitor_hint.winfo_manager())
check('弹出：默认置顶已生效', bool(win.attributes('-topmost')) is True,
      win.attributes('-topmost'))
check('弹出：窗口标题正确', '下发监控' in win.title(), win.title())

# 弹出期间写日志（不崩 + 落到新实例）
app.log_message('V99F-弹窗期间日志-应被回填')
check('弹出期间：日志写入新实例的 log_text',
      'V99F-弹窗期间日志' in app.log_text.get('1.0', tk.END))
check('弹出期间：缓冲同步累积',
      any('V99F-弹窗期间日志' in s for s in app._log_buffer))

# 弹出期间刷新看板 / 传输树（不崩）
try:
    app.refresh_dispatch_board()
    app.update_transfer_tree()
    app.log_connection('192.0.2.9', 'configuration/TEST.cfg')
    ok_runtime = True
    err = ''
except Exception as e:
    ok_runtime = False
    err = e
check('弹出期间：刷新看板/传输树/连接记录均不崩', ok_runtime, err)

# 主界面页签此时无控件，调旧入口不能抛
# （clear_log 会按设计清空缓冲，故留到「收回 + 回填校验」之后单独测）
try:
    app.log_message('V99F-弹窗期间第二条例日志')
    ok_clear = True
    err2 = ''
except Exception as e:
    ok_clear = False
    err2 = e
check('弹出期间：主界面无控件时 log_message 不崩', ok_clear, err2)

# ---------------------------------------------------------------- 置顶开关
app._monitor_topmost_var.set(False)
app._monitor_toggle_topmost()
root.update()
check('置顶开关：可取消', bool(win.attributes('-topmost')) is False,
      win.attributes('-topmost'))
app._monitor_topmost_var.set(True)
app._monitor_toggle_topmost()
root.update()
check('置顶开关：可重开', bool(win.attributes('-topmost')) is True,
      win.attributes('-topmost'))

# ---------------------------------------------------------------- 收回
win_ref = win
app._monitor_dock_back()
root.update()

check('收回：_monitor_win 已清空', getattr(app, '_monitor_win', None) is None)
check('收回：独立窗口已销毁', not win_ref.winfo_exists())
check('收回：面板已回到主窗口',
      str(app.connection_tree.winfo_toplevel()) == str(root),
      app.connection_tree.winfo_toplevel())
check('收回：提示条已隐藏', (app._monitor_hint.winfo_manager() or '') == '',
      'manager=%r' % app._monitor_hint.winfo_manager())
check('收回：面板控件已重建',
      app.connection_tree is not None and app.log_text is not None
      and app.dispatch_tree is not None)
check('收回：body 下重新有面板子控件', len(app._monitor_body.winfo_children()) > 0)
check('收回：日志被回填（基线日志可见）',
      'V99F-基线日志' in app.log_text.get('1.0', tk.END))
check('收回：日志被回填（弹窗期间日志可见）',
      'V99F-弹窗期间日志' in app.log_text.get('1.0', tk.END))
check('收回：日志被回填（弹窗期间第二条也可见）',
      'V99F-弹窗期间第二条' in app.log_text.get('1.0', tk.END))
check('收回：连接记录树列数正确', len(app.connection_tree['columns']) == 8,
      len(app.connection_tree['columns']))
check('收回：看板树列数正确', len(app.dispatch_tree['columns']) == 6,
      len(app.dispatch_tree['columns']))
check('收回：主窗口被提到前面（deiconify/lift 不崩）', True)

# ---------------------------------------------------------------- 二次往返
app._monitor_pop_out()
root.update()
check('往返：第二次弹出成功', getattr(app, '_monitor_win', None) is not None)
win2 = app._monitor_win
app._monitor_dock_back()
root.update()
check('往返：第二次收回成功',
      getattr(app, '_monitor_win', None) is None and not win2.winfo_exists())
check('往返：面板仍在主窗口',
      str(app.connection_tree.winfo_toplevel()) == str(root))
check('往返：日志仍完整',
      'V99F-基线日志' in app.log_text.get('1.0', tk.END))

# ---------------------------------------------------------------- clear_log
app.clear_log()
check('clear_log：内存缓冲已清空', len(app._log_buffer) == 0, len(app._log_buffer))
check('clear_log：log_text 已清空', app.log_text.get('1.0', tk.END).strip() == '')
app.log_message('V99F-clear 之后的新日志')
check('clear_log：新日志重新累积',
      any('V99F-clear 之后的新日志' in s for s in app._log_buffer)
      and 'V99F-clear 之后的新日志' in app.log_text.get('1.0', tk.END))

# ---------------------------------------------------------------- 边界
try:
    app._monitor_teardown_panel(None)
    ok_td = True
    err3 = ''
except Exception as e:
    ok_td = False
    err3 = e
check('边界：teardown(None) 不崩', ok_td, err3)

# teardown 后属性置 None，且旧入口不崩
app._monitor_teardown_panel(app._monitor_body)
check('边界：teardown 后面板属性为 None',
      app.connection_tree is None and app.log_text is None and app.dispatch_tree is None)
try:
    app.clear_log()
    app.log_message('V99F-teardown 后写日志')
    app.update_transfer_tree()
    app.refresh_dispatch_board()
    ok_after = True
    err4 = ''
except Exception as e:
    ok_after = False
    err4 = e
check('边界：面板销毁后所有写入入口均静默不崩', ok_after, err4)
check('边界：销毁后日志仍进缓冲（不丢）',
      any('V99F-teardown 后写日志' in s for s in app._log_buffer))
# 恢复现场，便于后续回归共用
app._monitor_build_panel(app._monitor_body)

# 收回时不会重复建窗
app._monitor_dock_back()
root.update()
check('边界：无窗口时收回不崩', getattr(app, '_monitor_win', None) is None)

print('-' * 60)
print('%d PASS / %d FAIL' % (len(PASS), len(FAIL)))
if FAIL:
    print('失败项:', FAIL)
    sys.exit(1)
print('ALL PASS')
sys.exit(0)
