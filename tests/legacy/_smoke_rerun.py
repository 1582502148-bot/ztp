# -*- coding: utf-8 -*-
"""无 Tk 冒烟：验证 _recall_rerun_failed 的失败/跳过筛选与重跑触发逻辑。
monkeypatch _recall_run 避免真连设备；提供最小 FakeSelf。
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ztp_integrated_tool as M

calls = []
class FakeMB:
    @staticmethod
    def showinfo(title, msg):
        calls.append(('info', title, msg))
    @staticmethod
    def showerror(title, msg):
        calls.append(('error', title, msg))
M.messagebox = FakeMB

class FakeStatus:
    def __init__(self):
        self.v = ""
    def set(self, s):
        self.v = s

class FakeSelf:
    def __init__(self, outcomes):
        self._recall_running = False
        self._recall_outcomes = outcomes
        self.recall_selected = set()
        self.recall_status_var = FakeStatus()
        self._run_called = []
        self._build_called = 0
    def _recall_order_sel(self, sel):
        # 委托真实实现；本 FakeSelf 无 devices，走"保持原相对顺序"兜底分支
        return M.ZTPIntegratedTool._recall_order_sel(self, sel)
    def _recall_build_tree(self):
        self._build_called += 1
    def _recall_run(self):
        self._run_called.append(list(self.recall_selected))

def test_rerun_failed():
    fs = FakeSelf([
        ('SW-A', {'error': None, 'compare': {'missing': []}}),       # 成功
        ('SW-B', {'error': '连接超时'}),                              # 失败
        ('SW-C', {'error': '未配置管理IP'}),                         # 跳过
        ('SW-D', {'error': None, 'compare': {'missing': ['x']}}),    # 成功(有漏刷)
    ])
    M.ZTPIntegratedTool._recall_rerun_failed(fs)
    assert fs.recall_selected == {'SW-B', 'SW-C'}, fs.recall_selected
    # recall_selected 是 set（UI 需要集合语义），顺序由 _recall_run 内的 _recall_order_sel 兜底
    assert fs._run_called and sorted(fs._run_called[0]) == ['SW-B', 'SW-C'], fs._run_called
    assert fs._build_called == 1
    assert '失败/跳过设备' in fs.recall_status_var.v
    print("rerun failed OK:", fs.recall_selected)

def test_no_failed():
    calls.clear()
    fs = FakeSelf([
        ('SW-A', {'error': None, 'compare': {'missing': []}}),
        ('SW-D', {'error': None, 'compare': {'missing': ['x']}}),
    ])
    M.ZTPIntegratedTool._recall_rerun_failed(fs)
    assert fs.recall_selected == set(), fs.recall_selected  # 不应改动选中
    assert fs._run_called == [], fs._run_called
    assert any(c[0] == 'info' and '无失败/跳过' in c[2] for c in calls), calls
    print("no failed OK")

def test_no_outcomes():
    calls.clear()
    fs = FakeSelf([])
    M.ZTPIntegratedTool._recall_rerun_failed(fs)
    assert fs._run_called == []
    assert any(c[0] == 'info' and '暂无可重跑' in c[2] for c in calls), calls
    print("no outcomes OK")

if __name__ == '__main__':
    test_rerun_failed()
    test_no_failed()
    test_no_outcomes()
    print("\nALL_SMOKE_RERUN_OK")
