# -*- coding: utf-8 -*-
"""临时冒烟：验证 _recall_done 汇总能区分"截断"设备（无需 Tk GUI）。"""
import ztp_integrated_tool as M

class FakeWidget:
    def __init__(self): self.texts = []
    def configure(self, *a, **k): pass
    def delete(self, *a, **k): pass
    def insert(self, *a, **k): self.texts.append(a[-1])
    def see(self, *a, **k): pass

class FakeVar:
    def __init__(self): self.val = ''
    def set(self, v): self.val = v
    def get(self): return self.val

class FakeSelf:
    def __init__(self, outcomes):
        self._recall_outcomes = outcomes
        self._recall_running = True
        self.recall_report_text = FakeWidget()
        self.recall_run_btn = FakeWidget()
        self.recall_status_var = FakeVar()
        # 委托真实实现（收尾重排报告正文时会用到）
        self._recall_result_text = lambda name, res: M.ZTPIntegratedTool._recall_result_text(self, name, res)

# 5 台：1 完成 / 1 完成但截断 / 1 失败 / 1 跳过(无IP) / 1 身份不符(带漏刷假差异)
outcomes = [
    ('A', {'error': None, 'truncated': False, 'compare': {'identity_ok': True, 'missing': ['x']}}),
    ('B', {'error': None, 'truncated': True}),
    ('C', {'error': 'SSH 连接失败: timeout'}),
    ('D', {'error': '未配置管理IP'}),
    ('E', {'error': None, 'compare': {'identity_ok': False, 'missing': ['vlan 99'], 'running_sysname': 'SW-OTHER'}}),
]
fs = FakeSelf(outcomes)
M.ZTPIntegratedTool._recall_done(fs, 5)

summary = '\n'.join(fs.recall_report_text.texts)
status = fs.recall_status_var.val
print("SUMMARY:\n", summary)
print("STATUS:", status)
assert '完成 3 / 失败 1 / 跳过 1' in summary, summary
assert '⚠ 其中 1 台回采可能不完整' in summary, summary
assert '⚠1台可能不完整' in status, status
# 身份不符设备 E 不得出现在「漏刷设备」下，必须单列在「身份不符」
assert '身份不符（比对不可信' in summary, summary
assert 'E：漏' not in summary, summary
assert 'E→实际连到SW-OTHER' in summary, summary
# 身份相符的 A 漏 1 条应正常出现在漏刷设备
assert 'A：漏 1 条' in summary, summary
print("汇总截断识别 + 身份不符分流自检 OK")
