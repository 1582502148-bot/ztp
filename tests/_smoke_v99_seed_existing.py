# -*- coding: utf-8 -*-
"""v9.9 冒烟：自动回采引擎启动时存量扫描（end_ 已在盘的设备补入队）。

背景：下载信号只在 TFTP 完成瞬间发一次且不补发，「先批量下发、后点启动
自动回采」时引擎永远等不到信号 -> 2 分钟无动静。修复 = start() 末尾扫一遍
设备表，磁盘上是 end_<SN>.cfg 的直接入队探测。
"""
import os
import sys
import threading
import tempfile
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import auto_recall  # noqa: E402

PASS = 0
FAILS = []


def check(label, cond, detail=''):
    global PASS
    ok = bool(cond)
    if ok:
        PASS += 1
        print('  [PASS] %s' % label)
    else:
        FAILS.append(label)
        print('  [FAIL] %s  %s' % (label, detail))


class FakeApp(object):
    """假宿主：devices/recall_ips/_recall_resolve_config 直给。"""

    def __init__(self, resolve_map, ips):
        self.devices = {}
        self.recall_ips = ips
        self._resolve_map = resolve_map  # name -> cfg 路径或 None
        self.logs = []
        self.counts = 0

    def _recall_resolve_config(self, dev):
        return self._resolve_map.get(dev.get('name'))

    def _auto_recall_log(self, msg):
        self.logs.append(msg)

    def _auto_recall_refresh_counts(self):
        self.counts += 1

    def _auto_recall_on_device_result(self, *a, **k):
        pass


def make_engine(app, probe_recorder):
    eng = auto_recall.AutoRecallEngine(app)
    # 模拟 start() 已置运行态（生产路径里 _seed_existing 只在 start() 内部被调）
    eng._running = True
    # 探测线程换成记录器，不做真实网络探测
    eng._probe_loop = lambda sn, name, ip: probe_recorder.append((sn, name, ip))
    return eng


def main():
    tmp = tempfile.mkdtemp(prefix='ztp_v99_seed_')
    end_cfg = os.path.join(tmp, 'end_SNAAA0001.cfg')
    raw_cfg = os.path.join(tmp, 'SNBBB0002.cfg')
    for p in (end_cfg, raw_cfg):
        with open(p, 'w', encoding='utf-8') as f:
            f.write('sysname X\n')

    print('== ① 存量 end_ 设备补入队 ==')
    rec = []
    app = FakeApp(
        {'SW-1': end_cfg, 'SW-2': raw_cfg, 'SW-3': None},
        {'SW-1': '10.1.1.1', 'SW-2': '10.1.1.2', 'SW-3': '10.1.1.3'})
    app.devices = {
        'SW-1': {'name': 'SW-1', 'sn': 'SNAAA0001', 'config_file': 'SNAAA0001.cfg'},
        'SW-2': {'name': 'SW-2', 'sn': 'SNBBB0002', 'config_file': 'SNBBB0002.cfg'},
        'SW-3': {'name': 'SW-3', 'sn': 'SNCCC0003', 'config_file': 'SNCCC0003.cfg'},
    }
    eng = make_engine(app, rec)
    eng._seed_existing()
    time.sleep(0.3)
    check('end_ 在盘的 SW-1 被入队探测', len(rec) == 1 and rec[0][1] == 'SW-1' and rec[0][2] == '10.1.1.1',
          str(rec))
    check('只有原名文件的 SW-2 未入队（等下载信号）', all(r[1] != 'SW-2' for r in rec))
    check('无配置的 SW-3 未入队', all(r[1] != 'SW-3' for r in rec))
    check('有 summary 日志（存量扫描：1 台）', any('存量扫描：1 台' in m for m in app.logs),
          str(app.logs[-2:]))

    print('== ② 幂等：done 且指纹未变则跳过 ==')
    rec2 = []
    app2 = FakeApp({'SW-1': end_cfg}, {'SW-1': '10.1.1.1'})
    dev1 = {'name': 'SW-1', 'sn': 'SNAAA0001', 'config_file': 'SNAAA0001.cfg'}
    app2.devices = {'SW-1': dev1}
    eng2 = make_engine(app2, rec2)
    fp = eng2._config_fingerprint(dev1)
    eng2.done['SNAAA0001'] = {'name': 'SW-1', 'ts': 'now'}
    eng2._fp_cache['SNAAA0001'] = fp
    eng2._seed_existing()
    time.sleep(0.2)
    check('done 且指纹相同 -> 不重复采', len(rec2) == 0, str(rec2))

    print('== ③ done 但配置已更新（指纹变化）-> 重新入队 ==')
    eng3 = make_engine(app2, rec2)
    eng3.done['SNAAA0001'] = {'name': 'SW-1', 'ts': 'now'}
    eng3._fp_cache['SNAAA0001'] = (fp[0] - 999, fp[1])  # 旧 mtime
    eng3._seed_existing()
    time.sleep(0.2)
    check('指纹变化 -> 重新入队', any(r[1] == 'SW-1' for r in rec2), str(rec2))

    print('== ④ 已在探测/池中 -> 跳过 ==')
    rec4 = []
    eng4 = make_engine(app2, rec4)
    eng4._pending['SNAAA0001'] = 'SW-1'
    eng4._seed_existing()
    time.sleep(0.2)
    check('_pending 中的设备不重复入队', len(rec4) == 0, str(rec4))

    print('== ⑤ 无管理IP -> 入队失败（不探测）==')
    rec5 = []
    app5 = FakeApp({'SW-1': end_cfg}, {'SW-1': ''})
    app5.devices = {'SW-1': dev1}
    eng5 = make_engine(app5, rec5)
    eng5._seed_existing()
    time.sleep(0.2)
    check('无 IP -> 不进探测', len(rec5) == 0)
    check('无 IP -> 记入 failed（可重试）', 'SNAAA0001' in eng5.failed,
          str(eng5.failed))
    check('失败原因=未配置管理IP', '未配置管理IP' in eng5.failed.get('SNAAA0001', {}).get('reason', ''))

    print('== ⑥ start() 会自动调 _seed_existing ==')
    calls = []
    eng6 = auto_recall.AutoRecallEngine(app)
    eng6._seed_existing = lambda: calls.append(1)
    eng6.start(concurrency=2, probe_total_timeout=60, user='', pwd='', port='22',
               cmds=None, cred_extract=False)
    check('start() 内部调用了存量扫描', len(calls) == 1, str(calls))
    eng6.stop()

    print('== ⑦ 引擎停止后扫描即止 ==')
    rec7 = []
    eng7 = make_engine(app2, rec7)
    eng7._running = False
    eng7._seed_existing()
    check('未运行时不入队', len(rec7) == 0, str(rec7))

    print()
    if FAILS:
        print('❌ %d 项失败: %s' % (len(FAILS), FAILS))
        sys.exit(1)
    print('✅ v9.9 存量扫描冒烟全部通过（16 项）')


if __name__ == '__main__':
    main()
