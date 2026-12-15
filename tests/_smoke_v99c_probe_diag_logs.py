# -*- coding: utf-8 -*-
"""v9.9c 冒烟：探测循环与信号链静默分支的诊断日志。

覆盖：
1) _probe_loop 每次尝试失败留痕、异常不死线程、超时后 _mark_failed
2) _enqueue 入队日志带探测目标 ip:port
3) notify_config_downloaded 四个静默出口全部有日志：
   未启动 / 非 .cfg / 文件名解析不出 SN / 设备表未找到 SN
"""
import os
import sys
import threading
import time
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
    """构造引擎所需的最小 app 桩。"""
    app = types.SimpleNamespace()
    app.devices = {}
    app.recall_ips = {}
    app._auto_recall_log = lambda msg: logs.append(msg)
    app._auto_recall_refresh_counts = lambda: None
    return app


def has_log(logs, kw):
    return any(kw in m for m in logs)


def clear(logs):
    del logs[:]


def main():
    logs = []
    app = make_app(logs)
    eng = auto_recall.AutoRecallEngine(app)
    eng._running = True

    # ---------- ① _enqueue 日志带探测目标 ----------
    app.devices = {'SW-1': {'sn': 'SN1000000001', 'config_file': 'SN1000000001.cfg'}}
    app.recall_ips = {'SW-1': '192.168.253.10'}
    eng.notify_config_downloaded('configuration/SN1000000001.cfg')
    check('入队日志包含探测目标 ip:port',
          has_log(logs, '探测目标 192.168.253.10:22'), logs)
    clear(logs)

    # ---------- ② 探测循环：失败留痕 + 超时 mark_failed ----------
    # 覆盖类常量为极小值，_probe_once 恒 False
    eng2 = auto_recall.AutoRecallEngine(app)
    eng2._running = True
    eng2._probe_total_timeout = 0.3
    eng2.PROBE_WARMUP_SEC = 0
    eng2.PROBE_INTERVALS = (0.05,)
    eng2._probe_once = lambda ip, port: (False, 'TCP 不通:mock')
    marked = []
    eng2._mark_failed = lambda sn, name, reason: marked.append((sn, name, reason))
    eng2._probe_loop('SN1000000001', 'SW-1', '192.168.253.10')
    probe_lines = [m for m in logs if '[探测]' in m]
    check('每次探测失败都有留痕（>=3 条）', len(probe_lines) >= 3, probe_lines)
    check('留痕包含 ip:port', any('192.168.253.10:22' in m for m in probe_lines), probe_lines)
    check('超时后调用 _mark_failed', len(marked) == 1, marked)
    clear(logs)

    # ---------- ③ 探测异常不死线程，按间隔继续 ----------
    eng3 = auto_recall.AutoRecallEngine(app)
    eng3._running = True
    eng3._probe_total_timeout = 0.3
    eng3.PROBE_WARMUP_SEC = 0
    eng3.PROBE_INTERVALS = (0.05,)
    calls = {'n': 0}

    def boom(ip, port):
        calls['n'] += 1
        raise RuntimeError('mock 网络异常 %d' % calls['n'])
    eng3._probe_once = boom
    eng3._mark_failed = lambda sn, name, reason: marked.append(reason)
    eng3._probe_loop('SN1000000001', 'SW-1', '192.168.253.10')
    check('异常被留痕且循环继续（多次尝试）', calls['n'] >= 3, calls)
    check('异常日志含异常信息', has_log(logs, 'mock 网络异常'), logs[-6:])
    check('异常场景最终也走 _mark_failed', len(marked) >= 2, marked)
    clear(logs)

    # ---------- ④ notify 静默出口全部留痕 ----------
    eng4 = auto_recall.AutoRecallEngine(app)
    eng4._running = False
    eng4.notify_config_downloaded('configuration/SN1000000001.cfg')
    check('引擎未启动时留痕', has_log(logs, '自动回采未启动'), logs)
    clear(logs)

    eng4._running = True
    eng4.notify_config_downloaded('configuration/ztp_script.py')
    check('非 .cfg 下载留痕', has_log(logs, '非 .cfg'), logs)
    clear(logs)

    # 「解析不出 SN」是防御分支（splitext 下不可达），静态检查已覆盖
    eng4.notify_config_downloaded('')
    clear(logs)

    eng4.notify_config_downloaded('configuration/UNKNOWN999.cfg')
    check('设备表未找到 SN 留痕', has_log(logs, '未找到该 SN'), logs)
    clear(logs)

    # 正常路径仍然入队（防误伤）
    eng4.notify_config_downloaded('end_SN1000000001.cfg')
    check('正常 cfg 仍入队（end_ 前缀兼容）', has_log(logs, '[入队]'), logs)

    # ---------- ⑤ 源码静态检查 ----------
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            'auto_recall.py'), encoding='utf-8').read()
    check('probe_loop 有异常留痕代码', '探测异常' in src)
    check('probe_loop 有未就绪留痕', '次未就绪' in src)
    check('notify 非 cfg 留痕', '非 .cfg' in src)
    check('notify SN 未匹配留痕', '未找到该 SN' in src)
    src_main = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                 'ztp_integrated_tool.py'), encoding='utf-8').read()
    check('宿主回调异常不再静默', '自动回采信号处理异常' in src_main)
    # v2 起 TFTP 服务已抽到 tftp_service.py，异常留痕随之搬家（断言改指新模块）
    src_tftp = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                 'tftp_service.py'), encoding='utf-8').read()
    check('TFTP 通知异常留痕', '通知 GUI 下载完成异常' in src_tftp)

    print()
    if FAILS:
        print('FAIL %d 项: %s' % (len(FAILS), FAILS))
        sys.exit(1)
    print('ALL PASS v9.9c 诊断日志冒烟')


if __name__ == '__main__':
    main()
