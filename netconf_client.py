# -*- coding: utf-8 -*-
"""NETCONF 客户端库（RFC 6241 + H3C Comware V7 私有扩展）

基于 paramiko 的 SSH 传输，通过 SSH 子系统 "netconf" 建立会话。

依据《13-网络管理和监控配置指导-NETCONF配置》实现。与标准 RFC 6241 的关键差异
（踩过的坑都记在这，改代码前先读）：

1. 数据结构不是 IETF YANG，是 H3C 私有模块树：模块 -> 子模块 -> 表 -> 行 -> 列。
   例： <Ifmgr><Interfaces><Interface><IfIndex>3</IfIndex></Interface></Interfaces></Ifmgr>
   发 ietf-interfaces 命名空间到 H3C 必报 unknown-namespace。

2. 命名空间（文档 1.1.2 4.）：
     协议元素   urn:ietf:params:xml:ns:netconf:base:1.0   <rpc> 必须声明
     H3C base  http://www.h3c.com/netconf/base:1.0        count/index/filter/regExp/match/valuetype/incremental
     H3C data  http://www.h3c.com/netconf/data:1.0        get / get-bulk（运行状态 + 运行配置）
     H3C config http://www.h3c.com/netconf/config:1.0     get-config / get-bulk-config / edit-config
     H3C action http://www.h3c.com/netconf/action:1.0     action
     H3C event  http://www.h3c.com/netconf/event:1.0      事件订阅

3. 【致命易混点】文档里两种前缀都写作 xc:，但绑的不是同一个命名空间：
     operation（merge/create/replace/remove/delete）-> IETF  base:1.0
     count/index/filter/regExp/match/valuetype/incremental -> H3C base:1.0
   本模块统一用 nc: 绑 IETF、h3c: 绑 H3C，两者都在 <rpc> 上声明，杜绝混淆。
   （无前缀的 XML 属性不继承默认命名空间，所以 operation 必须带前缀。）

4. 共用 vs 模块专用命名空间（文档 1.5.2 / 1.4）：
     缺省（共用）   有 <top> 元素，xmlns 写在 top 上：<top xmlns="...config:1.0">
     模块专用       无 <top>，xmlns 写在模块元素上：<Ifmgr xmlns="...config:1.0-Ifmgr">
   同一报文不能混用两种。设备回复报文与请求使用同样的命名空间。
   客户端在 hello 里声明 module-specified-namespace:1.0 能力，设备才会用模块专用。

5. candidate：H3C 支持（copy-config running->candidate / edit-config candidate /
   commit / discard-changes / delete-config），但设备是否宣告 :candidate 能力
   因型号版本而异。本模块按能力驱动选默认数据仓，不硬编码。

6. copy-config 在 H3C 上【仅支持 running -> candidate】（文档 2.1.5）。
   标准实现里常见的 copy_config(running<-startup) 回滚在 H3C 上必定报错。
   H3C 回滚走两套：<rollback><file>xxx.cfg</file></rollback> 与 save-point 系列。

7. 帧格式：服务端可能宣告 base:1.1（chunked framing：\\n#<len>\\n<data>\\n##\\n），
   只认 ]]>]]> 会在只支持 1.1 的设备上直接挂掉。hello 恒定用 1.0 帧，之后按协商版本分派。
"""

import errno
import os
import re
import socket
import threading
from datetime import datetime
import xml.etree.ElementTree as ET

try:
    import paramiko
    HAS_PARAMIKO = True
except Exception:
    HAS_PARAMIKO = False

# ---------------------------------------------------------------- 命名空间
BASE_NS = "urn:ietf:params:xml:ns:netconf:base:1.0"
H3C_BASE_NS = "http://www.h3c.com/netconf/base:1.0"
H3C_DATA_NS = "http://www.h3c.com/netconf/data:1.0"
H3C_CONFIG_NS = "http://www.h3c.com/netconf/config:1.0"
H3C_ACTION_NS = "http://www.h3c.com/netconf/action:1.0"
H3C_EVENT_NS = "http://www.h3c.com/netconf/event:1.0"
H3C_MONITOR_NS = "http://www.h3c.com/netconf/monitor:1.0"
IETF_MONITOR_NS = "urn:ietf:params:xml:ns:yang:ietf-netconf-monitoring"
NOTIFICATION_NS = "urn:ietf:params:xml:ns:netconf:notification:1.0"

# ---------------------------------------------------------------- 能力
CAP_BASE_1_0 = "urn:ietf:params:netconf:base:1.0"
CAP_BASE_1_1 = "urn:ietf:params:netconf:base:1.1"
CAP_CANDIDATE = "urn:ietf:params:netconf:capability:candidate:1.0"
CAP_WRITABLE_RUNNING = "urn:ietf:params:netconf:capability:writable-running:1.0"
CAP_STARTUP = "urn:ietf:params:netconf:capability:startup:1.0"
CAP_ROLLBACK = "urn:ietf:params:netconf:capability:rollback-on-error:1.0"
CAP_CONFIRMED_COMMIT = "urn:ietf:params:netconf:capability:confirmed-commit:1.0"
CAP_VALIDATE = "urn:ietf:params:netconf:capability:validate:1.0"
CAP_NOTIFICATION = "urn:ietf:params:netconf:capability:notification:1.0"
CAP_INTERLEAVE = "urn:ietf:params:netconf:capability:interleave:1.0"

# H3C 私有能力
CAP_H3C_EXT = "urn:h3c:params:netconf:capability:h3c-netconf-ext:1.0"
CAP_H3C_MODULE_SPEC_NS = "urn:h3c:params:netconf:capability:module-specified-namespace:1.0"
CAP_H3C_XML2CLI = "urn:h3c:params:netconf:capability:h3c-xml2cli:1.0"

# 客户端宣告的能力集。
# 注意：不要宣告 module-specified-namespace，否则设备会改用模块专用命名空间；
#      需要时通过 specific_namespace=True 显式开启（此时才宣告）。
CLIENT_CAPABILITIES = [
    CAP_BASE_1_0,
    CAP_BASE_1_1,
    CAP_CANDIDATE,
    CAP_WRITABLE_RUNNING,
    CAP_STARTUP,
    CAP_ROLLBACK,
    CAP_CONFIRMED_COMMIT,
    CAP_VALIDATE,
]

# 帧
EOM = "]]>]]>"
EOM_B = b"]]>]]>"
CHUNK_END = b"\n##\n"

# rpc-error 中文翻译（error-tag -> 含义）
ERROR_TAG_CN = {
    "in-use": "锁被占用（目标配置数据库已被锁定）",
    "invalid-value": "取值非法（配置对象不存在或参数越界）",
    "too-big": "报文过大，设备拒绝处理",
    "missing-attribute": "缺少必需的属性",
    "bad-attribute": "属性值非法或属性不被支持",
    "unknown-attribute": "未知属性（本设备不支持）",
    "missing-element": "缺少必需的元素",
    "bad-element": "元素值非法或元素不被支持",
    "unknown-element": "未知元素（模块/表/列名有误，或命名空间不对）",
    "unknown-namespace": "未知命名空间（多半是用了 IETF YANG 而非 H3C 私有命名空间）",
    "access-denied": "权限不足（用户角色不够，需 network-admin）",
    "lock-denied": "加锁失败，锁已被其他会话持有",
    "resource-denied": "资源不足，设备拒绝执行",
    "rollback-failed": "回滚失败",
    "data-exist": "配置对象已存在（create 操作遇已存在对象）",
    "data-missing": "配置对象不存在（delete/merge 操作遇缺失对象）",
    "operation-not-supported": "本设备不支持该操作",
    "operation-failed": "操作执行失败",
    "partial-operation": "部分配置下发失败",
    "malformed-message": "报文格式错误",
}

# 让 ElementTree 解析时不自动添加 ns0 前缀
try:
    ET.register_namespace("", BASE_NS)
    ET.register_namespace("nc", BASE_NS)
    ET.register_namespace("h3c", H3C_BASE_NS)
except Exception:
    pass


# ---------------------------------------------------------------- 工具函数
def _local(tag):
    """取元素的本地名（去掉命名空间）"""
    if isinstance(tag, str) and "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _find_all(root, local):
    """按本地名查找所有子元素（忽略命名空间）"""
    if root is None:
        return []
    return [e for e in root.iter() if _local(e.tag) == local]


def _find_first(root, local):
    for e in _find_all(root, local):
        return e
    return None


def _esc(value):
    """转义 XML 文本/属性值"""
    if value is None:
        return ""
    s = str(value)
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return s.replace('"', "&quot;").replace("'", "&apos;")


def h3c_attr(name, value):
    """生成 H3C base 命名空间属性串（count / index / filter / regExp / match /
    valuetype / incremental）。

    这些属性绑 http://www.h3c.com/netconf/base:1.0，与 edit-config 的 operation
    （绑 IETF base:1.0）不是同一个命名空间——文档里两者都写作 xc:，极易搞混。
    调用方把返回值直接塞进元素标签即可，<rpc> 上已统一声明 xmlns:h3c。
    """
    return 'h3c:%s="%s"' % (name, _esc(value))


def _norm_bool(value):
    """把布尔型属性归一化为 NETCONF 约定的小写 true/false。

    Python 的 str(True) == 'True'（大写），直接下发会让 H3C 解析失败；
    这里统一转小写，字符串原样透传。
    """
    if isinstance(value, bool):
        return "true" if value else "false"
    return _esc(value)


def op_attr(operation):
    """生成 edit-config 的 operation 属性串（绑 IETF base:1.0）。

    operation: merge / create / replace / remove / delete
    """
    return 'nc:operation="%s"' % _esc(operation)


def build_subtree(module, table=None, columns=None, count=None, index=None,
                  valuetype=None):
    """构造 H3C 模块/子模块/表/行/列 子树片段（不含 <top> 与 <filter>）。

    module    模块名，'/' 分隔子模块，如 'Ifmgr' 或 'Ifmgr/Interfaces'
    table     表名（可选），如 'Interfaces'；可用 '/' 表示子表链
    columns   列名列表（可选），如 ['IfIndex', 'Name']；None 表示取全部列
    count     get-bulk 每批条数（写在表节点上，h3c:count）
    index     get-bulk 起始索引（写在表节点上，h3c:index）
    valuetype IfIndex 等索引列的值类型：name / index / auto（缺省 auto）
              写在 <IfIndex> 列上

    返回片段【自带 xmlns:h3c 声明】，可独立解析，例如：
        <Ifmgr xmlns:h3c="http://www.h3c.com/netconf/base:1.0"><Interfaces h3c:count="5"><Interface><IfIndex/><Name/></Interface></Interfaces></Ifmgr>
    """
    parts = [m.strip() for m in str(module or "").split("/") if m.strip()]
    if not parts:
        raise ValueError("build_subtree: module 不能为空")

    attrs = ""
    if count is not None:
        attrs += " " + h3c_attr("count", count)
    if index is not None:
        attrs += " " + h3c_attr("index", index)

    # 列元素（不含 <Interface> 包裹）
    row_inner = ""
    if columns:
        cols = []
        for c in columns:
            if valuetype and str(c).lower() in ("ifindex", "vrfindex"):
                cols.append("<%s %s/>" % (c, h3c_attr("valuetype", valuetype)))
            else:
                cols.append("<%s/>" % c)
        row_inner = "".join(cols)
    elif valuetype:
        # 没给列但有 valuetype：至少给出 <IfIndex> 列承载 valuetype
        row_inner = "<IfIndex %s/>" % h3c_attr("valuetype", valuetype)

    # 表链（table 可以是 'A/B'）
    tables = [t.strip() for t in str(table or "").split("/") if t.strip()]
    if tables:
        # 始终给出最小 <Interface> 行，使 index/valuetype 有挂载点
        body = "<Interface>%s</Interface>" % row_inner if row_inner else "<Interface><IfIndex/></Interface>"
        for i in range(len(tables) - 1, -1, -1):
            a = attrs if i == len(tables) - 1 else ""
            body = "<%s%s>%s</%s>" % (tables[i], a, body, tables[i])
        inner = body
    elif row_inner:
        inner = row_inner
    else:
        inner = ""

    # 模块链（由内向外包裹）
    out = inner
    for i in range(len(parts) - 1, -1, -1):
        a = attrs if (not tables and i == len(parts) - 1) else ""
        out = "<%s%s>%s</%s>" % (parts[i], a, out, parts[i])

    # 自包含：在最外层模块元素声明 h3c 前缀，使片段可独立解析 / 粘贴
    out = '<%s xmlns:h3c="%s"%s' % (parts[0], H3C_BASE_NS, out[len(parts[0]) + 1:])
    return out


# ------------------------------------------------------------------ wire 落盘日志
# 默认关闭。GUI 打开后所有收发报文原文逐行落盘，真机排障不再依赖截图。
_wire_log_lock = threading.Lock()
_wire_log_path = None


def set_wire_log_path(path):
    """开启/关闭 NETCONF 收发报文落盘（传 None 关闭）。

    每行一条：[时间] >> 发出报文 / << 收到报文 / !! 内部决策。
    全量不截断——真机上设备回什么，文件里就有什么。
    """
    global _wire_log_path
    _wire_log_path = path


def _wire_log(direction, text):
    p = _wire_log_path
    if not p:
        return
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    line = text.replace("\r", "").replace("\n", " ").strip()
    try:
        with _wire_log_lock:
            with open(p, "a", encoding="utf-8", errors="replace") as f:
                f.write("[%s] %s %s\n"
                        % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), direction, line))
    except Exception:
        pass


class NetconfError(Exception):
    """NETCONF 协议层错误，携带解析后的 rpc-error 列表"""

    def __init__(self, message, rpc_errors=None):
        super().__init__(message)
        self.rpc_errors = rpc_errors or []

    def describe(self):
        """把 rpc-error 翻译成中文可读文本（error-tag + 含义 + 原文）"""
        if not self.rpc_errors:
            return str(self.args[0])
        parts = []
        for e in self.rpc_errors:
            tag = e.get("error-tag", "")
            msg = e.get("error-message", "")
            cn = ERROR_TAG_CN.get(tag, "")
            seg = tag or "rpc-error"
            if cn:
                seg += "（%s）" % cn
            if msg:
                seg += "：%s" % msg
            parts.append(seg)
        return "%s：%s" % (self.args[0], "；".join(parts))

    def __str__(self):
        if self.rpc_errors:
            parts = []
            for e in self.rpc_errors:
                tag = e.get("error-tag", "")
                msg = e.get("error-message", "")
                parts.append("[%s] %s" % (tag, msg) if (tag or msg) else "rpc-error")
            return "%s (%s)" % (self.args[0], "; ".join(parts))
        return self.args[0]


class _RecvTimeout(Exception):
    """通道 recv 超时（非连接异常）。

    仅用于事件订阅场景：给通道设置较短 recv 超时后，后台 reader 线程
    在“设备暂无数据”时会周期性收到此异常，从而能及时回看 _running/_stopping
    标志并退出，避免在 cancel 之后的空闲 recv 上永久阻塞、进而与后续 RPC 抢读通道。
    普通单发 RPC 路径不设置通道超时，不会触发本异常。
    """


class NetconfClient:
    """NETCONF 会话客户端（RFC 6241 + H3C Comware V7 扩展）"""

    def __init__(self, host, port=830, username=None, password=None,
                 timeout=30, allow_agent=False, look_for_keys=False,
                 specific_namespace=None):
        """
        specific_namespace:
            None  -> 自动（服务端宣告 module-specified-namespace 能力则为 True，否则 False）
            True  -> 模块专用命名空间（无 <top>；hello 中声明该能力）
            False -> 共用命名空间（有 <top>，H3C 缺省）
        """
        if not HAS_PARAMIKO:
            raise NetconfError(
                "未安装 paramiko 库，无法进行 NETCONF over SSH 通信。"
                "请使用 `pip install paramiko` 安装后重试。")
        self.host = host
        self.port = int(port)
        self.username = username
        self.password = password
        self.timeout = int(timeout)
        self.allow_agent = allow_agent
        self.look_for_keys = look_for_keys
        self._specific_ns_explicit = specific_namespace

        self.ssh = None
        self.transport = None
        self.channel = None
        self.connected = False
        self.session_id = None
        self.server_capabilities = []
        self.client_capabilities = list(CLIENT_CAPABILITIES)
        self.version = "1.0"
        self._msg_id = 0
        self._buf = b""
        self.last_request = None
        self.specific_namespace = False
        # 用户强制模块专用、但设备能力里没有该能力时的告警标志（连接后由 GUI 红字提示）
        self.specific_ns_forced_without_device_support = False
        # get-schema 强制 version 元素的真机教训（H3C 把 RFC 6022 可选字段做成强制）：
        # 连上后调一次 schemas list 把 (identifier -> version) 缓存起来；查不到时
        # get_schema 用 "1.0" 兜底（绝大多数 H3C 模型都用这个值）。
        self._schema_version_cache = {}
        self._schema_version_cache_fetched = False

        if specific_namespace is True and CAP_H3C_MODULE_SPEC_NS not in self.client_capabilities:
            self.client_capabilities.append(CAP_H3C_MODULE_SPEC_NS)

    # ------------------------------------------------------------------ 连接
    def connect(self):
        """建立 SSH 连接并打开 netconf 子系统，完成 <hello> 协商"""
        self.ssh = paramiko.SSHClient()
        self.ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        self.ssh.connect(
            self.host, port=self.port, username=self.username,
            password=self.password, timeout=self.timeout,
            allow_agent=self.allow_agent, look_for_keys=self.look_for_keys,
        )
        self.transport = self.ssh.get_transport()
        if self.transport is None:
            raise NetconfError("SSH 传输通道建立失败")

        self.channel = self.transport.open_session()
        self.channel.invoke_subsystem("netconf")
        self.channel.settimeout(max(self.timeout, 20))

        self._send_hello()
        self._recv_hello()
        self.connected = True
        return self

    def close(self):
        """关闭会话（尽力发送 <close-session>，随后释放资源）。

        真机教训（2026-09-01）：先发过无 filter 的全量 get/get-config 后，
        设备可能迟迟不处理 close-session，ok 回包长时间不来——把 recv 超时
        临时压到 2 秒，宁可放弃优雅关闭，也不让调用方（曾为 Tk 主线程）
        长时间阻塞导致整窗未响应。
        """
        if self.connected and self.channel is not None:
            try:
                try:
                    self.channel.settimeout(2)
                except Exception:
                    pass
                self.close_session()
            except Exception:
                pass
        self.connected = False
        try:
            if self.channel is not None:
                self.channel.close()
        except Exception:
            pass
        try:
            if self.ssh is not None:
                self.ssh.close()
        except Exception:
            pass

    # ------------------------------------------------------------------ hello
    def _send_hello(self):
        caps = "".join("<capability>%s</capability>" % _esc(c)
                       for c in self.client_capabilities)
        hello = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<hello xmlns="%s"><capabilities>%s</capabilities></hello>'
            % (BASE_NS, caps)
        )
        # hello 恒定使用 base:1.0 帧（RFC 6242），协商完成后才切版本
        self.last_request = hello + EOM
        _wire_log(">>", hello)
        self.channel.sendall(self.last_request.encode("utf-8"))

    def _recv_hello(self):
        text = self._read_message(force_eom=True)
        _wire_log("<<", text)
        try:
            root = ET.fromstring(text)
        except ET.ParseError as e:
            raise NetconfError("解析服务端 hello 失败：%s" % e)
        sid = _find_first(root, "session-id")
        if sid is not None and sid.text:
            self.session_id = sid.text.strip()
        caps = [c.text.strip() for c in _find_all(root, "capability") if c.text]
        self.server_capabilities = caps

        # 版本协商：取双方交集的最高版本
        if CAP_BASE_1_1 in caps and CAP_BASE_1_1 in self.client_capabilities:
            self.version = "1.1"
        elif CAP_BASE_1_0 in caps:
            self.version = "1.0"
        elif CAP_BASE_1_1 in caps:
            self.version = "1.1"
        else:
            # 都不匹配也别硬挂：退回 1.0 并告警，交给后续报文去暴露真实问题
            self.version = "1.0"

        # 命名空间模式
        if self._specific_ns_explicit is not None:
            self.specific_namespace = bool(self._specific_ns_explicit)
        else:
            self.specific_namespace = CAP_H3C_MODULE_SPEC_NS in caps

        # 用户强制模块专用（specific_namespace=True），但设备能力未宣告该能力：
        # 设备大概率不认模块专用报文，提前置标志让 GUI 红字告警，避免 cryptic 报错
        if self._specific_ns_explicit is True and CAP_H3C_MODULE_SPEC_NS not in caps:
            self.specific_ns_forced_without_device_support = True

    # ------------------------------------------------------------------ 传输
    def _recv_raw(self):
        """从通道读一段数据到缓冲区，返回是否读到新数据"""
        try:
            chunk = self.channel.recv(65536)
        except (socket.timeout, TimeoutError) as e:
            # 通道被显式 settimeout 后，空闲 recv 抛出超时——这不是连接异常，
            # 仅作为“暂无数据”信号上抛，交由上层（如订阅 reader）决定重读还是退出。
            raise _RecvTimeout()
        except OSError as e:
            if e.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                raise _RecvTimeout()
            raise NetconfError("读取报文超时或连接异常：%s" % e)
        except Exception as e:
            raise NetconfError("读取报文超时或连接异常：%s" % e)
        if not chunk:
            return False
        self._buf += chunk
        return True

    def _read_exactly(self, n):
        while len(self._buf) < n:
            if not self._recv_raw():
                raise NetconfError(
                    "NETCONF 连接已关闭，未收到完整报文（还差 %d 字节）"
                    % (n - len(self._buf)))
        out = self._buf[:n]
        self._buf = self._buf[n:]
        return out

    def _read_line(self):
        """读到 \n 为止（不含 \n）；连接关闭且缓冲区为空时抛错"""
        while b"\n" not in self._buf:
            if not self._recv_raw():
                if self._buf:
                    break
                raise NetconfError("NETCONF 连接已关闭，未收到完整报文")
        idx = self._buf.find(b"\n")
        if idx < 0:
            line, self._buf = self._buf, b""
            return line
        line = self._buf[:idx]
        self._buf = self._buf[idx + 1:]
        return line

    def _read_eom(self):
        """base:1.0 帧：读到 ]]>]]> 为止"""
        while EOM_B not in self._buf:
            try:
                if not self._recv_raw():
                    if self._buf:
                        break
                    raise NetconfError("NETCONF 连接已关闭，未收到完整报文")
            except NetconfError:
                if self._buf:
                    break
                raise
        idx = self._buf.find(EOM_B)
        if idx < 0:
            msg, self._buf = self._buf, b""
            return msg.decode("utf-8", errors="replace")
        msg = self._buf[:idx]
        self._buf = self._buf[idx + len(EOM_B):]
        return msg.decode("utf-8", errors="replace")

    def _read_chunked(self):
        """base:1.1 chunked framing：\\n#<len>\\n<data>...\\n##\\n"""
        data = b""
        while True:
            line = self._read_line().strip()
            if line.startswith(b"#"):
                if line == b"##":
                    break
                try:
                    n = int(line[1:])
                except ValueError:
                    raise NetconfError("非法的 chunked framing 长度字段：%r" % line[:32])
                if n <= 0:
                    continue
                data += self._read_exactly(n)
            elif line == b"":
                continue
            else:
                raise NetconfError("非法的 chunked framing 内容：%r" % line[:32])
        return data.decode("utf-8", errors="replace")

    def _read_message(self, force_eom=False):
        """读取一条 NETCONF 报文，按协商版本分派帧解析器"""
        if not self.channel:
            raise NetconfError("会话未建立，无法读取报文")
        if force_eom or self.version != "1.1":
            return self._read_eom()
        return self._read_chunked()

    def _frame(self, xml_string):
        """按协商版本给报文加帧"""
        data = xml_string.encode("utf-8")
        if self.version == "1.1":
            return b"\n#" + str(len(data)).encode("ascii") + b"\n" + data + CHUNK_END
        return data + EOM_B

    def _send(self, xml_string):
        if not self.channel:
            raise NetconfError("会话未建立，无法发送报文")
        xml_string = xml_string.strip()
        # 帧封装（含 base:1.0 的 ]]>]]> 结束符 / base:1.1 的 chunked framing）
        # 完全由 _frame 负责，这里**不能再**追加 EOM，否则 1.0 下会双重 EOM。
        # RFC 6242 §4.2：base:1.1 的 chunked framing 里**不能**出现 ]]>]]>。
        self.last_request = xml_string
        _wire_log(">>", xml_string)
        self.channel.sendall(self._frame(xml_string))

    def _next_msg_id(self):
        self._msg_id += 1
        return self._msg_id

    # ------------------------------------------------------------------ RPC
    def _rpc(self, inner_xml, msg_id=None):
        """封装并发送一条 <rpc>，解析 <rpc-reply>

        <rpc> 上恒定声明三个前缀，杜绝 operation / count 命名空间混淆：
            xmlns   = IETF base:1.0（协议要求）
            xmlns:nc  = IETF base:1.0（operation 属性用）
            xmlns:h3c = H3C  base:1.0（count/index/filter/regExp/match/valuetype/incremental 用）
        """
        if msg_id is None:
            msg_id = self._next_msg_id()
        rpc = (
            '<rpc message-id="%d" xmlns="%s" xmlns:nc="%s" xmlns:h3c="%s">%s</rpc>'
            % (msg_id, BASE_NS, BASE_NS, H3C_BASE_NS, inner_xml)
        )
        self._send(rpc)
        reply_text = self._read_message()
        _wire_log("<<", reply_text)
        return self._parse_reply(reply_text)

    def _parse_reply(self, text):
        """解析 <rpc-reply>，发现 <rpc-error> 则抛 NetconfError"""
        if not text or not text.strip():
            raise NetconfError("收到空响应（设备可能未开启 NETCONF，或帧格式不匹配）")
        try:
            root = ET.fromstring(text)
        except ET.ParseError as e:
            raise NetconfError("解析 rpc-reply 失败：%s\n原始报文：%s"
                               % (e, text[:2000]))
        errors = []
        for re_el in _find_all(root, "rpc-error"):
            err = {}
            for child in re_el:
                tag = _local(child.tag)
                if tag in ("error-type", "error-tag", "error-severity",
                           "error-app-tag", "error-path", "error-message"):
                    err[tag] = (child.text or "").strip()
                elif tag == "error-info":
                    err["error-info"] = ET.tostring(child, encoding="unicode")
            errors.append(err)
        if errors:
            raise NetconfError("NETCONF 操作返回错误", rpc_errors=errors)
        ok_el = _find_first(root, "ok")
        data_el = _find_first(root, "data")
        return {
            "ok": ok_el is not None,
            "has_data": data_el is not None,
            "raw": text,
            "root": root,
            "data": data_el,
        }

    # ------------------------------------------------------------------ 能力
    @property
    def has_candidate(self):
        return CAP_CANDIDATE in self.server_capabilities

    @property
    def has_writable_running(self):
        return CAP_WRITABLE_RUNNING in self.server_capabilities

    @property
    def has_h3c_ext(self):
        return CAP_H3C_EXT in self.server_capabilities

    @property
    def has_xml2cli(self):
        return CAP_H3C_XML2CLI in self.server_capabilities

    def h3c_private_capabilities(self):
        """返回服务端宣告的 H3C 私有能力列表"""
        return [c for c in self.server_capabilities if c.startswith("urn:h3c:")]

    def default_datastore(self):
        """按能力选择默认配置数据库：优先 candidate，否则 running"""
        return "candidate" if self.has_candidate else "running"

    # ------------------------------------------------------- 命名空间包裹
    def _wrap_top(self, inner, ns_kind="config"):
        """按命名空间模式包裹内容（幂等）。

        共用模式：包 <top xmlns="http://www.h3c.com/netconf/config:1.0">
        模块专用模式：给首元素加 xmlns="http://www.h3c.com/netconf/config:1.0-<Module>"
                      （H3C specific-namespace 规范要求，模块名取自首元素 tag；
                       若调用方已自带 xmlns 则不重复添加）
        """
        ns = {"config": H3C_CONFIG_NS,
              "data": H3C_DATA_NS,
              "action": H3C_ACTION_NS}.get(ns_kind, H3C_CONFIG_NS)
        s = (inner or "").strip()
        if not s:
            # 空内容：共用模式用 <top>，专用模式无需包裹
            return "" if self.specific_namespace else '<top xmlns="%s"></top>' % ns
        # 已含 top 元素则不重复包裹（共用模式）
        if re.search(r"<top[\s/>]", s):
            return s
        if self.specific_namespace:
            m = re.match(r"^<([A-Za-z_][\w.-]*)", s)
            if m:
                tag = m.group(1)
                head = s.split(">", 1)[0]   # 首元素起始标签（含已有属性）
                # 仅当模块专属命名空间（...-<Module>）尚未声明时才注入；
                # 调用方已自带 xmlns:h3c（如 build_subtree 产物）不算冲突
                if ('xmlns="%s-%s"' % (ns, tag)) not in head:
                    s = "<%s xmlns=\"%s-%s\"%s" % (tag, ns, tag, s[len(tag) + 1:])
            return s
        return '<top xmlns="%s">%s</top>' % (ns, s)

    def _filter_xml(self, subtree, ns_kind):
        """把子树片段包成 <filter type="subtree">...</filter>（幂等）"""
        s = (subtree or "").strip()
        if not s:
            return ""
        if s.startswith("<filter"):
            return s
        return '<filter type="subtree">%s</filter>' % self._wrap_top(s, ns_kind)

    # ------------------------------------------------------------------ 查询
    _NS_FALLBACK_TAGS = ("unknown-element", "unknown-namespace", "invalid-value")

    def _ns_mismatch(self, err):
        """模块专用写法被设备拒绝（unknown-element / unknown-namespace 等）"""
        if self.specific_namespace and self._is_ns_fallback_err(err):
            return True
        return False

    def _is_ns_fallback_err(self, err):
        """unknown-element / unknown-namespace / invalid-value 类错误（无论当前模式）"""
        if not getattr(err, "rpc_errors", None):
            return False
        tags = set(e.get("error-tag", "") for e in err.rpc_errors)
        return bool(tags & set(self._NS_FALLBACK_TAGS))

    def _skeleton_subtree(self, subtree):
        """把子树片段剥成只剩第一个顶层容器：`<Ifmgr><Interfaces>...` -> `<Ifmgr/>`。

        真机教训（2026-09-01）：设备对共用 top 里的容器/表都认（Ifmgr、
        Interfaces、Interface 全部通过），只拒个别叶子列（Ifmgr 下不认 Name）。
        此时剥掉所有子元素只留空容器，让设备返回整个模块数据，仍强于直接失败。
        已是空容器（自闭合）则原样返回，由调用方比对后跳过重试。
        """
        s = (subtree or "").strip()
        if not s:
            return ""
        m = re.search(r"<filter[^>]*>(.*)</filter>", s, re.S)
        if m:
            s = m.group(1).strip()
        m = re.search(r"<top[^>]*>(.*)</top>", s, re.S)
        if m:
            s = m.group(1).strip()
        m = re.match(r"<([A-Za-z_][\w.\-]*)((?:\s[^<>]*?)?)(/?)>", s)
        if not m:
            return ""
        tag, attrs = m.group(1), (m.group(2) or "")
        if "=" not in attrs:
            attrs = ""
        return "<%s%s/>" % (tag, attrs)

    def _rpc_with_ns_fallback(self, builder, skeleton_builder=None):
        """发一次读类 RPC，带两级自动降级（均记入 wire 日志）。

        第一级：模块专用写法被拒（unknown-element / unknown-namespace 等）
                -> 切共用(top)重试。真机教训：设备宣告
                module-specified-namespace 能力不代表每个模块都实现了专用写法。
        第二级：共用(top)仍被拒且调用方提供 skeleton_builder
                -> 空容器骨架重试。真机教训：容器/表被认可但个别叶子列名
                不匹配（如 Ifmgr 下不认 Name），剥掉叶子选择取整个模块，
                强于直接报错让用户干瞪眼。
        """
        try:
            return self._rpc(builder())
        except NetconfError as e:
            if self._ns_mismatch(e):
                _wire_log("!!", "模块专用写法被设备拒绝(error-tag=%s)，自动降级为共用(top)重试"
                          % "; ".join(x.get("error-tag", "") for x in e.rpc_errors))
                self.specific_namespace = False
                try:
                    return self._rpc(builder())
                except NetconfError as e2:
                    if skeleton_builder is not None and self._is_ns_fallback_err(e2):
                        _wire_log("!!", "共用(top)写法仍被拒(error-tag=%s)，降级为空容器骨架重试（返回整个模块）"
                                  % "; ".join(x.get("error-tag", "") for x in e2.rpc_errors))
                        return self._rpc(skeleton_builder())
                    raise
            if skeleton_builder is not None and self._is_ns_fallback_err(e):
                _wire_log("!!", "共用(top)写法被拒(error-tag=%s)，降级为空容器骨架重试（返回整个模块）"
                          % "; ".join(x.get("error-tag", "") for x in e.rpc_errors))
                return self._rpc(skeleton_builder())
            raise

    def _query_rpc(self, op, subtree, ns_kind, source=None):
        """get / get-bulk / get-config / get-bulk-config 公共实现（带两级降级）"""
        if ns_kind == "config":
            src = source if source is not None else self.default_datastore()
            head = "<%s><source><%s/></source>" % (op, src)
        else:
            head = "<%s>" % op
        tail = "</%s>" % op

        def build(st=None):
            if st is None:
                st = subtree
            return head + self._filter_xml(st, ns_kind) + tail

        skeleton_builder = None
        if subtree:
            sk = self._skeleton_subtree(subtree)
            if sk and sk != subtree.strip():
                skeleton_builder = (lambda sk=sk: build(sk))
        return self._rpc_with_ns_fallback(build, skeleton_builder)

    def get(self, subtree=None):
        """<get>：获取运行状态和运行配置（H3C data 命名空间）"""
        return self._query_rpc("get", subtree, "data")

    def get_bulk(self, subtree=None):
        """<get-bulk>：从指定索引的下一条开始取 N 条（count/index 写在子树里）"""
        return self._query_rpc("get-bulk", subtree, "data")

    def get_config(self, source=None, subtree=None, filter_xml=None):
        """<get-config>：获取可配置功能的变量值（H3C config 命名空间）。

        source: running / candidate；None 时按能力自动选
        subtree: 模块/表/列子树片段（自动包 <top> 与 <filter>）
        filter_xml: 完整 <filter> 片段（给定时忽略 subtree，不做骨架降级）
        """
        if filter_xml:
            def build():
                src = source if source is not None else self.default_datastore()
                return ("<get-config><source><%s/></source>%s</get-config>"
                        % (src, filter_xml))
            return self._rpc_with_ns_fallback(build)
        return self._query_rpc("get-config", subtree, "config", source)

    def get_bulk_config(self, source=None, subtree=None, filter_xml=None):
        """<get-bulk-config>：批量获取可配置功能的变量值"""
        if filter_xml:
            def build():
                src = source if source is not None else self.default_datastore()
                return ("<get-bulk-config><source><%s/></source>%s</get-bulk-config>"
                        % (src, filter_xml))
            return self._rpc_with_ns_fallback(build)
        return self._query_rpc("get-bulk-config", subtree, "config", source)

    # ------------------------------------------------------------------ 修改
    def edit_config(self, target=None, config_xml="",
                    default_operation=None, error_option=None,
                    test_option=None, ns_kind="config"):
        """<edit-config>：修改配置。

        target: running / candidate；None 时按能力自动选
        config_xml: 配置内容（自动包 <top xmlns="...config:1.0">，已含 top 则跳过）
        default_operation: merge / replace / none
        error_option: stop-on-error / continue-on-error / rollback-on-error
        test_option: test-then-set / set / test-only
        """
        if target is None:
            target = self.default_datastore()
        inner = "<edit-config><target><%s/></target>" % target
        if default_operation:
            inner += "<default-operation>%s</default-operation>" % _esc(default_operation)
        if error_option:
            inner += "<error-option>%s</error-option>" % _esc(error_option)
        if test_option:
            inner += "<test-option>%s</test-option>" % _esc(test_option)
        inner += "<config>%s</config>" % self._wrap_top(config_xml, ns_kind)
        inner += "</edit-config>"
        return self._rpc(inner)

    def action(self, action_xml):
        """<action>：下发动作类操作（reset/clear 等，H3C action 命名空间）"""
        return self._rpc("<action>%s</action>" % self._wrap_top(action_xml, "action"))

    # ------------------------------------------------------------------ CLI
    def cli(self, commands, mode="Execution", exec_use_channel=None,
            error_when_rollback=None):
        """通过 NETCONF 下发命令行（文档 1.14 / 2.2.1）。

        mode:
            Execution     用户视图（display 等，最常用）
            Configuration 系统视图（配置命令）
        exec_use_channel:
            false    不使用 channel，每次独立执行（耗时较长）
            true     临时 channel，本次执行完自动关闭
            persist  保留 channel，记住上次所在视图，后续命令继续在该视图生效
        error_when_rollback:
            仅 Configuration 模式有效，true 表示配置回滚状态下执行 CLI 返回错误

        commands: 字符串（多行）或字符串列表
        返回 dict，其中 'text' 为 CDATA 内的命令输出文本
        """
        if mode not in ("Execution", "Configuration"):
            raise NetconfError("CLI mode 必须是 Execution 或 Configuration，实际为 %r" % mode)
        if isinstance(commands, (list, tuple)):
            body = "\n".join(str(c) for c in commands)
        else:
            body = str(commands or "")

        attrs = ""
        if mode == "Configuration":
            if exec_use_channel is not None:
                attrs += ' exec-use-channel="%s"' % _norm_bool(exec_use_channel)
            if error_when_rollback is not None:
                attrs += ' error-when-rollback="%s"' % _norm_bool(error_when_rollback)
        elif exec_use_channel is not None:
            attrs += ' exec-use-channel="%s"' % _norm_bool(exec_use_channel)

        inner = "<CLI><%s%s>%s</%s></CLI>" % (mode, attrs, _esc(body), mode)
        res = self._rpc(inner)
        out = _find_first(res["root"], mode)
        res["text"] = (out.text or "") if out is not None else ""
        return res

    # 返回值别名，语义更直白
    def cli_exec(self, commands, **kw):
        """<CLI><Execution>：用户视图命令（display / 查看类）"""
        kw["mode"] = "Execution"
        return self.cli(commands, **kw)

    def cli_config(self, commands, **kw):
        """<CLI><Configuration>：系统视图命令（配置类）"""
        kw["mode"] = "Configuration"
        return self.cli(commands, **kw)

    # ---------------------------------------------------------- 配置文件管理
    def save(self, file=None, overwrite=None, binary_only=None, safely=None):
        """<save>：保存当前运行配置到配置文件（并作为下次启动配置文件）。

        file        目标文件名，如 'config.cfg'；None 表示保存到主用下次启动配置文件
        overwrite   同名文件是否覆盖（true/false）
        binary_only 只保存二进制配置文件
        safely      安全模式保存
        """
        attrs = ""
        if overwrite is not None:
            attrs += ' OverWrite="%s"' % ("true" if overwrite else "false")
        if binary_only is not None:
            attrs += ' Binary-only="%s"' % ("true" if binary_only else "false")
        if safely is not None:
            attrs += ' Safely="%s"' % ("true" if safely else "false")
        if file:
            inner = "<save%s><file>%s</file></save>" % (attrs, _esc(file))
        else:
            inner = "<save%s/>" % attrs
        return self._rpc(inner)

    def load(self, file):
        """<load>：把指定配置文件中的配置合并到当前运行配置"""
        if not file:
            raise NetconfError("load 必须指定配置文件名")
        return self._rpc("<load><file>%s</file></load>" % _esc(file))

    def rollback(self, file=None, commit_id=None, commit_index=None,
                 commit_label=None):
        """回滚配置。

        给 file         -> <rollback><file>xxx.cfg</file></rollback>（回滚到配置文件）
        给 commit_*     -> <save-point><rollback>（回滚到指定回滚点）
        都不给          -> 回滚到最近一次 commit 的回滚点

        注意：H3C 的 copy-config 仅支持 running -> candidate，
              标准实现里 copy_config(running<-startup) 的回滚方式在 H3C 上不可用。
        """
        if file:
            return self._rpc("<rollback><file>%s</file></rollback>" % _esc(file))
        inner = "<save-point><rollback>"
        if commit_id is not None:
            inner += "<commit-id>%s</commit-id>" % _esc(commit_id)
        elif commit_index is not None:
            inner += "<commit-index>%s</commit-index>" % _esc(commit_index)
        elif commit_label is not None:
            inner += "<commit-label>%s</commit-label>" % _esc(commit_label)
        inner += "</rollback></save-point>"
        return self._rpc(inner)

    # ------------------------------------------------------------ save-point
    def save_point_begin(self, confirm_timeout=None):
        """<save-point><begin>：配置起始回滚点（回滚空闲超时，缺省 600 秒）"""
        inner = "<save-point><begin>"
        if confirm_timeout is not None:
            inner += "<confirm-timeout>%d</confirm-timeout>" % int(confirm_timeout)
        inner += "</begin></save-point>"
        return self._rpc(inner)

    def save_point_commit(self, label=None, comment=None):
        """<save-point><commit>：配置一个回滚点（系统保留最近 50 个）"""
        inner = "<save-point><commit>"
        if label:
            inner += "<label>%s</label>" % _esc(label)
        if comment:
            inner += "<comment>%s</comment>" % _esc(comment)
        inner += "</commit></save-point>"
        return self._rpc(inner)

    def save_point_get_commits(self, commit_id=None, commit_index=None,
                               commit_label=None):
        """<save-point><get-commits>：获取 commit 操作记录"""
        inner = "<save-point><get-commits>"
        if commit_id is not None:
            inner += "<commit-id>%s</commit-id>" % _esc(commit_id)
        elif commit_index is not None:
            inner += "<commit-index>%s</commit-index>" % _esc(commit_index)
        elif commit_label is not None:
            inner += "<commit-label>%s</commit-label>" % _esc(commit_label)
        inner += "</get-commits></save-point>"
        return self._rpc(inner)

    def save_point_end(self):
        """<save-point><end>：结束配置回滚 / 取消回滚配置"""
        return self._rpc("<save-point><end/></save-point>")

    # ---------------------------------------------------------- 候选配置事务
    def copy_config(self, target, source):
        """<copy-config>：复制配置数据库。

        H3C 目前【仅支持 running -> candidate】（文档 2.1.5）。
        其它方向（如 running<-startup、candidate->running）设备会报错，
        这里在客户端提前拦截并给出明确提示。
        """
        if not (source == "running" and target == "candidate"):
            raise NetconfError(
                "H3C NETCONF 仅支持 copy-config running -> candidate；"
                "收到 source=%s target=%s，该方向设备不支持" % (source, target))
        inner = ("<copy-config><target><candidate/></target>"
                 "<source><running/></source></copy-config>")
        return self._rpc(inner)

    def delete_config(self, target="candidate"):
        """<delete-config>：删除配置数据库（H3C 仅支持删除 candidate）"""
        return self._rpc("<delete-config><target><%s/></target></delete-config>" % target)

    def commit(self, confirmed=False, confirm_timeout=None, persist=None,
               persist_id=None):
        """<commit>：把候选配置下发给运行配置。

        立即运行  -> commit()
        试运行    -> commit(confirmed=True, confirm_timeout=600, persist='name')
        确认运行  -> commit(persist_id='name')
        """
        if persist_id:
            return self._rpc("<commit><persist-id>%s</persist-id></commit>" % _esc(persist_id))
        if confirmed:
            inner = "<commit><confirmed/>"
            if confirm_timeout is not None:
                inner += "<confirm-timeout>%d</confirm-timeout>" % int(confirm_timeout)
            if persist:
                inner += "<persist>%s</persist>" % _esc(persist)
            inner += "</commit>"
            return self._rpc(inner)
        return self._rpc("<commit/>")

    def cancel_commit(self):
        """<cancel-commit>：手动取消试运行，触发配置回滚"""
        return self._rpc("<cancel-commit/>")

    def discard_changes(self):
        """<discard-changes>：把尚未运行的候选配置恢复到修改前状态"""
        return self._rpc("<discard-changes/>")

    def validate(self, source=None, config_xml=None):
        """<validate>：校验配置（需 :validate 能力）"""
        if config_xml:
            inner = "<validate><source><config>%s</config></source></validate>" % config_xml
        else:
            if source is None:
                source = self.default_datastore()
            inner = "<validate><source><%s/></source></validate>" % source
        return self._rpc(inner)

    # ------------------------------------------------------------------ 锁
    def lock(self, target=None):
        """<lock>：锁定配置数据库（target 为空时按能力自动选）"""
        if target is None:
            target = self.default_datastore()
        return self._rpc("<lock><target><%s/></target></lock>" % target)

    def unlock(self, target=None):
        """<unlock>：解锁配置数据库"""
        if target is None:
            target = self.default_datastore()
        return self._rpc("<unlock><target><%s/></target></unlock>" % target)

    # ------------------------------------------------------------------ 会话
    def get_sessions(self):
        """<get-sessions>：获取设备上所有 NETCONF 会话信息"""
        return self._rpc("<get-sessions/>")

    def kill_session(self, session_id):
        """<kill-session>：关闭其它 NETCONF 会话（不能关自己）"""
        return self._rpc("<kill-session><session-id>%s</session-id></kill-session>"
                         % _esc(session_id))

    def close_session(self):
        """<close-session>：关闭当前会话并释放锁与资源"""
        return self._rpc("<close-session/>")

    # ------------------------------------------------------------ 其它扩展
    def xml2cli(self, xml_body):
        """<xml2cli>：查看 XML 报文对应的命令行（需 h3c-xml2cli 能力）"""
        return self._rpc("<xml2cli>%s</xml2cli>" % xml_body)

    def get_schema(self, identifier, version=None, fmt="yang"):
        """<get-schema>：获取 YANG 文件内容（ietf-netconf-monitoring 命名空间）

        H3C 真机教训：RFC 6022 里 <version> 是可选的，但 H3C 把它做成强制的，
        不带 version 就回 `missing-element: Expecting element '...version'`。
        本方法内部会自动从设备 schemas 列表缓存里查 version；查不到则默认
        "1.0"（绝大多数 H3C 模型都用这个值），并把实际使用的 version 一并
        返回给调用方以便排错日志显示。
        """
        if version is None:
            version = self._schema_version_cache.get(identifier)
        if version is None:
            try:
                self._fetch_schema_versions()
            except Exception as e:
                _wire_log("!!", "_fetch_schema_versions 失败：%s；version 兜底为 1.0" % e)
            version = self._schema_version_cache.get(identifier) or "1.0"
        inner = ('<get-schema xmlns="%s"><identifier>%s</identifier>'
                 '<version>%s</version><format>%s</format></get-schema>'
                 % (IETF_MONITOR_NS, _esc(identifier), _esc(version), _esc(fmt or "yang")))
        res = self._rpc(inner)
        # 在结果里附带实际使用的 version，方便上层 wire 日志/排错显示
        if isinstance(res, dict):
            res.setdefault("schema_version", version)
        return res

    def _fetch_schema_versions(self):
        """查设备 schemas 列表，缓存 (identifier -> version) 映射。

        真机教训：H3C 把 get-schema 的 version 做成强制的，所以拉 YANG 前必须
        先查到该模块的版本号。设备返回 <schemas><schema><identifier/>...<version/>...
        </schema></schemas>。一次查询缓存全量，避免每个模块都多发一次 RPC。
        """
        if self._schema_version_cache_fetched:
            return
        raw = self._rpc('<get><netconf-state><schemas/></netconf-state></get>')
        try:
            import xml.etree.ElementTree as ET
            root = ET.fromstring(raw.get("raw", ""))
            for el in root.iter():
                tag = el.tag
                if not (tag.endswith("}schema") or tag == "schema"):
                    continue
                ident = None; ver = None
                for child in el:
                    ct = child.tag
                    if ct.endswith("}identifier") or ct == "identifier":
                        ident = (child.text or "").strip()
                    elif ct.endswith("}version") or ct == "version":
                        ver = (child.text or "").strip()
                if ident and ver:
                    self._schema_version_cache[ident] = ver
        finally:
            self._schema_version_cache_fetched = True

    def list_schemas(self):
        """查设备 ietf-netconf-monitoring schemas 列表，返回全量 [{identifier, version, format, namespace}]。

        真机教训（2026-09-01 172.16.201.22）：用户填 'Ifmgr' 拉 Schema，设备回
        'invalid-value: The requested schema does not exist'——本机根本没这模块。
        列出所有可用 schema 是一切模块名调试的第一步：H3C 不同型号模块名五花
        八门（Ifmgr / Interface0 / Ifmgr-config / h3c-ifmgr ...），必须以列表为准。
        返回 list（可能为空）；同时刷新内部 version 缓存，一举两得。
        """
        raw = self._rpc('<get><netconf-state><schemas/></netconf-state></get>')
        out = []
        try:
            import xml.etree.ElementTree as ET
            root = ET.fromstring(raw.get("raw", ""))
            for el in root.iter():
                tag = el.tag
                if not (tag.endswith("}schema") or tag == "schema"):
                    continue
                row = {"identifier": "", "version": "", "format": "", "namespace": ""}
                for child in el:
                    ct = child.tag
                    txt = (child.text or "").strip()
                    if ct.endswith("}identifier") or ct == "identifier":
                        row["identifier"] = txt
                    elif ct.endswith("}version") or ct == "version":
                        row["version"] = txt
                    elif ct.endswith("}format") or ct == "format":
                        row["format"] = txt
                    elif ct.endswith("}namespace") or ct == "namespace":
                        row["namespace"] = txt
                if row["identifier"]:
                    # 顺手刷新 version 缓存，避免下次再 RPC
                    if row["version"]:
                        self._schema_version_cache[row["identifier"]] = row["version"]
                    out.append(row)
        finally:
            self._schema_version_cache_fetched = True
        return out

    @staticmethod
    def is_schema_not_exist_error(err):
        """判断 NetconfError 是否为 'The requested schema does not exist'。

        真机教训：H3C get-schema 模块名拼错（这台没 Ifmgr）时回
        invalid-value / data-missing 之类。识别后可提示用户点 '查看 schemas'。
        """
        if not getattr(err, "rpc_errors", None):
            return False
        msgs = []
        for e in err.rpc_errors:
            msgs.append((e.get("error-tag", "") or "").lower())
            msgs.append((e.get("error-message", "") or "").lower())
        joined = " | ".join(msgs)
        return ("schema does not exist" in joined or
                "requested schema" in joined or
                "data-missing" in " ".join(msgs) or
                "invalid-value" in " ".join(msgs))

    def get_netconf_state(self, get_type=None):
        """<get><netconf-state/>：获取 NETCONF 信息。

        get_type: capabilities / datastores / schemas / sessions / statistics
        """
        inner = "<get><filter type='subtree'><netconf-state xmlns='%s'>" % IETF_MONITOR_NS
        if get_type:
            inner += "<%s/>" % _esc(get_type)
        inner += "</netconf-state></filter></get>"
        return self._rpc(inner)

    def raw_rpc(self, inner_xml):
        """发送自定义 <rpc> 内部 XML（无需包 <rpc>/message-id）"""
        return self._rpc(inner_xml)

    def create_subscription(self, stream="NETCONF", filter_xml=None,
                           start_time=None, stop_time=None,
                           on_notification=None, on_error=None, on_state=None):
        """创建事件订阅（RFC 5277 create-subscription）。

        采用【单会话监听模式】：订阅复用已建立的 NETCONF 会话通道，
        create-subscription 之后由后台 reader 线程独占读取通道、解析 <notification>
        并回调 on_notification。订阅期间请勿通过本会话发起其它 RPC
        （GUI 会禁用其它操作按钮，避免通道读取竞争）。

        stream       事件流名称；Syslog 日志事件='NETCONF'，监控事件='NETCONF_MONITOR_EXTENSION'
        filter_xml   可选事件过滤子树（<filter type="subtree">...</filter> 或裸 <event>...</event>）
        start_time / stop_time  可选，订阅起止时间（设备本地时间）
        on_notification(d)  收到事件时回调，d={eventTime, event_xml, event_namespace, raw, stream}
        on_error(e)          出错回调（异常对象）
        on_state(s, msg)     状态变化回调：subscribed / stopped / error
        """
        return NetconfSubscription(self, stream=stream, filter_xml=filter_xml,
                                  start_time=start_time, stop_time=stop_time,
                                  on_notification=on_notification, on_error=on_error,
                                  on_state=on_state)


class NetconfSubscription:
    """NETCONF 事件订阅（RFC 5277），单会话后台监听。

    注意：start() 之后本对象会接管所属 NetconfClient 的通道读取，直到 stop()。
    订阅期间该会话不能并发发起其它 RPC。
    """

    def __init__(self, client, stream="NETCONF", filter_xml=None,
                 start_time=None, stop_time=None,
                 on_notification=None, on_error=None, on_state=None):
        self.client = client
        self.stream = stream or "NETCONF"
        self.filter_xml = filter_xml
        self.start_time = start_time
        self.stop_time = stop_time
        self.on_notification = on_notification or (lambda d: None)
        self.on_error = on_error or (lambda e: None)
        self.on_state = on_state or (lambda s, m: None)
        self._running = False
        self._stopping = False        # 主动停止中（cancel 之后）：EOF/超时不再上报错误
        self._thread = None
        self._pending = {}            # message-id(str) -> {"event": Event, "result": None}
        self._lock = threading.Lock()
        self._prev_timeout = None     # 订阅期间临时设置的 recv 超时原值
        self.count = 0

    # ---------------------------------------------------- 报文拼装
    def _build_create(self):
        inner = '<create-subscription xmlns="%s">' % NOTIFICATION_NS
        inner += "<stream>%s</stream>" % _esc(self.stream)
        if self.filter_xml:
            f = self.filter_xml.strip()
            if not f.startswith("<filter"):
                f = '<filter type="subtree">%s</filter>' % f
            inner += f
        if self.start_time:
            inner += "<startTime>%s</startTime>" % _esc(self.start_time)
        if self.stop_time:
            inner += "<stopTime>%s</stopTime>" % _esc(self.stop_time)
        inner += "</create-subscription>"
        return inner

    def _build_cancel(self):
        return ('<cancel-subscription xmlns="%s">'
                '<stream>%s</stream></cancel-subscription>'
                % (NOTIFICATION_NS, _esc(self.stream)))

    # ---------------------------------------------------- 生命周期
    def start(self):
        """开始订阅：spawn 后台 reader，发送 create-subscription 并等待 ack。"""
        if self._running:
            return
        self._running = True
        self._stopping = False
        # 订阅期间复用主会话通道；设置较短 recv 超时，便于 stop() 后
        # 后台 reader 能及时退出（否则会永久阻塞在“设备暂无数据”的 recv 上，
        # 进而与后续 RPC 抢读同一通道造成报文错乱）。
        self._prev_timeout = self._set_channel_timeout(0.5)
        self._thread = threading.Thread(target=self._reader, name="netconf-sub", daemon=True)
        self._thread.start()
        try:
            reply = self._send_rpc_and_wait(self._build_create())
        except Exception as e:
            self._restore_channel_timeout()
            self._running = False
            self.on_error(e)
            self.on_state("error", "订阅失败：%s" % e)
            return
        if not (isinstance(reply, dict) and reply.get("ok")):
            self._restore_channel_timeout()
            self._running = False
            errs = reply.get("rpc_errors") if isinstance(reply, dict) else None
            self.on_error(NetconfError("事件订阅被设备拒绝", rpc_errors=errs or []))
            self.on_state("error", "订阅被拒绝")
            return
        self.on_state("subscribed", "已订阅事件流 %s" % self.stream)

    def stop(self):
        """停止订阅：发送 cancel-subscription 并结束 reader 线程。"""
        if not self._running:
            return
        self._stopping = True
        try:
            self._send_rpc_and_wait(self._build_cancel(), timeout=10)
        except Exception as e:
            self.on_error(e)
        finally:
            self._running = False
            self._restore_channel_timeout()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        self.on_state("stopped", "已停止订阅（共收到 %d 条事件）" % self.count)

    # ---------------------------------------------------- 通道超时管理
    def _set_channel_timeout(self, t):
        """给底层通道设置 recv 超时（订阅期间用），返回原超时值以便恢复。"""
        ch = self.client.channel
        if ch is None or not hasattr(ch, "settimeout"):
            return None
        try:
            prev = ch.gettimeout() if hasattr(ch, "gettimeout") else None
            ch.settimeout(t)
            return prev
        except Exception:
            return None

    def _restore_channel_timeout(self):
        ch = self.client.channel
        if ch is None or not hasattr(ch, "settimeout"):
            return
        try:
            ch.settimeout(self._prev_timeout)
        except Exception:
            pass

    # ---------------------------------------------------- 后台 reader
    def _reader(self):
        client = self.client
        while self._running or self._pending:
            try:
                text = client._read_message()
            except _RecvTimeout:
                # 通道空闲超时：仅作为“暂无数据”信号。主动停止后直接退出；
                # 仍在订阅则继续循环等待（_running 仍为 True）。
                if not self._running:
                    break
                continue
            except Exception as e:
                # 连接关闭/其它异常：若非主动停止才上报错误
                if not self._stopping:
                    self.on_error(e)
                break
            try:
                root = ET.fromstring(text)
            except ET.ParseError:
                continue
            tag = _local(root.tag)
            if tag == "notification":
                self.count += 1
                self.on_notification(self._parse_notification(root))
            elif tag == "rpc-reply":
                mid = root.get("message-id")
                with self._lock:
                    fut = self._pending.pop(mid, None)
                if fut:
                    try:
                        fut["result"] = client._parse_reply(text)
                    except Exception as e:
                        fut["result"] = e
                    fut["event"].set()
            # 其它元素忽略
        self._running = False

    def _send_rpc_and_wait(self, inner, timeout=30):
        client = self.client
        msg_id = client._next_msg_id()
        fut = {"event": threading.Event(), "result": None}
        with self._lock:
            self._pending[str(msg_id)] = fut
        rpc = '<rpc message-id="%d" xmlns="%s">%s</rpc>' % (msg_id, BASE_NS, inner)
        client._send(rpc)
        if not fut["event"].wait(timeout):
            raise NetconfError("订阅 RPC 超时未收到响应（message-id=%s）" % msg_id)
        r = fut["result"]
        if isinstance(r, Exception):
            raise r
        return r

    @staticmethod
    def _parse_notification(root):
        event_time = None
        event_el = None
        for child in root:
            lt = _local(child.tag)
            if lt == "eventTime":
                event_time = (child.text or "").strip()
            elif lt == "event":
                event_el = child
        event_xml = ""
        event_ns = ""
        if event_el is not None:
            if isinstance(event_el.tag, str) and "}" in event_el.tag:
                event_ns = event_el.tag.split("}", 1)[0][1:]
            event_xml = ET.tostring(event_el, encoding="unicode")
        return {
            "eventTime": event_time,
            "event_xml": event_xml,
            "event_namespace": event_ns,
            "raw": ET.tostring(root, encoding="unicode"),
        }


# ---------------------------------------------------------------- 自检
def _self_test():
    """离线自检：不连设备，验证命名空间、包裹、拼装、帧解析逻辑"""
    ok = 0

    def check(name, cond, extra=""):
        nonlocal ok
        if cond:
            ok += 1
            print("  [OK] %s" % name)
        else:
            print("  [FAIL] %s %s" % (name, extra))
            raise SystemExit(1)

    def _safe_call(fn):
        try:
            fn()
            return True
        except Exception:
            return False

    # 1. 命名空间常量
    check("H3C base 命名空间", H3C_BASE_NS == "http://www.h3c.com/netconf/base:1.0")
    check("IETF base 命名空间", BASE_NS == "urn:ietf:params:xml:ns:netconf:base:1.0")

    # 2. operation 与 count 必须绑不同命名空间（文档里都写作 xc:，最易踩）
    o = op_attr("merge")
    c = h3c_attr("count", 5)
    check("operation 用 nc: 前缀", o == 'nc:operation="merge"', o)
    check("count 用 h3c: 前缀", c == 'h3c:count="5"', c)
    check("两者前缀不同", o.split(":")[0] != c.split(":")[0])

    # 3. 属性转义
    check("属性转义", h3c_attr("filter", 'a<b>&"c"') ==
          'h3c:filter="a&lt;b&gt;&amp;&quot;c&quot;"', h3c_attr("filter", 'a<b>&"c"'))

    # 4. build_subtree：模块 + 表 + 列 + count
    s = build_subtree("Ifmgr", table="Interfaces", columns=["IfIndex", "Name"], count=5)
    check("子树含模块", "<Ifmgr" in s and "</Ifmgr>" in s, s)
    check("子树自声明 h3c 前缀", 'xmlns:h3c="%s"' % H3C_BASE_NS in s, s)
    check("子树含表", "<Interfaces" in s, s)
    check("count 写在表节点上", 'h3c:count="5"' in s and s.index('h3c:count') > s.index("<Interfaces"), s)
    check("子树含列", "<IfIndex/>" in s and "<Name/>" in s, s)

    # 5. build_subtree：子模块链 + valuetype
    s2 = build_subtree("VLAN", table="TrunkInterfaces", columns=["IfIndex"], valuetype="index")
    check("valuetype 属性", 'h3c:valuetype="index"' in s2, s2)

    # 6. build_subtree：无表时 count 落在模块节点
    s3 = build_subtree("Syslog", count=3)
    check("无表时 count 落模块", "<Syslog " in s3 and 'h3c:count="3"' in s3, s3)

    # 7. 共用命名空间：自动包 top（幂等）
    cli = NetconfClient.__new__(NetconfClient)
    cli.specific_namespace = False
    w = cli._wrap_top("<Syslog><LogBuffer/></Syslog>", "config")
    check("共用模式包 top", w.startswith('<top xmlns="http://www.h3c.com/netconf/config:1.0">'), w)
    check("共用模式保留内容", "<Syslog>" in w, w)
    w2 = cli._wrap_top(w, "config")
    check("top 包裹幂等", w2 == w, w2)
    wd = cli._wrap_top("<Syslog/>", "data")
    check("data 命名空间 top", 'http://www.h3c.com/netconf/data:1.0' in wd, wd)
    wa = cli._wrap_top("<Ifmgr/>", "action")
    check("action 命名空间 top", 'http://www.h3c.com/netconf/action:1.0' in wa, wa)

    # 8. 模块专用命名空间：不包 top
    cli.specific_namespace = True
    w3 = cli._wrap_top('<Ifmgr xmlns="http://www.h3c.com/netconf/config:1.0-Ifmgr"/>', "config")
    check("专用模式不包 top", "<top" not in w3 and "config:1.0-Ifmgr" in w3, w3)

    # 9. filter 包裹幂等
    cli.specific_namespace = False
    f = cli._filter_xml("<Syslog/>", "config")
    check("filter 包裹", f.startswith('<filter type="subtree">') and "<top" in f, f)
    f2 = cli._filter_xml(f, "config")
    check("filter 包裹幂等", f2 == f, f2)
    check("空子树返回空串", cli._filter_xml("", "config") == "")

    # 10. 能力驱动默认数据仓
    cli.server_capabilities = [CAP_CANDIDATE, CAP_BASE_1_0]
    check("有 candidate 时默认 candidate", cli.default_datastore() == "candidate")
    cli.server_capabilities = [CAP_WRITABLE_RUNNING, CAP_BASE_1_0]
    check("无 candidate 时默认 running", cli.default_datastore() == "running")
    check("has_candidate 判定", cli.has_candidate is False)

    # 11. H3C 私有能力识别
    cli.server_capabilities = [CAP_BASE_1_0, CAP_WRITABLE_RUNNING, CAP_H3C_EXT,
                               CAP_H3C_XML2CLI,
                               "urn:ietf:params:netconf:capability:notification:1.0"]
    check("识别 H3C 私有能力", cli.h3c_private_capabilities() == [CAP_H3C_EXT, CAP_H3C_XML2CLI],
          cli.h3c_private_capabilities())

    # 12. rpc-error 中文翻译
    e = NetconfError("NETCONF 操作返回错误",
                     rpc_errors=[{"error-tag": "unknown-namespace",
                                  "error-message": "unknown namespace"}])
    d = e.describe()
    check("error-tag 中文翻译", "未知命名空间" in d and "IETF YANG" in d, d)
    e2 = NetconfError("x", rpc_errors=[{"error-tag": "lock-denied"}])
    check("lock-denied 翻译", "加锁失败" in e2.describe(), e2.describe())

    # 13. 帧：1.0 与 1.1
    cli.version = "1.0"
    check("1.0 帧以 EOM 结尾", cli._frame("<rpc/>").endswith(EOM_B))
    cli.version = "1.1"
    payload_demo = "<rpc>abc</rpc>"
    fr = cli._frame(payload_demo)
    check("1.1 帧格式",
          fr == b"\n#" + str(len(payload_demo)).encode() + b"\n" + payload_demo.encode() + b"\n##\n",
          fr)

    # 14. chunked 解析（含跨块边界）
    class FakeChannel:
        def __init__(self, data, step=4):
            self.data = data
            self.step = step
            self.pos = 0

        def recv(self, n):
            if self.pos >= len(self.data):
                return b""
            out = self.data[self.pos:self.pos + self.step]
            self.pos += len(out)
            return out

    payload = b'<rpc-reply message-id="1"><ok/></rpc-reply>'
    chunked = b"\n#" + str(len(payload)).encode() + b"\n" + payload + b"\n##\n"
    for step in (1, 3, 7, 4096):
        cli.channel = FakeChannel(chunked, step)
        cli._buf = b""
        cli.version = "1.1"
        got = cli._read_chunked()
        check("chunked 解析 step=%d" % step, got == payload.decode(), got[:80])

    # 15. EOM 解析（含跨块边界）
    eom_msg = payload + EOM_B + payload + EOM_B
    for step in (1, 5, 4096):
        cli.channel = FakeChannel(eom_msg, step)
        cli._buf = b""
        cli.version = "1.0"
        got1 = cli._read_eom()
        got2 = cli._read_eom()
        check("EOM 解析 step=%d" % step,
              got1 == payload.decode() and got2 == payload.decode(), (got1[:60], got2[:60]))

    # 16. CLI XML 拼装（Execution / Configuration）
    cli.channel = None
    sent = {}

    def fake_rpc(inner, msg_id=None):
        sent["inner"] = inner
        return {"ok": True, "has_data": True, "raw": "", "root": ET.fromstring(
            "<rpc-reply><CLI><Execution>out</Execution></CLI></rpc-reply>"), "data": None}

    cli._rpc = fake_rpc
    cli.cli("display vlan")
    check("CLI Execution 拼装", sent["inner"] ==
          "<CLI><Execution>display vlan</Execution></CLI>", sent["inner"])
    cli.cli(["vlan 3", "name test"], mode="Configuration",
            exec_use_channel="false", error_when_rollback="true")
    exp = ('<CLI><Configuration exec-use-channel="false" error-when-rollback="true">'
           'vlan 3\nname test</Configuration></CLI>')
    check("CLI Configuration 拼装", sent["inner"] == exp, sent["inner"])
    check("CLI 输出提取", cli.cli("display vlan")["text"] == "out")

    try:
        cli.cli("x", mode="Bogus")
        check("CLI mode 校验", False)
    except NetconfError:
        check("CLI mode 校验", True)

    # 17. H3C 私有操作拼装
    cli.cli_save = None
    calls = {}

    def capture_rpc(inner, msg_id=None):
        calls["last"] = inner
        return {"ok": True, "has_data": False, "raw": "", "root": ET.fromstring("<rpc-reply><ok/></rpc-reply>"), "data": None}

    cli._rpc = capture_rpc
    cli.server_capabilities = [CAP_CANDIDATE, CAP_BASE_1_0]
    cli.specific_namespace = False

    cli.save("config.cfg", overwrite=False, binary_only=True)
    check("save 拼装", calls["last"] ==
          '<save OverWrite="false" Binary-only="true"><file>config.cfg</file></save>', calls["last"])

    cli.load("a1.cfg")
    check("load 拼装", calls["last"] == "<load><file>a1.cfg</file></load>", calls["last"])

    cli.rollback(file="1A.cfg")
    check("rollback 文件拼装", calls["last"] == "<rollback><file>1A.cfg</file></rollback>", calls["last"])

    cli.rollback(commit_label="SUPPORT VLAN")
    check("rollback 回滚点拼装", calls["last"] ==
          "<save-point><rollback><commit-label>SUPPORT VLAN</commit-label></rollback></save-point>",
          calls["last"])

    cli.save_point_begin(100)
    check("save-point begin", calls["last"] ==
          "<save-point><begin><confirm-timeout>100</confirm-timeout></begin></save-point>", calls["last"])

    cli.save_point_commit(label="SUPPORT VLAN", comment="vlan 1 to 100")
    check("save-point commit", calls["last"] ==
          "<save-point><commit><label>SUPPORT VLAN</label><comment>vlan 1 to 100</comment></commit></save-point>",
          calls["last"])

    cli.commit(confirmed=True, confirm_timeout=600, persist="test")
    check("commit 试运行", calls["last"] ==
          "<commit><confirmed/><confirm-timeout>600</confirm-timeout><persist>test</persist></commit>",
          calls["last"])

    cli.commit(persist_id="test")
    check("commit 确认运行", calls["last"] == "<commit><persist-id>test</persist-id></commit>", calls["last"])

    cli.copy_config("candidate", "running")
    check("copy-config 方向", calls["last"] ==
          "<copy-config><target><candidate/></target><source><running/></source></copy-config>",
          calls["last"])

    cli.edit_config(config_xml="<Syslog><LogBuffer><BufferSize>512</BufferSize></LogBuffer></Syslog>")
    check("edit-config 自动包 top", '<top xmlns="http://www.h3c.com/netconf/config:1.0">' in calls["last"], calls["last"])
    check("edit-config target=candidate", "<target><candidate/></target>" in calls["last"], calls["last"])

    cli.get_config(subtree="<Syslog/>")
    check("get-config 包 top+filter",
          '<filter type="subtree"><top xmlns="http://www.h3c.com/netconf/config:1.0">' in calls["last"],
          calls["last"])

    cli.get(subtree="<Syslog/>")
    check("get 用 data 命名空间", 'http://www.h3c.com/netconf/data:1.0' in calls["last"], calls["last"])

    cli.action("<Ifmgr><ClearAllIfStatistics><Clear/></ClearAllIfStatistics></Ifmgr>")
    check("action 用 action 命名空间", 'http://www.h3c.com/netconf/action:1.0' in calls["last"], calls["last"])

    # 18. <rpc> 必须同时声明 nc/h3c 前缀：抓 _rpc 实际发出的字节做端到端校验
    cli._rpc = NetconfClient._rpc.__get__(cli)
    sent_bytes = {}

    class CaptureChannel:
        def sendall(self, data):
            sent_bytes["data"] = data

    cli.channel = CaptureChannel()
    cli.version = "1.0"
    cli._msg_id = 0
    cli._read_message = lambda force_eom=False: (
        '<rpc-reply message-id="1" xmlns="%s"><ok/></rpc-reply>' % BASE_NS)
    try:
        cli._rpc("<get/>")
    except NetconfError:
        pass
    raw = sent_bytes.get("data", b"").decode("utf-8")
    check("rpc 声明 IETF 默认命名空间", 'xmlns="%s"' % BASE_NS in raw, raw[:160])
    check("rpc 声明 nc 前缀（operation）", 'xmlns:nc="%s"' % BASE_NS in raw, raw[:160])
    check("rpc 声明 h3c 前缀（count 等）", 'xmlns:h3c="%s"' % H3C_BASE_NS in raw, raw[:160])
    root = ET.fromstring(raw.replace(EOM, ""))
    check("rpc XML 可解析且根元素在 IETF base", root.tag == "{%s}rpc" % BASE_NS, root.tag)

    # 19. 事件订阅（RFC 5277）拼装 + 解析
    sub = NetconfSubscription.__new__(NetconfSubscription)
    sub.stream = "NETCONF"
    sub.filter_xml = None
    sub.start_time = None
    sub.stop_time = None
    c1 = sub._build_create()
    check("create-subscription 命名空间", NOTIFICATION_NS in c1 and "<stream>NETCONF</stream>" in c1, c1)
    check("create-subscription 无 filter 时为裸报文",
          "<create-subscription" in c1 and "<filter" not in c1, c1)
    sub2 = NetconfSubscription.__new__(NetconfSubscription)
    sub2.stream = "NETCONF"
    sub2.filter_xml = '<event xmlns="http://www.h3c.com/netconf/event:1.0"><Code>log</Code></event>'
    sub2.start_time = None
    sub2.stop_time = None
    c2 = sub2._build_create()
    check("create-subscription 自动包 filter", '<filter type="subtree">' in c2 and "log" in c2, c2)
    cancel = sub._build_cancel()
    check("cancel-subscription 拼装",
          '<cancel-subscription xmlns="%s">' % NOTIFICATION_NS in cancel
          and "<stream>NETCONF</stream>" in cancel, cancel)
    # 通知解析
    note_xml = ('<notification xmlns="%s"><eventTime>2019-01-04T12:30:52</eventTime>'
                '<event xmlns="%s"><Code>login</Code></event></notification>'
                % (NOTIFICATION_NS, H3C_EVENT_NS))
    nd = NetconfSubscription._parse_notification(ET.fromstring(note_xml))
    check("notification 解析 eventTime", nd["eventTime"] == "2019-01-04T12:30:52", nd)
    check("notification 解析 event 体",
          "login" in nd["event_xml"] and H3C_EVENT_NS in nd["event_xml"], nd["event_xml"])

    # 19b. 订阅对象生命周期属性/超时管理
    fake_client = type("C", (), {"channel": None})()
    sub3 = NetconfSubscription(fake_client)
    check("订阅对象默认 _stopping=False", sub3._stopping is False)
    check("订阅对象默认 _prev_timeout=None", sub3._prev_timeout is None)
    check("无通道时 _set_channel_timeout 返回 None", sub3._set_channel_timeout(0.5) is None)
    check("无通道时 _restore_channel_timeout 不报错", _safe_call(sub3._restore_channel_timeout))

    print("\n自检通过：%d 项" % ok)


if __name__ == "__main__":
    print("HAS_PARAMIKO:", HAS_PARAMIKO)
    print("client capabilities:")
    for c in CLIENT_CAPABILITIES:
        print("   ", c)
    print("帧：1.0=%r  1.1=chunked" % EOM)
    _self_test()
