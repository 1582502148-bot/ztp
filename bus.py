# -*- coding: utf-8 -*-
"""ZTP 进程内事件总线（v1 Tk 界面与 v2 WebSocket 前端共用的唯一事件出口）

为什么需要它
------------
v1 里 TFTP/DHCP 服务用 self.app.log_message() 直接戳 Tk 控件，业务和界面长在一起；
v2 换 Vue 前端后，同一批事件要改成走 WebSocket 广播。把「谁发事件」和「谁接收」拆到
这一层，业务代码一行不改就能同时喂 Tk 界面和浏览器。

事件结构（v2 的 WS 协议直接照抄，不要另起一套）
------------------------------------------------
    {topic, type, ts, seq, source, payload}

topic 按「域.动作」小写点分命名，已用到的：
    log                     文本日志          payload={level, text}
    tftp.transfer_start     开始传输          payload={client, filename, filesize, blksize}
    tftp.transfer           一次传输结束      payload=与 logs/tftp_transfers.log 同结构
    tftp.config_downloaded  配置被设备拉走    payload={filename}（自动回采触发点）
    dhcp.offer/ack/nak/inform                payload={mac, ip, state[, lease_time]}

约定
----
  · payload 必须是可 JSON 序列化的 dict（v2 直接 json.dumps 推前端）。
  · 订阅者抛异常一律吞掉：一个订阅者出错不能影响服务线程主逻辑。
  · 日志额外进环形缓冲（recent_logs），供刷新页面/独立窗口重建时回放。
  · 只依赖标准库，不 import tkinter，也不 import 业务模块（避免循环依赖）。
"""

import threading
import time
from collections import deque

LEVELS = ('DEBUG', 'INFO', 'WARN', 'ERROR')


class EventBus:
    """线程安全的最小事件总线：订阅 / 广播 / 回放。"""

    def __init__(self, capacity=1000):
        self._lock = threading.RLock()
        self._subs = []                          # [(token, topic, handler)]
        self._token = 0
        self._seq = 0
        self._logs = deque(maxlen=capacity)      # 最近日志事件
        self._events = deque(maxlen=capacity)    # 最近结构化事件（不含 log）

    # ---------- 订阅 ----------
    def subscribe(self, topic, handler):
        """订阅 topic（支持 'tftp.*' 前缀与 '*' 全量），返回可用于退订的 token。"""
        with self._lock:
            self._token += 1
            self._subs.append((self._token, topic, handler))
            return self._token

    def unsubscribe(self, token):
        with self._lock:
            self._subs = [s for s in self._subs if s[0] != token]

    # ---------- 广播 ----------
    def emit(self, topic, payload=None, source=''):
        """广播事件，返回实际投递的订阅者数量（0 表示没人接）。"""
        ev = self._make(topic, payload, source)
        with self._lock:
            if topic == 'log':
                self._logs.append(ev)
            else:
                self._events.append(ev)
            targets = [h for (_t, tp, h) in self._subs if self._match(tp, topic)]
        for h in targets:
            try:
                h(ev)
            except Exception:
                pass
        return len(targets)

    def log(self, level, text, source=''):
        """发一条文本日志；返回 True 表示至少有一个订阅者接住了。"""
        payload = {'level': (level or 'INFO').upper(), 'text': text}
        return self.emit('log', payload, source=source) > 0

    # ---------- 回放 ----------
    def recent_logs(self, n=200):
        with self._lock:
            items = list(self._logs)
        return items[-n:] if n else items

    def recent_events(self, topic=None, n=200):
        with self._lock:
            items = [e for e in self._events if topic is None or self._match(topic, e['topic'])]
        return items[-n:] if n else items

    def snapshot(self):
        """v2 前端首次连上 WS 时的一次性快照，避免刷新后日志/事件区空白。"""
        return {'logs': self.recent_logs(300), 'events': self.recent_events(None, 300)}

    def clear(self):
        with self._lock:
            self._logs.clear()
            self._events.clear()

    # ---------- 内部 ----------
    @staticmethod
    def _match(sub_topic, topic):
        if not sub_topic or sub_topic == '*':
            return True
        if sub_topic.endswith('*'):
            return topic.startswith(sub_topic[:-1])
        return sub_topic == topic

    def _make(self, topic, payload, source):
        with self._lock:
            self._seq += 1
            seq = self._seq
        return {
            'topic': topic,
            'type': topic,
            'ts': time.time(),
            'seq': seq,
            'source': source or '',
            'payload': payload if isinstance(payload, dict) else {'value': payload},
        }


# 进程级单例：服务层 / GUI / v2 WebSocket 全部共用这一个
bus = EventBus()
