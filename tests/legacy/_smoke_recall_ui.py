# -*- coding: utf-8 -*-
"""真 Tk 渲染冒烟：构建回采页，确认新增的「并发数」控件在位、页面结构完整、无 TclError。

只挂回采页所需的宿主属性，不实例化完整应用（避免托盘/定时器/服务端口等副作用）。
"""
import os
import sys
import tempfile
import shutil
import tkinter as tk
import tkinter.ttk as ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ztp_integrated_tool as m


class Host(object):
    """回采页所需的最小宿主"""
    DEFAULT_RECALL_CMDS = m.ZTPIntegratedTool.DEFAULT_RECALL_CMDS
    _recall_load_config = m.ZTPIntegratedTool._recall_load_config
    _recall_build_tree = m.ZTPIntegratedTool._recall_build_tree
    _recall_order_sel = m.ZTPIntegratedTool._recall_order_sel
    create_recall_tab = m.ZTPIntegratedTool.create_recall_tab

    # 页面构造时只作为 command 引用，给 no-op 即可（本用例不触发点击）
    def _noop(*a, **k):
        return None
    _recall_apply_default_ip = _noop
    _recall_apply_batch = _noop
    _recall_extract_from_configs = _noop
    _recall_export_csv = _noop
    _recall_import_csv = _noop
    _recall_select_all = _noop
    _recall_run = _noop
    _recall_probe = _noop
    _recall_export = _noop
    _recall_export_leak_xlsx = _noop
    _recall_export_summary_xlsx = _noop
    _recall_rerun_failed = _noop
    _recall_recompare = _noop
    _recall_clear = _noop
    _recall_on_click = _noop
    _recall_on_double = _noop
    _recall_on_right_click = _noop

    def __init__(self, root, tmp):
        self.root = root
        self.tftp_root_dir = tmp
        self.content_area = tk.Frame(root)
        self.content_area.pack(fill=tk.BOTH, expand=True)
        # 设备表顺序就是"列表顺序"，故意用非字母序检验排序
        self.devices = {
            'SW-03': {'sn': 'SN3', 'model': 'S6520', 'config_file': 'SN3.cfg'},
            'SW-01': {'sn': 'SN1', 'model': 'S6520', 'config_file': 'SN1.cfg'},
            'SW-02': {'sn': 'SN2', 'model': 'S5560', 'config_file': ''},
        }
        self.recall_cred_status = {}


def _walk(w):
    yield w
    for c in w.winfo_children():
        for x in _walk(c):
            yield x


def main():
    root = tk.Tk()
    root.withdraw()
    tmp = tempfile.mkdtemp(prefix='recall_ui_')
    try:
        h = Host(root, tmp)
        try:
            m.ZTPIntegratedTool._apply_style(h)   # 注册 Primary/Danger 等自定义 style
        except Exception:
            pass
        h.create_recall_tab()
        root.update_idletasks()

        ok = True

        # 1) 并发数控件在位
        assert hasattr(h, 'recall_concurrency_var'), "缺少 recall_concurrency_var"
        assert h.recall_concurrency_var.get() == '10', h.recall_concurrency_var.get()
        entries = [w for w in _walk(h.content_area)
                   if isinstance(w, tk.Entry) and str(w.cget('textvariable')) == str(h.recall_concurrency_var)]
        assert len(entries) == 1, ("并发数输入框数量应为 1，实得 %s" % len(entries))
        print("[1/5] 并发数输入框在位，默认值 =", h.recall_concurrency_var.get())

        # 2) 页内其它关键控件都在
        for attr in ('recall_cmds_text', 'recall_batch_text', 'recall_tree',
                     'recall_run_btn', 'recall_report_text', 'recall_status_var'):
            assert getattr(h, attr, None) is not None, "缺少控件 %s" % attr
        rows = h.recall_tree.get_children()
        assert len(rows) == 3, ("设备树应有 3 行，实得 %s" % len(rows))
        print("[2/5] 关键控件齐全，设备树 %d 行" % len(rows))

        # 3) 设备树顺序 == 设备列表顺序（SW-03 在前，未按字母序）
        shown = [h.recall_tree.item(i, 'values')[1] for i in rows]
        assert shown == ['SW-03', 'SW-01', 'SW-02'], shown
        print("[3/5] 设备树保持列表顺序:", shown)

        # 4) 选中集合排序：set 乱序 -> 列表顺序（"按列表依次"的前提）
        sel = {'SW-02', 'SW-03', 'SW-01'}
        ordered = h._recall_order_sel(sel)
        assert ordered == ['SW-03', 'SW-01', 'SW-02'], ordered
        print("[4/5] 选中态按列表顺序归一:", ordered)

        # 5) 顶部说明讲清执行方式
        labels = [w for w in _walk(h.content_area) if isinstance(w, (tk.Label, ttk.Label))]
        desc = ' '.join(str(w.cget('text')) for w in labels)
        for kw in ('并发数=1', '依次串行', '按列表顺序重排'):
            assert kw in desc, ("顶部说明缺少「%s」" % kw)
        print("[5/5] 顶部说明已讲清执行方式")

        print("\nALL_SMOKE_RECALL_UI_OK")
    finally:
        try:
            root.destroy()
        except Exception:
            pass
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    main()
