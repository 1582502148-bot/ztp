# -*- coding: utf-8 -*-
"""无 Tk 冒烟：验证回采「执行方式」增强
  1) _recall_order_sel 把 set 选中态按设备列表顺序排序（set 顺序随机的坑）
  2) 并发度=1 -> 严格按列表依次串行（并发峰值恒为 1，执行顺序 == 列表顺序）
     并发度=N -> 并发峰值不超过 N（且 N>=台数时全并发）
  3) _recall_done 把乱序结果按列表顺序重排（报告正文 / 失败名单 / 漏刷名单 / outcomes）
  4) 并发度读写的 clamp 与持久化（recall_config.json）
"""
import os
import sys
import json
import time
import shutil
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ztp_integrated_tool as M

tk = M.tk


# ---------------- 最小替身 ----------------
class FakeVar:
    def __init__(self, v=""):
        self.v = v

    def get(self):
        return self.v

    def set(self, s):
        self.v = s


class FakeText:
    """模拟 ScrolledText：只关心 delete('1.0', END) 与 insert 的拼接结果"""

    def __init__(self):
        self.buf = ""

    def configure(self, **kw):
        pass

    def delete(self, a, b=None):
        if a == '1.0' and (b in (tk.END, 'end') or b is None):
            self.buf = ""
        else:
            self.buf = ""   # 兼容旧式 '1.0 lineend+1c'

    def insert(self, pos, text):
        self.buf += text

    def see(self, pos):
        pass


class FakeBtn:
    def configure(self, **kw):
        pass


class FakeRoot:
    def after(self, delay, fn, *args):
        fn(*args)      # 同步执行，省去事件循环


class FakeSelf:
    """回采 worker / done 所需的最小宿主"""

    def __init__(self, names, ips=None, outcomes=None):
        self.devices = {n: {'sn': 'SN_' + n} for n in names}   # dict 保持插入顺序 = 列表顺序
        self.recall_ips = ips if ips is not None else {n: '10.0.0.' + str(i + 1) for i, n in enumerate(names)}
        self.recall_creds = {}
        self._recall_outcomes = outcomes if outcomes is not None else []
        self.recall_report_text = FakeText()
        self.recall_run_btn = FakeBtn()
        self.recall_status_var = FakeVar()
        self.root = FakeRoot()
        # 观测并发
        self.exec_order = []
        self.peak = 0
        self._cur = 0
        self._lock = threading.Lock()
        self.append_order = []
        self._recall_running = False

    # 委托真实方法
    def _recall_order_sel(self, sel):
        return M.ZTPIntegratedTool._recall_order_sel(self, sel)

    def _recall_result_text(self, name, res):
        return M.ZTPIntegratedTool._recall_result_text(self, name, res)

    def _recall_append_result(self, name, res):
        self.append_order.append(name)
        self._recall_outcomes.append((name, res))

    def _recall_update_status(self, *a):
        pass

    def _recall_set_status(self, *a):
        pass

    def _recall_done(self, total):
        M.ZTPIntegratedTool._recall_done(self, total)

    def _recall_worker(self, *a):
        pass                 # clamp 用例只关心传给它的并发度参数

    def _recall_resolve_config(self, dev):
        return None          # 无下发配置 -> cmp=None，走"仅采集"分支

    def _recall_save_outputs(self, *a):
        return ''


# ---------------- 1. 顺序兜底 ----------------
def test_order_sel():
    fs = FakeSelf(['SW-A', 'SW-B', 'SW-C', 'SW-D'])
    # set 迭代顺序不确定（这里故意构造乱序输入）
    got = fs._recall_order_sel(['SW-D', 'SW-B', 'SW-A'])
    assert got == ['SW-A', 'SW-B', 'SW-D'], got
    # 全部选中 -> 与设备列表完全一致
    assert fs._recall_order_sel(set(fs.devices.keys())) == ['SW-A', 'SW-B', 'SW-C', 'SW-D']
    # 不在设备表里的名字：保持相对顺序排末尾
    got2 = fs._recall_order_sel(['ZZ-9', 'SW-C', 'AA-1'])
    assert got2 == ['SW-C', 'ZZ-9', 'AA-1'], got2
    # 重复运行顺序稳定（set -> 依然得到同一结果）
    s = set(['SW-C', 'SW-A'])
    assert fs._recall_order_sel(s) == fs._recall_order_sel(s) == ['SW-A', 'SW-C']
    print("order_sel OK ->", got, got2)


# ---------------- 2. 并发度 ----------------
def _run_worker(names, concurrency):
    """用假 ssh 跑一遍 _recall_worker，返回 (执行顺序, 并发峰值)"""
    fs = FakeSelf(names)
    real = M.ztp_recall.ssh_recall_commands

    def fake_ssh(host, username, password, commands, port=22, read_timeout=8, total_timeout=120):
        with fs._lock:
            fs._cur += 1
            fs.peak = max(fs.peak, fs._cur)
            fs.exec_order.append(host)
        time.sleep(0.05)
        with fs._lock:
            fs._cur -= 1
        return ({'display current-configuration': 'sysname SW\nvlan 10\n'},
                'raw-output', None, False)

    M.ztp_recall.ssh_recall_commands = fake_ssh
    try:
        M.ZTPIntegratedTool._recall_worker(fs, list(names), ['display current-configuration'],
                                           'u', 'p', 22, 120, 8, concurrency)
    finally:
        M.ztp_recall.ssh_recall_commands = real
    return fs


def test_concurrency_1_serial():
    names = ['SW-A', 'SW-B', 'SW-C', 'SW-D', 'SW-E']
    fs = _run_worker(names, 1)
    assert fs.peak == 1, ('并发度=1 时必须严格串行，实测峰值 %s' % fs.peak)
    # exec_order 记的是 host(IP)，按设备列表顺序换算后应完全一致
    want_ips = [fs.recall_ips[n] for n in names]
    assert fs.exec_order == want_ips, ('串行时必须按列表顺序，实测 %s' % fs.exec_order)
    assert fs.append_order == names, fs.append_order
    print("concurrency=1 OK -> 串行且按列表顺序:", fs.exec_order)


def test_concurrency_n():
    names = ['SW-%02d' % i for i in range(1, 9)]     # 8 台
    fs = _run_worker(names, 3)
    assert fs.peak <= 3, ('并发度=3，实测峰值 %s' % fs.peak)
    assert fs.peak == 3, ('并发度=3 应跑满 3，实测峰值 %s' % fs.peak)
    # 并发时实时追加顺序不保证，但集合一致
    assert sorted(fs.append_order) == sorted(names)
    print("concurrency=3 OK -> 8 台并发峰值", fs.peak)

    fs2 = _run_worker(names[:5], 10)                  # 并发度 > 台数
    assert fs2.peak == 5, ('并发度10>台数5 应全并发，实测 %s' % fs2.peak)
    print("concurrency=10>5 OK -> 峰值", fs2.peak)


def test_concurrency_clamp():
    """_recall_run 里对非法并发度做 clamp：0/负/非数字 -> 1，超 50 -> 50"""
    started = {}

    class FakeThread:
        def start(self):
            pass

    def fake_thread(target=None, args=(), daemon=None):
        started['args'] = args
        return FakeThread()

    real_thread = M.threading.Thread
    M.threading.Thread = fake_thread
    try:
        # 数字越界走 clamp；非数字/空 走默认 10（与超时参数的处理风格一致）
        for raw, expect in [('0', 1), ('-3', 1), ('999', 50), ('7', 7), ('abc', 10), ('', 10)]:
            fs = FakeSelf(['SW-A'])
            fs.recall_selected = {'SW-A'}
            fs.recall_cmds_text = type('T', (), {'get': lambda s, a, b: 'display cur'})()
            fs.recall_user_var = FakeVar('u')
            fs.recall_pass_var = FakeVar('p')
            fs.recall_port_var = FakeVar('22')
            fs.recall_total_timeout_var = FakeVar('120')
            fs.recall_read_timeout_var = FakeVar('8')
            fs.recall_concurrency_var = FakeVar(raw)
            fs._recall_save_config = lambda: None
            fs._recall_build_tree = lambda: None
            M.ZTPIntegratedTool._recall_run(fs)
            got = started['args'][-1]
            assert got == expect, ('并发度 %r 应 clamp 为 %s，实得 %s' % (raw, expect, got))
        print("concurrency clamp OK -> 0/-3->1, 999->50, 7->7, abc/空->10(默认)")
    finally:
        M.threading.Thread = real_thread


# ---------------- 3. 收尾按列表顺序重排 ----------------
def test_done_reorder():
    names = ['SW-A', 'SW-B', 'SW-C', 'SW-D']
    # 模拟并发完成顺序（乱序）
    outcomes = [
        ('SW-C', {'error': '连接超时', 'cfg_note': 'SN_SW-C.cfg'}),
        ('SW-A', {'error': None, 'cfg_note': 'SN_SW-A.cfg',
                  'compare': {'identity_ok': True, 'matched_count': 5, 'issued_count': 6,
                              'missing': ['vlan 20'], 'extra_real': [], 'extra_interference': []},
                  'config_text': 'sysname SW-A\n'}),
        ('SW-D', {'error': None, 'cfg_note': 'SN_SW-D.cfg',
                  'compare': {'identity_ok': True, 'matched_count': 6, 'issued_count': 6,
                              'missing': [], 'extra_real': [], 'extra_interference': []},
                  'config_text': 'sysname SW-D\n'}),
        ('SW-B', {'error': '未配置管理IP', 'cfg_note': ''}),
    ]
    fs = FakeSelf(names, outcomes=list(outcomes))
    fs._recall_last_sel = list(names)
    fs._recall_done(len(names))

    order = [n for n, _ in fs._recall_outcomes]
    assert order == names, ('outcomes 应按列表顺序重排，实得 %s' % order)

    body = fs.recall_report_text.buf
    pos = [body.index('【%s】' % n) for n in names]
    assert pos == sorted(pos), ('报告正文应按列表顺序，实际位置 %s' % pos)
    assert body.startswith('=== 汇总'), body[:40]
    # 失败名单也按列表顺序（SW-C 失败、SW-B 跳过）
    assert '失败设备：SW-C' in body, [l for l in body.split('\n') if '失败设备' in l]
    assert '漏刷设备' in body and 'SW-A' in body
    # 跳过不计入失败
    assert '完成 2 / 失败 1 / 跳过 1' in body, [l for l in body.split('\n') if l.startswith('=== 汇总')]
    print("done_reorder OK ->", order)


def test_done_reorder_without_last_sel():
    """未设置 _recall_last_sel（如离线复比路径异常）时不应崩，按 outcomes 原序兜底"""
    fs = FakeSelf(['SW-A', 'SW-B'], outcomes=[
        ('SW-B', {'error': None, 'compare': None, 'config_text': ''}),
        ('SW-A', {'error': None, 'compare': None, 'config_text': ''}),
    ])
    fs._recall_done(2)
    assert [n for n, _ in fs._recall_outcomes] == ['SW-B', 'SW-A']
    print("done fallback OK")


# ---------------- 4. 并发度持久化 ----------------
def test_persist_concurrency():
    tmp = tempfile.mkdtemp(prefix='recall_conc_')
    try:
        fs = FakeSelf(['SW-A'])
        fs.tftp_root_dir = tmp
        fs.recall_ips = {'SW-A': '10.0.0.1'}
        fs.recall_cmds = ['display current-configuration']
        fs.recall_creds = {}
        fs.recall_total_timeout_var = FakeVar('120')
        fs.recall_read_timeout_var = FakeVar('8')
        fs.recall_concurrency_var = FakeVar('4')
        M.ZTPIntegratedTool._recall_save_config(fs)
        with open(os.path.join(tmp, 'recall_config.json'), encoding='utf-8') as f:
            d = json.load(f)
        assert d['concurrency'] == 4, d
        assert d['ips'] == {'SW-A': '10.0.0.1'}
        assert d['creds'] == {}

        # 非法值落盘时被 clamp
        fs.recall_concurrency_var = FakeVar('999')
        M.ZTPIntegratedTool._recall_save_config(fs)
        with open(os.path.join(tmp, 'recall_config.json'), encoding='utf-8') as f:
            assert json.load(f)['concurrency'] == 50

        # 读回
        ips, cmds, tt, rt, creds, cc = M.ZTPIntegratedTool._recall_load_config(fs)
        assert cc == 50, cc
        assert ips == {'SW-A': '10.0.0.1'} and tt == 120 and rt == 8

        # 缺省文件 -> 默认 10
        fs2 = FakeSelf(['SW-A'])
        fs2.tftp_root_dir = os.path.join(tmp, 'nope')
        assert M.ZTPIntegratedTool._recall_load_config(fs2) == ({}, [], 120, 8, {}, 10)
        print("persist concurrency OK -> 4 / clamp 999->50 / 缺省 10")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    test_order_sel()
    test_concurrency_1_serial()
    test_concurrency_n()
    test_concurrency_clamp()
    test_done_reorder()
    test_done_reorder_without_last_sel()
    test_persist_concurrency()
    print("\nALL_SMOKE_RECALL_ORDER_OK")
