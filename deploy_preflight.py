# -*- coding: utf-8 -*-
"""部署预检（自 ztp_integrated_tool.py 抽出，v1/v2 共用同一份判定逻辑）

为什么单独成模块
----------------
v1 里这 7 条判定直接写在 GUI 方法内，results 是 (level, text) 元组，界面只能「显示」，
挂不上操作。v2 工作台要求每条检测右侧带动作按钮（立即启动 / 同步本机网卡 IP /
去设备页定位 / 打开 configuration 目录 …），所以判定改成结构化条目：

    {'id', 'level': ok|warn|error|idle, 'text', 'actions': [{'kind', 'label'}, ...]}

v1 只需把 (level, text) 投影给原来的渲染器（见 as_pairs），渲染结果与抽离前逐字一致；
v2 直接拿 actions 渲染按钮，点击后按 kind 调对应接口。

只读约定
--------
不启动/停止任何服务、不写任何配置；全部检测里唯一的副作用是一次 UDP bind 探测
（bind 后立即 close）。
"""

import os
import socket

from device_assets import DeviceAssets

# option67 期望值：交换机 bootfile-name 必须与之一致
EXPECTED_BOOTFILE = 'scripts/ztp_script.py'

LEVELS = ('ok', 'warn', 'error', 'idle')


def udp_port_free(port):
    """UDP 端口探测：True=空闲 / False=被占用 / None=检测失败。只 bind 后立即关闭。"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.bind(('0.0.0.0', port))
            return True
        finally:
            try:
                s.close()
            except Exception:
                pass
    except OSError:
        return False
    except Exception:
        return None


class PreflightContext(object):
    """预检所需的全部输入（GUI 状态 / 配置 / 磁盘目录）一次性拍平。

    调用方负责取值：v1 从控件与成员变量里读，v2 从配置服务里读；
    本模块不回头访问任何调用方对象。
    """

    def __init__(self, root_dir='', config_dir='', version_dir='', config_subdir='configuration',
                 devices=None, tftp_running=False, tftp_port=69, dhcp_running=False,
                 option66='', bootfile='', script_server_ip='', script_meta_ip='',
                 expected_bootfile=EXPECTED_BOOTFILE, logger=None, port_probe=None):
        self.root_dir = root_dir or ''
        self.config_dir = config_dir or ''
        self.version_dir = version_dir or ''
        self.config_subdir = config_subdir or 'configuration'
        self.devices = devices if isinstance(devices, dict) else {}
        self.tftp_running = bool(tftp_running)
        self.tftp_port = int(tftp_port or 69)
        self.dhcp_running = bool(dhcp_running)
        self.option66 = option66 or ''
        self.bootfile = bootfile or ''
        self.script_server_ip = script_server_ip or ''
        self.script_meta_ip = script_meta_ip or ''
        self.expected_bootfile = expected_bootfile or EXPECTED_BOOTFILE
        self.logger = logger if callable(logger) else (lambda _m: None)
        self.port_probe = port_probe if callable(port_probe) else udp_port_free

    def assets(self):
        """按当前输入构造设备资产服务（预检只读，不会改磁盘）。"""
        return DeviceAssets(
            root_dir=self.root_dir,
            config_dir=self.config_dir,
            version_dir=self.version_dir,
            config_subdir=self.config_subdir,
            devices=self.devices,
            logger=self.logger,
        )


def _item(key, level, text, actions=None):
    return {'id': key, 'level': level, 'text': text, 'actions': list(actions or [])}


def as_pairs(report):
    """给 v1 的旧渲染器用：(level, text) 投影。"""
    return [(r['level'], r['text']) for r in report]


def run_preflight(ctx):
    """执行 7 项部署预检，返回结构化条目列表（顺序固定，v1/v2 都按这个顺序展示）。"""
    items = []

    # 1 TFTP 服务与端口
    if ctx.tftp_running:
        items.append(_item('tftp', 'ok',
                           'TFTP 服务运行中（端口 %s）——设备可以拉取文件' % ctx.tftp_port))
    else:
        free = ctx.port_probe(ctx.tftp_port or 69)
        if free is True:
            items.append(_item('tftp', 'warn',
                               'TFTP 服务未启动（端口 69 空闲）——设备将无法拉取任何文件，请到 TFTP 页启动',
                               [{'kind': 'start_tftp', 'label': '立即启动'}]))
        elif free is False:
            items.append(_item('tftp', 'error',
                               'TFTP 未启动且端口 69 已被其他程序占用——关闭占用者（常见：其他 TFTP/文件服务器）后再启动',
                               [{'kind': 'port_owner', 'label': '查看占用进程'}]))
        else:
            items.append(_item('tftp', 'warn',
                               'TFTP 服务未启动（端口状态检测失败，可忽略后手动启动）',
                               [{'kind': 'start_tftp', 'label': '立即启动'}]))

    # 2 option66 / 脚本文件服务器 IP（A 方案排错表第 1 条：留空回退 192.168.1.10 假成功）
    # 附带一致性提示：scripts/ 里已生成的脚本烤的 IP 与当前配置不一致时直接点出来。
    note = ''
    if ctx.script_meta_ip and ctx.script_server_ip and ctx.script_meta_ip != ctx.script_server_ip:
        note = ('；注意 scripts/ 里已生成脚本烤的是 %s，与当前 %s 不一致，请重新生成脚本'
                % (ctx.script_meta_ip, ctx.script_server_ip))
    t66 = (ctx.option66 or '').strip()
    if t66:
        items.append(_item('option66', 'ok',
                           'option66 已显式填写：%s——生成的脚本 FILE_SERVER_IP 与交换机 tftp-server 一致'
                           % t66))
    else:
        ip = (ctx.script_server_ip or '').strip()
        if ip and ip != '192.168.1.10':
            items.append(_item('option66', 'ok',
                               'option66 留空，脚本 FILE_SERVER_IP 回退取本机地址：%s%s' % (ip, note)))
        else:
            items.append(_item('option66', 'error',
                               'option66 未填写且无法确定本机地址——脚本 FILE_SERVER_IP 将烤成 '
                               '192.168.1.10，设备拉配置/版本会假成功 404%s' % note,
                               [{'kind': 'sync_nic_ip', 'label': '同步本机网卡 IP'}]))

    # 3 option67 bootfile（A 方案排错表第 2 条：必须 scripts/ztp_script.py）
    bf = (ctx.bootfile or '').strip()
    if bf == ctx.expected_bootfile:
        items.append(_item('option67', 'ok',
                           '启动文件(option67) = scripts/ztp_script.py（正确）'))
    else:
        items.append(_item('option67', 'error',
                           '启动文件(option67) = %s——交换机 bootfile-name 必须与工具一致，'
                           '推荐 scripts/ztp_script.py' % (bf or '空'),
                           [{'kind': 'open_dhcp_page', 'label': '去 DHCP 页修改'}]))

    # 4 引导脚本文件存在
    script_path = os.path.join(ctx.root_dir, 'scripts', 'ztp_script.py')
    if os.path.isfile(script_path):
        items.append(_item('boot_script', 'ok', '引导脚本已生成：scripts/ztp_script.py'))
    else:
        items.append(_item('boot_script', 'warn',
                           'TFTP 根目录下没有 scripts/ztp_script.py——请先到「脚本生成」页生成',
                           [{'kind': 'open_script_page', 'label': '去生成脚本'}]))

    # 5 配置文件齐备（设备表 vs configuration/ 磁盘）
    assets = ctx.assets()
    miss_cfg, deployed_n, total = assets.scan_missing_config_files()
    if total == 0:
        items.append(_item('config_files', 'idle',
                           '设备表为空——先到「设备」页添加设备并指定配置文件',
                           [{'kind': 'open_devices_page', 'label': '去设备页添加'}]))
    elif not miss_cfg:
        extra = '（其中 %d 台已开局留档 end_）' % deployed_n if deployed_n else ''
        items.append(_item('config_files', 'ok',
                           '配置文件齐备：%d 台设备的配置均在 configuration/ 下%s' % (total, extra),
                           [{'kind': 'open_config_dir', 'label': '打开 configuration'}]))
    else:
        shown = '、'.join(miss_cfg[:3]) + (' 等 %d 台' % len(miss_cfg) if len(miss_cfg) > 3 else '')
        items.append(_item('config_files', 'error',
                           '缺失配置文件：%s——把对应 .cfg 放入 configuration/（按 SN 命名）后重新生成脚本'
                           % shown,
                           [{'kind': 'open_devices_page', 'label': '去设备页定位'},
                            {'kind': 'open_config_dir', 'label': '打开 configuration'}]))

    # 6 版本文件齐备
    miss_ver = assets.scan_missing_version_files()
    if miss_ver:
        items.append(_item('version_files', 'warn',
                           '版本文件缺失：%s——把 .ipe/.bin 放入 version/，'
                           '或在设备表清空该设备的版本文件' % '、'.join(miss_ver[:3]),
                           [{'kind': 'open_version_dir', 'label': '打开 version 目录'}]))
    else:
        items.append(_item('version_files', 'ok', '版本文件齐备（目录 version/）'))

    # 7 DHCP 方案提示
    if ctx.dhcp_running:
        items.append(_item('dhcp', 'warn',
                           '内置 DHCP 运行中——确认网络内没有其他 DHCP 竞争（A 方案用交换机 DHCP 时应关闭内置）',
                           [{'kind': 'stop_dhcp', 'label': '停止内置 DHCP'}]))
    else:
        items.append(_item('dhcp', 'idle',
                           '内置 DHCP 未启动——交换机做 DHCP（A 方案）时正确；改用内置 DHCP 则需启动',
                           [{'kind': 'start_dhcp', 'label': '启动 DHCP'}]))

    return items
