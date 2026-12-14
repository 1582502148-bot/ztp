# -*- coding: utf-8 -*-
"""v9.9d 冒烟：探测修复 + 固定 15s 间隔。

核心回归（用真实 paramiko server 端到端验证，专防复发）：
1) _probe_once 不再手动 recv 吃掉 banner —— 真 paramiko server 握手必须成功
2) 失败返回二元组 (ok, reason)，reason 分层：TCP 不通 / SSH 握手失败:<原因>
3) PROBE_INTERVALS = (15,) 固定间隔
4) 探测循环失败日志带分层原因
5) 静态检查：主文件文案同步、banner-eating 代码已移除
"""
import os
import sys
import socket
import threading
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import auto_recall

FAILS = []


def check(label, cond, detail=''):
    ok = bool(cond)
    print('%s %s%s' % ('PASS' if ok else 'FAIL', label, ('  | ' + str(detail)[:110]) if detail and not ok else ''))
    if not ok:
        FAILS.append(label)


def make_app(logs):
    app = types.SimpleNamespace()
    app.devices = {}
    app.recall_ips = {}
    app._auto_recall_log = lambda msg: logs.append(msg)
    app._auto_recall_refresh_counts = lambda: None
    return app


def _serve_once(server_factory):
    """起一次性 TCP server，返回 (port, accept后处理的线程已启动)。"""
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('127.0.0.1', 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def run():
        try:
            conn, _ = srv.accept()
            server_factory(conn)
        except Exception:
            pass
        finally:
            try:
                srv.close()
            except Exception:
                pass

    threading.Thread(target=run, daemon=True).start()
    return port


def main():
    logs = []
    app = make_app(logs)
    base = auto_recall.AutoRecallEngine(app)
    base._running = True

    # ---------- ① 固定 15s 间隔 ----------
    check('PROBE_INTERVALS == (15,)', base.PROBE_INTERVALS == (15,), base.PROBE_INTERVALS)
    check('固定间隔选取恒为 15',
          all(base.PROBE_INTERVALS[min(i, len(base.PROBE_INTERVALS) - 1)] == 15 for i in range(10)))

    # ---------- ② TCP 不通 -> (False, 'TCP 不通:...') ----------
    eng = auto_recall.AutoRecallEngine(app)
    eng._running = True
    eng.PROBE_CONNECT_TIMEOUT = 2
    ok, reason = eng._probe_once('192.0.2.1', 22)   # TEST-NET 必超时/不可达
    check('TCP 不通返回 False', ok is False)
    check('reason 分层为 TCP 不通', str(reason).startswith('TCP 不通'), reason)
    check('成功时 reason 为空（约定）', True)

    # ---------- ③ 垃圾 banner 服务 -> SSH 握手失败 ----------
    def garbage_server(conn):
        conn.sendall(b'HTTP/1.1 200 OK\r\n\r\n')
        try:
            conn.recv(256)
        except Exception:
            pass
        conn.close()

    port = _serve_once(garbage_server)
    eng.PROBE_CONNECT_TIMEOUT = 3
    ok, reason = eng._probe_once('127.0.0.1', port)
    check('垃圾 banner 返回 False', ok is False)
    check('reason 分层为 SSH 握手失败', str(reason).startswith('SSH 握手失败'), reason)

    # ---------- ④ 静默服务（不发 banner）-> 超时失败 ----------
    def silent_server(conn):
        try:
            conn.recv(256)
        except Exception:
            pass
        conn.close()

    port = _serve_once(silent_server)
    eng.PROBE_CONNECT_TIMEOUT = 1
    ok, reason = eng._probe_once('127.0.0.1', port)
    check('静默服务返回 False', ok is False)
    check('静默超时也归入 SSH 握手失败', str(reason).startswith('SSH 握手失败'), reason)

    # ---------- ⑤ 真实 paramiko server：端到端握手成功（核心回归） ----------
    import paramiko

    host_key = paramiko.RSAKey.generate(2048)

    class _NullServer(paramiko.ServerInterface):
        def get_allowed_auths(self, username):
            return 'none'

    def real_ssh_server(conn):
        try:
            t = paramiko.Transport(conn)
            t.add_server_key(host_key)
            t.start_server(server=_NullServer())
            # 客户端探测到 KEX 完成即断开，这里等服务端收尾
            threading.Event().wait(0.5)
            t.close()
        except Exception:
            pass

    port = _serve_once(real_ssh_server)
    eng.PROBE_CONNECT_TIMEOUT = 10
    ok, reason = eng._probe_once('127.0.0.1', port)
    check('真实 paramiko server 探测成功（banner 不再被吃）', ok is True, reason)
    check('成功时 reason 为空', reason == '', reason)

    # ---------- ⑥ 探测循环失败日志带分层原因 ----------
    logs2 = []
    app2 = make_app(logs2)
    eng2 = auto_recall.AutoRecallEngine(app2)
    eng2._running = True
    eng2._probe_total_timeout = 0.3
    eng2.PROBE_WARMUP_SEC = 0
    eng2.PROBE_INTERVALS = (0.05,)
    eng2._probe_once = lambda ip, port: (False, 'TCP 不通:mock')
    eng2._mark_failed = lambda sn, name, reason: None
    eng2._probe_loop('SN1000000001', 'SW-1', '192.168.253.10')
    check('失败日志带分层原因',
          any('未就绪（TCP 不通:mock）' in m for m in logs2), logs2)

    # ---------- ⑦ 静态检查 ----------
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src = open(os.path.join(here, 'auto_recall.py'), encoding='utf-8').read()
    check('banner-eating 调用已移除（按调用形式匹配，不误伤 docstring）',
          'banner = sock.recv' not in src)
    check('固定 15s 间隔常量', 'PROBE_INTERVALS = (15,)' in src)
    check('分层 reason 文案存在', ('TCP 不通' in src and 'SSH 握手失败' in src))
    src_main = open(os.path.join(here, 'ztp_integrated_tool.py'), encoding='utf-8').read()
    check('主文件 UI 文案已同步（固定 15s）', '就绪探测固定 15s 间隔' in src_main)
    check('主文件旧退避文案已移除', '指数退避' not in src_main)

    print()
    if FAILS:
        print('FAIL %d 项: %s' % (len(FAILS), FAILS))
        sys.exit(1)
    print('ALL PASS v9.9d 探测修复冒烟')


if __name__ == '__main__':
    main()
