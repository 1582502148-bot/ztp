# -*- coding: utf-8 -*-
"""WebSocket 广播层：bus 事件通往前端 / 独立日志窗口的唯一出口。

协议
----
  服务端 → 客户端：
    {"type":"snapshot","ts":...,"logs":[...],"events":[...]}   连上立刻推，重建页面用
    {"type":"events","ts":...,"items":[event,...]}            增量，100ms 合并一批
    {"type":"pong","ts":...}
  客户端 → 服务端：
    {"type":"ping"}
    {"type":"subscribe","topics":["tftp.*","log"]}            只收匹配 topic；省略=全收

为什么要合并
------------
  TFTP 传输时会连续喷日志，逐条 send 会把事件循环打满；收集 100ms 后打包成一批，
  前端一个 tick 内批量渲染即可，顺序仍由 bus 的 seq 保证。
"""

import asyncio
import json
import threading
import time

from bus import bus


def _match(sub_topic, topic):
    if not sub_topic or sub_topic == '*':
        return True
    if sub_topic.endswith('*'):
        return topic.startswith(sub_topic[:-1])
    return sub_topic == topic


class WSManager(object):
    """管理所有 WS 连接 + 把 bus 事件批量推给它们。"""

    def __init__(self, interval=0.1, max_batch=200):
        self._interval = interval
        self._max_batch = max_batch
        self._clients = {}          # id(ws) -> {'ws': ws, 'topics': None|[...]}
        self._pending = []
        self._lock = threading.Lock()
        self._task = None
        self._token = bus.subscribe('*', self._on_event)

    # ---------------------------------------------------------------- 生命周期
    def start(self, loop):
        self._task = loop.create_task(self._broadcast_loop())

    def stop(self):
        try:
            bus.unsubscribe(self._token)
        except Exception:
            pass
        if self._task is not None:
            self._task.cancel()
            self._task = None

    def count(self):
        return len(self._clients)

    # ---------------------------------------------------------------- bus 收集
    def _on_event(self, ev):
        with self._lock:
            self._pending.append(ev)
            if len(self._pending) > 4000:            # 前端长时间断开时只保留最近的
                self._pending = self._pending[-1000:]

    # ---------------------------------------------------------------- 广播
    async def _broadcast_loop(self):
        while True:
            await asyncio.sleep(self._interval)
            with self._lock:
                items, self._pending = self._pending, []
            if not items or not self._clients:
                continue
            if len(items) > self._max_batch:
                items = items[-self._max_batch:]
            for cid, client in list(self._clients.items()):
                topics = client.get('topics')
                if topics:
                    sub = [e for e in items if any(_match(t, e.get('topic', '')) for t in topics)]
                else:
                    sub = items
                if not sub:
                    continue
                try:
                    await client['ws'].send_text(json.dumps(
                        {'type': 'events', 'ts': time.time(), 'items': sub},
                        ensure_ascii=False, default=str))
                except Exception:
                    self._clients.pop(cid, None)

    # ---------------------------------------------------------------- 单连接
    async def handle(self, ws, topics=None):
        await ws.accept()
        cid = id(ws)
        self._clients[cid] = {'ws': ws, 'topics': topics}
        try:
            snap = bus.snapshot()
            await ws.send_text(json.dumps({
                'type': 'snapshot', 'ts': time.time(),
                'logs': snap.get('logs', []), 'events': snap.get('events', []),
            }, ensure_ascii=False, default=str))
        except Exception:
            pass
        try:
            while True:
                raw = await ws.receive_text()
                try:
                    msg = json.loads(raw)
                except Exception:
                    continue
                kind = (msg or {}).get('type')
                if kind == 'ping':
                    try:
                        await ws.send_text(json.dumps({'type': 'pong', 'ts': time.time()}))
                    except Exception:
                        break
                elif kind == 'subscribe':
                    topics = msg.get('topics') or None
                    self._clients[cid] = {'ws': ws, 'topics': topics}
        except Exception:
            pass
        finally:
            self._clients.pop(cid, None)
