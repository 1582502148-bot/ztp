# -*- coding: utf-8 -*-
"""命名空间自动降级（_rpc_with_ns_fallback）mock 冒烟测试。

不连真机：用 FakeDevice 模拟 H3C 设备对 get-config 的多种写法：
  - 模块专用写法（xmlns="...config:1.0-<Module>"）-> 回 rpc-error（tag 可配）
  - 共用写法（<top xmlns="...config:1.0">）：
      * 带叶子选择（如 <Name/>）    -> 回 unknown-element（2026-09-01 真机行为：
                                       Ifmgr/Interfaces/Interface 都认，只拒 Name 列）
      * 空容器骨架（<Ifmgr/>）      -> 按 accept_skeleton 配置决定是否接受

覆盖场景：
  A. 模块专用 + unknown-element -> 一级降级共用(top)重试成功
  B. 共用 + 全部拒绝(含骨架)    -> 两级降级都试过(2 次)仍失败则抛错
  C. 模块专用 + access-denied   -> 非 NS 类错误不触发降级，只发一次
  D. wire 落盘日志含 '>>'/'<<'/'!!' 降级记录
  E. 模块专用被拒 -> 共用被拒 -> 空容器骨架成功（2026-09-01 真机
     Ifmgr+Name 场景的三级链路）

真机背景：设备宣告 module-specified-namespace 能力，不代表每个模块都实现
专用写法；共用 top 下容器/表被认可但个别叶子列名不匹配（Ifmgr 下不认 Name）。
"""
import os
import sys
import tempfile
import threading
import xml.etree.ElementTree as ET

# 用例位于 tests/ 下，项目根在上一级
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import netconf_client as nc

BASE = nc.BASE_NS
CFG = nc.H3C_CONFIG_NS
EOM_B = nc.EOM_B
EOM_S = EOM_B.decode("utf-8")


class FakeGetconfDevice:
    """请求感知的 get-config 模拟设备（阻塞 recv + 动态响应）。"""

    def __init__(self, module_error_tag="unknown-element", top_ok=True,
                 accept_skeleton=True):
        self.outbuf = b""
        self.sent = []              # 客户端发出的每条原始帧（bytes）
        self._closed = False
        self._cv = threading.Condition()
        self.module_error_tag = module_error_tag  # 对模块专用写法回的 error-tag
        self.top_ok = top_ok                      # 对共用写法(带叶子)是否回成功
        self.accept_skeleton = accept_skeleton    # 对空容器骨架是否接受

    # ---- channel 接口 ----
    def sendall(self, data):
        self.sent.append(data)
        text = data.decode("utf-8", "replace")
        if text.endswith(EOM_S):
            text = text[:-len(EOM_S)]
        try:
            root = ET.fromstring(text)
        except Exception:
            return
        mid = root.get("message-id")
        with self._cv:
            if 'xmlns="%s-' % CFG in text and "<top" not in text:
                # 模块专用写法 -> 按配置回错误
                self._append(
                    '<rpc-reply message-id="%s" xmlns="%s">'
                    '<rpc-error><error-tag>%s</error-tag>'
                    '<error-message>unexpected element</error-message>'
                    '</rpc-error></rpc-reply>' % (mid, BASE, self.module_error_tag))
            elif "<top" in text:
                # 共用写法：真机行为——容器/表都认，只拒叶子选择
                is_skeleton = ("<Ifmgr/>" in text and "<Interfaces" not in text)
                if self.top_ok or (self.accept_skeleton and is_skeleton):
                    self._append(
                        '<rpc-reply message-id="%s" xmlns="%s">'
                        '<data><Ifmgr/></data></rpc-reply>' % (mid, BASE))
                else:
                    self._append(
                        '<rpc-reply message-id="%s" xmlns="%s">'
                        '<rpc-error><error-tag>unknown-element</error-tag>'
                        '<error-message>unexpected element</error-message>'
                        '</rpc-error></rpc-reply>' % (mid, BASE))

    def recv(self, n):
        with self._cv:
            while not self.outbuf and not self._closed:
                self._cv.wait(timeout=5)
            if not self.outbuf:
                return b""
            out = self.outbuf[:n]
            self.outbuf = self.outbuf[n:]
            return out

    def settimeout(self, t):
        pass

    def gettimeout(self):
        return None

    def close(self):
        with self._cv:
            self._closed = True
            self._cv.notify_all()

    def _append(self, xml_str):
        self.outbuf += (xml_str.encode("utf-8") + EOM_B)
        self._cv.notify_all()


def make_client(specific):
    c = nc.NetconfClient.__new__(nc.NetconfClient)
    c.version = "1.0"
    c._buf = b""
    c._msg_id = 0
    c.specific_namespace = specific
    c._specific_ns_explicit = specific
    c.channel = FakeGetconfDevice()
    return c


SUBTREE = '<Ifmgr><Interfaces><Interface><IfIndex/><Name/></Interface></Interfaces></Ifmgr>'


def scenario_a_fallback_success():
    """专用 -> unknown-element -> 自动降级共用(top) -> 成功"""
    c = make_client(specific=True)
    res = c.get_config(source="running", subtree=SUBTREE)
    ok = res.get("ok") or res.get("has_data")
    assert ok, "降级重试后应成功: %r" % res.get("raw", "")[:200]
    assert len(c.channel.sent) == 2, "应发两次 RPC，实际 %d" % len(c.channel.sent)
    first = c.channel.sent[0].decode("utf-8")
    second = c.channel.sent[1].decode("utf-8")
    assert ('xmlns="%s-Ifmgr"' % CFG) in first, "第一次应是模块专用写法"
    assert ('<top xmlns="%s"' % CFG) in second, "第二次应是共用(top)写法"
    assert ('xmlns="%s-Ifmgr"' % CFG) not in second, "第二次不应再含模块专用命名空间"
    assert c.specific_namespace is False, "降级后 specific_namespace 应翻转为 False"
    print("[PASS] A 专用->unknown-element->自动降级共用(top)重试成功")


def scenario_b_common_all_rejected():
    """共用 + 带叶子被拒 + 骨架也被拒 -> 两级降级都试(2 次)仍抛错"""
    c = make_client(specific=False)
    c.channel.top_ok = False
    c.channel.accept_skeleton = False   # 骨架也不认，彻底拒绝
    try:
        c.get_config(source="running", subtree=SUBTREE)
    except nc.NetconfError:
        pass
    else:
        raise AssertionError("设备持续拒绝时应抛 NetconfError")
    assert len(c.channel.sent) == 2, "应发 2 次(全子树+骨架)，实际 %d" % len(c.channel.sent)
    second = c.channel.sent[1].decode("utf-8")
    assert "<Ifmgr/>" in second and "<Interfaces" not in second, \
        "第二次应是空容器骨架"
    print("[PASS] B 共用被拒->骨架重试仍拒->抛错（共 2 次）")


def scenario_c_non_ns_error_no_fallback():
    """专用模式 + access-denied -> 非 NS 错误不降级"""
    c = make_client(specific=True)
    c.channel.module_error_tag = "access-denied"
    try:
        c.get_config(source="running", subtree=SUBTREE)
    except nc.NetconfError:
        pass
    else:
        raise AssertionError("access-denied 应抛 NetconfError")
    assert len(c.channel.sent) == 1, "非 NS 错误不应重试，实际发了 %d 次" % len(c.channel.sent)
    assert c.specific_namespace is True, "非 NS 错误不应翻转命名空间模式"
    print("[PASS] C access-denied 不触发降级")


def scenario_d_wire_log():
    """A 场景 + wire 落盘：应有 '!!' 降级决策与 '>>'/'<<' 收发记录"""
    fd, path = tempfile.mkstemp(prefix="netconf_wire_", suffix=".log")
    os.close(fd)
    try:
        os.remove(path)   # 只留路径，让 wire log 自己创建
        nc.set_wire_log_path(path)
        try:
            c = make_client(specific=True)
            c.get_config(source="running", subtree=SUBTREE)
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
            assert ">>" in content and "<<" in content, "wire 日志应含收发记录"
            assert "自动降级" in content, "wire 日志应含降级决策记录"
            print("[PASS] D wire 落盘含收发与降级记录")
        finally:
            nc.set_wire_log_path(None)
    finally:
        if os.path.exists(path):
            os.remove(path)


def scenario_e_skeleton_success():
    """专用被拒 -> 共用(带叶子)被拒 -> 空容器骨架成功（2026-09-01 真机 Ifmgr+Name）"""
    c = make_client(specific=True)
    c.channel.top_ok = False          # 真机：共用 top 下 Name 列被拒
    c.channel.accept_skeleton = True  # 真机：空容器 <Ifmgr/> 被接受
    res = c.get_config(source="running", subtree=SUBTREE)
    ok = res.get("ok") or res.get("has_data")
    assert ok, "骨架降级后应成功: %r" % res.get("raw", "")[:200]
    assert len(c.channel.sent) == 3, "应发三次 RPC(专用/共用/骨架)，实际 %d" % len(c.channel.sent)
    third = c.channel.sent[2].decode("utf-8")
    assert ('<top xmlns="%s"' % CFG) in third, "第三次应是共用(top)包空容器"
    assert "<Ifmgr/>" in third, "第三次应是空容器骨架 <Ifmgr/>"
    assert "<Interfaces" not in third and "<Name/>" not in third, \
        "骨架不应再含叶子选择"
    print("[PASS] E 专用->共用被拒->空容器骨架成功（真机 Ifmgr/Name 三级链路）")


def scenario_f_skeleton_helper():
    """_skeleton_subtree 对各类输入的剥离行为"""
    assert nc.NetconfClient._skeleton_subtree(None, SUBTREE) == "<Ifmgr/>"
    assert nc.NetconfClient._skeleton_subtree(None, "<Ifmgr/>") == "<Ifmgr/>"
    assert nc.NetconfClient._skeleton_subtree(
        None, '<top xmlns="%s">%s</top>' % (CFG, SUBTREE)) == "<Ifmgr/>"
    assert nc.NetconfClient._skeleton_subtree(
        None, '<filter type="subtree">%s</filter>' % SUBTREE) == "<Ifmgr/>"
    print("[PASS] F _skeleton_subtree 剥离行为（裸片段/top 包裹/filter 包裹/已骨架）")


def scenario_g_get_schema_version():
    """H3C 把 RFC 6022 可选 <version> 做成强制的 → get_schema 必须自动查 schemas 列表，
    并把结果带回给调用方；二次调用走缓存不再多发 RPC。"""
    state = {"calls": []}

    def fake_rpc(xml_str):
        state["calls"].append(xml_str)
        if "<netconf-state>" in xml_str and "<schemas" in xml_str:
            return {"raw": (
                '<rpc-reply xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">'
                '<data><netconf-state xmlns="urn:ietf:params:xml:ns:yang:ietf-netconf-monitoring">'
                '<schemas><schema><identifier>Ifmgr</identifier><version>1.0</version><format>yang</format></schema>'
                '<schema><identifier>aaa</identifier><version>20231201</version><format>yang</format></schema>'
                '</schemas></netconf-state></data></rpc-reply>')}
        if "<get-schema" in xml_str:
            assert "<version>1.0</version>" in xml_str, "get-schema 必须带 <version>1.0</version>"
            assert "<format>yang</format>" in xml_str, "get-schema 必须带 <format>yang</format>"
            return {"raw": (
                '<rpc-reply xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">'
                '<data><yang xmlns="urn:ietf:params:xml:ns:yang:ietf-netconf-monitoring">module Ifmgr{}</yang></data>'
                '</rpc-reply>')}
        return {"raw": '<rpc-reply xmlns="urn:ietf:params:xml:ns:netconf:base:1.0"><ok/></rpc-reply>'}

    c = nc.NetconfClient.__new__(nc.NetconfClient)
    c.connected = True
    c.specific_namespace = False
    c._schema_version_cache = {}
    c._schema_version_cache_fetched = False
    c._rpc = fake_rpc  # type: ignore
    res = c.get_schema("Ifmgr")
    assert any("<netconf-state>" in s and "<schemas" in s for s in state["calls"]), \
        "首次 get_schema 必须先发 schemas 列表探测 version"
    assert any("<get-schema" in s for s in state["calls"]), "必须最终发 get-schema"
    assert res.get("schema_version") == "1.0", "结果需带回实际使用的 version"
    # 第二次同模块：缓存命中，不该再发 schemas 列表
    before = len(state["calls"])
    c.get_schema("Ifmgr")
    after = len(state["calls"])
    assert after - before == 1, "缓存命中后第二次只发 1 次 get-schema，不该再发 schemas 列表"
    print("[PASS] G get-schema 自动查 version + 缓存命中")


def scenario_h_get_schema_fallback():
    """schemas 列表 RPC 也失败时，version 必须兜底 1.0；不能把异常冒到 GUI。"""
    def fake_rpc(xml_str):
        if "<netconf-state>" in xml_str and "<schemas" in xml_str:
            raise nc.NetconfError("schemas list RPC also failed")
        if "<get-schema" in xml_str:
            assert "<version>1.0</version>" in xml_str, "兜底必须用 1.0"
            return {"raw": (
                '<rpc-reply xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">'
                '<data><yang xmlns="urn:ietf:params:xml:ns:yang:ietf-netconf-monitoring">x</yang></data>'
                '</rpc-reply>')}
        return {"raw": '<rpc-reply xmlns="urn:ietf:params:xml:ns:netconf:base:1.0"><ok/></rpc-reply>'}

    c = nc.NetconfClient.__new__(nc.NetconfClient)
    c.connected = True
    c.specific_namespace = False
    c._schema_version_cache = {}
    c._schema_version_cache_fetched = False
    c._rpc = fake_rpc  # type: ignore
    res = c.get_schema("Ifmgr")
    assert res.get("schema_version") == "1.0", "兜底 version=1.0 必须返回"
    print("[PASS] H get-schema schemas 列表失败时兜底 1.0")


def scenario_i_list_schemas():
    """list_schemas() 返回全量列表，格式为 [{identifier, version, format, namespace}, ...]"""
    def fake_rpc(xml_str):
        if "<netconf-state>" in xml_str and "<schemas" in xml_str:
            return {"raw": (
                '<rpc-reply xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">'
                '<data><netconf-state xmlns="urn:ietf:params:xml:ns:yang:ietf-netconf-monitoring">'
                '<schemas>'
                '<schema><identifier>Ifmgr</identifier><version>1.0</version><format>yang</format>'
                '<namespace>http://www.h3c.com/netconf/data:1.0-Ifmgr</namespace></schema>'
                '<schema><identifier>AAA</identifier><version>20240101</version><format>yang</format>'
                '<namespace>http://www.h3c.com/netconf/data:1.0-AAA</namespace></schema>'
                '</schemas></netconf-state></data></rpc-reply>')}
        return {"raw": '<rpc-reply xmlns="urn:ietf:params:xml:ns:netconf:base:1.0"><ok/></rpc-reply>'}

    c = nc.NetconfClient.__new__(nc.NetconfClient)
    c.connected = True
    c.specific_namespace = False
    c._schema_version_cache = {}
    c._schema_version_cache_fetched = False
    c._rpc = fake_rpc  # type: ignore
    schemas = c.list_schemas()
    assert isinstance(schemas, list) and len(schemas) == 2, "应返回 2 条 schemas"
    assert schemas[0]["identifier"] == "AAA" or schemas[1]["identifier"] == "AAA", \
        "应包含 AAA 标识"
    assert c._schema_version_cache.get("Ifmgr") == "1.0", "list_schemas 必须顺手刷 version 缓存"
    assert c._schema_version_cache.get("AAA") == "20240101", "list_schemas 必须顺手刷 AAA version"
    print("[PASS] I list_schemas 返回全量 + 顺手刷 version 缓存")


def scenario_j_is_schema_not_exist():
    """is_schema_not_exist_error 必须识别 invalid-value / 'schema does not exist' 错误。"""
    err = nc.NetconfError("schema test")
    err.rpc_errors = [{
        "error-tag": "invalid-value",
        "error-message": "The requested schema does not exist.",
        "error-info": {},
    }]
    assert nc.NetconfClient.is_schema_not_exist_error(err) is True, \
        "invalid-value 'schema does not exist' 必须识别为 schema 不存在"
    err2 = nc.NetconfError("other")
    err2.rpc_errors = [{
        "error-tag": "access-denied",
        "error-message": "denied",
        "error-info": {},
    }]
    assert nc.NetconfClient.is_schema_not_exist_error(err2) is False, \
        "非 schema 错误不应误判"
    err3 = nc.NetconfError("empty")
    assert nc.NetconfClient.is_schema_not_exist_error(err3) is False, "空错误不应误判"
    print("[PASS] J is_schema_not_exist_error 精确识别 H3C 'schema does not exist'")


def main():
    scenario_a_fallback_success()
    scenario_b_common_all_rejected()
    scenario_c_non_ns_error_no_fallback()
    scenario_d_wire_log()
    scenario_e_skeleton_success()
    scenario_f_skeleton_helper()
    scenario_g_get_schema_version()
    scenario_h_get_schema_fallback()
    scenario_i_list_schemas()
    scenario_j_is_schema_not_exist()
    print("\n全部 NETCONF 降级 + get-schema 版本探测 + 列表/识别 mock 场景 ALL PASSED")


if __name__ == "__main__":
    sys.exit(main())
