# -*- coding: utf-8 -*-
"""v2 第一步冒烟：TFTP/DHCP 服务层抽离 + 事件总线接缝。

四段：
  S1 静态：三个新模块存在、不 import tkinter、主程序已无类定义且仍纯 CRLF
  S2 总线：订阅/通配/异常隔离/环形缓冲/快照
  S3 DHCP：构造 DISCOVER/REQUEST 报文走真实 _handle，验证 OFFER/ACK 与结构化事件
  S4 TFTP：路径越权、下发后改名、传输日志落盘与事件、配置下载事件
  S5 联动：主程序实例化后 GUI 作为订阅者能收到服务层日志（走内存缓冲验证）
"""
import io
import json
import os
import shutil
import socket
import struct
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import bus as bus_mod
from bus import EventBus, bus
from dhcp_service import ZTPDHCPService
from tftp_service import ZTPTFTPServer

PASS, FAIL = [], []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, (' | ' + str(detail)) if detail else ''))


def read_raw(p):
    return io.open(p, encoding='utf-8', newline='').read()


# ---------------------------------------------------------------- S1 静态
mods = ('bus.py', 'dhcp_service.py', 'tftp_service.py')
for m in mods:
    p = os.path.join(ROOT, m)
    ok = os.path.isfile(p)
    check('S1 模块存在 %s' % m, ok)
    if ok:
        t = read_raw(p)
        check('S1 %s 不依赖 tkinter' % m,
              not any(ln.strip().startswith(('import tkinter', 'from tkinter'))
                      for ln in t.splitlines()))
        check('S1 %s 是 LF（.gitattributes 已登记）' % m, t.count('\r\n') == 0,
              'CRLF=%d' % t.count('\r\n'))

MAIN = read_raw(os.path.join(ROOT, 'ztp_integrated_tool.py'))
check('S1 主程序已无 DHCP 类定义', 'class ZTPDHCPService:' not in MAIN)
check('S1 主程序已无 TFTP 类定义', 'class ZTPTFTPServer:' not in MAIN)
check('S1 主程序改为 import 复用',
      'from dhcp_service import ZTPDHCPService' in MAIN
      and 'from tftp_service import ZTPTFTPServer' in MAIN
      and 'from bus import bus' in MAIN)
check('S1 主程序仍是纯 CRLF', MAIN.count('\n') == MAIN.count('\r\n'),
      'LF-only=%d' % (MAIN.count('\n') - MAIN.count('\r\n')))
check('S1 主程序 __init__ 已订阅总线', "bus.subscribe('log', self._on_bus_log)" in MAIN)

# ---------------------------------------------------------------- S2 总线
eb = EventBus()
seen = []
tok = eb.subscribe('log', seen.append)
check('S2 订阅后 log 返回 True', eb.log('INFO', 'hello', source='T') is True)
check('S2 订阅者收到事件', len(seen) == 1 and seen[0]['payload']['text'] == 'hello')
check('S2 事件结构完整',
      set(['topic', 'type', 'ts', 'seq', 'source', 'payload']).issubset(set(seen[0].keys())))
eb.unsubscribe(tok)
check('S2 退订后 log 返回 False', eb.log('INFO', 'after') is False)

sub_seen = []
eb2 = EventBus()
eb2.subscribe('tftp.*', sub_seen.append)
eb2.emit('tftp.transfer', {'a': 1})
eb2.emit('dhcp.ack', {'b': 2})
check('S2 通配订阅只收本域', len(sub_seen) == 1 and sub_seen[0]['topic'] == 'tftp.transfer')

eb3 = EventBus()


def boom(_ev):
    raise RuntimeError('订阅者故意炸')


eb3.subscribe('*', boom)
ok_seen = []
eb3.subscribe('*', ok_seen.append)
check('S2 订阅者异常被隔离', eb3.log('INFO', 'x') is True and len(ok_seen) == 1)
check('S2 日志环形缓冲可回放', eb3.recent_logs(1)[0]['payload']['text'] == 'x')
check('S2 snapshot 含 logs/events',
      set(['logs', 'events']).issubset(set(eb3.snapshot().keys())))

# ioloop 之外的兼容：非 dict payload 不应把结构搞崩
ev_bad = []
eb3.subscribe('weird', ev_bad.append)
eb3.emit('weird', 'plain-string')
check('S2 非 dict payload 被包装', ev_bad[0]['payload'] == {'value': 'plain-string'})


# ---------------------------------------------------------------- S3 DHCP
def dhcp_pkt(msg_type, mac=b'\x00\x11\x22\x33\x44\x55', requested=None):
    p = struct.pack('!BBBB', 1, 1, 6, 0)
    p += b'\x12\x34\x56\x78'                  # xid
    p += struct.pack('!H', 0)                 # secs
    p += struct.pack('!H', 0x8000)            # flags: 要求广播
    p += b'\x00' * 16                         # ciaddr/yiaddr/siaddr/giaddr
    p += mac + b'\x00' * 10                   # chaddr(16)
    p += b'\x00' * 64 + b'\x00' * 128         # sname + file
    p += b'\x63\x82\x53\x63'                  # magic cookie
    opts = bytes([53, 1, msg_type])
    if requested:
        opts += bytes([50, 4]) + socket.inet_aton(requested)
    opts += bytes([255])
    return p + opts


class FakeSock:
    def __init__(self):
        self.sent = []

    def sendto(self, data, addr):
        self.sent.append((data, addr))

    def close(self):
        pass


events = []
etok = bus.subscribe('dhcp.*', events.append)

svc = ZTPDHCPService()                        # app=None：确认服务不再依赖 GUI
svc.sock = FakeSock()
svc._handle(dhcp_pkt(1))
check('S3 DISCOVER 分配了 offer', len(svc.offered) == 1, svc.offered)
check('S3 DISCOVER 回了广播 OFFER', len(svc.sock.sent) == 1
      and svc.sock.sent[0][0][0:1] == b'\x02')
check('S3 offer 事件已广播', any(e['topic'] == 'dhcp.offer' for e in events))

ip = list(svc.offered.values())[0]
mac_hex = ':'.join('%02x' % b for b in b'\x00\x11\x22\x33\x44\x55')
svc._handle(dhcp_pkt(3, requested=socket.inet_ntoa(struct.pack('!I', ip))))
check('S3 REQUEST 成功登记租约', svc.leases.get(mac_hex) == ip, svc.leases)
check('S3 ack 事件带 lease_time',
      any(e['topic'] == 'dhcp.ack' and e['payload'].get('lease_time') for e in events))
bus.unsubscribe(etok)

# 无订阅者时 _log 必须优雅回退（不抛）
bus_unsub = ZTPDHCPService()
bus.unsubscribe(getattr(bus, '_noop', -1))
try:
    bus_unsub._log('fallback probe')
    check('S3 无订阅者时 _log 不抛', True)
except Exception as e:
    check('S3 无订阅者时 _log 不抛', False, e)

# ---------------------------------------------------------------- S4 TFTP
tmp = tempfile.mkdtemp(prefix='ztp_tftp_')
try:
    t = ZTPTFTPServer()
    t.root_dir = tmp
    cfg_dir = os.path.join(tmp, 'configuration')
    os.makedirs(cfg_dir)
    cfg = os.path.join(cfg_dir, 'SN123.cfg')
    with io.open(cfg, 'w', encoding='utf-8') as f:
        f.write('sysname SN123\n')

    check('S4 沙箱路径解析正常', t._safe_path('configuration/SN123.cfg') == os.path.realpath(cfg))
    check('S4 拒绝越权路径', t._safe_path('../secret.txt') is None)

    tev = []
    ttok = bus.subscribe('tftp.*', tev.append)

    t._handle_transfer.__self__  # 存在性探针（方法被抽离后仍在）
    t._append_transfer_log({'client': '10.0.0.2:1234', 'filename': 'configuration/SN123.cfg',
                            'filesize': 20, 'sent': 20, 'status': '完成',
                            'elapsed_sec': 0.1, 'speed_bps': 200})
    log_path = os.path.join(tmp, 'logs', 'tftp_transfers.log')
    check('S4 传输日志已落盘', os.path.isfile(log_path))
    if os.path.isfile(log_path):
        rec = json.loads(io.open(log_path, encoding='utf-8').read().strip().splitlines()[-1])
        check('S4 日志记录含 timestamp/status', rec.get('status') == '完成' and rec.get('timestamp'))
    check('S4 tftp.transfer 事件已广播',
          any(e['topic'] == 'tftp.transfer' and e['payload'].get('status') == '完成' for e in tev))

    t._maybe_rename_after_download(t._safe_path('configuration/SN123.cfg'), 'configuration/SN123.cfg')
    check('S4 下发后改名 end_*.cfg',
          os.path.isfile(os.path.join(cfg_dir, 'end_SN123.cfg'))
          and not os.path.isfile(cfg))

    t._notify_app_config_downloaded('configuration/SN123.cfg')
    check('S4 config_downloaded 事件已广播',
          any(e['topic'] == 'tftp.config_downloaded' for e in tev))
    bus.unsubscribe(ttok)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---------------------------------------------------------------- S5 GUI 联动
try:
    import tkinter as tk
    import ztp_integrated_tool as zit

    root = tk.Tk()
    root.withdraw()
    app = zit.ZTPIntegratedTool(root)
    check('S5 主程序实例化 OK', app is not None)
    check('S5 主程序持有总线 token', getattr(app, '_bus_log_token', None) is not None)
    check('S5 服务实例类型正确',
          isinstance(app.dhcp_service, ZTPDHCPService)
          and isinstance(app.tftp_service, ZTPTFTPServer))
    app.dhcp_service._log('gui-bridge-probe')
    buf = ''.join(app._monitor_get_log_buffer())
    check('S5 服务日志经总线落到 GUI 缓冲', 'gui-bridge-probe' in buf and '[DHCP]' in buf, buf[-80:])
    bus.unsubscribe(app._bus_log_token)
    root.destroy()
except Exception as e:
    check('S5 GUI 联动', False, repr(e))

print('\n%d passed, %d failed' % (len(PASS), len(FAIL)))
sys.exit(1 if FAIL else 0)
