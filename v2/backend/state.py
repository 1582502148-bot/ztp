# -*- coding: utf-8 -*-
"""v2 后端运行时状态（唯一状态源）：配置装载、服务实例、资产/预检装配。

设计要点
--------
  · 业务实现全在仓库根目录的无 GUI 模块里，这里只做「装配 + 持久化」；
  · TFTP/DHCP 的启停用同一把锁串行化，避免预检动作与页面按钮并发启动；
  · 所有状态变化都经 bus 广播，WebSocket 层只是订阅者。
"""

import json
import os
import re
import threading
import time
import ipaddress
from collections import Counter, deque
from datetime import datetime

from . import APP_ROOT

from bus import bus
from tftp_service import ZTPTFTPServer
from dhcp_service import ZTPDHCPService
from device_assets import DeviceAssets
from deploy_preflight import PreflightContext, run_preflight, EXPECTED_BOOTFILE
import model_store

CONFIG_NAME = 'ztp_config.json'

# 设备状态口径与 device_assets 完全一致，仅用于稳定排序
STATUS_ORDER = ('待开局', '已拉取配置', '升级中', '已下发配置', '传输失败')

FAIL_WORDS = ('中断', '失败', '异常', '未找到')


def _listdir(path):
    try:
        return os.listdir(path) if os.path.isdir(path) else []
    except Exception:
        return []


def _file_in(name_set, filename):
    """设备表里的文件名是否真在磁盘上（含已下发后 end_ 前缀的形态）。"""
    base = os.path.basename(filename or '').lower()
    if not base:
        return False
    if base in name_set:
        return True
    stem = base.rsplit('.', 1)[0]
    return any(x in name_set for x in ('end_' + base, 'end_' + stem + '.cfg', 'end_' + stem + '.txt'))


def _is_ipv4(text):
    try:
        ipaddress.IPv4Address(str(text or '').strip())
        return True
    except Exception:
        return False


def _mask_valid(mask):
    """掩码必须是连续 1 前缀（255.255.255.0 合法，255.0.255.0 不合法）。"""
    try:
        ipaddress.IPv4Network('0.0.0.0/%s' % mask)
        return True
    except Exception:
        return False


def _same_subnet(ip1, ip2, mask):
    try:
        n1 = ipaddress.ip_network('%s/%s' % (ip1, mask), strict=False)
        n2 = ipaddress.ip_network('%s/%s' % (ip2, mask), strict=False)
        return n1.network_address == n2.network_address
    except Exception:
        return False


def validate_dhcp(cfg):
    """DHCP 参数权威校验（前端提示用同一份口径）。

    返回 (errors, warnings)：errors 阻止保存；warnings 允许保存但提示用户。
    """
    cfg = cfg or {}
    errors, warnings = [], []
    labels = {'server_ip': '服务器IP', 'pool_start': '地址池开始', 'pool_end': '地址池结束',
              'gateway': '网关', 'tftp': 'option66'}
    values = {}
    for key, label in labels.items():
        v = (cfg.get(key) or '').strip()
        values[key] = v
        if v and not _is_ipv4(v):
            errors.append('%s 不是合法 IPv4 地址：%s' % (label, v))
    mask = (cfg.get('subnet') or '255.255.255.0').strip()
    if not _mask_valid(mask):
        errors.append('子网掩码不合法：%s（需连续 1 前缀，如 255.255.255.0）' % mask)
    if errors:
        return errors, warnings

    server_ip = values['server_ip']
    if not server_ip:
        errors.append('服务器IP(本机) 不能为空')
        return errors, warnings

    start, end = values['pool_start'], values['pool_end']
    if start and end:
        a = int(ipaddress.IPv4Address(start))
        b = int(ipaddress.IPv4Address(end))
        if a > b:
            errors.append('地址池开始 %s 不能大于地址池结束 %s' % (start, end))
        elif b - a + 1 > 4096:
            warnings.append('地址池跨度 %d 个地址，偏大；开局场景一般 50~100 个足够' % (b - a + 1))
        if not _same_subnet(start, end, mask):
            errors.append('地址池开始与结束不在同一子网（掩码 %s）' % mask)
        for label, ip in (('地址池开始', start), ('地址池结束', end)):
            if not _same_subnet(server_ip, ip, mask):
                warnings.append('%s %s 与服务器IP %s 不在同一子网（掩码 %s），设备可能拿不到地址'
                                % (label, ip, server_ip, mask))
        if a <= int(ipaddress.IPv4Address(server_ip)) <= b:
            warnings.append('服务器IP %s 落在地址池内，建议把本机地址排除在池外，避免 IP 冲突' % server_ip)
    else:
        if not start:
            errors.append('地址池开始不能为空')
        if not end:
            errors.append('地址池结束不能为空')

    gateway = values['gateway']
    if gateway and not _same_subnet(server_ip, gateway, mask):
        warnings.append('网关 %s 与服务器IP %s 不在同一子网，请确认是否填错' % (gateway, server_ip))

    bootfile = (cfg.get('bootfile') or '').strip()
    if bootfile and bootfile != EXPECTED_BOOTFILE:
        warnings.append('option67 当前为 %s，推荐 %s，否则交换机拉不到引导脚本'
                        % (bootfile, EXPECTED_BOOTFILE))
    return errors, warnings


def validate_model(name, info):
    """型号条目的权威校验（前端抽屉同口径，保存前还会再核一次）。

    占位符是硬约束：{ipe}/{patch} 会在脚本生成时被替换成设备文件名，
    漏写或多写都不会报错，只会静默烤出错误命令——所以在这里拦住。
    """
    info = info if isinstance(info, dict) else {}
    errors, warnings = [], []
    name = (name or '').strip()
    if not name:
        errors.append('型号名称不能为空')
    elif re.search(r'[\\/:*?"<>|]', name):
        errors.append('型号名称不能含 \\ / : * ? " < > | 等特殊字符')

    up = (info.get('upgrade_command') or '').strip()
    if not up:
        warnings.append('升级命令为空，该型号暂不能用于生成升级脚本')
    elif '{ipe}' not in up:
        errors.append('升级命令必须包含 {ipe} 占位符，否则所有设备会烤成同一个写死的文件名')

    upp = (info.get('upgrade_with_patch_command') or '').strip()
    if upp and ('{ipe}' not in upp or '{patch}' not in upp):
        errors.append('升级+补丁命令必须同时包含 {ipe} 与 {patch} 占位符')

    patch = (info.get('patch_command') or '').strip()
    if patch and '{patch}' not in patch:
        errors.append('补丁命令必须包含 {patch} 占位符')
    if (info.get('default_patch') or '').strip() and not patch:
        warnings.append('填了默认补丁文件但补丁命令为空，设备不会刷补丁')
    if patch and not (info.get('default_patch') or '').strip():
        warnings.append('有补丁命令但默认补丁文件为空，按单设备填写补丁文件名即可')

    for key, label in (('upgrade_command', '升级命令'),
                       ('upgrade_with_patch_command', '升级+补丁命令'),
                       ('patch_command', '补丁命令')):
        for ph in re.findall(r'\{[^{}]*\}', info.get(key) or ''):
            if ph not in ('{ipe}', '{patch}'):
                warnings.append('%s含未知占位符 %s（不会被替换，请检查大小写）' % (label, ph))
    if not (info.get('reboot_command') or '').strip():
        warnings.append('重启命令为空，设备升级后不会自动重启')
    return errors, warnings


class AppState(object):
    """后端唯一状态容器：一个进程一个实例，由 server.py / desktop.py 传入。"""

    def __init__(self, app_root=None):
        self.app_root = os.path.abspath(app_root or APP_ROOT)
        self.config_path = os.path.join(self.app_root, CONFIG_NAME)
        self.session_start = datetime.now()
        self.config = {}
        self.tftp = ZTPTFTPServer()
        self.dhcp = ZTPDHCPService()
        self._lock = threading.RLock()
        from .dhcp_tracker import DHCPTracker
        self.dhcp_tracker = DHCPTracker()
        from .netconf_manager import NetconfSession
        self.netconf = NetconfSession()
        from .recall_manager import RecallManager
        self.recall = RecallManager(self)
        from .auto_recall_host import AutoRecallHost
        self.autorecall = AutoRecallHost(self)
        self._missing_drives = set()
        self.load()
        self.ensure_layout()

    def ensure_layout(self):
        """首次运行建好目录骨架：分发包解压后打开即可用，不需要用户手建文件夹。"""
        for path in (self.tftp_root, self.config_dir, self.version_dir,
                     os.path.join(self.tftp_root, 'logs'),
                     os.path.join(self.tftp_root, 'scripts')):
            try:
                os.makedirs(path, exist_ok=True)
            except Exception as e:
                bus.log('WARN', '[目录] 创建 %s 失败：%s' % (path, e), source='CONFIG')

    # ---------------------------------------------------------------- 配置
    def load(self):
        data = {}
        if os.path.isfile(self.config_path):
            try:
                with open(self.config_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
            except Exception as e:
                bus.log('ERROR', '[配置] 读取 %s 失败：%s' % (self.config_path, e), source='CONFIG')
                data = {}
        self.config = data if isinstance(data, dict) else {}
        if not isinstance(self.config.get('devices'), dict):
            self.config['devices'] = {}
        if not isinstance(self.config.get('device_models'), dict) or not self.config['device_models']:
            self.config['device_models'] = model_store.default_models()
        for key in ('dhcp', 'tftp'):
            if not isinstance(self.config.get(key), dict):
                self.config[key] = {}
        self.apply_services()
        return self.config

    def save(self):
        with self._lock:
            tmp = self.config_path + '.tmp'
            try:
                with open(tmp, 'w', encoding='utf-8') as f:
                    json.dump(self.config, f, ensure_ascii=False, indent=2)
                os.replace(tmp, self.config_path)
            finally:
                if os.path.isfile(tmp):
                    try:
                        os.remove(tmp)
                    except Exception:
                        pass
        bus.log('INFO', '[配置] 已保存 %s' % self.config_path, source='CONFIG')
        return True

    def _resolve(self, value, fallback):
        value = (value or '').strip()
        if not value:
            return os.path.normpath(fallback)
        path = value if os.path.isabs(value) else os.path.join(self.app_root, value)
        path = os.path.normpath(path)
        # 配置可能来自别人的机器（盘符不存在）：退回本机默认目录，避免整页因路径失效而不可用
        drive = os.path.splitdrive(path)[0]
        if drive and not os.path.exists(drive + os.sep):
            if path not in self._missing_drives:
                self._missing_drives.add(path)
                bus.log('WARN', '[配置] %s 所在磁盘不存在，本次改用默认目录 %s'
                        % (path, os.path.normpath(fallback)), source='CONFIG')
            return os.path.normpath(fallback)
        return path

    @property
    def tftp_root(self):
        return self._resolve((self.config.get('tftp') or {}).get('root_dir'), self.app_root)

    @property
    def tftp_port(self):
        try:
            return int((self.config.get('tftp') or {}).get('port') or 69)
        except Exception:
            return 69

    @property
    def config_dir(self):
        return self._resolve(self.config.get('config_dir'),
                             os.path.join(self.tftp_root, 'configuration'))

    @property
    def version_dir(self):
        return self._resolve(self.config.get('version_dir'),
                             os.path.join(self.tftp_root, 'version'))

    @property
    def devices(self):
        # 必须返回 config 里的同一个 dict：空表时 {} 是假值，用 `or {}` 会返回新对象，
        # 调用方写入后会丢（批量添加完 save() 存的仍是空表）
        d = self.config.get('devices')
        if not isinstance(d, dict):
            d = {}
            self.config['devices'] = d
        return d

    @property
    def models(self):
        m = self.config.get('device_models')
        if not isinstance(m, dict):
            m = {}
            self.config['device_models'] = m
        return m

    def apply_services(self):
        """把配置投影到服务实例（不启动任何东西）。"""
        t = self.config.get('tftp') or {}
        d = self.config.get('dhcp') or {}
        self.tftp.root_dir = self.tftp_root
        self.tftp.port = self.tftp_port
        try:
            self.tftp.default_blksize = int(t.get('blksize') or 512)
        except Exception:
            pass
        self.dhcp.server_ip = d.get('server_ip') or '192.168.1.10'
        self.dhcp.pool_start = d.get('pool_start') or '192.168.1.100'
        self.dhcp.pool_end = d.get('pool_end') or '192.168.1.200'
        self.dhcp.subnet_mask = d.get('subnet') or '255.255.255.0'
        self.dhcp.gateway = d.get('gateway') or '192.168.1.1'
        try:
            self.dhcp.lease_time = int(d.get('lease') or 3600)
        except Exception:
            pass
        self.dhcp.tftp_server = d.get('tftp') or ''
        self.dhcp.bootfile = d.get('bootfile') or EXPECTED_BOOTFILE

    # ---------------------------------------------------------------- 服务
    @staticmethod
    def _wait_start(getter, timeout=1.5):
        """等服务线程完成 bind：成功返回 True；出现「启动失败」日志立即返回 False。"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if getter():
                return True
            for ev in bus.recent_logs(3):
                text = (ev.get('payload') or {}).get('text') or ''
                if '启动失败' in text:
                    return False
            time.sleep(0.02)
        return getter()

    @staticmethod
    def _last_error(source, fallback):
        for ev in reversed(bus.recent_logs(20)):
            payload = ev.get('payload') or {}
            if payload.get('level') in ('ERROR', 'WARN') and ('失败' in (payload.get('text') or '')):
                return payload.get('text')
        return fallback

    def start_tftp(self, port=None):
        with self._lock:
            self.apply_services()
            if port:
                self.tftp.port = int(port)
            if self.tftp.running:
                return {'ok': True, 'message': 'TFTP 已在运行（端口 %d）' % self.tftp.port,
                        'running': True}
            self.tftp.start()
            ok = self._wait_start(lambda: self.tftp.running)
            if ok:
                return {'ok': True,
                        'message': 'TFTP 已启动，监听 0.0.0.0:%d，根目录 %s'
                                   % (self.tftp.port, self.tftp_root),
                        'running': True}
            return {'ok': False,
                    'message': self._last_error(
                        'TFTP',
                        'TFTP 启动失败：端口 %d 可能被占用或需要管理员权限' % self.tftp.port),
                    'running': False}

    def stop_tftp(self):
        with self._lock:
            if not self.tftp.running:
                return {'ok': True, 'message': 'TFTP 未在运行', 'running': False}
            self.tftp.stop()
            return {'ok': True, 'message': 'TFTP 已停止', 'running': False}

    # ---------------------------------------------------------------- TFTP 页
    def update_tftp_config(self, data):
        """更新 TFTP 根目录 / 端口 / 块大小（只白名单字段，落盘）。"""
        if not isinstance(data, dict):
            return {'ok': False, 'message': '参数必须是对象'}
        t = self.config.setdefault('tftp', {})
        if 'root_dir' in data:
            root = (data.get('root_dir') or '').strip()
            if not root:
                return {'ok': False, 'message': 'TFTP 根目录不能为空'}
            if not os.path.isdir(self._resolve(root, root)):
                return {'ok': False, 'message': '目录不存在：%s' % root}
            t['root_dir'] = root
        if 'port' in data:
            try:
                port = int(data.get('port') or 69)
            except Exception:
                return {'ok': False, 'message': '端口必须是整数'}
            if not (1 <= port <= 65535):
                return {'ok': False, 'message': '端口范围 1-65535'}
            t['port'] = port
        if 'blksize' in data:
            try:
                blk = int(data.get('blksize') or 1468)
            except Exception:
                return {'ok': False, 'message': '块大小必须是整数'}
            if not (512 <= blk <= 1468):
                return {'ok': False, 'message': '块大小范围 512-1468（超过 1468 会触发 IP 分片）'}
            t['blksize'] = blk
        self.apply_services()
        self.save()
        return {'ok': True, 'message': 'TFTP 参数已保存', 'tftp': self.status()['tftp']}

    def tftp_template_config(self):
        """交换机配置模板参数：auto_follow 时 PC IP 跟随 DHCP 选定网卡 / option66。"""
        tpl = self.config.get('switch_template') or {}
        d = self.config.get('dhcp') or {}
        followed = (d.get('tftp') or '').strip() or (d.get('server_ip') or '').strip()
        auto = bool(tpl.get('auto_follow', True))
        pc_ip = followed if auto else (tpl.get('pc_ip') or '').strip()
        if not pc_ip:
            from .nets import primary_ip
            pc_ip = primary_ip()[0] or ''
        parts = pc_ip.split('.') if pc_ip.count('.') == 3 else []
        derived_net = '.'.join(parts[:3]) + '.0' if parts else ''
        derived_gw = '.'.join(parts[:3]) + '.1' if parts else ''
        return {
            'auto_follow': auto,
            'pc_ip': pc_ip,
            'followed_ip': followed,
            'gateway': (tpl.get('gateway') or '').strip() or derived_gw,
            'network': (tpl.get('network') or '').strip() or derived_net,
            'mask': (tpl.get('mask') or '').strip() or '255.255.255.0',
            'bootfile': d.get('bootfile') or EXPECTED_BOOTFILE,
        }

    def update_template_config(self, data):
        """保存模板参数（auto_follow / pc_ip / gateway / network / mask）。"""
        if not isinstance(data, dict):
            return {'ok': False, 'message': '参数必须是对象'}
        tpl = self.config.setdefault('switch_template', {})
        if 'auto_follow' in data:
            tpl['auto_follow'] = bool(data.get('auto_follow'))
        for key in ('pc_ip', 'gateway', 'network', 'mask'):
            if key in data:
                tpl[key] = (data.get(key) or '').strip()
        self.save()
        return {'ok': True, 'message': '模板参数已保存', 'template': self.tftp_template_config()}

    def active_transfers_view(self):
        """活动传输快照（只读拷贝，前端不直接摸服务内部结构）。"""
        rows = []
        try:
            with self.tftp._lock:
                items = list((self.tftp.active_transfers or {}).items())
            for key, t in items:
                t = dict(t or {})
                t['key'] = str(key)
                t.setdefault('status', '')
                t.setdefault('sent', 0)
                t.setdefault('filesize', 0)
                rows.append(t)
        except Exception:
            pass
        rows.sort(key=lambda r: r.get('start_time') or 0, reverse=True)
        return rows

    def start_dhcp(self):
        with self._lock:
            self.apply_services()
            if self.dhcp.running:
                return {'ok': True, 'message': 'DHCP 已在运行（%s）' % self.dhcp.server_ip,
                        'running': True}
            self.dhcp.start()
            ok = self._wait_start(lambda: self.dhcp.running)
            if ok:
                return {'ok': True,
                        'message': 'DHCP 已启动：%s，地址池 %s-%s'
                                   % (self.dhcp.server_ip, self.dhcp.pool_start, self.dhcp.pool_end),
                        'running': True}
            return {'ok': False,
                    'message': self._last_error(
                        'DHCP',
                        'DHCP 启动失败：UDP 67 需要管理员权限，或被其他 DHCP 占用'),
                    'running': False}

    def stop_dhcp(self):
        with self._lock:
            if not self.dhcp.running:
                return {'ok': True, 'message': 'DHCP 未在运行', 'running': False}
            self.dhcp.stop()
            return {'ok': True, 'message': 'DHCP 已停止', 'running': False}

    # ---------------------------------------------------------------- 连接记录
    def connections_view(self, limit=500):
        """连接记录：传输日志 + SN/设备名反推 + 文件类型归并。"""
        assets = self.assets()
        rows = []
        for rec in self.recent_transfers(limit):
            filename = str(rec.get('filename') or '')
            sn, dev_name = assets.infer_device_from_filename(filename)
            ext = os.path.splitext(filename)[1].lower()
            ftype = ('配置' if ext in ('.cfg', '.txt') else
                     '版本' if ext in ('.ipe', '.bin') else
                     '补丁' if ext == '.pat' else
                     '脚本' if ext == '.py' else '其他')
            client = str(rec.get('client') or '')
            rows.append({
                'timestamp': rec.get('timestamp') or '',
                'client': client,
                'ip': client.split(':')[0] if client else '',
                'sn': sn, 'device_name': dev_name,
                'filename': filename, 'type': ftype,
                'filesize': rec.get('filesize') or 0,
                'status': rec.get('status') or '',
                'elapsed_sec': rec.get('elapsed_sec'),
                'speed_bps': rec.get('speed_bps') or 0,
                'ok': rec.get('status') == '完成',
            })
        return {
            'connections': rows,
            'log_path': os.path.join(self.tftp_root, 'logs', 'tftp_transfers.log'),
        }

    # ---------------------------------------------------------------- 下发监控
    def recent_transfers(self, limit=200):
        """读 logs/tftp_transfers.log 最近 N 条（JSON Lines），新的在前。"""
        path = os.path.join(self.tftp_root, 'logs', 'tftp_transfers.log')
        rows = deque(maxlen=limit)
        if os.path.isfile(path):
            try:
                with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            rec = json.loads(line)
                        except Exception:
                            continue
                        if isinstance(rec, dict):
                            rows.append(rec)
            except Exception:
                pass
        out = list(rows)
        out.reverse()
        return out

    def monitor_view(self):
        """下发监控一屏数据：设备状态 + 连接记录 + 活动传输 + 汇总。"""
        rows = self.devices_view()
        counts = Counter(r['status'] for r in rows)
        active = self.active_transfers_view()
        return {
            'devices': rows,
            'summary': {k: counts.get(k, 0) for k in STATUS_ORDER},
            'connections': self.recent_transfers(200),
            'active': active,
            'services': self.status(),
        }

    def status(self):
        return {
            'tftp': {
                'running': bool(self.tftp.running),                'port': self.tftp.port,
                'host': self.tftp.host,
                'root_dir': self.tftp_root,
                'blksize': self.tftp.default_blksize,
                'active': len(self.tftp.active_transfers or {}),
            },
            'dhcp': {
                'running': bool(self.dhcp.running),
                'server_ip': self.dhcp.server_ip,
                'pool_start': self.dhcp.pool_start,
                'pool_end': self.dhcp.pool_end,
                'subnet': self.dhcp.subnet_mask,
                'gateway': self.dhcp.gateway,
                'lease': self.dhcp.lease_time,
                'tftp_server': self.dhcp.tftp_server,
                'bootfile': self.dhcp.bootfile,
                'leases': len(self.dhcp.leases or {}),
                'offered': len(self.dhcp.offered or {}),
            },
        }

    # ---------------------------------------------------------------- 资产
    def assets(self):
        return DeviceAssets(
            root_dir=self.tftp_root,
            config_dir=self.config_dir,
            version_dir=self.version_dir,
            config_subdir='configuration',
            devices=self.devices,
            logger=lambda m: bus.log('INFO', '[资产] %s' % m, source='ASSETS'),
            session_start=self.session_start,
        )

    def devices_view(self):
        assets = self.assets()
        index = assets.load_transfer_index()
        cfg_files = {n.lower() for n in _listdir(self.config_dir)}
        ver_files = {n.lower() for n in _listdir(self.version_dir)}
        rows = []
        for key, dev in (self.devices or {}).items():
            dev = dev if isinstance(dev, dict) else {}
            cfg = (dev.get('config_file') or '').strip()
            ver = (dev.get('version_file') or '').strip()
            pat = (dev.get('patch_file') or '').strip()
            rows.append({
                'key': str(key),
                'device_name': dev.get('device_name') or str(key),
                'sn': dev.get('sn') or '',
                'model': dev.get('model') or '',
                'config_file': cfg,
                'version_file': ver,
                'patch_file': pat,
                'status': assets.derive_device_status(dev.get('sn') or '', index),
                'config_missing': not _file_in(cfg_files, cfg),
                'version_missing': bool(ver) and not _file_in(ver_files, ver),
                'patch_missing': bool(pat) and not _file_in(ver_files, pat),
            })
        rows.sort(key=lambda r: (STATUS_ORDER.index(r['status']) if r['status'] in STATUS_ORDER else 99,
                                 r['device_name']))
        return rows

    # ---------------------------------------------------------------- 设备表写操作
    @staticmethod
    def normalize_device(name, info):
        """字段补齐 + SN 归一化（大写去冒号破折号，与传输日志解析同口径）。"""
        info = info if isinstance(info, dict) else {}
        return {
            'device_name': (info.get('device_name') or name or '').strip(),
            'sn': DeviceAssets.normalize_sn(info.get('sn')),
            'model': (info.get('model') or '').strip(),
            'config_file': (info.get('config_file') or '').strip(),
            'version_file': (info.get('version_file') or '').strip(),
            'patch_file': (info.get('patch_file') or '').strip(),
        }

    def validate_devices(self, devices):
        """设备表校验：重复 SN 与未知型号是硬错误（会烤错配置/脚本），其余告警。"""
        errors, warnings = [], []
        seen_sn = {}
        for name, dev in (devices or {}).items():
            if not dev.get('device_name'):
                errors.append('存在设备名为空的行')
            elif re.search(r'[\\/:*?"<>|]', dev['device_name']):
                errors.append('设备 %s 名称含特殊字符' % name)
            sn = dev.get('sn') or ''
            if not sn:
                warnings.append('设备 %s 未填 SN，无法按 SN 自动匹配配置与推导状态' % name)
            elif sn in seen_sn:
                errors.append('设备 %s 与 %s 的 SN 重复（%s），两台设备会抢同一份配置'
                              % (name, seen_sn[sn], sn))
            else:
                seen_sn[sn] = name
            model = dev.get('model') or ''
            if model and model not in self.models:
                errors.append('设备 %s 的型号「%s」不在型号库中——请先到型号页添加或从下拉选择'
                              % (name, model))
            if not dev.get('config_file'):
                warnings.append('设备 %s 未指定配置文件，部署预检会标为缺失' % name)
        return errors, warnings

    def update_devices(self, devices):
        """整表保存设备表：归一化 → 校验 → 落盘。"""
        if not isinstance(devices, dict):
            return {'ok': False, 'message': 'devices 必须是 {设备名: {字段}} 对象'}
        normalized = {name: self.normalize_device(name, info) for name, info in devices.items()}
        # SN 已填但配置留空的，按 SN 自动匹配（与 v1 on_sn_changed / 批量导入同口径）
        assets = self.assets()
        for dev in normalized.values():
            if dev['sn'] and not dev['config_file']:
                dev['config_file'] = assets.find_config_file_for_sn(dev['sn'])
        errors, warnings = self.validate_devices(normalized)
        if errors:
            return {'ok': False, 'message': errors[0], 'errors': errors, 'warnings': warnings}
        self.config['devices'] = normalized
        self.save()
        return {'ok': True, 'message': '设备表已保存（%d 台）' % len(normalized),
                'warnings': warnings, 'devices': normalized}

    def batch_add_devices(self, sns, model=''):
        """粘贴 SN 批量建设备：按 SN 自动匹配配置文件，已存在的 SN 跳过。"""
        added, skipped = [], []
        devices = self.devices
        existing_sns = {d.get('sn'): k for k, d in devices.items() if d.get('sn')}
        for raw in sns or []:
            sn = DeviceAssets.normalize_sn(raw)
            if not sn:
                continue
            if sn in existing_sns:
                skipped.append(sn)
                continue
            name = sn
            i = 1
            while name in devices:
                i += 1
                name = '%s_%d' % (sn, i)
            dev = self.normalize_device(name, {'sn': sn, 'model': model})
            dev['config_file'] = self.assets().find_config_file_for_sn(sn)
            devices[name] = dev
            existing_sns[sn] = name
            added.append(sn)
        if added:
            self.save()
        return {'ok': True, 'added': added, 'skipped': skipped,
                'message': '新增 %d 台，跳过 %d 台（SN 已存在）' % (len(added), len(skipped)),
                'devices': devices}

    # ---------------------------------------------------------------- 扫描配置目录
    def scan_config_dir(self):
        """扫描 configuration 目录：文件名去掉后缀即 SN（.cfg 优先于同名 .txt）。"""
        path = self.config_dir
        if not os.path.isdir(path):
            return {'ok': False, 'message': '配置目录不存在：%s' % path, 'items': []}
        pairs, seen = [], set()
        names = sorted(os.listdir(path), key=lambda n: (os.path.splitext(n)[1].lower() != '.cfg',
                                                        n.lower()))
        for name in names:
            if name.startswith('.'):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext not in ('.cfg', '.txt'):
                continue
            sn = name[:-len(ext)]
            if not sn or sn.upper() in seen:
                continue
            seen.add(sn.upper())
            pairs.append({'sn': sn, 'file': name})
        if not pairs:
            return {'ok': False, 'dir': path, 'items': [], 'count': 0,
                    'message': '配置目录里没有 .cfg/.txt 配置：%s' % path}
        return {'ok': True, 'dir': path, 'items': pairs, 'count': len(pairs),
                'message': '扫描到 %d 个配置文件' % len(pairs)}

    def import_devices_file(self, path):
        """按 v1 列结构导入设备（设备名称/SN序列号/设备型号/版本文件/配置文件/补丁文件）。

        同名或缺必需字段（设备名/SN/型号）的行跳过，与 v1 行为一致。
        """
        if not path:
            return {'ok': False, 'message': '未选择文件'}
        if not os.path.isfile(path):
            return {'ok': False, 'message': '文件不存在：%s' % path}
        from xlsx_io import cell_str
        rows_in = []
        try:
            if path.lower().endswith('.json'):
                with open(path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                items = data if isinstance(data, list) else [
                    dict(v, 设备名称=k) if isinstance(v, dict) else {} for k, v in (data or {}).items()]
                for item in items:
                    if isinstance(item, dict):
                        rows_in.append({k: str(v or '') for k, v in item.items()})
            else:
                # 与型号导入同一读取路径：xlsx 优先 pandas，未装回退标准库；csv 走标准库
                headers, raw = model_store.read_models_table(path)
                col = {h: i for i, h in enumerate(headers or [])}
                for row in raw:
                    rows_in.append({h: cell_str(row, col, h) for h in (headers or [])})
        except Exception as e:
            return {'ok': False, 'message': '读取文件失败：%s' % e}

        aliases = {'device_name': ('设备名称', 'device_name'), 'sn': ('SN序列号', 'SN', 'sn'),
                   'model': ('设备型号', '型号', 'model'), 'config_file': ('配置文件', 'config_file'),
                   'version_file': ('版本文件', 'version_file'), 'patch_file': ('补丁文件', 'patch_file')}
        added, skipped = 0, 0
        devices = self.devices
        unknown_models = set()
        for row in rows_in:
            def pick(key):
                for a in aliases[key]:
                    if row.get(a):
                        return row[a]
                return ''
            name = pick('device_name').strip()
            sn = DeviceAssets.normalize_sn(pick('sn'))
            model = pick('model').strip()
            if not name or not sn or not model or name in devices:
                skipped += 1
                continue
            if model not in self.models:
                unknown_models.add(model)
            dev = self.normalize_device(name, {
                'sn': sn, 'model': model, 'config_file': pick('config_file'),
                'version_file': pick('version_file'), 'patch_file': pick('patch_file')})
            if not dev['config_file']:
                dev['config_file'] = self.assets().find_config_file_for_sn(sn)
            devices[name] = dev
            added += 1
        if added:
            self.save()
        msg = '导入 %d 台，跳过 %d 台（重复或信息不完整）' % (added, skipped)
        if unknown_models:
            msg += '；注意型号不在型号库：%s（保存设备表前需先补型号）' % '、'.join(sorted(unknown_models))
        return {'ok': True, 'message': msg, 'devices': devices}

    def _today_transfers(self, today):
        done = bad = 0
        path = os.path.join(self.tftp_root, 'logs', 'tftp_transfers.log')
        if not os.path.isfile(path):
            return done, bad
        try:
            with open(path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if not line or today not in line:
                        continue
                    try:
                        rec = json.loads(line)
                    except Exception:
                        continue
                    if not str(rec.get('timestamp', '')).startswith(today):
                        continue
                    st = str(rec.get('status', ''))
                    if st == '完成':
                        done += 1
                    elif any(k in st for k in FAIL_WORDS):
                        bad += 1
        except Exception:
            pass
        return done, bad

    def overview(self):
        rows = self.devices_view()
        counts = Counter(r['status'] for r in rows)
        today = time.strftime('%Y-%m-%d')
        done_today, bad_today = self._today_transfers(today)
        cfg_count = len([n for n in _listdir(self.config_dir)
                         if n.lower().endswith(('.cfg', '.txt'))])
        ver_count = len([n for n in _listdir(self.version_dir)
                         if n.lower().endswith(('.ipe', '.bin', '.pat'))])
        return {
            'kpis': {
                'devices': len(rows),
                'deployed_today': done_today,
                'models': len(self.models),
                'configs': cfg_count,
                'versions': ver_count,
            },
            'status_counts': {k: counts.get(k, 0) for k in STATUS_ORDER},
            'missing': {
                'config': sum(1 for r in rows if r['config_missing']),
                'version': sum(1 for r in rows if r['version_missing']),
            },
            'failed_today': bad_today,
            'paths': {
                'tftp_root': self.tftp_root,
                'config_dir': self.config_dir,
                'version_dir': self.version_dir,
                'config_path': self.config_path,
            },
            'session_start': self.session_start.strftime('%Y-%m-%d %H:%M:%S'),
        }

    # ---------------------------------------------------------------- 预检
    def script_meta_ip(self):
        """scripts/.ztp_script.meta.json 里记录的地址（与 v1 _preflight_meta_ip 一致）。

        没有 meta（外部手工生成的脚本）时回退到内容正则；统一脚本的写法是
        FILE_SERVER_IP = os.getenv("ZTP_FILE_SERVER_IP", "<ip>")，正则必须兼容这种包装。
        """
        meta_path = os.path.join(self.tftp_root, 'scripts', '.ztp_script.meta.json')
        try:
            with open(meta_path, 'r', encoding='utf-8') as f:
                ip = (json.load(f).get('server_ip') or '').strip()
            if ip:
                return ip
        except Exception:
            pass
        path = os.path.join(self.tftp_root, 'scripts', 'ztp_script.py')
        try:
            with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                src = f.read(400000)
        except Exception:
            return ''
        m = re.search(
            r"FILE_SERVER_IP\s*=\s*(?:os\.getenv\(\s*['\"][^'\"]+['\"]\s*,\s*)?['\"]([^'\"]+)['\"]", src)
        return m.group(1) if m else ''

    def script_server_ip(self):
        """三级来源：脚本页手动指定 → option66 → DHCP 服务器IP（与 v1 优先级一致）。"""
        manual = ((self.config.get('script') or {}).get('server_ip') or '').strip()
        if manual:
            return manual
        d = self.config.get('dhcp') or {}
        return (d.get('tftp') or '').strip() or (d.get('server_ip') or '').strip()

    def script_ip_source(self):
        if ((self.config.get('script') or {}).get('server_ip') or '').strip():
            return '脚本生成页手动指定'
        d = self.config.get('dhcp') or {}
        if (d.get('tftp') or '').strip():
            return 'option66'
        if (d.get('server_ip') or '').strip():
            return 'DHCP 服务器IP'
        return '未配置'

    # ---------------------------------------------------------------- 脚本生成
    def script_view(self):
        """脚本页一屏数据：IP 摘要、设备数、输出目录、现有统一脚本内容与元信息。"""
        out_dir = os.path.join(self.tftp_root, 'scripts')
        path = os.path.join(out_dir, 'ztp_script.py')
        content, mtime = '', 0
        if os.path.isfile(path):
            try:
                with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                    content = f.read()
                mtime = os.path.getmtime(path)
            except Exception:
                pass
        meta_ip = self.script_meta_ip()
        server_ip = self.script_server_ip()
        return {
            'server_ip': server_ip,
            'source': self.script_ip_source(),
            'manual_ip': (self.config.get('script') or {}).get('server_ip') or '',
            'devices': self.devices,
            'models': self.models,
            'device_count': len(self.devices),
            'out_dir': out_dir,
            'script_path': path,
            'script_exists': bool(content),
            'script_mtime': mtime,
            'meta_ip': meta_ip,
            'ip_mismatch': bool(content and meta_ip and server_ip and meta_ip != server_ip),
            'content': content,
        }

    def _write_script(self, filename, content, server_ip, kind):
        import hashlib
        out_dir = os.path.join(self.tftp_root, 'scripts')
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, filename)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(content)
        if filename == 'ztp_script.py':
            meta = {'server_ip': (server_ip or '').strip(), 'kind': kind,
                    'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    'sha1': hashlib.sha1((content or '').encode('utf-8')).hexdigest()}
            try:
                with open(os.path.join(out_dir, '.ztp_script.meta.json'), 'w', encoding='utf-8') as f:
                    json.dump(meta, f, ensure_ascii=False, indent=2)
            except Exception:
                pass
        return path

    def generate_unified(self):
        """生成多型号统一脚本（单文件 ztp_script.py），写盘 + 记 meta。"""
        if not self.devices:
            return {'ok': False, 'message': '尚未录入任何设备，请先到设备页添加'}
        server_ip = self.script_server_ip()
        if not server_ip:
            return {'ok': False, 'message': '无法确定脚本服务器 IP——请在脚本页手动选择网卡，或到 DHCP 页配置'}
        from ztp_script_integration import create_unified_script_content
        cfg = {'devices': self.devices, 'device_models': self.models}
        try:
            content = create_unified_script_content(cfg, server_ip, 'configuration')
        except Exception as e:
            return {'ok': False, 'message': '生成统一脚本失败：%s' % e}
        try:
            path = self._write_script('ztp_script.py', content, server_ip, '统一脚本')
        except Exception as e:
            return {'ok': False, 'message': '写出脚本失败：%s' % e}
        bus.log('INFO', '[脚本] 已生成统一脚本（%d 台设备，IP=%s）：%s'
                % (len(self.devices), server_ip, path), source='SCRIPT')
        return {'ok': True, 'message': '已生成统一脚本（%d 台设备）' % len(self.devices),
                'content': content, 'path': path, 'server_ip': server_ip}

    def generate_single(self, device_name):
        """生成单设备脚本 scripts/ztp_<sn>.py。"""
        if device_name not in self.devices:
            return {'ok': False, 'message': '设备不存在：%s' % device_name}
        server_ip = self.script_server_ip()
        if not server_ip:
            return {'ok': False, 'message': '无法确定脚本服务器 IP'}
        from ztp_script_integration import create_ztp_script_content
        device_info = self.devices[device_name]
        model_info = self.models.get(device_info.get('model') or '', {})
        try:
            content = create_ztp_script_content(device_info, model_info, server_ip, 'configuration')
        except Exception as e:
            return {'ok': False, 'message': '生成单设备脚本失败：%s' % e}
        sn = device_info.get('sn') or device_name
        filename = 'ztp_%s.py' % sn
        try:
            path = self._write_script(filename, content, server_ip, '单设备脚本')
        except Exception as e:
            return {'ok': False, 'message': '写出脚本失败：%s' % e}
        bus.log('INFO', '[脚本] 已生成单设备脚本 %s（%s）：%s' % (device_name, sn, path), source='SCRIPT')
        return {'ok': True, 'message': '已生成 %s 的专用脚本' % device_name,
                'content': content, 'path': path, 'server_ip': server_ip}

    def update_script_config(self, data):
        """脚本页手动指定网卡 IP（留空则回到自动推断）。"""
        ip = ((data or {}).get('server_ip') or '').strip()
        if ip and not _is_ipv4(ip):
            return {'ok': False, 'message': '服务器 IP 不是合法 IPv4：%s' % ip}
        self.config.setdefault('script', {})['server_ip'] = ip
        self.save()
        return {'ok': True, 'message': ('已固定脚本服务器 IP = %s' % ip) if ip else '已恢复自动推断（option66 → DHCP 本机IP）',
                'server_ip': self.script_server_ip(), 'source': self.script_ip_source()}

    # ---------------------------------------------------------------- 编辑器落盘
    @staticmethod
    def _safe_name(name, suffixes):
        """只接受裸文件名 + 指定后缀：带路径分隔符一律拒绝，防止跳出脚本/配置目录。"""
        raw = (name or '').strip().replace('\\', '/')
        if not raw or '/' in raw or raw in ('.', '..'):
            return ''
        return raw if raw.lower().endswith(tuple(suffixes)) else ''

    def save_script(self, data):
        """脚本页编辑器保存：写回 scripts/ 下的 .py（Ctrl+S 或按钮）。"""
        data = data or {}
        name = self._safe_name(data.get('file') or 'ztp_script.py', ('.py',))
        if not name:
            return {'ok': False, 'message': '只能保存 scripts/ 下的 .py 文件'}
        path = os.path.join(self.tftp_root, 'scripts', name)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w', encoding='utf-8', newline='\n') as f:
                f.write(data.get('content') or '')
        except Exception as e:
            return {'ok': False, 'message': '保存失败：%s' % e}
        bus.log('INFO', '[脚本] 编辑器保存 %s（%d 字节）' % (path, len(data.get('content') or '')),
                source='SCRIPT')
        return {'ok': True, 'message': '已保存到 %s' % path, 'path': path}

    def read_config_file(self, name):
        """读出 configuration/ 下的设备配置，供 Monaco 在线编辑。"""
        safe = self._safe_name(name, ('.cfg', '.txt'))
        if not safe:
            return {'ok': False, 'message': '只能打开 configuration/ 下的 .cfg / .txt 文件'}
        path = os.path.join(self.config_dir, safe)
        if not os.path.isfile(path):
            return {'ok': False, 'message': '配置文件不存在：%s' % safe}
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()
        except Exception as e:
            return {'ok': False, 'message': '读取失败：%s' % e}
        return {'ok': True, 'content': content, 'name': safe, 'path': path}

    def save_config_file(self, data):
        """写回设备配置（保持编辑器里的换行，不做 CRLF 转换）。"""
        data = data or {}
        safe = self._safe_name(data.get('file'), ('.cfg', '.txt'))
        if not safe:
            return {'ok': False, 'message': '只能保存 configuration/ 下的 .cfg / .txt 文件'}
        path = os.path.join(self.config_dir, safe)
        content = data.get('content') or ''
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w', encoding='utf-8', newline='') as f:
                f.write(content)
        except Exception as e:
            return {'ok': False, 'message': '保存失败：%s' % e}
        bus.log('INFO', '[配置] 在线编辑保存 %s（%d 字节）' % (path, len(content)), source='CONFIG')
        return {'ok': True, 'message': '已保存 %s' % safe, 'path': path, 'name': safe}


    # ---------------------------------------------------------------- 部署文件浏览
    # 可在线预览的文本后缀；.ipe/.bin/.pat 是二进制固件，只给大小与修改时间
    PREVIEW_EXTS = ('.cfg', '.txt', '.py', '.json', '.log', '.xml', '.csv', '.md',
                    '.ini', '.conf', '.yaml', '.yml', '.bat', '.sh')

    def file_dir(self, kind):
        """三个部署目录：config=configuration / scripts / version（与 TFTP 实际服务的一致）。"""
        return {
            'config': self.config_dir,
            'scripts': os.path.join(self.tftp_root, 'scripts'),
            'version': self.version_dir,
        }.get(str(kind or ''), '')

    @staticmethod
    def _file_label(name, is_dir):
        if is_dir:
            return '目录'
        ext = os.path.splitext(name)[1].lower()
        return {'.cfg': '配置', '.txt': '配置', '.py': '脚本', '.ipe': '版本',
                '.pat': '补丁', '.bin': '固件/补丁'}.get(ext, '其他')

    def files_view(self, kind):
        """目录清单：名称、大小、修改时间、是否可预览（前端文件页表格用）。"""
        path = self.file_dir(kind)
        if not path:
            return {'ok': False, 'message': '未知目录：%s（应为 config / scripts / version）' % (kind or '')}
        entries = []
        try:
            names = os.listdir(path)
        except Exception as e:
            return {'ok': False, 'message': '读取目录失败：%s' % e,
                    'kind': kind, 'dir': path, 'entries': [], 'count': 0, 'total_size': 0}
        for name in names:
            if name.startswith('.'):
                # .gitkeep / .ztp_script.meta.json 属于内部占位与元数据，不对用户展示
                continue
            full = os.path.join(path, name)
            try:
                is_dir = os.path.isdir(full)
                info = os.stat(full)
            except Exception:
                continue
            ext = '' if is_dir else os.path.splitext(name)[1].lower()
            entries.append({
                'name': name,
                'size': 0 if is_dir else info.st_size,
                'mtime': info.st_mtime,
                'dir': is_dir,
                'ext': ext,
                'label': self._file_label(name, is_dir),
                'preview': (not is_dir) and ext in self.PREVIEW_EXTS,
            })
        # 目录在前、同类按名字排序（前端默认顺序所见即此顺序）
        entries.sort(key=lambda e: (not e['dir'], e['name'].lower()))
        return {'ok': True, 'kind': kind, 'dir': path, 'entries': entries,
                'count': len(entries), 'total_size': sum(e['size'] for e in entries)}

    def read_deploy_file(self, kind, name, limit=2 * 1024 * 1024):
        """读文本类部署文件给 Monaco 只读预览（超过 2MB 或二进制一律拒绝）。"""
        path = self.file_dir(kind)
        if not path:
            return {'ok': False, 'message': '未知目录：%s' % (kind or '')}
        safe = self._safe_name(name, self.PREVIEW_EXTS)
        if not safe:
            return {'ok': False, 'message': '该文件不支持在线预览（固件/补丁请打开所在目录查看）'}
        full = os.path.join(path, safe)
        if not os.path.isfile(full):
            return {'ok': False, 'message': '文件不存在：%s' % safe}
        try:
            size = os.path.getsize(full)
        except Exception:
            size = 0
        if size > limit:
            return {'ok': False, 'message': '文件超过 %d MB，不在线预览' % (limit // (1024 * 1024))}
        try:
            with open(full, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()
        except Exception as e:
            return {'ok': False, 'message': '读取失败：%s' % e}
        lower = safe.lower()
        language = 'python' if lower.endswith('.py') else 'xml' if lower.endswith('.xml') else 'comware'
        return {'ok': True, 'name': safe, 'path': full, 'content': content,
                'size': size, 'language': language}

    # ---------------------------------------------------------------- 预检
    def preflight(self):
        d = self.config.get('dhcp') or {}
        ctx = PreflightContext(
            root_dir=self.tftp_root,
            config_dir=self.config_dir,
            version_dir=self.version_dir,
            config_subdir='configuration',
            devices=self.devices,
            tftp_running=bool(self.tftp.running),
            tftp_port=self.tftp.port,
            dhcp_running=bool(self.dhcp.running),
            option66=d.get('tftp') or '',
            bootfile=d.get('bootfile') or '',
            script_server_ip=self.script_server_ip(),
            script_meta_ip=self.script_meta_ip(),
            expected_bootfile=EXPECTED_BOOTFILE,
            logger=lambda m: bus.log('INFO', '[预检] %s' % m, source='PREFLIGHT'),
        )
        return run_preflight(ctx)

    # ---------------------------------------------------------------- 动作
    def open_in_explorer(self, path):
        path = os.path.normpath(path or '')
        if not path or not os.path.exists(path):
            return {'ok': False, 'message': '路径不存在：%s' % (path or '(空)')}
        if not hasattr(os, 'startfile'):
            return {'ok': False, 'message': '当前平台不支持 startfile，请手动打开：%s' % path}
        try:
            os.startfile(path)
            return {'ok': True, 'message': '已打开：%s' % path}
        except Exception as e:
            return {'ok': False, 'message': '打开失败：%s' % e}

    def sync_nic_ip(self):
        """把 DHCP 服务器 IP / option66 同步成本机当前网卡地址（预检动作）。"""
        from .nets import primary_ip
        ip, name = primary_ip()
        if not ip:
            return {'ok': False, 'message': '未找到可用的本机网卡 IPv4 地址'}
        d = self.config.setdefault('dhcp', {})
        changed = []
        if (d.get('server_ip') or '') != ip:
            d['server_ip'] = ip
            changed.append('服务器IP')
        if (d.get('tftp') or '') != ip:
            d['tftp'] = ip
            changed.append('option66')
        if changed:
            self.apply_services()
            self.save()
            return {'ok': True, 'ip': ip, 'nic': name,
                    'message': '已同步为 %s（网卡 %s，更新 %s）' % (ip, name, '、'.join(changed))}
        return {'ok': True, 'ip': ip, 'nic': name,
                'message': '本机地址已是 %s（网卡 %s），无需修改' % (ip, name)}

    # ---------------------------------------------------------------- DHCP 页
    def pool_size(self):
        """地址池容量（pool_start ~ pool_end 含两端）；非法输入返回 0。"""
        try:
            a = self.dhcp._ip2int(self.dhcp.pool_start)
            b = self.dhcp._ip2int(self.dhcp.pool_end)
            return max(0, b - a + 1)
        except Exception:
            return 0

    def dhcp_view(self):
        """DHCP 页一屏数据：配置 + 运行态 + 池水位 + 租约（含倒计时）+ 报文流。"""
        size = self.pool_size()
        used = len(self.dhcp.leases or {})
        return {
            'dhcp': self.status()['dhcp'],
            'pool': {
                'size': size,
                'used': used,
                'offered': len(self.dhcp.offered or {}),
                'free': max(0, size - used),
                'usage': round(used * 100.0 / size, 1) if size else 0,
            },
            'sessions': self.dhcp_tracker.sessions(self.dhcp.lease_time),
            'packets': self.dhcp_tracker.packets(120),
        }

    def update_dhcp_config(self, data):
        """更新 DHCP 表单并落盘（只接受白名单字段）。"""
        if not isinstance(data, dict):
            return {'ok': False, 'message': '参数必须是对象'}
        merged = dict(self.config.get('dhcp') or {})
        for key in ('server_ip', 'pool_start', 'pool_end', 'subnet', 'gateway', 'tftp', 'bootfile'):
            if key in data:
                merged[key] = (data.get(key) or '').strip()
        if 'lease' in data:
            merged['lease'] = data.get('lease')
        errors, warnings = validate_dhcp(merged)
        if errors:
            return {'ok': False, 'message': errors[0], 'errors': errors, 'warnings': warnings}

        d = self.config.setdefault('dhcp', {})
        for key in ('server_ip', 'pool_start', 'pool_end', 'subnet', 'gateway', 'tftp', 'bootfile'):
            if key in merged:
                d[key] = merged[key]
        if 'lease' in merged:
            try:
                d['lease'] = max(60, int(merged.get('lease') or 3600))
            except Exception:
                return {'ok': False, 'message': '租期必须是整数秒'}
        self.apply_services()
        self.save()
        msg = 'DHCP 参数已保存'
        if self.dhcp.running:
            msg += '（运行中，新参数在下次启动时生效）'
        return {'ok': True, 'message': msg, 'warnings': warnings, 'dhcp': self.status()['dhcp']}

    def update_models(self, models):
        """整表替换型号库（前端表格保存时调用）。占位符校验不通过则整表拒绝。"""
        if not isinstance(models, dict):
            return {'ok': False, 'message': 'models 必须是 {型号名: {字段}} 对象'}
        warnings = []
        for name, info in models.items():
            errors, warns = validate_model(name, info)
            if errors:
                return {'ok': False, 'message': '型号 %s：%s' % (name, errors[0]),
                        'errors': ['型号 %s：%s' % (name, e) for e in errors]}
            warnings.extend('型号 %s：%s' % (name, w) for w in warns)
        self.config['device_models'] = model_store.normalize_models(models)
        self.save()
        return {'ok': True, 'message': '型号库已保存（%d 个）' % len(self.config['device_models']),
                'warnings': warnings, 'models': self.config['device_models']}

    def restore_default_models(self):
        """把默认型号库里缺失的型号补回来（不覆盖用户已改过的），返回新增数量。"""
        models = self.models
        added = []
        for name, info in model_store.default_models().items():
            if name not in models:
                models[name] = info
                added.append(name)
        if added:
            self.save()
        return {'ok': True, 'added': added,
                'message': ('已恢复 %d 个默认型号：%s' % (len(added), '、'.join(added))) if added
                else '默认型号均已存在，无需恢复',
                'models': models}

    def import_models_file(self, path):
        """从 xlsx/csv/json 导入型号：同名跳过（不覆盖），返回合并后的全量型号库。"""
        if not path:
            return {'ok': False, 'message': '未选择文件'}
        if not os.path.isfile(path):
            return {'ok': False, 'message': '文件不存在：%s' % path}
        import copy
        models = copy.deepcopy(self.models)
        try:
            if path.lower().endswith('.json'):
                imported, skipped = model_store.merge_from_json(model_store.load_models_file(path), models)
            else:
                headers, rows = model_store.read_models_table(path)
                imported, skipped = model_store.merge_from_rows(headers, rows, models)
        except Exception as e:
            return {'ok': False, 'message': '导入失败：%s' % e}
        self.config['device_models'] = models
        self.save()
        return {'ok': True, 'message': '导入 %d 个型号，跳过 %d 个（同名不覆盖）' % (imported, skipped),
                'models': models}

    def export_models_file(self, path):
        """导出型号库到 xlsx/csv/json（按扩展名分派）。"""
        if not path:
            return {'ok': False, 'message': '未选择保存位置'}
        ext = os.path.splitext(path)[1].lower()
        try:
            if ext == '.xlsx':
                model_store.write_models_xlsx(path, self.models)
            elif ext == '.csv':
                model_store.write_models_csv(path, self.models)
            elif ext == '.json':
                model_store.write_models_json(path, self.models)
            else:
                return {'ok': False, 'message': '仅支持 .xlsx / .csv / .json'}
        except Exception as e:
            return {'ok': False, 'message': '导出失败：%s' % e}
        return {'ok': True, 'message': '已导出 %d 个型号到 %s' % (len(self.models), path)}
