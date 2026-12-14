# -*- coding: utf-8 -*-
"""Headless 构建冒烟：仅验证 create_netconf_tab 能无异常地把事件订阅页建出来。
不连设备、不建主窗口全部页签。"""
import tkinter as tk
import tkinter.ttk as ttk
import importlib
import ztp_integrated_tool as m

root = tk.Tk()
root.withdraw()

class FakeApp(m.ZTPIntegratedTool):
    """复刻真实类但跳过重型 __init__，仅提供 create_netconf_tab 构建所需的 self 属性。"""
    def __init__(self):
        self.root = root
        self.content_area = ttk.Frame(root)
        # 真实 app 在 __init__ 注册样式；此处补两个，避免 ttk 报 unknown style 造成 UI 状态闪烁
        st = ttk.Style(root)
        try:
            st.configure("Primary.TButton", foreground="white", background="#C2410C")
            st.configure("Danger.TButton", foreground="white", background="#C2410C")
        except Exception:
            pass

app = FakeApp()
frame = ttk.Frame(root)

# 直接调用真实方法（不绑定类，传 fake self）
try:
    m.ZTPIntegratedTool.create_netconf_tab(app, parent=frame)
    print("[OK] create_netconf_tab 构建无异常")
except Exception as e:
    import traceback
    traceback.print_exc()
    print("[FAIL] create_netconf_tab 异常:", e)
    raise SystemExit(1)

# 校验订阅页关键控件已建立
need = [
    "netconf_sub_stream_var", "netconf_sub_filter_var", "netconf_sub_btn",
    "netconf_sub_stop_btn", "netconf_sub_status_var", "netconf_sub_text", "_netconf_sub",
    "netconf_sub_count_var", "_sub_event_count",
]
missing = [n for n in need if not hasattr(app, n)]
if missing:
    print("[FAIL] 缺少订阅页控件:", missing)
    raise SystemExit(1)
print("[OK] 订阅页控件齐全:", need)

# 订阅/停止方法存在
for fn in ("_netconf_sub_start", "_netconf_sub_stop", "_netconf_sub_on_notification",
           "_netconf_sub_on_error", "_netconf_sub_on_state", "_set_sub_mode",
           "_netconf_sub_clear", "_netconf_sub_export"):
    if not hasattr(m.ZTPIntegratedTool, fn):
        print("[FAIL] 缺少方法:", fn)
        raise SystemExit(1)
print("[OK] 订阅相关方法齐全")

# 校验默认状态：停止按钮禁用、订阅按钮因未连接而禁用
# 注：用 .state() 元组判定（比 cget('state') 在自定义 ttk 样式下更稳定）
app.netconf_sub_btn.config(state='normal')   # 模拟连接后启用
app.netconf_sub_stop_btn.config(state='disabled')
app._set_sub_mode(True)
assert 'disabled' in app.netconf_sub_btn.state(), "订阅中 订阅按钮应禁用"
assert 'disabled' not in app.netconf_sub_stop_btn.state(), "订阅中 停止按钮应启用"
app._set_sub_mode(False)
assert 'disabled' not in app.netconf_sub_btn.state(), "停止后 订阅按钮应恢复"
assert 'disabled' in app.netconf_sub_stop_btn.state(), "停止后 停止按钮应禁用"
print("[OK] _set_sub_mode 状态切换正确")

print("\nGUI 构建冒烟 ALL PASSED")
root.destroy()
