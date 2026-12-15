# -*- coding: utf-8 -*-
"""v2 第二刀冒烟：设备资产 + 下发状态推导抽离（device_assets.py）。

五段：
  S1 静态：模块存在/无 tkinter/LF、主程序 11 处委托且仍纯 CRLF
  S2 状态推导：磁盘硬证据 + 传输索引 + 本会话失败 的优先级口径
  S3 直连 store：不经过 GUI 也能跑（v2 后端的调用形态）
  S4 GUI 委托：主程序同名方法结果与 store 完全一致
  S5 齐备性扫描：缺配置/缺版本/已下发计数
"""
import io
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from device_assets import DeviceAssets

PASS, FAIL = [], []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, (' | ' + str(detail)) if detail else ''))


def read_raw(p):
    return io.open(p, encoding='utf-8', newline='').read()


SN = '219801A0WJ820BE0000'


# ---------------------------------------------------------------- S1 静态
mod_path = os.path.join(ROOT, 'device_assets.py')
check('S1 device_assets.py 存在', os.path.isfile(mod_path))
mod_src = read_raw(mod_path)
check('S1 模块无 tkinter', not any(ln.strip().startswith(('import tkinter', 'from tkinter'))
                                for ln in mod_src.splitlines()))
check('S1 模块是 LF', mod_src.count('\r\n') == 0, 'CRLF=%d' % mod_src.count('\r\n'))

MAIN = read_raw(os.path.join(ROOT, 'ztp_integrated_tool.py'))
check('S1 主程序已引入 DeviceAssets', 'from device_assets import DeviceAssets' in MAIN)
check('S1 主程序有 _assets 属性入口', '    def _assets(self):' in MAIN)
check('S1 主程序 11 处委托', MAIN.count('self._assets.') >= 11, MAIN.count('self._assets.'))
for m in ('_normalize_sn', '_end_cfg_dirs', '_load_transfer_index', 'derive_device_status',
          '_find_config_file_for_sn', '_infer_device_from_filename', '_scan_device_cfg_files',
          '_scan_device_version_files', '_archive_transfer_log_for_sns', '_restore_end_cfg_files',
          '_restore_end_cfg_for_sn'):
    check('S1 委托 %s 存在' % m, 'def %s(' % m in MAIN)
check('S1 主程序仍是纯 CRLF', MAIN.count('\n') == MAIN.count('\r\n'),
      'LF-only=%d' % (MAIN.count('\n') - MAIN.count('\r\n')))
check('S1 业务实现已不在主程序',
      'fail_states = (' not in MAIN and 'archived_by_sn' not in MAIN)

# ---------------------------------------------------------------- 公共夹具
tmp = tempfile.mkdtemp(prefix='v2_assets_')
CFG = os.path.join(tmp, 'configuration')
os.makedirs(CFG)


def write_log(lines):
    d = os.path.join(tmp, 'logs')
    os.makedirs(d, exist_ok=True)
    with io.open(os.path.join(d, 'tftp_transfers.log'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(json.dumps(x, ensure_ascii=False) for x in lines) + '\n')


def clear_log():
    p = os.path.join(tmp, 'logs', 'tftp_transfers.log')
    if os.path.isfile(p):
        os.remove(p)


def assets(**kw):
    kw.setdefault('root_dir', tmp)
    kw.setdefault('config_dir', CFG)
    return DeviceAssets(**kw)


try:
    # ------------------------------------------------------------ S2 状态口径
    clear_log()
    check('S2 无任何信号 → 待开局', assets().derive_device_status(SN) == '待开局')

    write_log([{'filename': SN + '.cfg', 'status': '完成', 'timestamp': '2026-09-01 10:00:00'}])
    check('S2 cfg 传输完成 → 已拉取配置', assets().derive_device_status(SN) == '已拉取配置')

    write_log([{'filename': SN + '.cfg', 'status': '完成', 'timestamp': '2026-09-01 10:00:00'},
               {'filename': SN + '.ipe', 'status': '完成', 'timestamp': '2026-09-01 10:01:00'}])
    check('S2 ipe 传输完成 → 升级中（压过 cfg）', assets().derive_device_status(SN) == '升级中')

    # 本会话内失败 → 传输失败
    now = datetime.now()
    write_log([{'filename': SN + '.cfg', 'status': '传输中断',
                'timestamp': (now - timedelta(seconds=5)).strftime('%Y-%m-%d %H:%M:%S')}])
    check('S2 本会话失败 → 传输失败',
          assets(session_start=now - timedelta(minutes=1)).derive_device_status(SN) == '传输失败')

    # 历史旧失败（早于会话起点）→ 待开局，避免刚加的设备误报
    write_log([{'filename': SN + '.cfg', 'status': '传输中断',
                'timestamp': '2026-01-01 00:00:00'}])
    check('S2 历史旧失败 → 待开局',
          assets(session_start=now).derive_device_status(SN) == '待开局')

    # 磁盘硬证据优先于一切传输记录
    write_log([{'filename': SN + '.ipe', 'status': '完成', 'timestamp': '2026-09-01 10:01:00'}])
    open(os.path.join(CFG, 'end_%s.cfg' % SN), 'w').close()
    check('S2 end_*.cfg 存在 → 已下发配置（最高优先级）',
          assets().derive_device_status(SN) == '已下发配置')
    os.remove(os.path.join(CFG, 'end_%s.cfg' % SN))

    # ------------------------------------------------------------ S3 直连 store
    check('S3 store 不依赖 GUI：normalize_sn',
          DeviceAssets.normalize_sn('aa:bb-cc') == 'AABBCC')
    check('S3 end_cfg_dirs 覆盖 4 个目录', len(assets().end_cfg_dirs()) == 4)
    check('S3 find_config_file_for_sn 命中 .cfg',
          (lambda: (open(os.path.join(CFG, SN + '.cfg'), 'w').close(),
                    assets().find_config_file_for_sn(SN))[1])() == SN + '.cfg')
    check('S3 find_config_file_for_sn 兼容只剩 end_',
          (lambda: (os.remove(os.path.join(CFG, SN + '.cfg')),
                    open(os.path.join(CFG, 'end_%s.cfg' % SN), 'w').close(),
                    assets().find_config_file_for_sn(SN))[2])() == 'end_%s.cfg' % SN)
    os.remove(os.path.join(CFG, 'end_%s.cfg' % SN))
    check('S3 infer_device_from_filename 反推 SN',
          assets().infer_device_from_filename('abc/' + SN + '.cfg') == (SN, ''))

    # ------------------------------------------------------------ S5 齐备性扫描
    os.makedirs(os.path.join(tmp, 'version'), exist_ok=True)
    open(os.path.join(tmp, 'version', 'S6800.ipe'), 'w').close()
    devs = {
        'A': {'device_name': 'A', 'config_file': SN + '.cfg', 'version_file': 'S6800.ipe'},
        'B': {'device_name': 'B', 'config_file': 'MISSING.cfg', 'version_file': ''},
        'C': {'device_name': 'C', 'config_file': '', 'version_file': 'NOPE.ipe'},
    }
    open(os.path.join(CFG, SN + '.cfg'), 'w').close()
    miss, deployed, total = assets(devices=devs, version_dir=os.path.join(tmp, 'version')).scan_missing_config_files()
    check('S5 缺配置设备被点名', miss == ['B', 'C'] and total == 3, miss)
    open(os.path.join(CFG, 'end_%s.cfg' % SN), 'w').close()
    miss2, dep2, _ = assets(devices=devs).scan_missing_config_files()
    check('S5 end_ 形态计入已下发', dep2 == 1, (miss2, dep2))
    vmiss = assets(devices=devs, version_dir=os.path.join(tmp, 'version')).scan_missing_version_files()
    check('S5 缺版本设备被点名', vmiss == ['C'], vmiss)

    # ------------------------------------------------------------ S4 GUI 委托
    import tkinter as tk
    import ztp_integrated_tool as zit

    root = tk.Tk()
    root.withdraw()
    app = zit.ZTPIntegratedTool(root)
    app.tftp_root_dir = tmp
    app.config_dir = CFG
    app.devices = devs
    # S5 留下的 end_ 文件会压过传输记录，这里先清掉，让 S4 验证索引这条路径
    if os.path.isfile(os.path.join(CFG, 'end_%s.cfg' % SN)):
        os.remove(os.path.join(CFG, 'end_%s.cfg' % SN))
    clear_log()
    write_log([{'filename': SN + '.cfg', 'status': '完成', 'timestamp': '2026-09-01 10:00:00'}])
    check('S4 GUI._normalize_sn 与 store 一致', app._normalize_sn('aa:bb') == 'AABB')
    check('S4 GUI._load_transfer_index 与 store 一致',
          app._load_transfer_index() == assets(devices=devs).load_transfer_index())
    check('S4 GUI.derive_device_status 与 store 一致',
          app.derive_device_status(SN) == assets(devices=devs).derive_device_status(SN)
          == '已拉取配置')
    check('S4 GUI._end_cfg_dirs 与 store 一致', app._end_cfg_dirs() == assets().end_cfg_dirs())
    m4, d4, t4 = app._scan_device_cfg_files()
    exp_scan = assets(devices=devs).scan_missing_config_files()
    check('S4 GUI 扫描委托返回值一致', (m4, d4, t4) == exp_scan, (m4, d4, t4))
    check('S4 GUI._find_config_file_for_sn 委托',
          app._find_config_file_for_sn(SN) in (SN + '.cfg', 'end_%s.cfg' % SN))
    root.destroy()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print('\n%d passed, %d failed' % (len(PASS), len(FAIL)))
sys.exit(1 if FAIL else 0)
