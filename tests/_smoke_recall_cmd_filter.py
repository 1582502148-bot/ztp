# -*- coding: utf-8 -*-
"""v9.2 加载过滤冒烟：recall_config.json 含 scr dis 时，GUI 加载后应被自动过滤并提示。"""
import os
import sys
import json
import shutil
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tkinter as tk

import ztp_integrated_tool as zit

# 准备临时目录作为 tftp_root，模拟用户 recall_config.json 含 scr dis。
# v9.8 修正：不再依赖 dist/recall_config.json —— 用户只要保存过一次配置，
# scr dis 就已被永久清掉（这正是 v9.2 想要的效果），用例前提会自我失效。
# 这里自己造一份「老版本配置」数据，保证用例任何时候都成立。
tmpdir = tempfile.mkdtemp(prefix='ztp_v92_')
src_cfg = os.path.join(tmpdir, 'recall_config.json')
with open(src_cfg, 'w', encoding='utf-8') as f:
    json.dump({'commands': ['scr dis', 'dis cur', 'dis version', 'dis dev man', 'dis ll ne l'],
               'ips': {}, 'creds': {}, 'concurrency': 10}, f, ensure_ascii=False)

root = tk.Tk()
root.withdraw()
app = zit.ZTPIntegratedTool(root)

# 强制覆盖 tftp_root_dir 指向 tmpdir，让 _recall_load_config 找到它
app.tftp_root_dir = tmpdir

ips, cmds, tt, rt, creds, cc = app._recall_load_config()
print('[1] 加载命令:', cmds)
assert 'scr dis' not in cmds, 'scr dis 应被自动过滤'
assert 'dis cur' in cmds, 'dis cur 必须保留'
assert getattr(app, '_recall_cmd_filtered', False), '过滤标记应被设置'
print('[2] 过滤标记已置位: {}'.format(app._recall_cmd_filtered))

# 模拟 GUI 加载（create_recall_tab 里的命令框填充逻辑：直接复刻，不重复挂页）
app.recall_cmds_text = tk.Text(root)
app.recall_cmds_text.insert(tk.END, '\n'.join(app.recall_cmds))
if getattr(app, '_recall_cmd_filtered', False):
    app.recall_cmds_text.insert('1.0', '【已自动过滤废弃命令: scr dis】\n')
print('[3] GUI 命令框内容:')
text_widget = app.recall_cmds_text.get('1.0', tk.END)
print(text_widget)
# 验证 1：实际命令列表里已无 scr dis
assert 'scr dis' not in cmds, 'scr dis 应被过滤'
# 验证 2：GUI 文本框里命令行不含 scr dis（除提示行外）
lines = [l for l in text_widget.split('\n') if l and not l.startswith('【')]
assert 'scr dis' not in lines, 'GUI 命令行不应含 scr dis'
# 验证 3：顶部有废弃提示
assert '已自动过滤废弃命令' in text_widget

shutil.rmtree(tmpdir)
print('过滤冒烟全部通过 (v9.2)')