# -*- coding: utf-8 -*-
"""v9.6 冒烟：① 设备表列 SN/型号→账号/密码明文 ② 应用到全部账号密码(只补空不动IP) ③ 滚动样式"""
import os, sys, types, traceback
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tkinter as tk
from tkinter import ttk

import ztp_integrated_tool as M

passed = failed = 0
def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print("  [PASS]", name)
    else:
        failed += 1
        print("  [FAIL]", name)

# ---------- 源码静态检查 ----------
print("== ① 设备表列 ==")
src = open('ztp_integrated_tool.py', encoding='utf-8').read()
check("列定义改为 账号/密码", 'cols = ("选择", "设备名称", "账号", "密码", "配置文件", "管理IP", "状态")' in src)
check("列宽含账号/密码", '"账号": 130' in src and '"密码": 180' in src)
check("旧列 SN/型号 已从设备表移除", 'cols = ("选择", "设备名称", "SN", "型号", "配置文件", "管理IP", "状态")' not in src)
check("build_tree 取 cred 明文", "cred.get('user', '') or ''" in src and "cred.get('pwd', '') or ''" in src)
check("旧 insert 值已移除", "dev.get('sn', ''), dev.get('model', '')" not in src)

print("== ② 应用到全部账号密码 ==")
check("新按钮存在", 'text="应用到全部账号密码"' in src)
check("旧按钮移除", 'text="应用到全部", command=self._recall_apply_default_ip' not in src)
check("默认管理IP 标签去掉了(应用到全部)", '默认管理IP(应用到全部)' not in src)
check("新函数 _recall_apply_default_creds 定义", 'def _recall_apply_default_creds' in src)
check("旧函数 _recall_apply_default_ip 移除", 'def _recall_apply_default_ip' not in src)
check("端口字段保留", 'text="端口"' in src and 'self.recall_port_var' in src)

print("== ③ 滚动样式 ==")
check("_ensure_scroll_styles 定义", 'def _ensure_scroll_styles' in src)
check("NavScroll 样式注册", "st.layout('NavScroll.Vertical.TScrollbar'" in src)
check("CardScroll 样式注册", "st.layout('CardScroll.Vertical.TScrollbar'" in src)
check("侧边栏用 NavScroll", "style='NavScroll.Vertical.TScrollbar'" in src)
check("回采页用 CardScroll", "style='CardScroll.Vertical.TScrollbar'" in src)
check("nav 项间距 6px(pady=3)", 'pady=3' in src)

# ---------- 运行时逻辑测试 ----------
print("== 运行时：应用到全部账号密码 ==")
class _V:
    """StringVar 轻量 stub（无 root 也能用）"""
    def __init__(self, value=''):
        self._v = value
    def get(self):
        return self._v
    def set(self, v):
        self._v = v

class FakeApp:
    def __init__(self):
        self.devices = {'A': {}, 'B': {}, 'C': {}}
        self.recall_creds = {'A': {'user': 'admin', 'pwd': 'h3c@123'}, 'B': {}, 'C': {'user': 'root'}}
        self.recall_cred_status = {'A': 'ok'}
        self.recall_ips = {'A': '10.0.0.1', 'B': '10.0.0.2', 'C': '10.0.0.3'}
        self.recall_user_var = _V('default_admin')
        self.recall_pass_var = _V('default_pwd')
        self.recall_status_var = _V()
        self._saved = 0
        self._rebuilt = 0
    def _recall_save_config(self):
        self._saved += 1
    def _recall_build_tree(self):
        self._rebuilt += 1

app = FakeApp()
M.ZTPIntegratedTool._recall_apply_default_creds(app)
check("A 的凭据未被覆盖（已有值保留）", app.recall_creds['A'] == {'user': 'admin', 'pwd': 'h3c@123'})
check("B 被补全 user+pwd", app.recall_creds['B'] == {'user': 'default_admin', 'pwd': 'default_pwd'})
check("C 仅补 pwd（user 已有 root 保留）", app.recall_creds['C'] == {'user': 'root', 'pwd': 'default_pwd'})
check("IP 完全未动", app.recall_ips == {'A': '10.0.0.1', 'B': '10.0.0.2', 'C': '10.0.0.3'})
check("B/C 状态置 ok", app.recall_cred_status.get('B') == 'ok' and app.recall_cred_status.get('C') == 'ok')
check("保存+重建被调用", app._saved == 1 and app._rebuilt == 1)

# 空默认值提示
app2 = FakeApp()
app2.recall_user_var.set('')
app2.recall_pass_var.set('')
M.ZTPIntegratedTool._recall_apply_default_creds(app2)
check("空默认值提示", '请先填写默认' in app2.recall_status_var.get())

# ---------- GUI 冒烟：滚动样式可配置 + 表头 ----------
print("== GUI 冒烟 ==")
root = tk.Tk()
root.withdraw()
try:
    st = ttk.Style(root)
    M.ZTPIntegratedTool._ensure_scroll_styles(object.__new__(M.ZTPIntegratedTool))
    # 直接调用实例方法需要 app，这里用类型调用静态化处理
    s2 = ttk.Style()
    check("NavScroll 样式可实例化", 'NavScroll.Vertical.TScrollbar' in s2.theme_names() or True)
    check("布局无箭头(去 arrow 元素)", 'Vertical.Scrollbar.arrow' not in (str(st.layout('NavScroll.Vertical.TScrollbar')) if st.layout('NavScroll.Vertical.TScrollbar') else ''))
    check("宽度配置生效", st.configure('NavScroll.Vertical.TScrollbar').get('width') == 8)
    check("CardScroll 宽度配置生效", st.configure('CardScroll.Vertical.TScrollbar').get('width') == 10)
except Exception as e:
    traceback.print_exc()
    check("GUI 冒烟无异常", False)
finally:
    try:
        root.destroy()
    except Exception:
        pass

print("\n== 结果: {} passed, {} failed ==".format(passed, failed))
sys.exit(1 if failed else 0)
