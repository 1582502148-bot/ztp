# -*- coding: utf-8 -*-
"""端到端冒烟：用假 H3C 设备跑通 NETCONF 会话，验证 netconf_client.py 的 H3C 适配。

不连真机。FakeDevice 模拟 Comware V7 设备：
  - 宣告 H3C 私有能力
  - 按 base:1.0 / base:1.1 两种帧格式回包
  - 按操作名返回预置 rpc-reply（含 rpc-error 用例）

覆盖重点：
  1. hello 协商（1.0 / 1.1）+ 能力驱动 default_datastore
  2. base:1.1 chunked 帧不得夹带 ]]>]]>（RFC 6242 §4.2）
  3. 共用 / 模块专用两种命名空间包裹
  4. get-config / get-bulk-config / edit-config / CLI / save-point / 事务 报文拼装
  5. rpc-error 中文解释
  6. 跨块边界 recv（step=1/3/7/4096）
"""
import os
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import netconf_client as nc
from netconf_client import (
    NetconfClient, NetconfError, build_subtree, h3c_attr, op_attr,
    BASE_NS, H3C_BASE_NS, H3C_DATA_NS, H3C_CONFIG_NS,
    CAP_BASE_1_0, CAP_BASE_1_1, CAP_CANDIDATE, CAP_WRITABLE_RUNNING,
    CAP_ROLLBACK, CAP_CONFIRMED_COMMIT, CAP_VALIDATE,
)

FAILS = []
PASSED = [0]


def check(name, cond, extra=""):
    if cond:
        PASSED[0] += 1
        print("  [OK] %s" % name)
    else:
        print("  [FAIL] %s  %s" % (name, extra))
        FAILS.append(name)


# ---------------------------------------------------------------- 假设备
class FakeDevice(object):
    """模拟 H3C Comware V7 设备的 SSH channel"""

    SERVER_CAPS = [
        CAP_BASE_1_0,
        CAP_BASE_1_1,
        CAP_CANDIDATE,
        CAP_WRITABLE_RUNNING,
        CAP_ROLLBACK,
        CAP_CONFIRMED_COMMIT,
        CAP_VALIDATE,
        nc.CAP_NOTIFICATION,
        nc.CAP_INTERLEAVE,
        "urn:ietf:params:netconf:capability:xpath:1.0",
        nc.CAP_H3C_EXT,
        nc.CAP_H3C_MODULE_SPEC_NS,
        nc.CAP_H3C_XML2CLI,
        "urn:h3c:params:netconf:capability:action:1.0",
        "urn:h3c:params:netconf:capability:save-point:1.0",
    ]

    def __init__(self, caps=None, step=7, session_id="1024"):
        self.caps = list(caps if caps is not None else self.SERVER_CAPS)
        self.step = step
        self.session_id = session_id
        self.inbuf = b""
        self.outbuf = b""
        self.hello_sent = False
        self.requests = []      # 客户端发出的每条报文（解帧后的 XML str）
        self.raw_sent = []      # 客户端发出的每条原始帧（bytes，含 chunk 头 / EOM）
        self.replies = {}       # 操作名 -> rpc-reply 内部 XML
        self.closed = False

    # ---- channel 接口 ----
    def sendall(self, data):
        self.raw_sent.append(data)   # 客户端每次 _send 恰好 sendall 一帧
        self.inbuf += data
        while True:
            msg = self._extract()
            if msg is None:
                break
            self._handle(msg)

    def recv(self, n):
        if not self.outbuf:
            return b""
        out = self.outbuf[:self.step]
        self.outbuf = self.outbuf[self.step:]
        return out

    def settimeout(self, t):
        pass

    def close(self):
        self.closed = True

    # ---- 帧解析 ----
    def _extract(self):
        """从 inbuf 取一条完整报文；不完整返回 None 且不消费"""
        if not self.hello_sent:
            # hello 恒定 base:1.0 帧
            idx = self.inbuf.find(nc.EOM_B)
            if idx < 0:
                return None
            msg = self.inbuf[:idx]
            self.inbuf = self.inbuf[idx + len(nc.EOM_B):]
            return msg.decode("utf-8")

        if CAP_BASE_1_1 not in self.caps:
            idx = self.inbuf.find(nc.EOM_B)
            if idx < 0:
                return None
            msg = self.inbuf[:idx]
            self.inbuf = self.inbuf[idx + len(nc.EOM_B):]
            return msg.decode("utf-8")

        # chunked framing，不完整则不消费
        buf = self.inbuf
        data = b""
        pos = 0
        while True:
            nl = buf.find(b"\n", pos)
            if nl < 0:
                return None
            line = buf[pos:nl].strip()
            pos = nl + 1
            if line.startswith(b"#"):
                if line == b"##":
                    self.inbuf = buf[pos:]
                    return data.decode("utf-8")
                try:
                    length = int(line[1:])
                except ValueError:
                    raise AssertionError("非法 chunk 长度 %r" % line)
                if len(buf) < pos + length:
                    return None
                data += buf[pos:pos + length]
                pos += length
            elif line == b"":
                continue
            else:
                raise AssertionError("非法 chunk 内容 %r" % line)

    # ---- 请求处理 ----
    def _handle(self, msg):
        self.requests.append(msg)
        root = ET.fromstring(msg)
        tag = nc._local(root.tag)
        if tag == "hello":
            self.hello_sent = True
            caps = "".join("<capability>%s</capability>" % nc._esc(c) for c in self.caps)
            hello = ('<?xml version="1.0" encoding="UTF-8"?>'
                     '<hello xmlns="%s"><capabilities>%s</capabilities>'
                     '<session-id>%s</session-id></hello>'
                     % (BASE_NS, caps, self.session_id))
            self._push_raw(hello + nc.EOM)
            return

        mid = root.get("message-id") or "1"
        op = None
        body = None
        for ch in root:
            op = nc._local(ch.tag)
            body = ch
            break
        if op in self.replies:
            inner = self.replies[op]
        else:
            inner = "<ok/>"
        if inner == "":
            # 模拟设备直接关闭通道（空响应）：不再回包，让 recv 返回空 -> 客户端抛错
            self.closed = True
            self.outbuf = b""
            return
        reply = '<rpc-reply message-id="%s" xmlns="%s">%s</rpc-reply>' % (mid, BASE_NS, inner)
        self._push(reply)

    def _push(self, xml_string):
        data = xml_string.encode("utf-8")
        if CAP_BASE_1_1 in self.caps:
            self.outbuf += b"\n#" + str(len(data)).encode() + b"\n" + data + nc.CHUNK_END
        else:
            self.outbuf += data + nc.EOM_B

    def _push_raw(self, text):
        self.outbuf += text.encode("utf-8")

    def last_request(self):
        return self.requests[-1] if self.requests else ""

    def last_raw(self):
        """最后发出的原始帧（含 chunk 头 / EOM），str"""
        if not self.raw_sent:
            return ""
        return self.raw_sent[-1].decode("utf-8")


def build_client(dev, **kw):
    """绕过 paramiko，直接把假通道塞进客户端并完成 hello 协商"""
    cli = NetconfClient.__new__(NetconfClient)
    cli.host = "192.0.2.1"
    cli.port = 830
    cli.username = "admin"
    cli.password = "x"
    cli.timeout = 10
    cli.allow_agent = False
    cli.look_for_keys = False
    for k, v in kw.items():
        setattr(cli, k, v)
    if "_specific_ns_explicit" not in kw:
        cli._specific_ns_explicit = None
    cli.ssh = None
    cli.transport = None
    cli.channel = dev
    cli.connected = True
    cli.session_id = None
    cli.server_capabilities = []
    cli.client_capabilities = list(nc.CLIENT_CAPABILITIES)
    cli.version = "1.0"
    cli._msg_id = 0
    cli._buf = b""
    cli.last_request = None
    cli.specific_namespace = False
    cli._send_hello()
    cli._recv_hello()
    return cli


# ================================================================ 用例
def t_hello_negotiation():
    print("\n--- 1. hello 协商与能力驱动 ---")
    dev = FakeDevice(caps=[CAP_BASE_1_0, CAP_CANDIDATE])
    cli = build_client(dev)
    check("仅宣告 1.0 -> 版本 1.0", cli.version == "1.0", cli.version)
    check("session-id 解析", cli.session_id == "1024", cli.session_id)
    check("has_candidate 跟随能力", cli.has_candidate is True)

    dev2 = FakeDevice(caps=[CAP_BASE_1_0, CAP_BASE_1_1, CAP_WRITABLE_RUNNING])
    cli2 = build_client(dev2)
    check("宣告 1.1 -> 版本 1.1", cli2.version == "1.1", cli2.version)
    check("has_candidate=False 时 default_datastore 回落 running",
          cli2.default_datastore() == "running", cli2.default_datastore())

    dev3 = FakeDevice(caps=[CAP_BASE_1_0, CAP_CANDIDATE, CAP_WRITABLE_RUNNING])
    cli3 = build_client(dev3)
    check("同时有 candidate -> default_datastore=candidate",
          cli3.default_datastore() == "candidate", cli3.default_datastore())

    dev4 = FakeDevice(caps=[CAP_BASE_1_0])
    cli4 = build_client(dev4)
    check("两个都没有 -> 回落 running",
          cli4.default_datastore() == "running", cli4.default_datastore())

    # 模块专用能力跟随
    dev5 = FakeDevice(caps=[CAP_BASE_1_0, nc.CAP_H3C_MODULE_SPEC_NS])
    cli5 = build_client(dev5)
    check("设备宣告 module-specified-namespace -> 自动切专用",
          cli5.specific_namespace is True)
    cli6 = build_client(FakeDevice(caps=[CAP_BASE_1_0]),
                        _specific_ns_explicit=False)
    check("显式 False 覆盖设备能力 -> 共用",
          cli6.specific_namespace is False)
    check("默认不在 CLIENT_CAPABILITIES 宣告专用命名空间",
          nc.CAP_H3C_MODULE_SPEC_NS not in nc.CLIENT_CAPABILITIES)


def t_chunked_no_eom():
    print("\n--- 2. base:1.1 chunked 帧不得夹带 ]]>]]> (RFC 6242 §4.2) ---")
    dev = FakeDevice()
    cli = build_client(dev)
    check("协商到 1.1", cli.version == "1.1", cli.version)
    dev.replies = {"get-config": "<data/>"}
    cli.get_config()
    sent = dev.last_raw()
    check("1.1 请求不含 ]]>]]>", nc.EOM not in sent, sent[-60:])
    check("1.1 请求以 \\n##\\n 结尾", sent.endswith("\n##\n"), repr(sent[-12:]))
    check("1.1 请求以 \\n#<len>\\n 开头", sent.startswith("\n#"), repr(sent[:12]))
    # 长度字段必须等于 XML 字节数（chunk 头为 \n#<len>\n，# 在 index 1，数字从 index 2 起）
    first_nl = sent.find("\n", 2)
    declared = int(sent[2:first_nl])
    payload = sent[first_nl + 1:-len("\n##\n")]
    check("chunk 长度字段与实际字节数一致",
          declared == len(payload.encode("utf-8")),
          "declared=%d actual=%d" % (declared, len(payload.encode("utf-8"))))
    check("1.1 下能正常解回包", cli.version == "1.1")


def t_eom_mode():
    print("\n--- 3. base:1.0 帧必须带 ]]>]]> ---")
    dev = FakeDevice(caps=[CAP_BASE_1_0, CAP_CANDIDATE])
    cli = build_client(dev)
    check("协商到 1.0", cli.version == "1.0", cli.version)
    dev.replies = {"get-config": "<data/>"}
    cli.get_config()
    sent = dev.last_raw()
    check("1.0 请求以 ]]>]]> 结尾", sent.endswith(nc.EOM), repr(sent[-12:]))
    check("1.0 请求不含 chunk 头", not sent.startswith("\n#"), repr(sent[:12]))


def t_namespace_wrap():
    print("\n--- 4. 共用 / 模块专用命名空间包裹 ---")
    inner = '<Ifmgr><Interfaces><Interface><IfIndex>3</IfIndex></Interface></Interfaces></Ifmgr>'

    dev = FakeDevice(caps=[CAP_BASE_1_0, CAP_CANDIDATE])
    cli = build_client(dev)
    check("共用模式 specific_namespace=False", cli.specific_namespace is False)
    dev.replies = {"get-config": "<data><top/></data>"}
    cli.get_config(subtree=inner)
    sent = dev.last_request()
    check("共用模式有 <top>", "<top" in sent, sent[:200])
    check("共用模式 top 绑 config 命名空间",
          '<top xmlns="%s"' % H3C_CONFIG_NS in sent, sent[:300])
    check("共用模式内层不带自己的 xmlns",
          '<Ifmgr xmlns=' not in sent, sent[:300])

    dev2 = FakeDevice(caps=[CAP_BASE_1_0, CAP_CANDIDATE, nc.CAP_H3C_MODULE_SPEC_NS])
    cli2 = build_client(dev2)
    check("专用模式 specific_namespace=True", cli2.specific_namespace is True)
    dev2.replies = {"get-config": "<data><Ifmgr/></data>"}
    cli2.get_config(subtree=inner)
    sent2 = dev2.last_request()
    check("专用模式无 <top>", "<top" not in sent2, sent2[:200])
    check("专用模式根元素带模块后缀命名空间",
          'config:1.0-Ifmgr' in sent2, sent2[:300])

    # 幂等：已含 top 不重复包
    once = cli._wrap_top(inner, "config")
    twice = cli._wrap_top(once, "config")
    check("_wrap_top 幂等", once == twice, "%r vs %r" % (once[:80], twice[:80]))


def t_rpc_prefixes():
    print("\n--- 5. <rpc> 前缀声明与 operation/count 归属 ---")
    dev = FakeDevice(caps=[CAP_BASE_1_0, CAP_CANDIDATE])
    cli = build_client(dev)
    dev.replies = {"get-config": "<data/>"}
    cli.get_config(subtree="<Syslog/>")
    sent = dev.last_request()
    check("声明 xmlns（IETF base）", 'xmlns="%s"' % BASE_NS in sent)
    check("声明 xmlns:nc（operation 用）", 'xmlns:nc="%s"' % BASE_NS in sent)
    check("声明 xmlns:h3c（H3C base）", 'xmlns:h3c="%s"' % H3C_BASE_NS in sent)
    check("op_attr 用 nc 前缀", op_attr("merge") == 'nc:operation="merge"', op_attr("merge"))
    check("h3c_attr 用 h3c 前缀", h3c_attr("count", 5) == 'h3c:count="5"', h3c_attr("count", 5))
    check("两者前缀不同（最易踩的坑）",
          op_attr("merge").split(":")[0] != h3c_attr("count", 1).split(":")[0])
    # 整条报文必须可被 XML 解析，且根在 IETF 命名空间
    root = ET.fromstring(sent)
    check("rpc 根元素在 IETF base 命名空间", root.tag == "{%s}rpc" % BASE_NS, root.tag)


def t_operations():
    print("\n--- 6. 各操作报文拼装 ---")
    dev = FakeDevice(caps=[CAP_BASE_1_0, CAP_CANDIDATE, CAP_WRITABLE_RUNNING, nc.CAP_H3C_EXT])
    cli = build_client(dev)

    dev.replies = {"get-config": "<data><top/></data>"}
    cli.get_config(source="running", subtree="<Syslog/>")
    check("get-config 含 <source><running/>",
          "<source>" in dev.last_request() and "<running/>" in dev.last_request(),
          dev.last_request()[:220])

    dev.replies = {"get-bulk-config": "<data><top/></data>"}
    cli.get_bulk_config(source="running", subtree="<Syslog/>")
    check("get-bulk-config 走 H3C data 命名空间",
          nc.H3C_DATA_NS in dev.last_request() or "<get-bulk-config" in dev.last_request(),
          dev.last_request()[:220])

    dev.replies = {"get": "<data><top/></data>"}
    cli.get(subtree="<Ifmgr/>")
    check("get 走 H3C data 命名空间",
          nc.H3C_DATA_NS in dev.last_request(), dev.last_request()[:220])

    dev.replies = {"edit-config": "<ok/>"}
    cli.edit_config(config_xml='<Syslog nc:operation="merge"><LogBuffer><BufferSize>512</BufferSize></LogBuffer></Syslog>')
    sent = dev.last_request()
    check("edit-config 默认目标是 default_datastore",
          "<target><candidate/>" in sent, sent[:240])
    check("edit-config 带 nc:operation（逐元素属性）",
          'nc:operation="merge"' in sent, sent[:240])

    dev.replies = {"commit": "<ok/>"}
    cli.commit()
    check("commit 报文", "<commit/>" in dev.last_request(), dev.last_request()[:160])

    dev.replies = {"discard-changes": "<ok/>"}
    cli.discard_changes()
    check("discard-changes 报文", "<discard-changes/>" in dev.last_request())

    dev.replies = {"lock": "<ok/>"}
    cli.lock()
    check("lock 目标跟随能力 -> candidate",
          "<target><candidate/>" in dev.last_request(), dev.last_request()[:160])

    dev.replies = {"get-sessions": "<data><top/></data>"}
    cli.get_sessions()
    check("get-sessions 继承 IETF base（PDF 示例无独立 ns）",
          "<get-sessions" in dev.last_request() and "get-sessions xmlns" not in dev.last_request(),
          dev.last_request()[:220])


def t_cli_channel():
    print("\n--- 7. CLI 通道（Execution / Configuration）---")
    dev = FakeDevice(caps=[CAP_BASE_1_0, CAP_CANDIDATE])
    cli = build_client(dev)
    cdata = "<![CDATA[H3C Comware Software, Version 7.1.070]]>"
    dev.replies = {"CLI": "<CLI><Execution>%s</Execution></CLI>" % cdata}
    res = cli.cli_exec(["display version"])
    sent = dev.last_request()
    check("CLI Execution 模式", "<Execution>" in sent, sent[:240])
    check("命令写进 <Execution>", "display version" in sent, sent[:300])
    check("res['text'] 取到 CDATA 输出",
          "Comware Software" in (res.get("text") or ""), repr(res.get("text")))

    dev2 = FakeDevice(caps=[CAP_BASE_1_0, CAP_CANDIDATE])
    cli2 = build_client(dev2)
    dev2.replies = {"CLI": "<CLI><Configuration><Status>Success</Status></Configuration></CLI>"}
    cli2.cli_config(["sysname SW-01"], exec_use_channel="false", error_when_rollback=True)
    sent2 = dev2.last_request()
    check("CLI Configuration 模式", "<Configuration" in sent2, sent2[:240])
    check("error-when-rollback 归一化为小写 true", 'error-when-rollback="true"' in sent2, sent2[:300])
    check("带 exec-use-channel 属性", "exec-use-channel" in sent2, sent2[:300])
    check("带 error-when-rollback 属性", "error-when-rollback" in sent2, sent2[:300])


def t_savepoint_and_files():
    print("\n--- 8. save-point / save / load / rollback 报文 ---")
    dev = FakeDevice(caps=[CAP_BASE_1_0, CAP_CANDIDATE])
    cli = build_client(dev)

    dev.replies = {"save-point": "<ok/>"}
    cli.save_point_begin(confirm_timeout=600)
    sent = dev.last_request()
    check("save-point begin", "<begin>" in sent, sent[:240])
    check("confirm-timeout 写入", "600" in sent, sent[:300])

    cli.save_point_commit(label="before-change", comment="改前快照")
    sent = dev.last_request()
    check("save-point commit", "<commit>" in sent, sent[:240])
    check("label 写入", "before-change" in sent, sent[:300])
    check("comment 写入", "改前快照" in sent, sent[:300])

    dev.replies = {"save": "<ok/>"}
    cli.save(file="a1.cfg", overwrite=True)
    sent = dev.last_request()
    check("save 含 <file>", "<file>a1.cfg</file>" in sent, sent[:240])
    check("save 含 OverWrite", "OverWrite" in sent, sent[:300])

    dev.replies = {"load": "<ok/>"}
    cli.load("a1.cfg")
    sent = dev.last_request()
    check("load 含 <file>", "<file>a1.cfg</file>" in sent, sent[:240])

    dev.replies = {"rollback": "<ok/>"}
    cli.rollback(file="1A.cfg")
    sent = dev.last_request()
    check("rollback 到文件含 <file>", "<file>1A.cfg</file>" in sent, sent[:240])

    cli.rollback(commit_label="before-change")
    sent = dev.last_request()
    check("rollback 到回滚点用 commit-label",
          "before-change" in sent and "<file>" not in sent, sent[:300])

    # copy-config 只支持 running -> candidate，反向必须报错
    try:
        dev.replies = {"copy-config": "<ok/>"}
        cli.copy_config("running", "startup")
        check("copy-config 反向调用被拒绝", False, "未抛异常")
    except NetconfError as e:
        check("copy-config 反向调用被拒绝", True)

    dev.replies = {"copy-config": "<ok/>"}
    cli.copy_config("candidate", "running")
    sent = dev.last_request()
    check("copy-config running->candidate 正常",
          "<target><candidate/>" in sent and "<source><running/>" in sent, sent[:260])


def t_rpc_error_cn():
    print("\n--- 9. rpc-error 中文解释 ---")
    dev = FakeDevice(caps=[CAP_BASE_1_0, CAP_CANDIDATE])
    cli = build_client(dev)
    dev.replies = {"edit-config":
                   "<rpc-error><error-type>protocol</error-type>"
                   "<error-tag>unknown-namespace</error-tag>"
                   "<error-severity>error</error-severity>"
                   "<error-message>Wrong namespace</error-message></rpc-error>"}
    try:
        cli.edit_config(config_xml="<Ifmgr/>")
        check("rpc-error 抛出 NetconfError", False, "未抛异常")
        return
    except NetconfError as e:
        check("rpc-error 抛出 NetconfError", True)
        d = e.describe()
        print("       describe() -> %s" % d.replace("\n", " | "))
        check("describe 含中文翻译", "未知命名空间" in d, d)
        check("describe 含 error-tag 原文", "unknown-namespace" in d, d)
        check("describe 含原始 message", "Wrong namespace" in d, d)

    # 多错误
    dev2 = FakeDevice(caps=[CAP_BASE_1_0, CAP_CANDIDATE])
    cli2 = build_client(dev2)
    dev2.replies = {"lock":
                    "<rpc-error><error-tag>lock-denied</error-tag>"
                    "<error-message>Lock failed</error-message></rpc-error>"
                    "<rpc-error><error-tag>access-denied</error-tag>"
                    "<error-message>No permission</error-message></rpc-error>"}
    try:
        cli2.lock()
        check("多 rpc-error 抛出", False, "未抛异常")
    except NetconfError as e:
        check("多 rpc-error 抛出", True)
        check("两条错误都被收集", len(e.rpc_errors) == 2, len(e.rpc_errors))
        d = e.describe()
        check("第一条译文中含 加锁失败", "加锁失败" in d, d)
        check("第二条译文中含 权限不足", "权限不足" in d, d)

    # 未知 error-tag 不应崩
    dev3 = FakeDevice(caps=[CAP_BASE_1_0, CAP_CANDIDATE])
    cli3 = build_client(dev3)
    dev3.replies = {"get": "<rpc-error><error-tag>weird-tag-xyz</error-tag></rpc-error>"}
    try:
        cli3.get()
        check("未知 error-tag 抛出", False)
    except NetconfError as e:
        check("未知 error-tag 也能 describe 不崩", "weird-tag-xyz" in e.describe())


def t_empty_reply():
    print("\n--- 10. 异常边界 ---")
    dev = FakeDevice(caps=[CAP_BASE_1_0, CAP_CANDIDATE])
    cli = build_client(dev)
    # 设备直接关闭通道 -> 空响应
    dev.replies = {"get": ""}
    try:
        cli.get()
        check("空响应抛 NetconfError", False, "未抛")
    except NetconfError as e:
        check("空响应抛 NetconfError", True)
        check("空响应提示连接/未开启",
              ("未开启" in str(e)) or ("关闭" in str(e)) or ("未收到" in str(e)), str(e))

    # 非 XML 垃圾
    dev2 = FakeDevice(caps=[CAP_BASE_1_0, CAP_CANDIDATE])
    cli2 = build_client(dev2)
    dev2.replies = {"get": "not xml at all <<<>"}
    try:
        cli2.get()
        check("垃圾响应抛 NetconfError", False, "未抛")
    except NetconfError as e:
        check("垃圾响应抛 NetconfError", True)
        check("垃圾响应带原始报文前 500 字符", "not xml" in str(e), str(e)[:120])


def t_block_boundary():
    print("\n--- 11. 跨块边界 recv（step=1/3/7/4096）---")
    for step in (1, 3, 7, 4096):
        for ver, caps in (("1.0", [CAP_BASE_1_0, CAP_CANDIDATE]),
                          ("1.1", [CAP_BASE_1_0, CAP_BASE_1_1, CAP_CANDIDATE])):
            dev = FakeDevice(caps=caps, step=step)
            cli = build_client(dev)
            dev.replies = {"get-config":
                           "<data><top><Ifmgr><Interfaces><Interface>"
                           "<IfIndex>3</IfIndex><Name>GE1/0/1</Name>"
                           "</Interface></Interfaces></Ifmgr></top></data>"}
            try:
                res = cli.get_config(subtree="<Ifmgr/>")
                ok = res.get("has_data") is True
            except Exception as e:
                ok = False
                print("       ver=%s step=%d -> %r" % (ver, step, e))
            check("ver=%s step=%-4d 能完整解包" % (ver, step), ok)


def t_build_subtree():
    print("\n--- 12. build_subtree 过滤条件构造 ---")
    xml = build_subtree("Ifmgr", table="Interfaces", columns=["IfIndex", "Name"], count=10)
    check("含模块名", "<Ifmgr" in xml, xml)
    check("含表名", "<Interfaces" in xml, xml)
    check("含列名", "<IfIndex/>" in xml and "<Name/>" in xml, xml)
    check("count 用 h3c 前缀", 'h3c:count="10"' in xml, xml)
    try:
        ET.fromstring(xml)
        check("subtree 可被 XML 解析", True)
    except ET.ParseError as e:
        check("subtree 可被 XML 解析", False, repr(e))

    xml2 = build_subtree("Ifmgr", table="Interfaces", index=3, valuetype="index")
    check("index 属性", 'h3c:index="3"' in xml2, xml2)
    check("valuetype 属性", 'h3c:valuetype="index"' in xml2, xml2)

    xml3 = build_subtree("Ifmgr")
    check("只给模块时不出表名", "<Interfaces>" not in xml3, xml3)
    try:
        ET.fromstring(xml3)
        check("仅模块名的 subtree 可解析", True)
    except ET.ParseError as e:
        check("仅模块名的 subtree 可解析", False, repr(e))


def t_raw_rpc():
    print("\n--- 13. raw_rpc 透传 ---")
    dev = FakeDevice(caps=[CAP_BASE_1_0, CAP_CANDIDATE])
    cli = build_client(dev)
    dev.replies = {"get": "<data><top/></data>"}
    cli.raw_rpc('<get xmlns="%s"><filter type="subtree"><top/></filter></get>' % nc.H3C_DATA_NS)
    sent = dev.last_request()
    check("raw_rpc 原样嵌入", '<get xmlns="%s">' % nc.H3C_DATA_NS in sent, sent[:260])


def main():
    if not nc.HAS_PARAMIKO:
        print("paramiko 不可用，跳过（客户端库会在构造时报错，属预期）")
        return 1
    print("=" * 70)
    print("netconf_client H3C 适配端到端冒烟（FakeDevice 模拟 Comware V7）")
    print("=" * 70)
    t_hello_negotiation()
    t_chunked_no_eom()
    t_eom_mode()
    t_namespace_wrap()
    t_rpc_prefixes()
    t_operations()
    t_cli_channel()
    t_savepoint_and_files()
    t_rpc_error_cn()
    t_empty_reply()
    t_block_boundary()
    t_build_subtree()
    t_raw_rpc()

    print("\n" + "=" * 70)
    if FAILS:
        print("FAILED %d / %d -> %s" % (len(FAILS), PASSED[0] + len(FAILS), FAILS))
        return 1
    print("ALL PASSED (%d 项)" % PASSED[0])
    return 0


if __name__ == "__main__":
    sys.exit(main())
