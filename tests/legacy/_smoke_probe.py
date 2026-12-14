# -*- coding: utf-8 -*-
"""回采探活（端口22 TCP 连通性）无 Tk 冒烟测试。"""
import os, sys, types, socket, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ztp_integrated_tool as M


class FakeStatus:
    def __init__(self):
        self.v = ""
    def set(self, s):
        self.v = s
    def get(self):
        return self.v


class FakeTree:
    def __init__(self):
        self.rows = {}      # iid -> [values, tags]
        self._seq = 0
        self.tags_cfg = {}
    def tag_configure(self, tag, **kw):
        self.tags_cfg[tag] = kw
    def delete(self, *children):
        for c in children:
            self.rows.pop(c, None)
    def insert(self, parent, index, values=None, tags=()):
        iid = "row%d" % self._seq
        self._seq += 1
        self.rows[iid] = [list(values), list(tags)]
        return iid
    def get_children(self, item=None):
        return list(self.rows.keys())
    def item(self, iid, option=None, values=None, tags=None):
        if option == 'values' and values is None and tags is None:
            return self.rows[iid][0]
        if values is not None or tags is not None:
            if values is not None:
                self.rows[iid][0] = list(values)
            if tags is not None:
                self.rows[iid][1] = list(tags)
            return
        return self.rows[iid][0]


def make_fake():
    fs = types.SimpleNamespace()
    fs.recall_ips = {'A': '127.0.0.1', 'B': '10.0.0.1', 'C': ''}
    fs.recall_cred_status = {}
    fs.recall_liveness = {}
    fs.recall_selected = set()
    fs.recall_status_var = FakeStatus()
    fs.recall_tree = FakeTree()
    fs.recall_tree_iids = {}
    # 预插入行，模拟 _recall_build_tree 已建好树（iid 与 name 对应）
    for name in ('A', 'B', 'C'):
        iid = fs.recall_tree.insert('', 'end',
                                    values=('☑', name, 'SN' + name, 'MSR', 'c.cfg',
                                            fs.recall_ips.get(name, ''), '待回采'),
                                    tags=())
        fs.recall_tree_iids[name] = iid
    # root.after 同步调用（headless）
    fs.root = types.SimpleNamespace()
    fs.root.after = lambda _ms, fn, *a, **k: fn()
    return fs


# 模拟 socket：127.0.0.1 可达，其余不可达
class FakeSock:
    def close(self):
        pass

def fake_create_connection(addr, timeout=None):
    ip, _port = addr
    if ip == '127.0.0.1':
        return FakeSock()
    raise OSError("Network is unreachable")


def test_probe_worker():
    fs = make_fake()
    orig = socket.create_connection
    socket.create_connection = fake_create_connection
    try:
        M.ZTPIntegratedTool._recall_probe_worker(fs, ['A', 'B', 'C'], 22)
    finally:
        socket.create_connection = orig
    assert fs.recall_liveness['A'][0] == 'ok', fs.recall_liveness['A']
    assert fs.recall_liveness['B'][0] == 'fail', fs.recall_liveness['B']
    assert fs.recall_liveness['C'][0] == 'noip', fs.recall_liveness['C']
    # tree 单元格刷新
    ia, ib, ic = fs.recall_tree_iids['A'], fs.recall_tree_iids['B'], fs.recall_tree_iids['C']
    assert fs.recall_tree.rows[ia][0][6] == '可达', fs.recall_tree.rows[ia][0]
    assert fs.recall_tree.rows[ib][0][6] == '⚠端口22不可达', fs.recall_tree.rows[ib][0]
    assert fs.recall_tree.rows[ic][0][6] == '未配置IP', fs.recall_tree.rows[ic][0]
    # unreachable 行带红底标签
    assert 'cred_unreachable' in fs.recall_tree.rows[ib][1], fs.recall_tree.rows[ib][1]
    assert fs.recall_status_var.get() == "探活完成：可达 1 / 不可达 1 / 未配IP 1", fs.recall_status_var.get()
    print("probe_worker OK:", fs.recall_status_var.get())


def test_build_tree_integration():
    fs = types.SimpleNamespace()
    fs.devices = {
        'A': {'sn': 'SNA', 'model': 'MSR', 'config_file': 'a.cfg'},
        'B': {'sn': 'SNB', 'model': 'MSR', 'config_file': 'b.cfg'},
        'C': {'sn': 'SNC', 'model': 'MSR', 'config_file': 'c.cfg'},
    }
    fs.recall_ips = {'A': '127.0.0.1', 'B': '10.0.0.1', 'C': ''}
    fs.recall_cred_status = {}
    fs.recall_liveness = {'A': ('ok', '可达'), 'B': ('fail', '端口22不可达'), 'C': ('noip', '未配置IP')}
    fs.recall_tree = FakeTree()
    fs.recall_tree_iids = {}
    fs.recall_selected = set()
    M.ZTPIntegratedTool._recall_build_tree(fs)
    # 找到 B 行
    b_iid = None
    for iid, (vals, tags) in fs.recall_tree.rows.items():
        if vals[1] == 'B':
            b_iid = iid
    assert b_iid is not None
    vals, tags = fs.recall_tree.rows[b_iid]
    assert vals[6] == '⚠端口22不可达', vals
    assert 'cred_unreachable' in tags, tags
    # A 可达且原状态待回采 -> 可达
    a_iid = [i for i, (v, t) in fs.recall_tree.rows.items() if v[1] == 'A'][0]
    assert fs.recall_tree.rows[a_iid][0][6] == '可达', fs.recall_tree.rows[a_iid][0]
    # C 未配IP
    c_iid = [i for i, (v, t) in fs.recall_tree.rows.items() if v[1] == 'C'][0]
    assert fs.recall_tree.rows[c_iid][0][6] == '未配置IP', fs.recall_tree.rows[c_iid][0]
    print("build_tree liveness integration OK")


if __name__ == '__main__':
    test_probe_worker()
    test_build_tree_integration()
    print("ALL_SMOKE_PROBE_OK")
