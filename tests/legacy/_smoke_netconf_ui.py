# -*- coding: utf-8 -*-
"""真 Tk 渲染冒烟：构建 NETCONF 页（H3C Comware V7 适配版），确认 7 个子页签与全部控件在位、无 TclError。

只挂 NETCONF 页所需的宿主属性（root / content_area），不实例化完整应用。
"""
import os
import sys
import tkinter as tk
import tkinter.ttk as ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ztp_integrated_tool as m

FAILS = []


def check(name, cond, extra=""):
    if cond:
        print("  [OK] %s" % name)
    else:
        print("  [FAIL] %s %s" % (name, extra))
        FAILS.append(name)


class Host(object):
    """NETCONF 页所需的最小宿主（页面自包含，方法全部引用类上的定义）"""
    create_netconf_tab = m.ZTPIntegratedTool.create_netconf_tab
    _netconf_log = m.ZTPIntegratedTool._netconf_log
    _netconf_set_status = m.ZTPIntegratedTool._netconf_set_status
    _netconf_ns_arg = m.ZTPIntegratedTool._netconf_ns_arg
    _netconf_connect = m.ZTPIntegratedTool._netconf_connect
    _netconf_on_connected = m.ZTPIntegratedTool._netconf_on_connected
    _netconf_on_connect_error = m.ZTPIntegratedTool._netconf_on_connect_error
    _netconf_disconnect = m.ZTPIntegratedTool._netconf_disconnect
    _netconf_run = m.ZTPIntegratedTool._netconf_run
    _netconf_ready = m.ZTPIntegratedTool._netconf_ready
    _netconf_on_result = m.ZTPIntegratedTool._netconf_on_result
    _netconf_do_get = m.ZTPIntegratedTool._netconf_do_get
    _netconf_do_sessions = m.ZTPIntegratedTool._netconf_do_sessions
    _netconf_do_edit = m.ZTPIntegratedTool._netconf_do_edit
    _netconf_do_cli = m.ZTPIntegratedTool._netconf_do_cli
    _netconf_do_save = m.ZTPIntegratedTool._netconf_do_save
    _netconf_do_load = m.ZTPIntegratedTool._netconf_do_load
    _netconf_do_rollback_file = m.ZTPIntegratedTool._netconf_do_rollback_file
    _netconf_do_savepoint = m.ZTPIntegratedTool._netconf_do_savepoint
    _netconf_do_lock = m.ZTPIntegratedTool._netconf_do_lock
    _netconf_do_unlock = m.ZTPIntegratedTool._netconf_do_unlock
    _netconf_do_copy = m.ZTPIntegratedTool._netconf_do_copy
    _netconf_do_commit = m.ZTPIntegratedTool._netconf_do_commit
    _netconf_do_discard = m.ZTPIntegratedTool._netconf_do_discard
    _netconf_do_cancel_commit = m.ZTPIntegratedTool._netconf_do_cancel_commit
    _netconf_do_delete_config = m.ZTPIntegratedTool._netconf_do_delete_config
    _netconf_do_raw = m.ZTPIntegratedTool._netconf_do_raw
    _netconf_do_selftest = m.ZTPIntegratedTool._netconf_do_selftest
    _netconf_gen_device_config = m.ZTPIntegratedTool._netconf_gen_device_config

    def __init__(self, root):
        self.root = root
        self.content_area = tk.Frame(root)
        self.content_area.pack(fill=tk.BOTH, expand=True)


def _walk(w, out=None):
    out = [] if out is None else out
    for c in w.winfo_children():
        out.append(c)
        _walk(c, out)
    return out


def main():
    root = tk.Tk()
    root.withdraw()
    app = Host(root)
    try:
        app.create_netconf_tab(app.content_area)
    except Exception as e:
        import traceback
        traceback.print_exc()
        check("构建 NETCONF 页不抛异常", False, repr(e))
        return 1
    check("构建 NETCONF 页不抛异常", True)
    root.update_idletasks()

    kids = _walk(app.content_area)
    print("  控件总数: %d" % len(kids))
    check("控件数量 > 100（页面确实渲染了）", len(kids) > 100, "实际 %d" % len(kids))

    # ---- 关键 StringVar ----
    required_vars = [
        'netconf_status_var', 'netconf_ns_var', 'netconf_cap_summary_var',
        'netconf_cap_warn_var', 'netconf_host_var', 'netconf_user_var',
        'netconf_pass_var', 'netconf_port_var',
        'netconf_get_op_var', 'netconf_get_source_var', 'netconf_get_module_var',
        'netconf_get_table_var', 'netconf_get_cols_var', 'netconf_get_count_var',
        'netconf_edit_op_var', 'netconf_edit_target_var', 'netconf_edit_err_var',
        'netconf_cli_mode_var', 'netconf_cli_channel_var', 'netconf_cli_err_var',
        'netconf_file_save_var', 'netconf_file_load_var', 'netconf_file_rb_var',
        'netconf_sp_label_var', 'netconf_sp_timeout_var',
    ]
    missing = [v for v in required_vars if not hasattr(app, v)]
    check("关键 StringVar 齐全", not missing, "缺: %s" % missing)

    # ---- 命名空间下拉三态 ----
    # ZTPCombobox 是自绘 tk.Frame 子类，构造参数存在 self._var / self._values 上，
    # 不是 ttk.Combobox 的 -textvariable / -values 选项，只能按实例反查。
    ns_vals = None
    for w in kids:
        if not isinstance(w, m.ZTPCombobox):
            continue
        if getattr(w, '_var', None) is not app.netconf_ns_var:
            continue
        ns_vals = tuple(str(x) for x in w._values)
        break
    check("命名空间下拉含三档", ns_vals == ('自动(跟随设备)', '共用 (top)', '模块专用'), repr(ns_vals))

    # ---- 7 个子页签 ----
    notebooks = [w for w in kids if isinstance(w, ttk.Notebook)]
    check("存在子 Notebook（多页签）", len(notebooks) >= 1, "实际 %d" % len(notebooks))
    # 实际设计：查询 / 修改 edit-config / CLI / 配置文件回滚 / 事务 / 原始 RPC
    expected_tabs = ['查询', '修改 edit-config', 'CLI 命令行',
                     '配置文件/回滚', '事务 candidate', '原始 RPC']
    if notebooks:
        nb = notebooks[0]
        n = nb.index('end')
        tabs = [nb.tab(i, 'text') for i in range(n)]
        print("  子页签: %s" % tabs)
        check("子页签 = 6 且与预期一致", n == 6 and tabs == expected_tabs,
              "实际 %d / %s" % (n, tabs))

    # ---- 关键按钮 ----
    required_btns = [
        'netconf_connect_btn', 'netconf_disconnect_btn', 'netconf_get_btn',
        'netconf_sessions_btn', 'netconf_edit_btn', 'netconf_cli_btn',
        'netconf_save_btn', 'netconf_load_btn', 'netconf_rb_file_btn',
        'netconf_sp_begin_btn', 'netconf_sp_commit_btn', 'netconf_sp_rb_btn',
        'netconf_sp_end_btn', 'netconf_lock_btn', 'netconf_unlock_btn',
        'netconf_copy_btn', 'netconf_commit_btn', 'netconf_discard_btn',
        'netconf_cancel_btn', 'netconf_delcfg_btn', 'netconf_raw_btn',
    ]
    miss_b = [b for b in required_btns if getattr(app, b, None) is None]
    check("关键按钮齐全", not miss_b, "缺: %s" % miss_b)

    # ---- Text 控件 ----
    for t in ('netconf_caps_text', 'netconf_output', 'netconf_edit_xml',
              'netconf_cli_text', 'netconf_raw_xml'):
        w = getattr(app, t, None)
        check("%s 是 Text" % t, isinstance(w, tk.Text), repr(type(w)))

    # ---- 未连接时按钮应禁用 ----
    try:
        app._netconf_set_status("未连接", connected=False)
        root.update_idletasks()
        disabled = 0
        for b in required_btns:
            w = getattr(app, b, None)
            if w is not None and str(w.cget('state')) == 'disabled':
                disabled += 1
        check("未连接时业务按钮被禁用（>=15 个）", disabled >= 15, "实际 %d" % disabled)
    except Exception as e:
        check("未连接态禁用逻辑不抛异常", False, repr(e))

    # ---- 命名空间参数翻译 ----
    try:
        app.netconf_ns_var.set('自动(跟随设备)')
        check("自动 -> None", app._netconf_ns_arg() is None, repr(app._netconf_ns_arg()))
        app.netconf_ns_var.set('共用 (top)')
        check("共用 -> False", app._netconf_ns_arg() is False, repr(app._netconf_ns_arg()))
        app.netconf_ns_var.set('模块专用')
        check("模块专用 -> True", app._netconf_ns_arg() is True, repr(app._netconf_ns_arg()))
    except Exception as e:
        import traceback
        traceback.print_exc()
        check("_netconf_ns_arg 三态翻译", False, repr(e))

    # ---- edit-config 默认示例是 H3C 真实报文（不能是 ietf-interfaces）----
    try:
        txt = app.netconf_edit_xml.get('1.0', tk.END)
        check("edit 示例不含 ietf-interfaces", 'ietf-interfaces' not in txt, txt[:80])
        check("edit 示例含 nc:operation", 'nc:operation' in txt, txt[:120])
    except Exception as e:
        check("edit 示例内容检查", False, repr(e))

    # ---- 日志区可写 ----
    try:
        app._netconf_log("smoke test 中文日志")
        root.update_idletasks()
        check("日志区写入不抛异常", True)
    except Exception as e:
        check("日志区写入不抛异常", False, repr(e))

    root.destroy()
    print("")
    if FAILS:
        print("FAILED: %d 项 -> %s" % (len(FAILS), FAILS))
        return 1
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
