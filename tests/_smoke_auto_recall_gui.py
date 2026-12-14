# -*- coding: utf-8 -*-
"""自动回采 GUI 级冒烟：真实实例化主程序，验证 回采页UI + TFTP事件入队 + 引擎计数 + UI刷新。"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tkinter as tk

import ztp_integrated_tool as zit

root = tk.Tk()
root.withdraw()
app = zit.ZTPIntegratedTool(root)
print('[1] 主程序实例化 OK（回采页已由 __init__ 创建）')

assert hasattr(app, 'auto_recall_log_text'), '自动回采日志区缺失'
assert hasattr(app, 'auto_recall_start_btn'), '启动按钮缺失'
assert hasattr(app, 'auto_concurrency_var'), '并发参数缺失'
print('[2] 回采页 + 自动回采 UI 区就位')

# 塞一台测试设备 + 管理IP（用不可路由地址，避免真实网络干扰）
app.devices['SW-TEST'] = {'device_name': 'SW-TEST', 'sn': 'S210235TEST',
                          'model': 'S5130', 'config_file': 'S210235TEST.cfg'}
app.recall_ips['SW-TEST'] = '192.0.2.1'

eng = app._auto_recall_ensure_engine()
assert eng is not None, '引擎创建失败'
print('[3] 引擎懒创建 OK')

eng.start(concurrency=4, probe_total_timeout=20, user='admin', pwd='x',
          port=22, cmds=list(app.recall_cmds))
assert eng.is_running(), '引擎未运行'
print('[4] 引擎启动 OK')

# 模拟 TFTP 配置下载完成事件
app.on_tftp_config_downloaded('configuration/S210235TEST.cfg')
counts = eng.counts()
print('[5] 事件后计数:', counts)
assert counts['probing'] >= 1 or 'S210235TEST' in eng.failed, counts

root.update()
time.sleep(1.2)
root.update()
print('[6] UI 刷新 OK，状态标签:', app.auto_recall_status_var.get())
assert app.auto_recall_status_var.get().startswith('探测 '), app.auto_recall_status_var.get()

# 幂等：重复事件不重复入队
app.on_tftp_config_downloaded('configuration/S210235TEST.cfg')
assert eng.counts()['probing'] == counts['probing'], '重复事件不应重复入队'
print('[7] 幂等 OK（重复事件不重复入队）')

# 删除联动清理
n = eng.purge_sns(['S210235TEST'])
print('[8] purge_sns 清理:', n)
eng.stop()
root.update()
print('[9] 停止 OK')

root.destroy()
print('GUI 冒烟全部通过 (auto_recall)')
