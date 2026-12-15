# -*- coding: utf-8 -*-
"""NETCONF 会话管理（v2）：单会话 + 操作历史 + 报文工作区数据。

约束
----
  · 复用自研 netconf_client（paramiko），不引入 ncclient；
  · 密码只活在内存里，任何 status/history 都不回传；
  · 所有公开方法都是同步阻塞——API 层必须 run_in_threadpool 调用，
    否则会卡住 uvicorn 事件循环、拖死 TFTP/DHCP 的 WS 推送；
  · 操作历史记录原始收发报文（last_request + 返回值的 raw），供右侧 Monaco 工作区展示。
"""

import threading
import time
from collections import deque

from bus import bus
from netconf_client import NetconfClient, NetconfError


class NetconfSession(object):
    def __init__(self):
        self._lock = threading.RLock()
        self.client = None
        self.subscription = None
        self.hello_client = ''
        self.history = deque(maxlen=120)
        self.conn = {}

    # ------------------------------------------------------------------ 状态
    def status(self):
        c = self.client
        connected = bool(c and getattr(c, 'connected', False))
        return {
            'connected': connected,
            'host': self.conn.get('host', ''),
            'port': self.conn.get('port', 830),
            'username': self.conn.get('username', ''),
            'capabilities': list(getattr(c, 'server_capabilities', []) or []) if connected else [],
            'has_candidate': bool(c and connected and c.has_candidate()),
            'has_writable_running': bool(c and connected and c.has_writable_running()),
            'subscribing': self.subscription is not None,
            'hello_client': self.hello_client,
            'history': list(self.history)[-40:],
        }

    def _record(self, op, request, reply, ok, error=''):
        self.history.append({
            'ts': time.time(), 'op': op, 'ok': ok,
            'request': (request or '')[:200000], 'reply': (reply or '')[:400000],
            'error': error,
        })

    # ------------------------------------------------------------------ 连接
    def connect(self, host, port=830, username='', password='', timeout=15):
        with self._lock:
            self.close()
            if not host:
                return {'ok': False, 'message': '请填写设备地址'}
            try:
                client = NetconfClient(host, port=int(port or 830), username=username,
                                       password=password, timeout=int(timeout or 15))
                client.connect()
            except Exception as e:
                return {'ok': False, 'message': '连接失败：%s' % e}
            self.client = client
            self.conn = {'host': host, 'port': int(port or 830), 'username': username}
            self.hello_client = client.last_request or ''
            self._record('connect', self.hello_client,
                         '连接成功，协商到 %d 条设备能力' % len(getattr(client, 'server_capabilities', []) or []), True)
            bus.log('INFO', '[NETCONF] 已连接 %s:%s（%d 条能力）'
                    % (host, port, len(getattr(client, 'server_capabilities', []) or [])), source='NETCONF')
            return {'ok': True, 'message': '已连接 %s:%s' % (host, port), 'status': self.status()}

    def close(self):
        with self._lock:
            if self.subscription is not None:
                try:
                    self.subscription.stop()
                except Exception:
                    pass
                self.subscription = None
            if self.client is not None:
                try:
                    self.client.close()
                except Exception:
                    pass
                self.client = None
            self.conn = {}

    def _require(self):
        if not self.client or not getattr(self.client, 'connected', False):
            raise NetconfError('尚未连接设备——请先在顶部连接栏建立会话')
        return self.client

    # ------------------------------------------------------------------ 操作分发
    def call(self, op, params=None):
        """统一操作入口：op 为白名单动作名，params 为参数 dict。"""
        params = params or {}
        with self._lock:
            try:
                client = self._require()
            except Exception as e:
                return {'ok': False, 'message': str(e)}
            fn = {
                'get': lambda: client.get(params.get('subtree') or None),
                'get_bulk': lambda: client.get_bulk(params.get('subtree') or None),
                'get_config': lambda: client.get_config(params.get('source') or None,
                                                        params.get('subtree') or None),
                'get_bulk_config': lambda: client.get_bulk_config(params.get('source') or None,
                                                                  params.get('subtree') or None),
                'edit_config': lambda: client.edit_config(params.get('target') or None,
                                                          params.get('config_xml') or ''),
                'cli_exec': lambda: client.cli_exec(params.get('commands') or []),
                'cli_config': lambda: client.cli_config(params.get('commands') or []),
                'save': lambda: client.save(params.get('file') or None),
                'rollback': lambda: client.rollback(params.get('file') or None),
                'copy_config': lambda: client.copy_config(params.get('target') or 'running',
                                                          params.get('source') or 'candidate'),
                'lock': lambda: client.lock(params.get('target') or None),
                'unlock': lambda: client.unlock(params.get('target') or None),
                'commit': lambda: client.commit(),
                'discard_changes': lambda: client.discard_changes(),
                'validate': lambda: client.validate(params.get('source') or None),
                'raw_rpc': lambda: client.raw_rpc(params.get('rpc') or ''),
            }.get(op)
            if fn is None:
                return {'ok': False, 'message': '未知操作：%s' % op}
            try:
                result = fn()
            except NetconfError as e:
                reply = getattr(client, 'last_request', '') or ''
                self._record(op, reply, e.describe(), False, str(e))
                return {'ok': False, 'message': e.describe(), 'status': self.status()}
            except Exception as e:
                self._record(op, getattr(client, 'last_request', '') or '', str(e), False, str(e))
                return {'ok': False, 'message': '%s：%s' % (op, e), 'status': self.status()}
            request = getattr(client, 'last_request', '') or ''
            if isinstance(result, dict) and 'raw' in result:
                reply = result['raw']
                # CLI 等结果里带了解析好的命令输出文本，展示时优先用它
                text = result.get('text') or reply
            else:
                text = result if isinstance(result, str) else str(result)
                reply = text
            self._record(op, request, reply, True)
            return {'ok': True, 'message': '%s 成功' % op, 'request': request,
                    'reply': reply, 'text': text, 'status': self.status()}

    # ------------------------------------------------------------------ 订阅
    def subscribe(self, stream='NETCONF', filter_xml=None):
        with self._lock:
            try:
                client = self._require()
            except Exception as e:
                return {'ok': False, 'message': str(e)}
            if self.subscription is not None:
                return {'ok': False, 'message': '已有订阅在进行，请先停止'}
            try:
                sub = client.create_subscription(
                    stream=stream or 'NETCONF', filter_xml=filter_xml or None,
                    on_notification=lambda d: bus.emit('netconf.notification', {
                        'stream': stream,
                        'xml': ((d or {}).get('raw') or (d or {}).get('event_xml') or '')[:50000],
                        'eventTime': (d or {}).get('eventTime') or ''}, source='NETCONF'),
                    on_error=lambda err: bus.log('ERROR', '[NETCONF] 订阅异常：%s' % err, source='NETCONF'),
                )
                sub.start()
                self.subscription = sub
            except Exception as e:
                return {'ok': False, 'message': '订阅失败：%s' % e}
            self._record('create-subscription', getattr(client, 'last_request', '') or '',
                         '订阅已建立（stream=%s），通知将通过 WS 推送' % stream, True)
            bus.log('INFO', '[NETCONF] 订阅已建立 stream=%s' % stream, source='NETCONF')
            return {'ok': True, 'message': '订阅已建立，通知实时推送到报文工作区', 'status': self.status()}

    def unsubscribe(self):
        with self._lock:
            if self.subscription is None:
                return {'ok': False, 'message': '当前没有订阅'}
            try:
                self.subscription.stop()
            except Exception:
                pass
            self.subscription = None
            return {'ok': True, 'message': '订阅已停止', 'status': self.status()}
