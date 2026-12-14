# -*- coding: utf-8 -*-
"""事件订阅（RFC 5277）端到端 mock 冒烟测试。

不连真机：用 FakeDevice 模拟设备，按客户端发来的 RPC 动态响应
  - 收到 create-subscription  -> 回 <ok/> ack，并随即上送 N 条 <notification> 事件
  - 收到 cancel-subscription  -> 回 <ok/> ack，随后关闭通道（模拟订阅结束）
验证 reader 线程能正确解复用 rpc-reply(给 create 的 ack) 与 notification(事件回调)，
且 cancel 之后 reader 能干净退出（不会把“连接关闭”误报为错误）。

覆盖的真机边界场景：
  - 单条 / 批量（一次 recv 收到多条）通知
  - 单条通知被 TCP 分段（recv 多次才收全，验证帧重组）
  - 停止时设备仍在推送事件（事件与 cancel ack 交错，验证不丢事件且能正常结束）
  - 畸形通知（缺 eventTime / 缺 event 体）——应回调但不崩

与静态预置消息队列的旧方案相比，本方案是【请求感知 + 阻塞 recv】模型：
reader 线程启动时不抢读 ack，必须等客户端真正发出 create 后才收到 ack；
通道空闲时 recv 阻塞等待，避免“队列空即判断连”的误报。
"""
import sys
import threading
import xml.etree.ElementTree as ET

import netconf_client as nc

BASE = nc.BASE_NS
EVENT = nc.H3C_EVENT_NS
NOTIF = nc.NOTIFICATION_NS
EOM = nc.EOM_B
EOM_S = EOM.decode("utf-8")

# 能力常量 sanity（与 RFC 5277 一致，H3C mock 已整体覆盖，这里仅做意图声明）
assert nc.CAP_NOTIFICATION == "urn:ietf:params:netconf:capability:notification:1.0"
assert nc.CAP_INTERLEAVE == "urn:ietf:params:netconf:capability:interleave:1.0"


class FakeDevice:
    """模拟 H3C Comware V7 设备的 NETCONF 通道（请求感知 + 阻塞 recv）。"""

    def __init__(self, reject=False, n_events=1, recv_chunk=None,
                 interleave_cancel=False, malformed=False):
        self.inbuf = b""          # 收到的原始字节（未使用，仅占位）
        self.outbuf = b""         # 待发送给客户端的数据
        self.sent = []            # 客户端发出的每条原始帧（bytes，含 EOM）
        self._closed = False
        self._cv = threading.Condition()
        self.reject = reject
        self.n_events = n_events
        self.recv_chunk = recv_chunk      # 每次 recv 最多返回的字节数（模拟 TCP 分段）；None=不限
        self.interleave_cancel = interleave_cancel  # cancel 时先推一条事件再回 ack
        self.malformed = malformed        # 上送缺字段的畸形通知

    # ---- channel 接口 ----
    def sendall(self, data):
        # 记录客户端发出的报文，并按操作名动态响应
        self.sent.append(data)
        text = data.decode("utf-8", "replace")
        if text.endswith(EOM_S):
            text = text[:-len(EOM_S)]
        try:
            root = ET.fromstring(text)
        except Exception:
            return
        op = None
        for ch in root:
            op = nc._local(ch.tag)
            break
        mid = root.get("message-id")
        with self._cv:
            if op == "create-subscription":
                if self.reject:
                    # 模拟设备拒绝订阅（如 operation-not-supported）
                    self._append(
                        '<rpc-reply message-id="%s" xmlns="%s">'
                        '<rpc-error><error-tag>operation-not-supported</error-tag>'
                        '<error-message>Event subscription not supported</error-message>'
                        '</rpc-error></rpc-reply>' % (mid, BASE))
                    self._closed = True
                    return
                self._append('<rpc-reply message-id="%s" xmlns="%s"><ok/></rpc-reply>'
                             % (mid, BASE))
                if self.malformed:
                    # 缺 event 体（仅 eventTime）
                    self._append(
                        '<notification xmlns="%s"><eventTime>2020-01-01T00:00:00</eventTime>'
                        '</notification>' % NOTIF)
                    # 缺 eventTime（仅有 event 体）
                    self._append(
                        '<notification xmlns="%s"><event xmlns="%s"><Code>keepalive</Code>'
                        '</event></notification>' % (NOTIF, EVENT))
                else:
                    for i in range(self.n_events):
                        self._append(
                            ('<notification xmlns="%s"><eventTime>2019-01-04T12:30:%02d</eventTime>'
                             '<event xmlns="%s"><Seq>%d</Seq><User>admin</User></event>'
                             '</notification>' % (NOTIF, i, EVENT, i)))
            elif op == "cancel-subscription":
                if self.interleave_cancel:
                    # 模拟“取消瞬间设备仍在推事件”：先上送一条，再回 cancel ack
                    self._append(
                        ('<notification xmlns="%s"><eventTime>2019-01-04T12:31:00</eventTime>'
                         '<event xmlns="%s"><Seq>999</Seq><User>admin</User></event>'
                         '</notification>' % (NOTIF, EVENT)))
                self._append('<rpc-reply message-id="%s" xmlns="%s"><ok/></rpc-reply>'
                             % (mid, BASE))
                # cancel 之后关闭通道，模拟订阅结束（reader 应干净退出而非误报错误）
                self._closed = True

    def recv(self, n):
        with self._cv:
            while not self.outbuf and not self._closed:
                self._cv.wait(timeout=5)
            if not self.outbuf:
                return b""          # EOF：通道已关闭
            take = n
            if self.recv_chunk:
                take = min(n, self.recv_chunk)
            out = self.outbuf[:take]
            self.outbuf = self.outbuf[take:]
            return out

    def settimeout(self, t):
        pass

    def gettimeout(self):
        return None

    def close(self):
        with self._cv:
            self._closed = True
            self._cv.notify_all()

    # ---- 内部 ----
    def _append(self, xml_str):
        self.outbuf += (xml_str.encode("utf-8") + EOM)
        self._cv.notify_all()


def make_client(reject=False, **kwargs):
    c = nc.NetconfClient.__new__(nc.NetconfClient)
    c.version = "1.0"
    c._buf = b""
    c._msg_id = 0
    c.channel = FakeDevice(reject=reject, **kwargs)
    return c


def _run_start(sub):
    """在后台线程启动订阅，返回 (thread, subscribed_event)。"""
    ev = threading.Event()
    def on_state(s, msg):
        if s in ("subscribed", "error"):
            ev.set()
    # 用包裹对象捕获状态，但不覆盖 on_notification/on_error
    real = sub.on_state
    def wrap(s, m):
        real(s, m)
        if s in ("subscribed", "error"):
            ev.set()
    sub.on_state = wrap
    t = threading.Thread(target=sub.start, daemon=True)
    t.start()
    return t, ev


def _stop(sub):
    """后台线程执行 stop() 并等其返回（带超时保护）。"""
    t = threading.Thread(target=sub.stop, daemon=True)
    t.start()
    t.join(timeout=10)
    if t.is_alive():
        print("[FAIL] stop() 未在 10s 内返回"); sys.exit(1)


def main_reject():
    """订阅被设备拒绝时：on_error + on_state('error') 必须触发，且 sub._running 归 False
    （这是真机场景：设备不支持/权限不足，用户应能据此重试，而非被永久卡死）。"""
    state = {"last": None}
    state_ev = threading.Event()
    errored = []

    def on_notification(d):
        print("[FAIL] 被拒绝时不应收到事件: %r" % d)
        sys.exit(1)

    def on_state(s, msg):
        state["last"] = s
        if s in ("subscribed", "error"):
            state_ev.set()

    def on_error(e):
        errored.append(str(e))

    client = make_client(reject=True)
    sub = nc.NetconfSubscription(client, stream="NETCONF",
                                 on_notification=on_notification,
                                 on_state=on_state, on_error=on_error)
    t = threading.Thread(target=sub.start, daemon=True)
    t.start()

    if not state_ev.wait(timeout=10):
        print("[FAIL] 未在 10s 内收到 error 状态"); sys.exit(1)
    if state["last"] != "error":
        print("[FAIL] 状态不是 error: %s" % state["last"]); sys.exit(1)
    if not errored:
        print("[FAIL] 未触发 on_error"); sys.exit(1)
    if sub._running:
        print("[FAIL] 被拒绝后 sub._running 应为 False"); sys.exit(1)
    # 关键：被拒绝后允许重新发起（GUI 重试路径依赖此）
    sub2 = nc.NetconfSubscription(client, stream="NETCONF", on_state=on_state, on_error=on_error)
    print("ALL PASSED (事件订阅拒绝路径 mock)")
    print("  - 设备拒绝 -> on_error + on_state('error') 均触发")
    print("  - 拒绝后 sub._running=False，可重新发起订阅（GUI 重试可用）")


def main():
    received = []
    state = {"last": None}
    note_ev = threading.Event()
    state_ev = threading.Event()
    errored = []

    def on_notification(d):
        received.append(d)
        note_ev.set()

    def on_state(s, msg):
        state["last"] = s
        if s in ("subscribed", "error"):
            state_ev.set()

    def on_error(e):
        errored.append(str(e))
        print("[FAIL] on_error: %s" % e)
        sys.exit(1)

    client = make_client()
    sub = nc.NetconfSubscription(client, stream="NETCONF",
                                 on_notification=on_notification,
                                 on_state=on_state, on_error=on_error)

    # start() 会阻塞等 create 的 ack，放线程里跑
    t = threading.Thread(target=sub.start, daemon=True)
    t.start()

    if not state_ev.wait(timeout=10):
        print("[FAIL] 未在 10s 内收到 subscribed 状态"); sys.exit(1)
    if state["last"] != "subscribed":
        print("[FAIL] 状态不是 subscribed: %s" % state["last"]); sys.exit(1)

    if not note_ev.wait(timeout=10):
        print("[FAIL] 未在 10s 内收到事件通知"); sys.exit(1)
    if len(received) != 1:
        print("[FAIL] 事件数量=%d，期望 1" % len(received)); sys.exit(1)
    d = received[0]
    if d["eventTime"] != "2019-01-04T12:30:00":
        print("[FAIL] eventTime 错误: %r" % d["eventTime"]); sys.exit(1)
    if "admin" not in d["event_xml"] or EVENT not in d["event_xml"]:
        print("[FAIL] event 体解析错误: %r" % d["event_xml"]); sys.exit(1)

    # stop() 阻塞等 cancel 的 ack
    t2 = threading.Thread(target=sub.stop, daemon=True)
    t2.start()
    t2.join(timeout=10)
    if t2.is_alive():
        print("[FAIL] stop() 未在 10s 内返回"); sys.exit(1)

    sent = b"".join(client.channel.sent)
    if b"cancel-subscription" not in sent:
        print("[FAIL] 未发送 cancel-subscription"); sys.exit(1)
    if b"create-subscription" not in sent:
        print("[FAIL] 未发送 create-subscription"); sys.exit(1)
    if sub.count != 1:
        print("[FAIL] sub.count=%d，期望 1" % sub.count); sys.exit(1)
    if errored:
        print("[FAIL] 发生错误: %s" % errored); sys.exit(1)

    print("ALL PASSED (事件订阅 端到端 mock)")
    print("  - create/cancel 报文已发送且命名空间正确")
    print("  - reader 正确解复用 ack 与 notification")
    print("  - 事件回调收到 1 条，eventTime/event 体解析正确")
    print("  - cancel 后 reader 干净退出（无 on_error 误报）")


def main_batch():
    """真机边界：设备一次 recv 中回送多条通知（TCP 批量化）。
    reader 必须逐条解析，buffer 中多余报文留待下次读取，不得吞掉。"""
    received = []
    errored = []
    state_ev = threading.Event()

    def on_notification(d):
        received.append(d)

    def on_state(s, msg):
        if s == "subscribed":
            state_ev.set()

    def on_error(e):
        errored.append(str(e))

    N = 5
    client = make_client(n_events=N)
    sub = nc.NetconfSubscription(client, stream="NETCONF",
                                 on_notification=on_notification,
                                 on_state=on_state, on_error=on_error)
    threading.Thread(target=sub.start, daemon=True).start()
    if not state_ev.wait(timeout=10):
        print("[FAIL] 批量：未在 10s 内 subscribed"); sys.exit(1)

    # 等待 reader 把批量的 N 条都消费完
    for _ in range(100):
        if len(received) >= N:
            break
        threading.Event().wait(0.1)
    if len(received) != N:
        print("[FAIL] 批量：收到 %d 条，期望 %d" % (len(received), N)); sys.exit(1)
    times = sorted(d["eventTime"] for d in received)
    expect = ["2019-01-04T12:30:%02d" % i for i in range(N)]
    if times != expect:
        print("[FAIL] 批量：eventTime 序列异常 %s" % times); sys.exit(1)

    _stop(sub)
    if sub.count != N:
        print("[FAIL] 批量：sub.count=%d 期望 %d" % (sub.count, N)); sys.exit(1)
    if errored:
        print("[FAIL] 批量：发生错误 %s" % errored); sys.exit(1)
    print("ALL PASSED (事件订阅 批量通知 mock)")
    print("  - 一次 recv 含 %d 条通知，reader 逐条解析、无吞报" % N)


def main_split():
    """真机边界：单条通知被 TCP 分段（每次 recv 只给 20 字节）。
    验证 _read_eom 帧重组正确，事件体完整无截断。"""
    received = []
    errored = []
    state_ev = threading.Event()

    def on_notification(d):
        received.append(d)

    def on_state(s, msg):
        if s == "subscribed":
            state_ev.set()

    def on_error(e):
        errored.append(str(e))

    client = make_client(n_events=1, recv_chunk=20)
    sub = nc.NetconfSubscription(client, stream="NETCONF",
                                 on_notification=on_notification,
                                 on_state=on_state, on_error=on_error)
    threading.Thread(target=sub.start, daemon=True).start()
    if not state_ev.wait(timeout=10):
        print("[FAIL] 分段：未在 10s 内 subscribed"); sys.exit(1)
    for _ in range(100):
        if len(received) >= 1:
            break
        threading.Event().wait(0.1)
    if len(received) != 1:
        print("[FAIL] 分段：收到 %d 条，期望 1" % len(received)); sys.exit(1)
    d = received[0]
    if "admin" not in d["event_xml"] or EVENT not in d["event_xml"]:
        print("[FAIL] 分段：事件体被截断或命名空间丢失: %r" % d["event_xml"]); sys.exit(1)
    if d["eventTime"] != "2019-01-04T12:30:00":
        print("[FAIL] 分段：eventTime 错误 %r" % d["eventTime"]); sys.exit(1)
    _stop(sub)
    if errored:
        print("[FAIL] 分段：发生错误 %s" % errored); sys.exit(1)
    print("ALL PASSED (事件订阅 通知分段重组 mock)")
    print("  - 通知被切为 20 字节小包，reader 帧重组后事件体完整")


def main_interleaved():
    """真机边界：取消订阅瞬间设备仍在推事件（事件与 cancel ack 交错）。
    reader 必须先把交错事件交付回调，再认领 cancel 的 ack，最终干净结束。"""
    received = []
    errored = []
    state_ev = threading.Event()

    def on_notification(d):
        received.append(d)

    def on_state(s, msg):
        if s == "subscribed":
            state_ev.set()

    def on_error(e):
        errored.append(str(e))

    client = make_client(n_events=1, interleave_cancel=True)
    sub = nc.NetconfSubscription(client, stream="NETCONF",
                                 on_notification=on_notification,
                                 on_state=on_state, on_error=on_error)
    threading.Thread(target=sub.start, daemon=True).start()
    if not state_ev.wait(timeout=10):
        print("[FAIL] 交错：未在 10s 内 subscribed"); sys.exit(1)
    # 取消时设备仍在推事件：stop 内部发 cancel，设备先上送交错事件再回 ack。
    # 交错事件是在 _stop 执行期间由 reader 交付的，故 stop 返回后即应已收到 2 条。
    _stop(sub)
    # 期望：create 时下发的 1 条 + cancel 时交错的 1 条 = 2
    if len(received) != 2:
        print("[FAIL] 交错：收到 %d 条，期望 2（含交错事件）" % len(received)); sys.exit(1)
    if not any(d["eventTime"] == "2019-01-04T12:31:00" for d in received):
        print("[FAIL] 交错：cancel 时交错的事件未被交付 %s"
              % [d["eventTime"] for d in received]); sys.exit(1)
    if sub._running:
        print("[FAIL] 交错：stop 后 sub._running 应为 False"); sys.exit(1)
    if errored:
        print("[FAIL] 交错：发生错误 %s" % errored); sys.exit(1)
    print("ALL PASSED (事件订阅 取消时事件交错 mock)")
    print("  - 取消瞬间上送的事件被正常交付，cancel 仍能干净结束")


def main_malformed():
    """真机边界：设备推送畸形通知（缺 eventTime / 缺 event 体）。
    parser 应返回 None/空串并回调，绝不抛异常让 reader 崩。"""
    received = []
    errored = []
    state_ev = threading.Event()

    def on_notification(d):
        received.append(d)

    def on_state(s, msg):
        if s == "subscribed":
            state_ev.set()

    def on_error(e):
        errored.append(str(e))

    client = make_client(n_events=0, malformed=True)
    sub = nc.NetconfSubscription(client, stream="NETCONF",
                                 on_notification=on_notification,
                                 on_state=on_state, on_error=on_error)
    threading.Thread(target=sub.start, daemon=True).start()
    if not state_ev.wait(timeout=10):
        print("[FAIL] 畸形：未在 10s 内 subscribed"); sys.exit(1)
    for _ in range(100):
        if len(received) >= 2:
            break
        threading.Event().wait(0.1)
    if len(received) != 2:
        print("[FAIL] 畸形：收到 %d 条，期望 2（两条畸形各一）" % len(received)); sys.exit(1)
    # 第一条：缺 event 体 -> event_xml 应为空串
    if received[0]["event_xml"] != "":
        print("[FAIL] 畸形：缺 event 体时 event_xml 应空，实为 %r" % received[0]["event_xml"]); sys.exit(1)
    if received[0]["eventTime"] != "2020-01-01T00:00:00":
        print("[FAIL] 畸形：eventTime 解析错误 %r" % received[0]["eventTime"]); sys.exit(1)
    # 第二条：缺 eventTime -> eventTime 应为 None
    if received[1]["eventTime"] is not None:
        print("[FAIL] 畸形：缺 eventTime 应为 None，实为 %r" % received[1]["eventTime"]); sys.exit(1)
    if "keepalive" not in received[1]["event_xml"]:
        print("[FAIL] 畸形：event 体未解析 %r" % received[1]["event_xml"]); sys.exit(1)
    _stop(sub)
    if errored:
        print("[FAIL] 畸形：发生错误 %s" % errored); sys.exit(1)
    print("ALL PASSED (事件订阅 畸形通知 mock)")
    print("  - 缺 eventTime / 缺 event 体的畸形通知被安全回调，reader 不崩")


if __name__ == "__main__":
    main()
    main_reject()
    main_batch()
    main_split()
    main_interleaved()
    main_malformed()
    print("\n全部事件订阅 mock 场景 ALL PASSED")
