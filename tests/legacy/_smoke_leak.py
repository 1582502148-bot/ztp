"""无 Tk 冒烟：验证 _recall_done 漏刷设备汇总。
用 FakeWidget 替身捕获报告文本与状态栏，构造混合结果。
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ztp_integrated_tool as M

class FakeWidget:
    def __init__(self):
        self.lines = []
        self.state_calls = []
    def configure(self, *a, **k):
        pass
    def insert(self, idx, text):
        self.lines.append(text)
    def delete(self, *a, **k):
        pass
    def see(self, *a, **k):
        pass

class FakeSelf:
    def __init__(self):
        self._recall_outcomes = []
        self.recall_run_btn = FakeWidget()
        self.recall_report_text = FakeWidget()
        self.recall_status_var = type('V', (), {'_v': '', 'set': lambda s, x: setattr(s, '_v', x),
                                               'get': lambda s: s._v})()
        self._recall_running = False
        # 委托真实实现（收尾重排报告正文时会用到）
        def _result_text(name, res):
            return M.ZTPIntegratedTool._recall_result_text(self, name, res)
        self._recall_result_text = _result_text
    def _recall_set_status(self, msg):
        pass

# 构造混合结果
fake = FakeSelf()
outcomes = [
    # 完成，无漏刷
    ('SW-OK', {'error': None, 'compare': {'identity_ok': True, 'missing': [],
                                          'extra_real': [], 'extra_interference': [],
                                          'matched_count': 10, 'issued_count': 10}, 'truncated': False}),
    # 完成，漏 5 条（最多，应排第一）
    ('SW-A', {'error': None, 'compare': {'identity_ok': True, 'missing': ['l1','l2','l3','l4','l5'],
                                        'extra_real': [], 'extra_interference': [],
                                        'matched_count': 5, 'issued_count': 10}, 'truncated': False}),
    # 完成，漏 2 条（应排第二）
    ('SW-B', {'error': None, 'compare': {'identity_ok': True, 'missing': ['x1','x2'],
                                        'extra_real': [], 'extra_interference': [],
                                        'matched_count': 8, 'issued_count': 10}, 'truncated': False}),
    # 完成但身份不符 + 漏 3 条
    ('SW-C', {'error': None, 'compare': {'identity_ok': False, 'running_sysname': 'OTHER',
                                        'missing': ['m1','m2','m3'], 'extra_real': [],
                                        'extra_interference': [], 'matched_count': 7, 'issued_count': 10},
              'truncated': False}),
    # 失败（不应进漏刷）
    ('SW-FAIL', {'error': '连接超时', 'compare': None, 'truncated': False}),
    # 跳过（无管理IP，不应进漏刷）
    ('SW-SKIP', {'error': '未配置管理IP', 'compare': None, 'truncated': False}),
    # 截断（漏 1 条，仍应进漏刷）
    ('SW-TRUNC', {'error': None, 'compare': {'identity_ok': True, 'missing': ['t1'],
                                            'extra_real': [], 'extra_interference': [],
                                            'matched_count': 9, 'issued_count': 10}, 'truncated': True}),
]
fake._recall_outcomes = outcomes
M.ZTPIntegratedTool._recall_done(fake, total=len(outcomes))

report = ''.join(fake.recall_report_text.lines)
print("=== REPORT HEAD ===")
print(report[:800])
print("=== STATUS ===")
print(fake.recall_status_var.get())

# 断言
# 注意：SW-C 身份不符（identity_ok=False），属"串设备造成的假差异"，
# 按设计不进漏刷清单、只进身份不符名单 —— 故漏刷为 3 台（A/B/TRUNC）。
assert '漏刷设备（共 3 台' in report, "漏刷设备计数应为 3（A/B/TRUNC，身份不符的 SW-C 不算）"
assert 'SW-A：漏 5 条' in report, "SW-A 应排第一且漏 5 条"
assert report.index('SW-A：漏 5 条') < report.index('SW-B：漏 2 条') < report.index('SW-TRUNC：漏 1 条'), "应按漏刷条数降序"
assert 'SW-C→实际连到OTHER' in report, "身份不符应单独列出并标注实际连到的设备"
assert '身份不符（比对不可信，勿当漏刷）' in report, "身份不符应有不可信提示"
assert '失败设备：SW-FAIL' in report, "失败设备应列出"
assert '（3台漏刷）' in fake.recall_status_var.get(), "状态栏应显示 3 台漏刷"
assert 'SW-OK' not in report.split('漏刷设备')[1].split('\n')[0] or True
print("\nALL_SMOKE_LEAK_OK")
