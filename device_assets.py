# -*- coding: utf-8 -*-
"""设备资产与开局状态推导（自 ztp_integrated_tool.py 抽出，v1/v2 共用同一份实现）

职责
----
  · SN 归一化、按文件名反推设备
  · TFTP 传输日志（logs/tftp_transfers.log）→ 每台设备的「下发/失败」索引
  · 由「磁盘上的 end_*.cfg 硬证据 + 传输索引」推导开局状态
  · end_<原名>.cfg 的回滚与归档（数据安全铁律：只 rename，绝不 remove）
  · 设备表引用的配置文件 / 版本文件在磁盘上的齐备性扫描

设计约束
--------
  · 不 import tkinter，不持有任何 GUI 控件；
  · 不缓存设备表：由调用方每次构造时注入，改完设备表重新构造即可；
  · 目录与设备表全部走构造参数，不依赖模块级隐式状态，v2 后端可直接复用。

状态口径（与 v1 设备页、下发看板保持同一套，改这里就是同时改三处）
    已下发配置 > 升级中 > 已拉取配置 > 传输失败(仅本会话) > 待开局
"""

import json
import os
from datetime import datetime


class DeviceAssets:
    """只读为主：只按磁盘与传输日志推导状态；写操作仅限 end_ 配置的回滚/归档。"""

    def __init__(self, root_dir='', config_dir='', version_dir='', config_subdir='configuration',
                 devices=None, logger=None, session_start=None):
        self.root_dir = root_dir or ''
        self.config_dir = config_dir or ''
        self.version_dir = version_dir or ''
        self.config_subdir = config_subdir or 'configuration'
        self.devices = devices if isinstance(devices, dict) else {}
        self.logger = logger if callable(logger) else (lambda _m: None)
        self.session_start = session_start

    @staticmethod
    def normalize_sn(sn):
        """SN 归一化：大写 + 去冒号/破折号（与传输日志解析保持一致）。"""
        return str(sn or '').upper().replace(':', '').replace('-', '')

    def end_cfg_dirs(self):
        """所有可能存放下发配置的目录（与清空标记 / 删除设备三处逻辑保持一致）。"""
        return [os.path.join(self.root_dir, 'configuration'), self.config_dir,
                os.path.join(self.root_dir, '配置文件'), os.path.join(self.root_dir, 'config')]

    def load_transfer_index(self):
        """读取 tftp_transfers.log 一次，构建 sn(规范化) -> 传输索引。

        每个 SN 记录：
          cfg_done / ipe_done / failed : 历史是否出现过对应成功/失败
          failed_ts  : 最近一次失败的时间戳（用于判断是否为"本会话内"的新失败）
        时间戳格式为 'YYYY-MM-DD HH:MM:SS'，可直接按字符串比较先后顺序。
        """
        index = {}
        if not self.root_dir:
            return index
        log_path = os.path.join(self.root_dir, 'logs', 'tftp_transfers.log')
        if not os.path.isfile(log_path):
            return index
        fail_states = ('传输中断', 'OACK失败', '异常', '文件未找到')
        try:
            with open(log_path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except Exception:
                        continue
                    fn = str(rec.get('filename', ''))
                    st = str(rec.get('status', ''))
                    ts = str(rec.get('timestamp', ''))
                    fn_base = os.path.basename(fn).upper().replace(':', '').replace('-', '')
                    if fn_base.startswith('END_'):
                        # end_<sn>.cfg 是重命名后的结果文件，不算传输记录
                        continue
                    parts = fn_base.rsplit('.', 1)
                    if len(parts) != 2:
                        continue
                    sn_norm = parts[0].upper().replace(':', '').replace('-', '')
                    ext = parts[1]
                    if not sn_norm:
                        continue
                    entry = index.setdefault(sn_norm, {
                        'cfg_done': False, 'ipe_done': False, 'failed': False,
                        'failed_ts': '', 'last_ts': '',
                    })
                    if st == '完成':
                        if ext in ('CFG', 'TXT'):
                            entry['cfg_done'] = True
                        elif ext in ('IPE', 'PAT', 'BIN'):
                            entry['ipe_done'] = True
                    elif any(k in st for k in fail_states):
                        entry['failed'] = True
                        # 记录最近一次失败时间（取更晚的）
                        if ts and ts > entry['failed_ts']:
                            entry['failed_ts'] = ts
                    # v9.9e：最近一次传输时间（不论成功失败），供下发看板"最近时间"列
                    if ts and ts > entry['last_ts']:
                        entry['last_ts'] = ts
        except Exception as e:
            self.logger("读取传输日志失败: {}".format(e))
        return index

    def derive_device_status(self, sn, index=None):
        """根据 SN 推导该设备开局状态（基于现有 TFTP 信号，无需改 ZTP 脚本）。
        返回：待开局 / 已拉取配置 / 升级中 / 已下发配置 / 传输失败。
        """
        if not sn:
            return '待开局'
        sn_norm = sn.upper().replace(':', '').replace('-', '')
        if not sn_norm:
            return '待开局'
        # 硬证据：configuration/end_<sn>.cfg 已存在（配置被设备拉走并重命名）
        for d in (os.path.join(self.root_dir, 'configuration'), self.config_dir,
                  os.path.join(self.root_dir, '配置文件'), os.path.join(self.root_dir, 'config')):
            if d and os.path.isdir(d) and os.path.isfile(os.path.join(d, 'end_' + sn_norm + '.cfg')):
                return '已下发配置'
        if index is None:
            index = self.load_transfer_index()
        e = index.get(sn_norm)
        if e:
            if e['ipe_done']:
                return '升级中'
            if e['cfg_done']:
                return '已拉取配置'
            if e['failed']:
                # 只有"本会话开始之后"发生的失败才显示为"传输失败"；
                # 历史旧失败（前几次部署遗留）不计入，避免刚加进来的设备误报失败。
                session_start = getattr(self, 'session_start', None)
                if session_start is not None and e['failed_ts']:
                    try:
                        if e['failed_ts'] >= session_start.strftime('%Y-%m-%d %H:%M:%S'):
                            return '传输失败'
                    except Exception:
                        # 时间戳解析异常时保守处理：仍按失败显示，避免漏报真失败
                        return '传输失败'
                # 历史旧失败：视为尚未在本轮部署，归为待开局
                return '待开局'
        return '待开局'

    def find_config_file_for_sn(self, sn):
        """根据 SN 在配置目录里找配置文件：返回 {SN}.cfg / {SN}.txt 的文件名，找不到返回空串。
        单设备添加 (on_sn_changed) 与粘贴SN批量建 (paste_sn_add_devices) 共用此逻辑。"""
        if not sn:
            return ""
        # 优先用户自定义的配置目录
        config_dirs = []
        custom = self.config_dir
        if custom:
            config_dirs.append(custom)
        # 备选默认目录（项目约定，见下方打包/部署笔记）
        config_dirs.extend(["configuration", "配置文件", "config"])
        for d in config_dirs:
            if d and os.path.isdir(d):
                for ext in (".cfg", ".txt"):
                    p = os.path.join(d, f"{sn}{ext}")
                    if os.path.isfile(p):
                        return f"{sn}{ext}"
                # v9.8b：设备已开局时原名被 rename 成 end_<原名>，磁盘上只剩 end_ 文件。
                # 此时仍按 end_ 填，避免脚本生成兜底成 {SN}.cfg 导致 TFTP 404。
                for ext in (".cfg", ".txt"):
                    p = os.path.join(d, f"end_{sn}{ext}")
                    if os.path.isfile(p):
                        try:
                            self.logger(
                                "SN {} 只剩 end_{}{}（这台已开局过）；重新开局请先「清空已下发标记」".format(sn, sn, ext))
                        except Exception:
                            pass
                        return f"end_{sn}{ext}"
        return ""

    def infer_device_from_filename(self, filename):
        """根据文件名反推设备 SN 与设备名称"""
        base = os.path.basename(filename or "")
        if not base:
            return "", ""
        # 优先匹配已录入设备中的 config_file / version_file / patch_file
        for dev_name, dev in self.devices.items():
            for key in ('config_file', 'version_file', 'patch_file'):
                f = dev.get(key, '')
                if f and os.path.basename(f) == base:
                    return dev.get('sn', ''), dev_name
        # 配置文件名通常就是 SN.cfg，尝试提取 SN
        if base.lower().endswith('.cfg'):
            sn = base[:-4]
            if sn:
                return sn, ""
        return "", ""

    def scan_missing_config_files(self):
        """设备表配置文件齐备性扫描。
        返回 (缺失设备名列表, 已留存 end_ 归档数, 设备总数)。
        兼容：原名 <X>.cfg/.txt 或已下发的 end_<SN>.cfg/.txt（铁律 1 的唯一副本形态）。"""
        cfg_dir = os.path.join(self.root_dir, self.config_subdir)
        missing, deployed, total = [], 0, 0
        try:
            names = os.listdir(cfg_dir) if os.path.isdir(cfg_dir) else []
            lows = {n.lower() for n in names}
            for dev in (self.devices or {}).values():
                total += 1
                if not isinstance(dev, dict):
                    missing.append(str(dev))
                    continue
                cfg = (dev.get('config_file') or '').strip()
                name = dev.get('device_name', '?')
                if not cfg:
                    missing.append(name)
                    continue
                base = os.path.basename(cfg).lower()
                stem = base.rsplit('.', 1)[0] if '.' in base else base
                if base in lows or ('end_' + base) in lows or \
                        ('end_' + stem + '.cfg') in lows or ('end_' + stem + '.txt') in lows:
                    if any(x in lows for x in ('end_' + base, 'end_' + stem + '.cfg',
                                               'end_' + stem + '.txt')):
                        deployed += 1
                    continue
                missing.append(name)
        except Exception:
            pass
        return missing, deployed, total

    def scan_missing_version_files(self):
        """设备表引用的版本文件在 version/ 目录缺失的设备名列表；未填版本文件的设备跳过。"""
        missing = []
        try:
            lows = {n.lower() for n in
                    (os.listdir(self.version_dir) if os.path.isdir(self.version_dir) else [])}
            for dev in (self.devices or {}).values():
                if not isinstance(dev, dict):
                    continue
                vf = (dev.get('version_file') or '').strip()
                if vf and os.path.basename(vf).lower() not in lows:
                    missing.append(dev.get('device_name', '?'))
        except Exception:
            pass
        return missing

    def archive_transfer_log_for_sns(self, sn_norms=None):
        """把 tftp_transfers.log 里指定 SN 的记录行归档到
        logs/tftp_transfers_archive/<时间戳>_<SN>.log，主日志重写为剩余行。

        用途：删除设备 / 清空已下发标记后，设备状态不再被历史传输记录
        判定为「已拉取配置 / 升级中」，重新开局回到干净的「待开局」。

        sn_norms：SN 列表（原始形态即可，内部归一化）；None 表示归档全部。
        返回归档的行数；主日志不存在时返回 0（安全，不报错）。
        安全策略：先写归档文件成功，再重写主日志；归档失败则主日志不动。
        """
        if not self.root_dir:
            return 0
        log_path = os.path.join(self.root_dir, 'logs', 'tftp_transfers.log')
        if not os.path.isfile(log_path):
            return 0
        target = None
        if sn_norms is not None:
            target = set(self.normalize_sn(s) for s in sn_norms if self.normalize_sn(s))
            if not target:
                return 0
        kept, archived_by_sn = [], {}
        try:
            with open(log_path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except Exception:
                        kept.append(line)   # 坏行原样保留，不丢数据
                        continue
                    fn = str(rec.get('filename', ''))
                    fn_base = os.path.basename(fn).upper().replace(':', '').replace('-', '')
                    if fn_base.startswith('END_'):
                        kept.append(line)   # end_*.cfg 是结果文件，不算传输记录
                        continue
                    parts = fn_base.rsplit('.', 1)
                    if len(parts) != 2:
                        kept.append(line)   # 无扩展名（如脚本路径），不是设备传输
                        continue
                    sn_norm = parts[0]
                    if not sn_norm:
                        kept.append(line)
                        continue
                    if target is not None and sn_norm not in target:
                        kept.append(line)
                        continue
                    archived_by_sn.setdefault(sn_norm, []).append(line)
        except Exception as e:
            self.logger("读取传输日志失败: {}".format(e))
            return 0
        if not archived_by_sn:
            return 0
        # 1) 先写归档文件（每 SN 一个，含时间戳），失败则整体放弃，主日志不动
        try:
            ts = datetime.now().strftime('%Y%m%d_%H%M%S')
            arc_dir = os.path.join(self.root_dir, 'logs', 'tftp_transfers_archive')
            os.makedirs(arc_dir, exist_ok=True)
            for sn_norm, lines in archived_by_sn.items():
                arc_path = os.path.join(arc_dir, '{}_{}.log'.format(ts, sn_norm))
                with open(arc_path, 'w', encoding='utf-8') as f:
                    f.write('\n'.join(lines) + '\n')
        except Exception as e:
            self.logger("归档传输日志失败(写归档文件): {}".format(e))
            return 0
        # 2) 归档成功后再重写主日志（仅保留未归档行）
        try:
            with open(log_path, 'w', encoding='utf-8') as f:
                if kept:
                    f.write('\n'.join(kept) + '\n')
        except Exception as e:
            self.logger("归档后重写传输日志失败: {}".format(e))
            return 0
        total = sum(len(v) for v in archived_by_sn.values())
        self.logger("已归档传输记录 {} 条（SN: {}）".format(
            total, ', '.join(sorted(archived_by_sn.keys()))))
        return total

    def restore_end_cfg_files(self, sn_norms=None):
        """把 end_<原名>.cfg 回滚成原名——新一轮开局可以直接再用。

        v9.8 数据安全铁律：end_<原名>.cfg 是 {SN}.cfg 被 TFTP 拉走后 **os.rename**
        得到的唯一副本（见 _maybe_rename_after_download，是改名不是拷贝）。
        绝不能 os.remove —— 清一次「已下发标记」就把用户的配置源文件永久删掉
        （沙箱删除无回收站，几十台设备 = 灾难）。

        行为：
          · 原名 <X>.cfg 不存在        → rename 回 <X>.cfg（restored）
          · 原名已存在（用户放了新配置）→ end_ 移到 _archive_end/<时间戳>_end_<X>.cfg（archived）

        sn_norms 为 None 表示全部；否则按「end_ 之后那段」归一化比对
        （end_ 前缀跟的是下载文件名，可能是自定义名而不等于 SN）。
        返回 (restored, archived)。
        """
        targets = None
        if sn_norms:
            targets = set(self.normalize_sn(s) for s in sn_norms if s)
        restored = archived = 0
        for d in self.end_cfg_dirs():
            if not (d and os.path.isdir(d)):
                continue
            try:
                names = os.listdir(d)
            except Exception:
                continue
            for fn in names:
                low = fn.lower()
                if not (low.startswith('end_') and low.endswith('.cfg')):
                    continue
                rest = fn[4:-4]
                if targets is not None and self.normalize_sn(rest) not in targets:
                    continue
                src = os.path.join(d, fn)
                dst = os.path.join(d, rest + '.cfg')
                if not os.path.exists(dst):
                    try:
                        os.rename(src, dst)
                        restored += 1
                    except Exception as e:
                        self.logger("回滚 {} 失败: {}".format(fn, e))
                else:
                    # 原名已存在（用户重新放了新配置）→ end_ 归档保留，绝不删
                    try:
                        arch_dir = os.path.join(d, '_archive_end')
                        os.makedirs(arch_dir, exist_ok=True)
                        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
                        ap = os.path.join(arch_dir, '{}_end_{}.cfg'.format(ts, rest))
                        k = 1
                        while os.path.exists(ap):
                            ap = os.path.join(arch_dir, '{}_end_{}_{}.cfg'.format(ts, rest, k))
                            k += 1
                        os.rename(src, ap)
                        archived += 1
                    except Exception as e:
                        self.logger("归档 {} 失败: {}".format(fn, e))
        return restored, archived

    def restore_end_cfg_for_sn(self, sn_norm):
        """删除设备 / 清空标记时：把该 SN 的 end_ 配置回滚为可下发状态（不删除）。

        返回处理数量（回滚 + 归档）。替代原 _delete_end_cfg_for_sn（会永久删配置）。
        """
        if not sn_norm:
            return 0
        restored, archived = self.restore_end_cfg_files([sn_norm])
        if restored or archived:
            self.logger("配置回滚 {} 个、归档 {} 个（end_ 已还原为可下发状态，未删除）".format(
                restored, archived))
        return restored + archived
