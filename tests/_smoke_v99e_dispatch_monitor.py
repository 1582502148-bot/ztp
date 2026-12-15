# -*- coding: utf-8 -*-
"""v9.9e 冒烟：「下发监控」页签（上下分栏 + 设备下发状态看板）。

真实例化主程序（withdraw 窗口），验证：
1) 侧边栏 monitor 页改名为「下发监控」并落在「部署服务」组
2) 上下分栏结构：连接记录/日志挂在 PanedWindow 上栏，看板在下栏
3) 看板状态口径与「设备」页一致（同一 derive_device_status）
4) 增量刷新（行 id 稳定、不重建）+ 删除设备后行同步移除 + 摘要计数
5) 双击看板行跳「设备」页并选中
6) 3 秒定时器挂钩 + 源码静态检查
"""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tkinter as tk
from tkinter import ttk

import ztp_integrated_tool as zit

FAILS = []


def check(label, cond, detail=''):
    ok = bool(cond)
    print('%s %s%s' % ('PASS' if ok else 'FAIL', label, ('  | ' + str(detail)[:130]) if detail and not ok else ''))
    if not ok:
        FAILS.append(label)


def find_paned(widget, depth=6):
    """向上找 PanedWindow 祖先（tree -> LabelFrame -> top -> PanedWindow）。"""
    w = widget
    for _ in range(depth):
        w = getattr(w, 'master', None)
        if w is None:
            return None
        if isinstance(w, ttk.PanedWindow):
            return w
    return None


def main():
    root = tk.Tk()
    root.withdraw()
    app = zit.ZTPIntegratedTool(root)

    # ---------- ① 导航 ----------
    check('侧边栏页名改为「下发监控」', app._nav_titles.get('monitor') == '下发监控',
          app._nav_titles.get('monitor'))
    check('monitor 页仍在导航帧注册表', 'monitor' in app._nav_frames)

    # ---------- ② 分栏结构 ----------
    check('看板控件存在', hasattr(app, 'dispatch_tree'))
    check('看板摘要变量存在', hasattr(app, 'dispatch_summary_var'))
    check('连接记录仍在 PanedWindow（上栏）', isinstance(find_paned(app.connection_tree), ttk.PanedWindow))
    check('系统日志仍在 PanedWindow（上栏）', isinstance(find_paned(app.log_text), ttk.PanedWindow))
    check('看板在 PanedWindow（下栏）', isinstance(find_paned(app.dispatch_tree), ttk.PanedWindow))
    check('连接记录与看板不在同一容器（真分栏）',
          app.connection_tree.master.master is not app.dispatch_tree.master)

    # ---------- ③ 看板状态口径 ----------
    app.devices.clear()
    app.recall_ips.clear()
    app.devices['DEV-DONE'] = {'device_name': 'DEV-DONE', 'sn': 'SMOKE9E0001', 'config_file': 'SMOKE9E0001.cfg'}
    app.devices['DEV-UPG'] = {'device_name': 'DEV-UPG', 'sn': 'SMOKE9E0002', 'config_file': 'SMOKE9E0002.cfg'}
    app.devices['DEV-FAIL'] = {'device_name': 'DEV-FAIL', 'sn': 'SMOKE9E0003', 'config_file': 'SMOKE9E0003.cfg'}
    app.devices['DEV-WAIT'] = {'device_name': 'DEV-WAIT', 'sn': 'SMOKE9E0004', 'config_file': 'SMOKE9E0004.cfg'}
    app.recall_ips['DEV-DONE'] = '192.168.253.11'
    app.recall_ips['DEV-WAIT'] = '192.168.253.14'
    fake_index = {
        'SMOKE9E0001': {'cfg_done': True, 'ipe_done': False, 'failed': False,
                        'failed_ts': '', 'last_ts': '2026-09-10 20:30:00'},
        'SMOKE9E0002': {'cfg_done': True, 'ipe_done': True, 'failed': False,
                        'failed_ts': '', 'last_ts': '2026-09-10 20:31:00'},
        'SMOKE9E0003': {'cfg_done': False, 'ipe_done': False, 'failed': True,
                        'failed_ts': '2099-01-01 00:00:00', 'last_ts': '2026-09-10 20:32:00'},
    }
    app.refresh_dispatch_board(fake_index)
    got = {}
    for item in app.dispatch_tree.get_children():
        vals = app.dispatch_tree.item(item, 'values')
        got[vals[0]] = vals
    check('已拉取配置 状态正确', got.get('DEV-DONE', [''] * 6)[3] == '已拉取配置', got.get('DEV-DONE'))
    check('升级中 状态正确', got.get('DEV-UPG', [''] * 6)[3] == '升级中', got.get('DEV-UPG'))
    check('传输失败 状态正确（本会话失败）', got.get('DEV-FAIL', [''] * 6)[3] == '传输失败', got.get('DEV-FAIL'))
    check('待开局 状态正确', got.get('DEV-WAIT', [''] * 6)[3] == '待开局', got.get('DEV-WAIT'))
    check('管理IP 显示正确', got.get('DEV-DONE', [''] * 6)[2] == '192.168.253.11', got.get('DEV-DONE'))
    check('最近时间取自 last_ts', got.get('DEV-DONE', [''] * 6)[5] == '2026-09-10 20:30:00', got.get('DEV-DONE'))
    check('行数与设备数一致', len(got) == 4, len(got))

    s = app.dispatch_summary_var.get()
    check('摘要含各项计数', '已下发 0' in s and '升级中 1' in s and '已拉取 1' in s
          and '失败 1' in s and '待开局 1' in s, s)

    # ---------- ④ 增量刷新（不重建整表） ----------
    ids_before = {app.dispatch_tree.item(i, 'values')[0]: i for i in app.dispatch_tree.get_children()}
    app.refresh_dispatch_board(fake_index)
    ids_after = {app.dispatch_tree.item(i, 'values')[0]: i for i in app.dispatch_tree.get_children()}
    check('二次刷新行 id 不变（增量更新，不闪表）', ids_before == ids_after, (ids_before, ids_after))

    # 设备删除 -> 看板行同步移除
    del app.devices['DEV-WAIT']
    app.refresh_dispatch_board(fake_index)
    names = [app.dispatch_tree.item(i, 'values')[0] for i in app.dispatch_tree.get_children()]
    check('删除设备后看板行同步移除', 'DEV-WAIT' not in names and len(names) == 3, names)
    check('被删行从缓存移除', 'DEV-WAIT' not in app._dispatch_rows, list(app._dispatch_rows))

    # ---------- ⑤ 双击跳转设备页 ----------
    app.update_device_list()
    target_item = app._dispatch_rows.get('DEV-UPG')
    app.dispatch_tree.selection_set(target_item)
    app._on_dispatch_row_double_click()
    root.update()
    check('双击后切到「设备」页', app._current_nav == 'device', app._current_nav)
    sel = app.device_tree.selection()
    sel_name = app.device_tree.item(sel[0], 'values')[1] if sel else None
    check('双击后选中同名设备', sel_name == 'DEV-UPG', sel_name)

    # ---------- ⑥ 定时器挂钩 + 静态检查 ----------
    src = io.open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'ztp_integrated_tool.py'),
                  encoding='utf-8', newline='').read()
    check('3 秒刷新挂钩看板', 'self.refresh_dispatch_board(index)' in src)
    check('无裸 LF（纯 CRLF）', src.count('\n') == src.count('\r\n'))
    check('旧父容器引用已清除', 'monitor_frame, text="设备连接记录"' not in src
          and 'monitor_frame, text="系统日志"' not in src)
    check('侧边栏分组已调整', "('monitor', '下发监控', ICONS_MDL2['monitor'])" in src)
    # v2 起传输索引实现抽到 device_assets.py（主程序只剩委托），断言改指实现模块
    assets_src = io.open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                      'device_assets.py'), encoding='utf-8', newline='').read()
    check('索引新增 last_ts', "'failed_ts': '', 'last_ts': ''" in assets_src)

    root.destroy()

    print()
    if FAILS:
        print('FAIL %d 项: %s' % (len(FAILS), FAILS))
        sys.exit(1)
    print('ALL PASS v9.9e 下发监控冒烟')


if __name__ == '__main__':
    main()
