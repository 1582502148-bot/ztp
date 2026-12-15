# -*- coding: utf-8 -*-
"""DHCP 会话追踪器：订阅 bus 的 dhcp.* 事件，维护租约时间与报文流水。

为什么不直接读 ZTPDHCPService.leases
------------------------------------
  服务里只有 mac->ip（v1 行为不变，不给它加状态），没有 ACK 时间，无法做租约倒计时；
  页面刷新后前端的内存也会丢。把「时间维度」放在这个独立订阅者里：
    · sessions：mac -> {mac, ip, state, ts, lease_time}（ACK 时间由本模块盖戳）
    · packets ：最近 N 条 OFFER/ACK/NAK/INFORM，供页面刷新后回放报文流
  服务本身一行不改，v1 的 Tk 界面行为不受影响。
"""

import threading
import time
from collections import deque

from bus import bus


class DHCPTracker(object):
    def __init__(self, capacity=200):
        self._lock = threading.Lock()
        self._sessions = {}
        self._packets = deque(maxlen=capacity)
        self._token = bus.subscribe('dhcp.*', self._on_event)

    def stop(self):
        try:
            bus.unsubscribe(self._token)
        except Exception:
            pass

    def _on_event(self, ev):
        payload = ev.get('payload') or {}
        mac = (payload.get('mac') or '').upper()
        if not mac:
            return
        topic = ev.get('topic') or ''
        state = (payload.get('state') or topic.split('.')[-1]).upper()
        ts = ev.get('ts') or time.time()
        with self._lock:
            sess = self._sessions.setdefault(mac, {'mac': mac, 'ip': '', 'state': '', 'ts': ts})
            sess['state'] = state
            sess['ts'] = ts
            if payload.get('ip'):
                sess['ip'] = payload['ip']
            if payload.get('lease_time'):
                sess['lease_time'] = int(payload['lease_time'])
            self._packets.append({
                'ts': ts, 'mac': mac, 'ip': sess.get('ip') or '',
                'state': state, 'topic': topic,
            })

    def sessions(self, default_lease=3600):
        """租约列表（按最近活动排序），带服务端算好的剩余秒数。"""
        now = time.time()
        with self._lock:
            items = [dict(s) for s in self._sessions.values()]
        for s in items:
            lease = int(s.get('lease_time') or default_lease)
            s['lease_time'] = lease
            s['remaining'] = max(0, int(lease - (now - (s.get('ts') or now))))
            s['expired'] = s['remaining'] <= 0
        items.sort(key=lambda s: s.get('ts') or 0, reverse=True)
        return items

    def packets(self, n=120):
        with self._lock:
            items = list(self._packets)
        return items[-n:]

    def clear(self):
        with self._lock:
            self._sessions.clear()
            self._packets.clear()
