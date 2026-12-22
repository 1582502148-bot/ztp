# -*- coding: utf-8 -*-
"""v2 端到端联调：模拟交换机走完整 ZTP 开局链路（全程本机回环，不碰真实设备/端口）。

链路
----
  1) 生成统一脚本 → 模拟设备用 TFTP RRQ 拉取 scripts/ztp_script.py（内容逐字节一致）
  2) 模拟设备拉取 configuration/SN1.cfg → 服务端自动留档 end_SN1.cfg 并广播
     tftp.config_downloaded → 自动回采引擎事件驱动入队
  3) 引擎从 end_SN1.cfg 自动提取 SSH 凭据（local-user simple）→ 存量探测就绪
     → 回采 mock 设备（paramiko 服务端，校验用户名/密码确实来自下发配置）
  4) 比对 issued vs running（同文本 → 无漏配/无多余）→ recall_outputs/SW1.txt 存档
  5) /api/recall、/api/recall/diff、/api/connections 三处视图同步可见

mock 件
-------
  · TFTP 客户端：RFC1350 RRQ/ACK 最小实现（无选项协商，512 字节块）
  · SSH 设备：paramiko ServerInterface 密码认证 + 交互 shell，按命令回 canned 回显，
    终止符 #9999（与 ztp_recall 的会话协议一致）
"""
import json
import os
import shutil
import socket
import struct
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V2 = os.path.join(ROOT, 'v2')
sys.path.insert(0, ROOT)
sys.path.insert(0, V2)

import paramiko

# 静音 E0 原始 TCP 探测触发的 paramiko banner 异常日志（服务端断连属预期）
import logging
logging.getLogger('paramiko').setLevel(logging.CRITICAL)

PASS, FAIL = [], []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, (' | ' + str(detail)) if detail else ''))


def free_udp_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]
    finally:
        s.close()


def free_tcp_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]
    finally:
        s.close()


def http_json(url, method='GET', payload=None, timeout=8):
    import urllib.request
    data = json.dumps(payload).encode('utf-8') if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode('utf-8'))


def tftp_get(ip, port, filename, timeout=6):
    """TFTP RRQ 客户端：协商 blksize=1468（同真实 H3C 设备），按协商块尺寸判终止。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        rrq = (b'\x00\x01' + filename.encode('utf-8') + b'\x00octet\x00'
               + b'blksize\x001468\x00')
        sock.sendto(rrq, (ip, port))
        data = b''
        expected = 1
        blksize = 512
        try:
            while True:
                pkt, src = sock.recvfrom(65535)
                op, blk = struct.unpack('!HH', pkt[:4])
                if op == 5:
                    raise IOError('TFTP 错误：%s' % pkt[4:].decode('utf-8', 'replace'))
                if op == 6:  # OACK：载荷从字节 2 起（非 DATA 的 4），先 ACK(0) 再收 DATA
                    opts = pkt[2:].rstrip(b'\x00').split(b'\x00')
                    blksize = int(opts[opts.index(b'blksize') + 1]) if b'blksize' in opts else 512
                    sock.sendto(struct.pack('!HH', 4, 0), src)
                    continue
                if op != 3 or blk != expected:
                    continue
                chunk = pkt[4:]
                data += chunk
                sock.sendto(struct.pack('!HH', 4, blk), src)
                expected += 1
                if len(chunk) < blksize:
                    return data
        except socket.timeout:
            raise IOError('TFTP 超时：已收 %d 字节 %d 块（等待第 %d 块，blksize=%d）'
                          % (len(data), expected - 1, expected, blksize))
    finally:
        sock.close()


# ------------------------------------------------------------------ 夹具
CFG_TEXT = (
    '#\n'
    'sysname SW1\n'
    '#\n'
    'vlan 20\n'
    '#\n'
    'interface Vlan-interface20\n'
    ' ip address 192.168.20.1 255.255.255.0\n'
    '#\n'
    'local-user ztpadmin class manage\n'
    ' password simple Ztp@12345\n'
    ' service-type ssh\n'
    ' authorization-attribute user-role network-admin\n'
    '#\n'
    'ssh server enable\n'
    '#\n'
    'user-interface vty 0 4\n'
    ' authentication-mode scheme\n'
    '#\n'
    'return\n'
)

tmp = tempfile.mkdtemp(prefix='v2_e2e_')
for d in ('configuration', 'version', 'scripts', 'logs'):
    os.makedirs(os.path.join(tmp, d), exist_ok=True)
open(os.path.join(tmp, 'configuration', 'SN1.cfg'), 'w', encoding='utf-8', newline='').write(CFG_TEXT)
open(os.path.join(tmp, 'version', 'V1.ipe'), 'wb').write(b'MZ' + b'\0' * 1024)
json.dump({
    'devices': {
        'SW1': {'device_name': 'SW1', 'sn': 'SN1', 'model': 'H3C S5560',
                'config_file': 'SN1.cfg', 'version_file': 'V1.ipe', 'patch_file': ''},
    },
    'device_models': {'H3C S5560': {'series': 'H3C', 'default_version': '',
                                    'upgrade_command': 'boot-loader file flash:/{ipe} main',
                                    'upgrade_with_patch_command': '', 'reboot_command': 'reboot force',
                                    'default_patch': '', 'patch_command': '', 'commit_command': ''}},
    'version_dir': os.path.join(tmp, 'version'),
    'config_dir': os.path.join(tmp, 'configuration'),
    'dhcp': {'server_ip': '192.168.1.9', 'pool_start': '192.168.1.100',
             'pool_end': '192.168.1.200', 'subnet': '255.255.255.0',
             'gateway': '192.168.1.1', 'lease': 3600, 'tftp': '192.168.1.9',
             'bootfile': 'scripts/ztp_script.py'},
    'tftp': {'root_dir': tmp, 'port': 69, 'blksize': 1468},
    'script': {'server_ip': '192.168.1.9', 'server_nic': ''},
}, open(os.path.join(tmp, 'ztp_config.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
# 回采配置：管理 IP 指向 mock；凭据留空 → 引擎从下发配置自动提取（端到端的关键一环）
json.dump({
    'ips': {'SW1': '127.0.0.1'},
    'creds': {},
    'commands': ['dis cur', 'dis version', 'dis dev man', 'dis ll ne l'],
}, open(os.path.join(tmp, 'recall_config.json'), 'w', encoding='utf-8'), ensure_ascii=False)

# ------------------------------------------------------------------ mock SSH 设备
SSH_PORT = free_tcp_port()
USER, PWD = 'ztpadmin', 'Ztp@12345'
AUTH_LOG = []
RESPONSES = {
    'dis cur': CFG_TEXT,
    'dis version': 'H3C Comware Software, Version 7.1.070, Release 6127P20\n',
    'dis dev man': 'DEVICE_NAME:S5560X-30C-EI DEVICE_SERIAL_NUMBER:MOCK-SN-1\n',
    'dis ll ne l': 'Chassis 1*  Local  Sysname SW1\n',
}


class _DeviceServer(paramiko.ServerInterface):
    def get_allowed_auths(self, username):
        return 'password'

    def check_auth_password(self, username, password):
        AUTH_LOG.append((username, password))
        ok = (username == USER and password == PWD)
        return paramiko.AUTH_SUCCESSFUL if ok else paramiko.AUTH_FAILED

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED

    def check_channel_shell_request(self, channel):
        return True

    def check_channel_pty_request(self, channel, term, width, height,
                                  pixelwidth, pixelheight, modes):
        return True


HOST_KEY = paramiko.RSAKey.generate(2048)
_srv_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
_srv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
_srv_sock.bind(('127.0.0.1', SSH_PORT))
_srv_sock.listen(4)


def _pump(chan):
    try:
        chan.sendall(b'<SW1>\n')  # 初始 banner（客户端见到 > 即认为 shell 就绪）
        buf = ''
        while True:
            try:
                d = chan.recv(4096)
            except Exception:
                return
            if not d:
                return
            buf += d.decode('utf-8', 'replace')
            while '\n' in buf:
                line, buf = buf.split('\n', 1)
                line = line.strip()
                if not line:
                    continue
                if line == '#9999':
                    chan.sendall(b'<SW1>#9999\n')
                    return
                out = RESPONSES.get(line)
                chan.sendall(('<SW1>' + line + '\n').encode('utf-8'))
                if out:
                    chan.sendall((out.rstrip('\n') + '\n\n<SW1>\n').encode('utf-8'))
                else:
                    chan.sendall(b'<SW1>\n')
    except Exception:
        pass
    finally:
        try:
            chan.close()
        except Exception:
            pass


def _ssh_worker():
    while not STOP.is_set():
        try:
            conn, _ = _srv_sock.accept()
        except Exception:
            return
        conn.settimeout(20)

        def _handle(c):
            try:
                t = paramiko.Transport(c)
                t.add_server_key(HOST_KEY)
                t.start_server(server=_DeviceServer())
                chan = t.accept(timeout=15)
                if chan is not None:
                    _pump(chan)
                try:
                    t.close()
                except Exception:
                    pass
            except Exception:
                pass
            finally:
                try:
                    c.close()
                except Exception:
                    pass
        threading.Thread(target=_handle, args=(conn,), daemon=True).start()


STOP = threading.Event()
threading.Thread(target=_ssh_worker, daemon=True).start()

# ------------------------------------------------------------------ v2 后端
from backend.server import start as start_server
from backend.state import AppState

handle = None
try:
    st = AppState(app_root=tmp)
    handle = start_server(state=st)
    base = handle.base_url

    # E0 mock SSH 可连（探测前先自证）
    probe_ok = False
    for _ in range(30):
        try:
            s = socket.create_connection(('127.0.0.1', SSH_PORT), timeout=1)
            s.close()
            probe_ok = True
            break
        except Exception:
            time.sleep(0.1)
    check('E0 mock SSH 设备已监听', probe_ok, SSH_PORT)

    on = http_json(base + '/api/services/tftp/start', 'POST', {'port': free_udp_port()})
    check('E1 TFTP 已启动', on.get('ok') is True and on.get('running') is True, on.get('message'))

    res = st.generate_unified()
    script_path = os.path.join(tmp, 'scripts', 'ztp_script.py')
    check('E1 统一脚本已生成', res.get('ok') is True and os.path.isfile(script_path),
          res.get('message'))

    got = tftp_get('127.0.0.1', st.tftp.port, 'scripts/ztp_script.py')
    check('E2 设备拉到统一脚本且内容一致', got == open(script_path, 'rb').read(), len(got))

    # 自动回采先于配置下发启动（事件驱动主路径）；加速探测，端口指向 mock 设备
    eng = st.autorecall.engine
    eng.PROBE_WARMUP_SEC = 0
    eng.PROBE_INTERVALS = (0.05,)
    res = http_json(base + '/api/recall/auto/start', 'POST',
                    {'concurrency': 2, 'probe_total_timeout': 30, 'port': SSH_PORT})
    check('E4 自动回采已启动', res.get('ok') is True, res.get('message'))

    got = tftp_get('127.0.0.1', st.tftp.port, 'configuration/SN1.cfg')
    check('E2 设备拉到配置且内容一致', got.decode('utf-8') == CFG_TEXT, len(got))

    end_cfg = os.path.join(tmp, 'configuration', 'end_SN1.cfg')
    deadline = time.time() + 5
    while time.time() < deadline and not os.path.isfile(end_cfg):
        time.sleep(0.1)
    check('E3 配置已自动留档 end_SN1.cfg',
          os.path.isfile(end_cfg)
          and not os.path.isfile(os.path.join(tmp, 'configuration', 'SN1.cfg')))

    done = {}
    deadline = time.time() + 30
    while time.time() < deadline:
        au = http_json(base + '/api/recall/auto/status')
        done = au.get('done') or {}
        if len(done) >= 1 and not au.get('failed'):
            break
        time.sleep(0.3)
    check('E4 事件驱动回采完成（SN1 落成功清单）',
          'SN1' in done and not au.get('failed'), (done, au.get('failed'), au.get('counts')))

    check('E5 凭据来自下发配置（mock 收到 ztpadmin/Ztp@12345）',
          (USER, PWD) in AUTH_LOG, AUTH_LOG[:3])

    rv = http_json(base + '/api/recall')
    sw1 = [d for d in rv['devices'] if d['device_name'] == 'SW1'][0]
    result = sw1.get('result') or {}
    check('E6 回采视图：SW1 完成（auto）且无差异',
          sw1.get('state') == '完成' and result.get('missing') == []
          and result.get('extra_real') == [],
          (sw1.get('state'), result.get('missing'), result.get('extra_real')))
    check('E6 视图不泄漏明文密码', 'Ztp@12345' not in json.dumps(sw1), '')

    df = http_json(base + '/api/recall/diff?device=SW1')
    dres = df.get('result') or {}
    check('E7 Diff 两侧非空且 identity',
          df.get('ok') is True and (df.get('issued') or '').strip()
          and (df.get('running') or '').strip()
          and dres.get('missing') == [] and dres.get('extra_real') == [],
          (bool(df.get('issued')), bool(df.get('running')), dres.get('missing')))
    check('E7 Diff has_result 回采后为 True', df.get('has_result') is True, df.get('has_result'))

    archive = os.path.join(tmp, 'recall_outputs', 'SW1.txt')
    check('E8 回采存档落盘且含运行配置',
          os.path.isfile(archive) and 'sysname SW1' in open(archive, encoding='utf-8').read(),
          archive)

    conns = http_json(base + '/api/connections')
    by_file = {}
    for c in conns.get('connections', []):
        fn = os.path.basename(c.get('filename') or '')
        if fn:
            by_file.setdefault(fn, c)  # 日志里 filename 带子目录（真实设备同样按相对路径拉取）
    script_rec = by_file.get('ztp_script.py') or {}
    cfg_rec = by_file.get('SN1.cfg') or {}
    check('E9 连接记录 enrich（脚本=脚本 / 配置=SW1）',
          script_rec.get('type') == '脚本'
          and cfg_rec.get('type') == '配置' and cfg_rec.get('device_name') == 'SW1'
          and cfg_rec.get('sn') == 'SN1',
          (script_rec.get('type'), cfg_rec.get('type'), cfg_rec.get('device_name')))

    res = http_json(base + '/api/recall/auto/stop', 'POST', {})
    au = http_json(base + '/api/recall/auto/status')
    check('E10 自动回采已停止', res.get('ok') is True and au.get('running') is False)
finally:
    try:
        st.autorecall.stop()
    except Exception:
        pass
    try:
        st.stop_tftp()
    except Exception:
        pass
    try:
        if handle is not None:
            handle.stop()
    except Exception:
        pass
    STOP.set()
    try:
        _srv_sock.close()
    except Exception:
        pass
    shutil.rmtree(tmp, ignore_errors=True)

print()
if FAIL:
    print('FAIL %d 项: %s' % (len(FAIL), FAIL))
    sys.exit(1)
print('ALL PASS v2 端到端联调（%d 项）' % len(PASS))
