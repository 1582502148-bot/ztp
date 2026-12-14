#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ZTP (Zero Touch Provisioning) 集成管理工具
支持设备自动化部署、配置管理、版本升级等功能
"""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog, scrolledtext, simpledialog
import threading
import http.server
import socketserver
import os
import re
import json
import socket
import time
import subprocess
from datetime import datetime
import webbrowser
from urllib.parse import unquote
import struct
import ipaddress
import csv
import re
import sys
import ctypes

# ---- 版本单一事实来源 ----
# 侧边栏版本入口 / 关于框 / 更新检查 / 打包版本资源都读这里：以后发版只改这一行。
APP_VERSION = "1.0.1"
# GitHub 仓库（更新检查走 api.github.com/repos/<owner>/<repo>/releases/latest）
APP_REPO = "1582502148-bot/ztp"

# 设备侧 TFTP 下载配置文件用的子目录名（固定值，与 ztp_script_integration.py:125 的 CONFIG_DIR 常量一致）。
# 重要：设备脚本生成时此值必须是「相对子目录名」，不能用 self.config_dir_var——
# 后者是 GUI 用户级"配置目录"输入框的绝对路径（如 E:\ZTP2\tftp_root\dist\配置文件），
# 烤进脚本后会因为 \t 被 Python 转成制表符、且子目录名变成中文而出错。
ZTP_TFTP_CONFIG_SUBDIR = "configuration"
# psutil：枚举本机全部物理/虚拟网卡的 IPv4 地址。打包时需 hiddenimports 加 'psutil'。
# 缺失时退回 socket.getaddrinfo，不影响主流程。
try:
    import psutil  # type: ignore
    _HAS_PSUTIL = True
except Exception:
    psutil = None
    _HAS_PSUTIL = False

# NETCONF 模块（独立文件）：缺失 paramiko 时此处捕获，绝不影响其它功能
try:
    from netconf_client import (NetconfClient, NetconfError, HAS_PARAMIKO as NETCONF_AVAILABLE,
                               build_subtree, NetconfSubscription, CAP_NOTIFICATION, CAP_INTERLEAVE,
                               set_wire_log_path)
except Exception:
    NetconfClient = None
    NetconfSubscription = None
    CAP_NOTIFICATION = None
    CAP_INTERLEAVE = None
    set_wire_log_path = None

# 配置回采对比模块（独立文件，纯函数 + paramiko SSH 回采；缺失时不影响其它功能）
try:
    import ztp_recall
except Exception:
    ztp_recall = None
    NetconfError = Exception
    NETCONF_AVAILABLE = False

# 自动回采引擎（独立文件，跟随 TFTP 开局事件自动回采；缺失时仅自动回采不可用）
try:
    import auto_recall
except Exception:
    auto_recall = None

# 在线更新模块（独立文件，纯 urllib，无第三方依赖；缺失时仅「检查更新」不可用，不影响其它功能）
try:
    import updater
except Exception:
    updater = None

# 统一配色（虎橙收敛版：中性灰基底 + 虎橙只作强调）
COLORS = {
    # ---- 中性基底（原为暖色奶橘，整屏被橙黄糊住；改中性灰让强调色跳出来）----
    'app_bg':     '#F7F8FA',   # 页面底色：中性浅灰
    'panel':      '#FFFFFF',   # 卡片 / 面板：纯白
    'border':     '#E5E7EB',   # 描边 / 输入框：中性灰（原淡橙 #F0D5B5）
    'border_soft':'#F0F1F3',   # 极淡分隔线

    # ---- 文字三级 ----
    'text':       '#111827',   # 主文字
    'muted':      '#6B7280',   # 次要文字 / 说明
    'faint':      '#9CA3AF',   # 占位 / 禁用

    # ---- 品牌虎橙（收敛：只用于主按钮 / 选中态 / Logo，不再到处刷）----
    'accent':     '#E8832A',   # 主按钮 / 选中
    'accent_dark':'#C2410C',   # hover / 深橙文字
    'accent_soft':'#FDF3E7',   # 选中行 / 浅底
    'accent_pressed':'#9A3412',  # 按压 / Primary hover（压深一档保白字对比）

    # ---- 语义色 ----
    'green':      '#15803D',   # 运行中 / 已下发（白/浅底文字 4.5:1 达标）
    'green_soft': '#ECFDF5',
    'amber':      '#F59E0B',   # 升级中 / 警告
    'amber_soft': '#FFFBEB',
    'amber_deep': '#B45309',   # 警告文字（白底 4.6:1 达标；amber 本体仅作点色/底色）
    'red':        '#DC2626',   # 失败 / 危险操作（白/浅底文字 4.5:1 达标）
    'red_soft':   '#FEF2F2',

    # ---- 表格（原深色表头块压视线，改浅底深字）----
    'head_bg':    '#F9FAFB',   # 表头底（浅）
    'head_text':  '#374151',   # 表头文字（深）
    'zebra':      '#FAFBFC',   # 隔行斑马纹

    # ---- 旧 key 保留映射：老代码仍在引用，改指新语义，避免漏改 KeyError ----
    'header_bg':  '#222B36',   # 顶部品牌条：全屏唯一深色块，刻意保留形成重-轻对比
    'btn_bg':     '#FFFFFF',   # 旧「按钮底」→ 次按钮白底
    'btn_active': '#F3F4F6',   # 旧「按钮激活」→ 次按钮 hover 浅灰
}

# ---- 侧边栏导航专用（深底上的取值，不能复用 COLORS 里为浅底设计的 muted）----
NAV_FG_IDLE   = '#CBD5E1'   # 未激活项文字：slate-300（原 muted #6B7280 在 #222B36 上太闷）
NAV_FG_ACTIVE = '#FFFFFF'   # 激活项文字
NAV_BG_IDLE   = '#222B36'   # 未激活项底色 = 侧边栏底色
NAV_HOVER_BG  = '#2C3746'   # hover 微提亮（比底色亮一档，不抢激活态）
NAV_BG_ACTIVE = '#C2410C'   # 激活项底色 = 压深虎橙（白字对比 5.2:1；原 #E8832A 仅 2.9:1）
NAV_FONT_IDLE = ('Segoe UI', 11)            # 未激活：常规 11
NAV_FONT_ACT  = ('Segoe UI', 12, 'bold')    # 激活：12 + 加粗，拉开层级
NAV_ICON_FONT = ('Segoe UI Emoji', 12)      # 旧 emoji 回退（仅当系统图标字体缺失时兜底）

# ---- 侧边栏图标（unslop pass 3）：emoji -> 系统图标字体码点，一套字体一个尺寸 ----
# 运行时 _pick_icon_font() 探测 Segoe Fluent Icons(Win11) / Segoe MDL2 Assets(Win10)，
# 探测失败回退 ICONS_GEO 几何符号组（Segoe UI 100% 有字形，永不豆腐块）。
ICONS_MDL2 = {
    'dashboard': '\uE80F',  # Home
    'tftp':      '\uE8F4',  # Sync
    'services':  '\uE774',  # Globe
    'monitor':   '\uE9D2',  # Diagnostic
    'model':     '\uE8A5',  # Document（型号库 = 模板文档）
    'device':    '\uE772',  # Devices
    'script':    '\uE943',  # Code
    'netconf':   '\uE839',  # Ethernet
    'history':   '\uE81C',  # History
    'recall':    '\uE721',  # Search
}
ICONS_GEO = {  # 几何备用组（图标字体缺失时；Segoe UI 全部有字形）
    'dashboard': '\u25C8', 'tftp': '\u21C5', 'services': '\u25CE', 'monitor': '\u25C9',
    'model': '\u25A4', 'device': '\u25A3', 'script': '\u270E', 'netconf': '\u2318',
    'history': '\u2630', 'recall': '\u27F2',
}


class StatusPill(tk.Frame):
    """状态胶囊：色点 + 文字（Canvas 自绘，带圆角胶囊底）。

    比纯文字 Label 一眼可读——扫一眼颜色就知道服务在不在跑。
    级别按文字关键词**自动推断**，调用方只需继续用 StringVar.set(文字)，
    颜色会自动跟着变，不用额外维护状态字段。

      绿 ok    —— 运行中 / 已启动 / 成功 / 完成 / 正常 / 在线
      红 error —— 失败 / 错误 / 异常 / 无法 / 已停止 / 中断
      琥珀 warn—— 启动中 / 进行中 / 升级中 / 等待 / 连接中 / 下发中
      灰 idle  —— 其余（未启动 / 空闲 / 未知）
    """

    _LEVELS = {
        'ok':    ('#15803D', '#ECFDF5', '#065F46'),  # 点色, 胶囊底, 文字色
        'warn':  ('#F59E0B', '#FFFBEB', '#92400E'),
        'error': ('#DC2626', '#FEF2F2', '#991B1B'),
        'idle':  ('#9CA3AF', '#F3F4F6', '#4B5563'),
    }
    _KEYWORDS = (
        (('运行中', '已启动', '成功', '完成', '正常', '在线'), 'ok'),
        (('失败', '错误', '异常', '无法', '已停止', '中断'), 'error'),
        (('启动中', '进行中', '升级中', '等待', '连接中', '下发中'), 'warn'),
    )
    H = 24

    def __init__(self, parent, textvariable=None, initial="", pill_bg=None, **kw):
        tk.Frame.__init__(self, parent, **kw)
        # pill_bg：宿主容器底色（如标题条白底）；缺省页底灰，行为向下兼容
        bg = pill_bg or COLORS['app_bg']
        self.configure(bg=bg)
        self._var = textvariable if textvariable is not None else tk.StringVar(value=initial)
        self._cv = tk.Canvas(self, height=self.H, highlightthickness=0,
                             bg=bg, bd=0)
        self._cv.pack(side=tk.LEFT, fill=tk.Y)
        self._var.trace_add('write', lambda *_: self._draw())
        self._draw()

    def level_for(self, text):
        t = (text or '').strip()
        for keys, lvl in self._KEYWORDS:
            for k in keys:
                if k in t:
                    return lvl
        return 'idle'

    def _draw(self):
        text = (self._var.get() or '').strip()
        lvl = self.level_for(text)
        dot, bg, fg = self._LEVELS[lvl]
        h = self.H
        try:
            import tkinter.font as _tkfont
            tw = _tkfont.Font(family='Segoe UI', size=10).measure(text) if text else 0
        except Exception:
            tw = len(text) * 7
        w = max(h, tw + 34)
        cv = self._cv
        cv.configure(width=w, height=h)
        cv.delete('all')
        r = h // 2
        # 胶囊底 = 左右两个半圆 + 中间矩形
        cv.create_oval(0, 0, h, h, fill=bg, outline='')
        cv.create_oval(w - h, 0, w, h, fill=bg, outline='')
        cv.create_rectangle(r, 0, w - r, h, fill=bg, outline='')
        # 色点
        cv.create_oval(9, h // 2 - 3.5, 16, h // 2 + 3.5, fill=dot, outline='')
        if text:
            cv.create_text(22, h // 2, text=text, anchor='w', fill=fg,
                           font=('Segoe UI', 10))


class ZTPText(scrolledtext.ScrolledText):
    """统一文本框外观：1px 中性细线替代 tk 默认的 3D 凹槽（sunken）。

    tk.Text 默认 relief=SUNKEN + bd=1 会在四边画出灰色立体槽，是界面上最显旧的元素之一；
    这里统一改成「白底 + 1px 描边，聚焦才变虎橙」，和输入框/表格视觉语言一致。
    """

    def __init__(self, parent, **kw):
        kw.setdefault('relief', 'flat')
        kw.setdefault('bd', 0)
        kw.setdefault('highlightthickness', 1)
        kw.setdefault('highlightbackground', COLORS['border'])
        kw.setdefault('highlightcolor', COLORS['accent'])
        kw.setdefault('background', COLORS['panel'])
        kw.setdefault('foreground', COLORS['text'])
        kw.setdefault('insertbackground', COLORS['text'])
        kw.setdefault('selectbackground', COLORS['accent_soft'])
        kw.setdefault('selectforeground', COLORS['text'])
        kw.setdefault('padx', 8)
        kw.setdefault('pady', 6)
        scrolledtext.ScrolledText.__init__(self, parent, **kw)


def enable_zebra(tree, respect_tags=()):
    """给 ttk.Treeview 打「隔行淡底纹」。

    ttk.Treeview 没有行分隔线选项，一行一行的横线只能靠极淡斑马纹暗示；
    直接用 tag 逐行刷会在批量灌数据时退化成 O(n^2)，所以这里包装 insert/delete，
    只标脏，等 idle 时合并成一次重排。
    'zebra' 只设 background，不覆盖已有 tag 的 foreground（状态色照旧）；
    respect_tags 里的 tag（如回采「手工录入/不可达」的底色）优先，不打斑马纹。
    """
    try:
        if getattr(tree, '_zebra_ready', False):
            return tree
        tree.tag_configure('zebra', background=COLORS['zebra'])
        tree._zebra_ready = True
        tree._zebra_dirty = False
        _orig_insert = tree.insert
        _orig_delete = tree.delete

        def _retag():
            tree._zebra_dirty = False
            try:
                for i, iid in enumerate(tree.get_children('')):
                    try:
                        cur = tuple(tree.item(iid, 'tags') or ())
                    except Exception:
                        continue
                    new = tuple(t for t in cur if t != 'zebra')
                    if i % 2 == 1 and not any(t in respect_tags for t in new):
                        new = new + ('zebra',)
                    if new != cur:
                        tree.item(iid, tags=new)
            except Exception:
                pass

        def _mark():
            if tree._zebra_dirty:
                return
            tree._zebra_dirty = True
            try:
                tree.after_idle(_retag)
            except Exception:
                tree._zebra_dirty = False

        def _insert(parent, index, iid=None, **kw):
            res = _orig_insert(parent, index, iid, **kw)
            _mark()
            return res

        def _delete(*items):
            res = _orig_delete(*items)
            _mark()
            return res

        tree.insert = _insert
        tree.delete = _delete
    except Exception:
        pass
    return tree


def get_resource_path(relative_path):
    """获取资源文件的绝对路径，兼容开发环境和 PyInstaller 打包后的环境。

    关键点：打包运行（frozen）时，程序需要写入的运行时数据
    （ztp_config.json / version / 配置文件 / 日志等）必须落在 exe 所在目录（可写），
    而不是 PyInstaller 解压出的只读临时目录 _MEIPASS。
    固件目录（version/configuration/scripts 等）是“随 exe 同放”而非打进包，
    因此一律以 exe 同目录为基准，同事解压后双击 exe 即可，无需手动建目录。
    """
    if getattr(sys, 'frozen', False):
        base_path = os.path.dirname(sys.executable)
    else:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)


def is_admin():
    """检测当前进程是否拥有管理员权限（Windows）"""
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        # 非Windows或无法检测，交由bind自行判断
        return True


def relaunch_as_admin():
    """以管理员身份重新启动当前程序，返回是否成功发起提权"""
    try:
        if getattr(sys, 'frozen', False):
            target = sys.executable
            params = ""
        else:
            target = sys.executable
            params = " ".join('"%s"' % a for a in sys.argv)
        ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", target, params, None, 1)
        return ret > 32
    except Exception:
        return False


class CustomHTTPRequestHandler(http.server.SimpleHTTPRequestHandler):
    """自定义HTTP请求处理器"""
    
    def __init__(self, *args, app_instance=None, **kwargs):
        self.app_instance = app_instance
        super().__init__(*args, **kwargs)
    
    def translate_path(self, path):
        """将URL路径转换为本地文件路径"""
        # 解码URL
        path = unquote(path)
        
        # 移除查询参数
        if '?' in path:
            path = path.split('?')[0]
        
        # 移除开头的斜杠
        if path.startswith('/'):
            path = path[1:]
        
        # 如果路径为空，返回当前目录
        if not path:
            return os.getcwd()
        
        # 构建完整路径
        full_path = os.path.join(os.getcwd(), path)
        
        # 安全检查：确保路径在当前目录下
        try:
            real_path = os.path.realpath(full_path)
            current_dir = os.path.realpath(os.getcwd())
            if not real_path.startswith(current_dir):
                return os.getcwd()
        except:
            return os.getcwd()
        
        return full_path
    
    def do_GET(self):
        """处理GET请求"""
        # 记录访问日志
        if self.app_instance:
            client_ip = self.client_address[0]
            requested_file = unquote(self.path)
            self.app_instance.log_connection(client_ip, requested_file)
        
        # 调用父类方法处理请求
        super().do_GET()
    
    def log_message(self, format, *args):
        """重写日志方法，避免控制台输出"""
        pass

# 原DHCP服务器类已删除，现在已重新实现（见下方 ZTPDHCPService）
class ZTPDHCPService:
    """内置DHCP服务器（纯Python实现，用于ZTP零接触开局）。

    修复了原实现中“设备收到OFFER后不回REQUEST”的常见问题：
      1) 回复一律通过广播 255.255.255.255:68 发出（客户端尚未获得IP时必须广播）；
      2) 正确填充 option 54 服务器标识符；
      3) 正确编码 option 66(TFTP服务器) 与 option 67(启动文件)；
      4) 设置 BOOTP 广播标志位，确保客户端在拿到IP前能收到响应。
    """

    MAGIC = b'\x63\x82\x53\x63'

    def __init__(self, app=None):
        self.app = app
        self.running = False
        self.sock = None
        self.thread = None
        self.shutdown_event = threading.Event()
        # 默认配置（会被界面/配置文件覆盖）
        self.server_ip = '192.168.1.10'
        self.pool_start = '192.168.1.100'
        self.pool_end = '192.168.1.200'
        self.subnet_mask = '255.255.255.0'
        self.gateway = '192.168.1.1'
        self.lease_time = 3600
        self.tftp_server = ''
        self.bootfile = 'scripts/ztp_script.py'
        self.leases = {}      # mac -> ip int（已确认分配）
        self.offered = {}     # mac -> ip int（已offer尚未确认）

    # ---------- 工具 ----------
    def _log(self, msg):
        if self.app and hasattr(self.app, 'log_message'):
            self.app.log_message("[DHCP] " + msg)
        else:
            print("[DHCP] " + msg)

    @staticmethod
    def _ip2int(ip):
        return struct.unpack('!I', socket.inet_aton(ip))[0]

    @staticmethod
    def _int2ip(n):
        return socket.inet_ntoa(struct.pack('!I', n & 0xFFFFFFFF))

    @staticmethod
    def _is_same_subnet(ip1, ip2, mask):
        """判断两个IP是否在指定掩码的同一子网"""
        try:
            net1 = ipaddress.ip_network(ip1 + '/' + mask, strict=False)
            net2 = ipaddress.ip_network(ip2 + '/' + mask, strict=False)
            return net1.network_address == net2.network_address
        except Exception:
            return False

    @staticmethod
    def _broadcast_addr(ip, mask):
        """计算子网广播地址"""
        net = ipaddress.ip_network(ip + '/' + mask, strict=False)
        return str(net.broadcast_address)

    @staticmethod
    def _is_local_ip(ip):
        """判断IP是否为本机接口地址"""
        if ip in ('127.0.0.1', '0.0.0.0', '0.0.0.0'):
            return True
        try:
            hostname = socket.gethostname()
            for info in socket.getaddrinfo(hostname, None):
                addr = info[4][0]
                if addr == ip and ':' not in ip:
                    return True
        except Exception:
            pass
        return False

    def _in_pool(self, ip_int):
        return self._ip2int(self.pool_start) <= ip_int <= self._ip2int(self.pool_end)

    def _taken(self, ip_int, mac=None):
        for m, ip in self.leases.items():
            if ip == ip_int and m != mac:
                return True
        for m, ip in self.offered.items():
            if ip == ip_int and m != mac:
                return True
        return False

    def _next_free_ip(self, mac):
        start = self._ip2int(self.pool_start)
        end = self._ip2int(self.pool_end)
        for i in range(start, end + 1):
            if not self._taken(i, mac):
                return i
        return None

    # ---------- 选项打包 ----------
    @staticmethod
    def _opt(code, data):
        if isinstance(data, str):
            data = data.encode('ascii', 'ignore')
        elif isinstance(data, int):
            data = struct.pack('!I', data)
        return bytes([code, len(data)]) + data

    def _build_options(self, msg_type, with_addr_opts):
        opts = bytes([53, 1, msg_type])
        opts += self._opt(54, self._ip2int(self.server_ip))   # Server Identifier
        if with_addr_opts:
            opts += self._opt(51, int(self.lease_time))                  # Lease Time
            opts += self._opt(1, self._ip2int(self.subnet_mask))         # Subnet Mask
            if self.gateway:
                opts += self._opt(3, self._ip2int(self.gateway))        # Router
            opts += self._opt(58, int(self.lease_time * 0.5))           # T1
            opts += self._opt(59, int(self.lease_time * 0.875))         # T2
        tftp = self.tftp_server or self.server_ip
        if tftp:
            opts += self._opt(66, tftp)                                # TFTP Server
        if self.bootfile:
            opts += self._opt(67, self.bootfile)                       # Bootfile Name
        opts += bytes([255])                                           # End
        return opts

    def _build_reply(self, pkt, msg_type, yiaddr_int):
        xid = pkt[4:8]
        flags = struct.unpack('!H', pkt[10:12])[0]
        ciaddr = pkt[12:16]
        chaddr = pkt[28:44]
        ciaddr_int = struct.unpack('!I', ciaddr)[0]
        broadcast = bool(flags & 0x8000) or (ciaddr_int == 0)

        header = struct.pack('!BBBB', 2, 1, 6, 0)        # op, htype, hlen, hops
        header += xid
        header += struct.pack('!H', 0)                   # secs
        header += struct.pack('!H', 0x8000 if broadcast else 0)  # flags
        header += b'\x00' * 4                            # ciaddr
        header += struct.pack('!I', yiaddr_int)          # yiaddr
        header += struct.pack('!I', self._ip2int(self.server_ip))  # siaddr
        header += b'\x00' * 4                            # giaddr
        header += chaddr                                # chaddr(16)
        sname = b'\x00' * 64
        filefield = b'\x00' * 128
        if self.bootfile:
            bf = self.bootfile.encode('ascii', 'ignore')[:128]
            filefield = bf + b'\x00' * (128 - len(bf))
        header += sname + filefield
        header += self.MAGIC
        with_addr = msg_type in (2, 5) and yiaddr_int != 0
        header += self._build_options(msg_type, with_addr)
        return header

    # ---------- 解析 ----------
    def _parse(self, pkt):
        if len(pkt) < 240 or pkt[0] != 1:
            return None
        xid = pkt[4:8]
        flags = struct.unpack('!H', pkt[10:12])[0]
        ciaddr = pkt[12:16]
        chaddr = pkt[28:34]
        mac = ':'.join('%02x' % b for b in chaddr)
        msg_type = None
        requested_ip = None
        if pkt[236:240] != self.MAGIC:
            return (msg_type, mac, requested_ip, xid, flags, ciaddr)
        i = 240
        n = len(pkt)
        while i < n:
            code = pkt[i]
            if code == 0:
                i += 1
                continue
            if code == 255:
                break
            if i + 1 >= n:
                break
            length = pkt[i + 1]
            val = pkt[i + 2:i + 2 + length]
            if code == 53 and val:
                msg_type = val[0]
            elif code == 50 and len(val) >= 4:
                requested_ip = struct.unpack('!I', val[:4])[0]
            i += 2 + length
        return (msg_type, mac, requested_ip, xid, flags, ciaddr)

    # ---------- 发送 ----------
    def _send(self, data, broadcast, ciaddr_int):
        if broadcast:
            try:
                bcast = self._broadcast_addr(self.server_ip, self.subnet_mask)
            except Exception:
                bcast = '255.255.255.255'
            dest = (bcast, 68)
        else:
            dest = (self._int2ip(ciaddr_int), 68)
        try:
            self.sock.sendto(data, dest)
            self._log("已发送 %s 到 %s:%d" % ('广播' if broadcast else '单播', dest[0], dest[1]))
        except Exception as e:
            self._log("发送DHCP响应失败(dest=%s): %s" % (dest, e))

    # ---------- 处理 ----------
    def _handle(self, data):
        parsed = self._parse(data)
        if not parsed:
            return
        msg_type, mac, requested_ip, xid, flags, ciaddr = parsed
        ciaddr_int = struct.unpack('!I', ciaddr)[0]
        if msg_type is None:
            return
        broadcast = bool(flags & 0x8000) or (ciaddr_int == 0)

        if msg_type == 1:  # DISCOVER
            offer = None
            if mac in self.leases and self._in_pool(self.leases[mac]):
                offer = self.leases[mac]
            elif mac in self.offered:
                offer = self.offered[mac]
            elif requested_ip and self._in_pool(requested_ip) and not self._taken(requested_ip, mac):
                offer = requested_ip
            else:
                offer = self._next_free_ip(mac)
            if offer is None:
                self._log("IP池耗尽，无法为 %s 提供地址" % mac)
                return
            self.offered[mac] = offer
            self._log("DISCOVER %s -> OFFER %s" % (mac, self._int2ip(offer)))
            self._send(self._build_reply(data, 2, offer), broadcast, ciaddr_int)

        elif msg_type == 3:  # REQUEST
            req = requested_ip
            if req is None and ciaddr_int:
                req = ciaddr_int
            if req is None and mac in self.offered:
                req = self.offered[mac]
            if req is None or not self._in_pool(req) or self._taken(req, mac):
                self._log("REQUEST %s -> NAK (IP=%s 不可用)" % (mac, self._int2ip(req) if req else 'None'))
                self._send(self._build_reply(data, 6, 0), broadcast, ciaddr_int)
                return
            self.leases[mac] = req
            if mac in self.offered:
                del self.offered[mac]
            self._log("REQUEST %s -> ACK %s" % (mac, self._int2ip(req)))
            self._send(self._build_reply(data, 5, req), broadcast, ciaddr_int)

        elif msg_type == 8:  # INFORM
            self._log("INFORM %s -> ACK(仅选项)" % mac)
            self._send(self._build_reply(data, 5, 0), broadcast, ciaddr_int)

        else:
            self._log("未知DHCP消息类型 %s (MAC %s)" % (msg_type, mac))

    # ---------- 主循环 ----------
    def _serve(self):
        bind_addr = '0.0.0.0'
        if self.server_ip and self.server_ip != '0.0.0.0':
            if self._is_local_ip(self.server_ip):
                bind_addr = self.server_ip
            else:
                self._log("警告: 服务器IP %s 不是本机地址，DHCP监听将绑定 0.0.0.0" % self.server_ip)
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            self.sock.bind((bind_addr, 67))
            self.sock.settimeout(1.0)
        except Exception as e:
            self._log("DHCP监听启动失败: %s" % e)
            self.running = False
            return
        bcast = self._broadcast_addr(self.server_ip, self.subnet_mask) if self.server_ip else '255.255.255.255'
        self._log("DHCP已启动，监听 %s:67，广播地址 %s，地址池 %s-%s" % (bind_addr, bcast, self.pool_start, self.pool_end))
        while not self.shutdown_event.is_set():
            try:
                data, addr = self.sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                self._handle(data)
            except Exception as e:
                self._log("处理DHCP包出错: %s" % e)
        try:
            self.sock.close()
        except Exception:
            pass
        self._log("DHCP已停止")

    def start(self):
        if self.running:
            return False
        self.shutdown_event.clear()
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()
        self.running = True
        return True

    def stop(self):
        if not self.running:
            return
        self.shutdown_event.set()
        try:
            if self.sock:
                self.sock.close()
        except Exception:
            pass
        self.running = False

class ZTPTFTPServer:
    """内置TFTP服务器（纯Python实现，零第三方依赖，用于ZTP启动文件下发）。

    支持 RRQ（读请求）/ octet 模式 / TFTP 选项协商（blksize、tsize、timeout），
    足以让 H3C 等网络设备通过 DHCP option66/67 下发的地址拉取启动脚本与版本文件。
    不依赖 tftpy，保持打包后的 EXE 体积精简。
    """

    RRQ = 1
    DATA = 3
    ACK = 4
    ERROR = 5
    OACK = 6

    def __init__(self, app=None):
        self.app = app
        self.running = False
        self.sock = None
        self.thread = None
        self.shutdown_event = threading.Event()
        self.host = '0.0.0.0'
        self.port = 69
        self.root_dir = '.'
        self.default_blksize = 512
        # 局域网千兆且不跨网段时，1468 是避免 IP 分片的最大有效值：
        # 1500(MTU) - 20(IP) - 8(UDP) - 4(TFTP DATA header) = 1468
        self.max_blksize = 1468
        self._recent = {}
        self.active_transfers = {}
        self._lock = threading.Lock()

    # ---------- 工具 ----------
    def _log(self, msg):
        if self.app and hasattr(self.app, 'log_message'):
            self.app.log_message("[TFTP] " + msg)
        else:
            print("[TFTP] " + msg)

    def _safe_path(self, filename):
        base_real = os.path.realpath(self.root_dir)
        name = filename.replace('\\', '/').lstrip('/')
        target_real = os.path.realpath(os.path.join(base_real, name))
        if target_real == base_real or target_real.startswith(base_real + os.sep):
            return target_real
        return None

    def _append_transfer_log(self, record):
        """把传输记录持久化到 TFTP 根目录下的 logs/tftp_transfers.log（JSON Lines）。"""
        if not self.root_dir:
            return
        try:
            log_dir = os.path.join(self.root_dir, 'logs')
            if not os.path.isdir(log_dir):
                os.makedirs(log_dir)
            log_path = os.path.join(log_dir, 'tftp_transfers.log')
            record['timestamp'] = time.strftime('%Y-%m-%d %H:%M:%S')
            with open(log_path, 'a', encoding='utf-8') as f:
                f.write(json.dumps(record, ensure_ascii=False) + '\n')
        except Exception as e:
            self._log("持久化传输记录失败: %s" % e)

    def _maybe_rename_after_download(self, safe_path, filename):
        """配置文件被下载一次后，重命名为 end_<原文件名>，保留已下发记录并避免重复下发。

        仅对 TFTP 根目录下 configuration/ 子目录中的 *.cfg 生效；若已存在 end_ 前缀文件则跳过。
        """
        try:
            rel = os.path.relpath(safe_path, self.root_dir).replace('\\', '/')
            parts = rel.split('/')
            if len(parts) < 2 or parts[0] != 'configuration':
                return
            base = parts[-1]
            if not base.lower().endswith('.cfg'):
                return
            if base.lower().startswith('end_'):
                return
            new_name = 'end_' + base
            new_path = os.path.join(os.path.dirname(safe_path), new_name)
            if os.path.exists(new_path):
                self._log("配置已下发过(已存在 %s)，跳过重命名: %s" % (new_name, base))
                return
            os.rename(safe_path, new_path)
            self._log("配置已下发，重命名为: %s (原: %s)" % (new_name, base))
        except Exception as e:
            self._log("下载后重命名失败: %s" % e)

    def _notify_app_config_downloaded(self, filename):
        """配置传输完成后通知 GUI（自动回采引擎的事件入口；无 GUI/无回调时静默）。"""
        try:
            if self.app is not None and hasattr(self.app, 'on_tftp_config_downloaded'):
                self.app.on_tftp_config_downloaded(filename)
        except Exception as e:
            try:
                self._log('通知 GUI 下载完成异常: %s' % e)
            except Exception:
                pass

    def _send_error(self, addr, code, msg):
        try:
            pkt = struct.pack('!HH', self.ERROR, code) + msg.encode('utf-8', 'replace') + b'\x00'
            self.sock.sendto(pkt, addr)
        except Exception:
            pass

    # ---------- 选项解析 ----------
    @staticmethod
    def _parse_rrq(rrq):
        segments = rrq[2:].split(b'\x00')
        if not segments:
            return None, None, {}
        filename = segments[0].decode('utf-8', 'replace')
        mode = segments[1].decode('ascii', 'replace').lower() if len(segments) > 1 else 'octet'
        opts = {}
        k = 2
        while k + 1 < len(segments):
            key = segments[k].decode('ascii', 'replace').lower()
            val = segments[k + 1].decode('ascii', 'replace')
            opts[key] = val
            k += 2
        return filename, mode, opts

    # ---------- 传输处理 ----------
    def _wait_ack(self, ts, addr, expected_block, timeout, retries):
        while retries > 0:
            try:
                data, _ = ts.recvfrom(4096)
            except socket.timeout:
                retries -= 1
                continue
            except OSError:
                return False
            if len(data) < 4:
                continue
            opcode = struct.unpack('!H', data[0:2])[0]
            if opcode == self.ACK:
                b = struct.unpack('!H', data[2:4])[0]
                if b == expected_block:
                    return True
                retries -= 1
                continue
            if opcode == self.ERROR:
                return False
            retries -= 1
        return False

    def _send_data_wait_ack(self, ts, addr, pkt, block, timeout):
        retries = 5
        while retries > 0:
            try:
                ts.sendto(pkt, addr)
            except OSError:
                return False
            try:
                data, _ = ts.recvfrom(4096)
            except socket.timeout:
                retries -= 1
                continue
            except OSError:
                return False
            if len(data) < 4:
                retries -= 1
                continue
            opcode = struct.unpack('!H', data[0:2])[0]
            if opcode == self.ACK:
                b = struct.unpack('!H', data[2:4])[0]
                if b == block:
                    return True
                retries -= 1
                continue
            elif opcode == self.ERROR:
                return False
            retries -= 1
        return False

    def _handle_transfer(self, addr, rrq):
        filename, mode, opts = self._parse_rrq(rrq)
        if not filename:
            return
        safe_path = self._safe_path(filename)
        if safe_path is None or not os.path.isfile(safe_path):
            self._send_error(addr, 1, "文件未找到: %s" % filename)
            self._log("RRQ 文件不存在: %s from %s:%d" % (filename, addr[0], addr[1]))
            self._append_transfer_log({
                'client': '%s:%d' % (addr[0], addr[1]),
                'filename': filename,
                'filesize': 0,
                'sent': 0,
                'status': '文件未找到',
                'elapsed_sec': 0,
                'speed_bps': 0
            })
            return

        filesize = os.path.getsize(safe_path)
        requested_blksize = False
        try:
            blksize = int(opts.get('blksize', self.default_blksize))
            if 'blksize' in opts:
                requested_blksize = True
            if blksize < 8 or blksize > 65464:
                blksize = self.default_blksize
        except Exception:
            blksize = self.default_blksize

        # 限制协商块大小上限，避免 IP 分片（千兆局域网不跨网段最优 1468）
        if requested_blksize and blksize > self.max_blksize:
            blksize = self.max_blksize

        try:
            timeout = float(opts.get('timeout', 5))
            if timeout < 1 or timeout > 255:
                timeout = 5
        except Exception:
            timeout = 5

        # 用 (IP, port, filename, start_time) 做唯一 key，避免客户端重传/新 RRQ 时覆盖旧记录
        start_time = time.time()
        key = (addr[0], addr[1], filename, start_time)
        self._log("RRQ %s from %s:%d (blksize=%d, mode=%s, size=%d)" % (filename, addr[0], addr[1], blksize, mode, filesize))
        with self._lock:
            self.active_transfers[key] = {
                'addr': addr[0],
                'filename': filename,
                'filesize': filesize,
                'blksize': blksize,
                'sent': 0,
                'start_time': start_time,
                'last_update': start_time,
                'status': '传输中'
            }

        ts = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        ts.settimeout(timeout)
        try:
            oack_opts = b''
            if 'blksize' in opts:
                oack_opts += b'blksize\x00' + str(blksize).encode() + b'\x00'
            if 'tsize' in opts:
                oack_opts += b'tsize\x00' + str(filesize).encode() + b'\x00'
            if 'timeout' in opts:
                oack_opts += b'timeout\x00' + str(int(timeout)).encode() + b'\x00'

            if oack_opts:
                ts.sendto(struct.pack('!H', self.OACK) + oack_opts, addr)
                if not self._wait_ack(ts, addr, 0, timeout, 5):
                    self._log("OACK 未收到确认，放弃传输: %s" % filename)
                    now = time.time()
                    elapsed = now - start_time
                    with self._lock:
                        self.active_transfers[key]['status'] = 'OACK失败'
                        self.active_transfers[key]['last_update'] = now
                        self.active_transfers[key]['end_time'] = now
                        self.active_transfers[key]['final_speed'] = 0
                    self._append_transfer_log({
                        'client': '%s:%d' % (addr[0], addr[1]),
                        'filename': filename,
                        'filesize': filesize,
                        'sent': 0,
                        'status': 'OACK失败',
                        'elapsed_sec': round(elapsed, 2),
                        'speed_bps': 0
                    })
                    return

            block = 1
            sent_bytes = 0
            with open(safe_path, 'rb') as f:
                while True:
                    data_chunk = f.read(blksize)
                    pkt = struct.pack('!HH', self.DATA, block) + data_chunk
                    if not self._send_data_wait_ack(ts, addr, pkt, block, timeout):
                        self._log("传输中断(超时/错误): %s -> %s:%d" % (filename, addr[0], addr[1]))
                        now = time.time()
                        elapsed = now - start_time
                        with self._lock:
                            self.active_transfers[key]['status'] = '传输中断'
                            self.active_transfers[key]['last_update'] = now
                            self.active_transfers[key]['end_time'] = now
                            self.active_transfers[key]['final_speed'] = sent_bytes / elapsed if elapsed > 0 else 0
                        self._append_transfer_log({
                            'client': '%s:%d' % (addr[0], addr[1]),
                            'filename': filename,
                            'filesize': filesize,
                            'sent': sent_bytes,
                            'status': '传输中断',
                            'elapsed_sec': round(elapsed, 2),
                            'speed_bps': int(sent_bytes / elapsed) if elapsed > 0 else 0
                        })
                        return
                    sent_bytes += len(data_chunk)
                    now = time.time()
                    with self._lock:
                        self.active_transfers[key]['sent'] = sent_bytes
                        self.active_transfers[key]['last_update'] = now
                    if len(data_chunk) < blksize:
                        break
                    block = block + 1 if block < 65535 else 0
            self._log("传输完成: %s -> %s:%d" % (filename, addr[0], addr[1]))
            now = time.time()
            elapsed = now - start_time
            with self._lock:
                self.active_transfers[key]['sent'] = filesize
                self.active_transfers[key]['status'] = '完成'
                self.active_transfers[key]['last_update'] = now
                self.active_transfers[key]['end_time'] = now
                self.active_transfers[key]['final_speed'] = filesize / elapsed if elapsed > 0 else 0
            self._append_transfer_log({
                'client': '%s:%d' % (addr[0], addr[1]),
                'filename': filename,
                'filesize': filesize,
                'sent': filesize,
                'status': '完成',
                'elapsed_sec': round(elapsed, 2),
                'speed_bps': int(filesize / elapsed) if elapsed > 0 else 0
            })
            self._maybe_rename_after_download(safe_path, filename)
            self._notify_app_config_downloaded(filename)
        except Exception as e:
            self._log("传输异常: %s -> %s" % (filename, e))
            now = time.time()
            elapsed = now - start_time
            with self._lock:
                self.active_transfers[key]['status'] = '异常: %s' % str(e)[:30]
                self.active_transfers[key]['last_update'] = now
                self.active_transfers[key]['end_time'] = now
                self.active_transfers[key]['final_speed'] = self.active_transfers[key].get('sent', 0) / elapsed if elapsed > 0 else 0
            self._append_transfer_log({
                'client': '%s:%d' % (addr[0], addr[1]),
                'filename': filename,
                'filesize': filesize,
                'sent': self.active_transfers[key].get('sent', 0),
                'status': '异常: %s' % str(e)[:30],
                'elapsed_sec': round(elapsed, 2),
                'speed_bps': int(self.active_transfers[key].get('sent', 0) / elapsed) if elapsed > 0 else 0
            })
        finally:
            try:
                ts.close()
            except Exception:
                pass

    # ---------- 主循环 ----------
    def _serve(self):
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.sock.bind((self.host, self.port))
            self.sock.settimeout(1.0)
        except Exception as e:
            self._log("TFTP监听启动失败: %s" % e)
            self.running = False
            return
        self._log("TFTP已启动，监听 %s:%d，根目录 %s" % (self.host, self.port, self.root_dir))
        while not self.shutdown_event.is_set():
            try:
                data, addr = self.sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                opcode = struct.unpack('!H', data[0:2])[0]
            except Exception:
                continue
            if opcode == self.RRQ:
                key = (addr, data[2:].split(b'\x00')[0])
                now = time.time()
                if key in self._recent and now - self._recent[key] < 2:
                    continue
                self._recent[key] = now
                # 清理过期去重记录
                self._recent = {k: v for k, v in self._recent.items() if now - v < 5}
                t = threading.Thread(target=self._handle_transfer, args=(addr, data), daemon=True)
                t.start()
        try:
            self.sock.close()
        except Exception:
            pass
        self._log("TFTP已停止")

    def start(self):
        if self.running:
            return False
        self.shutdown_event.clear()
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()
        self.running = True
        return True

    def stop(self):
        if not self.running:
            return
        self.shutdown_event.set()
        try:
            if self.sock:
                self.sock.close()
        except Exception:
            pass
        self.running = False


class ZTPCombobox(tk.Frame):
    """自绘 Combobox：边框/底色/箭头/下拉浮层完全可控，摆脱 clam 主题硬编码。
    兼容 ttk.Combobox 的常用接口：
        cb = ZTPCombobox(parent, textvariable=var, values=[...], state='readonly', width=20)
        cb['values'] = [...]
        cb['state']  = 'normal' / 'readonly' / 'disabled'
        cb.get() / cb.set(value)
        cb.bind('<<ComboboxSelected>>', handler)
        cb.pack(...) / cb.grid(...)
    """
    def __init__(self, master=None, textvariable=None, values=(), state='normal', width=20, **kw):
        super().__init__(master, bg=COLORS['border'], bd=0, highlightthickness=0, **kw)
        self._state = state
        self._values = list(values)
        self._popup = None
        self._listbox = None
        self._var = textvariable if textvariable is not None else tk.StringVar(master)

        bg_idle = COLORS['panel']
        self._bg_idle = bg_idle
        self._border_idle = COLORS['border']
        self._border_focus = COLORS['accent']

        # Entry（文字输入）
        ro = (state == 'readonly')
        self._entry = tk.Entry(
            self, textvariable=self._var,
            relief='flat', bd=0, highlightthickness=0,
            bg=bg_idle, fg=COLORS['text'],
            disabledbackground=bg_idle, disabledforeground=COLORS['muted'],
            readonlybackground=bg_idle, insertontime=600, insertofftime=300,
            insertbackground=COLORS['text'],
            font=('Segoe UI', 10),
        )
        self._entry.config(width=max(1, width - 3))
        self._entry.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=2, pady=2)
        if ro:
            self._entry.config(state='readonly')

        # 箭头按钮
        self._arrow_btn = tk.Button(
            self, text='\u25BC', relief='flat', bd=0,
            bg=bg_idle, fg=COLORS['accent_dark'],
            activebackground=COLORS['accent'], activeforeground='#FFFFFF',
            disabledforeground=COLORS['muted'],
            font=('Segoe UI', 9, 'bold'),
            width=2, padx=4, pady=0,
            command=self._toggle_popup,
        )
        self._arrow_btn.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 2), pady=2)

        # 事件
        self._entry.bind('<FocusIn>', self._on_focus_in)
        self._entry.bind('<FocusOut>', self._on_focus_out)
        self._arrow_btn.bind('<FocusIn>', self._on_focus_in)
        self._arrow_btn.bind('<FocusOut>', self._on_focus_out)
        self._entry.bind('<Down>', lambda e: (self._open_popup(), 'break')[1])
        self._entry.bind('<Button-1>', self._on_entry_click)
        # 失焦关闭浮层：监听全 root
        self._bind_id = None

        # trace StringVar 写事件：任何修改都发出 <<ComboboxSelected>> 虚拟事件
        # 方便外部 cb.bind('<<ComboboxSelected>>', handler) 都能稳定触发
        def _on_var_write(*_args):
            try:
                self.event_generate('<<ComboboxSelected>>', when='tail')
            except Exception:
                try:
                    self.event_generate('<<ComboboxSelected>>')
                except Exception:
                    pass
        self._trace_id = self._var.trace_add('write', _on_var_write)

    # 兼容 dict-style 访问：只拦截 values/state，其余原样转发给真实 Frame
    # 注意：绝不能再经 self[k] 回灌，否则会与 tk.Widget.__setitem__ 形成无限递归
    def __setitem__(self, key, value):
        if key == 'values':
            self._values = list(value)
        elif key == 'state':
            self._state = value
            self._apply_state()
        else:
            tk.Frame.__setitem__(self, key, value)

    def __getitem__(self, key):
        if key == 'values':
            return tuple(self._values)
        if key == 'state':
            return self._state
        return tk.Frame.__getitem__(self, key)

    def get(self):
        return self._var.get()

    def set(self, value):
        self._var.set(value)
        try:
            self.event_generate('<<ComboboxSelected>>', when='tail')
        except Exception:
            try:
                self.event_generate('<<ComboboxSelected>>')
            except Exception:
                pass

    def configure(self, cnf=None, **kw):
        if cnf is not None:
            cnf = dict(cnf)
        else:
            cnf = {}
        cnf.update(kw)
        if not cnf:
            return tk.Frame.configure(self)
        vals = cnf.pop('values', None)
        st = cnf.pop('state', None)
        if vals is not None:
            self._values = list(vals)
        if st is not None:
            self._state = st
            self._apply_state()
        if cnf:
            tk.Frame.configure(self, cnf)

    config = configure

    def _apply_state(self):
        s = self._state
        if s == 'disabled':
            self._entry.config(state='disabled')
            self._arrow_btn.config(state='disabled')
        elif s == 'readonly':
            self._entry.config(state='readonly')
            self._arrow_btn.config(state='normal')
        else:
            self._entry.config(state='normal')
            self._arrow_btn.config(state='normal')

    def _on_entry_click(self, event=None):
        if self._state == 'readonly':
            # readonly 模式点输入区也弹下拉
            self._entry.focus_set()
            self._open_popup()
            return 'break'
        return None

    def _on_focus_in(self, event=None):
        self.config(bg=self._border_focus)
        self._arrow_btn.config(bg=COLORS['accent'], fg='#FFFFFF')

    def _on_focus_out(self, event=None):
        # 延迟 80ms 判断焦点是否完全离开（覆盖浮层弹出瞬间的焦点切换）
        self.after(80, self._check_focus_out)

    def _check_focus_out(self):
        try:
            focused = self.focus_get()
            # 焦点在 entry / arrow / 浮层 listbox 内都视为还在
            if focused is None:
                inside = False
            else:
                inside = (focused == self._entry
                          or focused == self._arrow_btn
                          or (self._popup is not None and (
                              focused == self._listbox
                              or str(focused).startswith(str(self._popup))))
                          )
            if not inside:
                self.config(bg=self._border_idle)
                self._arrow_btn.config(bg=self._bg_idle, fg=COLORS['accent_dark'])
                self._close_popup()
        except Exception:
            pass

    def _toggle_popup(self):
        if self._state == 'disabled':
            return
        if self._popup:
            self._close_popup()
        else:
            self._open_popup()

    def _open_popup(self, filtered=None):
        if self._state == 'disabled' or self._popup:
            return
        items = filtered if filtered is not None else self._values
        items = list(items)
        if not items:
            return
        self._popup = tk.Toplevel(self)
        self._popup.wm_overrideredirect(True)
        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height() + 2
        w = max(self.winfo_width(), 120)
        self._popup.geometry(f'{w}x{min(220, 28 + 22 * len(items))}+{x}+{y}')

        self._listbox = tk.Listbox(
            self._popup,
            bg=self._bg_idle, fg=COLORS['text'],
            selectbackground=COLORS['accent'], selectforeground='#FFFFFF',
            relief='flat', bd=0, highlightthickness=1,
            highlightbackground=COLORS['accent'], highlightcolor=COLORS['accent'],
            font=('Segoe UI', 10),
            activestyle='none', exportselection=False,
        )
        for v in items:
            self._listbox.insert(tk.END, v)
        self._listbox.pack(fill=tk.BOTH, expand=True)

        cur = self._var.get()
        if cur in items:
            idx = items.index(cur)
            self._listbox.selection_clear(0, tk.END)
            self._listbox.selection_set(idx)
            self._listbox.activate(idx)
            self._listbox.see(idx)

        self._listbox.bind('<ButtonRelease-1>', lambda e: self._apply_selection())
        self._listbox.bind('<Return>', lambda e: (self._apply_selection(), 'break')[1])
        self._listbox.bind('<Escape>', lambda e: (self._close_popup(), 'break')[1])
        self._listbox.bind('<FocusOut>', lambda e: self.after(80, self._check_focus_out))
        self._listbox.focus_set()

    def _close_popup(self):
        if self._popup is not None:
            try:
                self._popup.destroy()
            except Exception:
                pass
        self._popup = None
        self._listbox = None

    def _apply_selection(self):
        if not self._listbox:
            return
        sel = self._listbox.curselection()
        if sel:
            value = self._listbox.get(sel[0])
            # 临时解除 trace 防止自触发
            if hasattr(self, '_trace_id') and self._trace_id:
                try:
                    self._var.trace_remove('write', self._trace_id)
                except Exception:
                    pass
            self._var.set(value)
            try:
                self.event_generate('<<ComboboxSelected>>', when='tail')
            except Exception:
                pass
            # 重新挂 trace
            self._trace_id = self._var.trace_add('write', self._on_var_write)
        self._close_popup()
        try:
            self._entry.focus_set()
        except Exception:
            pass


class ZTPIntegratedTool:
    def __init__(self, root):
        self.root = root
        self.root.title("ZTP 综合工具 v%s" % APP_VERSION)
        # 窗口尺寸自适应：默认 1809x852（1080p 可用尺寸），小屏按 92%/86% 缩入，
        # 并设 minsize——1366x768 笔记本不再溢出出屏。
        try:
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            w = min(1809, int(sw * 0.92)) if sw > 0 else 1809
            h = min(852, int(sh * 0.86)) if sh > 0 else 852
            self.root.geometry("{}x{}".format(w, h))
            self.root.minsize(1180, 680)
            if sw > 0 and sh > 0:
                self.root.geometry("+{}+{}".format(max(0, (sw - w) // 2), max(0, (sh - h) // 4)))
        except Exception:
            pass

        # 应用图标（小老虎）：窗口装饰/任务栏用 .ico，tk 内部控件用 PNG。
        # 详见 _apply_window_icon 的注释。
        self._apply_window_icon(self.root)
        # 兼容旧字段名（避免误伤旧引用点）
        self._tiger_icon_img = getattr(self.root, '_ztp_icons', [None])[0]
        
        # 初始化变量
        self.device_connections = {}
        self.config_file = get_resource_path("ztp_config.json")
        self._transfer_refresh_id = None
        self._tray_icon = None  # 系统托盘图标对象（pystray），由 _init_system_tray 创建
        # 脚本生成页手动指定的服务器 IP（选中的网卡）；空 = 走自动推断
        self.script_server_ip = ''
        self.script_server_nic = ''

        # 初始化目录变量
        self.version_dir = get_resource_path("version")
        self.config_dir = get_resource_path("配置文件")
        # 目录输入控件（脚本生成等处需读取，独立于任何页签，故在此初始化）
        self.version_dir_var = tk.StringVar(value=self.version_dir)
        self.config_dir_var = tk.StringVar(value=self.config_dir)

        # DHCP服务配置（默认值，会被 ztp_config.json 覆盖）
        self.dhcp_server_ip = '192.168.1.10'
        self.dhcp_pool_start = '192.168.1.100'
        self.dhcp_pool_end = '192.168.1.200'
        self.dhcp_subnet = '255.255.255.0'
        self.dhcp_gateway = '192.168.1.1'
        self.dhcp_lease = 3600
        self.dhcp_tftp = ''
        self.dhcp_bootfile = 'scripts/ztp_script.py'
        self.dhcp_running = False
        self.dhcp_service = ZTPDHCPService(self)

        # TFTP服务配置（默认值，会被 ztp_config.json 覆盖）
        if getattr(sys, 'frozen', False):
            self.tftp_root_dir = os.path.dirname(sys.executable)
        else:
            self.tftp_root_dir = os.path.abspath('.')
        self.tftp_port = 69
        # 千兆局域网不跨网段时，1468 是避免 IP 分片的最大协商块大小
        self.tftp_blksize = 1468
        self.tftp_running = False
        self.tftp_service = ZTPTFTPServer(self)

        # 确保运行所需目录全部存在（exe 打包后同事直接打开即用，无需手动建目录）
        # 放在界面构建之前，与 GUI 初始化解耦，避免因界面在某些环境下卡住而导致目录未创建。
        self._ensure_runtime_dirs()

        # 初始化设备列表
        self.devices = {}

        # 创建界面
        self.create_widgets()

        # 加载配置
        self.load_config()

        # 更新IP信息
        self.update_ip_info()

        # 初始化一键启动/停止按钮状态
        self._refresh_ztp_buttons()

        # 启动系统托盘（失败静默，不影响窗口启动）
        try:
            self._init_system_tray()
        except Exception:
            pass
    
    # ------------------------------------------------------------------ NETCONF 网络配置管理
    def create_netconf_tab(self, parent=None):
        """创建 NETCONF 页（RFC 6241 + H3C Comware V7 私有扩展）

        与标准 RFC 6241 的差异已全部内置在 netconf_client 中，本页只负责交互：
          - 私有命名空间（共用 top / 模块专用）
          - 模块/表/行/列 数据树（不是 IETF YANG）
          - CLI 通道（Execution / Configuration）
          - save-point 回滚点
        """
        if parent is None:
            parent = self.content_area
        if not NETCONF_AVAILABLE:
            # paramiko 缺失：仅给出提示，不影响任何其它功能
            nf = ttk.Frame(parent)
            nf.pack(fill=tk.BOTH, expand=True)
            ttk.Label(nf, text="NETCONF 模块需要 paramiko 库（NETCONF over SSH）。\n"
                                "请在 Python 环境执行：pip install paramiko 后重启本程序。",
                      foreground="#C2410C", padding=20).pack(padx=20, pady=40)
            return

        netconf_frame = ttk.Frame(parent)
        netconf_frame.pack(fill=tk.BOTH, expand=True)

        # 说明
        ttk.Label(netconf_frame,
                  text="NETCONF over SSH（RFC 6241），已适配 H3C Comware V7：私有命名空间、"
                       "模块/表/行/列 数据树、CLI 通道、save-point 回滚点。"
                       "设备侧需先执行 netconf ssh server enable。",
                  foreground="#8B9BB0").pack(anchor='w', padx=8, pady=(4, 2))

        # ---------------- 连接区 ----------------
        conn_frame = ttk.LabelFrame(netconf_frame, text="连接（SSH / NETCONF）")
        conn_frame.pack(fill=tk.X, padx=8, pady=6)

        self.netconf_status_var = tk.StringVar(value="未连接")

        row1 = ttk.Frame(conn_frame)
        row1.pack(fill=tk.X, padx=6, pady=4)
        ttk.Label(row1, text="主机:", width=8).pack(side=tk.LEFT)
        self.netconf_host_var = tk.StringVar()
        ttk.Entry(row1, textvariable=self.netconf_host_var, width=22).pack(side=tk.LEFT, padx=4)
        ttk.Label(row1, text="端口:", width=6).pack(side=tk.LEFT)
        self.netconf_port_var = tk.StringVar(value="830")
        ttk.Entry(row1, textvariable=self.netconf_port_var, width=8).pack(side=tk.LEFT, padx=4)
        ttk.Label(row1, text="用户名:", width=8).pack(side=tk.LEFT)
        self.netconf_user_var = tk.StringVar()
        ttk.Entry(row1, textvariable=self.netconf_user_var, width=16).pack(side=tk.LEFT, padx=4)
        ttk.Label(row1, text="密码:", width=6).pack(side=tk.LEFT)
        self.netconf_pass_var = tk.StringVar()
        ttk.Entry(row1, textvariable=self.netconf_pass_var, width=16, show='*').pack(side=tk.LEFT, padx=4)

        row2 = ttk.Frame(conn_frame)
        row2.pack(fill=tk.X, padx=6, pady=(0, 6))
        self.netconf_connect_btn = ttk.Button(row2, text="连接", style="Primary.TButton", command=self._netconf_connect)
        self.netconf_connect_btn.pack(side=tk.LEFT, padx=4)
        self.netconf_disconnect_btn = ttk.Button(row2, text="断开", style="Danger.TButton", command=self._netconf_disconnect, state='disabled')
        self.netconf_disconnect_btn.pack(side=tk.LEFT, padx=4)
        ttk.Label(row2, text="状态:").pack(side=tk.LEFT, padx=(12, 2))
        ttk.Label(row2, textvariable=self.netconf_status_var, foreground="#C2410C").pack(side=tk.LEFT)
        ttk.Label(row2, text="命名空间:").pack(side=tk.LEFT, padx=(12, 2))
        self.netconf_ns_var = tk.StringVar(value="自动(跟随设备)")
        ZTPCombobox(row2, textvariable=self.netconf_ns_var,
                    values=["自动(跟随设备)", "共用 (top)", "模块专用"],
                    state='readonly', width=14).pack(side=tk.LEFT, padx=4)
        ttk.Button(row2, text="设备侧开启配置", command=self._netconf_gen_device_config).pack(side=tk.LEFT, padx=8)
        self.netconf_selftest_btn = ttk.Button(row2, text="自测连通性", command=self._netconf_do_selftest, state='disabled')
        self.netconf_selftest_btn.pack(side=tk.LEFT, padx=4)

        # ---------------- 能力协商区 ----------------
        cap_frame = ttk.LabelFrame(netconf_frame, text="能力协商（<hello> 返回）")
        cap_frame.pack(fill=tk.X, padx=8, pady=4)
        self.netconf_cap_summary_var = tk.StringVar(value="未连接")
        ttk.Label(cap_frame, textvariable=self.netconf_cap_summary_var,
                  foreground="#1F6FB2", padding=(6, 2)).pack(anchor='w')
        self.netconf_caps_text = ZTPText(cap_frame, height=4, wrap=tk.WORD,
                                                           font=('Consolas', 9))
        self.netconf_caps_text.pack(fill=tk.X, padx=6, pady=4)
        self.netconf_caps_text.insert(tk.END, "（连接后显示服务端协商能力与 session-id）")
        self.netconf_caps_text.config(state=tk.DISABLED)

        # ---------------- 操作区（内嵌页签） ----------------
        ops = ttk.Notebook(netconf_frame)
        ops.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        # ================= 查询 =================
        get_f = ttk.Frame(ops)
        ops.add(get_f, text='查询')

        gf = ttk.Frame(get_f)
        gf.pack(fill=tk.X, padx=6, pady=(6, 2))
        ttk.Label(gf, text="操作:").pack(side=tk.LEFT)
        self.netconf_get_op_var = tk.StringVar(value="get-config")
        ZTPCombobox(gf, textvariable=self.netconf_get_op_var,
                    values=["get-config", "get-bulk-config", "get", "get-bulk"],
                    state='readonly', width=16).pack(side=tk.LEFT, padx=4)
        ttk.Label(gf, text="数据仓:").pack(side=tk.LEFT, padx=(12, 2))
        self.netconf_get_source_var = tk.StringVar(value="running")
        ZTPCombobox(gf, textvariable=self.netconf_get_source_var,
                    values=["running", "candidate"], state='readonly', width=12).pack(side=tk.LEFT, padx=4)
        ttk.Label(gf, text="批量条数(count):").pack(side=tk.LEFT, padx=(12, 2))
        self.netconf_get_count_var = tk.StringVar()
        ttk.Entry(gf, textvariable=self.netconf_get_count_var, width=7).pack(side=tk.LEFT, padx=4)

        gf2 = ttk.Frame(get_f)
        gf2.pack(fill=tk.X, padx=6, pady=2)
        ttk.Label(gf2, text="模块:").pack(side=tk.LEFT)
        self.netconf_get_module_var = tk.StringVar(value="Ifmgr")
        ttk.Entry(gf2, textvariable=self.netconf_get_module_var, width=16).pack(side=tk.LEFT, padx=4)
        ttk.Label(gf2, text="表:").pack(side=tk.LEFT, padx=(12, 2))
        self.netconf_get_table_var = tk.StringVar(value="Interfaces")
        ttk.Entry(gf2, textvariable=self.netconf_get_table_var, width=18).pack(side=tk.LEFT, padx=4)
        ttk.Label(gf2, text="列(逗号分隔):").pack(side=tk.LEFT, padx=(12, 2))
        self.netconf_get_cols_var = tk.StringVar(value="IfIndex,Name")
        ttk.Entry(gf2, textvariable=self.netconf_get_cols_var, width=26).pack(side=tk.LEFT, padx=4)

        gf3 = ttk.Frame(get_f)
        gf3.pack(fill=tk.X, padx=6, pady=(2, 6))
        self.netconf_get_btn = ttk.Button(gf3, text="执行查询", style="Primary.TButton", command=self._netconf_do_get)
        self.netconf_get_btn.pack(side=tk.LEFT, padx=4)
        self.netconf_sessions_btn = ttk.Button(gf3, text="查看会话 get-sessions", command=self._netconf_do_sessions)
        self.netconf_sessions_btn.pack(side=tk.LEFT, padx=8)
        self.netconf_schema_btn = ttk.Button(gf3, text="拉取Schema", command=self._netconf_do_schema)
        self.netconf_schema_btn.pack(side=tk.LEFT, padx=8)
        self.netconf_schemas_btn = ttk.Button(gf3, text="查看设备 schemas", command=self._netconf_do_list_schemas)
        self.netconf_schemas_btn.pack(side=tk.LEFT, padx=8)
        ttk.Label(gf3, text="模块/表/列留空则取全量；count 仅对 get-bulk 系列有效；"
                  "拉取Schema 用「模块」框的值查该模块真实 YANG（字段名以此为准）；"
                  "「查看 schemas」列出本机所有可用模块名",
                  foreground="#8B9BB0").pack(side=tk.LEFT, padx=8)

        # ================= 修改 edit-config =================
        edit_f = ttk.Frame(ops)
        ops.add(edit_f, text='修改 edit-config')
        ef = ttk.Frame(edit_f)
        ef.pack(fill=tk.X, padx=6, pady=6)
        ttk.Label(ef, text="目标数据仓:").pack(side=tk.LEFT)
        self.netconf_edit_target_var = tk.StringVar(value="running")
        ZTPCombobox(ef, textvariable=self.netconf_edit_target_var,
                    values=["running", "candidate"], state='readonly', width=12).pack(side=tk.LEFT, padx=4)
        ttk.Label(ef, text="缺省操作:").pack(side=tk.LEFT, padx=(12, 2))
        self.netconf_edit_op_var = tk.StringVar(value="merge")
        ZTPCombobox(ef, textvariable=self.netconf_edit_op_var,
                    values=["merge", "replace", "none"], state='readonly', width=12).pack(side=tk.LEFT, padx=4)
        ttk.Label(ef, text="错误策略:").pack(side=tk.LEFT, padx=(12, 2))
        self.netconf_edit_err_var = tk.StringVar(value="rollback-on-error")
        ZTPCombobox(ef, textvariable=self.netconf_edit_err_var,
                    values=["rollback-on-error", "stop-on-error", "continue-on-error"],
                    state='readonly', width=18).pack(side=tk.LEFT, padx=4)
        ttk.Label(ef, text="试运行:").pack(side=tk.LEFT, padx=(12, 2))
        self.netconf_edit_test_var = tk.StringVar(value="set")
        ZTPCombobox(ef, textvariable=self.netconf_edit_test_var,
                    values=["set", "test-then-set", "test-only"], state='readonly', width=14).pack(side=tk.LEFT, padx=4)
        ttk.Label(edit_f, text="配置内容（H3C 模块/表/行/列；会自动包 <top>，无需手写）:",
                  padding=(6, 0)).pack(anchor='w')
        self.netconf_edit_xml = ZTPText(edit_f, height=8, wrap=tk.WORD, font=('Consolas', 10))
        self.netconf_edit_xml.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)
        # 【重要】原示例是 IETF YANG（ietf-interfaces），发到 H3C 必报 unknown-namespace
        self.netconf_edit_xml.insert(tk.END,
            '<!-- 例：修改 Syslog 日志缓冲区大小为 512 -->\n'
            '<Syslog nc:operation="merge">\n'
            '  <LogBuffer>\n'
            '    <BufferSize>512</BufferSize>\n'
            '  </LogBuffer>\n'
            '</Syslog>')
        self.netconf_edit_btn = ttk.Button(edit_f, text="执行 edit-config", style="Primary.TButton", command=self._netconf_do_edit)
        self.netconf_edit_btn.pack(anchor='e', padx=6, pady=4)

        # ================= CLI 命令行 =================
        cli_f = ttk.Frame(ops)
        ops.add(cli_f, text='CLI 命令行')
        cf = ttk.Frame(cli_f)
        cf.pack(fill=tk.X, padx=6, pady=6)
        ttk.Label(cf, text="执行模式:").pack(side=tk.LEFT)
        self.netconf_cli_mode_var = tk.StringVar(value="Execution")
        ZTPCombobox(cf, textvariable=self.netconf_cli_mode_var,
                    values=["Execution", "Configuration"], state='readonly',
                    width=14).pack(side=tk.LEFT, padx=4)
        ttk.Label(cf, text="channel:").pack(side=tk.LEFT, padx=(12, 2))
        self.netconf_cli_channel_var = tk.StringVar(value="")
        ZTPCombobox(cf, textvariable=self.netconf_cli_channel_var,
                    values=["", "false", "true", "persist"], state='readonly',
                    width=10).pack(side=tk.LEFT, padx=4)
        ttk.Label(cf, text="回滚时报错:").pack(side=tk.LEFT, padx=(12, 2))
        self.netconf_cli_err_var = tk.StringVar(value="")
        ZTPCombobox(cf, textvariable=self.netconf_cli_err_var,
                    values=["", "true", "false"], state='readonly',
                    width=8).pack(side=tk.LEFT, padx=4)
        ttk.Label(cf, text="Execution=用户视图，Configuration=系统视图；"
                           "channel=persist 会记住上次所在视图",
                  foreground="#8B9BB0").pack(side=tk.LEFT, padx=10)

        ttk.Label(cli_f, text="命令行（每行一条）:", padding=(6, 0)).pack(anchor='w')
        self.netconf_cli_text = ZTPText(cli_f, height=8, wrap=tk.WORD, font=('Consolas', 10))
        self.netconf_cli_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)
        self.netconf_cli_text.insert(tk.END, "display vlan\ndisplay interface brief")
        cli_btn_row = ttk.Frame(cli_f)
        cli_btn_row.pack(fill=tk.X, padx=6, pady=4)
        self.netconf_cli_clear_btn = ttk.Button(cli_btn_row, text="清空",
                                                command=self._netconf_cli_clear)
        self.netconf_cli_clear_btn.pack(side=tk.LEFT)
        self.netconf_cli_reset_btn = ttk.Button(cli_btn_row, text="恢复示例",
                                                command=self._netconf_cli_reset)
        self.netconf_cli_reset_btn.pack(side=tk.LEFT, padx=(6, 0))
        self.netconf_cli_btn = ttk.Button(cli_btn_row, text="下发命令行",
                                          style="Primary.TButton",
                                          command=self._netconf_do_cli)
        self.netconf_cli_btn.pack(side=tk.RIGHT)

        # ================= 配置文件 / 回滚 =================
        file_f = ttk.Frame(ops)
        ops.add(file_f, text='配置文件/回滚')

        s1 = ttk.Frame(file_f)
        s1.pack(fill=tk.X, padx=6, pady=(6, 3))
        ttk.Label(s1, text="保存文件:", width=10).pack(side=tk.LEFT)
        self.netconf_file_save_var = tk.StringVar()
        ttk.Entry(s1, textvariable=self.netconf_file_save_var, width=24).pack(side=tk.LEFT, padx=4)
        self.netconf_save_ow_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(s1, text="覆盖同名(OverWrite)", variable=self.netconf_save_ow_var).pack(side=tk.LEFT, padx=6)
        self.netconf_save_btn = ttk.Button(s1, text="保存 save", style="Primary.TButton", command=self._netconf_do_save)
        self.netconf_save_btn.pack(side=tk.LEFT, padx=8)

        s2 = ttk.Frame(file_f)
        s2.pack(fill=tk.X, padx=6, pady=3)
        ttk.Label(s2, text="加载文件:", width=10).pack(side=tk.LEFT)
        self.netconf_file_load_var = tk.StringVar()
        ttk.Entry(s2, textvariable=self.netconf_file_load_var, width=24).pack(side=tk.LEFT, padx=4)
        self.netconf_load_btn = ttk.Button(s2, text="加载 load", command=self._netconf_do_load)
        self.netconf_load_btn.pack(side=tk.LEFT, padx=8)
        ttk.Label(s2, text="rollback 文件:", width=14).pack(side=tk.LEFT, padx=(12, 2))
        self.netconf_file_rb_var = tk.StringVar()
        ttk.Entry(s2, textvariable=self.netconf_file_rb_var, width=20).pack(side=tk.LEFT, padx=4)
        self.netconf_rb_file_btn = ttk.Button(s2, text="回滚到文件", style="Danger.TButton", command=self._netconf_do_rollback_file)
        self.netconf_rb_file_btn.pack(side=tk.LEFT, padx=8)

        s3 = ttk.LabelFrame(file_f, text="save-point 回滚点（回滚运行配置）")
        s3.pack(fill=tk.X, padx=6, pady=(6, 3))
        s3b = ttk.Frame(s3)
        s3b.pack(fill=tk.X, padx=4, pady=4)
        ttk.Label(s3b, text="标签:").pack(side=tk.LEFT)
        self.netconf_sp_label_var = tk.StringVar()
        ttk.Entry(s3b, textvariable=self.netconf_sp_label_var, width=18).pack(side=tk.LEFT, padx=4)
        ttk.Label(s3b, text="超时(秒):").pack(side=tk.LEFT, padx=(12, 2))
        self.netconf_sp_timeout_var = tk.StringVar(value="600")
        ttk.Entry(s3b, textvariable=self.netconf_sp_timeout_var, width=8).pack(side=tk.LEFT, padx=4)
        self.netconf_sp_begin_btn = ttk.Button(s3b, text="起回滚点 begin", command=lambda: self._netconf_do_savepoint('begin'))
        self.netconf_sp_begin_btn.pack(side=tk.LEFT, padx=6)
        self.netconf_sp_commit_btn = ttk.Button(s3b, text="打点 commit", style="Primary.TButton", command=lambda: self._netconf_do_savepoint('commit'))
        self.netconf_sp_commit_btn.pack(side=tk.LEFT, padx=4)
        self.netconf_sp_rb_btn = ttk.Button(s3b, text="回滚 rollback", style="Danger.TButton", command=lambda: self._netconf_do_savepoint('rollback'))
        self.netconf_sp_rb_btn.pack(side=tk.LEFT, padx=4)
        self.netconf_sp_end_btn = ttk.Button(s3b, text="结束 end", command=lambda: self._netconf_do_savepoint('end'))
        self.netconf_sp_end_btn.pack(side=tk.LEFT, padx=4)
        ttk.Label(s3, text="流程：begin → 下发配置 → commit（打回滚点）→ 有问题 rollback → end。"
                           "会话空闲超过超时时间会自动回滚到最近回滚点。",
                  foreground="#8B9BB0", padding=(6, 0)).pack(anchor='w', pady=(0, 4))

        # ================= 事务 candidate =================
        cm_f = ttk.Frame(ops)
        ops.add(cm_f, text='事务 candidate')
        bf = ttk.Frame(cm_f)
        bf.pack(fill=tk.X, padx=6, pady=6)
        self.netconf_lock_btn = ttk.Button(bf, text="加锁 lock", command=self._netconf_do_lock)
        self.netconf_lock_btn.pack(side=tk.LEFT, padx=4)
        self.netconf_unlock_btn = ttk.Button(bf, text="解锁 unlock", command=self._netconf_do_unlock)
        self.netconf_unlock_btn.pack(side=tk.LEFT, padx=4)
        self.netconf_copy_btn = ttk.Button(bf, text="running→candidate", command=self._netconf_do_copy)
        self.netconf_copy_btn.pack(side=tk.LEFT, padx=4)
        self.netconf_commit_btn = ttk.Button(bf, text="提交 commit", style="Primary.TButton", command=self._netconf_do_commit)
        self.netconf_commit_btn.pack(side=tk.LEFT, padx=4)
        self.netconf_discard_btn = ttk.Button(bf, text="丢弃 discard-changes", style="Danger.TButton", command=self._netconf_do_discard)
        self.netconf_discard_btn.pack(side=tk.LEFT, padx=4)
        bf2 = ttk.Frame(cm_f)
        bf2.pack(fill=tk.X, padx=6, pady=(0, 6))
        self.netconf_cancel_btn = ttk.Button(bf2, text="取消试运行 cancel-commit", command=self._netconf_do_cancel_commit)
        self.netconf_cancel_btn.pack(side=tk.LEFT, padx=4)
        self.netconf_delcfg_btn = ttk.Button(bf2, text="删除候选 delete-config", style="Danger.TButton", command=self._netconf_do_delete_config)
        self.netconf_delcfg_btn.pack(side=tk.LEFT, padx=4)
        ttk.Label(cm_f, text="目标数据仓默认跟随设备能力：宣告 :candidate 用 candidate，否则用 running。\n"
                             "H3C 的 copy-config 仅支持 running→candidate。",
                  foreground="#8B9BB0", padding=(6, 0)).pack(anchor='w', pady=4)
        self.netconf_cap_warn_var = tk.StringVar(value="")
        ttk.Label(cm_f, textvariable=self.netconf_cap_warn_var,
                  foreground="#C2410C", padding=(6, 0)).pack(anchor='w')

        # ================= 原始 RPC =================
        raw_f = ttk.Frame(ops)
        ops.add(raw_f, text='原始 RPC')
        ttk.Label(raw_f, text="自定义 <rpc> 内部 XML（无需包裹 <rpc>/message-id；"
                              "可直接使用 nc: 与 h3c: 前缀）:", padding=(6, 0)).pack(anchor='w')
        self.netconf_raw_xml = ZTPText(raw_f, height=10, wrap=tk.WORD, font=('Consolas', 10))
        self.netconf_raw_xml.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)
        self.netconf_raw_xml.insert(tk.END,
            '<!-- 例：取 Syslog 模块全部运行状态 -->\n'
            '<get>\n'
            '  <filter type="subtree">\n'
            '    <top xmlns="http://www.h3c.com/netconf/data:1.0">\n'
            '      <Syslog/>\n'
            '    </top>\n'
            '  </filter>\n'
            '</get>')
        self.netconf_raw_btn = ttk.Button(raw_f, text="发送 RPC", style="Primary.TButton", command=self._netconf_do_raw)
        self.netconf_raw_btn.pack(anchor='e', padx=6, pady=4)

        # ================= 事件订阅（RFC 5277） =================
        sub_f = ttk.Frame(ops)
        ops.add(sub_f, text='事件订阅')
        ttk.Label(sub_f,
                  text="RFC 5277 事件订阅（create-subscription / cancel-subscription）。"
                       "订阅复用当前 NETCONF 会话，后台线程实时监听设备上送的 <notification>。"
                       "订阅期间其它 RPC 按钮自动禁用，避免争用通道。",
                  foreground="#8B9BB0", padding=(6, 0)).pack(anchor='w', padx=6, pady=(4, 2))

        sub_ctrl = ttk.Frame(sub_f)
        sub_ctrl.pack(fill=tk.X, padx=6, pady=2)
        ttk.Label(sub_ctrl, text="事件流:").pack(side=tk.LEFT)
        self.netconf_sub_stream_var = tk.StringVar(value="NETCONF")
        ZTPCombobox(sub_ctrl, textvariable=self.netconf_sub_stream_var,
                    values=["NETCONF", "NETCONF_MONITOR_EXTENSION"],
                    state='readonly', width=26).pack(side=tk.LEFT, padx=4)
        ttk.Label(sub_ctrl, text="过滤(filter 子树，可选):").pack(side=tk.LEFT, padx=(14, 2))
        self.netconf_sub_filter_var = tk.StringVar()
        ttk.Entry(sub_ctrl, textvariable=self.netconf_sub_filter_var, width=34).pack(side=tk.LEFT, padx=4)

        sub_btns = ttk.Frame(sub_f)
        sub_btns.pack(fill=tk.X, padx=6, pady=(2, 4))
        self.netconf_sub_btn = ttk.Button(sub_btns, text="订阅", style="Primary.TButton", command=self._netconf_sub_start, state='disabled')
        self.netconf_sub_btn.pack(side=tk.LEFT, padx=4)
        self.netconf_sub_stop_btn = ttk.Button(sub_btns, text="停止订阅", style="Danger.TButton", command=self._netconf_sub_stop, state='disabled')
        self.netconf_sub_stop_btn.pack(side=tk.LEFT, padx=4)
        ttk.Label(sub_btns, text="状态:").pack(side=tk.LEFT, padx=(14, 2))
        self.netconf_sub_status_var = tk.StringVar(value="未订阅")
        ttk.Label(sub_btns, textvariable=self.netconf_sub_status_var, foreground="#C2410C").pack(side=tk.LEFT)
        self._sub_event_count = 0
        self.netconf_sub_count_var = tk.StringVar(value="已收 0 条")
        ttk.Label(sub_btns, textvariable=self.netconf_sub_count_var, foreground="#1F6FB2").pack(side=tk.LEFT, padx=(12, 2))

        ttk.Label(sub_f, text="实时事件（设备上送的 <notification>）:", padding=(6, 0)).pack(anchor='w')
        self.netconf_sub_text = ZTPText(sub_f, height=14, wrap=tk.WORD, font=('Consolas', 9))
        self.netconf_sub_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)
        self.netconf_sub_text.insert(tk.END, "（订阅后，设备主动上送的事件会实时显示在这里）")
        self.netconf_sub_text.config(state=tk.DISABLED)
        self._netconf_sub = None

        # 事件区工具栏（清空 / 导出）
        sub_evt_bar = ttk.Frame(sub_f)
        sub_evt_bar.pack(fill=tk.X, padx=6, pady=(0, 6))
        ttk.Button(sub_evt_bar, text="清空事件区", command=self._netconf_sub_clear).pack(side=tk.LEFT, padx=4)
        ttk.Button(sub_evt_bar, text="导出事件日志", command=self._netconf_sub_export).pack(side=tk.LEFT, padx=4)

        # ---------------- 输出区 ----------------
        out_frame = ttk.LabelFrame(netconf_frame, text="报文 / 日志")
        out_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=(2, 8))
        self.netconf_output = ZTPText(out_frame, height=10, wrap=tk.WORD, font=('Consolas', 9))
        self.netconf_output.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)
        self.netconf_output.insert(tk.END, "等待连接...\n")

        # 操作按钮集合（连接前禁用）
        self._netconf_op_buttons = [
            self.netconf_get_btn, self.netconf_sessions_btn, self.netconf_schema_btn,
            self.netconf_schemas_btn,
            self.netconf_edit_btn, self.netconf_cli_btn, self.netconf_save_btn, self.netconf_load_btn,
            self.netconf_rb_file_btn, self.netconf_sp_begin_btn,
            self.netconf_sp_commit_btn, self.netconf_sp_rb_btn, self.netconf_sp_end_btn,
            self.netconf_lock_btn, self.netconf_unlock_btn, self.netconf_copy_btn,
            self.netconf_commit_btn, self.netconf_discard_btn,
            self.netconf_cancel_btn, self.netconf_delcfg_btn, self.netconf_raw_btn,
            self.netconf_selftest_btn,
        ]
        for b in self._netconf_op_buttons:
            self._set_netconf_btn_state(b, False)

        self.netconf_client = None

    # ----- NETCONF 辅助方法 -----
    def _set_netconf_btn_state(self, b, enabled):
        """统一设置 NETCONF 按钮的启用/禁用态。

        禁用时把光标改回箭头（启用时是手型），让用户不靠颜色也能判断按钮
        能不能点。历史上 Primary.TButton 的禁用背景用的是淡橙 #F5D9B8，
        与启用态的实心虎橙 #E8832A 只差一个色阶，配白字几乎消融在背景里，
        用户会误以为按钮变灰或消失了；现在禁用态统一改走中性灰。
        """
        try:
            b.config(state='normal' if enabled else 'disabled',
                     cursor='hand2' if enabled else 'arrow')
        except Exception:
            pass

    def _netconf_log(self, msg, color=None):
        if not hasattr(self, 'netconf_output'):
            return
        tag = None
        if color:
            tag = "nc_%s" % color
            try:
                self.netconf_output.tag_config(tag, foreground=color)
            except Exception:
                tag = None
        line = "[%s] %s\n" % (datetime.now().strftime("%H:%M:%S"), msg)
        self.netconf_output.insert(tk.END, line, tag)
        self.netconf_output.see(tk.END)

    def _netconf_set_status(self, text, connected=None):
        if hasattr(self, 'netconf_status_var'):
            self.netconf_status_var.set(text)
        if connected is True:
            if hasattr(self, 'netconf_connect_btn'):
                self._set_netconf_btn_state(self.netconf_connect_btn, False)
            if hasattr(self, 'netconf_disconnect_btn'):
                self._set_netconf_btn_state(self.netconf_disconnect_btn, True)
            for b in getattr(self, '_netconf_op_buttons', []):
                self._set_netconf_btn_state(b, True)
        elif connected is False:
            if hasattr(self, 'netconf_connect_btn'):
                self._set_netconf_btn_state(self.netconf_connect_btn, True)
            if hasattr(self, 'netconf_disconnect_btn'):
                self._set_netconf_btn_state(self.netconf_disconnect_btn, False)
            for b in getattr(self, '_netconf_op_buttons', []):
                self._set_netconf_btn_state(b, False)

    # ----- 连接 -----
    def _netconf_ns_arg(self):
        """把界面上的命名空间选择翻译成 NetconfClient 的 specific_namespace 参数"""
        mode = getattr(self, 'netconf_ns_var', None)
        if mode is None:
            return None
        v = mode.get()
        if v.startswith("共用"):
            return False
        if v.startswith("模块专用"):
            return True
        return None  # 自动：跟随设备能力

    def _netconf_connect(self):
        host = self.netconf_host_var.get().strip()
        if not host:
            messagebox.showerror("提示", "请先填写主机地址")
            return
        try:
            port = int(self.netconf_port_var.get().strip() or "830")
        except ValueError:
            messagebox.showerror("提示", "端口必须是数字")
            return
        ns_arg = self._netconf_ns_arg()
        self._netconf_log("正在连接 %s:%d ...（命名空间=%s）"
                          % (host, port, {None: "自动", True: "模块专用", False: "共用"}.get(ns_arg)))
        self.netconf_connect_btn.config(state='disabled')

        # NETCONF 全量收发报文落盘（真机排障：设备回什么，文件里就有什么）
        try:
            if callable(set_wire_log_path):
                _log_dir = os.path.join(self.tftp_root_dir, 'logs')
                if not os.path.isdir(_log_dir):
                    os.makedirs(_log_dir)
                set_wire_log_path(os.path.join(_log_dir, 'netconf_wire.log'))
        except Exception:
            pass

        def worker():
            try:
                client = NetconfClient(
                    host=host, port=port,
                    username=self.netconf_user_var.get(),
                    password=self.netconf_pass_var.get(),
                    timeout=20,
                    specific_namespace=ns_arg,
                )
                client.connect()
                self.root.after(0, self._netconf_on_connected, client)
            except Exception as e:
                self.root.after(0, self._netconf_on_connect_error, str(e))

        threading.Thread(target=worker, daemon=True).start()

    def _netconf_on_connected(self, client):
        self.netconf_client = client
        self._netconf_set_status("已连接 (session-id=%s)" % (client.session_id or "?"), connected=True)

        mode_cn = "模块专用（无 top）" if client.specific_namespace else "共用（有 top）"
        # 能力面板
        self.netconf_caps_text.config(state=tk.NORMAL)
        self.netconf_caps_text.delete("1.0", tk.END)
        self.netconf_caps_text.insert(tk.END, "session-id: %s\n" % (client.session_id or "?"))
        self.netconf_caps_text.insert(tk.END, "帧格式: base:%s\n" % client.version)
        self.netconf_caps_text.insert(tk.END, "命名空间: %s\n" % mode_cn)
        self.netconf_caps_text.insert(tk.END, "默认数据仓: %s\n" % client.default_datastore())
        self.netconf_caps_text.insert(tk.END, "\n".join(client.server_capabilities))
        # 强制模块专用但设备不支持：红字告警
        self.netconf_caps_text.tag_configure("warn", foreground="#C2410C")
        if client.specific_ns_forced_without_device_support:
            self.netconf_caps_text.insert(tk.END, "\n⚠ 已强制【模块专用】但设备未宣告 specific-namespace 能力，"
                                                 "设备可能拒绝此类报文，建议改「共用」或「自动」。\n", "warn")
        self.netconf_caps_text.config(state=tk.DISABLED)

        # 摘要行
        bits = ["base:%s" % client.version, mode_cn, "默认=%s" % client.default_datastore()]
        if client.has_candidate:
            bits.append("支持 candidate")
        elif client.has_writable_running:
            bits.append("writable-running")
        h3c_caps = client.h3c_private_capabilities()
        if h3c_caps:
            bits.append("H3C 私有能力 %d 项" % len(h3c_caps))
        self.netconf_cap_summary_var.set(" | ".join(bits))

        # 无 candidate 时给出明确提示，避免误用事务按钮
        warn_msgs = []
        if not client.has_candidate:
            warn_msgs.append("⚠ 本设备未宣告 :candidate。请直接在 running 上操作（edit-config 立即生效），"
                             "回滚请用 save-point 或 rollback<file>。")
        if client.specific_ns_forced_without_device_support:
            warn_msgs.append("⚠ 已强制【模块专用】但设备未宣告 specific-namespace 能力，设备可能拒绝此类报文；"
                             "建议改「共用」或「自动」。")
        self.netconf_cap_warn_var.set("\n".join(warn_msgs))

        # 数据仓下拉跟随设备能力
        ds = client.default_datastore()
        if hasattr(self, 'netconf_get_source_var'):
            self.netconf_get_source_var.set(ds)
        if hasattr(self, 'netconf_edit_target_var'):
            self.netconf_edit_target_var.set(ds)

        self._netconf_log("连接成功，session-id=%s，服务端能力 %d 项，%s"
                          % (client.session_id or "?", len(client.server_capabilities), mode_cn))
        for c in h3c_caps:
            self._netconf_log("  H3C 能力: %s" % c, color="#1F6FB2")

        # 事件订阅按钮：连接后可用（停止按钮保持禁用）
        if hasattr(self, 'netconf_sub_btn'):
            self.netconf_sub_btn.config(state='normal')
        if hasattr(self, 'netconf_sub_stop_btn'):
            self.netconf_sub_stop_btn.config(state='disabled')
        if hasattr(self, 'netconf_sub_status_var'):
            self.netconf_sub_status_var.set("未订阅")

    def _netconf_on_connect_error(self, err):
        self._netconf_set_status("未连接", connected=False)
        self._netconf_log("连接失败：%s" % err, color="#C2410C")

    def _netconf_disconnect(self):
        # 真机教训（2026-09-01）：旧实现直接在 Tk 主线程里 sub_stop(join 5s)
        # + client.close()(recv 最长阻塞一个 channel timeout)，若设备此前收到过
        # 无 filter 的全量查询迟迟不回包，整窗直接"未响应"。
        # 现在主线程只做三件事：摘引用、冻结按钮、起后台线程——零网络零等待。
        client = self.netconf_client
        sub = getattr(self, '_netconf_sub', None)
        self.netconf_client = None
        self._netconf_sub = None
        self._netconf_set_status("断开中...", connected=False)
        if hasattr(self, 'netconf_connect_btn'):
            # 断开收尾前先禁"连接"，避免旧会话未关完又开新会话（设备会话数有限）
            self._set_netconf_btn_state(self.netconf_connect_btn, False)
        if hasattr(self, 'netconf_cap_summary_var'):
            self.netconf_cap_summary_var.set("未连接")
        if hasattr(self, 'netconf_sub_status_var'):
            self.netconf_sub_status_var.set("未订阅")
        self._netconf_log("正在断开连接...")

        def worker():
            if sub is not None:
                try:
                    # 不发 cancel（通道即将关闭），只令 reader 快速退出：
                    # 把 recv 超时压到 0.5s，reader 下轮循环即见 _running=False
                    sub._stopping = True
                    sub._running = False
                    sub._set_channel_timeout(0.5)
                except Exception:
                    pass
                try:
                    if sub._thread is not None:
                        sub._thread.join(timeout=3)
                except Exception:
                    pass
            if client is not None:
                try:
                    # close() 内部已把 recv 超时压到 2s，设备不回 close-session
                    # 的 ok 也只会阻塞 2 秒，且这里在后台线程，不冻结界面
                    client.close()
                except Exception:
                    pass

            def done():
                self._netconf_set_status("未连接", connected=False)
                if hasattr(self, 'netconf_sub_stop_btn'):
                    self._set_netconf_btn_state(self.netconf_sub_stop_btn, False)
                self._netconf_log("已断开连接")
            try:
                self.root.after(0, done)
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    # ----- 事件订阅（RFC 5277） -----
    def _set_sub_mode(self, active):
        """订阅期间禁用其它 RPC 按钮，避免与后台 reader 争用同一 NETCONF 通道。

        解除独占（active=False）时不能无条件把按钮全恢复：若此时连接已断开，
        按钮必须保持禁用，否则用户会点到发不出去的 RPC。所以恢复与否一律以
        当前实际连接状态为准。
        """
        if not hasattr(self, '_netconf_op_buttons'):
            return
        if active:
            enable_ops = False
        else:
            client = getattr(self, 'netconf_client', None)
            enable_ops = bool(client is not None and getattr(client, 'connected', False))
        for b in self._netconf_op_buttons:
            self._set_netconf_btn_state(b, enable_ops)
        if hasattr(self, 'netconf_sub_btn'):
            self._set_netconf_btn_state(self.netconf_sub_btn, enable_ops)
        if hasattr(self, 'netconf_sub_stop_btn'):
            self._set_netconf_btn_state(self.netconf_sub_stop_btn, active)

    def _netconf_sub_start(self):
        if not self._netconf_ready():
            return
        # 允许在「上一次已结束（含订阅被设备拒绝/失败）」后重新发起；
        # 仅当仍在活跃订阅中才拦截，避免真机拒绝后用户被永久卡死无法重试。
        existing = getattr(self, '_netconf_sub', None)
        if existing is not None and existing._running:
            self._netconf_log("已在订阅中，请先停止", color="#C2410C")
            return
        self._netconf_sub = None
        client = self.netconf_client
        stream = self.netconf_sub_stream_var.get().strip() or "NETCONF"
        filter_xml = self.netconf_sub_filter_var.get().strip() or None
        # 清空事件区
        try:
            self.netconf_sub_text.config(state=tk.NORMAL)
            self.netconf_sub_text.delete("1.0", tk.END)
            self.netconf_sub_text.config(state=tk.DISABLED)
        except Exception:
            pass
        self._sub_event_count = 0
        self.netconf_sub_count_var.set("已收 0 条")
        # RFC 5277 事件订阅需要设备宣告 :notification 与 :interleave 能力；
        # 不硬拦截（部分设备能力列表不全但仍支持），先提示避免盲目发 RPC。
        caps = getattr(client, "server_capabilities", []) or []
        missing = [c for c in (CAP_NOTIFICATION, CAP_INTERLEAVE) if c and c not in caps]
        if missing:
            self._netconf_log("设备未宣告事件订阅所需能力：%s，订阅可能被拒绝" % "、".join(missing), color="#C2410C")
        self.netconf_sub_status_var.set("订阅中（等待设备确认）...")
        self._netconf_log("发起事件订阅：stream=%s%s"
                          % (stream, "，filter=已设置" if filter_xml else "，filter=无（收全部）"))
        try:
            self._netconf_sub = client.create_subscription(
                stream=stream,
                filter_xml=filter_xml,
                on_notification=self._netconf_sub_on_notification,
                on_error=self._netconf_sub_on_error,
                on_state=self._netconf_sub_on_state,
            )
        except Exception as e:
            self._netconf_sub = None
            self._netconf_sub_on_error(e)
            return
        self._set_sub_mode(True)

        def worker():
            try:
                self._netconf_sub.start()
            except Exception as e:
                self.root.after(0, self._netconf_sub_on_error, e)
        threading.Thread(target=worker, daemon=True).start()

    def _netconf_sub_stop(self, force=False):
        sub = getattr(self, '_netconf_sub', None)
        if sub is None or not sub._running:
            self._netconf_sub = None
            self._set_sub_mode(False)
            return
        if force:
            # 断开/通道即将关闭：不再发 cancel，直接令 reader 退出
            try:
                sub._stopping = True
                sub._running = False
                sub._restore_channel_timeout()
            except Exception:
                pass
            try:
                if sub._thread is not None:
                    sub._thread.join(timeout=5)
            except Exception:
                pass
            self._netconf_sub = None
            self._set_sub_mode(False)
            return
        # 非 force：与断开同款铁律——主线程绝不等设备回包。
        # sub.stop() 内部 cancel 最长等 10s + join 5s，放主线程会整窗未响应。
        # 按钮保持禁用（独占不解除），直到后台完成回调 on_state("stopped")
        # / on_error 统一解锁，避免停止期间其它 RPC 与订阅 reader 抢通道。
        try:
            self.netconf_sub_status_var.set("停止中...")
        except Exception:
            pass

        def worker():
            try:
                sub.stop()
            except Exception as e:
                self.root.after(0, self._netconf_sub_on_error, e)
                return
            self._netconf_sub = None   # 仅赋值，不触控件
        threading.Thread(target=worker, daemon=True).start()

    def _netconf_sub_on_notification(self, d):
        def append():
            try:
                self.netconf_sub_text.config(state=tk.NORMAL)
                ts = d.get("eventTime") or "?"
                self._sub_event_count += 1
                self.netconf_sub_count_var.set("已收 %d 条" % self._sub_event_count)
                self.netconf_sub_text.insert(tk.END, "[%s]\n%s\n" % (ts, d.get("event_xml", "")))
                self.netconf_sub_text.see(tk.END)
                self.netconf_sub_text.config(state=tk.DISABLED)
            except Exception:
                pass
        self.root.after(0, append)

    def _netconf_sub_on_error(self, e):
        # 可能从后台线程触发（订阅启动失败/停止失败），控件操作必须回主线程
        def handle():
            self._netconf_log("[事件订阅] 错误：%s" % e, color="#C2410C")
            # 订阅失败（设备拒绝 / 启动线程抛异常）必须解除独占，否则
            # _set_sub_mode(True) 的禁用态会永久残留，CLI 等所有 RPC 按钮
            # 将再也点不动。这里统一收口解锁并复位订阅状态。
            self._netconf_sub = None
            self._set_sub_mode(False)
            if hasattr(self, 'netconf_sub_status_var'):
                self.netconf_sub_status_var.set("订阅失败")
        self.root.after(0, handle)

    def _netconf_sub_on_state(self, s, msg):
        def update():
            if s == "subscribed":
                self.netconf_sub_status_var.set("已订阅：%s" % msg)
            elif s == "stopped":
                self.netconf_sub_status_var.set("已停止：%s" % msg)
                self._set_sub_mode(False)
            elif s == "error":
                self.netconf_sub_status_var.set("错误：%s" % msg)
                self._netconf_sub = None
                self._set_sub_mode(False)
            self._netconf_log("[事件订阅] %s" % msg)
        self.root.after(0, update)

    def _netconf_sub_clear(self):
        """清空事件区并重置计数"""
        self._sub_event_count = 0
        self.netconf_sub_count_var.set("已收 0 条")
        try:
            self.netconf_sub_text.config(state=tk.NORMAL)
            self.netconf_sub_text.delete("1.0", tk.END)
            self.netconf_sub_text.insert(tk.END, "（订阅后，设备主动上送的事件会实时显示在这里）")
            self.netconf_sub_text.config(state=tk.DISABLED)
        except Exception:
            pass

    def _netconf_sub_export(self):
        """将事件区内容导出为日志文件"""
        try:
            content = self.netconf_sub_text.get("1.0", tk.END)
        except Exception:
            content = ""
        if not content.strip():
            self._netconf_log("事件区为空，无可导出内容", color="#C2410C")
            return
        path = filedialog.asksaveasfilename(
            title="导出事件日志",
            defaultextension=".log",
            filetypes=[("文本日志", "*.log"), ("纯文本", "*.txt"), ("全部", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            self._netconf_log("事件日志已导出：%s" % path)
        except Exception as e:
            self._netconf_log("导出失败：%s" % e, color="#C2410C")

    def _netconf_run(self, fn, on_done, *args):
        """在后台线程执行 NETCONF 操作，结果通过回调（root.after）回写 UI"""
        def worker():
            try:
                result = fn(*args)
                self.root.after(0, on_done, True, result, None)
            except Exception as e:
                self.root.after(0, on_done, False, None, e)
        threading.Thread(target=worker, daemon=True).start()

    def _netconf_ready(self):
        if self.netconf_client is None or not self.netconf_client.connected:
            messagebox.showwarning("提示", "请先建立 NETCONF 连接")
            return False
        return True

    def _netconf_on_result(self, ok, result, err, title):
        if not ok:
            # NetconfError 带 rpc-error 时给出中文解释
            detail = str(err)
            describe = getattr(err, 'describe', None)
            if callable(describe):
                try:
                    detail = describe()
                except Exception:
                    detail = str(err)
            # 失败时把请求报文也打出来（成功路径已有），便于对照设备到底拒了什么
            req = getattr(self.netconf_client, 'last_request', None)
            if req:
                self._netconf_log("--- 请求报文 ---")
                self._netconf_log(req, color="#1F6FB2")
            self._netconf_log("[%s] 失败：%s" % (title, detail), color="#C2410C")
            self._netconf_log("完整收发报文已落盘 logs/netconf_wire.log（报错时把这个文件发出来即可精确定位）",
                              color="#6B7280")
            return
        req = getattr(self.netconf_client, 'last_request', None)
        if req:
            self._netconf_log("--- 请求报文 ---")
            self._netconf_log(req, color="#1F6FB2")
        self._netconf_log("--- 响应报文 (%s) ---" % title)
        self._netconf_log(result.get('raw', ''), color="#0A7A3F")
        if result.get('ok'):
            self._netconf_log("[%s] 执行成功 (ok)" % title, color="#0A7A3F")
        else:
            self._netconf_log("[%s] 执行完成（无 ok 元素）" % title)

    # ----- 查询 -----
    def _netconf_do_get(self):
        if not self._netconf_ready():
            return
        op = self.netconf_get_op_var.get()
        src = self.netconf_get_source_var.get()
        module = self.netconf_get_module_var.get().strip()
        table = self.netconf_get_table_var.get().strip()
        cols_raw = self.netconf_get_cols_var.get().strip()
        count_raw = self.netconf_get_count_var.get().strip()

        columns = [c.strip() for c in cols_raw.split(',') if c.strip()] or None
        count = None
        if count_raw:
            try:
                count = int(count_raw)
            except ValueError:
                messagebox.showerror("提示", "批量条数必须是数字")
                return
            if op not in ("get-bulk", "get-bulk-config"):
                messagebox.showwarning("提示",
                    "count 只对 get-bulk / get-bulk-config 有效，本次将忽略")
                count = None

        subtree = None
        if module:
            try:
                subtree = build_subtree(module, table=(table or None),
                                        columns=columns, count=count)
            except Exception as e:
                messagebox.showerror("提示", "过滤条件构造失败：%s" % e)
                return

        self._netconf_log(">> %s source=%s" % (op, src if op.endswith("config") or op.endswith("-config") else "-"))
        if not module:
            # 真机教训（2026-09-01 wire 日志）：无 filter 全量 get-config 发出后
            # 设备 45 秒+无任何回包（全量数据太大/生成太慢）
            self._netconf_log("未指定模块过滤=全量拉取，设备可能长时间不回包（wire 日志实证），"
                              "建议填模块名如 Ifmgr", color="#B45309")

        no_filter = not module

        def work():
            c = self.netconf_client
            if c is None:
                return None
            ch = getattr(c, 'channel', None)
            prev_to = None
            if no_filter and ch is not None and hasattr(ch, 'settimeout'):
                try:
                    prev_to = ch.gettimeout()
                    # 全量拉取：设备静默生成期间也可能超默认 recv 超时，放宽到 ≥90s
                    ch.settimeout(max(prev_to or 0, 90))
                except Exception:
                    prev_to = None
            try:
                if op == "get":
                    return c.get(subtree=subtree)
                if op == "get-bulk":
                    return c.get_bulk(subtree=subtree)
                if op == "get-bulk-config":
                    return c.get_bulk_config(source=src, subtree=subtree)
                return c.get_config(source=src, subtree=subtree)
            finally:
                if prev_to is not None:
                    try:
                        ch.settimeout(prev_to)
                    except Exception:
                        pass

        self._netconf_run(work, lambda ok, res, err: self._netconf_on_result(ok, res, err, op))

    def _netconf_do_sessions(self):
        if not self._netconf_ready():
            return
        self._netconf_log(">> get-sessions")

        def work():
            return self.netconf_client.get_sessions()

        self._netconf_run(work, lambda ok, res, err: self._netconf_on_result(ok, res, err, "get-sessions"))

    def _netconf_do_schema(self):
        """get-schema：从设备拉取模块的真实 YANG 模型，落盘 schemas/<模块>.yang。

        2026-09-01 真机教训：Ifmgr 下预置列名 Name 被设备拒绝，字段名不能靠
        猜——设备宣告 ietf-netconf-monitoring 能力时，YANG 就是权威答案。
        """
        if not self._netconf_ready():
            return
        module = self.netconf_get_module_var.get().strip()
        if not module:
            messagebox.showwarning("提示", "请先在「模块」框填模块名（如 Ifmgr），再拉取 Schema")
            return
        self._netconf_log(">> get-schema identifier=%s（返回该模块真实 YANG，叶子/表名以此为准）" % module)

        def work():
            return self.netconf_client.get_schema(module)

        def on_done(ok, result, err):
            title = "get-schema(%s)" % module
            if not ok:
                # 真机教训：模块名拼错/本机无此模块时设备回 invalid-value 'schema does not exist'
                # ——不是参数错，是模块不存在。给用户精准提示而不是单纯 RPC 失败。
                try:
                    if err is not None and NetconfClient.is_schema_not_exist_error(err):
                        self._netconf_log(
                            "[%s] 设备返回「requested schema does not exist」：本机没模块 %s。"
                            "请点「查看设备 schemas」列出本机所有可用模块名（H3C 模块名因型号/版本差异较大"
                            "，常见变体：Ifmgr / Interface0 / Ifmgr-config / h3c-ifmgr 等）。" %
                            (title, module),
                            color="#C2410C")
                        return
                except Exception:
                    pass
                self._netconf_on_result(False, result, err, title)
                return
            # 实际使用的 version（兜底 "1.0" 或设备 schemas 列表返回的值），记日志便于排错
            try:
                ver = (result or {}).get("schema_version")
                if ver:
                    self._netconf_log("[get-schema] 使用 version=%s（来自设备 schemas 列表或兜底）" % ver)
            except Exception:
                pass
            yang_text = ""
            try:
                import xml.etree.ElementTree as ET
                root = ET.fromstring(result.get("raw", ""))
                for el in root.iter():
                    t = el.tag
                    if t == "data" or t.endswith("}data"):
                        yang_text = el.text or ""
                        break
            except Exception:
                pass
            if yang_text.strip():
                try:
                    out_dir = os.path.join(self.tftp_root_dir, 'schemas')
                    if not os.path.isdir(out_dir):
                        os.makedirs(out_dir)
                    path = os.path.join(out_dir, "%s.yang" % module)
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(yang_text)
                    self._netconf_log("[%s] 已保存：%s（打开文件搜 leaf 名即得真实列名）" % (title, path),
                                      color="#0A7A3F")
                except Exception as e:
                    self._netconf_log("[%s] 保存失败：%s" % (title, e), color="#C2410C")
                preview = yang_text[:1200]
                self._netconf_log("--- YANG 预览（前 1200 字符，完整内容看文件） ---")
                self._netconf_log(preview + ("\n...（已截断）" if len(yang_text) > 1200 else ""))
            else:
                self._netconf_log("[%s] 设备未返回 YANG 数据（该模块可能无 Schema 或设备未实现"
                                  " ietf-netconf-monitoring）" % title, color="#C2410C")
                self._netconf_log(result.get("raw", ""), color="#6B7280")

        self._netconf_run(work, on_done)

    def _netconf_do_list_schemas(self):
        """列出本机 ietf-netconf-monitoring schemas 列表。

        真机教训（2026-09-01 172.16.201.22）：用户填 'Ifmgr' 拉 Schema，设备回
        'invalid-value: The requested schema does not exist'——本机压根没这模块。
        H3C 不同型号模块名五花八门，先看列表再填才是正确路径。
        同时自动刷新内部 version 缓存，后续 get-schema 不再发 schemas 列表 RPC。
        """
        if not self._netconf_ready():
            return
        self._netconf_log(">> list-schemas（列出本机所有可用 YANG 模块）")

        def work():
            return self.netconf_client.list_schemas()

        def on_done(ok, result, err):
            title = "list-schemas"
            if not ok:
                self._netconf_on_result(False, result, err, title)
                return
            schemas = result or []
            self._netconf_log("[%s] 共 %d 个模块：" % (title, len(schemas)), color="#0A7A3F")
            # 按 identifier 排序展示，前 60 个全打，多了只显示计数
            schemas_sorted = sorted(schemas, key=lambda x: x.get("identifier", ""))
            for row in schemas_sorted[:60]:
                self._netconf_log(
                    "  %s  (version=%s, format=%s, ns=%s)" % (
                        row.get("identifier", ""),
                        row.get("version", "-") or "-",
                        row.get("format", "-") or "-",
                        (row.get("namespace", "") or "-")[-60:],
                    ), color="#1F2937")
            if len(schemas_sorted) > 60:
                self._netconf_log("  ...还有 %d 个未显示（总数 %d）" %
                                  (len(schemas_sorted) - 60, len(schemas_sorted)),
                                  color="#8B9BB0")
            # 同时落盘全量供以后查找
            try:
                out_dir = os.path.join(self.tftp_root_dir, 'schemas')
                if not os.path.isdir(out_dir):
                    os.makedirs(out_dir)
                path = os.path.join(out_dir, "_available_schemas.txt")
                with open(path, "w", encoding="utf-8") as f:
                    f.write("# 设备 %s ietf-netconf-monitoring schemas 列表（%d 项，%s）\n" %
                            (self.netconf_client.host, len(schemas_sorted),
                             __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
                    for row in schemas_sorted:
                        f.write("%s\t%s\t%s\t%s\n" % (
                            row.get("identifier", ""), row.get("version", "-"),
                            row.get("format", "-"), row.get("namespace", "-")))
                self._netconf_log("[%s] 已落盘：%s（按 identifier 排序，全 %d 项）" %
                                  (title, path, len(schemas_sorted)), color="#0A7A3F")
            except Exception as e:
                self._netconf_log("[%s] 落盘失败：%s" % (title, e), color="#C2410C")

        self._netconf_run(work, on_done)

    def _netconf_do_selftest(self):
        """只读自测：确认当前连接下 RPC 真能收发（hello 成功不代表 RPC 通）。

        专治真机坑：命名空间模式选错 / 权限不足 / 设备不支持某操作，
        都会导致 hello 协商过、但 get/get-config 直接报错。这里实测两笔只读 RPC。
        """
        if not self._netconf_ready():
            return
        self._netconf_log(">> 自测连通性（只读探测，不改动设备配置）", color="#1F6FB2")

        def work():
            import time
            c = self.netconf_client
            t0 = time.time()
            c.get_sessions()
            dt_sessions = time.time() - t0
            # 用当前命名空间模式实测一笔 get-config，验证 _wrap_top（top / 模块专用）是否被正确识别
            t1 = time.time()
            res_cfg = c.get_config(subtree=build_subtree("Syslog"))
            dt_cfg = time.time() - t1
            return {
                "version": c.version,
                "ns_mode": "模块专用" if c.specific_namespace else "共用",
                "datastore": c.default_datastore(),
                "dt_sessions": dt_sessions,
                "dt_cfg": dt_cfg,
                "cfg_has_data": bool(res_cfg.get("has_data")),
            }

        def done(ok, res, err):
            if not ok:
                detail = str(err)
                desc = getattr(err, "describe", None)
                if callable(desc):
                    try:
                        detail = desc()
                    except Exception:
                        pass
                self._netconf_log("[自测] ❌ 失败：%s" % detail, color="#C2410C")
                return
            self._netconf_log("[自测] ✅ 连通正常（RPC 收发成功）", color="#0A7A3F")
            self._netconf_log("  帧格式 base:%s | 命名空间:%s | 默认数据仓:%s"
                              % (res["version"], res["ns_mode"], res["datastore"]), color="#0A7A3F")
            self._netconf_log("  get-sessions 延迟 %.2fs | get-config(Syslog) 延迟 %.2fs%s"
                              % (res["dt_sessions"], res["dt_cfg"],
                                 " | 返回数据:有" if res["cfg_has_data"] else " | 返回数据:空(可能无 Syslog 模块)"),
                              color="#0A7A3F")

        self._netconf_run(work, done)

    # ----- 修改 -----
    def _netconf_do_edit(self):
        if not self._netconf_ready():
            return
        target = self.netconf_edit_target_var.get()
        cfg = self.netconf_edit_xml.get("1.0", tk.END).strip()
        if not cfg:
            messagebox.showerror("提示", "请填写配置内容")
            return
        test_opt = self.netconf_edit_test_var.get()
        self._netconf_log(">> edit-config target=%s test-option=%s" % (target, test_opt))

        def work():
            return self.netconf_client.edit_config(
                target=target, config_xml=cfg,
                default_operation=self.netconf_edit_op_var.get(),
                error_option=self.netconf_edit_err_var.get(),
                test_option=test_opt,
            )

        self._netconf_run(work, lambda ok, res, err: self._netconf_on_result(ok, res, err, "edit-config"))

    # ----- CLI 命令行 -----
    def _netconf_cli_clear(self):
        """清空命令行输入区"""
        self.netconf_cli_text.delete("1.0", tk.END)

    def _netconf_cli_reset(self):
        """恢复默认示例命令（display vlan / display interface brief）"""
        self.netconf_cli_text.delete("1.0", tk.END)
        self.netconf_cli_text.insert(tk.END, "display vlan\ndisplay interface brief")

    def _netconf_do_cli(self):
        if not self._netconf_ready():
            return
        mode = self.netconf_cli_mode_var.get()
        cmds = self.netconf_cli_text.get("1.0", tk.END).strip()
        if not cmds:
            messagebox.showerror("提示", "请输入要下发的命令行")
            return
        channel = self.netconf_cli_channel_var.get().strip() or None
        errb = self.netconf_cli_err_var.get().strip() or None
        self._netconf_log(">> CLI mode=%s%s" % (mode, (" channel=%s" % channel) if channel else ""))

        def work():
            return self.netconf_client.cli(cmds, mode=mode,
                                           exec_use_channel=channel,
                                           error_when_rollback=errb)

        def done(ok, res, err):
            if ok and res:
                text = res.get('text') or ''
                if text:
                    self._netconf_log("--- 命令输出 ---")
                    self._netconf_log(text, color="#0A7A3F")
            self._netconf_on_result(ok, res, err, "CLI/%s" % mode)

        self._netconf_run(work, done)

    # ----- 配置文件 / 回滚 -----
    def _netconf_do_save(self):
        if not self._netconf_ready():
            return
        fn = self.netconf_file_save_var.get().strip() or None
        ow = bool(self.netconf_save_ow_var.get())
        self._netconf_log(">> save file=%s OverWrite=%s" % (fn or "(缺省主用)", ow))

        def work():
            return self.netconf_client.save(file=fn, overwrite=ow)

        self._netconf_run(work, lambda ok, res, err: self._netconf_on_result(ok, res, err, "save"))

    def _netconf_do_load(self):
        if not self._netconf_ready():
            return
        fn = self.netconf_file_load_var.get().strip()
        if not fn:
            messagebox.showerror("提示", "请填写要加载的配置文件名（如 a1.cfg）")
            return
        self._netconf_log(">> load file=%s" % fn)

        def work():
            return self.netconf_client.load(fn)

        self._netconf_run(work, lambda ok, res, err: self._netconf_on_result(ok, res, err, "load"))

    def _netconf_do_rollback_file(self):
        if not self._netconf_ready():
            return
        fn = self.netconf_file_rb_var.get().strip()
        if not fn:
            messagebox.showerror("提示", "请填写要回滚到的配置文件名（如 1A.cfg）")
            return
        if not messagebox.askyesno("确认", "将把当前运行配置回滚到 %s，确定继续？" % fn):
            return
        self._netconf_log(">> rollback file=%s" % fn, color="#C2410C")

        def work():
            return self.netconf_client.rollback(file=fn)

        self._netconf_run(work, lambda ok, res, err: self._netconf_on_result(ok, res, err, "rollback"))

    def _netconf_do_savepoint(self, act):
        if not self._netconf_ready():
            return
        label = self.netconf_sp_label_var.get().strip() or None
        timeout_raw = self.netconf_sp_timeout_var.get().strip()
        self._netconf_log(">> save-point/%s" % act)

        def work():
            c = self.netconf_client
            if act == 'begin':
                to = None
                if timeout_raw:
                    try:
                        to = int(timeout_raw)
                    except ValueError:
                        raise NetconfError("回滚空闲超时必须是数字，实际为 %r" % timeout_raw)
                return c.save_point_begin(confirm_timeout=to)
            if act == 'commit':
                return c.save_point_commit(label=label)
            if act == 'rollback':
                return c.rollback(commit_label=label)
            return c.save_point_end()

        self._netconf_run(work, lambda ok, res, err: self._netconf_on_result(ok, res, err, "save-point/%s" % act))

    # ----- 事务 candidate -----
    def _netconf_do_lock(self):
        if not self._netconf_ready():
            return
        self._netconf_log(">> lock")

        def work():
            return self.netconf_client.lock()

        self._netconf_run(work, lambda ok, res, err: self._netconf_on_result(ok, res, err, "lock"))

    def _netconf_do_unlock(self):
        if not self._netconf_ready():
            return
        self._netconf_log(">> unlock")

        def work():
            return self.netconf_client.unlock()

        self._netconf_run(work, lambda ok, res, err: self._netconf_on_result(ok, res, err, "unlock"))

    def _netconf_do_copy(self):
        if not self._netconf_ready():
            return
        self._netconf_log(">> copy-config running -> candidate")

        def work():
            return self.netconf_client.copy_config("candidate", "running")

        self._netconf_run(work, lambda ok, res, err: self._netconf_on_result(ok, res, err, "copy-config"))

    def _netconf_do_commit(self):
        if not self._netconf_ready():
            return
        self._netconf_log(">> commit")

        def work():
            return self.netconf_client.commit()

        self._netconf_run(work, lambda ok, res, err: self._netconf_on_result(ok, res, err, "commit"))

    def _netconf_do_discard(self):
        if not self._netconf_ready():
            return
        self._netconf_log(">> discard-changes")

        def work():
            return self.netconf_client.discard_changes()

        self._netconf_run(work, lambda ok, res, err: self._netconf_on_result(ok, res, err, "discard-changes"))

    def _netconf_do_cancel_commit(self):
        if not self._netconf_ready():
            return
        self._netconf_log(">> cancel-commit")

        def work():
            return self.netconf_client.cancel_commit()

        self._netconf_run(work, lambda ok, res, err: self._netconf_on_result(ok, res, err, "cancel-commit"))

    def _netconf_do_delete_config(self):
        if not self._netconf_ready():
            return
        if not messagebox.askyesno("确认", "将删除候选配置数据库，确定继续？"):
            return
        self._netconf_log(">> delete-config candidate", color="#C2410C")

        def work():
            return self.netconf_client.delete_config("candidate")

        self._netconf_run(work, lambda ok, res, err: self._netconf_on_result(ok, res, err, "delete-config"))

    # ----- 原始 RPC -----
    def _netconf_do_raw(self):
        if not self._netconf_ready():
            return
        inner = self.netconf_raw_xml.get("1.0", tk.END).strip()
        if not inner:
            messagebox.showerror("提示", "请输入 RPC 内部 XML")
            return
        self._netconf_log(">> raw rpc")

        def work():
            return self.netconf_client.raw_rpc(inner)

        self._netconf_run(work, lambda ok, res, err: self._netconf_on_result(ok, res, err, "raw-rpc"))

    # ----- 设备侧开启配置 -----
    def _netconf_gen_device_config(self):
        """生成设备侧开启 NETCONF over SSH 的配置（文档 1.5.4 / 1.5.2）"""
        port = (self.netconf_port_var.get().strip() or "830") if hasattr(self, 'netconf_port_var') else "830"
        user = (self.netconf_user_var.get().strip() or "netconf") if hasattr(self, 'netconf_user_var') else "netconf"
        lines = [
            "# ===== 设备侧开启 NETCONF over SSH（H3C Comware V7）=====",
            "system-view",
            "# 1) 开启 NETCONF over SSH（缺省关闭）",
            "netconf ssh server enable",
        ]
        if port != "830":
            lines.append("netconf ssh server port %s" % port)
        lines += [
            "# 2) 创建 NETCONF 用户（已存在可跳过；角色必须是 network-admin，否则报 access-denied）",
            "local-user %s class manage" % user,
            " password simple <在此填写密码>",
            " service-type ssh",
            " authorization-attribute user-role network-admin",
            "quit",
            "# 3) 可选：开启 NETCONF 日志，便于排障（缺省不输出）",
            "netconf log source agent protocol-operation all",
            "# 4) 可选：把 NETCONF 操作翻译成命令行记入日志",
            "netconf log xml2cli enable",
            "quit",
            "save",
            "",
            "# 验证：",
            "display netconf service",
            "display netconf session",
        ]
        text = "\n".join(lines)
        self._netconf_log("--- 设备侧开启配置（已尝试复制到剪贴板）---")
        self._netconf_log(text, color="#1F6FB2")
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            messagebox.showinfo("已生成",
                                "设备侧开启配置已输出到日志区，并已复制到剪贴板。\n"
                                "密码需自行替换后再下发到设备。")
        except Exception:
            messagebox.showinfo("已生成", "设备侧开启配置已输出到日志区（复制到剪贴板失败，请手动选中复制）。")

    def create_widgets(self):
        """创建界面组件：左侧深色导航 + 右侧浅色内容区（替代原生 Notebook 标签页）"""
        self._apply_style()
        try:
            self.root.configure(bg=COLORS['app_bg'])
        except Exception:
            pass

        # 导航状态容器（行 + 内框 + 按钮 + 图标都登记，激活态整行同步换虎橙）
        self._nav_frames = {}
        self._nav_buttons = {}
        self._nav_titles = {}
        self._nav_rows = {}
        self._nav_contents = {}     # 激活行内"图+文"内容区（替代旧的 _nav_inners）
        self._nav_indicators = {}   # 4px 左缘刻度条（激活态显形、未激活态与侧边栏同色）
        self._nav_icons = {}
        self._current_nav = None

        # 左侧导航 + 右侧内容区（替代原生 Notebook 标签页）
        self._build_main_layout(self.root)

        # 创建菜单
        self.create_menu()

    # ------------------------------------------------------------------ 主布局：左侧导航 + 右侧内容区
    def _build_main_layout(self, parent):
        """用「深色左侧导航 + 浅色内容区」替代原生 ttk.Notebook 标签页。"""
        c = COLORS
        outer = tk.Frame(parent, bg=c['app_bg'])
        outer.pack(fill=tk.BOTH, expand=True)

        # 左侧导航栏
        self._build_sidebar(outer)

        # 右侧：内容标题条 + 内容区
        right = tk.Frame(outer, bg=c['app_bg'])
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self._content_title_var = tk.StringVar(value="工作台")
        title_bar = tk.Frame(right, bg=c['panel'], highlightbackground=c['border'], highlightthickness=1)
        title_bar.pack(fill=tk.X)
        tk.Label(title_bar, textvariable=self._content_title_var, bg=c['panel'], fg=c['text'],
                 font=('Segoe UI', 16, 'bold')).pack(side=tk.LEFT, anchor='w', padx=22, pady=12)
        # B 档：全局服务状态胶囊（refresh_device_statuses 3 秒节拍同步，任何页面可见）
        self._nav_tftp_status_var = tk.StringVar(value="TFTP 未启动")
        self._nav_dhcp_status_var = tk.StringVar(value="DHCP 未启动")
        self._nav_tftp_pill = StatusPill(title_bar, textvariable=self._nav_tftp_status_var,
                                         pill_bg=c['panel'])
        self._nav_tftp_pill.pack(side=tk.RIGHT, padx=(0, 16), pady=10)
        self._nav_dhcp_pill = StatusPill(title_bar, textvariable=self._nav_dhcp_status_var,
                                         pill_bg=c['panel'])
        self._nav_dhcp_pill.pack(side=tk.RIGHT, padx=(0, 8), pady=10)

        self.content_area = tk.Frame(right, bg=c['app_bg'])
        self.content_area.pack(fill=tk.BOTH, expand=True, padx=18, pady=14)
        self.content_area.grid_rowconfigure(0, weight=1)
        self.content_area.grid_columnconfigure(0, weight=1)

        # 各业务页面（每个 create_*_tab 在各自 page frame 内构建）
        self._build_dashboard_page()                                 # 工作台（默认落地页）
        self.create_services_tab(self._new_page('services'))        # DHCP
        self.create_tftp_tab(self._new_page('tftp'))                # TFTP
        self.create_model_tab(self._new_page('model'))              # 型号
        self.create_device_tab(self._new_page('device'))            # 设备
        self.create_monitor_tab(self._new_page('monitor'))          # 监控
        self.create_connection_history_tab(self._new_page('history'))  # 连接记录
        self.create_netconf_tab(self._new_page('netconf'))          # NETCONF
        self.create_script_tab(self._new_page('script'))            # 脚本生成
        self.create_recall_tab(self._new_page('recall'))            # 配置回采

        # 默认落地页：工作台
        self._show_nav('dashboard')
    
        # ------------------------------------------------------------------ 左侧导航 + 工作台
    def _ensure_scroll_styles(self):
        """自定义滚动条样式（方案A 卡片化）：

        - NavScroll：侧边栏深色细滚动条（8px，轨道与底色同色隐身，拇指 #475569）
        - CardScroll：内容区浅色细滚动条（10px，轨道 #F1F5F9，拇指 #CBD5E1，
          hover #94A3B8，按压/激活 #E8832A 呼应虎橙主题）
        幂等：ttk.Style 同名样式重复配置无害。
        """
        try:
            st = ttk.Style()
            st.layout('NavScroll.Vertical.TScrollbar',
                      [('Vertical.Scrollbar.trough',
                        {'children': [('Vertical.Scrollbar.thumb', {'expand': '1', 'sticky': 'nswe'})],
                         'sticky': 'ns'})])
            st.configure('NavScroll.Vertical.TScrollbar',
                         background='#475569', troughcolor='#222B36',
                         arrowcolor='#222B36', bordercolor='#222B36',
                         lightcolor='#475569', darkcolor='#475569', width=8)
            st.map('NavScroll.Vertical.TScrollbar',
                   background=[('pressed', '#94A3B8'), ('active', '#64748B')])
            st.layout('CardScroll.Vertical.TScrollbar',
                      [('Vertical.Scrollbar.trough',
                        {'children': [('Vertical.Scrollbar.thumb', {'expand': '1', 'sticky': 'nswe'})],
                         'sticky': 'ns'})])
            st.configure('CardScroll.Vertical.TScrollbar',
                         background='#CBD5E1', troughcolor='#F1F5F9',
                         arrowcolor='#F1F5F9', bordercolor='#F1F5F9',
                         lightcolor='#CBD5E1', darkcolor='#CBD5E1', width=10)
            st.map('CardScroll.Vertical.TScrollbar',
                   background=[('pressed', '#E8832A'), ('active', '#94A3B8')])
        except Exception:
            pass

    def _pick_icon_font(self):
        """探测系统图标字体：Win11 'Segoe Fluent Icons' / Win10 'Segoe MDL2 Assets'。
        返回字体族名，缺失返回 None（调用方回退 ICONS_GEO 几何符号）。"""
        try:
            import tkinter.font as tkfont
            fams = set(tkfont.families())
            for name in ('Segoe Fluent Icons', 'Segoe MDL2 Assets'):
                if name in fams:
                    return name
        except Exception:
            pass
        return None

    def _build_sidebar(self, parent):
        """左侧深色导航栏：品牌 + 分组导航项（替代顶部页签）"""
        c = COLORS
        self._ensure_scroll_styles()
        # unslop pass 3：系统图标字体探测（Win11 Fluent / Win10 MDL2），失败回退几何符号
        self._icon_font_family = self._pick_icon_font()
        sb = tk.Frame(parent, bg=c['header_bg'], width=212)
        sb.pack(side=tk.LEFT, fill=tk.Y)
        sb.pack_propagate(False)

        # 品牌区
        brand = tk.Frame(sb, bg=c['header_bg'])
        brand.pack(fill=tk.X, pady=(22, 16), padx=20)
        try:
            img = tk.PhotoImage(file=self._tiger_icon_path())
            img = img.subsample(max(1, int(img.width() / 30)))
            self._tiger_sidebar_img = img
            tk.Label(brand, image=img, bg=c['header_bg']).pack(side=tk.LEFT, padx=(0, 10))
        except Exception:
            self._tiger_sidebar_img = None
        tk.Label(brand, text="ZTP", bg=c['header_bg'], fg=c['accent'],
                 font=('Segoe UI', 20, 'bold')).pack(side=tk.LEFT)

        # 分组导航
        # 每项 = (key, 文字, 图标)。图标值 = ICONS_MDL2 码点（系统图标字体），
        # 字体探测失败时 _build_sidebar 自动回退 ICONS_GEO 几何符号，不再用 emoji。
        groups = [
            ('概览',     [('dashboard', '工作台',  ICONS_MDL2['dashboard'])]),
            ('部署服务', [('tftp', 'TFTP',  ICONS_MDL2['tftp']), ('services', 'DHCP', ICONS_MDL2['services']), ('monitor', '下发监控', ICONS_MDL2['monitor'])]),
            ('设备资产', [('model', '型号',  ICONS_MDL2['model']), ('device', '设备', ICONS_MDL2['device'])]),
            ('工具',     [('script', '脚本生成', ICONS_MDL2['script']), ('netconf', 'NETCONF', ICONS_MDL2['netconf']), ('history', '连接记录', ICONS_MDL2['history']), ('recall', '配置回采', ICONS_MDL2['recall'])]),
        ]
        # 导航区放入 Canvas + 纵向滚动条：窗口矮 / 导航项多时可滚动，不再被截断
        nav_wrap = tk.Frame(sb, bg=c['header_bg'])
        nav_wrap.pack(fill=tk.BOTH, expand=True, pady=(4, 0))
        nav_canvas = tk.Canvas(nav_wrap, bg=c['header_bg'], highlightthickness=0)
        nav_vsb = ttk.Scrollbar(nav_wrap, orient='vertical', style='NavScroll.Vertical.TScrollbar',
                                command=nav_canvas.yview)
        nav_canvas.configure(yscrollcommand=nav_vsb.set)
        nav_vsb.pack(side=tk.RIGHT, fill=tk.Y)
        nav_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        nav = tk.Frame(nav_canvas, bg=c['header_bg'])
        _nav_win = nav_canvas.create_window((0, 0), window=nav, anchor='nw')

        def _on_nav_cfg(_e):
            nav_canvas.configure(scrollregion=nav_canvas.bbox('all'))

        nav.bind('<Configure>', _on_nav_cfg)
        nav_canvas.bind('<Configure>', lambda e: nav_canvas.itemconfig(_nav_win, width=e.width))

        def _on_nav_wheel(e):
            try:
                delta = int(getattr(e, 'delta', 0))
                if delta == 0:
                    delta = -120 if e.num == 5 else 120
                nav_canvas.yview_scroll(-1 * (delta // 120), 'units')
            except Exception:
                pass

        nav_canvas.bind('<Enter>', lambda _e: nav_canvas.bind_all('<MouseWheel>', _on_nav_wheel))
        nav_canvas.bind('<Leave>', lambda _e: nav_canvas.unbind_all('<MouseWheel>'))
        for g_label, items in groups:
            # 分组标题：上方一根 16px 短色条（accent 橙色）作视觉锚点
            # 颜色用 #94A3B8 比 #64748B 更亮，10 号粗体
            grp = tk.Frame(nav, bg=c['header_bg'])
            grp.pack(fill=tk.X, pady=(24, 0))
            bar = tk.Frame(grp, bg=c['accent'], width=16, height=2)
            bar.pack(anchor='w', padx=16, pady=(0, 8))
            tk.Label(grp, text=g_label, bg=c['header_bg'], fg='#94A3B8',
                     font=('Segoe UI', 10, 'bold')).pack(anchor='w', padx=16, pady=(0, 8))
            for key, label, icon in items:
                # D 档：edge-to-edge 高亮条，整行与侧边栏一体
                # ------------------------------------------------------------
                # 改前（B 档）：row 加 padx=8，整块看起来像"漂在侧边栏上的橙色小卡片"
                # 改后（D 档）：row 去掉 padx，横贯整个侧边栏宽度；左缘 4px 白色刻度
                # 作为"你在这儿"的指示，未激活时与侧边栏同色隐身。
                # 整条激活态是一条贯穿侧边栏的高亮带，与侧边栏视觉上融为一体。
                # ------------------------------------------------------------
                # 卡片化（方案A）：行上下留 6px 间距，行本身整块作卡片；
                # 激活态 = 虎橙实底 + 白字 + 4px 白色左缘刻度，与侧边栏一体。
                # 悬停态 = 底色提亮一档（NAV_HOVER_BG），预演点击效果。
                row = tk.Frame(nav, bg=c['header_bg'])
                row.pack(fill=tk.X, padx=0, pady=3)

                # 4px 左缘刻度（激活态白色 / 未激活态与底色同）
                ind = tk.Frame(row, bg=c['header_bg'], width=4)
                ind.pack(side=tk.LEFT, fill=tk.Y)
                self._nav_indicators[key] = ind

                # 内容区：图标 + 文字（紧凑排版，不再有"卡内图标 + 卡内文字"的漂浮感）
                content = tk.Frame(row, bg=c['header_bg'])
                content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 12))

                if getattr(self, '_icon_font_family', None):
                    icon_text, icon_ft = icon, (self._icon_font_family, 12)
                else:
                    icon_text, icon_ft = ICONS_GEO.get(key, '\u25C8'), ('Segoe UI', 11)
                ic = tk.Label(content, text=icon_text, bg=c['header_bg'], fg=NAV_FG_IDLE,
                              font=icon_ft, anchor='w')
                ic.pack(side=tk.LEFT, padx=(0, 10))
                self._nav_icons[key] = ic

                btn = tk.Button(content, text=label, bg=c['header_bg'], fg=NAV_FG_IDLE,
                                font=NAV_FONT_IDLE, bd=0, highlightthickness=0,
                                relief=tk.FLAT, overrelief=tk.FLAT,
                                anchor='w', padx=0, pady=10,
                                activebackground=NAV_BG_ACTIVE, activeforeground=NAV_FG_ACTIVE,
                                cursor='hand2', command=lambda k=key: self._show_nav(k))
                btn.pack(side=tk.LEFT, fill=tk.X, expand=True)
                # hover 微反馈（未激活项整行底色提亮一档）
                btn.bind('<Enter>', lambda e, k=key: self._nav_hover(k, True))
                btn.bind('<Leave>', lambda e, k=key: self._nav_hover(k, False))
                self._nav_rows[key] = row
                self._nav_contents[key] = content
                self._nav_buttons[key] = btn
                self._nav_titles[key] = label   # 标题条存干净文字，不带图标

        # 底部版本信息（版本号 + 「检查更新」都可点：打开检查更新）
        ver_row = tk.Frame(sb, bg=c['header_bg'])
        ver_row.pack(side=tk.BOTTOM, fill=tk.X, pady=12)
        ver_lbl = tk.Label(ver_row, text="v%s · 小范" % APP_VERSION, bg=c['header_bg'],
                           fg='#475569', font=('Segoe UI', 9), cursor='hand2')
        ver_lbl.pack(side=tk.LEFT, padx=(18, 0))
        upd_lbl = tk.Label(ver_row, text="检查更新", bg=c['header_bg'], fg='#64748B',
                           font=('Segoe UI', 9), cursor='hand2')
        upd_lbl.pack(side=tk.RIGHT, padx=(0, 18))
        self._update_link = upd_lbl
        self._update_link_text = "检查更新"
        for _w in (ver_lbl, upd_lbl):
            _w.bind('<Button-1>', lambda _e: self._check_update(manual=True))
        upd_lbl.bind('<Enter>', lambda _e: upd_lbl.configure(fg='#FFFFFF'))
        upd_lbl.bind('<Leave>', lambda _e: upd_lbl.configure(fg='#64748B'))

    def _new_page(self, key):
        """创建一个内容页 frame 并注册到导航容器（grid 叠放，靠 _show_nav 切换显隐）。"""
        frame = ttk.Frame(self.content_area)
        self._register_nav_frame(key, frame)
        return frame

    def _register_nav_frame(self, key, frame):
        frame.grid(row=0, column=0, sticky='nsew')
        self._nav_frames[key] = frame

    def _show_nav(self, key):
        for k, f in self._nav_frames.items():
            if k == key:
                f.grid(row=0, column=0, sticky='nsew')
            else:
                f.grid_remove()
        # 激活态：D 档 edge-to-edge 高亮条
        # row / content / icon / button 底色 = 虎橙，左缘 4px 刻度显形为白色
        # 整条与侧边栏融为一体，不再有"橙色小卡片漂浮"感
        self._current_nav = key
        for k in self._nav_buttons.keys():
            b = self._nav_buttons[k]
            ic = self._nav_icons.get(k)
            row = self._nav_rows.get(k)
            content = self._nav_contents.get(k)
            ind = self._nav_indicators.get(k)
            if k == key:
                bg = NAV_BG_ACTIVE
                fg = NAV_FG_ACTIVE
                font = NAV_FONT_ACT
                ind_bg = '#FFFFFF'      # 白色刻度：醒目的"你在这儿"
            else:
                bg = NAV_BG_IDLE
                fg = NAV_FG_IDLE
                font = NAV_FONT_IDLE
                ind_bg = NAV_BG_IDLE    # 与侧边栏同色，隐身
            try:
                if row is not None:
                    row.configure(bg=bg)
                if content is not None:
                    content.configure(bg=bg)
                if ind is not None:
                    ind.configure(bg=ind_bg)
                b.configure(bg=bg, fg=fg, font=font)
                if ic is not None:
                    ic.configure(bg=bg, fg=fg)
            except Exception:
                pass
        try:
            self._content_title_var.set(self._nav_titles.get(key, key))
        except Exception:
            pass
        if key == 'dashboard':
            try:
                self._refresh_dashboard()
            except Exception:
                pass

    def _nav_hover(self, key, entering):
        """未激活导航项的 hover 微反馈：整行（row + content + 按钮 + 图标）底色提亮一档。

        激活项直接跳过（它已经是虎橙实心，不该再变）。所有节点都要同步换底色，
        否则图标或内框周围会留下突兀的深色方块。
        """
        if getattr(self, '_current_nav', None) == key:
            return
        bg = NAV_HOVER_BG if entering else NAV_BG_IDLE
        row = getattr(self, '_nav_rows', {}).get(key)
        content = getattr(self, '_nav_contents', {}).get(key)
        b = getattr(self, '_nav_buttons', {}).get(key)
        ic = getattr(self, '_nav_icons', {}).get(key)
        try:
            if row is not None:
                row.configure(bg=bg)
            if content is not None:
                content.configure(bg=bg)
            if b is not None:
                b.configure(bg=bg)
            if ic is not None:
                ic.configure(bg=bg)
        except Exception:
            pass

    def _build_dashboard_page(self):
        """工作台主页：顶部摘要 + 指标卡片 + 仪表盘 + 最近下载"""
        c = COLORS
        page = tk.Frame(self.content_area, bg=c['app_bg'])
        self._register_nav_frame('dashboard', page)

        # 顶部摘要栏
        top = tk.Frame(page, bg=c['panel'], highlightbackground=c['border'], highlightthickness=1)
        top.pack(fill=tk.X, pady=(0, 14))
        inner = tk.Frame(top, bg=c['panel'])
        inner.pack(fill=tk.X, padx=22, pady=16)
        tk.Label(inner, text="部署概览", bg=c['panel'], fg=c['text'],
                 font=('Segoe UI', 16, 'bold')).pack(anchor='w')
        self._dash_status_var = tk.StringVar(value="当前 0 台设备在线 · 服务未启动")
        tk.Label(inner, textvariable=self._dash_status_var, bg=c['panel'], fg=c['muted'],
                 font=('Segoe UI', 11)).pack(anchor='w', pady=(4, 0))
        ttk.Button(inner, text="刷新", command=self._refresh_dashboard).pack(side=tk.RIGHT, anchor='e')

        # 指标卡片区（4 张可点击：分别跳转到 设备/TFTP/版本目录/配置目录）
        cards = tk.Frame(page, bg=c['app_bg'])
        cards.pack(fill=tk.X, pady=(0, 14))
        self._dash_cards = {}
        for key, label in [('devices', '设备总数'), ('downloads', '今日下载'),
                           ('versions', '版本文件'), ('configs', '配置文件')]:
            self._dash_cards[key] = self._make_metric_card(cards, label, click_key=key)

        # C 档：一键部署预检（A 方案排错表代码化，只读检测）
        self._build_preflight_panel(page)

        # 下半区：仪表盘 + 最近下载
        lower = tk.Frame(page, bg=c['app_bg'])
        lower.pack(fill=tk.BOTH, expand=True)
        gauge_card = tk.Frame(lower, bg=c['panel'], highlightbackground=c['border'], highlightthickness=1)
        gauge_card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 7))
        self._make_gauge(gauge_card)
        list_card = tk.Frame(lower, bg=c['panel'], highlightbackground=c['border'], highlightthickness=1)
        list_card.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(7, 0))
        tk.Label(list_card, text="最近下载", bg=c['panel'], fg=c['text'],
                 font=('Segoe UI', 12, 'bold')).pack(anchor='w', padx=18, pady=(14, 6))
        self._dash_recent = tk.Frame(list_card, bg=c['panel'])
        self._dash_recent.pack(fill=tk.BOTH, expand=True, padx=18, pady=(0, 14))

    def _make_metric_card(self, parent, label, click_key=None):
        """工作台指标卡片。click_key 非空时整张卡片可点击：cursor 变手型、悬停边框变橙、点击跳转。"""
        c = COLORS
        clickable = click_key is not None
        cursor = 'hand2' if clickable else ''
        card = tk.Frame(parent, bg=c['panel'], highlightbackground=c['border'],
                        highlightthickness=1, cursor=cursor)
        card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=6)
        lbl = tk.Label(card, text=label, bg=c['panel'], fg=c['muted'],
                       font=('Segoe UI', 11), cursor=cursor)
        lbl.pack(anchor='w', padx=16, pady=(14, 0))
        val_lbl = tk.Label(card, text="0", bg=c['panel'], fg=c['text'],
                           font=('Segoe UI', 28, 'bold'), cursor=cursor)
        val_lbl.pack(anchor='w', padx=16, pady=(4, 14))

        if clickable:
            def _on_enter(_e=None, cv=card):
                try:
                    cv.configure(highlightbackground=c['accent'])
                except Exception:
                    pass
            def _on_leave(_e=None, cv=card):
                try:
                    cv.configure(highlightbackground=c['border'])
                except Exception:
                    pass
            def _on_click(_e=None, k=click_key):
                self._on_dash_card_click(k)
            for w in (card, lbl, val_lbl):
                w.bind('<Enter>', _on_enter)
                w.bind('<Leave>', _on_leave)
                w.bind('<Button-1>', _on_click)

        return {'frame': card, 'value': val_lbl, 'click_key': click_key}

    def _on_dash_card_click(self, key):
        """工作台指标卡片点击跳转：
        - 设备总数 → 设备管理页
        - 今日下载 → TFTP 服务页（查看下载记录）
        - 版本文件 → 打开 version 目录
        - 配置文件 → 打开 TFTP 根目录下 configuration/ 子目录（设备实际下载目录）
        """
        try:
            if key == 'devices':
                self._show_nav('device')
            elif key == 'downloads':
                self._show_nav('tftp')
            elif key == 'versions':
                target = self.version_dir
                if not os.path.isdir(target):
                    os.makedirs(target, exist_ok=True)
                os.startfile(os.path.normpath(target))
            elif key == 'configs':
                # 「配置文件」= 设备通过 TFTP 实际下载到的位置，固定取 tftp_root/configuration/
                # 不要用 self.config_dir（那是 GUI 本地配置文件目录，中文名，与 TFTP 子目录不是一回事）
                target = os.path.join(self.tftp_root_dir, ZTP_TFTP_CONFIG_SUBDIR)
                if not os.path.isdir(target):
                    os.makedirs(target, exist_ok=True)
                os.startfile(os.path.normpath(target))
        except Exception as e:
            self.log_message("工作台卡片跳转失败({}): {}".format(key, e))

    def _make_gauge(self, parent):
        c = COLORS
        tk.Label(parent, text="TFTP 健康度", bg=c['panel'], fg=c['text'],
                 font=('Segoe UI', 12, 'bold')).pack(anchor='w', padx=18, pady=(14, 0))
        self._gauge_canvas = tk.Canvas(parent, width=200, height=170, bg=c['panel'],
                                       bd=0, highlightthickness=0)
        self._gauge_canvas.pack(pady=8)
        self._gauge_text = tk.Label(parent, text="", bg=c['panel'], fg=c['muted'],
                                    font=('Segoe UI', 10))
        self._gauge_text.pack(pady=(0, 12))
        self._draw_gauge(0, has_sample=False)

    def _draw_gauge(self, pct, has_sample=True):
        """画仪表盘。无样本时 has_sample=False，画灰圈 + "—"。"""
        c = COLORS
        canvas = self._gauge_canvas
        canvas.delete('all')
        cx, cy, r = 100, 85, 60
        canvas.create_arc(cx-r, cy-r, cx+r, cy+r, start=135, extent=270,
                          style='arc', outline=c['border'], width=12)
        if has_sample:
            sweep = 270 * max(0, min(100, pct)) / 100.0
            canvas.create_arc(cx-r, cy-r, cx+r, cy+r, start=135, extent=sweep,
                              style='arc', outline=c['accent'], width=12)
            canvas.create_text(cx, cy-4, text="{}%".format(int(pct)),
                               fill=c['accent'], font=('Segoe UI', 20, 'bold'))
        else:
            canvas.create_text(cx, cy-4, text="—",
                               fill=c['muted'], font=('Segoe UI', 22, 'bold'))
        canvas.create_text(cx, cy+22, text="健康度",
                           fill=c['muted'], font=('Segoe UI', 10))

    def _refresh_dashboard(self):
        c = COLORS
        try:
            dev_count = len(self.devices)
        except Exception:
            dev_count = 0
        try:
            versions = 0
            if os.path.isdir(self.version_dir):
                for f in os.listdir(self.version_dir):
                    fp = os.path.join(self.version_dir, f)
                    if os.path.isfile(fp) and f.lower().endswith(('.ipe', '.bin', '.pat')):
                        versions += 1
        except Exception:
            versions = 0
        # 「配置文件」= 设备待拉取的配置（与点击跳转目录保持一致：tftp_root/configuration/）
        # 排除 end_<SN>.cfg（已下发留存），只数待下发 .cfg/.txt
        try:
            configs = 0
            configs_dir = os.path.join(self.tftp_root_dir, ZTP_TFTP_CONFIG_SUBDIR)
            if os.path.isdir(configs_dir):
                for f in os.listdir(configs_dir):
                    fp = os.path.join(configs_dir, f)
                    if not os.path.isfile(fp):
                        continue
                    low = f.lower()
                    if not (low.endswith('.cfg') or low.endswith('.txt')):
                        continue
                    if f.lower().startswith('end_'):
                        continue
                    configs += 1
        except Exception:
            configs = 0
        downloads = self._count_today_transfers()
        self._dash_cards['devices']['value'].configure(text=str(dev_count))
        self._dash_cards['downloads']['value'].configure(text=str(downloads))
        self._dash_cards['versions']['value'].configure(text=str(versions))
        self._dash_cards['configs']['value'].configure(text=str(configs))

        status = "当前 {} 台设备在线".format(dev_count)
        if self.dhcp_running and self.tftp_running:
            status += " · DHCP/TFTP 运行中"
        elif self.dhcp_running:
            status += " · DHCP 运行中"
        elif self.tftp_running:
            status += " · TFTP 运行中"
        else:
            status += " · 服务未启动"
        self._dash_status_var.set(status)

        # 健康度：基于「最近 N 条请求真实日志」的成功率，杜绝编造
        sample_size = 100
        health_pct = self._calc_recent_health(limit=sample_size)
        if health_pct is None:
            self._draw_gauge(0, has_sample=False)
            self._gauge_text.configure(text="尚无传输记录，统计待请求积累")
        else:
            self._draw_gauge(health_pct, has_sample=True)
            self._gauge_text.configure(text="最近 {} 次请求成功率".format(sample_size))
        self._render_recent_downloads()

    # ================= C 档：一键部署预检（A 方案排错表代码化） =================
    PREFLIGHT_BOOTFILE = 'scripts/ztp_script.py'

    def _build_preflight_panel(self, parent):
        """部署预检卡片：固定 7 行（状态点 + 一行结论），只读检测，不改变任何状态。"""
        c = COLORS
        card = tk.Frame(parent, bg=c['panel'], highlightbackground=c['border'],
                        highlightthickness=1)
        card.pack(fill=tk.X, pady=(0, 14))
        head = tk.Frame(card, bg=c['panel'])
        head.pack(fill=tk.X, padx=18, pady=(12, 6))
        tk.Label(head, text="部署预检", bg=c['panel'], fg=c['text'],
                 font=('Segoe UI', 12, 'bold')).pack(side=tk.LEFT)
        self._preflight_summary_var = tk.StringVar(value="待检测")
        tk.Label(head, textvariable=self._preflight_summary_var, bg=c['panel'],
                 fg=c['muted'], font=('Segoe UI', 10)).pack(side=tk.LEFT, padx=(12, 0))
        ttk.Button(head, text="重新检测", command=self.run_deploy_preflight).pack(side=tk.RIGHT)
        body = tk.Frame(card, bg=c['panel'])
        body.pack(fill=tk.X, padx=18, pady=(0, 12))
        self._preflight_rows = []
        for _i in range(7):
            row = tk.Frame(body, bg=c['panel'])
            dot = tk.Canvas(row, width=10, height=10, bg=c['panel'],
                            highlightthickness=0, bd=0)
            dot.pack(side=tk.LEFT, padx=(0, 8), pady=4)
            title = tk.Label(row, text="待检测", bg=c['panel'], fg=c['faint'],
                             font=('Segoe UI', 10), anchor='w')
            title.pack(side=tk.LEFT, fill=tk.X, expand=True)
            row.pack(fill=tk.X, pady=1)
            self._preflight_rows.append((row, dot, title))
        # 打开工作台时自动检测一次（延迟执行，不拖慢启动；磁盘 IO + 端口 bind 均为只读）
        try:
            self.root.after(250, self.run_deploy_preflight)
        except Exception:
            pass

    def _udp_port_free(self, port):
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

    def _scan_device_cfg_files(self):
        """设备表配置文件齐备性扫描。
        返回 (缺失设备名列表, 已留存 end_ 归档数, 设备总数)。
        兼容：原名 <X>.cfg/.txt 或已下发的 end_<SN>.cfg/.txt（铁律 1 的唯一副本形态）。"""
        cfg_dir = os.path.join(self.tftp_root_dir, ZTP_TFTP_CONFIG_SUBDIR)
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

    def _scan_device_version_files(self):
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

    def run_deploy_preflight(self):
        """执行 7 项部署预检并渲染。只读：不启动/停止任何服务，不改任何配置。"""
        results = []
        # 1 TFTP 服务与端口
        if getattr(self, 'tftp_running', False):
            results.append(('ok', 'TFTP 服务运行中（端口 %s）——设备可以拉取文件'
                            % getattr(self, 'tftp_port', 69)))
        else:
            free = self._udp_port_free(getattr(self, 'tftp_port', 69) or 69)
            if free is True:
                results.append(('warn', 'TFTP 服务未启动（端口 69 空闲）——设备将无法拉取任何文件，请到 TFTP 页启动'))
            elif free is False:
                results.append(('error', 'TFTP 未启动且端口 69 已被其他程序占用——关闭占用者（常见：其他 TFTP/文件服务器）后再启动'))
            else:
                results.append(('warn', 'TFTP 服务未启动（端口状态检测失败，可忽略后手动启动）'))
        # 2 option66 / 脚本文件服务器 IP（A 方案排错表第 1 条：留空回退 192.168.1.10 假成功）
        # 附带一致性提示：scripts/ 里已生成的脚本烤的 IP 与当前配置不一致时，直接点出来。
        _meta_ip = ''
        _meta_note = ''
        try:
            _meta_ip = (self._read_script_meta().get('server_ip') or '').strip()
        except Exception:
            _meta_ip = ''
        try:
            _now_ip = (self._get_tftp_server_ip() or '').strip()
        except Exception:
            _now_ip = ''
        if _meta_ip and _now_ip and _meta_ip != _now_ip:
            _meta_note = ('；注意 scripts/ 里已生成脚本烤的是 %s，与当前 %s 不一致，请重新生成脚本'
                          % (_meta_ip, _now_ip))
        t66 = ''
        try:
            t66 = self.dhcp_tftp_var.get().strip()
        except Exception:
            t66 = ''
        if not t66:
            t66 = (getattr(self, 'dhcp_tftp', '') or '').strip()
        if t66:
            results.append(('ok', 'option66 已显式填写：%s——生成的脚本 FILE_SERVER_IP 与交换机 tftp-server 一致' % t66))
        else:
            ip = ''
            try:
                ip = self._get_tftp_server_ip()
            except Exception:
                ip = ''
            if ip and ip != '192.168.1.10':
                results.append(('ok', 'option66 留空，脚本 FILE_SERVER_IP 回退取本机地址：%s%s' % (ip, _meta_note)))
            else:
                results.append(('error', 'option66 未填写且无法确定本机地址——脚本 FILE_SERVER_IP 将烤成 192.168.1.10，设备拉配置/版本会假成功 404%s' % _meta_note))
        # 3 option67 bootfile（A 方案排错表第 2 条：必须 scripts/ztp_script.py）
        bf = ''
        try:
            bf = self.dhcp_bootfile_var.get().strip()
        except Exception:
            bf = ''
        if not bf:
            bf = (getattr(self, 'dhcp_bootfile', '') or '').strip()
        if bf == self.PREFLIGHT_BOOTFILE:
            results.append(('ok', '启动文件(option67) = scripts/ztp_script.py（正确）'))
        else:
            results.append(('error', '启动文件(option67) = %s——交换机 bootfile-name 必须与工具一致，推荐 scripts/ztp_script.py' % (bf or '空')))
        # 4 引导脚本文件存在
        script_path = os.path.join(self.tftp_root_dir, 'scripts', 'ztp_script.py')
        if os.path.isfile(script_path):
            results.append(('ok', '引导脚本已生成：scripts/ztp_script.py'))
        else:
            results.append(('warn', 'TFTP 根目录下没有 scripts/ztp_script.py——请先到「脚本生成」页生成'))
        # 5 配置文件齐备（设备表 vs configuration/ 磁盘）
        miss_cfg, deployed_n, total = self._scan_device_cfg_files()
        if total == 0:
            results.append(('idle', '设备表为空——先到「设备」页添加设备并指定配置文件'))
        elif not miss_cfg:
            extra = '（其中 %d 台已开局留档 end_）' % deployed_n if deployed_n else ''
            results.append(('ok', '配置文件齐备：%d 台设备的配置均在 configuration/ 下%s' % (total, extra)))
        else:
            shown = '、'.join(miss_cfg[:3]) + (' 等 %d 台' % len(miss_cfg) if len(miss_cfg) > 3 else '')
            results.append(('error', '缺失配置文件：%s——把对应 .cfg 放入 configuration/（按 SN 命名）后重新生成脚本' % shown))
        # 6 版本文件齐备
        miss_ver = self._scan_device_version_files()
        if miss_ver:
            results.append(('warn', '版本文件缺失：%s——把 .ipe/.bin 放入 version/，或在设备表清空该设备的版本文件' % '、'.join(miss_ver[:3])))
        else:
            results.append(('ok', '版本文件齐备（目录 version/）'))
        # 7 DHCP 方案提示
        if getattr(self, 'dhcp_running', False):
            results.append(('warn', '内置 DHCP 运行中——确认网络内没有其他 DHCP 竞争（A 方案用交换机 DHCP 时应关闭内置）'))
        else:
            results.append(('idle', '内置 DHCP 未启动——交换机做 DHCP（A 方案）时正确；改用内置 DHCP 则需启动'))
        self._render_preflight_rows(results)

    def _render_preflight_rows(self, results):
        """渲染预检结果：点色 = 状态，文字 = 深色语义（白底 4.5:1）。"""
        c = COLORS
        dot_map = {'ok': c['green'], 'warn': c['amber'], 'error': c['red'], 'idle': '#9CA3AF'}
        fg_map = {'ok': c['green'], 'warn': c['amber_deep'], 'error': c['red'], 'idle': c['muted']}
        n_ok = sum(1 for lvl, _t in results if lvl == 'ok')
        n_warn = sum(1 for lvl, _t in results if lvl == 'warn')
        n_err = sum(1 for lvl, _t in results if lvl == 'error')
        if n_err:
            summary = '发现 %d 项需处理' % n_err
            if n_warn:
                summary += '，另有 %d 项建议关注' % n_warn
        elif n_warn:
            summary = '基本就绪，%d 项建议关注' % n_warn
        else:
            summary = '全部通过，可以开局'
        try:
            self._preflight_summary_var.set(summary)
        except Exception:
            pass
        for i, (row, dot, title) in enumerate(getattr(self, '_preflight_rows', [])):
            if i < len(results):
                lvl, text = results[i]
                dot.delete('all')
                dot.create_oval(1, 1, 9, 9, fill=dot_map.get(lvl, '#9CA3AF'), outline='')
                title.configure(text=text, fg=fg_map.get(lvl, c['text']))
            else:
                dot.delete('all')
                title.configure(text='', fg=c['muted'])
    def _calc_recent_health(self, limit=100):
        """最近 N 条传输成功率（0~100），无样本返回 None。
        成功判定：status 含「完成」字样（含 IPE/CFG/脚本均按 status 文本判断）。"""
        log_path = self._get_history_log_path()
        if not os.path.isfile(log_path):
            return None
        recs = []
        try:
            with open(log_path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        recs.append(json.loads(line))
                    except Exception:
                        continue
        except Exception:
            return None
        if not recs:
            return None
        recs.sort(key=lambda r: r.get('timestamp', ''), reverse=True)
        sample = recs[:limit]
        ok = sum(1 for r in sample if '完成' in str(r.get('status', '')))
        return int(round(ok * 100.0 / len(sample)))

    def _count_today_transfers(self):
        """统计今天的传输条数。

        坑（已修）：日志是 JSON Lines，每行以 {"client": 开头，**永远不会以日期开头**。
        原写法直接 line.startswith(today) 判断，导致本计数恒为 0 —— 今天明明有传输
        也显示 0。正确做法是先 json.loads 再比 timestamp 前缀。
        """
        try:
            today = datetime.now().strftime('%Y-%m-%d')
        except Exception:
            today = ''
        if not today:
            return 0
        n = 0
        log_path = self._get_history_log_path()
        if os.path.isfile(log_path):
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
                        if str(rec.get('timestamp', '')).startswith(today):
                            n += 1
            except Exception:
                pass
        return n

    def _load_recent_transfers(self, limit=6):
        recs = []
        log_path = self._get_history_log_path()
        if os.path.isfile(log_path):
            try:
                with open(log_path, 'r', encoding='utf-8') as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            recs.append(json.loads(line))
                        except Exception:
                            continue
            except Exception:
                pass
        recs.sort(key=lambda r: r.get('timestamp', ''), reverse=True)
        return recs[:limit]

    def _fmt_recent_time(self, ts):
        """把 'YYYY-MM-DD HH:MM:SS' 转成运维易读的相对时间。

        今天 → 今天 14:23 / 昨天 → 昨天 14:23 / 更早 → 08-26 11:19
        原来的写法是 ts[-8:] 只取 HH:MM:SS，日期被砍掉，导致隔天打开 exe
        看到的记录长得一模一样，完全分不清是哪天的。
        """
        if not ts:
            return ''
        try:
            d, t = ts.split(' ')
            hm = t[:5]
            days = self._ts_days_ago(ts)
            if days == 0:
                return '今天 %s' % hm
            if days == 1:
                return '昨天 %s' % hm
            return '%s %s' % (d[5:], hm)
        except Exception:
            return ts

    def _ts_days_ago(self, ts):
        """时间戳距今多少天；解析失败返回 None。用于按新鲜度上色。"""
        if not ts:
            return None
        try:
            d = ts.split(' ')[0]
            return (datetime.now().date() - datetime.strptime(d, '%Y-%m-%d').date()).days
        except Exception:
            return None

    def _render_recent_downloads(self):
        c = COLORS
        for w in self._dash_recent.winfo_children():
            w.destroy()
        recs = self._load_recent_transfers(6)
        if not recs:
            tk.Label(self._dash_recent, text="暂无下载记录", bg=c['panel'], fg=c['muted'],
                     font=('Segoe UI', 11)).pack(anchor='w', pady=10)
            return
        for rec in recs:
            filename = rec.get('filename', '')
            sn, dev_name = self._infer_device_from_filename(filename)
            sn = sn or "未知"
            ts = rec.get('timestamp', '')
            time_part = self._fmt_recent_time(ts)
            # 按新鲜度上色：今天=虎橙 / 昨天=主文字 / 更早=次要灰
            # 扫一眼就知道这批记录是不是今天干的活
            days = self._ts_days_ago(ts)
            time_fg = c['accent'] if days == 0 else (c['text'] if days == 1 else c['muted'])
            size = self._human_size(rec.get('filesize', 0)) if hasattr(self, '_human_size') else str(rec.get('filesize', 0))
            row = tk.Frame(self._dash_recent, bg=c['panel'])
            row.pack(fill=tk.X, pady=3)
            tk.Label(row, text=sn, bg=c['panel'], fg=c['text'],
                     font=('Segoe UI', 11)).pack(side=tk.LEFT)
            # width=11 固定列宽：否则「今天 14:23」和「08-26 11:19」长短不一，整列会抖
            tk.Label(row, text=time_part, bg=c['panel'], fg=time_fg, width=11, anchor='w',
                     font=('Segoe UI', 10)).pack(side=tk.LEFT, padx=10)
            tk.Label(row, text=size, bg=c['panel'], fg=c['accent'],
                     font=('Segoe UI', 10)).pack(side=tk.RIGHT)

    # ------------------------------------------------------------------ 样式与品牌
    def _tiger_icon_path(self):
        """返回小老虎 PNG 图标路径（assets/ztp_tiger.png）—— 用于 tk.Label 渲染。"""
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "ztp_tiger.png")

    def _tiger_ico_path(self):
        """返回小老虎 ICO 图标路径（assets/ztp_tiger.ico）——
        用于窗口装饰/alt-tab/任务栏（iconbitmap）以及系统托盘（pystray）。
        打包后 PyInstaller 把 ico 写入 exe 资源，所以 frozen 模式下优先读
        sys.executable 内的图标，dev 模式才走 assets/。
        """
        if getattr(sys, 'frozen', False):
            # iconbitmap/freeze: 直接引用 exe 内嵌图标（图标已被 PyInstaller 嵌入）
            return sys.executable
        assets = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
        return os.path.join(assets, "ztp_tiger.ico")

    def _tiger_ico_image(self):
        """读取 assets/ztp_tiger.ico 给 pystray 使用（PIL.Image）。"""
        try:
            from PIL import Image  # Pillow 系统托盘需要 PIL
            ico_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "assets", "ztp_tiger.ico")
            if not os.path.isfile(ico_path):
                # dev 模式外，zip 包内嵌入备份：若仍未找到，生成的纯橙色 fallback
                img = Image.new('RGBA', (64, 64), (255, 140, 0, 255))
                return img
            return Image.open(ico_path)
        except Exception:
            return None

    def _apply_window_icon(self, window):
        """窗口图标统一应用：小老虎 .ico 给 Windows 原生窗口装饰/任务栏。
        - iconbitmap：Windows alt-tab + 任务栏 + 窗口标题栏左侧用 .ico，保真高。
          frozen 下读 exe 自身，dev 下读 assets/ztp_tiger.ico。
        - iconphoto：tk 内部 PNG，给 in-window 渲染兜底；通常首次设置即可继承。
        失败一律静默，不影响窗口显示。
        """
        # 1) Windows 原生图标（.ico）—— 窗口装饰 + 任务栏 + alt-tab
        try:
            ico = self._tiger_ico_path()
            if ico:
                window.iconbitmap(default=ico)
        except Exception:
            pass
        # 2) tk in-widget 渲染（PNG，给控件内 PhotoImage 使用）
        try:
            png = self._tiger_icon_path()
            if png and os.path.isfile(png):
                _icon = tk.PhotoImage(file=png)
                window.iconphoto(True, _icon)
                # 防止被 GC；把 image 挂到 window 自身
                if not hasattr(window, '_ztp_icons'):
                    window._ztp_icons = []
                window._ztp_icons.append(_icon)
        except Exception:
            pass

    def _apply_style(self):
        """统一配色：中性灰基底 + 虎橙只作强调（A 档换肤）。

        设计原则（9:1 法则）：90% 中性色 + 10% 强调色。
        虎橙 #E8832A 只出现在：主按钮、tab 选中态、Logo、焦点环。
        其余一律走中性灰，避免「整屏橙」导致的廉价感。
        按钮分三级：Primary(实心橙，主动作) / TButton(白底描边，次动作) / Danger(红描边，破坏性)。
        """
        try:
            st = ttk.Style()
            st.theme_use('clam')
        except Exception:
            st = ttk.Style()
        c = COLORS
        st.configure('.', background=c['app_bg'], foreground=c['text'])
        st.configure('TFrame', background=c['app_bg'])
        st.configure('TLabel', background=c['app_bg'], foreground=c['text'])
        st.configure('TNotebook', background=c['app_bg'], borderwidth=0,
                     tabmargins=[2, 4, 2, 0])
        # tab：选中用「浅橙底 + 深橙字」而非实心橙块，既明显又不刺眼
        st.configure('TNotebook.Tab', background=c['app_bg'], foreground=c['muted'],
                     padding=[16, 9], font=('Segoe UI', 10), borderwidth=0)
        st.map('TNotebook.Tab',
               background=[('selected', c['accent_soft'])],
               foreground=[('selected', c['accent_dark'])])
        # Radiobutton：选中指示点用虎橙（面积小，属合理使用）
        st.configure('TRadiobutton', background=c['app_bg'], foreground=c['text'],
                     focuscolor=c['accent'])
        st.map('TRadiobutton',
               background=[('active', c['app_bg']), ('selected', c['app_bg'])],
               indicatorcolor=[('selected', c['accent'])])
        # ---------- 按钮三级 ----------
        # 次级按钮（默认）：白底 + 中性描边 + 深字 —— 占绝大多数
        st.configure('TButton', background=c['panel'], foreground=c['text'],
                     bordercolor=c['border'], lightcolor=c['panel'], darkcolor=c['panel'],
                     padding=[12, 6], font=('Segoe UI', 10), borderwidth=1, relief='flat',
                     focuscolor=c['accent'])
        st.map('TButton',
               background=[('active', c['btn_active']), ('disabled', '#F3F4F6')],
               foreground=[('active', c['text']), ('disabled', c['faint'])],
               bordercolor=[('active', '#D1D5DB'), ('disabled', c['border'])])
        # 主按钮：实心压深虎橙 + 白字 + 加粗（#C2410C 白字 5.2:1 达标；原 #E8832A 2.9:1）
        st.configure('Primary.TButton', background=c['accent_dark'], foreground='#FFFFFF',
                     bordercolor=c['accent_dark'], lightcolor=c['accent_dark'],
                     darkcolor=c['accent_pressed'],
                     padding=[14, 7], font=('Segoe UI', 10, 'bold'), borderwidth=0,
                     relief='flat', focuscolor=c['accent_pressed'])
        st.map('Primary.TButton',
               background=[('active', c['accent_pressed']), ('disabled', '#D1D5DB')],
               foreground=[('active', '#FFFFFF'), ('disabled', '#9CA3AF')])
        # 危险按钮：白底 + 红描边 + 红字（停止/删除/清空等破坏性动作）
        st.configure('Danger.TButton', background=c['panel'], foreground=c['red'],
                     bordercolor='#FCA5A5', lightcolor='#FCA5A5', darkcolor='#FCA5A5',
                     padding=[12, 6], font=('Segoe UI', 10), borderwidth=1, relief='flat',
                     focuscolor=c['red'])
        st.map('Danger.TButton',
               background=[('active', c['red_soft']), ('disabled', '#F3F4F6')],
               foreground=[('active', '#DC2626'), ('disabled', c['faint'])])
        # Save.TButton 保留为 Primary 的别名（老代码仍在用这个 style 名）
        st.configure('Save.TButton', background=c['accent_dark'], foreground='#FFFFFF',
                     bordercolor=c['accent_dark'], lightcolor=c['accent_dark'],
                     darkcolor=c['accent_pressed'],
                     padding=[14, 7], font=('Segoe UI', 10, 'bold'), borderwidth=0,
                     relief='flat', focuscolor=c['accent_pressed'])
        st.map('Save.TButton',
               background=[('active', c['accent_pressed']), ('disabled', '#D1D5DB')],
               foreground=[('active', '#FFFFFF'), ('disabled', '#9CA3AF')])
        # 分组框：去掉 clam 默认那圈 1px 方框 + 浅色高光边，只留「小标题 + 内容」。
        # 25 处 ttk.LabelFrame 调用点零改动——靠样式级把 border/light/dark 三色刷成底色、
        # borderwidth=0 摘掉 Labelframe.border 元素，整屏立刻少掉 25 个「方框」。
        st.configure('TLabelframe', background=c['app_bg'], foreground=c['text'],
                     bordercolor=c['app_bg'], lightcolor=c['app_bg'],
                     darkcolor=c['app_bg'], borderwidth=0, relief='flat')
        st.configure('TLabelframe.Label', background=c['app_bg'], foreground=c['text'],
                     font=('Segoe UI', 10, 'bold'), padding=[0, 6])
        # Combobox：中性描边，焦点态才用虎橙（小面积强调，合理）
        st.configure('TCombobox',
                     fieldbackground=c['panel'],
                     background=c['panel'],
                     foreground=c['text'],
                     bordercolor=c['border'],
                     arrowcolor=c['muted'],
                     lightcolor=c['panel'],
                     darkcolor=c['panel'],
                     selectbackground=c['accent'],
                     selectforeground='#FFFFFF',
                     insertcolor=c['text'])
        st.map('TCombobox',
               bordercolor=[('focus', c['accent']), ('!focus', c['border'])],
               lightcolor=[('focus', c['accent']), ('!focus', c['panel'])],
               darkcolor=[('focus', c['accent_dark']), ('!focus', c['panel'])],
               arrowcolor=[('disabled', c['faint'])])
        st.configure('TEntry',
                     fieldbackground=c['panel'],
                     foreground=c['text'],
                     bordercolor=c['border'],
                     lightcolor=c['panel'],
                     darkcolor=c['panel'],
                     insertcolor=c['text'])
        st.map('TEntry',
               bordercolor=[('focus', c['accent']), ('!focus', c['border'])],
               lightcolor=[('focus', c['accent']), ('!focus', c['panel'])],
               darkcolor=[('focus', c['accent_dark']), ('!focus', c['panel'])])
        # Combobox 的下拉列表是系统 Listbox，走 option_add 单独上色
        try:
            opt = self.root.option_add
            opt('*TCombobox*Listbox.background', c['panel'])
            opt('*TCombobox*Listbox.foreground', c['text'])
            opt('*TCombobox*Listbox.selectBackground', c['accent'])
            opt('*TCombobox*Listbox.selectForeground', '#FFFFFF')
            opt('*TCombobox*Listbox.font', 'TkDefaultFont')
            opt('*TCombobox*Listbox.relief', 'flat')
            opt('*TCombobox*Listbox.borderWidth', 1)
        except Exception:
            pass
        # ---------- 表格：无外框 + 表头无格线 + 隔行淡底纹 ----------
        # 原来的观感「low」主要来自两处：① 表格四周一圈 1px 实线方框；
        # ② clam 的 Treeheading.border 给每个表头格各画一圈边（light/dark 是深色）。
        # 这里 borderwidth=0 + relief=flat 摘掉外框，并把表头的 border/light/dark
        # 三色统一刷成表头底色，逐格方框随之消失。
        st.configure('Treeview', background=c['panel'], foreground=c['text'],
                     fieldbackground=c['panel'], rowheight=30, font=('Segoe UI', 10),
                     borderwidth=0, relief='flat', bordercolor=c['panel'])
        st.configure('Treeview.Heading', background=c['head_bg'], foreground=c['head_text'],
                     font=('Segoe UI', 10, 'bold'), padding=[10, 8], borderwidth=0,
                     relief='flat', bordercolor=c['head_bg'],
                     lightcolor=c['head_bg'], darkcolor=c['head_bg'])
        st.map('Treeview.Heading', background=[('active', '#F1F2F4')])
        # 再兜一层：直接把 Treeheading.border 元素从布局里摘掉，
        # 表头变成一整条浅灰带（不依赖主题色实现，换 Tk 版本也不会回潮）。
        try:
            st.layout('Treeview.Heading', [
                ('Treeheading.cell', {'sticky': 'nswe', 'children': [
                    ('Treeheading.padding', {'sticky': 'nswe', 'children': [
                        ('Treeheading.image', {'side': 'left', 'sticky': ''}),
                        ('Treeheading.text', {'sticky': 'we'}),
                    ]}),
                ]}),
            ])
        except Exception:
            pass
        # 选中行：淡橙底 + 深字（原来整行实心橙，太重且和状态色打架）
        st.map('Treeview', background=[('selected', c['accent_soft'])],
               foreground=[('selected', c['text'])])
        # 滚动条：中性灰（原来是橙色调）
        st.configure('TScrollbar', background='#D1D5DB', troughcolor=c['app_bg'],
                     borderwidth=0, arrowcolor=c['muted'])
        st.configure('Vertical.TScrollbar', background='#D1D5DB', troughcolor=c['app_bg'],
                     borderwidth=0, arrowcolor=c['muted'])
        st.configure('Horizontal.TScrollbar', background='#D1D5DB', troughcolor=c['app_bg'],
                     borderwidth=0, arrowcolor=c['muted'])

    def create_services_tab(self, parent=None):
        if parent is None:
            parent = self.content_area
        services_frame = ttk.Frame(parent)
        services_frame.pack(fill=tk.BOTH, expand=True)

        self._build_dhcp_content(services_frame)

    def create_tftp_tab(self, parent=None):
        if parent is None:
            parent = self.content_area
        tftp_frame = ttk.Frame(parent)
        tftp_frame.pack(fill=tk.BOTH, expand=True)

        self._build_tftp_content(tftp_frame)

    def _build_dhcp_content(self, parent):
        """构建 DHCP 服务内容（放入合并页签的子页）"""
        # 配置区域
        cfg_frame = ttk.LabelFrame(parent, text="DHCP服务配置")
        cfg_frame.pack(fill=tk.X, padx=5, pady=5)

        # 服务器IP
        row = ttk.Frame(cfg_frame); row.pack(fill=tk.X, padx=5, pady=4)
        ttk.Label(row, text="服务器IP(本机):", width=18).pack(side=tk.LEFT)
        self.dhcp_server_ip_var = tk.StringVar(value=self.dhcp_server_ip)
        self.dhcp_server_ip_cb = ZTPCombobox(row, textvariable=self.dhcp_server_ip_var, width=20, state="normal")
        self.dhcp_server_ip_cb.pack(side=tk.LEFT, padx=5)
        # 下拉选 IP 后，自动同步地址池、网关
        self.dhcp_server_ip_cb.bind('<<ComboboxSelected>>', self._on_dhcp_server_ip_changed)
        # 同时挂 StringVar trace：保证 var 被任何方式改变（包括代码内部）时也能同步
        self.dhcp_server_ip_var.trace_add('write', lambda *_: self._on_dhcp_server_ip_changed())

        # 地址池
        row = ttk.Frame(cfg_frame); row.pack(fill=tk.X, padx=5, pady=4)
        ttk.Label(row, text="地址池起始:", width=18).pack(side=tk.LEFT)
        self.dhcp_pool_start_var = tk.StringVar(value=self.dhcp_pool_start)
        ttk.Entry(row, textvariable=self.dhcp_pool_start_var, width=20).pack(side=tk.LEFT, padx=5)
        ttk.Label(row, text="地址池结束:").pack(side=tk.LEFT, padx=(10, 2))
        self.dhcp_pool_end_var = tk.StringVar(value=self.dhcp_pool_end)
        ttk.Entry(row, textvariable=self.dhcp_pool_end_var, width=20).pack(side=tk.LEFT, padx=5)

        # 子网/网关
        row = ttk.Frame(cfg_frame); row.pack(fill=tk.X, padx=5, pady=4)
        ttk.Label(row, text="子网掩码:", width=18).pack(side=tk.LEFT)
        self.dhcp_subnet_var = tk.StringVar(value=self.dhcp_subnet)
        ttk.Entry(row, textvariable=self.dhcp_subnet_var, width=20).pack(side=tk.LEFT, padx=5)
        ttk.Label(row, text="网关:").pack(side=tk.LEFT, padx=(10, 2))
        self.dhcp_gateway_var = tk.StringVar(value=self.dhcp_gateway)
        ttk.Entry(row, textvariable=self.dhcp_gateway_var, width=20).pack(side=tk.LEFT, padx=5)

        # 租期/启动文件
        row = ttk.Frame(cfg_frame); row.pack(fill=tk.X, padx=5, pady=4)
        ttk.Label(row, text="租期(秒):", width=18).pack(side=tk.LEFT)
        self.dhcp_lease_var = tk.StringVar(value=str(self.dhcp_lease))
        ttk.Entry(row, textvariable=self.dhcp_lease_var, width=20).pack(side=tk.LEFT, padx=5)
        ttk.Label(row, text="启动文件(option67):").pack(side=tk.LEFT, padx=(10, 2))
        self.dhcp_bootfile_var = tk.StringVar(value=self.dhcp_bootfile)
        ttk.Entry(row, textvariable=self.dhcp_bootfile_var, width=18).pack(side=tk.LEFT, padx=5)

        # TFTP服务器
        row = ttk.Frame(cfg_frame); row.pack(fill=tk.X, padx=5, pady=4)
        ttk.Label(row, text="TFTP服务器(option66):", width=18).pack(side=tk.LEFT)
        self.dhcp_tftp_var = tk.StringVar(value=self.dhcp_tftp)
        ttk.Entry(row, textvariable=self.dhcp_tftp_var, width=20).pack(side=tk.LEFT, padx=5)
        ttk.Label(row, text="(留空=同服务器IP)").pack(side=tk.LEFT)

        # 控制按钮
        btn_frame = ttk.Frame(parent)
        btn_frame.pack(fill=tk.X, padx=5, pady=5)
        self.dhcp_start_button = ttk.Button(btn_frame, text="启动DHCP", style="Primary.TButton", command=self.start_dhcp)
        self.dhcp_start_button.pack(side=tk.LEFT, padx=5)
        self.dhcp_stop_button = ttk.Button(btn_frame, text="停止DHCP", style="Danger.TButton", command=self.stop_dhcp, state=tk.DISABLED)
        self.dhcp_stop_button.pack(side=tk.LEFT, padx=5)
        self.dhcp_admin_button = ttk.Button(btn_frame, text="以管理员重启", command=self.restart_as_admin)
        self.dhcp_admin_button.pack(side=tk.LEFT, padx=5)

        self.dhcp_status_var = tk.StringVar(value="DHCP未启动")
        self.dhcp_status_label = StatusPill(btn_frame, textvariable=self.dhcp_status_var)
        self.dhcp_status_label.pack(side=tk.LEFT, padx=10)

        # 说明
        info_frame = ttk.LabelFrame(parent, text="说明")
        info_frame.pack(fill=tk.X, padx=5, pady=5)
        info_text = ("内置DHCP服务器，用于替代交换机为设备分配IP并下发ZTP参数。\n"
                     "请确保网络中没有其他DHCP服务器（否则会造成竞争），且建议以管理员身份运行以便绑定UDP 67端口。\n"
                     "服务器IP必须和地址池在同一子网（例如服务器IP=192.168.253.2，地址池=192.168.253.10~192.168.253.200），\n"
                     "否则设备收到OFFER后不会回REQUEST。option66(TFTP服务器)与option67(启动文件)会随地址一起下发。")
        ttk.Label(info_frame, text=info_text, wraplength=720, justify=tk.LEFT).pack(padx=10, pady=10)

    def _on_dhcp_server_ip_changed(self, event=None):
        """下拉选择 DHCP 服务器 IP 时自动同步：地址池、网关、租期。
        服务器 IP 本身不再覆盖（避免与触发源互相回环）。"""
        cur_ip = self.dhcp_server_ip_var.get().strip()
        if not cur_ip or cur_ip == '127.0.0.1':
            return
        parts = cur_ip.split('.')
        if len(parts) != 4:
            return
        try:
            octets = [int(p) for p in parts]
        except ValueError:
            return
        if not all(0 <= o <= 255 for o in octets):
            return

        net = '.'.join(parts[:3])
        server_last = octets[3]
        # 地址池范围：.2 ~ .250（排除网关.1 与广播.255，并为多设备预留尽量大的空间）
        pool_start = 2
        pool_end = 250
        # 若服务器IP本身落在地址池区间内，则把池尾收缩到服务器前一个地址，避免把自己的IP分给设备造成冲突
        if pool_start <= server_last <= pool_end:
            pool_end = server_last - 1

        self.dhcp_gateway_var.set(cur_ip)
        self.dhcp_pool_start_var.set('{}.{}'.format(net, pool_start))
        self.dhcp_pool_end_var.set('{}.{}'.format(net, pool_end))
        self.dhcp_lease_var.set('120')

    def _can_bind_dhcp(self, server_ip='0.0.0.0'):
        """预检能否绑定UDP 67端口"""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            bind_addr = server_ip if server_ip and ZTPDHCPService._is_local_ip(server_ip) else '0.0.0.0'
            s.bind((bind_addr, 67))
            s.close()
            return True, ''
        except Exception as e:
            return False, str(e)

    def start_dhcp(self, auto_admin=True):
        """启动DHCP服务器

        auto_admin: 是否允许在需要时弹出“以管理员重启”提示（组合启动时由调用方统一处理）
        """
        try:
            if self.dhcp_running:
                messagebox.showwarning("警告", "DHCP服务器已在运行")
                return

            server_ip = self.dhcp_server_ip_var.get().strip()
            pool_start = self.dhcp_pool_start_var.get().strip()
            pool_end = self.dhcp_pool_end_var.get().strip()
            subnet = self.dhcp_subnet_var.get().strip()
            gateway = self.dhcp_gateway_var.get().strip()
            bootfile = self.dhcp_bootfile_var.get().strip()
            tftp = self.dhcp_tftp_var.get().strip()
            try:
                lease = int(self.dhcp_lease_var.get().strip())
            except ValueError:
                messagebox.showerror("错误", "租期必须为整数(秒)")
                return

            for name, val in [("服务器IP", server_ip), ("地址池起始", pool_start),
                              ("地址池结束", pool_end), ("子网掩码", subnet), ("网关", gateway)]:
                try:
                    ipaddress.ip_address(val)
                except ValueError:
                    messagebox.showerror("错误", "%s 不是合法IP地址: %s" % (name, val))
                    return

            if ipaddress.ip_address(pool_start) > ipaddress.ip_address(pool_end):
                messagebox.showerror("错误", "地址池起始IP不能大于结束IP")
                return

            if not ZTPDHCPService._is_same_subnet(server_ip, pool_start, subnet):
                messagebox.showerror("错误",
                    "服务器IP %s 与地址池起始 %s 不在同一子网（掩码 %s）。\n"
                    "请把服务器IP改为 %s 网段的本机IP，否则设备即使收到 OFFER 也不会回 REQUEST。" %
                    (server_ip, pool_start, subnet, pool_start.rsplit('.', 1)[0] + '.x'))
                return

            if gateway and not ZTPDHCPService._is_same_subnet(gateway, pool_start, subnet):
                if not messagebox.askyesno("网关不在同一子网",
                    "网关 %s 与地址池 %s 不在同一子网。\n"
                    "设备获取IP后可能无法访问TFTP/网关，建议将网关改为 %s 网段地址。\n\n"
                    "是否仍要继续？" % (gateway, pool_start, pool_start.rsplit('.', 1)[0] + '.x')):
                    return

            ok, err = self._can_bind_dhcp(server_ip)
            if not ok:
                msg = ("无法绑定 UDP 67 端口：%s\n\n"
                       "通常是因为没有管理员权限，或网络上已有其他程序占用了67端口。\n"
                       "请停用其他DHCP服务，或点击“以管理员重启”。" % err)
                if not is_admin():
                    if auto_admin and messagebox.askyesno("需要管理员权限", msg + "\n\n是否现在以管理员身份重启程序？"):
                        self.restart_as_admin()
                    else:
                        messagebox.showerror("无法启动", msg)
                    return
                else:
                    messagebox.showerror("无法启动", msg)
                    return

            svc = self.dhcp_service
            svc.server_ip = server_ip
            svc.pool_start = pool_start
            svc.pool_end = pool_end
            svc.subnet_mask = subnet
            svc.gateway = gateway
            svc.lease_time = lease
            svc.bootfile = bootfile
            svc.tftp_server = tftp

            if svc.start():
                self.dhcp_running = True
                self.dhcp_start_button.config(state=tk.DISABLED)
                self.dhcp_stop_button.config(state=tk.NORMAL)
                self.dhcp_status_var.set("DHCP运行中 - %s" % server_ip)
                self.log_message("DHCP服务器已启动: 服务器IP=%s 地址池=%s~%s" % (server_ip, pool_start, pool_end))
                self.save_config()
                self._refresh_ztp_buttons()
            else:
                messagebox.showerror("错误", "DHCP服务器启动失败（可能已在运行）")
        except Exception as e:
            messagebox.showerror("错误", "启动DHCP失败：%s" % str(e))
            self.log_message("启动DHCP失败: %s" % str(e))

    def stop_dhcp(self):
        """停止DHCP服务器"""
        try:
            if not self.dhcp_running:
                return
            self.dhcp_service.stop()
            self.dhcp_running = False
            self.dhcp_start_button.config(state=tk.NORMAL)
            self.dhcp_stop_button.config(state=tk.DISABLED)
            self.dhcp_status_var.set("DHCP未启动")
            self.log_message("DHCP服务器已停止")
            self._refresh_ztp_buttons()
        except Exception as e:
            messagebox.showerror("错误", "停止DHCP失败：%s" % str(e))

    def restart_as_admin(self):
        """以管理员身份重启程序"""
        if relaunch_as_admin():
            self.log_message("已请求以管理员身份重启，程序将重新启动...")
            self.root.after(500, self.root.destroy)
        else:
            messagebox.showerror("错误", "提权失败，请手动以管理员身份运行本程序。")

    def _build_tftp_content(self, parent):
        """构建 TFTP 服务内容（放入合并页签的子页）"""
        # 配置区域
        cfg_frame = ttk.LabelFrame(parent, text="TFTP服务配置")
        cfg_frame.pack(fill=tk.X, padx=5, pady=5)

        # 根目录
        row = ttk.Frame(cfg_frame); row.pack(fill=tk.X, padx=5, pady=4)
        ttk.Label(row, text="TFTP根目录:", width=18).pack(side=tk.LEFT)
        self.tftp_root_var = tk.StringVar(value=self.tftp_root_dir)
        ttk.Entry(row, textvariable=self.tftp_root_var, width=40).pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)
        ttk.Button(row, text="选择", command=self.select_tftp_root).pack(side=tk.LEFT, padx=2)
        ttk.Button(row, text="打开", command=self.open_tftp_root).pack(side=tk.LEFT, padx=2)

        # 端口/块大小
        row = ttk.Frame(cfg_frame); row.pack(fill=tk.X, padx=5, pady=4)
        ttk.Label(row, text="监听端口:", width=18).pack(side=tk.LEFT)
        self.tftp_port_var = tk.StringVar(value=str(self.tftp_port))
        ttk.Entry(row, textvariable=self.tftp_port_var, width=12).pack(side=tk.LEFT, padx=5)
        ttk.Label(row, text="最大协商块大小:").pack(side=tk.LEFT, padx=(10, 2))
        self.tftp_blksize_var = tk.StringVar(value=str(self.tftp_blksize))
        ttk.Entry(row, textvariable=self.tftp_blksize_var, width=12).pack(side=tk.LEFT, padx=5)
        ttk.Label(row, text="字节(建议1468)").pack(side=tk.LEFT)

        # 控制按钮
        btn_frame = ttk.Frame(parent)
        btn_frame.pack(fill=tk.X, padx=5, pady=5)
        self.tftp_start_button = ttk.Button(btn_frame, text="启动TFTP", style="Primary.TButton", command=self.start_tftp)
        self.tftp_start_button.pack(side=tk.LEFT, padx=5)
        self.tftp_stop_button = ttk.Button(btn_frame, text="停止TFTP", style="Danger.TButton", command=self.stop_tftp, state=tk.DISABLED)
        self.tftp_stop_button.pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="下载记录", command=self.show_tftp_transfer_log).pack(side=tk.LEFT, padx=5)
        self.tftp_admin_button = ttk.Button(btn_frame, text="以管理员重启", command=self.restart_as_admin)
        self.tftp_admin_button.pack(side=tk.LEFT, padx=5)

        self.tftp_status_var = tk.StringVar(value="TFTP未启动")
        self.tftp_status_label = StatusPill(btn_frame, textvariable=self.tftp_status_var)
        self.tftp_status_label.pack(side=tk.LEFT, padx=10)

        # 说明
        info_frame = ttk.LabelFrame(parent, text="说明")
        info_frame.pack(fill=tk.X, padx=5, pady=5)
        info_text = ("内置TFTP服务器，用于向设备下发启动脚本与版本文件（配合DHCP的option66/67使用）。\n"
                     "设备通过TFTP从本机拉取文件，因此 option66 应填写本机IP、option67 指向根目录下的启动文件名。\n"
                     "“最大协商块大小”是当设备主动发起 blksize 协商时服务器允许的上限，1468 是千兆局域网不触发 IP 分片的最优值；若设备不协商则仍使用默认 512。\n"
                     "请确保文件存在于“TFTP根目录”中；建议以管理员身份运行以便绑定UDP 69端口。")
        ttk.Label(info_frame, text=info_text, wraplength=720, justify=tk.LEFT).pack(padx=10, pady=10)

        # ============================================================
        # 交换机配置模板（DHCP 服务模式，工具内置 DHCP 关闭时使用）
        #   用途：把「交换机自己发地址 + PC 仅做 TFTP 文件服务器」的标准配置
        #         一键生成、可复制粘贴到 H3C Comware V7 交换机。
        # ============================================================
        tmpl_outer = ttk.LabelFrame(parent, text="交换机配置模板（DHCP 服务模式，工具内置 DHCP 关闭时用）")
        tmpl_outer.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        tmpl_tip = (
            "「本机 IP(TFTP)」自动从上面选项 66/服务器 IP 同步；「网关 SVI IP」「设备网段」根据本机 IP 自动推断（前 3 段 + .0 / .1）。\n"
            "  若设备网段与 PC 不在同一子网，请直接在表单里改成实际网段。改完任一字段会自动重生成下方模板；点「复制到剪贴板」可一键粘到交换机。"
        )
        ttk.Label(tmpl_outer, text=tmpl_tip, wraplength=720, justify=tk.LEFT,
                  foreground="#444").pack(padx=10, pady=(8, 4), anchor=tk.W)

        # ---- 参数行 ----
        param_row = ttk.Frame(tmpl_outer)
        param_row.pack(fill=tk.X, padx=10, pady=2)

        ttk.Label(param_row, text="本机IP(TFTP):").pack(side=tk.LEFT)
        self.tmpl_pc_ip_var = tk.StringVar()
        ttk.Entry(param_row, textvariable=self.tmpl_pc_ip_var, width=16).pack(side=tk.LEFT, padx=(2, 10))

        ttk.Label(param_row, text="网关 SVI IP:").pack(side=tk.LEFT)
        self.tmpl_gateway_var = tk.StringVar()
        ttk.Entry(param_row, textvariable=self.tmpl_gateway_var, width=16).pack(side=tk.LEFT, padx=(2, 10))

        ttk.Label(param_row, text="设备网段:").pack(side=tk.LEFT)
        self.tmpl_network_var = tk.StringVar()
        ttk.Entry(param_row, textvariable=self.tmpl_network_var, width=18).pack(side=tk.LEFT, padx=(2, 10))

        ttk.Label(param_row, text="掩码:").pack(side=tk.LEFT)
        self.tmpl_mask_var = tk.StringVar(value="255.255.255.0")
        ttk.Entry(param_row, textvariable=self.tmpl_mask_var, width=16).pack(side=tk.LEFT, padx=2)

        # ---- 多行配置区：垂直+水平滚动条 ----
        body = ttk.Frame(tmpl_outer)
        body.pack(fill=tk.BOTH, expand=True, padx=10, pady=(6, 2))

        self.tmpl_text = tk.Text(body, height=18, font=("Consolas", 10), wrap=tk.NONE,
                                 background="#fafafa", relief=tk.SOLID, borderwidth=1)
        tmpl_vsb = ttk.Scrollbar(body, orient=tk.VERTICAL, command=self.tmpl_text.yview)
        tmpl_hsb = ttk.Scrollbar(body, orient=tk.HORIZONTAL, command=self.tmpl_text.xview)
        self.tmpl_text.configure(yscrollcommand=tmpl_vsb.set, xscrollcommand=tmpl_hsb.set)
        tmpl_hsb.pack(side=tk.BOTTOM, fill=tk.X)
        self.tmpl_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tmpl_vsb.pack(side=tk.RIGHT, fill=tk.Y)

        # ---- 按钮行 ----
        btn_row2 = ttk.Frame(tmpl_outer)
        btn_row2.pack(fill=tk.X, padx=10, pady=(4, 8))

        ttk.Button(btn_row2, text="复制到剪贴板", style="Primary.TButton", command=self.copy_switch_template).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_row2, text="重新生成模板", command=self.refresh_switch_template).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_row2, text="打开 TFTP 根目录", command=self.open_tftp_root).pack(side=tk.LEFT, padx=2)

        self.tmpl_status_var = tk.StringVar(value="")
        ttk.Label(btn_row2, textvariable=self.tmpl_status_var, foreground="#2e7d32").pack(side=tk.LEFT, padx=12)

        # ---- 联动：表单任意字段变化只调 refresh（不回写），option66 同步 PC IP 并自动填默认网关/网段 ----
        try:
            self.tmpl_pc_ip_var.trace_add("write", lambda *_: self.refresh_switch_template())
            self.tmpl_gateway_var.trace_add("write", lambda *_: self.refresh_switch_template())
            self.tmpl_network_var.trace_add("write", lambda *_: self.refresh_switch_template())
            self.tmpl_mask_var.trace_add("write", lambda *_: self.refresh_switch_template())
        except Exception:
            pass

        # 初始：option66 → PC IP → 自动填默认网关/网段 → 刷新模板
        self._sync_pc_ip_from_option()
        self._auto_fill_derived_from_pc()
        self.refresh_switch_template()

    def _sync_pc_ip_from_option(self):
        """把 option66 / 服务器 IP 当前值同步到模板 PC IP 输入框（留空则尝试 psutil 抓一张网卡）"""
        pc = ""
        for name in ("dhcp_tftp_var", "dhcp_server_ip_var"):
            sv = getattr(self, name, None)
            if sv is None:
                continue
            try:
                v = (sv.get() or "").strip()
                if v:
                    pc = v
                    break
            except Exception:
                pass
        if not pc:
            try:
                import psutil  # type: ignore
                if psutil is not None:
                    for _nic, addrs in psutil.net_if_addrs().items():
                        for a in addrs:
                            if a.family == socket.AF_INET and not a.address.startswith("127.") and a.address not in ("0.0.0.0", ""):
                                pc = a.address
                                break
                        if pc:
                            break
            except Exception:
                pass
        if pc:
            self.tmpl_pc_ip_var.set(pc)

    def _auto_fill_derived_from_pc(self):
        """根据 PC IP 自动填写「网关 SVI IP」「设备网段」默认值（用户已填的不会被覆盖）"""
        pc = (self.tmpl_pc_ip_var.get() or "").strip()
        if not pc:
            return
        try:
            import ipaddress as _ip
            _ip.IPv4Address(pc)
        except Exception:
            return
        parts = pc.split(".")
        if len(parts) != 4:
            return
        derived_net = ".".join(parts[:3]) + ".0"
        derived_gw = ".".join(parts[:3]) + ".1"
        if not self.tmpl_network_var.get().strip():
            self.tmpl_network_var.set(derived_net)
        if not self.tmpl_gateway_var.get().strip():
            self.tmpl_gateway_var.set(derived_gw)

    @staticmethod
    def _mask_to_prefix(mask):
        """255.255.255.0 -> 24；解析失败则原样返回供 H3C 显示"""
        try:
            import ipaddress as _ip
            return str(_ip.IPv4Network(("0.0.0.0", mask)).prefixlen)
        except Exception:
            return mask

    def refresh_switch_template(self):
        """根据表单当前值重新生成交换机配置模板内容（只读 vars，不回写，避开 trace 死循环）"""
        from datetime import datetime

        pc_ip = (self.tmpl_pc_ip_var.get() or "").strip()
        gw = (self.tmpl_gateway_var.get() or "").strip()
        net = (self.tmpl_network_var.get() or "").strip()
        mask = (self.tmpl_mask_var.get() or "255.255.255.0").strip()

        # 网关兜底：若用户给了设备网段但网关空，按网段第 4 段 .1 推断
        if net and not gw:
            parts = net.split(".")
            if len(parts) == 4:
                gw = ".".join(parts[:3]) + ".1"

        prefix = self._mask_to_prefix(mask)
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # 任意字段缺失时用 X.X.X.X 占位（让用户立即看到忘了填的字段）
        def _ph(v):
            return v if v else "X.X.X.X"

        template = (
            "# ============================================\n"
            f"# 交换机配置模板（DHCP 服务模式）  生成时间 {ts}\n"
            "# 说明：工具内置 DHCP 已关闭，由交换机自己发地址；\n"
            "#       PC（本机）仅作为 TFTP 文件服务器。\n"
            "# ============================================\n"
            "\n"
            "# 1) DHCP 必须先有 SVI 网关；这里把 VLAN 1 当默认网关接口\n"
            "interface Vlan-interface1\n"
            f" ip address {_ph(gw)} {mask}\n"
            " quit\n"
            "\n"
            "# 2) 全局启用 DHCP server，定义「ztp」地址池\n"
            "dhcp enable\n"
            "dhcp server ip-pool ztp\n"
            f" network {_ph(net)} {prefix}\n"
            f" gateway-list {_ph(gw)}\n"
            f" tftp-server ip-address {_ph(pc_ip)}\n"
            f" bootfile-name scripts/ztp_script.py\n"
            f" dns-list 8.8.8.8\n"
            " quit\n"
            "\n"
            "# 3) 保存\n"
            "save force\n"
            "\n"
            "# 4) 验收命令\n"
            "#   display dhcp server ip-pool ztp\n"
            "#   display dhcp server conflict all\n"
            "#   <H3C> reset dhcp server ip-in-use all      # 强制清掉旧分配\n"
            "# 5) 把脚本/配置丢到 TFTP 根目录（自动创建）：\n"
            "#   <根目录>/scripts/ztp_script.py\n"
            "#   <根目录>/configuration/<设备SN>.cfg\n"
            "#   <根目录>/version/<型号>.ipe（启动文件）\n"
        )

        self.tmpl_text.configure(state=tk.NORMAL)
        self.tmpl_text.delete("1.0", tk.END)
        self.tmpl_text.insert(tk.END, template)
        self.tmpl_text.configure(state=tk.DISABLED)

    def copy_switch_template(self):
        """复制交换机配置模板到系统剪贴板；短暂 toast 提示"""
        try:
            content = self.tmpl_text.get("1.0", tk.END).rstrip("\n")
            self.root.clipboard_clear()
            self.root.clipboard_append(content)
            self.root.update_idletasks()
            n_lines = content.count("\n") + 1 if content else 0
            self.tmpl_status_var.set(f"✓ 已复制 {n_lines} 行到剪贴板")
            self.root.after(2500, lambda: self.tmpl_status_var.set(""))
        except Exception as e:
            messagebox.showerror("复制失败", str(e))

    def select_tftp_root(self):
        """选择TFTP根目录"""
        path = filedialog.askdirectory(title="选择TFTP根目录", initialdir=self.tftp_root_dir)
        if path:
            self.tftp_root_var.set(path)
            self.tftp_root_dir = path

    def open_tftp_root(self):
        """在资源管理器中打开TFTP根目录"""
        try:
            os.startfile(self.tftp_root_var.get())
        except Exception as e:
            messagebox.showerror("错误", "打开目录失败：%s" % str(e))

    def show_tftp_transfer_log(self):
        """弹出窗口显示 TFTP 传输历史记录"""
        try:
            root_dir = self.tftp_root_var.get() or self.tftp_root_dir
            log_path = os.path.join(root_dir, 'logs', 'tftp_transfers.log')

            top = tk.Toplevel(self.root)
            top.title("TFTP 下载记录")
            top.geometry("900x500")
            top.transient(self.root)

            frame = ttk.Frame(top)
            frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

            cols = ('timestamp', 'client', 'filename', 'filesize', 'sent', 'status', 'elapsed_sec', 'speed_bps')
            tree = ttk.Treeview(frame, columns=cols, show='headings')
            tree.heading('timestamp', text='时间')
            tree.heading('client', text='客户端')
            tree.heading('filename', text='文件名')
            tree.heading('filesize', text='文件大小(B)')
            tree.heading('sent', text='已传(B)')
            tree.heading('status', text='状态')
            tree.heading('elapsed_sec', text='耗时(s)')
            tree.heading('speed_bps', text='速度(B/s)')
            tree.column('timestamp', width=140, anchor='w')
            tree.column('client', width=120, anchor='w')
            tree.column('filename', width=200, anchor='w')
            tree.column('filesize', width=90, anchor='e')
            tree.column('sent', width=90, anchor='e')
            tree.column('status', width=100, anchor='w')
            tree.column('elapsed_sec', width=70, anchor='e')
            tree.column('speed_bps', width=90, anchor='e')
            enable_zebra(tree)

            vsb = ttk.Scrollbar(frame, orient='vertical', command=tree.yview)
            hsb = ttk.Scrollbar(frame, orient='horizontal', command=tree.xview)
            tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
            vsb.pack(side=tk.RIGHT, fill=tk.Y)
            hsb.pack(side=tk.BOTTOM, fill=tk.X)
            tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

            rows = []
            if os.path.isfile(log_path):
                with open(log_path, 'r', encoding='utf-8') as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            rec = json.loads(line)
                            rows.append(rec)
                        except Exception:
                            continue

            # 按时间倒序，最多显示最近 500 条
            rows.sort(key=lambda r: r.get('timestamp', ''), reverse=True)
            for rec in rows[:500]:
                tree.insert('', tk.END, values=(
                    rec.get('timestamp', ''),
                    rec.get('client', ''),
                    rec.get('filename', ''),
                    rec.get('filesize', 0),
                    rec.get('sent', 0),
                    rec.get('status', ''),
                    rec.get('elapsed_sec', 0),
                    rec.get('speed_bps', 0)
                ))

            ttk.Label(top, text="记录文件: %s (共 %d 条)" % (log_path, len(rows))).pack(side=tk.BOTTOM, fill=tk.X, padx=10, pady=5)
        except Exception as e:
            messagebox.showerror("错误", "读取下载记录失败：%s" % str(e))

    def _can_bind_tftp(self, port):
        """预检能否绑定UDP指定端口（不用 SO_REUSEADDR，才能真实检测冲突）"""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.bind(('0.0.0.0', port))
            s.close()
            return True, ''
        except Exception as e:
            return False, str(e)

    def _get_udp_port_owners(self, port):
        """查询占用指定 UDP 端口的进程列表，返回 [(pid, image_name), ...]"""
        owners = []
        try:
            out = subprocess.check_output('netstat -ano -p udp', shell=True,
                                          stderr=subprocess.STDOUT).decode('gbk', 'ignore')
            for line in out.splitlines():
                parts = line.split()
                if not parts or parts[0] != 'UDP':
                    continue
                local = parts[1] if len(parts) > 1 else ''
                if local.endswith(':%d' % port):
                    pid = parts[-1]
                    if not pid.isdigit():
                        continue
                    try:
                        tlist = subprocess.check_output(
                            'tasklist /FI "PID eq %s" /NH' % pid, shell=True,
                            stderr=subprocess.STDOUT).decode('gbk', 'ignore').strip()
                        img = tlist.split()[0] if tlist else '?'
                    except Exception:
                        img = '?'
                    owners.append((int(pid), img))
        except Exception:
            pass
        return owners

    def start_tftp(self, auto_admin=True):
        """启动TFTP服务器

        auto_admin: 是否允许在需要时弹出“以管理员重启”提示（组合启动时由调用方统一处理）
        """
        try:
            if self.tftp_running:
                messagebox.showwarning("警告", "TFTP服务器已在运行")
                return

            root = self.tftp_root_var.get().strip()
            try:
                port = int(self.tftp_port_var.get().strip())
            except ValueError:
                messagebox.showerror("错误", "端口必须为整数")
                return
            try:
                blksize = int(self.tftp_blksize_var.get().strip())
                if blksize < 512 or blksize > 1468:
                    messagebox.showerror("错误", "最大协商块大小建议设置在 512-1468 之间，超过 1468 将触发 IP 分片")
                    return
            except ValueError:
                messagebox.showerror("错误", "块大小必须为整数")
                return

            # 自动检测常见的根目录设置错误：指向 scripts 子目录
            root_norm = os.path.normpath(root)
            if os.path.basename(root_norm).lower() == 'scripts':
                parent = os.path.dirname(root_norm)
                has_scripts = os.path.isdir(os.path.join(parent, 'scripts'))
                has_config = os.path.isdir(os.path.join(parent, 'configuration'))
                has_version = os.path.isdir(os.path.join(parent, 'version'))
                if has_scripts and (has_config or has_version):
                    current_bootfile = self.dhcp_bootfile_var.get().strip()
                    suggested_bootfile = 'scripts/ztp_script.py' if current_bootfile in ('ztp_script.py', '') else current_bootfile
                    msg = ("检测到TFTP根目录指向了 scripts 子目录：\n%s\n\n"
                           "这会导致设备无法下载 configuration/ 和 version/ 下的文件。\n"
                           "建议将根目录修正为父目录：\n%s\n"
                           "并将 DHCP option67 启动文件改为：%s\n\n"
                           "是否自动修正？" % (root, parent, suggested_bootfile))
                    if messagebox.askyesno("TFTP根目录检查", msg):
                        root = parent
                        self.tftp_root_var.set(root)
                        self.tftp_root_dir = root
                        if current_bootfile in ('ztp_script.py', ''):
                            self.dhcp_bootfile_var.set(suggested_bootfile)
                            self.dhcp_bootfile = suggested_bootfile
                            self.log_message("DHCP option67 已自动修正为: %s" % suggested_bootfile)

            if not os.path.isdir(root):
                try:
                    os.makedirs(root, exist_ok=True)
                except Exception as e:
                    messagebox.showerror("错误", "TFTP根目录不存在且无法创建：%s" % str(e))
                    return

            ok, err = self._can_bind_tftp(port)
            if not ok:
                owners = self._get_udp_port_owners(port)
                owner_lines = '\n'.join('  PID %-6d - %s' % (pid, img) for pid, img in owners)
                owner_text = ('\n\n当前占用该端口的进程：\n' + owner_lines) if owners else ''
                base_msg = ("无法绑定 UDP %d 端口：%s\n\n"
                            "通常是因为没有管理员权限，或网络上已有其他TFTP服务占用了该端口。%s"
                            % (port, err, owner_text))

                py_owners = [(pid, img) for pid, img in owners
                             if img.lower() in ('python.exe', 'pythonw.exe')]
                if py_owners:
                    kill_msg = base_msg + "\n\n检测到是 Python 进程占用了端口，很可能是之前没关干净的本程序实例。是否强制结束这些进程后重试？"
                    if messagebox.askyesno("端口被占用", kill_msg):
                        for pid, img in py_owners:
                            try:
                                subprocess.call('taskkill /PID %d /F' % pid, shell=True,
                                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                            except Exception:
                                pass
                        time.sleep(0.5)
                        ok, err = self._can_bind_tftp(port)
                        if not ok:
                            messagebox.showerror("无法启动", "结束占用进程后仍无法绑定 UDP %d：%s" % (port, err))
                            return
                        # 端口已释放，继续正常启动流程
                    else:
                        if not is_admin():
                            if auto_admin and messagebox.askyesno("需要管理员权限", base_msg + "\n\n是否现在以管理员身份重启程序？"):
                                self.restart_as_admin()
                            else:
                                messagebox.showerror("无法启动", base_msg)
                            return
                        else:
                            messagebox.showerror("无法启动", base_msg)
                            return
                else:
                    if not is_admin():
                        if auto_admin and messagebox.askyesno("需要管理员权限", base_msg + "\n\n是否现在以管理员身份重启程序？"):
                            self.restart_as_admin()
                        else:
                            messagebox.showerror("无法启动", base_msg)
                        return
                    else:
                        messagebox.showerror("无法启动", base_msg)
                        return

            svc = self.tftp_service
            svc.root_dir = root
            svc.port = port
            svc.max_blksize = blksize
            self.tftp_root_dir = root
            self.tftp_port = port
            self.tftp_blksize = blksize

            if svc.start():
                self.tftp_running = True
                self.tftp_start_button.config(state=tk.DISABLED)
                self.tftp_stop_button.config(state=tk.NORMAL)
                self.tftp_status_var.set("TFTP运行中 - %s:%d" % (svc.host, port))
                self.log_message("TFTP服务器已启动: 根目录=%s 端口=%d 最大协商块=%d" % (root, port, blksize))
                self._schedule_transfer_refresh()
                self.save_config()
                self._refresh_ztp_buttons()
            else:
                messagebox.showerror("错误", "TFTP服务器启动失败（可能已在运行）")
        except Exception as e:
            messagebox.showerror("错误", "启动TFTP失败：%s" % str(e))
            self.log_message("启动TFTP失败: %s" % str(e))

    def stop_tftp(self):
        """停止TFTP服务器"""
        try:
            if not self.tftp_running:
                return
            self.tftp_service.stop()
            self.tftp_running = False
            self.tftp_start_button.config(state=tk.NORMAL)
            self.tftp_stop_button.config(state=tk.DISABLED)
            self.tftp_status_var.set("TFTP未启动")
            if self._transfer_refresh_id is not None:
                self.root.after_cancel(self._transfer_refresh_id)
                self._transfer_refresh_id = None
            self.log_message("TFTP服务器已停止")
            self._refresh_ztp_buttons()
        except Exception as e:
            messagebox.showerror("错误", "停止TFTP失败：%s" % str(e))

    def _refresh_ztp_buttons(self):
        """根据 DHCP/TFTP 运行状态联动“一键启动/停止”按钮的可用性"""
        try:
            if not hasattr(self, 'start_ztp_button'):
                return
            both_running = self.dhcp_running and self.tftp_running
            both_stopped = (not self.dhcp_running) and (not self.tftp_running)
            self.start_ztp_button.config(state=tk.DISABLED if both_running else tk.NORMAL)
            self.stop_ztp_button.config(state=tk.DISABLED if both_stopped else tk.NORMAL)
        except Exception:
            pass

    def _can_manage_ztp_services(self):
        """组合启动前统一做一次管理员权限检测，避免在 DHCP/TFTP 各自流程里重复弹窗
        返回 (need_admin, already_tried_and_returned)
        若需要管理员权限且用户选择重启，则直接发起重启并返回 True（调用方应停止后续操作）。
        """
        if is_admin():
            return False
        try:
            server_ip = self.dhcp_server_ip_var.get().strip()
        except Exception:
            server_ip = self.dhcp_server_ip
        try:
            port = int(self.tftp_port_var.get().strip())
        except Exception:
            port = self.tftp_port
        can_dhcp, _ = self._can_bind_dhcp(server_ip)
        can_tftp, _ = self._can_bind_tftp(port)
        if can_dhcp and can_tftp:
            return False
        msg = ("未以管理员身份运行，而 DHCP/TFTP 需要绑定特权端口（UDP 67/69）。\n\n"
               "是否现在以管理员身份重启程序？")
        if messagebox.askyesno("需要管理员权限", msg):
            self.restart_as_admin()
            return True
        # 用户选择不重启，给出明确提示而非静默退出
        messagebox.showinfo("提示", "未获得管理员权限，无法启动 DHCP/TFTP 服务。\n"
                            "如需使用，请右键“以管理员身份运行”本程序，或点击“以管理员重启”。")
        return True

    def _schedule_transfer_refresh(self):
        """启动TFTP传输进度定时刷新"""
        self.update_transfer_tree()
        self._transfer_refresh_id = self.root.after(500, self._schedule_transfer_refresh)

    def update_transfer_tree(self):
        """刷新监控页TFTP传输实时进度"""
        if not self.tftp_running or self.tftp_service is None:
            return
        # v9.9f：面板可能正处于「弹出到独立窗口」的重建间隙，控件为 None 时直接跳过
        if getattr(self, 'connection_tree', None) is None:
            return
        try:
            with self.tftp_service._lock:
                transfers = list(self.tftp_service.active_transfers.items())
        except Exception:
            return

        def human_size(size):
            size = float(size)
            for unit in ['B', 'KB', 'MB', 'GB']:
                if size < 1024.0:
                    return "%.1f %s" % (size, unit)
                size /= 1024.0
            return "%.1f TB" % size

        def progress_bar(pct, width=10):
            filled = int(width * pct / 100.0)
            return "[%s%s] %d%%" % ('=' * filled, '-' * (width - filled), pct)

        for item in self.connection_tree.get_children():
            self.connection_tree.delete(item)

        now = time.time()
        terminal_statuses = {'完成', '传输中断', '异常', 'OACK失败'}
        keys_to_remove = []
        for key, info in transfers:
            filesize = info.get('filesize', 0)
            sent = info.get('sent', 0)
            pct = int(sent * 100.0 / filesize) if filesize > 0 else 0
            start_time = info.get('start_time', now)
            status = info.get('status', '未知')
            end_time = info.get('end_time')

            # 已结束的任务固定显示完成时的平均速度，避免 100% 后速率还在跳动
            if status in terminal_statuses:
                speed = info.get('final_speed', 0)
                if end_time and now - end_time > 10:
                    keys_to_remove.append(key)
            else:
                elapsed = now - start_time
                speed = sent / elapsed if elapsed > 0 else 0

            self.connection_tree.insert('', tk.END, values=(
                datetime.fromtimestamp(start_time).strftime("%Y-%m-%d %H:%M:%S"),
                info.get('addr', ''),
                info.get('filename', ''),
                str(info.get('blksize', 512)),
                progress_bar(pct),
                "%s / %s" % (human_size(sent), human_size(filesize)),
                "%s/s" % human_size(speed),
                status
            ))

        # 清理已结束超过 10 秒的记录，防止列表无限增长
        if keys_to_remove:
            try:
                with self.tftp_service._lock:
                    for k in keys_to_remove:
                        self.tftp_service.active_transfers.pop(k, None)
            except Exception:
                pass

    def log_message(self, message):
        """记录日志消息"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_entry = "[{}] {}\n".format(timestamp, message)

        # v9.9f：先落内存缓冲 —— 面板在「主界面页签 <-> 独立窗口」之间切换时用它回填
        try:
            buf = self._monitor_get_log_buffer()
            buf.append(log_entry)
            if len(buf) > 1000:
                del buf[:-1000]
        except Exception:
            pass

        # 在监控标签页显示日志（弹出重建间隙 log_text 为 None，跳过即可）
        lt = getattr(self, 'log_text', None)
        if lt is not None:
            try:
                lt.insert(tk.END, log_entry)
                lt.see(tk.END)
                # 限制日志行数
                lines = lt.get("1.0", tk.END).split("\n")
                if len(lines) > 1000:
                    lt.delete("1.0", "100.0")
            except Exception:
                pass

    def _enumerate_nics(self):
        """枚举本机全部网卡 IPv4（含物理/USB/虚拟网卡），返回 [(name, ip), ...]。
        供 update_ip_info 与网卡热插拔轮询共用，避免重复代码。
        """
        ip_entries = []   # [(name, ip), ...]  内含名称用作日志与排序参考
        try:
            if _HAS_PSUTIL and psutil is not None:
                stats = psutil.net_if_stats()
                addrs = psutil.net_if_addrs()
                for name, addr_list in addrs.items():
                    # 过滤掉没启用的接口（DOWN / No-Net）
                    st = stats.get(name)
                    if st is not None and not st.isup:
                        continue
                    for a in addr_list:
                        # 仅保留 IPv4，跳过回环与未指定
                        if getattr(a, 'family', None) != socket.AF_INET:
                            continue
                        ip = getattr(a, 'address', None)
                        if not ip:
                            continue
                        if ip.startswith('127.'):
                            continue
                        if ip in ('0.0.0.0',):
                            continue
                        if not ip_entries.count((name, ip)):
                            ip_entries.append((name, ip))
            else:
                # 回退：用 socket.getaddrinfo 拿主机名对应的 IP（很有限，但至少能跑）
                try:
                    hostname = socket.gethostname()
                    seen = set()
                    for info in socket.getaddrinfo(hostname, None):
                        ip = info[4][0]
                        if ':' in ip or ip.startswith('127.') or ip in seen:
                            continue
                        seen.add(ip)
                        ip_entries.append((hostname, ip))
                except Exception:
                    pass
        except Exception as e:
            self.log_message("枚举本机网卡失败: %s" % str(e))
        return ip_entries

    def update_ip_info(self):
        """更新本机 IP 下拉选项（仅用于 DHCP 服务器 IP 选择）。
        通过 psutil.net_if_addrs() 枚举全部网卡的 IPv4（含物理网卡、
        USB 网卡、VMware/Hyper-V/VPN 等虚拟网卡），并在日志里标注名称。
        若 psutil 不可用，回退到 socket.getaddrinfo；仍拿不到则兜底 127.0.0.1。
        """
        ip_entries = self._enumerate_nics()

        # 整理：物理网卡（常见名称匹配）置顶，其后保持原始顺序
        physical_keys = (
            '以太网', 'ethernet', 'wlan', 'wi-fi', 'wireless',
            '本地连接', 'eth', 'realtek', 'intel', 'killer',
        )
        def _sort_key(entry):
            name = (entry[0] or '').lower()
            prio = 1 if any(k in name for k in physical_keys) else 2
            return (prio, name)
        ip_entries.sort(key=_sort_key)

        ip_list = [ip for (_name, ip) in ip_entries]
        # 兜底必须有 127.0.0.1
        if '127.0.0.1' not in ip_list:
            ip_list.insert(0, '127.0.0.1')
        if not ip_list:
            ip_list = ['127.0.0.1']

        # 仅更新 DHCP 服务器 IP 下拉
        if hasattr(self, 'dhcp_server_ip_cb'):
            self.dhcp_server_ip_cb['values'] = ip_list
            # 优先选物理网卡/非 localhost 的 IP 回填
            picked = None
            for _name, ip in ip_entries:
                if not ip.startswith('127.'):
                    picked = ip
                    break
            if picked is None:
                picked = ip_list[0]
            self.dhcp_server_ip_var.set(picked)

        # 日志：展示每个 IP 对应的网卡名（远超 16.8 个字符宽度时会换行）
        if ip_entries:
            pretty = ', '.join('{}({})'.format(n or '?', ip) for n, ip in ip_entries[:12])
            more = '…共 %d 个' % len(ip_entries) if len(ip_entries) > 12 else ''
            self.log_message("检测到本机网卡 %d 个: %s%s" % (
                len(ip_entries), pretty, (' ' + more) if more else ''))
        else:
            self.log_message("未识别到可用网卡，已退回到 127.0.0.1")

    # ---------- 网卡热插拔：自动轮询 + 手动刷新 ----------
    def _nic_set_signature(self):
        """返回当前网卡集合的不可变指纹（用于检测插拔变化）。"""
        return frozenset(self._enumerate_nics())

    def _nic_poll_tick(self):
        """后台定时比对网卡集合，仅在变化时刷新 DHCP IP 下拉并提示。"""
        try:
            cur = self._nic_set_signature()
            if cur != getattr(self, '_nic_baseline', None):
                self._nic_baseline = cur
                self.update_ip_info()
                self.log_message("检测到网卡变化，已自动刷新本机 IP 列表")
        except Exception as e:
            self.log_message("网卡轮询异常: %s" % str(e))
        # 继续下一轮（每 5 秒）
        self._nic_timer = self.root.after(5000, self._nic_poll_tick)

    def start_nic_poll(self):
        """启动网卡热插拔轮询（只启动一次）。"""
        if getattr(self, '_nic_timer', None) is not None:
            return
        self._nic_baseline = self._nic_set_signature()
        self._nic_timer = self.root.after(5000, self._nic_poll_tick)

    def _manual_nic_refresh(self):
        """手动刷新网卡（设备管理页「刷新网卡」按钮）：立即重扫并重置基线。"""
        self._nic_baseline = self._nic_set_signature()
        self.update_ip_info()
        self.log_message("已手动刷新本机网卡/IP 列表")
    
    def log_connection(self, client_ip, requested_file):
        """记录设备连接"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # 记录到连接树（弹出重建间隙为 None，跳过）
        ct = getattr(self, 'connection_tree', None)
        if ct is not None:
            try:
                ct.insert("", 0, values=(
                    timestamp,
                    client_ip,
                    requested_file,
                    "成功"
                ))
                # 限制记录数量
                children = ct.get_children()
                if len(children) > 100:
                    ct.delete(children[-1])
            except Exception:
                pass

        # 记录到日志
        self.log_message("设备访问: {} -> {}".format(client_ip, requested_file))

    def get_model_names(self):
        """获取所有设备型号名称"""
        if hasattr(self, 'device_models'):
            return list(self.device_models.keys())
        return []
    
    def create_device_tab(self, parent=None):
        if parent is None:
            parent = self.content_area
        device_frame = ttk.Frame(parent)
        device_frame.pack(fill=tk.BOTH, expand=True)

        # 设备列表
        list_frame = ttk.LabelFrame(device_frame, text="设备列表")
        list_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # 创建Treeview
        columns = ("序号", "设备名称", "SN序列号", "设备型号", "版本文件", "配置文件", "补丁文件", "状态")
        self.device_tree = ttk.Treeview(list_frame, columns=columns, show="headings", height=15)
        enable_zebra(self.device_tree)
        
        for col in columns:
            self.device_tree.heading(col, text=col)
            if col == "序号":
                self.device_tree.column(col, width=52, anchor="center")
            elif col == "状态":
                self.device_tree.column(col, width=110, anchor="center")
            else:
                self.device_tree.column(col, width=150)

        # 状态行着色（与 derive_device_status 的返回一一对应）
        self.device_tree.tag_configure('st_wait', foreground='#64748B')
        self.device_tree.tag_configure('st_pulled', foreground='#185FA5')
        self.device_tree.tag_configure('st_upgrading', foreground='#BA7517')
        self.device_tree.tag_configure('st_done', foreground='#3B6D11')
        self.device_tree.tag_configure('st_fail', foreground='#A32D2D')

        # 顶部工具栏：设备搜索（实时过滤） + 网卡手动刷新
        self.device_search_var = tk.StringVar()
        self._device_filter = ''
        # 会话起始时间：设备"传输失败"状态只统计本会话开始之后的失败记录，
        # 历史日志里的旧失败（前几次部署遗留）不再计入，避免"刚加进来的设备就显示传输失败"。
        self._session_start = datetime.now()
        dev_toolbar = ttk.Frame(list_frame)
        dev_toolbar.pack(side=tk.TOP, fill=tk.X, padx=2, pady=(2, 4))
        ttk.Label(dev_toolbar, text="搜索:").pack(side=tk.LEFT, padx=(2, 2))
        search_entry = ttk.Entry(dev_toolbar, textvariable=self.device_search_var, width=26)
        search_entry.pack(side=tk.LEFT, padx=(0, 4))
        search_entry.bind('<KeyRelease>', lambda e: self._apply_device_filter())
        ttk.Button(dev_toolbar, text="清空", command=lambda: (self.device_search_var.set(''), self._apply_device_filter())).pack(side=tk.LEFT, padx=2)
        ttk.Button(dev_toolbar, text="刷新网卡", command=self._manual_nic_refresh).pack(side=tk.LEFT, padx=2)
        ttk.Label(dev_toolbar, text="(按设备名/SN/型号/配置文件实时过滤)", foreground='#5F5E5A').pack(side=tk.LEFT, padx=6)

        # 状态汇总（位于列表底部）
        self.device_status_summary_var = tk.StringVar(value="已下发 0 · 升级中 0 · 已拉取 0 · 失败 0 · 待开局 0")
        ttk.Label(list_frame, textvariable=self.device_status_summary_var, foreground='#5F5E5A').pack(side=tk.BOTTOM, fill=tk.X, padx=5, pady=(0, 2))
        
        # 滚动条
        device_scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.device_tree.yview)
        self.device_tree.config(yscrollcommand=device_scrollbar.set)
        
        self.device_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        device_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        # 按钮区域
        button_frame = ttk.Frame(device_frame)
        button_frame.pack(fill=tk.X, padx=5, pady=5)
        
        ttk.Button(button_frame, text="添加设备", command=self.add_device).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="编辑设备", command=self.edit_device).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="删除设备", style="Danger.TButton", command=self.delete_device).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="批量删除", style="Danger.TButton", command=self.batch_delete_devices).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="批量导入", command=self.import_devices_from_file).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="加载模板", command=self.load_template_devices).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="粘贴SN批量建", command=self.paste_sn_add_devices).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="导出设备", command=self.export_devices_to_file).pack(side=tk.LEFT, padx=5)
        ttk.Separator(button_frame, orient=tk.VERTICAL).pack(side=tk.LEFT, padx=8, fill=tk.Y)
        ttk.Button(button_frame, text="保存配置", style="Primary.TButton", command=self.save_config_with_feedback).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="清空已下发标记", style="Danger.TButton", command=self.clear_deployed_markers).pack(side=tk.LEFT, padx=5)
    
    def add_device(self):
        """添加新设备"""
        dialog = DeviceDialog(self.root, "添加设备", app_instance=self)
        if dialog.result:
            device_name = dialog.result["device_name"]
            if device_name in self.devices:
                messagebox.showerror("错误", "设备名称已存在！")
                return
            
            self.devices[device_name] = dialog.result
            self.update_device_list()
            self.update_script_device_list()
            self.log_message("已添加设备: {}".format(device_name))
            self.prompt_regenerate_after_change("已添加设备: {}".format(device_name))
    
    def edit_device(self):
        """编辑设备"""
        selection = self.device_tree.selection()
        if not selection:
            messagebox.showwarning("警告", "请选择要编辑的设备！")
            return
        
        item = selection[0]
        device_name = self.device_tree.item(item, "values")[1]
        
        device_data = self.devices.get(device_name, {
            "device_name": device_name,
            "sn": "",
            "model": "",
            "version_file": "",
            "config_file": "",
            "patch_file": ""
        })
        
        dialog = DeviceDialog(self.root, "编辑设备", device_data, app_instance=self)
        if dialog.result:
            new_device_name = dialog.result["device_name"]
            if new_device_name != device_name and new_device_name in self.devices:
                messagebox.showerror("错误", "新设备名称已存在！")
                return
            
            # 如果设备名称改变，删除旧的
            if new_device_name != device_name:
                del self.devices[device_name]
            
            self.devices[new_device_name] = dialog.result
            self.update_device_list()
            self.update_script_device_list()
            self.log_message("已更新设备: {}".format(new_device_name))
            self.prompt_regenerate_after_change("已更新设备: {}".format(new_device_name))
    
    def delete_device(self):
        """删除设备"""
        selection = self.device_tree.selection()
        if not selection:
            messagebox.showwarning("警告", "请选择要删除的设备！")
            return
        
        item = selection[0]
        device_name = self.device_tree.item(item, "values")[1]
        
        if messagebox.askyesno("确认删除", "确定要删除设备 '{}' 吗？".format(device_name)):
            # 先取 SN：删除设备同时清理该 SN 的传输记录与 end_*.cfg，
            # 否则历史记录会让重加的同 SN 设备状态残留「已拉取配置」。
            sn = ''
            dev = self.devices.get(device_name, {})
            if isinstance(dev, dict):
                sn = str(dev.get('sn', '') or '')
            del self.devices[device_name]
            self.update_device_list()
            self.update_script_device_list()
            if sn:
                self._archive_transfer_log_for_sns([sn])
                self._restore_end_cfg_for_sn(sn)   # v9.8b：回滚而非删除，配置不丢
                self._auto_recall_purge_sns([sn])
            self.log_message("已删除设备: {}".format(device_name))
            try:
                self.refresh_device_statuses()
            except Exception:
                pass
            self.prompt_regenerate_after_change("已删除设备: {}".format(device_name))

    def batch_delete_devices(self):
        """批量删除选中的设备（支持 Ctrl/Shift 多选）"""
        selection = self.device_tree.selection()
        if not selection:
            messagebox.showwarning("警告", "请先在设备列表中选择要删除的设备！")
            return

        device_names = []
        for item in selection:
            values = self.device_tree.item(item, "values")
            if values:
                device_names.append(values[1])

        if not device_names:
            return

        count = len(device_names)
        preview = "\n".join(device_names[:10])
        if count > 10:
            preview += "\n... 等共 {} 台设备".format(count)

        if messagebox.askyesno("确认批量删除", "确定要删除以下 {} 台设备吗？\n\n{}".format(count, preview)):
            deleted = 0
            skipped = 0
            sn_list = []
            for name in device_names:
                if name in self.devices:
                    dev = self.devices[name]
                    if isinstance(dev, dict):
                        sn = str(dev.get('sn', '') or '')
                        if sn:
                            sn_list.append(sn)
                    del self.devices[name]
                    deleted += 1
                else:
                    skipped += 1
            # 联动清理所有被删设备的传输记录，并把 end_*.cfg 回滚为可下发状态（不删除）
            if sn_list:
                self._archive_transfer_log_for_sns(sn_list)
                restored, cfg_archived = self._restore_end_cfg_files(sn_list)
                if restored or cfg_archived:
                    self.log_message("配置回滚 {} 个、归档 {} 个（end_ 已还原为可下发状态，未删除）".format(
                        restored, cfg_archived))
                self._auto_recall_purge_sns(sn_list)
            self.update_device_list()
            self.update_script_device_list()
            self.log_message("已批量删除设备: {} 台，跳过 {} 台".format(deleted, skipped))
            try:
                self.refresh_device_statuses()
            except Exception:
                pass
            messagebox.showinfo("删除完成", "成功删除 {} 台设备".format(deleted))
            self.prompt_regenerate_after_change("已批量删除 {} 台设备".format(deleted))

    def prompt_regenerate_after_change(self, change_desc):
        """型号/设备配置变更后自动重新生成统一脚本（不再弹窗询问/等待确认）"""
        try:
            if not getattr(self, 'devices', None):
                return
            import re
            m = re.search(r'(\d+)\s*台', str(change_desc))
            n = m.group(1) if m else '若干'
            self.regenerate_unified_script_now()
            self.log_message("本次共添加 {} 台设备".format(n))
        except Exception as e:
            self.log_message("自动重新生成脚本失败: {}".format(e))

    def regenerate_unified_script_now(self):
        """立即重新生成统一脚本（与「生成统一脚本」按钮逻辑一致）"""
        try:
            from ztp_script_integration import create_unified_script_content
        except ImportError as e:
            self.log_message("无法导入 create_unified_script_content: {}".format(e))
            return
        server_ip = self._get_tftp_server_ip()
        config_dir = ZTP_TFTP_CONFIG_SUBDIR  # 固定为相对子目录名，切勿改用 self.config_dir_var（绝对路径）
        cfg = {"devices": getattr(self, 'devices', {}), "device_models": getattr(self, 'device_models', {})}
        if not cfg["devices"]:
            self.log_message("尚未录入任何设备，跳过重新生成")
            return
        try:
            content = create_unified_script_content(cfg, server_ip, config_dir)
        except Exception as e:
            self.log_message("生成统一脚本失败: {}".format(e))
            return
        try:
            out_dir = os.path.join(self.tftp_root_dir, "scripts")
            if not os.path.isdir(out_dir):
                os.makedirs(out_dir)
            out_path = os.path.join(out_dir, "ztp_script.py")
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(content)
            self.log_message("已重新生成统一多设备脚本(单文件): {}".format(out_path))
            self._write_script_meta(server_ip, content, "统一脚本（自动重生成）")
            if hasattr(self, 'script_text'):
                self.script_text.delete(1.0, tk.END)
                self.script_text.insert(1.0, content)
        except Exception as e:
            self.log_message("写出统一脚本失败: {}".format(e))



    def update_device_list(self):
        """更新设备列表显示（含每台设备的开局状态列）"""
        # 清空现有项目
        for item in self.device_tree.get_children():
            self.device_tree.delete(item)

        # 一次性读入 TFTP 传输日志索引，避免逐设备重复扫描
        try:
            _tx_index = self._load_transfer_index()
        except Exception:
            _tx_index = {}

        # 添加设备到列表（空/NaN 统一显示为空字符串）；支持搜索过滤
        kw = (getattr(self, '_device_filter', '') or '').strip().lower()
        shown = 0
        for device_name, device_info in self.devices.items():
            if kw:
                fields = [
                    device_name,
                    device_info.get("sn", ""),
                    device_info.get("model", ""),
                    _format_field(device_info.get("version_file", "")),
                    _format_field(device_info.get("config_file", "")),
                    _format_field(device_info.get("patch_file", "")),
                ]
                search_text = ' '.join(str(f) for f in fields).lower()
                if kw not in search_text:
                    continue
            shown += 1
            sn = device_info.get("sn", "")
            status = self.derive_device_status(sn, _tx_index)
            self.device_tree.insert("", tk.END, values=(
                shown,
                device_name,
                sn,
                device_info.get("model", ""),
                _format_field(device_info.get("version_file", "")),
                _format_field(device_info.get("config_file", "")),
                _format_field(device_info.get("patch_file", "")),
                status
            ), tags=(self._status_tag(status),))

        # 同步更新脚本设备列表
        self.update_script_device_list()
        # 刷新状态汇总
        try:
            self._refresh_summary_from_tree()
        except Exception:
            pass

    def _apply_device_filter(self):
        """搜索框实时过滤设备列表（按设备名/SN/型号/配置文件任意字段）。"""
        self._device_filter = (self.device_search_var.get() if hasattr(self, 'device_search_var') else '').strip().lower()
        self.update_device_list()

    # ---------- 设备开局状态（Phase 1：基于 TFTP 拉取信号推导，无需改 ZTP 脚本） ----------
    def _normalize_sn(self, sn):
        """SN 归一化：大写 + 去冒号/破折号（与传输日志解析保持一致）。"""
        return str(sn or '').upper().replace(':', '').replace('-', '')

    def _archive_transfer_log_for_sns(self, sn_norms=None):
        """把 tftp_transfers.log 里指定 SN 的记录行归档到
        logs/tftp_transfers_archive/<时间戳>_<SN>.log，主日志重写为剩余行。

        用途：删除设备 / 清空已下发标记后，设备状态不再被历史传输记录
        判定为「已拉取配置 / 升级中」，重新开局回到干净的「待开局」。

        sn_norms：SN 列表（原始形态即可，内部归一化）；None 表示归档全部。
        返回归档的行数；主日志不存在时返回 0（安全，不报错）。
        安全策略：先写归档文件成功，再重写主日志；归档失败则主日志不动。
        """
        if not getattr(self, 'tftp_root_dir', None):
            return 0
        log_path = os.path.join(self.tftp_root_dir, 'logs', 'tftp_transfers.log')
        if not os.path.isfile(log_path):
            return 0
        target = None
        if sn_norms is not None:
            target = set(self._normalize_sn(s) for s in sn_norms if self._normalize_sn(s))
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
            self.log_message("读取传输日志失败: {}".format(e))
            return 0
        if not archived_by_sn:
            return 0
        # 1) 先写归档文件（每 SN 一个，含时间戳），失败则整体放弃，主日志不动
        try:
            ts = datetime.now().strftime('%Y%m%d_%H%M%S')
            arc_dir = os.path.join(self.tftp_root_dir, 'logs', 'tftp_transfers_archive')
            os.makedirs(arc_dir, exist_ok=True)
            for sn_norm, lines in archived_by_sn.items():
                arc_path = os.path.join(arc_dir, '{}_{}.log'.format(ts, sn_norm))
                with open(arc_path, 'w', encoding='utf-8') as f:
                    f.write('\n'.join(lines) + '\n')
        except Exception as e:
            self.log_message("归档传输日志失败(写归档文件): {}".format(e))
            return 0
        # 2) 归档成功后再重写主日志（仅保留未归档行）
        try:
            with open(log_path, 'w', encoding='utf-8') as f:
                if kept:
                    f.write('\n'.join(kept) + '\n')
        except Exception as e:
            self.log_message("归档后重写传输日志失败: {}".format(e))
            return 0
        total = sum(len(v) for v in archived_by_sn.values())
        self.log_message("已归档传输记录 {} 条（SN: {}）".format(
            total, ', '.join(sorted(archived_by_sn.keys()))))
        return total

    def _end_cfg_dirs(self):
        """所有可能存放下发配置的目录（与清空标记 / 删除设备三处逻辑保持一致）。"""
        return [os.path.join(self.tftp_root_dir, 'configuration'), self.config_dir,
                os.path.join(self.tftp_root_dir, '配置文件'), os.path.join(self.tftp_root_dir, 'config')]

    def _restore_end_cfg_files(self, sn_norms=None):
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
            targets = set(self._normalize_sn(s) for s in sn_norms if s)
        restored = archived = 0
        for d in self._end_cfg_dirs():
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
                if targets is not None and self._normalize_sn(rest) not in targets:
                    continue
                src = os.path.join(d, fn)
                dst = os.path.join(d, rest + '.cfg')
                if not os.path.exists(dst):
                    try:
                        os.rename(src, dst)
                        restored += 1
                    except Exception as e:
                        self.log_message("回滚 {} 失败: {}".format(fn, e))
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
                        self.log_message("归档 {} 失败: {}".format(fn, e))
        return restored, archived

    def _restore_end_cfg_for_sn(self, sn_norm):
        """删除设备 / 清空标记时：把该 SN 的 end_ 配置回滚为可下发状态（不删除）。

        返回处理数量（回滚 + 归档）。替代原 _delete_end_cfg_for_sn（会永久删配置）。
        """
        if not sn_norm:
            return 0
        restored, archived = self._restore_end_cfg_files([sn_norm])
        if restored or archived:
            self.log_message("配置回滚 {} 个、归档 {} 个（end_ 已还原为可下发状态，未删除）".format(
                restored, archived))
        return restored + archived

    def _load_transfer_index(self):
        """读取 tftp_transfers.log 一次，构建 sn(规范化) -> 传输索引。

        每个 SN 记录：
          cfg_done / ipe_done / failed : 历史是否出现过对应成功/失败
          failed_ts  : 最近一次失败的时间戳（用于判断是否为"本会话内"的新失败）
        时间戳格式为 'YYYY-MM-DD HH:MM:SS'，可直接按字符串比较先后顺序。
        """
        index = {}
        if not getattr(self, 'tftp_root_dir', None):
            return index
        log_path = os.path.join(self.tftp_root_dir, 'logs', 'tftp_transfers.log')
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
            self.log_message("读取传输日志失败: {}".format(e))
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
        for d in (os.path.join(self.tftp_root_dir, 'configuration'), self.config_dir,
                  os.path.join(self.tftp_root_dir, '配置文件'), os.path.join(self.tftp_root_dir, 'config')):
            if d and os.path.isdir(d) and os.path.isfile(os.path.join(d, 'end_' + sn_norm + '.cfg')):
                return '已下发配置'
        if index is None:
            index = self._load_transfer_index()
        e = index.get(sn_norm)
        if e:
            if e['ipe_done']:
                return '升级中'
            if e['cfg_done']:
                return '已拉取配置'
            if e['failed']:
                # 只有"本会话开始之后"发生的失败才显示为"传输失败"；
                # 历史旧失败（前几次部署遗留）不计入，避免刚加进来的设备误报失败。
                session_start = getattr(self, '_session_start', None)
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

    def _status_tag(self, status):
        """状态文案 -> Treeview 行 tag（对应 create_device_tab 中的 tag_configure 配色）。"""
        return {
            '待开局': 'st_wait',
            '已拉取配置': 'st_pulled',
            '升级中': 'st_upgrading',
            '已下发配置': 'st_done',
            '传输失败': 'st_fail',
        }.get(status, 'st_wait')

    def _refresh_summary_from_tree(self):
        """根据当前设备列表行统计各状态数量并刷新汇总标签。"""
        counts = {'待开局': 0, '已拉取配置': 0, '升级中': 0, '已下发配置': 0, '传输失败': 0}
        try:
            for item in self.device_tree.get_children():
                vals = self.device_tree.item(item, 'values')
                if vals and len(vals) >= 8:
                    counts[vals[7]] = counts.get(vals[7], 0) + 1
        except Exception:
            pass
        if hasattr(self, 'device_status_summary_var'):
            self.device_status_summary_var.set(
                "已下发 {已下发配置} · 升级中 {升级中} · 已拉取 {已拉取配置} · 失败 {传输失败} · 待开局 {待开局}".format(**counts))

    def refresh_device_statuses(self):
        """每 3 秒刷新设备状态列与汇总（不重建整表，保留选中/滚动）。"""
        # B 档：全局服务状态胶囊同步（必须在 device_tree 守卫 return 之前）
        try:
            if getattr(self, '_nav_tftp_status_var', None) is not None:
                self._nav_tftp_status_var.set('TFTP 运行中' if self.tftp_running else 'TFTP 未启动')
                self._nav_dhcp_status_var.set('DHCP 运行中' if self.dhcp_running else 'DHCP 未启动')
        except Exception:
            pass
        try:
            if not getattr(self, 'device_tree', None):
                return
            index = self._load_transfer_index()
            # v9.9e：同一个 3 秒节拍顺带刷新「下发监控」看板（复用同一份索引，不重复读盘）
            self.refresh_dispatch_board(index)
            for item in self.device_tree.get_children():
                vals = self.device_tree.item(item, 'values')
                if not vals or len(vals) < 8:
                    continue
                sn = vals[2]
                status = self.derive_device_status(sn, index)
                self.device_tree.set(item, '状态', status)
                self.device_tree.item(item, tags=(self._status_tag(status),))
            self._refresh_summary_from_tree()
        except Exception as e:
            self.log_message("刷新设备状态失败: {}".format(e))
        finally:
            self._status_timer = self.root.after(3000, self.refresh_device_statuses)

    def start_status_refresh(self):
        """启动状态自动刷新定时器（只启动一次）。"""
        try:
            if getattr(self, '_status_timer', None) is not None:
                return
            self._status_timer = self.root.after(3000, self.refresh_device_statuses)
        except Exception:
            pass

    def refresh_dispatch_board(self, index=None):
        """刷新「下发监控」页的设备下发状态看板（增量更新，保留选中/滚动）。

        v9.9e 新增：与「设备」页共用 derive_device_status / _load_transfer_index，
        两处状态口径完全一致（同一份传输日志、同一套"仅本会话失败"过滤规则）。
        """
        tree = getattr(self, 'dispatch_tree', None)
        if tree is None:
            return
        try:
            if index is None:
                index = self._load_transfer_index()
            ips = getattr(self, 'recall_ips', {}) or {}
            rows = getattr(self, '_dispatch_rows', None)
            if rows is None:
                rows = {}
                self._dispatch_rows = rows
            counts = {'待开局': 0, '已拉取配置': 0, '升级中': 0, '已下发配置': 0, '传输失败': 0}
            seen = set()
            for device_name, info in self.devices.items():
                info = info or {}
                sn = str(info.get('sn', '') or '')
                status = self.derive_device_status(sn, index)
                sn_norm = sn.upper().replace(':', '').replace('-', '')
                entry = index.get(sn_norm) if sn_norm else None
                ts = (entry.get('last_ts', '') if entry else '') or ''
                vals = (device_name, sn, ips.get(device_name, '') or '',
                        status, _format_field(info.get('config_file', '')), ts)
                item = rows.get(device_name)
                if item is not None and tree.exists(item):
                    tree.item(item, values=vals, tags=(self._status_tag(status),))
                else:
                    item = tree.insert('', tk.END, values=vals, tags=(self._status_tag(status),))
                    rows[device_name] = item
                seen.add(device_name)
                counts[status] = counts.get(status, 0) + 1
            # 设备被删除后，看板上的对应行一并移除
            for name in list(rows.keys()):
                if name not in seen:
                    item = rows.pop(name)
                    if tree.exists(item):
                        tree.delete(item)
            if getattr(self, 'dispatch_summary_var', None) is not None:
                self.dispatch_summary_var.set(
                    "已下发 {已下发配置} · 升级中 {升级中} · 已拉取 {已拉取配置} · 失败 {传输失败} · 待开局 {待开局}".format(**counts))
        except Exception as e:
            try:
                self.log_message("刷新下发看板失败: {}".format(e))
            except Exception:
                pass

    def _on_dispatch_row_double_click(self, event=None):
        """双击下发看板某行 -> 跳「设备」页并选中同名设备（接着改配置/删除都方便）。"""
        try:
            tree = getattr(self, 'dispatch_tree', None)
            if tree is None:
                return
            sel = tree.selection()
            if not sel:
                return
            device_name = str(tree.item(sel[0], 'values')[0])
            self._show_nav('device')
            # v9.9f：独立窗口模式下把主窗口提到前面，否则跳转结果看不见
            try:
                self.root.deiconify()
                self.root.lift()
            except Exception:
                pass
            target = None
            for item in self.device_tree.get_children():
                vals = self.device_tree.item(item, 'values')
                if vals and len(vals) > 1 and str(vals[1]) == device_name:
                    target = item
                    break
            if target is not None:
                self.device_tree.selection_set(target)
                self.device_tree.focus(target)
                self.device_tree.see(target)
        except Exception as e:
            try:
                self.log_message("看板跳转设备页失败: {}".format(e))
            except Exception:
                pass

    def clear_deployed_markers(self):
        """删除各配置目录下的 end_*.cfg，便于新一轮开局从干净的「待开局」开始。

        同时重置会话起始时间：清空标记 = 开启新一轮部署尝试，
        之后的失败才会重新计入「传输失败」状态。
        v7 增强：一并归档 tftp_transfers.log 里的全部传输记录 —— 只删
        end_*.cfg 不够，log 里的 cfg_done 历史会让设备状态残留
        「已拉取配置 / 升级中」，无法回到「待开局」。
        """
        # 重置部署周期起点：清空后发生的失败才视为本轮失败
        try:
            self._session_start = datetime.now()
        except Exception:
            pass
        # v9.8b：end_<原名>.cfg 是原始配置的唯一副本（os.rename 得来），
        # 必须回滚成原名（冲突则归档到 _archive_end），绝不 os.remove。
        restored, cfg_archived = self._restore_end_cfg_files(None)
        log_archived = self._archive_transfer_log_for_sns(None)   # 归档全部传输记录
        # 自动回采状态同步置全新（新一轮部署：已成功/失败标记全部清空）
        try:
            self._auto_recall_purge_sns(None)
        except Exception:
            pass
        self.log_message("已清空已下发标记：配置回滚 {} 个、配置归档 {} 个、传输记录归档 {} 条".format(
            restored, cfg_archived, log_archived))
        try:
            self.refresh_device_statuses()
        except Exception:
            pass

    def create_model_tab(self, parent=None):
        if parent is None:
            parent = self.content_area
        model_frame = ttk.Frame(parent)
        model_frame.pack(fill=tk.BOTH, expand=True)
        
        # 型号模板列表
        template_frame = ttk.LabelFrame(model_frame, text="设备型号模板")
        template_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # 创建Treeview
        model_columns = ("序号", "型号名称", "系列", "默认版本文件", "升级命令", "升级+补丁命令", "重启命令", "默认补丁文件", "补丁命令", "提交命令")
        self.model_tree = ttk.Treeview(template_frame, columns=model_columns, show="headings", height=12)
        enable_zebra(self.model_tree)
        
        for col in model_columns:
            self.model_tree.heading(col, text=col)
            if col == "序号":
                self.model_tree.column(col, width=52, anchor="center")
            elif col == "升级+补丁命令":
                self.model_tree.column(col, width=280)
            elif col in ["升级命令", "补丁命令"]:
                self.model_tree.column(col, width=200)
            elif col in ["默认版本文件", "默认补丁文件"]:
                self.model_tree.column(col, width=180)
            elif col in ["重启命令", "提交命令"]:
                self.model_tree.column(col, width=110)
            else:
                self.model_tree.column(col, width=120)
        
        # 滚动条
        model_scrollbar = ttk.Scrollbar(template_frame, orient=tk.VERTICAL, command=self.model_tree.yview)
        self.model_tree.config(yscrollcommand=model_scrollbar.set)
        
        self.model_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        model_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # 数据源提示：明确型号数据来自哪个文件
        src_frame = ttk.Frame(model_frame)
        src_frame.pack(fill=tk.X, padx=5, pady=(0, 0))
        ttk.Label(src_frame, text="数据来源：%s  （外部修改该文件后，点『刷新』重新加载）" % self.config_file).pack(side=tk.LEFT)
        
        # 按钮区域
        model_button_frame = ttk.Frame(model_frame)
        model_button_frame.pack(fill=tk.X, padx=5, pady=5)
        
        ttk.Button(model_button_frame, text="添加型号", command=self.add_model).pack(side=tk.LEFT, padx=5)
        ttk.Button(model_button_frame, text="编辑型号", command=self.edit_model).pack(side=tk.LEFT, padx=5)
        ttk.Button(model_button_frame, text="删除型号", style="Danger.TButton", command=self.delete_model).pack(side=tk.LEFT, padx=5)
        ttk.Button(model_button_frame, text="批量删除", style="Danger.TButton", command=self.batch_delete_models).pack(side=tk.LEFT, padx=5)
        ttk.Button(model_button_frame, text="批量导入", command=self.import_models_from_file).pack(side=tk.LEFT, padx=5)
        ttk.Button(model_button_frame, text="导出型号", command=self.export_models_to_file).pack(side=tk.LEFT, padx=5)
        ttk.Separator(model_button_frame, orient=tk.VERTICAL).pack(side=tk.LEFT, padx=8, fill=tk.Y)
        ttk.Button(model_button_frame, text="刷新", command=self.refresh_models_from_file).pack(side=tk.LEFT, padx=5)
        ttk.Button(model_button_frame, text="保存配置", style="Primary.TButton", command=self.save_config_with_feedback).pack(side=tk.LEFT, padx=5)
        
        # 预设型号说明
        info_frame = ttk.LabelFrame(model_frame, text="说明")
        info_frame.pack(fill=tk.X, padx=5, pady=5)
        
        info_text = tk.Text(info_frame, height=4, wrap=tk.WORD)
        info_text.pack(fill=tk.X, padx=5, pady=5)
        info_text.insert(tk.END, "设备型号管理功能说明：\n"
                                "1. 添加新的设备型号模板，包括升级命令和重启命令\n"
                                "2. 编辑现有型号的配置参数\n"
                                "3. 导入/导出型号配置，便于批量管理")
        info_text.config(state=tk.DISABLED)
        
        # 初始化预设型号
        self.init_default_models()
    
    def init_default_models(self):
        """初始化默认设备型号模板"""
        # 初始化设备型号字典
        if not hasattr(self, 'device_models'):
            # 命令统一使用 {ipe}/{patch} 占位符，生成脚本时按实际文件名填充。
            # 不同型号(交换机/防火墙)命令不同、介质不同(flash:/ 与 cfa0:/)，均在此按型号配置。
            self.device_models = {
                "H3C S5560": {
                    "series": "H3C",
                    "default_version": "s5560-cmw710-boot-r6555p01.bin",
                    "upgrade_command": "boot-loader file flash:/{ipe} main",
                    "upgrade_with_patch_command": "boot-loader file flash:/{ipe} patch flash:/{patch} main",
                    "reboot_command": "reboot force",
                    "default_patch": "s5560-cmw710-system-patch-r6555p01hs01.bin",
                    "patch_command": "install activate patch flash:/{patch} all main",
                    "commit_command": "install commit"
                },
                "H3C S5130": {
                    "series": "H3C",
                    "default_version": "s5130-cmw710-boot-r3507p09.bin",
                    "upgrade_command": "boot-loader file flash:/{ipe} main",
                    "upgrade_with_patch_command": "boot-loader file flash:/{ipe} patch flash:/{patch} main",
                    "reboot_command": "reboot force",
                    "default_patch": "s5130-cmw710-system-patch-r3507p09hs01.bin",
                    "patch_command": "install activate patch flash:/{patch} all main",
                    "commit_command": "install commit"
                },

                "H3C S6800G": {
                    "series": "H3C",
                    "default_version": "S6800G-CMW710-R8307P60.ipe",
                    "upgrade_command": "boot-loader file flash:/{ipe} all main",
                    "upgrade_with_patch_command": "boot-loader file flash:/{ipe} patch flash:/{patch} all main",
                    "reboot_command": "reboot force",
                    "default_patch": "s6800g-cmw710-system-patch-r8307p60hs01.bin",
                    "patch_command": "install activate patch flash:/{patch} all main",
                    "commit_command": "install commit"
                },

                # 防火墙示例: 介质为 cfa0:/，命令与交换机不同，按型号独立配置
                "H3C F5000": {
                    "series": "H3C",
                    "default_version": "F5000-CMW710-R9333P21.ipe",
                    "upgrade_command": "boot-loader file cfa0:/{ipe} all main",
                    "upgrade_with_patch_command": "boot-loader file cfa0:/{ipe} patch cfa0:/{patch} all main",
                    "reboot_command": "reboot force",
                    "default_patch": "",
                    "patch_command": "install activate patch cfa0:/{patch} all main",
                    "commit_command": "install commit"
                }
            }
        
        # 更新型号列表显示
        self.update_model_list()
    
    def update_model_list(self):
        """更新设备型号列表显示"""
        # 清空现有项目
        for item in self.model_tree.get_children():
            self.model_tree.delete(item)
        
        # 添加设备型号
        for idx, (model_name, model_info) in enumerate(self.device_models.items(), 1):
            self.model_tree.insert("", tk.END, values=(
                idx,
                model_name,
                _format_field(model_info.get("series", "")),
                _format_field(model_info.get("default_version", "")),
                _format_field(model_info.get("upgrade_command", "")),
                _format_field(model_info.get("upgrade_with_patch_command", "")),
                _format_field(model_info.get("reboot_command", "")),
                _format_field(model_info.get("default_patch", "")),
                _format_field(model_info.get("patch_command", "")),
                _format_field(model_info.get("commit_command", ""))
            ))
    
    def refresh_models_from_file(self):
        """从 ztp_config.json 重新加载型号数据（外部修改文件后点此刷新前端）

        这是『文件为唯一真相源』闭环的一环：
        - 打开自动加载：__init__ 里 load_config() 已读取本文件
        - 外部改文件 -> 点『刷新』重新加载
        - 前端改信息 -> 点『保存配置』写回本文件
        """
        try:
            if not os.path.exists(self.config_file):
                messagebox.showwarning("提示", "未找到配置文件：\n%s" % self.config_file)
                return
            with open(self.config_file, 'r', encoding='utf-8') as f:
                config = json.load(f)
            models = config.get('device_models', {})
            # 统一清理空值，避免写入 nan/None 等字符串
            for model_info in models.values():
                for key in ('series', 'default_version', 'upgrade_command',
                            'upgrade_with_patch_command', 'reboot_command',
                            'default_patch', 'patch_command', 'commit_command'):
                    if key in model_info:
                        model_info[key] = _format_field(model_info[key])
            self.device_models = models
            self.update_model_list()
            self.log_message("型号数据已从 %s 重新加载（%d 个型号）" % (self.config_file, len(models)))
        except Exception as e:
            messagebox.showerror("刷新失败", "读取配置文件失败：%s" % str(e))
    
    def add_model(self):
        """添加新设备型号"""
        dialog = ModelDialog(self.root, "添加设备型号")
        if dialog.result:
            model_name = dialog.result["model_name"]
            if model_name in self.device_models:
                messagebox.showerror("错误", "设备型号已存在！")
                return
            
            self.device_models[model_name] = {
                "series": dialog.result["series"],
                "default_version": dialog.result["default_version"],
                "upgrade_command": dialog.result["upgrade_command"],
                "upgrade_with_patch_command": dialog.result["upgrade_with_patch_command"],
                "reboot_command": dialog.result["reboot_command"],
                "default_patch": dialog.result["default_patch"],
                "patch_command": dialog.result["patch_command"],
                "commit_command": dialog.result["commit_command"]
            }
            
            self.update_model_list()
            self.log_message("已添加设备型号: {}".format(model_name))
            self.prompt_regenerate_after_change("已添加设备型号: {}".format(model_name))
    
    def edit_model(self):
        """编辑设备型号"""
        selection = self.model_tree.selection()
        if not selection:
            messagebox.showwarning("警告", "请选择要编辑的设备型号！")
            return
        
        item = selection[0]
        values = self.model_tree.item(item, "values")
        model_name = values[1]

        # 直接从数据源读取(而非按列索引取值)，避免新增列导致的索引错位，且能拿到全部字段
        stored = self.device_models.get(model_name, {})
        model_data = {
            "model_name": model_name,
            "series": stored.get("series", ""),
            "default_version": stored.get("default_version", ""),
            "upgrade_command": stored.get("upgrade_command", ""),
            "upgrade_with_patch_command": stored.get("upgrade_with_patch_command", ""),
            "reboot_command": stored.get("reboot_command", ""),
            "default_patch": stored.get("default_patch", ""),
            "patch_command": stored.get("patch_command", ""),
            "commit_command": stored.get("commit_command", "")
        }
        
        dialog = ModelDialog(self.root, "编辑设备型号", model_data)
        if dialog.result:
            # 如果型号名称改变，删除旧的
            new_model_name = dialog.result["model_name"]
            if new_model_name != model_name:
                if new_model_name in self.device_models:
                    messagebox.showerror("错误", "新设备型号名称已存在！")
                    return
                del self.device_models[model_name]
            
            self.device_models[new_model_name] = {
                "series": dialog.result["series"],
                "default_version": dialog.result["default_version"],
                "upgrade_command": dialog.result["upgrade_command"],
                "upgrade_with_patch_command": dialog.result["upgrade_with_patch_command"],
                "reboot_command": dialog.result["reboot_command"],
                "default_patch": dialog.result["default_patch"],
                "patch_command": dialog.result["patch_command"],
                "commit_command": dialog.result["commit_command"]
            }
            
            self.update_model_list()
            self.log_message("已更新设备型号: {}".format(new_model_name))
            self.prompt_regenerate_after_change("已更新设备型号: {}".format(new_model_name))
    
    def delete_model(self):
        """删除设备型号"""
        selection = self.model_tree.selection()
        if not selection:
            messagebox.showwarning("警告", "请选择要删除的设备型号！")
            return
        
        item = selection[0]
        model_name = self.model_tree.item(item, "values")[1]
        
        if messagebox.askyesno("确认删除", "确定要删除设备型号 '{}' 吗？".format(model_name)):
            del self.device_models[model_name]
            self.update_model_list()
            self.log_message("已删除设备型号: {}".format(model_name))
            self.prompt_regenerate_after_change("已删除设备型号: {}".format(model_name))

    def batch_delete_models(self):
        """批量删除选中的设备型号（支持 Ctrl/Shift 多选）"""
        selection = self.model_tree.selection()
        if not selection:
            messagebox.showwarning("警告", "请先在型号列表中选择要删除的型号！")
            return

        model_names = []
        for item in selection:
            values = self.model_tree.item(item, "values")
            if values:
                model_names.append(values[1])

        if not model_names:
            return

        count = len(model_names)
        preview = "\n".join(model_names[:10])
        if count > 10:
            preview += "\n... 等共 {} 个型号".format(count)

        if messagebox.askyesno("确认批量删除", "确定要删除以下 {} 个设备型号吗？\n\n{}".format(count, preview)):
            deleted = 0
            for model_name in model_names:
                if model_name in self.device_models:
                    del self.device_models[model_name]
                    deleted += 1
            self.update_model_list()
            self.log_message("已批量删除 {} 个设备型号".format(deleted))
            self.prompt_regenerate_after_change("已批量删除 {} 个设备型号".format(deleted))
    
    def _import_models_from_rows(self, headers, rows):
        """从 (headers, rows) 解析设备型号，写入 self.device_models，返回 (imported, skipped)。

        列名支持多别名（如 型号名称/设备型号/型号 都映射到 model_name）。
        """
        col = {h: i for i, h in enumerate(headers)}
        imported = 0
        skipped = 0
        for r in rows:
            model_name = (_cell_str(r, col, '型号名称')
                          or _cell_str(r, col, '设备型号')
                          or _cell_str(r, col, '型号'))
            if not model_name:
                continue
            if model_name in self.device_models:
                skipped += 1
                continue
            self.device_models[model_name] = {
                'series': _cell_str(r, col, '系列') or _cell_str(r, col, '设备系列') or '导入型号',
                'default_version': _cell_str(r, col, '默认版本文件') or _cell_str(r, col, '版本文件'),
                'upgrade_command': _cell_str(r, col, '升级命令'),
                'upgrade_with_patch_command': _cell_str(r, col, '升级+补丁命令') or _cell_str(r, col, '升级补丁合一命令'),
                'reboot_command': _cell_str(r, col, '重启命令') or 'reboot force',
                'default_patch': _cell_str(r, col, '默认补丁文件') or _cell_str(r, col, '补丁文件'),
                'patch_command': _cell_str(r, col, '补丁命令'),
                'commit_command': _cell_str(r, col, '提交命令') or 'install commit',
            }
            imported += 1
        return imported, skipped

    def import_models_from_file(self):
        """批量导入设备型号"""
        file_path = filedialog.askopenfilename(
            title="选择型号文件",
            filetypes=[
                ("Excel文件", "*.xlsx"), 
                ("CSV文件", "*.csv"),
                ("JSON文件", "*.json"), 
                ("所有文件", "*.*")]
        )
        
        if not file_path:
            return
        
        try:
            imported_count = 0
            skipped_count = 0
            
            if file_path.endswith('.xlsx'):
                # 处理Excel文件（pandas 优先，无 pandas 时回退纯标准库解析）
                try:
                    import pandas as pd
                    df = None
                    for engine in ('openpyxl', 'xlrd'):
                        try:
                            df = pd.read_excel(file_path, engine=engine)
                            break
                        except Exception:
                            continue
                    if df is None:
                        raise Exception("无法读取Excel文件，请检查文件格式")
                    headers = [str(c) for c in df.columns]
                    rows = []
                    for _, row in df.iterrows():
                        rows.append(['' if v is None else str(v).strip() for v in row.tolist()])
                    imp, skip = self._import_models_from_rows(headers, rows)
                    imported_count += imp
                    skipped_count += skip
                except ImportError:
                    # 回退：纯标准库解析我们自己导出的 xlsx
                    try:
                        headers, rows = read_xlsx_simple(file_path)
                        imp, skip = self._import_models_from_rows(headers, rows)
                        imported_count += imp
                        skipped_count += skip
                    except Exception as e2:
                        messagebox.showerror("错误", "读取型号Excel失败（pandas/openpyxl 未安装）：{}".format(str(e2)))
                        return
                except Exception as e:
                    messagebox.showerror("错误", "读取型号Excel失败：{}".format(str(e)))
                    return

            elif file_path.endswith('.csv'):
                # 处理CSV文件（纯标准库 csv，多编码尝试，无 pandas 依赖）
                try:
                    import csv as _csv
                    encodings = ['utf-8-sig', 'utf-8', 'gbk', 'gb2312']
                    parsed = None
                    for enc in encodings:
                        try:
                            with open(file_path, 'r', encoding=enc, newline='') as f:
                                parsed = list(_csv.reader(f))
                            break
                        except Exception:
                            continue
                    if not parsed:
                        raise Exception("无法读取CSV文件，请检查文件编码")
                    headers = parsed[0] if parsed else []
                    rows = parsed[1:] if len(parsed) > 1 else []
                    imp, skip = self._import_models_from_rows(headers, rows)
                    imported_count += imp
                    skipped_count += skip
                except Exception as e:
                    messagebox.showerror("错误", "读取型号CSV失败：{}".format(str(e)))
                    return
                    
            elif file_path.endswith('.json'):
                # 处理JSON文件
                with open(file_path, 'r', encoding='utf-8') as f:
                    imported_models = json.load(f)
                
                for model_name, model_info in imported_models.items():
                    if model_name not in self.device_models:
                        self.device_models[model_name] = model_info
                        imported_count += 1
                    else:
                        skipped_count += 1
            
            self.update_model_list()
            self.log_message("批量导入型号完成: 导入{}个，跳过{}个".format(imported_count, skipped_count))
            messagebox.showinfo("导入完成", "成功导入 {} 个型号\n跳过重复型号 {} 个".format(imported_count, skipped_count))
            self.prompt_regenerate_after_change("批量导入型号 {} 个".format(imported_count))
            
        except Exception as e:
            messagebox.showerror("导入失败", "导入型号失败：{}".format(str(e)))
    
    def export_models_to_file(self):
        """导出设备型号到文件"""
        if not self.device_models:
            messagebox.showwarning("警告", "没有型号数据可导出")
            return
        
        file_path = filedialog.asksaveasfilename(
            title="导出型号列表",
            defaultextension=".xlsx",
            filetypes=[
                ("Excel文件", "*.xlsx"),
                ("CSV文件", "*.csv"),
                ("JSON文件", "*.json"),
                ("所有文件", "*.*")
            ]
        )
        
        if not file_path:
            return
        
        try:
            if file_path.endswith('.xlsx'):
                # 导出Excel文件（纯标准库，无 pandas/openpyxl 依赖）
                try:
                    data = []
                    for model_name, model_info in self.device_models.items():
                        data.append([
                            model_name,
                            model_info.get('series', ''),
                            model_info.get('default_version', ''),
                            model_info.get('upgrade_command', ''),
                            model_info.get('upgrade_with_patch_command', ''),
                            model_info.get('reboot_command', ''),
                            model_info.get('default_patch', ''),
                            model_info.get('patch_command', ''),
                            model_info.get('commit_command', ''),
                        ])
                    headers = ['型号名称', '系列', '默认版本文件', '升级命令', '升级+补丁命令',
                               '重启命令', '默认补丁文件', '补丁命令', '提交命令']
                    write_xlsx(file_path, headers, data, sheet_name='设备型号列表')
                except Exception as e:
                    messagebox.showerror("错误", "导出Excel文件失败: {}".format(str(e)))
                    return
                    
            elif file_path.endswith('.csv'):
                # 导出CSV文件（纯标准库 csv，无 pandas 依赖）
                try:
                    import csv as _csv
                    fieldnames = ['型号名称', '系列', '默认版本文件', '升级命令', '升级+补丁命令',
                                  '重启命令', '默认补丁文件', '补丁命令', '提交命令']
                    with open(file_path, 'w', encoding='utf-8-sig', newline='') as f:
                        writer = _csv.DictWriter(f, fieldnames=fieldnames)
                        writer.writeheader()
                        for model_name, model_info in self.device_models.items():
                            writer.writerow({
                                '型号名称': model_name,
                                '系列': model_info.get('series', ''),
                                '默认版本文件': model_info.get('default_version', ''),
                                '升级命令': model_info.get('upgrade_command', ''),
                                '升级+补丁命令': model_info.get('upgrade_with_patch_command', ''),
                                '重启命令': model_info.get('reboot_command', ''),
                                '默认补丁文件': model_info.get('default_patch', ''),
                                '补丁命令': model_info.get('patch_command', ''),
                                '提交命令': model_info.get('commit_command', ''),
                            })
                except Exception as e:
                    messagebox.showerror("错误", "导出CSV文件失败: {}".format(str(e)))
                    return
                    
            elif file_path.endswith('.json'):
                # 导出JSON文件
                with open(file_path, 'w', encoding='utf-8') as f:
                    json.dump(self.device_models, f, ensure_ascii=False, indent=2)
            
            self.log_message("已导出型号列表到: {}".format(file_path))
            messagebox.showinfo("导出成功", "型号列表已导出到:\n{}".format(file_path))
            
        except Exception as e:
            messagebox.showerror("导出失败", "导出型号列表失败：{}".format(str(e)))
    
    def create_script_tab(self, parent=None):
        if parent is None:
            parent = self.content_area
        script_frame = ttk.Frame(parent)
        script_frame.pack(fill=tk.BOTH, expand=True)
        # 服务器 IP 分区（放在最上方：生成脚本前第一眼就该确认「烤的是哪个 IP」）
        self._build_script_ip_panel(script_frame)
        # 设备选择区域
        device_select_frame = ttk.LabelFrame(script_frame, text="设备选择")
        device_select_frame.pack(fill=tk.X, padx=5, pady=5)
        
        # 脚本类型选择
        type_frame = ttk.Frame(device_select_frame)
        type_frame.pack(fill=tk.X, padx=5, pady=5)
        
        ttk.Label(type_frame, text="脚本类型:").pack(side=tk.LEFT, padx=(0, 5))
        self.script_type_var = tk.StringVar(value="single")
        ttk.Radiobutton(type_frame, text="单设备脚本", variable=self.script_type_var, 
                       value="single", command=self.on_script_type_changed).pack(side=tk.LEFT, padx=5)
        ttk.Radiobutton(type_frame, text="多型号统一脚本", variable=self.script_type_var, 
                       value="multi", command=self.on_script_type_changed).pack(side=tk.LEFT, padx=5)
        
        # 单设备选择区域
        self.single_device_frame = ttk.Frame(device_select_frame)
        self.single_device_frame.pack(fill=tk.X, padx=5, pady=5)
        
        ttk.Label(self.single_device_frame, text="选择设备:").pack(side=tk.LEFT, padx=(0, 5))
        self.script_device_var = tk.StringVar()
        self.script_device_combobox = ZTPCombobox(self.single_device_frame, textvariable=self.script_device_var,
                                                  state="readonly", width=30)
        self.script_device_combobox.pack(side=tk.LEFT, padx=5)
        
        # 多设备选择区域
        self.multi_device_frame = ttk.Frame(device_select_frame)
        
        # 设备列表框架
        device_list_frame = ttk.Frame(self.multi_device_frame)
        device_list_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        ttk.Label(device_list_frame, text="选择要包含的设备:").pack(anchor=tk.W)
        
        # 设备选择列表框
        list_frame = ttk.Frame(device_list_frame)
        list_frame.pack(fill=tk.BOTH, expand=True, pady=5)
        
        self.device_listbox = tk.Listbox(list_frame, selectmode=tk.MULTIPLE, height=6)
        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.device_listbox.yview)
        self.device_listbox.configure(yscrollcommand=scrollbar.set)
        
        self.device_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        # 选择按钮
        select_buttons_frame = ttk.Frame(device_list_frame)
        select_buttons_frame.pack(fill=tk.X, pady=5)
        
        ttk.Button(select_buttons_frame, text="全选", command=self.select_all_devices).pack(side=tk.LEFT, padx=5)
        ttk.Button(select_buttons_frame, text="全不选", command=self.deselect_all_devices).pack(side=tk.LEFT, padx=5)
        ttk.Button(select_buttons_frame, text="反选", command=self.invert_device_selection).pack(side=tk.LEFT, padx=5)
        
        # 按钮区域
        script_button_frame = ttk.Frame(script_frame)
        script_button_frame.pack(fill=tk.X, padx=5, pady=5)
        
        ttk.Button(script_button_frame, text="生成统一脚本", style="Primary.TButton", command=self.generate_unified_script).pack(side=tk.LEFT, padx=5)
        ttk.Button(script_button_frame, text="保存脚本", command=self.save_script).pack(side=tk.LEFT, padx=5)
        ttk.Button(script_button_frame, text="清空", style="Danger.TButton", command=self.clear_script).pack(side=tk.LEFT, padx=5)
        
        # 脚本显示区域
        script_display_frame = ttk.LabelFrame(script_frame, text="生成的脚本")
        script_display_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        self.script_text = ZTPText(script_display_frame, wrap=tk.WORD)
        self.script_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # 初始化显示单设备模式
        self.on_script_type_changed()
    
    # ------------------------------------------------------------------ 脚本服务器 IP（网卡选择）
    AUTO_SCRIPT_IP_LABEL = '自动（option66 → DHCP 页本机 IP）'
    _NIC_PHYSICAL_KEYS = ('以太网', 'ethernet', 'wlan', 'wi-fi', 'wireless',
                          '本地连接', 'eth', 'realtek', 'intel', 'killer')

    def _build_script_ip_panel(self, parent):
        """「脚本生成」页顶部：手动挑选本机某块网卡的地址作为 ZTP_FILE_SERVER_IP。

        为什么需要它：多网卡机器（管理网 + 业务网 + VMware/Hyper-V/VPN）上，
        自动推断只会取「第一个非回环地址」，很容易烤进一块设备根本不通的网卡。
        这里让用户显式指定，并在下方实时显示「当前生效 IP + 来源」。
        """
        box = ttk.LabelFrame(parent, text="服务器 IP（写进脚本的 FILE_SERVER_IP）")
        box.pack(fill=tk.X, padx=5, pady=5)
        row = ttk.Frame(box)
        row.pack(fill=tk.X, padx=8, pady=(6, 2))
        ttk.Label(row, text="网卡地址").pack(side=tk.LEFT)
        self.script_ip_var = tk.StringVar()
        self.script_ip_cb = ZTPCombobox(row, textvariable=self.script_ip_var,
                                        state="readonly", width=46)
        self.script_ip_cb.pack(side=tk.LEFT, padx=(6, 4))
        self.script_ip_cb.bind('<<ComboboxSelected>>', self._on_script_ip_picked)
        ttk.Button(row, text="刷新网卡", command=self.refresh_script_ip_options).pack(side=tk.LEFT, padx=4)
        ttk.Label(row, text="选具体网卡 = 生成脚本一律写这个 IP；选「自动」= 按 option66 → DHCP 页本机 IP 推断",
                  foreground=COLORS['muted']).pack(side=tk.LEFT, padx=(8, 0))
        self.script_ip_hint_var = tk.StringVar(value="")
        ttk.Label(box, textvariable=self.script_ip_hint_var,
                  foreground=COLORS['muted']).pack(anchor='w', padx=8, pady=(0, 6))
        self._script_ip_map = {}
        self.refresh_script_ip_options()

    def _nic_sort_key(self, entry):
        """物理网卡优先排序（与 DHCP 页 IP 下拉同一套规则），避免 VPN/虚拟网卡排最前。"""
        name = (entry[0] or '').lower()
        prio = 1 if any(k in name for k in self._NIC_PHYSICAL_KEYS) else 2
        return (prio, name)

    def refresh_script_ip_options(self):
        """刷新网卡下拉：第一项「自动」，其后为本机各网卡 IPv4（同 IP 只留一条）。"""
        try:
            entries = list(self._enumerate_nics() or [])
        except Exception as e:
            entries = []
            self.log_message("枚举网卡失败：%s" % e)
        try:
            entries.sort(key=self._nic_sort_key)
        except Exception:
            pass
        values = [self.AUTO_SCRIPT_IP_LABEL]
        mapping = {self.AUTO_SCRIPT_IP_LABEL: ''}
        seen = set()
        for name, ip in entries:
            ip = (ip or '').strip()
            if not ip or ip in seen:
                continue
            seen.add(ip)
            label = '%s   ·   %s' % (ip, name or '未命名网卡')
            values.append(label)
            mapping[label] = ip
        self._script_ip_map = mapping
        if hasattr(self, 'script_ip_cb'):
            try:
                self.script_ip_cb['values'] = values
            except Exception:
                pass
        # 回填上次选择（配置里存的 IP → 对应网卡项），找不到就回「自动」
        cur_ip = (getattr(self, 'script_server_ip', '') or '').strip()
        picked = self.AUTO_SCRIPT_IP_LABEL
        if cur_ip:
            for lb, ip in mapping.items():
                if ip and ip == cur_ip:
                    picked = lb
                    break
        if hasattr(self, 'script_ip_var'):
            self.script_ip_var.set(picked)
        self._apply_script_ip_choice(picked, quiet=True)

    def _on_script_ip_picked(self, _e=None):
        """下拉变更：落实选择 + 落配置（下次启动仍按这块网卡）。"""
        label = self.script_ip_var.get() if hasattr(self, 'script_ip_var') else ''
        self._apply_script_ip_choice(label)
        try:
            self.save_config()
        except Exception:
            pass

    def _apply_script_ip_choice(self, label, quiet=False):
        """把下拉选择落到 script_server_ip / script_server_nic，并刷新「当前生效」提示。"""
        mapping = getattr(self, '_script_ip_map', {}) or {}
        ip = mapping.get(label, '')
        nic = ''
        if ip and '·' in label:
            nic = label.split('·', 1)[1].strip()
        self.script_server_ip = ip
        self.script_server_nic = nic
        try:
            now_ip, now_src = self._tftp_server_ip_with_source()
            if hasattr(self, 'script_ip_hint_var'):
                self.script_ip_hint_var.set('当前生效：%s —— %s' % (now_ip, now_src))
        except Exception:
            pass
        if not quiet:
            try:
                if ip:
                    self.log_message("脚本服务器 IP 已指定：%s（网卡 %s）" % (ip, nic or '未知'))
                else:
                    self.log_message("脚本服务器 IP 恢复自动推断（option66 → DHCP 页本机 IP）")
            except Exception:
                pass

    def create_monitor_tab(self, parent=None):
        if parent is None:
            parent = self.content_area
        monitor_frame = ttk.Frame(parent)
        monitor_frame.pack(fill=tk.BOTH, expand=True)
        # v9.9f：页头（说明 + 弹出独立窗口）+ 弹出态提示条 + 面板宿主 body。
        # 面板构建逻辑抽到 _monitor_build_panel，主界面页签与独立窗口共用同一套代码；
        # 任一时刻只有一份实例存活（Tk 不支持控件跨窗口搬迁，实测 pack -in 到 Toplevel
        # 会报 "can't pack ... inside"，故采用「销毁重建 + 状态回填」）。
        head = ttk.Frame(monitor_frame)
        head.pack(fill=tk.X, padx=6, pady=(6, 0))
        ttk.Label(head, text="实时盯设备拉取配置 + 各设备下发状态（上下分栏，中间分割条可拖动）",
                  foreground='#8B9BB0').pack(side=tk.LEFT)
        ttk.Button(head, text="⧉ 独立窗口", style="Primary.TButton",
                   command=self._monitor_pop_out).pack(side=tk.RIGHT)
        self._monitor_build_hint(monitor_frame)
        self._monitor_body = ttk.Frame(monitor_frame)
        self._monitor_body.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self._monitor_build_panel(self._monitor_body)

    def _monitor_build_hint(self, parent):
        """弹出态提示条：面板在独立窗口期间主界面页签显示它（默认不 pack）。"""
        hint = tk.Frame(parent, bg='#FFF4E6', highlightbackground='#E8832A', highlightthickness=1)
        tk.Label(hint, text="下发监控正在独立窗口中运行",
                 bg='#FFF4E6', fg='#8A4B10',
                 font=('Microsoft YaHei UI', 10, 'bold')).pack(side=tk.LEFT, padx=(10, 8), pady=6)
        tk.Button(hint, text="⤓ 点此收回", command=self._monitor_dock_back,
                  bg='#E8832A', fg='#FFFFFF', activebackground='#D4751F',
                  activeforeground='#FFFFFF', relief='flat', bd=0, cursor='hand2',
                  padx=12, pady=2,
                  font=('Microsoft YaHei UI', 9, 'bold')).pack(side=tk.LEFT, pady=6)
        tk.Label(hint, text="（收回后内容不丢：日志与连接记录会自动回填）",
                 bg='#FFF4E6', fg='#A9743C').pack(side=tk.LEFT, padx=10)
        self._monitor_hint = hint

    def _monitor_build_panel(self, body):
        """在 body 内构建监控面板（可重复调用：主界面页签 / 独立窗口共用）。

        上栏 = 设备连接记录 + 系统日志；下栏 = 设备下发状态看板。
        中间分割条可拖动，按现场习惯分配高度。
        """
        paned = ttk.PanedWindow(body, orient=tk.VERTICAL)
        paned.pack(fill=tk.BOTH, expand=True)
        top = ttk.Frame(paned)
        paned.add(top, weight=3)
        # 设备连接区域
        connection_frame = ttk.LabelFrame(top, text="设备连接记录")
        connection_frame.pack(fill=tk.BOTH, expand=True)
        
        # 连接记录列表（带实时进度、速度、块大小）
        conn_columns = ("时间", "客户端IP", "请求文件", "块大小", "进度", "已传/总大小", "速度", "状态")
        self.connection_tree = ttk.Treeview(connection_frame, columns=conn_columns, show="headings", height=10)
        enable_zebra(self.connection_tree)
        
        col_widths = {
            "时间": 150,
            "客户端IP": 110,
            "请求文件": 240,
            "块大小": 70,
            "进度": 100,
            "已传/总大小": 120,
            "速度": 90,
            "状态": 90
        }
        for col in conn_columns:
            self.connection_tree.heading(col, text=col)
            self.connection_tree.column(col, width=col_widths.get(col, 100))
        
        # 滚动条
        conn_scrollbar = ttk.Scrollbar(connection_frame, orient=tk.VERTICAL, command=self.connection_tree.yview)
        self.connection_tree.config(yscrollcommand=conn_scrollbar.set)
        
        self.connection_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        conn_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        # 日志区域
        log_frame = ttk.LabelFrame(top, text="系统日志")
        log_frame.pack(fill=tk.BOTH, expand=True, pady=(4, 0))
        
        # 日志文本框
        self.log_text = ZTPText(log_frame, height=8, wrap=tk.WORD)
        self.log_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        # 日志控制按钮
        log_button_frame = ttk.Frame(log_frame)
        log_button_frame.pack(fill=tk.X, padx=5, pady=5)
        
        ttk.Button(log_button_frame, text="清空日志", style="Danger.TButton", command=self.clear_log).pack(side=tk.LEFT, padx=5)
        ttk.Button(log_button_frame, text="导出日志", command=self.export_log).pack(side=tk.LEFT, padx=5)

        # ---------------- 下栏：设备下发状态看板（v9.9e 新增） ----------------
        bottom = ttk.LabelFrame(paned, text="设备下发状态（每 3 秒自动刷新）")
        paned.add(bottom, weight=2)

        board_top = ttk.Frame(bottom)
        board_top.pack(fill=tk.X, padx=6, pady=(4, 2))
        self.dispatch_summary_var = tk.StringVar(value="已下发 0 · 升级中 0 · 已拉取 0 · 失败 0 · 待开局 0")
        ttk.Label(board_top, textvariable=self.dispatch_summary_var,
                  foreground='#334155', font=('Microsoft YaHei UI', 10, 'bold')).pack(side=tk.LEFT)
        ttk.Button(board_top, text="刷新", command=lambda: self.refresh_dispatch_board()).pack(side=tk.RIGHT, padx=4)
        ttk.Label(board_top, text="双击某行可跳到「设备」页并选中该设备",
                  foreground='#8B9BB0').pack(side=tk.RIGHT, padx=8)

        board_cols = ("设备名称", "SN", "管理IP", "状态", "配置文件", "最近时间")
        self.dispatch_tree = ttk.Treeview(bottom, columns=board_cols, show="headings", height=6)
        enable_zebra(self.dispatch_tree)
        board_widths = {"设备名称": 170, "SN": 190, "管理IP": 130,
                        "状态": 110, "配置文件": 220, "最近时间": 150}
        for col in board_cols:
            self.dispatch_tree.heading(col, text=col)
            self.dispatch_tree.column(col, width=board_widths.get(col, 120),
                                      anchor='center' if col in ('管理IP', '状态', '最近时间') else 'w')
        # 行配色与「设备」页保持一致（同一套 derive_device_status 结果）
        self.dispatch_tree.tag_configure('st_wait', foreground='#64748B')
        self.dispatch_tree.tag_configure('st_pulled', foreground='#185FA5')
        self.dispatch_tree.tag_configure('st_upgrading', foreground='#BA7517')
        self.dispatch_tree.tag_configure('st_done', foreground='#3B6D11')
        self.dispatch_tree.tag_configure('st_fail', foreground='#A32D2D')

        board_scroll = ttk.Scrollbar(bottom, orient=tk.VERTICAL, command=self.dispatch_tree.yview)
        self.dispatch_tree.config(yscrollcommand=board_scroll.set)
        self.dispatch_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0), pady=(0, 4))
        board_scroll.pack(side=tk.RIGHT, fill=tk.Y, pady=(0, 4))
        self.dispatch_tree.bind('<Double-1>', self._on_dispatch_row_double_click)

        # 首次填充（此时设备表已就绪）
        try:
            self.refresh_dispatch_board()
        except Exception:
            pass
        # v9.9f：面板重建后回填日志
        # （连接记录无需回填：update_transfer_tree 每 500ms 从 active_transfers 全量重建）
        try:
            buf = self._monitor_get_log_buffer()
            if buf:
                self.log_text.insert(tk.END, ''.join(buf))
                self.log_text.see(tk.END)
        except Exception:
            pass
        return paned

    # ================= v9.9f：下发监控弹出为独立窗口 =================
    # 背景：Tk 控件不支持跨窗口搬迁，「弹出」= 拆主界面实例 + 独立窗口重建，「收回」反向。
    # 内容不丢：日志走内存缓冲回填；连接记录由 500ms 定时器自然重建；
    # 看板由 self.devices + 传输索引实时算出。
    def _monitor_get_log_buffer(self):
        """日志内存缓冲（面板在「主界面页签 <-> 独立窗口」之间切换时用于回填）。"""
        buf = getattr(self, '_log_buffer', None)
        if buf is None:
            buf = []
            self._log_buffer = buf
        return buf

    def _monitor_teardown_panel(self, body):
        """销毁 body 下全部面板控件，并把面板属性置 None。

        必须置 None（不能留悬空引用），否则 log_message / update_transfer_tree
        会往已销毁的控件里 insert 抛 TclError；各调用点都做了 None 守卫。
        """
        try:
            if body is not None:
                for w in list(body.winfo_children()):
                    try:
                        w.destroy()
                    except Exception:
                        pass
        except Exception:
            pass
        self.connection_tree = None
        self.log_text = None
        self.dispatch_tree = None
        self.dispatch_summary_var = None

    def _monitor_pop_out(self):
        """把「下发监控」面板弹出为独立窗口（单一实例）。"""
        win = getattr(self, '_monitor_win', None)
        if win is not None:
            try:
                win.deiconify()
                win.lift()
            except Exception:
                pass
            return
        body = getattr(self, '_monitor_body', None)
        if body is None:
            return
        # 1) 拆掉主界面实例，并显示「已弹出」提示条
        self._monitor_teardown_panel(body)
        try:
            self._monitor_hint.pack(fill=tk.X, padx=8, pady=(6, 0), before=body)
        except Exception:
            pass
        # 2) 建独立窗口
        try:
            win = tk.Toplevel(self.root)
            win.title("下发监控 · ZTP 综合工具")
            win.minsize(680, 420)
            self._apply_window_icon(win)
            # 默认落在主窗口右侧；超出屏幕则回退到屏幕内
            try:
                self.root.update_idletasks()
                rw = self.root.winfo_width()
                rx = self.root.winfo_rootx()
                ry = self.root.winfo_rooty()
                sw = win.winfo_screenwidth()
                sh = win.winfo_screenheight()
                w, h = 980, 720
                x = rx + rw + 8
                if x + w > sw - 10:
                    x = max(10, sw - w - 20)
                y = min(max(20, ry), max(20, sh - h - 80))
                win.geometry("%dx%d+%d+%d" % (w, h, x, y))
            except Exception:
                win.geometry("980x720")
            bar = ttk.Frame(win)
            bar.pack(fill=tk.X, padx=8, pady=(6, 0))
            ttk.Button(bar, text="⤓ 收回主界面", command=self._monitor_dock_back).pack(side=tk.LEFT)
            self._monitor_topmost_var = tk.BooleanVar(value=True)
            ttk.Checkbutton(bar, text="置顶", variable=self._monitor_topmost_var,
                            command=self._monitor_toggle_topmost).pack(side=tk.LEFT, padx=10)
            ttk.Label(bar, text="关闭本窗口 = 收回主界面（内容不丢）",
                      foreground='#8B9BB0').pack(side=tk.RIGHT)
            win_body = ttk.Frame(win)
            win_body.pack(fill=tk.BOTH, expand=True)
            self._monitor_win_body = win_body
            self._monitor_build_panel(win_body)
            self._monitor_win = win
            win.protocol("WM_DELETE_WINDOW", self._monitor_on_window_close)
            self._monitor_toggle_topmost()
            try:
                win.lift()
                win.focus_force()
            except Exception:
                pass
            self.log_message("下发监控已弹出为独立窗口（默认置顶，关闭窗口即收回）")
        except Exception as e:
            # 建窗失败：把面板还回主界面，绝不能把监控搞丢
            self.log_message("弹出独立窗口失败，已保留在主界面: {}".format(e))
            self._monitor_win = None
            self._monitor_win_body = None
            try:
                self._monitor_hint.pack_forget()
            except Exception:
                pass
            self._monitor_build_panel(body)

    def _monitor_toggle_topmost(self):
        """独立窗口置顶开关（默认开）。"""
        win = getattr(self, '_monitor_win', None)
        if win is None:
            return
        try:
            on = bool(self._monitor_topmost_var.get())
        except Exception:
            on = True
        try:
            win.attributes('-topmost', on)
        except Exception:
            pass

    def _monitor_on_window_close(self):
        """独立窗口的 × ：等价于收回主界面，加二次确认防误关。"""
        if messagebox.askyesno("收回监控窗口",
                               "关闭这个窗口会把下发监控收回主界面（内容不会丢）。\n\n确定关闭吗？"):
            self._monitor_dock_back()

    def _monitor_dock_back(self):
        """收回：销毁独立窗口，在主界面页签重建面板。"""
        win = getattr(self, '_monitor_win', None)
        self._monitor_win = None
        if win is not None:
            try:
                self._monitor_teardown_panel(getattr(self, '_monitor_win_body', None))
            except Exception:
                pass
            self._monitor_win_body = None
            try:
                win.destroy()
            except Exception:
                pass
        body = getattr(self, '_monitor_body', None)
        if body is None:
            return
        try:
            self._monitor_hint.pack_forget()
        except Exception:
            pass
        self._monitor_build_panel(body)
        try:
            self._show_nav('monitor')
            self.root.deiconify()
            self.root.lift()
        except Exception:
            pass
        self.log_message("下发监控已收回主界面")
    
    def create_connection_history_tab(self, parent=None):
        if parent is None:
            parent = self.content_area
        history_frame = ttk.Frame(parent)
        history_frame.pack(fill=tk.BOTH, expand=True)
        # 说明 + 搜索过滤
        info_frame = ttk.Frame(history_frame)
        info_frame.pack(fill=tk.X, padx=5, pady=5)
        ttk.Label(info_frame, text="历史记录来自 TFTP 下载日志，可查看哪台设备(SN)下载了什么文件及总耗时。",
                  foreground="#8B9BB0").pack(side=tk.LEFT)
        
        self.history_filter_var = tk.StringVar()
        ttk.Label(info_frame, text="搜索:").pack(side=tk.RIGHT, padx=(10, 2))
        filter_entry = ttk.Entry(info_frame, textvariable=self.history_filter_var, width=28)
        filter_entry.pack(side=tk.RIGHT, padx=2)
        filter_entry.bind('<Return>', lambda e: self._apply_history_filter())
        ttk.Button(info_frame, text="搜索", command=self._apply_history_filter).pack(side=tk.RIGHT, padx=2)
        ttk.Button(info_frame, text="重置", command=self._clear_history_filter).pack(side=tk.RIGHT, padx=2)
        
        # 列表区域
        list_frame = ttk.LabelFrame(history_frame, text="下载历史")
        list_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        columns = ("时间", "客户端IP", "设备SN", "设备名称", "文件名", "类型", "文件大小", "状态", "总耗时", "平均速度")
        self.history_tree = ttk.Treeview(list_frame, columns=columns, show="headings", height=14)
        enable_zebra(self.history_tree)
        
        col_widths = {
            "时间": 140, "客户端IP": 110, "设备SN": 150, "设备名称": 120,
            "文件名": 220, "类型": 70, "文件大小": 90, "状态": 80,
            "总耗时": 80, "平均速度": 90
        }
        for col in columns:
            self.history_tree.heading(col, text=col)
            self.history_tree.column(col, width=col_widths.get(col, 100))
        
        vsb = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.history_tree.yview)
        hsb = ttk.Scrollbar(list_frame, orient=tk.HORIZONTAL, command=self.history_tree.xview)
        self.history_tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        hsb.pack(side=tk.BOTTOM, fill=tk.X)
        self.history_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        # 按钮区域
        button_frame = ttk.Frame(history_frame)
        button_frame.pack(fill=tk.X, padx=5, pady=5)
        
        ttk.Button(button_frame, text="刷新记录", command=self.refresh_connection_history).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="导出记录", command=self.export_connection_history).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="清空记录", style="Danger.TButton", command=self.clear_connection_history).pack(side=tk.LEFT, padx=5)
        
        self.history_status_var = tk.StringVar(value="暂无记录")
        ttk.Label(button_frame, textvariable=self.history_status_var, foreground="#8B9BB0").pack(side=tk.RIGHT, padx=5)
        
        # 首次加载
        self.refresh_connection_history()
    
    # ================================================================== 配置回采标签页（新增，不影响其它页面）
    # 回采默认命令：用户常采的几条；可按需在界面增删，结束符 #9999 由代码自动追加
    DEFAULT_RECALL_CMDS = [
        # 注意：'screen-length disable' 与 'undo terminal monitor' 已在 ztp_recall.py 自动发送，
        # 命令列表里不要再写 'scr dis'（H3C 不认，会回 '% Unrecognized command'，容易让人误以为是回采报错）
        "dis cur",
        "dis version",
        "dis dev man",
        "dis ll ne l",
    ]

    def create_recall_tab(self, parent=None):
        """配置回采：选中设备 → SSH 回采自定义命令 → 与下发 .cfg 比对 → 漏配/多余清单。

        设备表本身不含管理 IP / SSH 凭据，因此本页自带：
          · 全局 SSH 用户名/密码/端口
          · 每台设备的「管理IP」映射（存独立 recall_config.json，不污染 ztp_config.json）
        全部为新增能力，不改动任何现有页面与数据。
        """
        if parent is None:
            parent = self.content_area
        self._ensure_scroll_styles()
        # 外层容器 = canvas + 纵向滚动条；内部 recall_frame 才能放下完整内容
        # （命令/凭据/批量 IP/设备表/按钮/自动回采区/结果区，所有内容多，加滚动才不挤）
        outer_scroll = ttk.Frame(parent)
        outer_scroll.pack(fill=tk.BOTH, expand=True)
        scroll_canvas = tk.Canvas(outer_scroll, highlightthickness=0, bg='#F7F8FA')
        vsb = ttk.Scrollbar(outer_scroll, orient='vertical', style='CardScroll.Vertical.TScrollbar',
                            command=scroll_canvas.yview)
        scroll_canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        scroll_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        recall_frame = tk.Frame(scroll_canvas, bg='#F7F8FA')
        _inner_window = scroll_canvas.create_window((0, 0), window=recall_frame, anchor='nw')

        def _sync_page_scrollbar(_e=None):
            """内容装得下就收掉页面级滚动条：避免「页面一条 + 表格/文本框各一条」双层滚动条。
            只在状态切换时 pack/forget；宽度变化会反过来影响换行高度，用去抖合并成一次。"""
            try:
                need = recall_frame.winfo_reqheight() > scroll_canvas.winfo_height() + 2
                if need and not vsb.winfo_ismapped():
                    vsb.pack(side=tk.RIGHT, fill=tk.Y)
                elif (not need) and vsb.winfo_ismapped():
                    vsb.pack_forget()
            except Exception:
                pass

        def _on_inner_cfg(_e):
            scroll_canvas.configure(scrollregion=scroll_canvas.bbox('all'))
            try:
                scroll_canvas.after(120, _sync_page_scrollbar)
            except Exception:
                pass

        def _on_canvas_cfg(e):
            scroll_canvas.itemconfig(_inner_window, width=e.width)
            try:
                scroll_canvas.after(120, _sync_page_scrollbar)
            except Exception:
                pass

        recall_frame.bind('<Configure>', _on_inner_cfg)
        scroll_canvas.bind('<Configure>', _on_canvas_cfg)

        def _on_mousewheel(e):
            try:
                delta = int(getattr(e, 'delta', 0))
                if delta == 0:
                    delta = -120 if e.num == 5 else 120
                scroll_canvas.yview_scroll(-1 * (delta // 120), 'units')
            except Exception:
                pass

        scroll_canvas.bind('<Enter>', lambda _e: scroll_canvas.bind_all('<MouseWheel>', _on_mousewheel))
        scroll_canvas.bind('<Leave>', lambda _e: scroll_canvas.unbind_all('<MouseWheel>'))

        # 状态初始化（仅首次）
        if not hasattr(self, 'recall_ips'):
            _ips, _cmds, _tt, _rt, _creds, _cc = self._recall_load_config()
            self.recall_ips = _ips
            self.recall_cmds = _cmds
            self._recall_cfg_tt = _tt
            self._recall_cfg_rt = _rt
            self.recall_creds = _creds
            self._recall_cfg_conc = _cc
        if not hasattr(self, 'recall_creds'):
            self.recall_creds = {}
        if not hasattr(self, 'recall_cred_status'):
            self.recall_cred_status = {}
        if not hasattr(self, 'recall_liveness'):
            self.recall_liveness = {}
        if not getattr(self, 'recall_cmds', None):
            self.recall_cmds = list(self.DEFAULT_RECALL_CMDS)
        self.recall_selected = set()
        self._recall_running = False

        ttk.Label(recall_frame,
                  text="ZTP 下发并重启后，SSH 回采设备配置（命令可自定义，默认含 dis cur / dis version / dis dev man / dis ll ne l 等），"
                       "与下发配置文件逐行比对，找出漏刷/多余的配置。按设备列表顺序执行："
                       "并发数=1 为依次串行（一台跑完再下一台）；"
                       "并发数>1 为同时跑 N 台（实时结果按完成先后，跑完自动按列表顺序重排）。",
                  foreground="#8B9BB0", wraplength=1000).pack(anchor='w', padx=8, pady=(4, 8))

        # ---- 回采命令（可自定义）----
        cmd_frame = ttk.LabelFrame(recall_frame, text="回采命令（每行一条；结束符 #9999 自动追加，无需填写）")
        cmd_frame.pack(fill=tk.X, padx=8, pady=4)
        self.recall_cmds_text = ZTPText(cmd_frame, wrap=tk.WORD, height=5, font=('Consolas', 10))
        self.recall_cmds_text.pack(fill=tk.X, padx=4, pady=4)
        self.recall_cmds_text.insert(tk.END, '\n'.join(self.recall_cmds))
        # 若加载时过滤了旧默认命令 scr dis（v9.1 之前残留），在命令框顶部插入一行黄字提示
        # （不写入 saved commands，仅作视觉提示，用户下次保存 config 时才会自动覆盖）
        if getattr(self, '_recall_cmd_filtered', False):
            self.recall_cmds_text.insert('1.0', '【已自动过滤废弃命令: scr dis】\n')

        # ---- 凭据区 ----
        cred = ttk.LabelFrame(recall_frame, text="SSH 凭据")
        cred.pack(fill=tk.X, padx=8, pady=4)
        self.recall_user_var = tk.StringVar()
        self.recall_pass_var = tk.StringVar()
        self.recall_port_var = tk.StringVar(value="22")
        self.recall_default_ip_var = tk.StringVar()
        self.recall_total_timeout_var = tk.StringVar(value="120")
        self.recall_read_timeout_var = tk.StringVar(value="8")
        self.recall_concurrency_var = tk.StringVar(value="10")
        if hasattr(self, '_recall_cfg_tt'):
            self.recall_total_timeout_var.set(str(self._recall_cfg_tt))
        if hasattr(self, '_recall_cfg_rt'):
            self.recall_read_timeout_var.set(str(self._recall_cfg_rt))
        if hasattr(self, '_recall_cfg_conc'):
            self.recall_concurrency_var.set(str(self._recall_cfg_conc))
        row = ttk.Frame(cred)
        row.pack(fill=tk.X, padx=8, pady=6)
        ttk.Label(row, text="用户名").pack(side=tk.LEFT)
        ttk.Entry(row, textvariable=self.recall_user_var, width=16).pack(side=tk.LEFT, padx=4)
        ttk.Label(row, text="密码").pack(side=tk.LEFT, padx=(12, 0))
        ttk.Entry(row, textvariable=self.recall_pass_var, show='*', width=16).pack(side=tk.LEFT, padx=4)
        ttk.Button(row, text="应用到全部账号密码", command=self._recall_apply_default_creds).pack(side=tk.LEFT, padx=(12, 4))
        ttk.Label(row, text="（只补空，不覆盖已识别的，不动IP）", foreground="#8B9BB0").pack(side=tk.LEFT, padx=(4, 0))
        ttk.Label(row, text="默认管理IP").pack(side=tk.LEFT, padx=(12, 0))
        ttk.Entry(row, textvariable=self.recall_default_ip_var, width=16).pack(side=tk.LEFT, padx=4)
        # 超时配置（慢设备 / 大配置可调大；默认 120 / 8 秒）
        row2 = ttk.Frame(cred)
        row2.pack(fill=tk.X, padx=8, pady=(0, 6))
        ttk.Label(row2, text="端口").pack(side=tk.LEFT)
        ttk.Entry(row2, textvariable=self.recall_port_var, width=6).pack(side=tk.LEFT, padx=4)
        ttk.Label(row2, text="总超时(秒)").pack(side=tk.LEFT, padx=(12, 0))
        ttk.Entry(row2, textvariable=self.recall_total_timeout_var, width=6).pack(side=tk.LEFT, padx=4)
        ttk.Label(row2, text="读空闲超时(秒)").pack(side=tk.LEFT, padx=(12, 0))
        ttk.Entry(row2, textvariable=self.recall_read_timeout_var, width=6).pack(side=tk.LEFT, padx=4)
        ttk.Label(row2, text="并发数").pack(side=tk.LEFT, padx=(12, 0))
        ttk.Entry(row2, textvariable=self.recall_concurrency_var, width=6).pack(side=tk.LEFT, padx=4)
        ttk.Label(row2, text="（1=按列表依次串行，N=同时跑 N 台，建议≤20）", foreground="#8B9BB0").pack(side=tk.LEFT, padx=(12, 0))
        ttk.Label(row2, text="读空闲超时：两次收包最大间隔；总超时：单台最长等待", foreground="#8B9BB0").pack(side=tk.LEFT, padx=(12, 0))

        # ---- 批量导入管理IP / 账号密码 ----
        batch_frame = ttk.LabelFrame(recall_frame, text="批量导入管理IP / 账号密码（粘贴后点「解析并填入」）")
        batch_frame.pack(fill=tk.X, padx=8, pady=4)
        self.recall_batch_text = ZTPText(batch_frame, wrap=tk.WORD, height=4, font=('Consolas', 10))
        self.recall_batch_text.pack(fill=tk.X, padx=4, pady=4)
        self.recall_batch_text.insert(tk.END,
            "每行一台：设备名,IP           或   设备名,IP,用户名,密码\n"
            "也可只粘贴一列 IP（按设备列表顺序依次填入）；分隔符支持 逗号/制表符/分号/空格")
        brow = ttk.Frame(batch_frame)
        brow.pack(fill=tk.X, padx=4, pady=(0, 6))
        ttk.Button(brow, text="解析并填入", command=self._recall_apply_batch).pack(side=tk.LEFT, padx=4)
        ttk.Button(brow, text="清空", command=lambda: self.recall_batch_text.delete('1.0', tk.END)).pack(side=tk.LEFT, padx=4)
        ttk.Label(brow, text="（未带账号密码的行沿用上方全局凭据；设备名需与设备列表完全一致；空字段不覆盖已填值）", foreground="#8B9BB0").pack(side=tk.LEFT, padx=(12, 0))

        # ---- 一键提取（从下发配置自动填充 IP/账号/密码）----
        ext_frame = ttk.Frame(recall_frame)
        ext_frame.pack(fill=tk.X, padx=8, pady=2)
        ttk.Button(ext_frame, text="从下发配置提取 IP/账号/密码", command=self._recall_extract_from_configs).pack(side=tk.LEFT, padx=4)
        ttk.Button(ext_frame, text="导出IP/账号密码(CSV)", command=self._recall_export_csv).pack(side=tk.LEFT, padx=4)
        ttk.Button(ext_frame, text="从CSV导入", command=self._recall_import_csv).pack(side=tk.LEFT, padx=4)
        ttk.Label(ext_frame, text="按设备 SN 定位 configuration/<SN>.cfg（设备已开局时自动找 end_<SN>.cfg）；CSV 可在 Excel 编辑后导回（密文密码需手动填）",
                  foreground="#8B9BB0").pack(side=tk.LEFT, padx=6)

        # ---- 设备表 ----
        dev_frame = ttk.LabelFrame(recall_frame, text="设备列表（单击行选中/取消，双击行编辑管理IP/账号/密码；密码列明文显示，方便核对自动识别结果；「从下发配置提取」可批量自动填充；回采时「状态」列实时刷新）")
        dev_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
        cols = ("选择", "设备名称", "账号", "密码", "配置文件", "管理IP", "状态")
        self.recall_tree = ttk.Treeview(dev_frame, columns=cols, show="headings", height=10)
        # 回采表的「手工录入/不可达/身份不符」行自带底色，斑马纹要给它们让位
        enable_zebra(self.recall_tree,
                     respect_tags=('cred_manual', 'cred_unreachable', 'cred_ident_fail'))
        widths = {"选择": 50, "设备名称": 140, "账号": 130, "密码": 180, "配置文件": 200, "管理IP": 140, "状态": 120}
        for c in cols:
            self.recall_tree.heading(c, text=c)
            self.recall_tree.column(c, width=widths.get(c, 100))
        self.recall_tree.tag_configure('cred_manual', background='#FFF3CD')
        self.recall_tree.tag_configure('cred_unreachable', background='#F8D7DA')
        # 身份不符：本配置适用设备与实际连到的设备不是同一台，比对结果不可信
        self.recall_tree.tag_configure('cred_ident_fail', background='#FFE0B2', foreground='#9A3412')
        vsb = ttk.Scrollbar(dev_frame, orient=tk.VERTICAL, command=self.recall_tree.yview)
        self.recall_tree.configure(yscrollcommand=vsb.set)
        self.recall_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.recall_tree.bind("<Button-1>", self._recall_on_click)
        self.recall_tree.bind("<Double-1>", self._recall_on_double)
        self.recall_tree.bind("<Button-3>", self._recall_on_right_click)
        self._recall_build_tree()

        # ---- 操作按钮 ----
        btn = ttk.Frame(recall_frame)
        btn.pack(fill=tk.X, padx=8, pady=4)
        ttk.Button(btn, text="全选", command=lambda: self._recall_select_all(True)).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn, text="全不选", command=lambda: self._recall_select_all(False)).pack(side=tk.LEFT, padx=4)
        self.recall_run_btn = ttk.Button(btn, text="回采并对比", command=self._recall_run)
        self.recall_run_btn.pack(side=tk.LEFT, padx=4)
        self.recall_run_only_btn = ttk.Button(btn, text="仅回采", command=lambda: self._recall_run(do_compare=False))
        self.recall_run_only_btn.pack(side=tk.LEFT, padx=4)
        ttk.Button(btn, text="探活检测(端口22)", command=self._recall_probe).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn, text="导出报告", command=self._recall_export).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn, text="导出漏刷清单(Excel)", command=self._recall_export_leak_xlsx).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn, text="导出对账汇总(每台一行)", command=self._recall_export_summary_xlsx).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn, text="重跑失败/跳过设备", command=self._recall_rerun_failed).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn, text="离线复比(用存档)", command=self._recall_recompare).pack(side=tk.LEFT, padx=4)
        ttk.Button(btn, text="清空结果", command=self._recall_clear).pack(side=tk.LEFT, padx=4)
        self.recall_status_var = tk.StringVar(value="就绪")
        ttk.Label(btn, textvariable=self.recall_status_var, foreground="#8B9BB0").pack(side=tk.RIGHT, padx=6)

        # ---- 自动回采（纯新增：跟随 TFTP 开局事件，无人值守跑完一批设备）----
        # 位置：操作按钮之后、结果区之前 → 一眼就能看到，不再被挤到页面底部
        auto_frame = ttk.LabelFrame(recall_frame,
            text="自动回采（跟随开局事件：设备来 TFTP 下载配置即自动入队 → SSH 就绪探测(TCP22+banner) → 自动回采比对。"
                 "成功不重采；配置更新或点「重置已成功标记」后再采；失败进清单可重试）")
        auto_frame.pack(fill=tk.X, padx=8, pady=(6, 4))
        if not hasattr(self, 'auto_concurrency_var'):
            _acfg = getattr(self, '_auto_recall_cfg', {}) or {}
            self.auto_concurrency_var = tk.StringVar(value=str(_acfg.get('concurrency', 10)))
            self.auto_probe_timeout_var = tk.StringVar(value=str(_acfg.get('probe_timeout', 600)))
            self.auto_recall_status_var = tk.StringVar(value="自动回采未启动")
            # 默认开启"从下发配置自动提取凭据"；持久化到 recall_config.json
            if not hasattr(self, 'auto_cred_extract_var'):
                self.auto_cred_extract_var = tk.BooleanVar(
                    value=bool(_acfg.get('cred_extract', True)))
        arow = ttk.Frame(auto_frame)
        arow.pack(fill=tk.X, padx=8, pady=(6, 2))
        # 启动按钮：tk.Button（不用 ttk.Button）才能直接设品牌色，虎橙 #E8832A + 白字 + 加大粗体
        # 启停切换：启动后按钮文字/颜色变「■ 停止自动回采」（深灰），再次点击停止
        import tkinter.font as _tkfont
        try:
            _auto_btn_font = _tkfont.Font(family='Microsoft YaHei UI', size=10, weight='bold')
        except Exception:
            _auto_btn_font = _tkfont.Font(family='TkDefaultFont', size=10, weight='bold')
        self.auto_recall_start_btn = tk.Button(arow, text="启动自动回采",
                                               font=_auto_btn_font,
                                               bg='#E8832A', fg='white',
                                               activebackground='#D67218', activeforeground='white',
                                               relief='raised', bd=2, cursor='hand2',
                                               command=self._auto_recall_start)
        self.auto_recall_start_btn.pack(side=tk.LEFT, padx=4, ipadx=6, ipady=2)
        # v9.7：漏刷详情按钮（紧跟启停按钮，状态列出现「漏刷N条·查看详情」时点这里）
        self.auto_recall_leak_btn = tk.Button(arow, text="查看漏刷详情",
                                              font=_auto_btn_font,
                                              bg='#475569', fg='white',
                                              activebackground='#374151', activeforeground='white',
                                              relief='raised', bd=2, cursor='hand2',
                                              command=self._show_leak_popup)
        self.auto_recall_leak_btn.pack(side=tk.LEFT, padx=4, ipadx=6, ipady=2)
        ttk.Button(arow, text="重试失败", command=self._auto_recall_retry_failed).pack(side=tk.LEFT, padx=4)
        ttk.Button(arow, text="重置已成功标记", command=self._auto_recall_reset_done).pack(side=tk.LEFT, padx=4)
        ttk.Label(arow, text="并发").pack(side=tk.LEFT, padx=(16, 0))
        ttk.Entry(arow, textvariable=self.auto_concurrency_var, width=5).pack(side=tk.LEFT, padx=2)
        ttk.Label(arow, text="探测总超时(秒)").pack(side=tk.LEFT, padx=(12, 0))
        ttk.Entry(arow, textvariable=self.auto_probe_timeout_var, width=6).pack(side=tk.LEFT, padx=2)
        ttk.Label(arow, textvariable=self.auto_recall_status_var, foreground="#E8832A",
                  font=('Microsoft YaHei UI', 10, 'bold')).pack(side=tk.RIGHT, padx=6)
        arow2 = ttk.Frame(auto_frame)
        arow2.pack(fill=tk.X, padx=8, pady=(0, 2))
        ttk.Label(arow2,
                  text="就绪探测固定 15s 间隔（总超时 600s）；单台回采保险丝 120s（连接10s/静默30s）。"
                       "未配 IP 的设备会进失败清单，填好后点「重试失败」。",
                  foreground="#8B9BB0", wraplength=980).pack(anchor='w')
        # 凭据来源策略（每台设备三级优先级）
        arow_cred = ttk.Frame(auto_frame)
        arow_cred.pack(fill=tk.X, padx=8, pady=(2, 2))
        ttk.Checkbutton(arow_cred,
                        text="自动从下发配置提取 SSH 账号密码（推荐）",
                        variable=self.auto_cred_extract_var).pack(side=tk.LEFT)
        ttk.Label(arow_cred,
                  text="  提取失败自动回退到上方「SSH 凭据」区；hash/cipher 不可逆会跳过",
                  foreground="#8B9BB0").pack(side=tk.LEFT)
        # 水位：四列计数（待入队/探测中/采集中/已完成/失败），配进度条手感
        arow3 = ttk.Frame(auto_frame)
        arow3.pack(fill=tk.X, padx=8, pady=(2, 2))
        self.auto_count_pending_var = tk.StringVar(value="待入队:0")
        self.auto_count_probing_var = tk.StringVar(value="探测中:0")
        self.auto_count_running_var = tk.StringVar(value="采集中:0")
        self.auto_count_done_var = tk.StringVar(value="已完成:0")
        self.auto_count_failed_var = tk.StringVar(value="失败:0")
        for var, color in (
            (self.auto_count_pending_var, "#8B9BB0"),
            (self.auto_count_probing_var, "#5B7CC8"),
            (self.auto_count_running_var, "#E8832A"),
            (self.auto_count_done_var, "#2E8B57"),
            (self.auto_count_failed_var, "#C0392B"),
        ):
            ttk.Label(arow3, textvariable=var, foreground=color,
                      font=('Microsoft YaHei UI', 10, 'bold')).pack(side=tk.LEFT, padx=(10, 0))
        alog = ttk.LabelFrame(auto_frame, text="自动回采流水")
        alog.pack(fill=tk.X, padx=8, pady=(0, 6))
        self.auto_recall_log_text = ZTPText(
            alog, wrap=tk.WORD, height=6, font=('Consolas', 10), state='disabled')
        self.auto_recall_log_text.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        # ---- 结果区 ----
        res_frame = ttk.LabelFrame(recall_frame, text="回采比对结果")
        res_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
        self.recall_report_text = ZTPText(res_frame, wrap=tk.WORD, font=('Consolas', 10))
        self.recall_report_text.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        self.recall_report_text.insert(tk.END, "（尚无结果。选中设备、填好凭据与管理IP后，点「回采并对比」。）")
        self.recall_report_text.configure(state='disabled')

    def _recall_load_config(self):
        """读取回采配置：管理IP映射 + 自定义回采命令 + 超时参数 + 并发度 + 每设备凭据覆盖。"""
        path = os.path.join(self.tftp_root_dir, 'recall_config.json')
        try:
            if os.path.isfile(path):
                with open(path, 'r', encoding='utf-8') as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    try:
                        tt = int(d.get('total_timeout', 120))
                    except Exception:
                        tt = 120
                    try:
                        rt = int(d.get('read_timeout', 8))
                    except Exception:
                        rt = 8
                    raw_creds = d.get('creds', {}) or {}
                    creds = {}
                    if isinstance(raw_creds, dict):
                        for k, v in raw_creds.items():
                            if isinstance(v, dict):
                                creds[k] = {'user': v.get('user', '') or '',
                                            'pwd': v.get('pwd', '') or ''}
                    try:
                        cc = int(d.get('concurrency', 10))
                    except Exception:
                        cc = 10
                    if cc < 1:
                        cc = 1
                    if cc > 50:
                        cc = 50
                    raw_cmds = d.get('commands', []) or []
                    # 加载时自动过滤已知无效命令（v9.1：scr dis 是 H3C 不认的旧默认，
                    # 真实命令 screen-length disable 已在 ssh_recall_commands 里自动发送）。
                    # 保留用户其它自定义命令，只移除这一个噪声项。
                    cmds = [c for c in raw_cmds if isinstance(c, str) and c.strip() and c.strip() != 'scr dis']
                    if cmds != raw_cmds:
                        self._recall_cmd_filtered = True
                    return d.get('ips', {}) or {}, cmds, tt, rt, creds, cc
        except Exception:
            pass
        return {}, [], 120, 8, {}, 10

    def _recall_save_config(self):
        try:
            path = os.path.join(self.tftp_root_dir, 'recall_config.json')
            cmds = [c.strip() for c in getattr(self, 'recall_cmds', []) if c.strip()]
            tv = getattr(self, 'recall_total_timeout_var', None)
            rv = getattr(self, 'recall_read_timeout_var', None)
            try:
                tt = int((tv.get().strip() if tv else '120') or '120')
            except Exception:
                tt = 120
            try:
                rt = int((rv.get().strip() if rv else '8') or '8')
            except Exception:
                rt = 8
            cv = getattr(self, 'recall_concurrency_var', None)
            try:
                cc = int((cv.get().strip() if cv else '10') or '10')
            except Exception:
                cc = 10
            if cc < 1:
                cc = 1
            if cc > 50:
                cc = 50
            with open(path, 'w', encoding='utf-8') as f:
                json.dump({'ips': getattr(self, 'recall_ips', {}), 'commands': cmds,
                           'total_timeout': tt, 'read_timeout': rt, 'concurrency': cc,
                           'creds': getattr(self, 'recall_creds', {})},
                          f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _recall_order_sel(self, sel):
        """把选中的设备名按「设备列表顺序」排序后返回。

        recall_selected 是 set，list(set) 的顺序不确定（且每次运行都不一样），
        直接拿去回采会导致：即使并发度=1 也不是“按列表依次”，
        且报告/导出顺序每次都变。本函数统一兜底：
        按 self.devices 的插入顺序（与树显示顺序一致）排序，
        不在设备表里的名字保持原相对顺序排在末尾。
        """
        order = list(getattr(self, 'devices', {}).keys())
        pos = {n: i for i, n in enumerate(order)}
        known = [n for n in sel if n in pos]
        unknown = [n for n in sel if n not in pos]
        known.sort(key=lambda n: pos[n])
        return known + unknown

    def _recall_build_tree(self):
        tree = getattr(self, 'recall_tree', None)
        if tree is None:
            return
        tree.delete(*tree.get_children())
        self.recall_selected = set()
        self.recall_tree_iids = {}
        for name, dev in getattr(self, 'devices', {}).items():
            cfg = dev.get('config_file', '') or ''
            # v9.8：磁盘上真实存在的下发配置（设备拉走后已重命名为 end_<原名>），
            # 列里直接显示真实文件名，一眼看出这台开过局、以及比对用的是哪份文件
            try:
                _real_cfg = self._recall_resolve_config(dev)
                if _real_cfg:
                    cfg = os.path.basename(_real_cfg)
            except Exception:
                pass
            ip = self.recall_ips.get(name, '')
            cred = (getattr(self, 'recall_creds', {}) or {}).get(name, {}) or {}
            user_txt = cred.get('user', '') or ''
            pwd_txt = cred.get('pwd', '') or ''
            st = getattr(self, 'recall_cred_status', {}).get(name, '')
            if st == 'manual':
                status_text = '密码需手动'
                tag = ('cred_manual',)
            elif st == 'no_cfg':
                status_text = '无配置文件'
                tag = ('cred_manual',)
            else:
                status_text = '待回采'
                tag = ()
            # 探活结果（端口22连通性）覆盖状态列，使结果在树重建后仍可见
            liv = getattr(self, 'recall_liveness', {}).get(name)
            if liv:
                ls = liv[0]
                if ls == 'fail':
                    status_text = '⚠端口22不可达'
                    tag = ('cred_unreachable',)
                elif ls == 'noip':
                    status_text = '未配置IP'
                elif ls == 'ok' and status_text == '待回采':
                    status_text = '可达'
            iid = tree.insert('', tk.END,
                              values=('☑', name, user_txt, pwd_txt, cfg, ip, status_text),
                              tags=tag)
            self.recall_tree_iids[name] = iid
            self.recall_selected.add(name)

    def _recall_refresh_select_col(self):
        tree = getattr(self, 'recall_tree', None)
        if tree is None:
            return
        for iid in tree.get_children():
            vals = list(tree.item(iid, 'values'))
            name = vals[1]
            vals[0] = '☑' if name in self.recall_selected else '☐'
            tree.item(iid, values=vals)

    def _recall_on_click(self, event):
        tree = getattr(self, 'recall_tree', None)
        if tree is None:
            return
        iid = tree.identify_row(event.y)
        if not iid:
            return
        vals = list(tree.item(iid, 'values'))
        name = vals[1]
        if name in self.recall_selected:
            self.recall_selected.discard(name)
            vals[0] = '☐'
        else:
            self.recall_selected.add(name)
            vals[0] = '☑'
        tree.item(iid, values=vals)

    def _recall_get_ip_candidates(self, name):
        """从该设备下发 .cfg 提取管理IP候选（接口IP列表）。无 .cfg 时仅返回当前已填IP。"""
        candidates = []
        dev = getattr(self, 'devices', {}).get(name, {})
        cfg_path = self._recall_resolve_config(dev)
        if cfg_path:
            try:
                with open(cfg_path, 'r', encoding='utf-8', errors='ignore') as f:
                    info = ztp_recall.extract_config_access(f.read())
                candidates = [c[1] for c in info.get('ip_candidates') or []]
            except Exception:
                pass
        ip_current = self.recall_ips.get(name, '')
        if ip_current and ip_current not in candidates:
            candidates = [ip_current] + candidates
        return candidates

    def _recall_on_double(self, event):
        tree = getattr(self, 'recall_tree', None)
        if tree is None:
            return
        iid = tree.identify_row(event.y)
        if not iid:
            return
        vals = list(tree.item(iid, 'values'))
        name = vals[1]
        self._recall_open_edit(name)

    def _recall_extract_creds_from_cfg(self, name):
        """从该设备的下发 .cfg 提取 SSH 账号密码（明文 simple）。

        返回 (user, pwd, cfg_path)；提取不到返回 (None, None, None)。
        供编辑弹窗 / 添加弹窗自动预填，与自动回采引擎共用 extract_ssh_creds_from_cfg。
        """
        try:
            dev = getattr(self, 'devices', {}).get(name, {})
            cfg_path = self._recall_resolve_config(dev)
            if not cfg_path:
                return None, None, None
            user, pwd = ztp_recall.extract_ssh_creds_from_cfg(cfg_path)
            if user and pwd:
                return user, pwd, cfg_path
        except Exception:
            pass
        return None, None, None

    def _recall_open_edit(self, name):
        """双击 / 右键菜单打开的「编辑管理IP/凭据」三字段弹窗。

        打开时自动尝试从下发配置提取账号密码（刚刚实现的匹配功能）：
        若当前未手填密码，自动带出配置文件里的明文账号密码，不再需要手填；
        提取不到（密文/无 local-user）才提示手动填写。
        """
        ip_current = self.recall_ips.get(name, '')
        cred = self.recall_creds.get(name, {}) or {}
        user_current = cred.get('user', '')
        pwd_current = cred.get('pwd', '')
        candidates = self._recall_get_ip_candidates(name)

        # 自动匹配：未手填时才用配置文件提取结果预填（手填过的优先保留）
        auto_user, auto_pwd, cfg_path = self._recall_extract_creds_from_cfg(name)
        if not user_current and auto_user:
            user_current = auto_user
        if not pwd_current and auto_pwd:
            pwd_current = auto_pwd

        dlg = tk.Toplevel(self.root)
        dlg.title("编辑管理IP/凭据 - {}".format(name))
        dlg.transient(self.root)
        dlg.grab_set()
        ttk.Label(dlg, text="管理IP（候选来自下发配置，可选）").grid(row=0, column=0, sticky='e', padx=6, pady=4)
        ip_var = tk.StringVar(value=ip_current)
        ip_combo = ttk.Combobox(dlg, textvariable=ip_var, values=candidates, width=28)
        ip_combo.grid(row=0, column=1, padx=6, pady=4)
        ttk.Label(dlg, text="用户名").grid(row=1, column=0, sticky='e', padx=6, pady=4)
        user_var = tk.StringVar(value=user_current)
        ttk.Entry(dlg, textvariable=user_var, width=28).grid(row=1, column=1, padx=6, pady=4)
        ttk.Label(dlg, text="密码").grid(row=2, column=0, sticky='e', padx=6, pady=4)
        pwd_var = tk.StringVar(value=pwd_current)
        pwd_entry = ttk.Entry(dlg, textvariable=pwd_var, show='*', width=28)
        pwd_entry.grid(row=2, column=1, padx=6, pady=4)

        # 凭据来源提示 + 一键重新提取
        def _refresh_auto():
            u2, p2, c2 = self._recall_extract_creds_from_cfg(name)
            if u2 and p2:
                user_var.set(u2)
                pwd_var.set(p2)
                hint_var.set("已从下发配置自动匹配账号密码（{}）".format(os.path.basename(c2)))
                # 顺带刷新 IP 候选下拉
                cands2 = self._recall_get_ip_candidates(name)
                ip_combo['values'] = cands2
                if not ip_var.get() and cands2:
                    ip_var.set(cands2[0])
            else:
                hint_var.set("下发配置中未找到明文账号密码（密文或无 local-user），请手动填写")

        hint_var = tk.StringVar()
        if auto_user and auto_pwd:
            hint_var.set("已从下发配置自动匹配账号密码（{}）".format(os.path.basename(cfg_path)))
        else:
            hint_var.set("下发配置中未找到明文账号密码（密文或无 local-user），请手动填写")
        ttk.Label(dlg, textvariable=hint_var, foreground="#8B9BB0").grid(row=3, column=0, columnspan=2, padx=6, pady=(0, 4))

        def _ok():
            new_ip = ip_var.get().strip()
            new_user = user_var.get().strip()
            new_pwd = pwd_var.get().strip()
            if new_ip:
                self.recall_ips[name] = new_ip
            if new_user or new_pwd:
                self.recall_creds[name] = {'user': new_user, 'pwd': new_pwd}
                self.recall_cred_status[name] = 'ok'
            elif self.recall_cred_status.get(name) == 'manual':
                self.recall_cred_status[name] = 'ok'
            self._recall_save_config()
            self._recall_build_tree()
            dlg.destroy()

        btns = ttk.Frame(dlg)
        btns.grid(row=4, column=0, columnspan=2, pady=10)
        ttk.Button(btns, text="从下发配置提取", command=_refresh_auto).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text="确定", command=_ok).pack(side=tk.LEFT, padx=4)
        dlg.wait_window()

    def _recall_set_recall_ip(self, name, ip):
        """右键菜单「切换回采IP」：直接把某设备的回采IP设为指定候选，落盘并刷新树。"""
        self.recall_ips[name] = ip
        self._recall_save_config()
        self._recall_build_tree()
        self.recall_status_var.set("已将 {} 回采IP设为 {}".format(name, ip))

    def _recall_on_right_click(self, event):
        """回采设备列表右键菜单：快速切换回采IP / 打开编辑弹窗。"""
        tree = getattr(self, 'recall_tree', None)
        if tree is None:
            return
        iid = tree.identify_row(event.y)
        if not iid:
            return
        vals = list(tree.item(iid, 'values'))
        name = vals[1]
        candidates = self._recall_get_ip_candidates(name)
        current = self.recall_ips.get(name, '')
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="回采IP（当前：{}）".format(current or '未配置'), state='disabled')
        menu.add_separator()
        if candidates:
            for ip in candidates:
                mark = '  ◀当前' if ip == current else ''
                menu.add_command(label="{}{}".format(ip, mark),
                                 command=lambda ip=ip: self._recall_set_recall_ip(name, ip))
        else:
            menu.add_command(label="（无候选IP，可双击行编辑）", state='disabled')
        menu.add_separator()
        menu.add_command(label="编辑管理IP/凭据…", command=lambda: self._recall_open_edit(name))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _recall_select_all(self, on):
        tree = getattr(self, 'recall_tree', None)
        if tree is None:
            return
        self.recall_selected = set()
        for iid in tree.get_children():
            vals = list(tree.item(iid, 'values'))
            name = vals[1]
            if on:
                self.recall_selected.add(name)
                vals[0] = '☑'
            else:
                vals[0] = '☐'
            tree.item(iid, values=vals)

    def _recall_apply_default_creds(self):
        """把「SSH 凭据」区填写的默认账号密码，应用到所有凭据为空的设备。

        铁律：只补空，绝不覆盖已识别/已手填的凭据；IP 完全不动。
        （IP 各设备不同，一旦批量覆盖就乱套——这是上一版「应用到全部」的教训）
        """
        user = self.recall_user_var.get().strip()
        pwd = self.recall_pass_var.get().strip()
        if not user and not pwd:
            self.recall_status_var.set("请先填写默认用户名/密码，再点「应用到全部账号密码」")
            return
        applied = 0
        for name in getattr(self, 'devices', {}):
            cred = dict((getattr(self, 'recall_creds', {}) or {}).get(name, {}) or {})
            need = False
            if user and not (cred.get('user') or '').strip():
                cred['user'] = user
                need = True
            if pwd and not (cred.get('pwd') or '').strip():
                cred['pwd'] = pwd
                need = True
            if need:
                self.recall_creds[name] = cred
                self.recall_cred_status[name] = 'ok'
                applied += 1
        self._recall_save_config()
        self._recall_build_tree()
        self.recall_status_var.set("已将默认账号密码应用到 {} 台设备（只补空，未覆盖已填值，IP未动）".format(applied))

    def _recall_looks_like_ip(self, s):
        return bool(re.match(r'^\d{1,3}(\.\d{1,3}){3}$', (s or '').strip()))

    def _recall_parse_batch(self, text):
        """解析批量文本 → 填充 self.recall_ips / self.recall_creds。
        字段以 逗号/制表符/分号 分隔，空字段（占位留空）不会覆盖已填值：
          设备名,IP
          设备名,IP,用户名,密码
          设备名,,用户名,密码        # 只补账号密码，不动已填 IP
          设备名,,,密码              # 只补密码
          单列/多列纯 IP             # 按设备列表顺序填入尚未配置 IP 的设备
        返回 (applied, not_found) 供状态展示。
        """
        applied = 0
        not_found = []
        ip_queue = []
        names_in_order = list(getattr(self, 'devices', {}).keys())
        for ln in (text or '').splitlines():
            ln = ln.strip()
            if not ln:
                continue
            if re.search(r'[\t,;]', ln):
                # 单字符分隔，保留连续空列（如「设备名,,,密码」拆出 4 段）
                parts = re.split(r'[\t,;]', ln)
            else:
                parts = ln.split()
            parts = [p.strip() for p in parts]
            first = parts[0]
            if self._recall_looks_like_ip(first):
                # 纯 IP 列表（按设备列表顺序回填尚未配置 IP 的设备）
                ips = [p for p in parts if self._recall_looks_like_ip(p)]
                if ips:
                    ip_queue.extend(ips)
                elif parts:
                    not_found.append(ln)
            elif first in self.devices:
                name = first
                ip = parts[1] if len(parts) > 1 else ''
                user = parts[2] if len(parts) > 2 else ''
                pwd = parts[3] if len(parts) > 3 else ''
                changed = False
                if ip and self._recall_looks_like_ip(ip):
                    self.recall_ips[name] = ip
                    changed = True
                if user:
                    creds = self.recall_creds.setdefault(name, {'user': '', 'pwd': ''})
                    creds['user'] = user
                    changed = True
                if pwd:
                    creds = self.recall_creds.setdefault(name, {'user': '', 'pwd': ''})
                    creds['pwd'] = pwd
                    changed = True
                if changed:
                    applied += 1
                else:
                    not_found.append(ln)
            else:
                # 首字段既不是 IP 也不是已知设备名：视为设备名写错，提示而非吞掉其中的 IP
                not_found.append(first if first else ln)
        # 单列/多列纯 IP 按设备列表顺序回填到「尚未配置 IP」的设备（避免覆盖手动已填的）
        for name in names_in_order:
            if not self.recall_ips.get(name):
                if ip_queue:
                    self.recall_ips[name] = ip_queue.pop(0)
                    applied += 1
        for ip in ip_queue:
            not_found.append(ip)
        return applied, not_found

    def _recall_pick_suggested_ip(self, cands):
        """从 IP 候选里挑一个作为默认预填（按通用管理口倾向排序，仅作建议值；
        用户可在双击弹窗里从全部候选中点选切换）。cands: list of (iface, ip, mask)。
        """
        if not cands:
            return None

        def score(iface):
            s = iface.lower()
            if 'm-ge' in s or 'm-gigabit' in s or 'oob' in s:
                return 0
            if 'vlan-interface1' in s or s == 'vlan-interface1':
                return 1
            if 'loopback' in s:
                return 2
            if 'vlan-interface' in s:
                return 3
            return 4

        best = min(cands, key=lambda c: score(c[0]))
        return best[1]

    def _recall_extract_from_configs(self):
        """从每台设备的下发 .cfg（按 sn 定位）提取管理 IP 候选 + 账号密码，自动填入。
        密码为 cipher（密文）或无 local-user 的，标记需手动填写（设备表标黄）。
        """
        devices = getattr(self, 'devices', {}) or {}
        if not devices:
            self.recall_status_var.set("无设备可提取")
            return
        self.recall_cred_status = getattr(self, 'recall_cred_status', {})
        stats = {'full': 0, 'ip_only': 0, 'no_cfg': 0, 'cipher': 0}
        for name, dev in devices.items():
            cfg_path = self._recall_resolve_config(dev)
            if not cfg_path:
                stats['no_cfg'] += 1
                self.recall_cred_status[name] = 'no_cfg'
                continue
            try:
                with open(cfg_path, 'r', encoding='utf-8', errors='ignore') as f:
                    text = f.read()
            except Exception:
                stats['no_cfg'] += 1
                self.recall_cred_status[name] = 'no_cfg'
                continue
            info = ztp_recall.extract_config_access(text)
            cands = info.get('ip_candidates') or []
            suggested = self._recall_pick_suggested_ip(cands)
            if suggested:
                self.recall_ips[name] = suggested
            # 账号密码：优先选含 admin 的 simple 明文账号，否则第一个 simple 明文账号
            acct = None
            for a in info.get('accounts') or []:
                if a.get('pwd') and not a.get('cipher'):
                    acct = a
                    if 'admin' in a.get('user', '').lower():
                        break
            if acct and acct.get('pwd'):
                self.recall_creds[name] = {'user': acct['user'], 'pwd': acct['pwd']}
                self.recall_cred_status[name] = 'ok'
                stats['full'] += 1
            else:
                # cipher 或无 simple 明文 → 标黄待手动填写（双击行补，或用批量框）
                self.recall_cred_status[name] = 'manual'
                stats['ip_only'] += 1
                if any(a.get('cipher') for a in info.get('accounts') or []):
                    stats['cipher'] += 1
        self._recall_save_config()
        self._recall_build_tree()
        msg = "提取完成：完整 {} 台 / 仅IP(密码需手动) {} 台 / 无.cfg {} 台".format(
            stats['full'], stats['ip_only'], stats['no_cfg'])
        if stats['cipher']:
            msg += "（其中 {} 台密码为密文需手动填）".format(stats['cipher'])
        self.recall_status_var.set(msg)
        try:
            messagebox.showinfo("提取完成", msg)
        except Exception:
            pass

    def _recall_export_csv(self):
        """导出当前设备表的管理IP/账号/密码为 CSV（Excel 可编辑，utf-8-sig 带 BOM）。
        额外导出「IP候选」列：该设备下发 .cfg 里的全部接口 IP（分号分隔），便于在 Excel 里挑选正确管理口。
        """
        devices = getattr(self, 'devices', {}) or {}
        if not devices:
            try:
                messagebox.showinfo("提示", "无设备可导出")
            except Exception:
                pass
            return
        path = filedialog.asksaveasfilename(
            title="导出管理IP/账号/密码",
            initialdir=getattr(self, 'tftp_root_dir', ''),
            defaultextension=".csv",
            filetypes=[("CSV 文件", "*.csv"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            with open(path, 'w', encoding='utf-8-sig', newline='') as f:
                w = csv.writer(f)
                w.writerow(["设备名称", "SN", "管理IP", "用户名", "密码", "IP候选(分号分隔)"])
                for name, dev in devices.items():
                    ip = self.recall_ips.get(name, '')
                    cred = self.recall_creds.get(name, {}) or {}
                    # IP 候选：实时从该设备下发 .cfg 提取全部接口 IP（无 .cfg 则空）
                    cands = []
                    cfg_path = self._recall_resolve_config(dev)
                    if cfg_path:
                        try:
                            with open(cfg_path, 'r', encoding='utf-8', errors='ignore') as cf:
                                info = ztp_recall.extract_config_access(cf.read())
                            cands = [c[1] for c in (info.get('ip_candidates') or [])]
                        except Exception:
                            pass
                    w.writerow([name, dev.get('sn', ''), ip,
                                cred.get('user', ''), cred.get('pwd', ''),
                                ';'.join(cands)])
            self.recall_status_var.set("已导出IP/账号密码 CSV：{}".format(path))
            try:
                messagebox.showinfo("导出完成", "已导出 {} 台设备到：\n{}".format(len(devices), path))
            except Exception:
                pass
        except Exception as e:
            try:
                messagebox.showerror("导出失败", str(e))
            except Exception:
                pass

    def _recall_import_csv(self):
        """从 CSV 导入管理IP/账号/密码（按设备名称匹配；兼容 2/3/4/5 列写法）。"""
        path = filedialog.askopenfilename(
            title="从CSV导入管理IP/账号/密码",
            initialdir=getattr(self, 'tftp_root_dir', ''),
            filetypes=[("CSV 文件", "*.csv"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            with open(path, 'r', encoding='utf-8-sig', newline='') as f:
                rows = list(csv.reader(f))
        except Exception as e:
            try:
                messagebox.showerror("读取失败", str(e))
            except Exception:
                pass
            return
        if not rows:
            return
        # 跳过表头（首格含「设备」或为 name/device）
        start = 0
        head0 = (rows[0][0] or '').strip().lower() if rows[0] else ''
        if '设备' in (rows[0][0] or '') or head0 in ('name', 'device'):
            start = 1
        matched = 0
        not_found = []
        for row in rows[start:]:
            if not row:
                continue
            name = (row[0] or '').strip()
            if not name:
                continue
            if name not in getattr(self, 'devices', {}):
                not_found.append(name)
                continue
            matched += 1
            n = len(row)
            if n >= 5:
                ip, user, pwd = row[2].strip(), row[3].strip(), row[4].strip()
            elif n == 4:
                ip, user, pwd = row[2].strip(), row[3].strip(), ''
            elif n == 3:
                ip, user, pwd = row[2].strip(), '', ''
            elif n == 2:
                ip, user, pwd = row[1].strip(), '', ''
            else:
                ip = user = pwd = ''
            if ip:
                self.recall_ips[name] = ip
            if user or pwd:
                self.recall_creds[name] = {'user': user, 'pwd': pwd}
                self.recall_cred_status[name] = 'ok'
        self._recall_save_config()
        self._recall_build_tree()
        msg = "导入完成：匹配 {} 台".format(matched)
        if not_found:
            msg += "，未匹配 {} 台：{}".format(len(not_found), "、".join(not_found[:10]))
        self.recall_status_var.set(msg)
        try:
            messagebox.showinfo("导入完成", msg)
        except Exception:
            pass

    def _recall_apply_batch(self):
        text = getattr(self, 'recall_batch_text', None)
        if text is None:
            return
        raw = text.get('1.0', tk.END)
        applied, not_found = self._recall_parse_batch(raw)
        self._recall_save_config()
        self._recall_build_tree()
        if not_found:
            self.recall_status_var.set("已填入 {} 台；{} 个未匹配：{}".format(
                applied, len(not_found), ', '.join(not_found[:8])))
            try:
                messagebox.showwarning("部分未匹配",
                    "已填入 {} 台。以下 {} 项未匹配到设备（设备名需与列表完全一致）：\n{}".format(
                        applied, len(not_found), '\n'.join(not_found[:20])))
            except Exception:
                pass
        else:
            self.recall_status_var.set("已批量填入 {} 台管理IP/凭据".format(applied))

    def _recall_resolve_config(self, dev):
        """解析该设备「下发配置」的真实路径——比对 / 凭据提取 / IP候选 的唯一入口。

        v9.8 铁律：设备经 TFTP 拉走配置后，服务器会把 configuration/<SN>.cfg
        os.rename 成 end_<SN>.cfg（见 _maybe_rename_after_download），原文件随即不存在。
        若这里只认 {SN}.cfg，设备一开局就变成「未找到下发配置」→ 比对全量漏刷（假故障）。

        候选同时包含 end_ 前缀与原始名；多个命中时取 mtime 最新的一份：
        第二轮开局时 end_=上轮旧配置、{SN}.cfg=本轮新配置，新的才是本轮真正下发的那份
        （且 end_ 已存在时 TFTP 会跳过重命名，新配置就以 {SN}.cfg 的形式留在磁盘上）。
        """
        sn = dev.get('sn', '') or ''
        fname = dev.get('config_file', '') or ''
        base = os.path.join(self.tftp_root_dir, ZTP_TFTP_CONFIG_SUBDIR)
        cands = []

        def _add(p):
            if p and p not in cands:
                cands.append(p)

        if fname:
            fb = os.path.basename(fname)
            if not fb.lower().startswith('end_'):
                _add(os.path.join(base, 'end_' + fb))
            _add(os.path.join(base, fb))
        if sn:
            for ext in ('.cfg', '.txt', '.conf'):
                _add(os.path.join(base, 'end_' + sn + ext))
                _add(os.path.join(base, sn + ext))
        hits = []
        for p in cands:
            try:
                if os.path.isfile(p):
                    hits.append((os.path.getmtime(p), p))
            except Exception:
                continue
        if not hits:
            return None
        if len(hits) == 1:
            return hits[0][1]
        # mtime 新者优先；mtime 相同则按 cands 顺序（end_ 在前）取
        hits.sort(key=lambda h: (h[0], -cands.index(h[1])), reverse=True)
        return hits[0][1]

    def _recall_save_outputs(self, name, dev, per_cmd, config_text):
        """把单台设备的回采结果存档到 recall_outputs/，便于审计与离线复比。

        v9.7：写入前先 _clean_text() 去掉纯空行（设备回显的提示符 padding 噪声），
        让存档文件清爽可读、便于人工比对与 grep。
        """
        def _clean_text(text):
            """去掉纯空行；保留有效非空行（含缩进）；首尾 trim。"""
            lines = [ln for ln in (text or '').splitlines() if ln.strip()]
            return '\n'.join(lines).strip()

        base = os.path.join(self.tftp_root_dir, 'recall_outputs')
        try:
            os.makedirs(base, exist_ok=True)
        except Exception:
            return ''
        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        sn = dev.get('sn', '') or name
        path = os.path.join(base, '{}_{}.txt'.format(sn, ts))
        lines = [
            '# 回采存档 device={} sn={}'.format(name, sn),
            '# time={}'.format(ts),
            '',
        ]
        if (config_text or '').strip():
            lines.append('# ---- display current-configuration ----')
            lines.append(_clean_text(config_text))
            lines.append('')
        for cmd, out in (per_cmd or {}).items():
            if (out or '').strip() and (out or '').strip() != (config_text or '').strip():
                lines.append('# ---- {} ----'.format(cmd))
                lines.append(_clean_text(out))
                lines.append('')
        try:
            with open(path, 'w', encoding='utf-8') as f:
                f.write('\n'.join(lines))
            return path
        except Exception:
            return ''

    def _recall_find_latest_archive(self, sn):
        """返回 recall_outputs/ 下该 SN 最新一份存档的绝对路径；没有则返回 ''。"""
        base = os.path.join(self.tftp_root_dir, 'recall_outputs')
        if not os.path.isdir(base):
            return ''
        cands = [os.path.join(base, f) for f in os.listdir(base)
                 if f.startswith(sn + '_') and f.endswith('.txt')]
        if not cands:
            return ''
        return max(cands)  # 文件名含时间戳，字典序即时间序

    def _parse_archive(self, path):
        """解析存档文件，返回 (config_text, per_cmd)。

        存档格式：
          # ---- display current-configuration ----
          <dis cur 文本>
          # ---- dis version ----
          <输出>
        """
        config_text = ''
        per_cmd = {}
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                lines = f.read().splitlines()
        except Exception:
            return config_text, per_cmd
        cur_label = None
        buf = []
        for line in lines:
            m = re.match(r'^\s*#\s*----\s*(.+?)\s*----\s*$', line)
            if m:
                # 上一个 section 收尾
                if cur_label is not None:
                    if cur_label.lower().startswith('display current-configuration') or cur_label.lower() in ('dis cur',):
                        config_text = '\n'.join(buf).strip()
                    else:
                        per_cmd[cur_label] = '\n'.join(buf).strip()
                cur_label = m.group(1).strip()
                buf = []
            else:
                if cur_label is not None:
                    buf.append(line)
        # 收尾最后一段
        if cur_label is not None:
            if cur_label.lower().startswith('display current-configuration') or cur_label.lower() in ('dis cur',):
                config_text = '\n'.join(buf).strip()
            else:
                per_cmd[cur_label] = '\n'.join(buf).strip()
        return config_text, per_cmd

    def _recall_recompare(self):
        """离线复比：不连设备，直接用 recall_outputs/ 里每台设备最近的存档与当前下发配置重新比对。"""
        if getattr(self, '_recall_running', False):
            return
        sel = self._recall_order_sel(self.recall_selected)
        if not sel:
            messagebox.showinfo("提示", "请先在设备列表中选中至少一台设备")
            return
        self._recall_last_sel = list(sel)   # 离线复比也按列表顺序
        self._recall_running = True
        self.recall_run_btn.configure(state='disabled')
        try:
            self.recall_run_only_btn.configure(state='disabled')
        except Exception:
            pass
        self._recall_outcomes = []
        w = getattr(self, 'recall_report_text', None)
        if w is not None:
            w.configure(state='normal')
            w.delete('1.0', tk.END)
            w.insert(tk.END, "离线复比中…（读取存档，不连设备）\n")
            w.configure(state='disabled')
        total = len(sel)
        for name in sel:
            dev = self.devices.get(name, {})
            sn = dev.get('sn', '') or name
            path = self._recall_find_latest_archive(sn)
            if not path:
                res = {'error': '未找到该设备存档({})'.format(sn), 'cfg_note': ''}
            else:
                config_text, per_cmd = self._parse_archive(path)
                cfg_path = self._recall_resolve_config(dev)
                issued_text = ztp_recall.load_issued_config(cfg_path) if cfg_path else ''
                if issued_text:
                    expected = ztp_recall.extract_sysname(issued_text)
                    cmp = ztp_recall.compare_configs(issued_text, config_text, expected_sysname=expected)
                else:
                    cmp = None  # 无下发配置可比对，跳过（避免把运行配置误报为多余）
                res = {'error': None,
                       'cfg_note': os.path.basename(cfg_path) if cfg_path else '未找到下发配置',
                       'per_cmd': per_cmd, 'compare': cmp, 'config_text': config_text,
                       'archive': path}
            self._recall_append_result(name, res)
        self._recall_done(total)

    def _show_leak_popup(self):
        """v9.7：漏刷详情弹窗。

        复用 _recall_recompare 的核心链路（最新存档 + 当前 cfg + compare_configs），
        把所有设备的 missing 集中展示在一个 Toplevel 弹窗里：
          列表头：设备名 / 漏刷条数 / 状态 / 配置文件 / 存档
          详情区：选中某行后展示该设备的 missing 列表（带行号）
          操作：复制到剪贴板 / 导出 Excel / 关闭
        """
        try:
            import tkinter as tk
            from tkinter import ttk
        except Exception:
            pass
        dlg = tk.Toplevel(self.root)
        dlg.title("漏刷详情")
        dlg.transient(self.root)
        dlg.geometry('780x520')
        try:
            dlg.grab_set()
        except Exception:
            pass
        header = ttk.Frame(dlg)
        header.pack(fill=tk.X, padx=10, pady=(8, 4))
        ttk.Label(header,
                  text="比对源：dis cur（其他命令 dis version / dis dev man / dis lldp nei 的回采"
                       "仅存档供审计，不参与比对）",
                  foreground='#8B9BB0', wraplength=720).pack(anchor='w')
        ttk.Label(header,
                  text="missing = 下发配置里有但回采 dis cur 里没有的条目 = 真正漏刷。",
                  foreground='#8B9BB0', wraplength=720).pack(anchor='w')

        body = ttk.Frame(dlg)
        body.pack(fill=tk.BOTH, expand=True, padx=10, pady=4)
        cols = ('设备', '漏刷', '状态', 'cfg', '存档')
        tree = ttk.Treeview(body, columns=cols, show='headings', height=12)
        for k, w in [('设备', 140), ('漏刷', 70), ('状态', 130), ('cfg', 180), ('存档', 200)]:
            tree.heading(k, text=k)
            tree.column(k, width=w, anchor='w')
        vsb = ttk.Scrollbar(body, orient='vertical', command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.LEFT, fill=tk.Y)

        detail = tk.Text(dlg, height=10, wrap='word', state='disabled', bg='#F7F8FA')
        detail.pack(fill=tk.BOTH, expand=True, padx=10, pady=(2, 4))

        rows = []  # 收集 (name, missing, cfg_note, archive) 给"复制到剪贴板"用
        total_leak = 0
        for name, dev in getattr(self, 'devices', {}).items():
            sn = dev.get('sn', '') or name
            archive = self._recall_find_latest_archive(sn)
            if not archive:
                tree.insert('', tk.END,
                            values=(name, '-', '无存档', '-', '-'),
                            tags=('noarchive',))
                continue
            config_text, _ = self._parse_archive(archive)
            cfg_path = self._recall_resolve_config(dev)
            issued_text = ztp_recall.load_issued_config(cfg_path) if cfg_path else ''
            cmp = None
            cfg_note = os.path.basename(cfg_path) if cfg_path else '未找到下发配置'
            if issued_text and config_text:
                expected = ztp_recall.extract_sysname(issued_text)
                cmp = ztp_recall.compare_configs(issued_text, config_text, expected_sysname=expected)
            missing = (cmp or {}).get('missing') or []
            status = '无差异'
            if cmp and cmp.get('identity_ok') is False:
                status = '身份不符(比对不可信)'
            elif not config_text.strip():
                status = '存档为空'
            elif not issued_text:
                status = '无下发配置'
            elif missing:
                status = '有漏刷'
            arch_short = os.path.basename(archive)
            tree.insert('', tk.END,
                        values=(name, len(missing), status, cfg_note, arch_short),
                        tags=('leak',) if missing else ())
            total_leak += len(missing)
            rows.append((name, missing, cfg_note, archive))

        # 行选中 → 详情区显示 missing 列表
        def _on_sel(_evt):
            detail.configure(state='normal')
            detail.delete('1.0', tk.END)
            sel = tree.selection()
            if not sel:
                detail.configure(state='disabled')
                return
            vals = tree.item(sel[0], 'values')
            name = vals[0]
            row = next((r for r in rows if r[0] == name), None)
            if not row:
                detail.configure(state='disabled')
                return
            _, missing, cfg_note, archive = row
            if not missing:
                detail.insert(tk.END, '该设备无漏刷项。')
            else:
                detail.insert(tk.END, '设备: {}\ncfg: {}\n存档: {}\n\n漏刷项（{} 条）：\n'.format(
                    name, cfg_note, os.path.basename(archive), len(missing)))
                for i, line in enumerate(missing, 1):
                    detail.insert(tk.END, '{:3d}. {}\n'.format(i, line))
            detail.configure(state='disabled')

        tree.bind('<<TreeviewSelect>>', _on_sel)

        # 底部按钮行
        bar = ttk.Frame(dlg)
        bar.pack(fill=tk.X, padx=10, pady=(2, 8))
        ttk.Label(bar, text="合计漏刷: {} 条（共 {} 台设备有存档）".format(
            total_leak, sum(1 for r in rows))).pack(side=tk.LEFT, padx=4)
        def _copy():
            lines = []
            for name, missing, cfg_note, archive in rows:
                lines.append('## 设备 {} ({} 条)'.format(name, len(missing)))
                lines.append('cfg: {}    存档: {}'.format(cfg_note, os.path.basename(archive)))
                for line in missing:
                    lines.append('  - ' + line)
                lines.append('')
            text = '\n'.join(lines) if lines else '(无漏刷项)'
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(text)
                messagebox.showinfo("已复制", "漏刷清单已复制到剪贴板（{} 条 / {} 台）".format(
                    total_leak, len(rows)))
            except Exception as e:
                messagebox.showerror("复制失败", str(e))
        def _export_xlsx():
            # 复用本文件底部的 write_xlsx（无 pandas 依赖）
            path = filedialog.asksaveasfilename(
                title="导出漏刷清单为 Excel",
                defaultextension='.xlsx',
                filetypes=[('Excel', '*.xlsx')],
                initialfile='leak_{}.xlsx'.format(
                    datetime.now().strftime('%Y%m%d_%H%M%S')))
            if not path:
                return
            headers = ['设备', '序号', '漏刷条目', '配置文件', '存档']
            xlsx_rows = []
            for name, missing, cfg_note, archive in rows:
                if not missing:
                    continue
                for i, line in enumerate(missing, 1):
                    xlsx_rows.append([name, i, line, cfg_note, os.path.basename(archive)])
            try:
                write_xlsx(path, headers, xlsx_rows, sheet_name='漏刷明细')
                messagebox.showinfo("已导出", "保存到:\n" + path)
            except Exception as e:
                messagebox.showerror("导出失败", str(e))
        ttk.Button(bar, text="复制到剪贴板", command=_copy).pack(side=tk.RIGHT, padx=4)
        ttk.Button(bar, text="导出 Excel", command=_export_xlsx).pack(side=tk.RIGHT, padx=4)
        ttk.Button(bar, text="关闭", command=dlg.destroy).pack(side=tk.RIGHT, padx=4)

        # 空数据时给清晰提示
        if total_leak == 0:
            tree.insert('', tk.END,
                        values=('（无）', 0, '所有设备无漏刷', '', ''),
                        tags=('clean',))

    def _recall_probe(self):
        """并发探活：对选中的（或已配置IP的）设备做端口22 TCP 连通性检测，标红不可达设备。
        不登录、不耗凭据，仅验证 SSH 端口可达，避免批量回采时不可达设备硬扛满 total_timeout。
        """
        if getattr(self, '_recall_running', False):
            return
        sel = self._recall_order_sel(getattr(self, 'recall_selected', set()))
        devices = getattr(self, 'devices', {}) or {}
        if not sel:
            sel = [n for n in devices if self.recall_ips.get(n)]
        if not sel:
            try:
                messagebox.showinfo("提示", "没有可探活的设备（请先选中设备，或先用「从下发配置提取」/批量导入填好管理IP）")
            except Exception:
                pass
            return
        port = self.recall_port_var.get().strip() or '22'
        port = int(port) if port.isdigit() else 22
        self.recall_status_var.set("探活中…（{} 台）".format(len(sel)))
        threading.Thread(target=self._recall_probe_worker, args=(sel, port), daemon=True).start()

    def _recall_probe_worker(self, sel, port):
        from concurrent.futures import ThreadPoolExecutor, as_completed
        results = {}

        def _one(name):
            ip = self.recall_ips.get(name, '').strip()
            if not ip:
                return name, ('noip', '未配置IP')
            try:
                s = socket.create_connection((ip, port), timeout=3)
                s.close()
                return name, ('ok', '可达')
            except Exception as e:
                return name, ('fail', '端口{}不可达: {}'.format(port, str(e)[:60]))

        with ThreadPoolExecutor(max_workers=max(10, len(sel))) as ex:
            futs = {ex.submit(_one, n): n for n in sel}
            for fut in as_completed(futs):
                name, res = fut.result()
                results[name] = res

        def _refresh():
            tree = getattr(self, 'recall_tree', None)
            iids = getattr(self, 'recall_tree_iids', {})
            if tree is not None:
                for name, (status, detail) in results.items():
                    iid = iids.get(name)
                    if not iid:
                        continue
                    self.recall_liveness[name] = (status, detail)
                    vals = list(tree.item(iid, 'values'))
                    while len(vals) < 7:
                        vals.append('')
                    if status == 'fail':
                        vals[6] = '⚠端口22不可达'
                        try:
                            tree.item(iid, values=vals, tags=('cred_unreachable',))
                        except Exception:
                            pass
                    elif status == 'noip':
                        vals[6] = '未配置IP'
                        try:
                            tree.item(iid, values=vals)
                        except Exception:
                            pass
                    elif status == 'ok':
                        # 仅当原状态是“待回采”才改为“可达”，保留“密码需手动/无配置文件”提示
                        if vals[6] in ('待回采', '', None):
                            vals[6] = '可达'
                        try:
                            tree.item(iid, values=vals)
                        except Exception:
                            pass
            reachable = sum(1 for v in results.values() if v[0] == 'ok')
            unreachable = sum(1 for v in results.values() if v[0] == 'fail')
            noip = sum(1 for v in results.values() if v[0] == 'noip')
            msg = "探活完成：可达 {} / 不可达 {} / 未配IP {}".format(reachable, unreachable, noip)
            self.recall_status_var.set(msg)
            try:
                messagebox.showinfo("探活结果", msg +
                                    ("\n\n不可达设备将在回采中硬扛满超时，建议先修正其管理IP（双击行/右键切换）再回采。" if unreachable else ""))
            except Exception:
                pass

        self.root.after(0, _refresh)

    def _recall_rerun_failed(self):
        """批量部署复盘：仅重跑上次回采中「失败 / 跳过(未配置管理IP)」的设备。
        自动从 _recall_outcomes 筛出 error 设备，设为选中并立即重跑（沿用已配置的管理IP/凭据）。
        """
        if getattr(self, '_recall_running', False):
            try:
                messagebox.showinfo("提示", "回采进行中，请稍候")
            except Exception:
                pass
            return
        outcomes = getattr(self, '_recall_outcomes', [])
        if not outcomes:
            try:
                messagebox.showinfo("提示", "暂无可重跑的回采结果，请先执行一次回采")
            except Exception:
                pass
            return
        failed = self._recall_order_sel([name for name, res in outcomes if res.get('error')])
        if not failed:
            try:
                messagebox.showinfo("提示", "上次回采无失败/跳过设备，无需重跑")
            except Exception:
                pass
            return
        self.recall_selected = set(failed)
        self._recall_build_tree()  # 重建以反映选中态（checkbox + 高亮）
        self.recall_status_var.set("已选 {} 台失败/跳过设备，开始重跑…".format(len(failed)))
        self._recall_run()

    def _recall_run(self, do_compare=True):
        if getattr(self, '_recall_running', False):
            return
        # 互斥：自动回采运行中禁止手动回采（避免两套并发 SSH 打架）
        _aeng = getattr(self, '_auto_recall_engine', None)
        if _aeng is not None and _aeng.is_running():
            messagebox.showinfo("提示", "自动回采正在运行，请先点「停止」再手动回采")
            return
        if ztp_recall is None:
            messagebox.showerror("错误", "回采模块未加载（ztp_recall.py 缺失或语法错误）")
            return
        sel = self._recall_order_sel(self.recall_selected)
        if not sel:
            messagebox.showinfo("提示", "请先在设备列表中选中至少一台设备")
            return
        self._recall_last_sel = list(sel)   # 记住列表顺序，收尾按此顺序重排结果
        self._recall_running = True
        self._recall_outcomes = []   # 收集每台结果，供收尾汇总
        self.recall_run_btn.configure(state='disabled')
        try:
            self.recall_run_only_btn.configure(state='disabled')
        except Exception:
            pass
        # 读取并持久化用户自定义命令（主线程读取，避免工作线程访问 Tk 变量）
        cmds = [c.strip() for c in self.recall_cmds_text.get('1.0', tk.END).splitlines() if c.strip()]
        if not cmds:
            cmds = list(self.DEFAULT_RECALL_CMDS)
        self.recall_cmds = cmds
        self._recall_save_config()
        user = self.recall_user_var.get().strip()
        pwd = self.recall_pass_var.get()
        port = self.recall_port_var.get().strip() or '22'
        port = int(port) if port.isdigit() else 22
        try:
            total_timeout = int(self.recall_total_timeout_var.get().strip() or '120')
        except Exception:
            total_timeout = 120
        try:
            read_timeout = int(self.recall_read_timeout_var.get().strip() or '8')
        except Exception:
            read_timeout = 8
        try:
            concurrency = int(self.recall_concurrency_var.get().strip() or '10')
        except Exception:
            concurrency = 10
        if concurrency < 1:
            concurrency = 1
        if concurrency > 50:
            concurrency = 50
        # 清空上次结果
        w = getattr(self, 'recall_report_text', None)
        if w is not None:
            w.configure(state='normal')
            w.delete('1.0', tk.END)
            w.insert(tk.END, "回采中…（共 {} 台，并发 {}{}）\n".format(
                len(sel), concurrency, '' if do_compare else '，仅回采不比对'))
            w.configure(state='disabled')
        # 重置选中设备的状态列为「回采中…」（主线程，安全）
        tree = getattr(self, 'recall_tree', None)
        iids = getattr(self, 'recall_tree_iids', {})
        if tree is not None:
            for name in sel:
                iid = iids.get(name)
                if iid:
                    vals = list(tree.item(iid, 'values'))
                    if len(vals) < 7:
                        vals = vals + [''] * (7 - len(vals))
                    vals[6] = '回采中…'
                    try:
                        tree.item(iid, values=vals)
                    except Exception:
                        pass
        self.recall_status_var.set("回采中…（{} 台）".format(len(sel)))
        threading.Thread(target=self._recall_worker,
                         args=(sel, cmds, user, pwd, port, total_timeout, read_timeout, concurrency, do_compare),
                         daemon=True).start()

    def _recall_worker(self, sel, cmds, user, pwd, port, total_timeout=120, read_timeout=8, concurrency=10, do_compare=True):
        from concurrent.futures import ThreadPoolExecutor, as_completed
        total = len(sel)
        done = [0]

        def _task(name):
            ip = self.recall_ips.get(name, '').strip()
            dev = self.devices.get(name, {})
            cfg_path = self._recall_resolve_config(dev)
            if not cfg_path:
                cfg_note = "未找到(期望 configuration/{sn}.cfg 或 end_{sn}.cfg)".format(sn=dev.get('sn', '') or '?')
                issued_text = ''
            else:
                cfg_note = os.path.basename(cfg_path)
                issued_text = ztp_recall.load_issued_config(cfg_path)
            if not ip:
                return name, {'error': '未配置管理IP', 'cfg_note': cfg_note}
            dev_user, dev_pwd = user, pwd
            creds = getattr(self, 'recall_creds', {}).get(name)
            if isinstance(creds, dict):
                if creds.get('user'):
                    dev_user = creds['user']
                if creds.get('pwd'):
                    dev_pwd = creds['pwd']
            per_cmd, raw, err, truncated = ztp_recall.ssh_recall_commands(
                ip, dev_user, dev_pwd, cmds, port=port, read_timeout=read_timeout, total_timeout=total_timeout)
            if err:
                return name, {'error': err, 'cfg_note': cfg_note, 'per_cmd': per_cmd}
            config_text = ztp_recall.find_config_block(per_cmd)
            compare_skipped = False
            if issued_text and not do_compare:
                # 本次仅回采：用户选择不比对（下发配置在盘，只是不跑 compare）
                cmp = None
                compare_skipped = True
            elif issued_text:
                expected = ztp_recall.extract_sysname(issued_text)
                cmp = ztp_recall.compare_configs(issued_text, config_text, expected_sysname=expected)
            else:
                # 无下发配置可比对：不跑比对（否则会把整份运行配置误报为"多余"），仅展示回采结果
                cmp = None
            try:
                archive = self._recall_save_outputs(name, dev, per_cmd, config_text)
            except Exception:
                archive = ''
            return name, {'error': None, 'cfg_note': cfg_note, 'per_cmd': per_cmd,
                          'compare': cmp, 'config_text': config_text, 'archive': archive,
                          'truncated': truncated, 'compare_skipped': compare_skipped}

        # 并发度由界面「并发数」控制：1=按列表依次串行，N=同时最多 N 台
        max_workers = max(1, min(int(concurrency or 1), max(1, total)))
        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            futures = {ex.submit(_task, name): name for name in sel}
            for fut in as_completed(futures):
                try:
                    name, res = fut.result()
                except Exception as e:
                    name = futures[fut]
                    res = {'error': '线程异常: {}'.format(e), 'cfg_note': ''}
                done[0] += 1
                self.root.after(0, self._recall_append_result, name, res)
                self.root.after(0, self._recall_update_status, name, res)
                self.root.after(0, self._recall_set_status,
                                "回采中… (完成 {}/{})".format(done[0], total))
        self.root.after(0, self._recall_done, total)

    def _recall_set_status(self, msg):
        if hasattr(self, 'recall_status_var'):
            self.recall_status_var.set(msg)

    def _recall_update_status(self, name, res):
        """回采过程中实时刷新设备列表「状态」列（主线程调用）。
        状态优先级：未配置IP跳过 > 失败 > 身份不符(比对不可信) > 可能不完整 > 完成。"""
        tree = getattr(self, 'recall_tree', None)
        iids = getattr(self, 'recall_tree_iids', {})
        iid = iids.get(name)
        if tree is None or not iid:
            return
        vals = list(tree.item(iid, 'values'))
        if len(vals) < 7:
            vals = vals + [''] * (7 - len(vals))
        if res.get('error'):
            st = '跳过' if '未配置管理IP' in res['error'] else '失败'
        else:
            cmp = res.get('compare')
            if res.get('compare_skipped'):
                st = '已回采(未对比)'
            elif cmp and cmp.get('identity_ok') is False:
                st = '⚠身份不符'
            elif res.get('truncated'):
                st = '完成(可能不完整)'
            else:
                st = '完成'
        vals[6] = st
        try:
            if st == '⚠身份不符':
                tree.item(iid, values=vals, tags=('cred_ident_fail',))
            else:
                tree.item(iid, values=vals)
        except Exception:
            pass

    def _recall_result_text(self, name, res):
        """生成单台设备的回采结果文本（纯字符串，不碰 Tk）。

        抽成独立函数，供两处复用：
          · 回采过程中实时追加（按完成先后）
          · 收尾时按设备列表顺序重排报告正文
        """
        if res.get('error'):
            return "【{}】\n  状态：回采失败 - {}\n  下发配置：{}\n\n".format(
                name, res['error'], res.get('cfg_note', ''))
        cmp = res.get('compare')
        text = (
            "【{}】\n"
            "  下发配置：{}\n"
        ).format(name, res.get('cfg_note', ''))
        if res.get('compare_skipped'):
            text += "  比对：本次仅回采，未比对（需要时点「离线复比(用存档)」或「回采并对比」）\n"
        elif cmp is None:
            text += "  比对：未找到可比对的下发配置，已跳过（仅展示回采结果）\n"
        else:
            ident = cmp.get('identity_ok')
            if ident is True:
                ident_str = "一致 ✓"
            elif ident is False:
                ident_str = "不一致 ✗ (运行sysname={})".format(cmp.get('running_sysname'))
            else:
                ident_str = "未知"
            text += (
                "  身份配对：{}\n"
                "  命中 {}/{} 条；漏配 {} 条；多余(真) {} 条；干扰项 {} 条\n"
            ).format(ident_str,
                     cmp.get('matched_count', 0), cmp.get('issued_count', 0),
                     len(cmp.get('missing', [])), len(cmp.get('extra_real', [])),
                     len(cmp.get('extra_interference', [])))
            if ident is False:
                # 身份校验失败：下发配置适用于 expected_sysname，但实际连到的设备是 running_sysname，
                # 两者不是同一台。下方「漏配/多余」只是与错误设备的差异，绝不能作为刷机结果判定依据。
                text += (
                    "  ⚠⚠ 身份校验失败 —— 比对结果不可信！\n"
                    "     本配置适用于「{}」，但实际连到的设备是「{}」，并非同一台。\n"
                    "     下方漏配/多余明细已隐藏，请勿据此判定刷机结果，"
                    "请先核对管理IP / 凭据 / 设备SN 映射是否串设备。\n"
                ).format(cmp.get('expected_sysname') or '(未知)', cmp.get('running_sysname') or '(未知)')
        if res.get('archive'):
            text += "  存档：{}\n".format(res['archive'])
        if res.get('truncated'):
            text = ("  ⚠ 回采可能不完整：未在超时内收到结束符 #9999（可能被设备卡住或连接中断），"
                    "本次比对仅供参考！\n") + text
        if cmp is not None and cmp.get('identity_ok') is not False:
            # 身份不符时不再展示漏配/多余明细（已在上方提示不可信），避免误导现场
            if cmp.get('missing'):
                text += "  —— 漏刷(下发但运行中没有)：\n"
                for m in cmp['missing'][:80]:
                    text += "      - {}\n".format(m)
                if len(cmp['missing']) > 80:
                    text += "      ...(其余 {} 条省略)\n".format(len(cmp['missing']) - 80)
            if cmp.get('extra_real'):
                text += "  —— 多余配置(运行中有、下发没有，需确认)：\n"
                for m in cmp['extra_real'][:80]:
                    text += "      + {}\n".format(m)
        # 其他采集命令（dis version / dev man / lldp 等）原样展示
        per_cmd = res.get('per_cmd', {}) or {}
        config_text = res.get('config_text', '')
        other = [(cmd, out) for cmd, out in per_cmd.items()
                 if out.strip() and out.strip() != config_text.strip()]
        if other:
            text += "  —— 其他采集命令：\n"
            for cmd, out in other:
                text += "    [{}]\n".format(cmd)
                lines = out.splitlines()
                if len(lines) > 300:
                    text += '\n'.join(lines[:300]) + "\n      ...(其余 {} 行省略)\n".format(len(lines) - 300)
                else:
                    text += '\n'.join(lines) + "\n"
        text += "\n"
        return text

    def _recall_append_result(self, name, res):
        """实时追加一台的结果（并发时按完成先后，顺序是乱的，
        最终顺序由 _recall_done 统一重排）。"""
        if not hasattr(self, '_recall_outcomes'):
            self._recall_outcomes = []
        self._recall_outcomes.append((name, res))
        w = getattr(self, 'recall_report_text', None)
        if w is None:
            return
        self._recall_insert(self._recall_result_text(name, res))

    def _recall_insert(self, text):
        w = getattr(self, 'recall_report_text', None)
        if w is None:
            return
        w.configure(state='normal')
        w.insert(tk.END, text)
        w.configure(state='disabled')
        w.see(tk.END)

    def _recall_done(self, total):
        self._recall_running = False
        self.recall_run_btn.configure(state='normal')
        try:
            self.recall_run_only_btn.configure(state='normal')
        except Exception:
            pass
        # 汇总：完成/失败/跳过台数 + 截断提示 + 失败设备名单 + 漏刷设备，插入报告顶部便于快速定位
        outcomes = getattr(self, '_recall_outcomes', [])
        # 先按「设备列表顺序」归一化：并发时实时追加是按完成先后（乱序），
        # 排序后报告正文 / 失败名单 / 漏刷名单 / 导出 Excel 全部与设备列表一致。
        order = getattr(self, '_recall_last_sel', []) or [n for n, _ in outcomes]
        pos = {n: i for i, n in enumerate(order)}
        outcomes.sort(key=lambda x: pos.get(x[0], len(order) + 1))
        self._recall_outcomes = outcomes
        ok = sum(1 for _, r in outcomes if not r.get('error'))
        skip = sum(1 for _, r in outcomes
                   if r.get('error') and '未配置管理IP' in r['error'])
        fail = total - ok - skip
        trunc = sum(1 for _, r in outcomes if r.get('truncated'))
        failed = [n for n, r in outcomes
                  if r.get('error') and '未配置管理IP' not in r['error']]
        # 漏刷设备：回采成功(无 error)但下发配置未完全生效（missing>0）
        # 身份不符的「漏刷」是串设备造成的假差异，单独列出、绝不混入真正的漏刷清单
        leak = []
        ident_fail = []
        for n, r in outcomes:
            if r.get('error'):
                continue
            cmp = r.get('compare')
            if not cmp:
                continue
            mc = len(cmp.get('missing', []))
            if mc > 0:
                if cmp.get('identity_ok') is False:
                    ident_fail.append((n, mc, cmp.get('running_sysname', '') or ''))
                else:
                    leak.append((n, mc))
        leak.sort(key=lambda x: x[1], reverse=True)
        summary = "=== 汇总：完成 {} / 失败 {} / 跳过 {} （共 {} 台）===\n".format(
            ok, fail, skip, total)
        if trunc:
            summary += "⚠ 其中 {} 台回采可能不完整（未在超时内收到结束符 #9999，比对仅供参考）\n".format(trunc)
        if failed:
            summary += "失败设备：" + ", ".join(failed) + "\n"
        if ident_fail:
            summary += ("⚠ 身份不符（比对不可信，勿当漏刷）：" +
                        ", ".join("{}→实际连到{}".format(n, rs) for n, _, rs in ident_fail) + "\n")
        if leak:
            summary += "漏刷设备（共 {} 台，按漏刷条数降序）：\n".format(len(leak))
            for n, mc in leak[:30]:
                summary += "  - {}：漏 {} 条\n".format(n, mc)
            if len(leak) > 30:
                summary += "  ...(其余 {} 台省略)\n".format(len(leak) - 30)
        summary += "\n"
        w = getattr(self, 'recall_report_text', None)
        if w is not None:
            w.configure(state='normal')
            # 清掉实时追加（含"回采中…"占位行），按设备列表顺序重新渲染
            w.delete('1.0', tk.END)
            w.insert(tk.END, summary)
            for name, res in outcomes:
                w.insert(tk.END, self._recall_result_text(name, res))
            w.configure(state='disabled')
            w.see('1.0')
        if trunc:
            self.recall_status_var.set("回采 {} 台：完成{} 失败{} 跳过{}（⚠{}台可能不完整）".format(
                total, ok, fail, skip, trunc))
        else:
            self.recall_status_var.set("回采 {} 台：完成{} 失败{} 跳过{}".format(total, ok, fail, skip))
        if leak:
            self.recall_status_var.set(self.recall_status_var.get() + "（{}台漏刷）".format(len(leak)))

    def _recall_export(self):
        w = getattr(self, 'recall_report_text', None)
        if w is None:
            return
        content = w.get('1.0', tk.END)
        if not content.strip() or '尚无结果' in content:
            messagebox.showinfo("提示", "暂无可导出的结果")
            return
        path = os.path.join(self.tftp_root_dir, 'recall_report_{}.txt'.format(
            datetime.now().strftime('%Y%m%d_%H%M%S')))
        try:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(content)
            messagebox.showinfo("导出成功", "报告已保存：\n{}".format(path))
        except Exception as e:
            messagebox.showerror("导出失败", str(e))

    def _recall_export_leak_xlsx(self):
        """把本次回采中「漏刷」设备及其漏刷配置行导出为 Excel，并附每设备的完整对账上下文
        （真多余条数 / 干扰项条数），便于发现场/客户复核「有没有刷成功」。"""
        outcomes = getattr(self, '_recall_outcomes', [])
        if not outcomes:
            try:
                messagebox.showinfo("提示", "暂无可导出的回采结果，请先执行回采")
            except Exception:
                pass
            return
        rows = []
        total_real = 0
        total_inter = 0
        ident_fail_devs = 0
        for name, res in outcomes:
            if res.get('error'):
                continue
            cmp = res.get('compare')
            if not cmp:
                continue
            missing = cmp.get('missing', []) or []
            if not missing:
                continue
            extra_real = cmp.get('extra_real', []) or []
            extra_inter = cmp.get('extra_interference', []) or []
            total_real += len(extra_real)
            total_inter += len(extra_inter)
            identity_ok = cmp.get('identity_ok')
            id_str = '是' if identity_ok is True else ('否' if identity_ok is False else '未知')
            if identity_ok is False:
                ident_fail_devs += 1
            dev = getattr(self, 'devices', {}).get(name, {})
            sn = dev.get('sn', '')
            model = dev.get('model', '')
            ip = self.recall_ips.get(name, '')
            for m in missing:
                rows.append([name, sn, model, ip, len(missing), m, len(extra_real), len(extra_inter), id_str])
        if not rows:
            try:
                messagebox.showinfo("提示", "本次回采无漏刷设备，无需导出")
            except Exception:
                pass
            return
        try:
            ts = datetime.now().strftime('%Y%m%d_%H%M%S')
            path = os.path.join(self.tftp_root_dir, 'recall_leak_{}.xlsx'.format(ts))
            headers = ["设备名称", "SN", "型号", "管理IP", "漏刷条数", "漏刷配置行", "真多余条数", "干扰项条数", "身份配对"]
            write_xlsx(path, headers, rows, sheet_name="漏刷明细")
            dev_count = len({r[0] for r in rows})
            warn = ""
            if ident_fail_devs:
                warn = "\n⚠ 注意：其中 {} 台身份不符，其漏刷明细为串设备造成的假差异，不可信，已用「身份配对=否」标出，请先核对管理IP/SN映射。".format(ident_fail_devs)
            try:
                messagebox.showinfo("导出成功",
                                    "漏刷清单已导出：\n{}\n（共 {} 台设备、{} 条漏刷配置行；"
                                    "另有真多余 {} 条、已知干扰项 {} 条）{}".format(
                                        path, dev_count, len(rows), total_real, total_inter, warn))
            except Exception:
                pass
        except Exception as e:
            try:
                messagebox.showerror("导出失败", str(e))
            except Exception:
                pass

    def _recall_export_summary_xlsx(self):
        """把本次回采做成「每台一行」的总览对账表，便于一眼核对/转发客户。
        一台一行：设备名/SN/型号/管理IP/回采状态/漏刷条数/真多余条数/干扰项条数/身份配对。
        """
        outcomes = getattr(self, '_recall_outcomes', [])
        if not outcomes:
            try:
                messagebox.showinfo("提示", "暂无可导出的回采结果，请先执行回采")
            except Exception:
                pass
            return
        rows = []
        for name, res in outcomes:
            dev = getattr(self, 'devices', {}).get(name, {})
            sn = dev.get('sn', '')
            model = dev.get('model', '')
            ip = self.recall_ips.get(name, '')
            if res.get('error'):
                err = res['error']
                if '未配置管理IP' in err:
                    status = '跳过(未配置管理IP)'
                else:
                    status = '失败({})'.format(err[:40])
                rows.append([name, sn, model, ip, status, 0, 0, 0, ''])
                continue
            cmp = res.get('compare')
            if not cmp:
                rows.append([name, sn, model, ip, '仅采集(无下发配置可比对)', 0, 0, 0, ''])
                continue
            missing = cmp.get('missing', []) or []
            extra_real = cmp.get('extra_real', []) or []
            extra_inter = cmp.get('extra_interference', []) or []
            identity_ok = cmp.get('identity_ok')
            truncated = res.get('truncated')
            parts = []
            if missing:
                parts.append('漏刷{}条'.format(len(missing)))
            if extra_real:
                parts.append('真多余{}条'.format(len(extra_real)))
            if identity_ok is False:
                parts.append('⚠身份不符(比对不可信)')
            if truncated:
                parts.append('⚠可能不完整')
            if not parts:
                parts.append('一致')
            status = '；'.join(parts)
            id_str = '是' if identity_ok is True else ('否' if identity_ok is False else '未知')
            rows.append([name, sn, model, ip, status, len(missing), len(extra_real), len(extra_inter), id_str])
        try:
            ts = datetime.now().strftime('%Y%m%d_%H%M%S')
            path = os.path.join(self.tftp_root_dir, 'recall_summary_{}.xlsx'.format(ts))
            headers = ["设备名称", "SN", "型号", "管理IP", "回采状态", "漏刷条数", "真多余条数", "干扰项条数", "身份配对"]
            write_xlsx(path, headers, rows, sheet_name="对账汇总")
            dev_count = len(rows)
            leak_dev = sum(1 for r in rows if isinstance(r[5], int) and r[5] > 0)
            try:
                messagebox.showinfo("导出成功",
                                    "对账汇总已导出：\n{}\n（共 {} 台设备，其中 {} 台有漏刷）".format(path, dev_count, leak_dev))
            except Exception:
                pass
        except Exception as e:
            try:
                messagebox.showerror("导出失败", str(e))
            except Exception:
                pass

    def _recall_clear(self):
        w = getattr(self, 'recall_report_text', None)
        if w is None:
            return
        w.configure(state='normal')
        w.delete('1.0', tk.END)
        w.insert(tk.END, "（尚无结果。选中设备、填好凭据与管理IP后，点「回采并对比」。）")
        w.configure(state='disabled')

    # ============================================================ 自动回采（纯新增，跟随 TFTP 开局事件）
    def on_tftp_config_downloaded(self, filename):
        """TFTP 传输完成回调（由 TFTP 服务器线程调用）：转交自动回采引擎入队。"""
        try:
            eng = self._auto_recall_ensure_engine()
            if eng is not None:
                eng.notify_config_downloaded(filename)
        except Exception as e:
            try:
                self.log_message('自动回采信号处理异常: %s' % e)
            except Exception:
                pass

    def _auto_recall_ensure_engine(self):
        """懒创建自动回采引擎（首次由 TFTP 事件或回采页按钮触发）。"""
        if getattr(self, '_auto_recall_engine', None) is not None:
            return self._auto_recall_engine
        if auto_recall is None:
            return None
        # 回采页状态兜底初始化（TFTP 事件可能早于用户进入回采页）
        if not hasattr(self, 'recall_ips'):
            _ips, _cmds, _tt, _rt, _creds, _cc = self._recall_load_config()
            self.recall_ips = _ips
            self.recall_cmds = _cmds
            self.recall_creds = _creds
        if not hasattr(self, 'recall_creds'):
            self.recall_creds = {}
        self._auto_recall_cfg = self._auto_recall_read_cfg_values()
        self._auto_recall_engine = auto_recall.AutoRecallEngine(self)
        self._auto_recall_load_state()
        return self._auto_recall_engine

    def _auto_recall_read_cfg_values(self):
        """读取 recall_config.json 中的自动回采参数（不创建 Tk 变量，任意线程安全）。"""
        vals = {'concurrency': 10, 'probe_timeout': 600}
        try:
            path = os.path.join(self.tftp_root_dir, 'recall_config.json')
            if os.path.isfile(path):
                with open(path, 'r', encoding='utf-8') as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    try:
                        vals['concurrency'] = int(d.get('auto_concurrency', 10))
                    except Exception:
                        pass
                    try:
                        vals['probe_timeout'] = int(d.get('auto_probe_timeout', 600))
                    except Exception:
                        pass
        except Exception:
            pass
        return vals

    def _auto_recall_start(self):
        eng = self._auto_recall_ensure_engine()
        if eng is None:
            messagebox.showerror("错误", "自动回采模块未加载（auto_recall.py 缺失或语法错误）")
            return
        if eng.is_running():
            messagebox.showinfo("提示", "自动回采已在运行中")
            return
        if getattr(self, '_recall_running', False):
            messagebox.showinfo("提示", "手动回采正在运行，请先等它结束或停止")
            return
        cmds = [c.strip() for c in self.recall_cmds_text.get('1.0', tk.END).splitlines() if c.strip()]
        if not cmds:
            cmds = list(self.DEFAULT_RECALL_CMDS)
        self.recall_cmds = cmds
        user = self.recall_user_var.get().strip()
        pwd = self.recall_pass_var.get()
        port = self.recall_port_var.get().strip() or '22'
        # 凭据校验（启动前堵死，避免启动后才发现没密码）
        # v9.7：凭据源 = 全局 OR cfg 自动提取（任意一个能拿到凭据即可启动）
        # - 全局填了就走全局（兜底）
        # - 全局没填但勾选了凭据自动提取 且 至少一台设备的 cfg 能提取到明文密码
        has_global = bool(user) and bool(pwd)
        has_cfg_extract = False
        cfg_extract_devices = 0
        cred_extract = bool(getattr(self, 'auto_cred_extract_var', None)
                            and self.auto_cred_extract_var.get())
        if cred_extract and not has_global:
            for dev_name, dev in getattr(self, 'devices', {}).items():
                sn_raw = str(dev.get('sn', '') or '')
                # SN 归一化（与引擎一致）
                sn_norm = sn_raw.upper().replace(':', '').replace('-', '')
                if not sn_norm:
                    continue
                try:
                    u, p, _ = eng._creds_from_cfg(dev_name, sn_norm)
                except Exception:
                    u, p = None, None
                if u and p:
                    has_cfg_extract = True
                    cfg_extract_devices += 1
                    break  # 找到一个就够了，全局校验不卡多台
        if not (has_global or has_cfg_extract):
            if not cred_extract:
                messagebox.showwarning(
                    "缺少 SSH 凭据",
                    "请二选一：\n1. 上方「SSH 凭据」区填写用户名 + 密码\n2. 勾选「凭据自动从下发配置提取」"
                    "\n\n（当前凭据自动提取未勾选，且全局凭据区为空）")
            else:
                messagebox.showwarning(
                    "缺少 SSH 凭据",
                    "自动从下发配置提取失败，且全局凭据区为空。\n"
                    "可能原因：\n"
                    "· 设备列表没有设备\n"
                    "· 设备的下发配置不存在（configuration/<SN>.cfg 或设备拉走后的 end_<SN>.cfg）\n"
                    "· cfg 里 local-user 用了 cipher/hash 密文（不可逆）\n"
                    "\n请勾选 + 全局填一份兜底，或者手动修改 cfg 用 simple 明文。")
            try:
                self.recall_user_var.get()
            except Exception:
                pass
            try:
                self.nametowidget(self.recall_user_var._name).focus_set()
            except Exception:
                pass
            return
        # 设备列表校验：至少要有设备（防止空启动）
        if not self.devices:
            messagebox.showwarning("无设备", "请先在「设备」页添加设备再启动自动回采")
            return
        # 全局凭据已就位，引擎仍支持 recall_creds[name] 每设备覆盖；自动回采启动时统一锁一份快照
        try:
            conc = int(self.auto_concurrency_var.get().strip() or '10')
        except Exception:
            conc = 10
        try:
            pto = int(self.auto_probe_timeout_var.get().strip() or '600')
        except Exception:
            pto = 600
        if conc < 1:
            conc = 1
        if conc > 50:
            conc = 50
        if pto < 30:
            pto = 30
        self._auto_recall_save_state()
        # 切换按钮文字与颜色（虎橙→深灰，提示已运行）
        try:
            self.auto_recall_start_btn.config(text="■ 停止自动回采",
                                              bg='#4B5563', activebackground='#3B4250',
                                              command=self._auto_recall_stop)
        except Exception:
            pass
        self.auto_recall_status_var.set("🟢 自动回采运行中")
        threading.Thread(target=eng.start,
                         args=(conc, pto, user, pwd, port, cmds, cred_extract),
                         daemon=True).start()

    def _auto_recall_stop(self):
        eng = getattr(self, '_auto_recall_engine', None)
        if eng is None or not eng.is_running():
            return
        # 立刻把按钮切回启动态（用户感知已停止）
        try:
            self.auto_recall_start_btn.config(text="启动自动回采",
                                              bg='#E8832A', activebackground='#D67218',
                                              command=self._auto_recall_start)
        except Exception:
            pass
        self.auto_recall_status_var.set("自动回采未启动")
        threading.Thread(target=eng.stop, daemon=True).start()

    def _auto_recall_retry_failed(self):
        eng = getattr(self, '_auto_recall_engine', None)
        if eng is None:
            return
        threading.Thread(target=eng.retry_failed, daemon=True).start()

    def _auto_recall_reset_done(self):
        eng = getattr(self, '_auto_recall_engine', None)
        if eng is None:
            return
        if messagebox.askyesno("确认", "确定清空「已成功」标记吗？配置重新下发后将重新回采。"):
            threading.Thread(target=eng.reset_done, daemon=True).start()

    def _auto_recall_log(self, msg):
        try:
            self.root.after(0, self._auto_recall_log_ui, msg)
        except Exception:
            pass

    def _auto_recall_log_ui(self, msg):
        w = getattr(self, 'auto_recall_log_text', None)
        if w is None:
            return
        try:
            w.configure(state='normal')
            w.insert(tk.END, msg + '\n')
            while int(w.index('end-1c').split('.')[0]) > 500:   # 日志上限 500 行
                w.delete('1.0', '2.0')
            w.configure(state='disabled')
            w.see(tk.END)
        except Exception:
            pass

    def _auto_recall_refresh_counts(self):
        eng = getattr(self, '_auto_recall_engine', None)
        if eng is None:
            return
        try:
            self.root.after(0, self._auto_recall_refresh_counts_ui, eng.counts())
            self._auto_recall_save_state()
        except Exception:
            pass

    def _auto_recall_refresh_counts_ui(self, c):
        v = getattr(self, 'auto_recall_status_var', None)
        if v is not None:
            try:
                pending = c.get('pending', 0)
            except Exception:
                pending = 0
            try:
                probing = c.get('probing', 0)
            except Exception:
                probing = 0
            try:
                done = c.get('done', 0)
            except Exception:
                done = 0
            try:
                failed = c.get('failed', 0)
            except Exception:
                failed = 0
            v.set("探测 {} / 采集中 {} / 已完成 {} / 失败 {}".format(probing, pending, done, failed))
            # 五列计数实时刷新（保留标签前缀，仅替换数字）
            for var, val, prefix in (
                (getattr(self, 'auto_count_pending_var', None), pending, '待入队'),
                (getattr(self, 'auto_count_probing_var', None), probing, '探测中'),
                (getattr(self, 'auto_count_running_var', None), pending, '采集中'),
                (getattr(self, 'auto_count_done_var', None), done, '已完成'),
                (getattr(self, 'auto_count_failed_var', None), failed, '失败'),
            ):
                if var is not None:
                    try:
                        var.set('{}:{}'.format(prefix, val))
                    except Exception:
                        pass
        eng = getattr(self, '_auto_recall_engine', None)
        btn = getattr(self, 'auto_recall_start_btn', None)
        if btn is not None and eng is not None:
            try:
                if eng.is_running():
                    btn.configure(state='normal')
                    cur = btn.cget('text')
                    if '停止' not in cur:
                        btn.config(text='■ 停止自动回采',
                                   bg='#4B5563', activebackground='#3B4250',
                                   command=self._auto_recall_stop)
                else:
                    cur = btn.cget('text')
                    if '启动' not in cur:
                        btn.config(text='启动自动回采',
                                   bg='#E8832A', activebackground='#D67218',
                                   command=self._auto_recall_start)
                        try:
                            self.auto_recall_status_var.set("自动回采未启动")
                        except Exception:
                            pass
            except Exception:
                pass

    def _auto_recall_on_device_result(self, name, sn_norm, ok, detail, archive):
        try:
            self.root.after(0, self._auto_recall_on_device_result_ui, name, sn_norm, ok, detail, archive)
        except Exception:
            pass

    def _auto_recall_on_device_result_ui(self, name, sn_norm, ok, detail, archive):
        """自动回采完成时联动刷新设备列表「状态」列（仅覆盖待回采/可达等中间态，不干扰手动回采）。"""
        tree = getattr(self, 'recall_tree', None)
        iids = getattr(self, 'recall_tree_iids', {})
        iid = iids.get(name)
        if tree is not None and iid:
            try:
                vals = list(tree.item(iid, 'values'))
                while len(vals) < 7:
                    vals.append('')
                if vals[6] in ('待回采', '可达', '', None, '回采中…'):
                    vals[6] = detail
                    if ok and '漏刷' in detail:
                        tree.item(iid, values=vals, tags=('cred_ident_fail',))
                    else:
                        tree.item(iid, values=vals)
            except Exception:
                pass

    def _auto_recall_save_state(self):
        """自动回采状态（成功/失败标记 + 参数）持久化到 recall_config.json（不碰 ztp_config.json）。"""
        eng = getattr(self, '_auto_recall_engine', None)
        if eng is None:
            return
        try:
            done, failed = eng.state_snapshot()
            path = os.path.join(self.tftp_root_dir, 'recall_config.json')
            d = {}
            if os.path.isfile(path):
                try:
                    with open(path, 'r', encoding='utf-8') as f:
                        d = json.load(f)
                except Exception:
                    d = {}
            if not isinstance(d, dict):
                d = {}
            d['auto_done'] = done
            d['auto_failed'] = failed
            try:
                d['auto_concurrency'] = int(self.auto_concurrency_var.get().strip() or '10')
            except Exception:
                pass
            try:
                d['auto_probe_timeout'] = int(self.auto_probe_timeout_var.get().strip() or '600')
            except Exception:
                pass
            try:
                if getattr(self, 'auto_cred_extract_var', None) is not None:
                    d['auto_cred_extract'] = bool(self.auto_cred_extract_var.get())
            except Exception:
                pass
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(d, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _auto_recall_load_state(self):
        """从 recall_config.json 恢复自动回采的成功/失败标记（跨重启幂等）。"""
        eng = getattr(self, '_auto_recall_engine', None)
        if eng is None:
            return
        try:
            path = os.path.join(self.tftp_root_dir, 'recall_config.json')
            if not os.path.isfile(path):
                return
            with open(path, 'r', encoding='utf-8') as f:
                d = json.load(f)
            if isinstance(d, dict):
                eng.restore_state(d.get('auto_done') or {}, d.get('auto_failed') or {})
                try:
                    if getattr(self, 'auto_cred_extract_var', None) is not None:
                        self.auto_cred_extract_var.set(bool(d.get('auto_cred_extract', True)))
                except Exception:
                    pass
        except Exception:
            pass

    def _auto_recall_purge_sns(self, sn_norms):
        """设备删除/清空已下发标记时联动清理自动回采状态（None=全清）。"""
        eng = getattr(self, '_auto_recall_engine', None)
        if eng is None:
            return
        try:
            eng.purge_sns(sn_norms)
            self._auto_recall_save_state()
        except Exception:
            pass

    def _format_duration(self, seconds):
        """把秒数格式化为 Xm Ys / Xh Ym Zs"""
        try:
            seconds = float(seconds)
        except Exception:
            return "-"
        if seconds < 0:
            return "-"
        if seconds < 60:
            return "%.1fs" % seconds
        minutes, sec = divmod(int(seconds), 60)
        if minutes < 60:
            return "%dm %ds" % (minutes, sec)
        hours, minutes = divmod(minutes, 60)
        return "%dh %dm %ds" % (hours, minutes, sec)
    
    def _infer_device_from_filename(self, filename):
        """根据文件名反推设备 SN 与设备名称"""
        base = os.path.basename(filename or "")
        if not base:
            return "", ""
        # 优先匹配已录入设备中的 config_file / version_file / patch_file
        for dev_name, dev in getattr(self, 'devices', {}).items():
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
    
    def _human_size(self, size):
        """字节转人类可读"""
        try:
            size = float(size)
        except Exception:
            return "-"
        if size < 0:
            return "-"
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if size < 1024.0:
                return "%.1f %s" % (size, unit)
            size /= 1024.0
        return "%.1f PB" % size
    
    def _get_history_log_path(self):
        """返回 TFTP 传输日志路径"""
        root_dir = getattr(self, 'tftp_root_var', None)
        if root_dir:
            root_dir = root_dir.get() or self.tftp_root_dir
        else:
            root_dir = self.tftp_root_dir
        return os.path.join(root_dir, 'logs', 'tftp_transfers.log')
    
    def refresh_connection_history(self):
        """从 tftp_transfers.log 加载并刷新连接记录"""
        log_path = self._get_history_log_path()
        rows = []
        if os.path.isfile(log_path):
            try:
                with open(log_path, 'r', encoding='utf-8') as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            rec = json.loads(line)
                            rows.append(rec)
                        except Exception:
                            continue
            except Exception as e:
                self.log_message("读取连接记录失败: %s" % e)
        
        # 按时间倒序，最多 1000 条
        rows.sort(key=lambda r: r.get('timestamp', ''), reverse=True)
        self._history_total_count = len(rows)
        self._history_rows = []
        for rec in rows[:1000]:
            filename = rec.get('filename', '')
            sn, dev_name = self._infer_device_from_filename(filename)
            # 如果记录里已有 client，尝试拆出纯 IP
            client = rec.get('client', '')
            client_ip = client.split(':')[0] if client else ''
            # 文件类型推断
            lower_name = filename.lower()
            if lower_name.endswith('.cfg'):
                ftype = "配置文件"
            elif lower_name.endswith(('.ipe', '.bin', '.cc', '.img')):
                ftype = "版本文件"
            elif lower_name.endswith('.py'):
                ftype = "脚本"
            elif 'patch' in lower_name:
                ftype = "补丁"
            else:
                ftype = "其他"
            # 总耗时与速度
            elapsed = rec.get('elapsed_sec', 0)
            speed = rec.get('speed_bps', 0)
            filesize = rec.get('filesize', 0)
            values = (
                rec.get('timestamp', ''),
                client_ip,
                sn or "未知",
                dev_name or "-",
                filename,
                ftype,
                self._human_size(filesize),
                rec.get('status', ''),
                self._format_duration(elapsed),
                self._human_size(speed) + '/s' if speed else '-'
            )
            # 预先生成可搜索文本，方便按 SN/IP/文件名/状态等任意字段过滤
            search_text = ' '.join(str(v) for v in values).lower()
            self._history_rows.append((values, search_text))
        
        self._apply_history_filter()
    
    def _apply_history_filter(self):
        """根据搜索框关键字过滤连接记录并刷新 Treeview"""
        for item in self.history_tree.get_children():
            self.history_tree.delete(item)
        
        keyword = self.history_filter_var.get().strip().lower()
        shown = 0
        for values, search_text in getattr(self, '_history_rows', []):
            if not keyword or keyword in search_text:
                self.history_tree.insert('', tk.END, values=values)
                shown += 1
        
        log_path = self._get_history_log_path()
        total = getattr(self, '_history_total_count', 0)
        if keyword:
            self.history_status_var.set("记录文件: %s (共 %d 条，匹配 '%s' 显示 %d 条)" % (log_path, total, keyword, shown))
        else:
            self.history_status_var.set("记录文件: %s (共 %d 条)" % (log_path, total))
    
    def _clear_history_filter(self):
        """清空搜索条件并重置显示"""
        self.history_filter_var.set('')
        self._apply_history_filter()
    
    def export_connection_history(self):
        """导出连接记录为 CSV"""
        file_path = filedialog.asksaveasfilename(
            title="导出连接记录",
            defaultextension=".csv",
            filetypes=[("CSV文件", "*.csv"), ("所有文件", "*.*")]
        )
        if not file_path:
            return
        try:
            import csv
            with open(file_path, 'w', newline='', encoding='utf-8-sig') as f:
                writer = csv.writer(f)
                writer.writerow(["时间", "客户端IP", "设备SN", "设备名称", "文件名", "类型",
                                 "文件大小(B)", "状态", "总耗时(s)", "平均速度(B/s)"])
                for item in self.history_tree.get_children():
                    values = self.history_tree.item(item, "values")
                    writer.writerow(values)
            self.log_message("连接记录已导出到: %s" % file_path)
            messagebox.showinfo("导出成功", "连接记录已导出到:\n%s" % file_path)
        except Exception as e:
            messagebox.showerror("导出失败", "导出连接记录失败：%s" % str(e))
    
    def clear_connection_history(self):
        """清空连接记录文件"""
        if not messagebox.askyesno("确认清空", "确定要清空所有连接历史记录吗？此操作不可恢复。"):
            return
        log_path = self._get_history_log_path()
        try:
            if os.path.isfile(log_path):
                with open(log_path, 'w', encoding='utf-8') as f:
                    f.write('')
            self.refresh_connection_history()
            self.log_message("已清空连接记录: %s" % log_path)
            messagebox.showinfo("清空完成", "连接历史记录已清空。")
        except Exception as e:
            messagebox.showerror("清空失败", "清空连接记录失败：%s" % str(e))
    
    def create_menu(self):
        """创建菜单栏"""
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)
        
        # 文件菜单
        file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="文件", menu=file_menu)
        file_menu.add_command(label="导入配置", command=self.import_config)
        file_menu.add_command(label="导出配置", command=self.export_config)
        file_menu.add_separator()
        file_menu.add_command(label="退出", command=self.on_closing)
        
        # 工具菜单
        tools_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="工具", menu=tools_menu)
        tools_menu.add_command(label="创建默认目录", command=self.create_default_dirs)
        tools_menu.add_command(label="刷新网卡/IP 列表", command=self.update_ip_info)
        tools_menu.add_command(label="清空缓存", command=self.clear_cache)
        tools_menu.add_separator()
        tools_menu.add_command(label="创建设备桌面快捷方式", command=self.create_desktop_shortcut)
        tools_menu.add_command(label="最小化到系统托盘", command=self._minimize_to_tray)
        
        # 帮助菜单
        help_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="帮助", menu=help_menu)
        help_menu.add_command(label="使用说明", command=self.show_help)
        help_menu.add_command(label="检查更新", command=lambda: self._check_update(manual=True))
        help_menu.add_command(label="关于", command=self.show_about)
    
    # 添加所有缺失的方法的简化实现
    def import_devices_from_file(self):
        """从文件批量导入设备"""
        # 提供选择：从文件导入或下载模板
        choice = messagebox.askyesnocancel(
            "批量导入设备",
            "选择操作：\n是(Y) - 从文件导入设备\n否(N) - 下载导入模板\n取消 - 退出"
        )
        
        if choice is None:  # 取消
            return
        elif choice is False:  # 下载模板
            file_path = filedialog.asksaveasfilename(
                title="保存设备导入模板",
                defaultextension=".xlsx",
                filetypes=[
                    ("Excel文件", "*.xlsx"),
                    ("CSV文件", "*.csv"),
                    ("JSON文件", "*.json")
                ]
            )
            if file_path:
                try:
                    template_content = self.get_device_template_content()
                    if file_path.endswith('.csv'):
                        with open(file_path, 'w', encoding='utf-8-sig') as f:
                            f.write(template_content)
                    elif file_path.endswith('.xlsx'):
                        # 纯标准库生成 xlsx（无 pandas/openpyxl 依赖）
                        headers = ['设备名称', 'SN序列号', '设备型号', '版本文件', '配置文件', '补丁文件']
                        sample = [
                            ['SW-Core-01', '210235A2V45249P0000R', 'S6800G', 'S6800G-CMW710-R8307P60.ipe', '210235A2V45249P0000R', 's6800g-cmw710-system-patch-r8307p60hs01.bin'],
                            ['SW-Access-01', '210235A2V45249P0000T', 'S5590EI', 'S5590EI-CMW710-R8307P10.ipe', '210235A2V45249P0000T', 's5590ei-cmw710-system-patch-r8307p10hs05.bin'],
                            ['SW-Agg-01', '219801A3R56245V0000G', 'S9800G', 'S9800G-CMW710-R8307P60.ipe', '219801A3R56245V0000G', 's9800g-cmw710-system-patch-r8307p60hs01.bin'],
                        ]
                        try:
                            write_xlsx(file_path, headers, sample, sheet_name='设备列表')
                        except Exception as e:
                            messagebox.showerror("错误", "生成Excel模板失败: {}".format(str(e)))
                            return
                    elif file_path.endswith('.json'):
                        lines = template_content.strip().split('\n')
                        headers = lines[0].split(',')
                        devices = []
                        for line in lines[1:]:
                            values = line.split(',')
                            device = dict(zip(headers, values))
                            devices.append(device)
                        with open(file_path, 'w', encoding='utf-8') as f:
                            json.dump(devices, f, ensure_ascii=False, indent=2)
                    
                    messagebox.showinfo("成功", "模板已保存到: {}".format(file_path))
                    self.log_message("已保存设备导入模板: {}".format(file_path))
                except Exception as e:
                    messagebox.showerror("错误", "保存模板失败: {}".format(str(e)))
            return
        
        # 从文件导入
        file_path = filedialog.askopenfilename(
            title="选择设备列表文件",
            filetypes=[
                ("所有支持格式", "*.csv;*.xlsx;*.json"),
                ("Excel文件", "*.xlsx;*.xls"),
                ("CSV文件", "*.csv"),
                ("JSON文件", "*.json")
            ]
        )
        
        if not file_path:
            return
        
        try:
            imported_devices = []
            file_ext = os.path.splitext(file_path)[1].lower()
            
            if file_ext in ['.xlsx', '.xls']:
                # 优先用 pandas（功能最全），不可用时回退到纯标准库解析
                try:
                    import pandas as pd
                    df = None
                    error_messages = []

                    # 方法1: 使用openpyxl引擎
                    try:
                        df = pd.read_excel(file_path, engine='openpyxl')
                    except Exception as e:
                        error_messages.append("openpyxl引擎: {}".format(str(e)))

                    # 方法2: 如果openpyxl失败，尝试xlrd引擎
                    if df is None:
                        try:
                            df = pd.read_excel(file_path, engine='xlrd')
                        except Exception as e:
                            error_messages.append("xlrd引擎: {}".format(str(e)))

                    # 方法3: 如果都失败，尝试先转换为CSV再读取
                    if df is None:
                        try:
                            import tempfile
                            with tempfile.NamedTemporaryFile(suffix='.csv', delete=False, encoding='utf-8') as tmp_file:
                                temp_df = pd.read_excel(file_path, engine='openpyxl')
                                temp_df.to_csv(tmp_file.name, index=False, encoding='utf-8-sig')
                                df = pd.read_csv(tmp_file.name, encoding='utf-8-sig')
                                os.unlink(tmp_file.name)
                        except Exception as e:
                            error_messages.append("CSV转换方法: {}".format(str(e)))

                    if df is None:
                        raise ImportError("; ".join(error_messages))

                    # 检查必需的列
                    required_columns = ['设备名称', 'SN序列号', '设备型号']
                    missing_columns = [col for col in required_columns if col not in df.columns]
                    if missing_columns:
                        messagebox.showerror("导入失败", "Excel文件缺少必需的列: {}".format(', '.join(missing_columns)))
                        return

                    for _, row in df.iterrows():
                        device_data = {
                            'device_name': _format_field(row['设备名称']),
                            'sn': _format_field(row['SN序列号']).replace(':', '').replace('-', '').upper(),
                            'model': _format_field(row['设备型号']),
                            'version_file': _format_field(row.get('版本文件', '')),
                            'config_file': _format_field(row.get('配置文件', '')),
                            'patch_file': _format_field(row.get('补丁文件', '')),
                        }
                        if device_data['device_name']:
                            imported_devices.append(device_data)

                except ImportError:
                    # 回退：纯标准库解析我们自己导出的 xlsx（inlineStr 格式）
                    try:
                        headers, rows = read_xlsx_simple(file_path)
                        col = {h: i for i, h in enumerate(headers)}
                        required_columns = ['设备名称', 'SN序列号', '设备型号']
                        missing_columns = [c for c in required_columns if c not in col]
                        if missing_columns:
                            messagebox.showerror("导入失败", "Excel文件缺少必需的列: {}".format(', '.join(missing_columns)))
                            return
                        for r in rows:
                            device_data = {
                                'device_name': _cell_str(r, col, '设备名称'),
                                'sn': _cell_str(r, col, 'SN序列号').replace(':', '').replace('-', '').upper(),
                                'model': _cell_str(r, col, '设备型号'),
                                'version_file': _cell_str(r, col, '版本文件'),
                                'config_file': _cell_str(r, col, '配置文件'),
                                'patch_file': _cell_str(r, col, '补丁文件'),
                            }
                            if device_data['device_name']:
                                imported_devices.append(device_data)
                    except Exception as e2:
                        messagebox.showerror("导入失败",
                            "无法读取Excel（pandas/openpyxl 均未安装，且标准库解析失败）：\n{}".format(str(e2)))
                        return
                except Exception as e:
                    messagebox.showerror("导入错误", "读取Excel文件时出错: {}\n\n请检查文件格式和编码".format(str(e)))
                    return
                    
            elif file_ext == '.csv':
                # 导入CSV文件
                with open(file_path, 'r', encoding='utf-8-sig') as f:
                    import csv
                    reader = csv.DictReader(f)
                    for row in reader:
                        device_data = {
                            'device_name': _format_field(row.get('设备名称', '')),
                            'sn': _format_field(row.get('SN序列号', '').replace(':', '').replace('-', '').upper()),
                            'model': _format_field(row.get('设备型号', '')),
                            'version_file': _format_field(row.get('版本文件', '')),
                            'config_file': _format_field(row.get('配置文件', '')),
                            'patch_file': _format_field(row.get('补丁文件', ''))
                        }
                        imported_devices.append(device_data)
                        
            elif file_ext == '.json':
                # 导入JSON文件
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        for item in data:
                            device_data = {
                                'device_name': _format_field(item.get('设备名称', '')),
                                'sn': _format_field(item.get('SN序列号', '').replace(':', '').replace('-', '').upper()),
                                'model': _format_field(item.get('设备型号', '')),
                                'version_file': _format_field(item.get('版本文件', '')),
                                'config_file': _format_field(item.get('配置文件', '')),
                                'patch_file': _format_field(item.get('补丁文件', ''))
                            }
                            imported_devices.append(device_data)
            
            # 导入设备到系统
            added_count = 0
            skipped_count = 0
            
            for device_data in imported_devices:
                device_name = device_data['device_name']
                sn = device_data['sn']
                
                # 检查必需字段
                if not device_name or not sn or not device_data['model']:
                    skipped_count += 1
                    continue
                
                # 检查是否已存在
                if device_name in self.devices:
                    skipped_count += 1
                    continue
                
                # 添加设备
                self.devices[device_name] = device_data
                added_count += 1
            
            # 更新界面
            self.update_device_list()
            self.update_script_device_list()
            
            # 显示结果
            message = "导入完成！\n成功导入: {} 台设备".format(added_count)
            if skipped_count > 0:
                message += "\n跳过: {} 台设备（重复或信息不完整）".format(skipped_count)
            
            messagebox.showinfo("导入结果", message)
            self.log_message(f"批量导入设备: 成功{added_count}台，跳过{skipped_count}台")
            self.prompt_regenerate_after_change("批量导入设备: 成功{}台".format(added_count))
            
        except Exception as e:
            messagebox.showerror("导入失败", f"导入设备列表失败: {str(e)}")
    
    def _find_config_file_for_sn(self, sn):
        """根据 SN 在配置目录里找配置文件：返回 {SN}.cfg / {SN}.txt 的文件名，找不到返回空串。
        单设备添加 (on_sn_changed) 与粘贴SN批量建 (paste_sn_add_devices) 共用此逻辑。"""
        if not sn:
            return ""
        # 优先用户自定义的配置目录
        config_dirs = []
        custom = getattr(self, 'config_dir', None)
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
                            self.log_message(
                                "SN {} 只剩 end_{}{}（这台已开局过）；重新开局请先「清空已下发标记」".format(sn, sn, ext))
                        except Exception:
                            pass
                        return f"end_{sn}{ext}"
        return ""

    def ensure_device_template(self):
        """首次启动自动在 exe 同目录生成「设备导入模板.xlsx」（无 pandas 依赖）。"""
        tmpl = os.path.join(self.tftp_root_dir, "设备导入模板.xlsx")
        if os.path.exists(tmpl):
            return
        headers = ['设备名称', 'SN序列号', '设备型号', '版本文件', '配置文件', '补丁文件']
        rows = [[''] * len(headers) for _ in range(3)]
        try:
            write_xlsx(tmpl, headers, rows, sheet_name='设备列表')
            self.log_message("已自动生成设备导入模板: {}".format(tmpl))
        except Exception as e:
            self.log_message("生成设备导入模板失败: {}".format(str(e)))

    def load_template_devices(self):
        """一键加载 exe 同目录的设备导入模板.xlsx 到设备列表（省去文件选择）。"""
        tmpl = os.path.join(self.tftp_root_dir, "设备导入模板.xlsx")
        if not os.path.exists(tmpl):
            try:
                self.ensure_device_template()
            except Exception as e:
                messagebox.showerror("错误", "模板不存在且无法生成: {}".format(str(e)))
                return
        try:
            headers, rows = read_xlsx_simple(tmpl)
        except Exception as e:
            messagebox.showerror("读取失败", "无法读取模板: {}".format(str(e)))
            return
        col = {h: i for i, h in enumerate(headers)}
        required = ['设备名称', 'SN序列号', '设备型号']
        if any(k not in col for k in required):
            messagebox.showerror("模板格式错误", "缺少必需列: " + ", ".join(required))
            return
        added = 0
        for r in rows:
            name = _cell_str(r, col, '设备名称')
            if not name:
                continue
            sn = _cell_str(r, col, 'SN序列号').replace(':', '').replace('-', '').upper()
            model = _cell_str(r, col, '设备型号')
            if not sn or not model:
                continue
            if name in self.devices:
                continue
            self.devices[name] = {
                'device_name': name,
                'sn': sn,
                'model': model,
                'version_file': _cell_str(r, col, '版本文件'),
                'config_file': _cell_str(r, col, '配置文件'),
                'patch_file': _cell_str(r, col, '补丁文件'),
            }
            added += 1
        self.update_device_list()
        self.update_script_device_list()
        messagebox.showinfo("完成", "已从模板加载 {} 台设备".format(added))
        if added:
            self.prompt_regenerate_after_change("从模板加载设备: {}台".format(added))

    def paste_sn_add_devices(self):
        """从剪贴板读取多行 SN，每行建一台设备（设备名称=SN，其余字段空）。"""
        try:
            raw = self.root.clipboard_get()
        except Exception:
            raw = ""
        if not raw or not raw.strip():
            messagebox.showinfo("提示", "剪贴板为空，请先复制一列 SN（每行一个）再点此按钮。")
            return
        added = 0
        skipped = 0
        for line in raw.splitlines():
            sn = line.strip().replace(':', '').replace('-', '').upper()
            if not sn:
                continue
            if sn in self.devices:
                skipped += 1
                continue
            # 自动查找配置文件（{SN}.cfg / {SN}.txt），复用与单设备添加相同的查找逻辑
            config_file = self._find_config_file_for_sn(sn)
            self.devices[sn] = {
                'device_name': sn,
                'sn': sn,
                'model': '',
                'version_file': '',
                'config_file': config_file,
                'patch_file': '',
            }
            added += 1
        self.update_device_list()
        self.update_script_device_list()
        msg = "已批量添加 {} 台设备".format(added)
        if skipped:
            msg += "（跳过 {} 台已存在）".format(skipped)
        messagebox.showinfo("完成", msg)
        if added:
            self.prompt_regenerate_after_change("粘贴SN批量建: {}台".format(added))

    def export_devices_to_file(self):
        """导出设备列表到文件"""
        if not self.devices:
            messagebox.showwarning("警告", "没有设备可以导出")
            return
        
        file_path = filedialog.asksaveasfilename(
            title="保存设备列表文件",
            defaultextension=".xlsx",
            filetypes=[
                ("Excel文件", "*.xlsx"),
                ("CSV文件", "*.csv"),
                ("JSON文件", "*.json"),
                ("所有文件", "*.*")
            ]
        )
        
        if not file_path:
            return
        
        try:
            file_ext = os.path.splitext(file_path)[1].lower()
            
            if file_ext == '.xlsx':
                # 导出Excel文件（纯标准库，无 pandas/openpyxl 依赖）
                try:
                    devices_data = []
                    for device_name, device_info in self.devices.items():
                        devices_data.append([
                            _format_field(device_info.get('device_name', device_name)),
                            _format_field(device_info.get('sn', '')),
                            _format_field(device_info.get('model', '')),
                            _format_field(device_info.get('version_file', '')),
                            _format_field(device_info.get('config_file', '')),
                            _format_field(device_info.get('patch_file', '')),
                        ])
                    headers = ['设备名称', 'SN序列号', '设备型号', '版本文件', '配置文件', '补丁文件']
                    write_xlsx(file_path, headers, devices_data, sheet_name='设备列表')
                except Exception as e:
                    messagebox.showerror("错误", "导出Excel文件失败: {}".format(str(e)))
                    return
                    
            elif file_ext == '.csv':
                # 导出CSV文件
                with open(file_path, 'w', encoding='utf-8-sig', newline='') as f:
                    import csv
                    fieldnames = ['设备名称', 'SN序列号', '设备型号', '版本文件', '配置文件', '补丁文件']
                    writer = csv.DictWriter(f, fieldnames=fieldnames)
                    writer.writeheader()
                    
                    for device_name, device_info in self.devices.items():
                        writer.writerow({
                            '设备名称': _format_field(device_info.get('device_name', device_name)),
                            'SN序列号': _format_field(device_info.get('sn', '')),
                            '设备型号': _format_field(device_info.get('model', '')),
                            '版本文件': _format_field(device_info.get('version_file', '')),
                            '配置文件': _format_field(device_info.get('config_file', '')),
                            '补丁文件': _format_field(device_info.get('patch_file', ''))
                        })
                        
            elif file_ext == '.json':
                # 导出JSON文件
                devices_data = []
                for device_name, device_info in self.devices.items():
                    devices_data.append({
                        '设备名称': _format_field(device_info.get('device_name', device_name)),
                        'SN序列号': _format_field(device_info.get('sn', '')),
                        '设备型号': _format_field(device_info.get('model', '')),
                        '版本文件': _format_field(device_info.get('version_file', '')),
                        '配置文件': _format_field(device_info.get('config_file', '')),
                        '补丁文件': _format_field(device_info.get('patch_file', ''))
                    })
                
                with open(file_path, 'w', encoding='utf-8') as f:
                    json.dump(devices_data, f, ensure_ascii=False, indent=2)
            
            messagebox.showinfo("导出成功", f"设备列表已导出到: {file_path}")
            self.log_message(f"已导出设备列表: {file_path}")
            
        except Exception as e:
            messagebox.showerror("导出失败", f"导出设备列表失败: {str(e)}")
    
    def get_device_template_content(self):
        """获取内置的设备导入模板内容"""
        return """设备名称,SN序列号,设备型号,版本文件,配置文件,补丁文件
SW-Core-01,210235A2V45249P0000R,S6800G,S6800G-CMW710-R8307P60.ipe,210235A2V45249P0000R,s6800g-cmw710-system-patch-r8307p60hs01.bin
SW-Access-01,210235A2V45249P0000T,S5590EI,S5590EI-CMW710-R8307P10.ipe,210235A2V45249P0000T,s5590ei-cmw710-system-patch-r8307p10hs05.bin
SW-Agg-01,219801A3R56245V0000G,S9800G,S9800G-CMW710-R8307P60.ipe,219801A3R56245V0000G,s9800g-cmw710-system-patch-r8307p60hs01.bin"""
    
    def update_script_device_list(self):
        """更新脚本设备列表"""
        if hasattr(self, 'script_device_combobox'):
            device_names = list(self.devices.keys())
            self.script_device_combobox['values'] = device_names
            # 如果有设备且当前没有选择，选择第一个
            if device_names and not self.script_device_var.get():
                self.script_device_var.set(device_names[0])
            elif self.script_device_var.get() not in device_names:
                # 如果当前选择的设备已被删除，清空选择
                self.script_device_var.set("")
    
    def generate_script(self):
        """生成脚本"""
        if not hasattr(self, 'script_text'):
            return
        
        script_type = self.script_type_var.get()
        
        if script_type == "single":
            # 单设备脚本生成
            self.generate_single_device_script()
        else:
            # 多型号统一脚本生成
            self.generate_multi_model_script()
    
    def generate_single_device_script(self):
        """生成单设备脚本"""
        selected_device = self.script_device_var.get()
        if not selected_device:
            messagebox.showwarning("警告", "请先选择一个设备！")
            return
        
        if selected_device not in self.devices:
            messagebox.showwarning("警告", "选择的设备不存在")
            return
        
        device_info = self.devices[selected_device]
        
        # 获取设备型号信息
        device_model = device_info.get('model', '')
        model_info = {}
        
        # 从型号管理中获取型号信息
        if hasattr(self, 'device_models') and device_model in self.device_models:
            model_info = self.device_models[device_model]
            self.log_message(f"找到型号 {device_model} 的配置信息")
        else:
            self.log_message(f"未找到型号 {device_model} 的配置信息，使用默认配置")
            model_info = {
                'default_version': '',
                'upgrade_commands': [],
                'config_commands': []
            }
        
        # 导入ZTP脚本生成模块
        try:
            from ztp_script_integration import create_ztp_script_content
            
            # 获取服务器配置
            server_ip = self._get_tftp_server_ip()
            config_dir = ZTP_TFTP_CONFIG_SUBDIR  # 固定为相对子目录名，切勿改用 self.config_dir_var（绝对路径）
            
            # 生成完整的ZTP脚本内容
            script_content = create_ztp_script_content(device_info, model_info, server_ip, config_dir)
            
            self.script_text.delete(1.0, tk.END)
            self.script_text.insert(1.0, script_content)

            # 自动写出「按 SN 分发」的设备脚本: <tftp_root>/scripts/ztp_<SN>.py
            sn = device_info.get('sn', '')
            if sn:
                try:
                    out_dir = os.path.join(self.tftp_root_dir, "scripts")
                    if not os.path.isdir(out_dir):
                        os.makedirs(out_dir)
                    out_path = os.path.join(out_dir, "ztp_%s.py" % sn)
                    with open(out_path, "w", encoding="utf-8") as f:
                        f.write(script_content)
                    self.log_message("已写出设备脚本(按SN分发): %s" % out_path)
                    self._write_script_meta(server_ip, script_content, "设备脚本 %s" % sn)
                except Exception as we:
                    self.log_message("写出设备脚本失败: %s" % we)
            else:
                self.log_message("设备 %s 缺少 sn 字段，未写出 ztp_<SN>.py，请改用「保存脚本」手动落盘" % selected_device)

            self.log_message(f"已生成设备 {selected_device} 的完整ZTP脚本")
            
        except ImportError as e:
            self.log_message(f"导入ZTP脚本生成模块失败: {str(e)}")
            # 使用简化版本
            script_content = """# ZTP脚本 - 设备: {}
# 生成时间: {}

# 设备信息
# 设备名称: {}
# SN序列号: {}
# 设备型号: {}
# 版本文件: {}
# 配置文件: {}
# 补丁文件: {}

# 这里可以添加具体的ZTP脚本逻辑
print("ZTP脚本开始执行...")
print("设备: {}".format("{}"))
print("SN: {}".format("{}"))
print("ZTP脚本执行完成")
""".format(
                selected_device,
                datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                selected_device,
                device_info.get('sn', ''),
                device_info.get('model', ''),
                device_info.get('version_file', ''),
                device_info.get('config_file', ''),
                device_info.get('patch_file', ''),
                selected_device,
                device_info.get('sn', '')
            )
            
            self.script_text.delete(1.0, tk.END)
            self.script_text.insert(1.0, script_content)
            
            self.log_message(f"已生成设备 {selected_device} 的简化ZTP脚本")
        except Exception as e:
            self.log_message(f"生成ZTP脚本时发生错误: {str(e)}")
            messagebox.showerror("错误", f"生成脚本失败: {str(e)}")
    
    # ---- 生成脚本所用服务器 IP 的三级来源（顺序即优先级，见 _tftp_server_ip_with_source）----
    _TFTP_IP_SOURCES = (
        ('dhcp_tftp_var', 'DHCP 服务页 option66（TFTP 服务器名）'),
        ('dhcp_server_ip_var', 'DHCP 服务页「服务器IP(本机)」'),
        ('ip_var', 'HTTP 服务页绑定 IP（DHCP 页未初始化时才用，兜底）'),
    )

    def _tftp_server_ip_with_source(self):
        """返回 (ip, 来源说明)：把「这个 IP 到底哪来的」显式暴露给日志，别再猜。

        优先级：
          0) script_server_ip —— 「脚本生成」页手动挑的网卡地址（用户显式指定，压过一切自动推断）
          1) dhcp_tftp_var  —— option66 显式填写的 TFTP 服务器地址（和交换机一致）
          2) dhcp_server_ip_var —— DHCP 服务页的「服务器IP(本机)」
          3) ip_var         —— HTTP 服务页绑定 IP（仅当 DHCP 页还没初始化时的兜底）
          4) 192.168.253.251 —— 全空时的硬兜底（此时应判为配置错误，别拿去开局）
        """
        # 0) 手动指定优先：多网卡现场（管理网 + 业务网 + VPN）自动推断经常挑错，
        #    这里让用户在「脚本生成」页直接选具体网卡，选了就一律用这个地址。
        _manual = (getattr(self, 'script_server_ip', '') or '').strip()
        if _manual:
            _nic = (getattr(self, 'script_server_nic', '') or '').strip()
            return _manual, ('脚本生成页手动指定%s = %s'
                             % (('网卡「%s」' % _nic) if _nic else '地址', _manual))
        for attr, desc in self._TFTP_IP_SOURCES:
            try:
                v = getattr(self, attr, None)
                if v is None:
                    continue
                s = v.get().strip()
                if s:
                    return s, '%s = %s' % (desc, s)
            except Exception:
                continue
        return "192.168.253.251", '三处都没填，落硬兜底 192.168.253.251（属配置错误）'

    def _get_tftp_server_ip(self):
        """统一从 DHCP/TFTP 服务页取 TFTP 服务器 IP（优先级见 _tftp_server_ip_with_source）。

        之前版本读 self.ip_var，结果把 HTTP 服务的旧值(如 192.168.1.3)烤进了设备脚本，
        与 DHCP/TFTP 实际下发的不一致，导致下载 .ipe 找不到文件。
        """
        return self._tftp_server_ip_with_source()[0]

    # ---- 脚本 IP 一致性：把「上次烤进脚本的 IP」落到 scripts/.ztp_script.meta.json ----
    def _script_meta_path(self):
        """scripts/.ztp_script.meta.json：记录上次生成脚本用的 IP / 时间 / sha1 / 类型。"""
        return os.path.join(self.tftp_root_dir, "scripts", ".ztp_script.meta.json")

    def _read_script_meta(self):
        try:
            with open(self._script_meta_path(), "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _write_script_meta(self, server_ip, content, kind):
        """记下本次生成用的 IP —— 下次生成/预检才能发现「IP 变了但脚本没重生成」。"""
        try:
            import hashlib
            out_dir = os.path.join(self.tftp_root_dir, "scripts")
            if not os.path.isdir(out_dir):
                os.makedirs(out_dir)
            meta = {
                "server_ip": (server_ip or "").strip(),
                "kind": kind,
                "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "sha1": hashlib.sha1((content or "").encode("utf-8")).hexdigest(),
                "app_version": APP_VERSION,
            }
            with open(self._script_meta_path(), "w", encoding="utf-8") as f:
                json.dump(meta, f, ensure_ascii=False, indent=2)
        except Exception as e:
            try:
                self.log_message("写入脚本元信息失败: %s" % e)
            except Exception:
                pass

    def _confirm_script_ip(self, server_ip, kind):
        """生成前确认：本次要烤进脚本的 IP 与上次不同就二次确认。

        只在「用户主动点生成」的路径调用；自动重生成路径不弹窗，避免打断自动化流程。
        """
        prev = (self._read_script_meta().get("server_ip") or "").strip()
        cur = (server_ip or "").strip()
        if not prev or not cur or prev == cur:
            return True
        return messagebox.askyesno(
            "服务器 IP 变了",
            "上次生成%s用的服务器 IP：%s\n本次将写入：%s\n\n"
            "如果交换机 option66 / tftp-server 还是旧 IP，换了 IP 的脚本会拉不到文件。\n"
            "确认用 %s 重新生成？" % (kind, prev, cur, cur))

    def generate_bootstrap_script(self):
        """生成通用引导脚本(按SN分发): <tftp_root>/scripts/ztp_script.py。
        DHCP option67 保持 scripts/ztp_script.py 即可，多台设备并发上电时各自按自身 SN 拉取 ztp_<SN>.py。"""
        try:
            from ztp_script_integration import create_bootstrap_script
        except ImportError as e:
            self.log_message("无法导入 create_bootstrap_script: %s" % e)
            return
        server_ip = self._get_tftp_server_ip()
        self.log_message("脚本服务器 IP 来源：%s" % self._tftp_server_ip_with_source()[1])
        if not self._confirm_script_ip(server_ip, "引导脚本"):
            self.log_message("已取消生成引导脚本（服务器 IP 变更未确认）")
            return
        try:
            content = create_bootstrap_script(server_ip)
        except Exception as e:
            self.log_message("生成引导脚本失败: %s" % e)
            return
        try:
            out_dir = os.path.join(self.tftp_root_dir, "scripts")
            if not os.path.isdir(out_dir):
                os.makedirs(out_dir)
            out_path = os.path.join(out_dir, "ztp_script.py")
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(content)
            self.log_message("已生成通用引导脚本(按SN分发): %s" % out_path)
            self._write_script_meta(server_ip, content, "引导脚本")
            self.log_message("提示: DHCP option67 保持 scripts/ztp_script.py；每台设备将按自身 SN 拉取 ztp_<SN>.py")
            if hasattr(self, 'script_text'):
                self.script_text.delete(1.0, tk.END)
                self.script_text.insert(1.0, content)
        except Exception as e:
            self.log_message("写出引导脚本失败: %s" % e)

    def generate_unified_script(self):
        """生成「单文件多设备」统一脚本 scripts/ztp_script.py(按 SN 查字典)。

        覆盖 ztp_config.json 中所有已录入设备；DHCP option67 保持 scripts/ztp_script.py 即可，
        每台设备运行时按自身 SN 查表、下载各自 configuration/<config_file> 并应用。
        """
        try:
            from ztp_script_integration import create_unified_script_content
        except ImportError as e:
            self.log_message("无法导入 create_unified_script_content: %s" % e)
            return
        server_ip = self._get_tftp_server_ip()
        self.log_message("脚本服务器 IP 来源：%s" % self._tftp_server_ip_with_source()[1])
        if not self._confirm_script_ip(server_ip, "统一脚本"):
            self.log_message("已取消生成统一脚本（服务器 IP 变更未确认）")
            return
        config_dir = ZTP_TFTP_CONFIG_SUBDIR  # 固定为相对子目录名，切勿改用 self.config_dir_var（绝对路径）
        cfg = {"devices": getattr(self, 'devices', {}), "device_models": getattr(self, 'device_models', {})}
        if not cfg["devices"]:
            messagebox.showwarning("警告", "尚未录入任何设备，无法生成统一脚本")
            return
        try:
            content = create_unified_script_content(cfg, server_ip, config_dir)
        except Exception as e:
            self.log_message("生成统一脚本失败: %s" % e)
            return
        try:
            out_dir = os.path.join(self.tftp_root_dir, "scripts")
            if not os.path.isdir(out_dir):
                os.makedirs(out_dir)
            out_path = os.path.join(out_dir, "ztp_script.py")
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(content)
            self.log_message("已生成统一多设备脚本(单文件): %s" % out_path)
            self._write_script_meta(server_ip, content, "统一脚本")
            self.log_message("DHCP option67 保持 scripts/ztp_script.py 即可；每台设备按自身 SN 查表下载各自配置")
        except Exception as e:
            self.log_message("写出统一脚本失败: %s" % e)
        if hasattr(self, 'script_text'):
            self.script_text.delete(1.0, tk.END)
            self.script_text.insert(1.0, content)

    def generate_multi_model_script(self):
        """生成多型号统一脚本（默认直接选中所有设备，无需弹出询问或等待用户确认）"""
        device_names = list(self.devices.keys())
        if not device_names:
            messagebox.showwarning("警告", "尚未录入任何设备，无法生成统一脚本")
            return

        # 默认直接选中所有设备：未手动勾选时即视为全部选中，不再弹出询问或等待确认
        selected_indices = self.device_listbox.curselection()
        if selected_indices:
            selected_devices = [device_names[i] for i in selected_indices if i < len(device_names)]
        else:
            selected_devices = device_names

        if not selected_devices:
            messagebox.showwarning("警告", "未找到有效的设备选择！")
            return

        # 获取服务器配置
        server_ip = self._get_tftp_server_ip()
        config_dir = ZTP_TFTP_CONFIG_SUBDIR  # 固定为相对子目录名，切勿改用 self.config_dir_var（绝对路径）

        # 生成多型号统一脚本
        script_content = self.create_multi_model_ztp_script(selected_devices, server_ip, config_dir)

        self.script_text.delete(1.0, tk.END)
        self.script_text.insert(1.0, script_content)

        self.log_message("本次共添加 {} 台设备".format(len(selected_devices)))
    
    def create_multi_model_ztp_script(self, device_names, server_ip, config_dir):
        """创建多型号统一ZTP脚本内容"""
        # 收集所有设备信息和型号信息
        devices_info = {}
        models_info = {}
        
        for device_name in device_names:
            if device_name in self.devices:
                device_info = self.devices[device_name]
                devices_info[device_name] = device_info
                
                # 收集型号信息
                model = device_info.get('model', '')
                if model and model not in models_info:
                    if hasattr(self, 'device_models') and model in self.device_models:
                        models_info[model] = self.device_models[model]
                    else:
                        models_info[model] = {
                            'default_version': '',
                            'upgrade_commands': [],
                            'config_commands': []
                        }
        
        # 基于统一ZTP脚本模板生成内容
        script_template = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ZTP (Zero Touch Provisioning) 多型号统一自动化脚本
生成时间: {}
支持设备: {}
"""

import os
import re
import sys
import comware # 导入comware模块

LOG_PREFIX = "ZTP_多型号统一脚本_PYTHON: "

# --- 服务器配置 ---
FILE_SERVER_IP = "{}"
FILE_SERVER_PROTOCOL = "tftp"
CONFIG_DIR = "{}"

# --- 设备升级配置字典 ---
DEVICE_UPGRADE_CONFIG = {{
'''.format(
            datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            ', '.join(device_names),
            server_ip,
            config_dir
        )
        
        # 添加设备配置
        for device_name, device_info in devices_info.items():
            sn = device_info.get('sn', '')
            model = device_info.get('model', '')
            version_file = device_info.get('version_file', '')
            patch_file = device_info.get('patch_file', '')
            
            # 从版本文件名中提取目标版本号
            target_version = self.extract_version_from_filename(version_file)
            if not target_version:
                target_version = models_info.get(model, {}).get('default_version', '')
            
            script_template += '''    "{}" : {{
        "device_name": "{}",
        "model": "{}",
        "target_system_version": "{}",
        "upgrade_ipe_filename": "{}",
        "upgrade_patch_filename": "{}",
    }},
'''.format(
                sn,
                device_name,
                model,
                target_version,
                version_file,
                patch_file
            )
        
        # 添加脚本的其余部分（从统一脚本复制核心逻辑）
        script_template += r'''}

# --- 日志函数 ---
def log_message(message):
    """记录日志消息"""
    print("{}{}".format(LOG_PREFIX, message))

def execute_command(command):
    """执行命令并返回输出"""
    try:
        log_message("执行命令: {}".format(command))
        cli = comware.CLI(command, do_print=False)
        
        # 检查CLI对象是否创建成功
        if not cli:
            log_message("CLI对象创建失败")
            return None
            
        result = cli.get_output()
        log_message("命令执行完成，结果类型: {}".format(type(result)))
        
        if result is not None:
            if isinstance(result, list):
                output = '\\n'.join(result)
                log_message("返回列表结果，长度: {}".format(len(output)))
                # 打印实际的命令输出内容
                log_message("=== 命令输出开始 ===")
                log_message(output)
                log_message("=== 命令输出结束 ===")
                return output
            else:
                output = str(result)
                log_message("返回字符串结果，长度: {}".format(len(output)))
                # 打印实际的命令输出内容
                log_message("=== 命令输出开始 ===")
                log_message(output)
                log_message("=== 命令输出结束 ===")
                return output
        else:
            log_message("命令返回None结果")
            return None
    except Exception as e:
        log_message("执行命令失败: {}, 错误类型: {}, 错误: {}".format(command, type(e).__name__, str(e)))
        return None

def get_device_sn():
    """获取设备序列号 - 增强版本，支持多种获取方式"""
    log_message("尝试获取设备SN...")
    
    # 方法1: 从display device manuinfo获取
    output = execute_command("display device manuinfo")
    if output and isinstance(output, str):
        log_message("display device manuinfo输出长度: {}".format(len(output)))
        # 主要匹配模式 - 避免MAC地址后缀
        primary_patterns = [
            r"DEVICE_SERIAL_NUMBER\s*:\s*([A-Z0-9]{15,25})(?:\s|$)",  # 标准格式，避免MAC后缀
            r"Serial Number\s*:\s*([A-Z0-9]{15,25})(?:\s|$)",         # 英文格式
            r"序列号\s*[：:]\s*([A-Z0-9]{15,25})(?:\s|$)",              # 中文格式
        ]
        
        for pattern in primary_patterns:
            try:
                match = re.search(pattern, output, re.IGNORECASE)
                if match:
                    sn = match.group(1).strip()
                    log_message("成功提取SN: {} (使用模式: {})".format(sn, pattern))
                    return sn
            except Exception as e:
                log_message("正则匹配出错: {}".format(str(e)))
                continue
        
        # 备选模式 - 更精确的SN格式匹配，避免MAC后缀
        backup_patterns = [
            r"([A-Z0-9]{15,25})(?:\s|$)",              # 15-25位字母数字组合，避免MAC后缀
            r"(\d{6}[A-Z]\d[A-Z]\d{5}[A-Z0-9]+)(?:\s|$)", # H3C典型SN格式，避免MAC后缀
            r"([A-Z]{2}\d{4}[A-Z]\d[A-Z]\d{5}[A-Z0-9]+)(?:\s|$)", # 扩展SN格式，避免MAC后缀
            r"SN\s*[:#]\s*(\S+?)(?:\s|$)",   
        ]
        
        for pattern in backup_patterns:
            try:
                match = re.search(pattern, output)
                if match:
                    sn = match.group(1).strip()
                    # 验证SN长度和格式
                    if len(sn) >= 10 and not sn.isdigit():  # 避免纯数字
                        log_message("使用备选模式成功提取SN: {} (模式: {})".format(sn, pattern))
                        return sn
            except Exception as e:
                log_message("备选模式匹配出错: {}".format(str(e)))
                continue
        
        log_message("在 'display device manuinfo' 输出中未找到有效序列号.")
        # 输出前200字符用于调试
        log_message("First 200 chars: {}".format(output[:200]))
    else:
        log_message("未能从 'display device manuinfo' 获取输出.")
    
    # 方法2: 尝试从display version获取
    log_message("尝试从display version获取序列号...")
    version_output = execute_command("display version")
    if version_output and isinstance(version_output, str):
        version_sn_patterns = [
            r"Serial number\s*:\s*([A-Z0-9]{15,20})(?:\s|$)",
            r"SN\s*:\s*([A-Z0-9]{15,20})(?:\s|$)",
            r"\b([A-Z0-9]{15,20})\b"
        ]
        
        for pattern in version_sn_patterns:
            try:
                match = re.search(pattern, version_output, re.IGNORECASE)
                if match:
                    sn = match.group(1).strip()
                    if len(sn) >= 10 and not sn.isdigit():
                        log_message("从display version成功提取SN: {}".format(sn))
                        return sn
            except Exception as e:
                log_message("version正则匹配出错: {}".format(str(e)))
                continue
    
    # 方法3: 尝试从display device获取
    log_message("尝试从display device获取序列号...")
    device_output = execute_command("display device")
    if device_output and isinstance(device_output, str):
        for pattern in [r"\b([A-Z0-9]{15,20})\b"]:
            try:
                matches = re.findall(pattern, device_output)
                for sn in matches:
                    if len(sn) >= 10 and not sn.isdigit():
                        log_message("从display device成功提取SN: {}".format(sn))
                        return sn
            except Exception as e:
                log_message("device正则匹配出错: {}".format(str(e)))
                continue
    
    log_message("警告: 无法获取设备序列号，所有方法均失败")
    return None

def get_device_model_identifier():
    """获取设备型号标识符"""
    log_message("尝试获取设备型号标识符...")
    
    # 从display version获取
    version_output = execute_command("display version")
    if version_output and isinstance(version_output, str):
        log_message("开始从display version输出中提取型号...")
        # 提取型号信息 - 使用更精确的正则表达式
        model_patterns = [
            re.compile(r"^\s*BOARD TYPE\s*:\s*(.+?)(?=\s*$)", re.MULTILINE | re.IGNORECASE),
            re.compile(r"^\s*Product Type\s*:\s*(.+?)(?=\s*$)", re.MULTILINE | re.IGNORECASE),
            re.compile(r"^\s*Device Type\s*:\s*(.+?)(?=\s*$)", re.MULTILINE | re.IGNORECASE)
        ]
        
        for pattern in model_patterns:
            try:
                match = pattern.search(version_output)
                if match:
                    model = match.group(1).strip()
                    log_message("从display version提取到型号: {} (使用模式: {})".format(model, pattern.pattern))
                    return model
            except Exception as e:
                log_message("型号正则匹配出错: {}".format(str(e)))
                continue
    
    # 从display device manuinfo获取
    manu_output = execute_command("display device manuinfo")
    if manu_output and isinstance(manu_output, str):
        log_message("开始从display device manuinfo输出中提取型号...")
        # 提取型号信息 - 使用更精确的正则表达式
        model_patterns = [
            re.compile(r"^\s*DEVICE_NAME\s*:\s*(.+?)(?=\s*$)", re.MULTILINE | re.IGNORECASE),
            re.compile(r"^\s*PRODUCT ID\s*:\s*(.+?)(?=\s*$)", re.MULTILINE | re.IGNORECASE),
            re.compile(r"^\s*Product\s*:\s*(.+?)(?=\s*$)", re.MULTILINE | re.IGNORECASE)
        ]
        
        for pattern in model_patterns:
            try:
                match = pattern.search(manu_output)
                if match:
                    model = match.group(1).strip()
                    log_message("从display device manuinfo提取到型号: {} (使用模式: {})".format(model, pattern.pattern))
                    return model
            except Exception as e:
                log_message("manuinfo型号正则匹配出错: {}".format(str(e)))
                continue
        
        # 如果没有匹配到，输出前200字符用于调试
        log_message("No model match in manuinfo")
    else:
        log_message("Failed to get manuinfo output")
    
    log_message("警告: 无法获取设备型号标识符")
    return None

def find_matching_device_config(device_sn, device_model):
    """根据SN和型号查找匹配的设备配置"""
    log_message("查找设备配置: SN={}, Model={}".format(device_sn, device_model))
    
    # 清理SN的MAC地址后缀
    clean_sn = device_sn
    if device_sn and len(device_sn) > 12:
        # 检查是否有MAC地址后缀（12位十六进制）
        potential_mac = device_sn[-12:]
        if re.match(r'^[0-9A-Fa-f]{12}$', potential_mac):
            clean_sn = device_sn[:-12]
            log_message("检测到MAC后缀，清理后的SN: {} -> {}".format(device_sn, clean_sn))
    
    # 1. 精确SN匹配（原始SN和清理后的SN都尝试）
    for sn_to_check in [device_sn, clean_sn]:
        if sn_to_check and sn_to_check in DEVICE_UPGRADE_CONFIG:
            log_message("找到精确SN匹配的配置: {}".format(sn_to_check))
            return DEVICE_UPGRADE_CONFIG[sn_to_check]
    
    # 2. 型号匹配
    if device_model:
        for sn, config in DEVICE_UPGRADE_CONFIG.items():
            if config.get("model", "").lower() == device_model.lower():
                log_message("找到型号匹配的配置: {} (SN: {})".format(config.get('model'), sn))
                return config
        
        # 3. 型号包含匹配
        for sn, config in DEVICE_UPGRADE_CONFIG.items():
            config_model = config.get("model", "").lower()
            if device_model.lower() in config_model or config_model in device_model.lower():
                log_message("找到型号包含匹配的配置: {} (SN: {})".format(config.get('model'), sn))
                return config
    
    # 4. 如果没有找到匹配，返回第一个配置作为默认
    if DEVICE_UPGRADE_CONFIG:
        first_config = list(DEVICE_UPGRADE_CONFIG.values())[0]
        log_message("未找到精确匹配，使用默认配置: {}".format(first_config.get('device_name')))
        return first_config
    
    log_message("错误: 没有可用的设备配置")
    return None

def get_current_version():
    """获取设备当前版本"""
    log_message("获取设备当前版本...")
    
    version_output = execute_command("display version")
    if version_output and isinstance(version_output, str):
        log_message("开始从display version输出中提取版本信息...")
        # 提取版本信息的多种模式 - 使用更精确的正则表达式
        version_patterns = [
            re.compile(r"^\s*H3C Comware Software, Version [^,]+, Release ([A-Z0-9.]+)(?=\s|$)", re.MULTILINE | re.IGNORECASE),
            re.compile(r"^\s*Software Version\s*[:\s]+([A-Z0-9.]+)(?=\s|$)", re.MULTILINE | re.IGNORECASE),
            re.compile(r"^\s*Version\s*[:\s]+([A-Z0-9.]+)(?=\s|$)", re.MULTILINE | re.IGNORECASE),
            re.compile(r"^\s*Release\s*[:\s]+([A-Z0-9.]+)(?=\s|$)", re.MULTILINE | re.IGNORECASE),
            re.compile(r"([0-9]{4}[A-Z][0-9]{2,3})(?=\s|$)", re.MULTILINE),  # 匹配类似6526的版本号
            re.compile(r"([0-9]+\.[0-9]+\.[0-9]+)(?=\s|$)", re.MULTILINE)     # 匹配类似7.1.070的版本号
        ]
        
        for pattern in version_patterns:
            try:
                match = pattern.search(version_output)
                if match:
                    version = match.group(1).strip()
                    log_message("提取到当前版本: {} (使用模式: {})".format(version, pattern.pattern))
                    return version
            except Exception as e:
                log_message("版本正则匹配出错: {}".format(str(e)))
                continue
        
        # 如果没有匹配到，输出前200字符用于调试
        log_message("No version match. First 200 chars: {}".format(version_output[:200]))
    else:
        log_message("Failed to get version output")
    
    log_message("警告: 无法获取设备当前版本")
    return None



def compare_versions(current_version, target_version):
    """比较版本号，返回是否需要升级"""
    if not target_version:
        log_message("未配置目标版本，跳过版本比较")
        return False
    if not current_version:
        log_message("无法获取当前版本，跳过版本比较")
        return False
    
    # 移除可能的前缀（如R）并转换为大写
    current_clean = current_version.upper().lstrip('R')
    target_clean = target_version.upper().lstrip('R')
    
    log_message("版本比较: 当前版本={} vs 目标版本={}".format(current_clean, target_clean))
    
    if current_clean == target_clean:
        log_message("版本相同，无需升级")
        return False
    
    # 版本不同就需要升级
    log_message("版本不同，需要升级")
    return True

def verify_file_downloaded(local_filename):
    """校验文件是否真实落到 flash（comware.Transfer 对象创建成功不代表传输成功）"""
    if local_filename.startswith("flash:/"):
        check_name = local_filename[7:]
    elif local_filename.startswith("flash:"):
        check_name = local_filename[6:]
    else:
        check_name = local_filename
    check_path = "flash:/" + check_name

    try:
        if os.path.isfile(check_path):
            log_message("文件存在性校验通过 (os.path.isfile): {}".format(check_path))
            return True
    except Exception as e:
        log_message("os.path.isfile 校验异常: {}".format(e))

    output = execute_command("dir {}".format(check_path))
    if output:
        lower_output = output.lower()
        if not any(err in lower_output for err in ["no such file", "does not exist", "not found", "找不到"]):
            log_message("文件存在性校验通过 (dir): {}".format(check_path))
            return True

    log_message("文件存在性校验失败: {} 未在 flash 中找到".format(check_path))
    return False

def download_file(remote_filename, local_filename, protocol="tftp"):
    """下载文件并校验是否真实落盘"""
    # 为版本文件添加version/前缀
    if remote_filename.endswith(('.ipe', '.bin')) and not remote_filename.startswith('version/'):
        remote_path = "version/{}".format(remote_filename)
    else:
        remote_path = remote_filename

    log_message("尝试从 {} 服务器 {} 下载 {} 到 {}".format(
        protocol, FILE_SERVER_IP, remote_path, local_filename))

    try:
        transfer = comware.Transfer(protocol, FILE_SERVER_IP, remote_path, local_filename)
        log_message("{} 传输对象已创建".format(protocol.upper()))

        transfer_result = True
        if hasattr(transfer, "transfer"):
            try:
                transfer_result = transfer.transfer()
                log_message("{} transfer() 结果: {}".format(protocol.upper(), transfer_result))
            except Exception as te:
                log_message("调用 transfer() 失败: {}".format(te))
                return False
        else:
            log_message("Transfer 对象无 transfer() 方法，以对象创建视为传输成功")

        if not transfer_result:
            log_message("{} 下载 {} 返回失败".format(protocol.upper(), remote_path))
            return False

        if verify_file_downloaded(local_filename):
            log_message("成功下载 {} 到 {}".format(remote_path, local_filename))
            return True
        else:
            log_message("{} 下载 {} 对象返回成功，但 flash 中无文件，视为下载失败".format(
                protocol.upper(), remote_path))
            return False
    except Exception as e:
        log_message("使用comware.Transfer下载 {} 失败: {}".format(remote_path, e))
        return False

def main():
    """主函数"""
    log_message("=== ZTP多型号统一脚本开始执行 ===")
    
    try:
        # 1. 获取设备SN
        device_sn = get_device_sn()
        if not device_sn:
            log_message("无法获取设备SN，脚本退出")
            return
        
        # 2. 获取设备型号
        device_model = get_device_model_identifier()
        
        # 3. 查找匹配的设备配置
        device_config = find_matching_device_config(device_sn, device_model)
        if not device_config:
            log_message("未找到匹配的设备配置，脚本退出")
            return
        
        log_message("使用设备配置: {} ({})".format(device_config.get('device_name'), device_config.get('model')))
        
        # 4. 执行升级流程
        target_version = device_config.get("target_system_version")
        upgrade_file = device_config.get("upgrade_ipe_filename")
        patch_file = device_config.get("upgrade_patch_filename")
        
        # 获取当前版本并比较
        current_version = get_current_version()
        need_upgrade = compare_versions(current_version, target_version)
        
        if need_upgrade:
            if upgrade_file:
                log_message("开始下载升级文件: {}".format(upgrade_file))
                if download_file(upgrade_file, "flash:/{}".format(upgrade_file)):
                    log_message("设置启动文件: {}".format(upgrade_file))
                    execute_command("boot-loader file flash:/{} all main".format(upgrade_file))
            
            if patch_file:
                log_message("开始下载补丁文件: {}".format(patch_file))
                if download_file(patch_file, "flash:/{}".format(patch_file)):
                    log_message("安装补丁: {}".format(patch_file))
                    execute_command("install activate patch flash:/{} all main".format(patch_file))
        else:
            log_message("设备版本已是最新，跳过升级流程")
        
        # 5. 下载配置文件
        # 优先使用用户在设备表中填写的配置文件名；未填写时按 SN 自动匹配 {SN}.cfg
        config_filename = _format_field(device_info.get('config_file', ''))
        if not config_filename:
            config_filename = "{}.cfg".format(device_sn)
        elif not config_filename.lower().endswith(('.cfg', '.txt', '.conf')):
            config_filename += ".cfg"
        log_message("开始下载配置文件: {}".format(config_filename))
        # 使用相对路径，HTTP服务器会自动映射到正确的目录
        config_relative_path = "configuration/{}".format(config_filename)
        if download_file(config_relative_path, "flash:/{}".format(config_filename)):
            log_message("应用配置文件: {}".format(config_filename))
            execute_command("startup saved-configuration flash:/{} main".format(config_filename))
        
        log_message("=== ZTP脚本执行完成，准备重启 ===")
        execute_command("reboot force")
        
    except Exception as e:
        log_message("脚本执行过程中发生错误: {}".format(str(e)))
        log_message("脚本异常退出")

if __name__ == "__main__":
    main()
'''
        
        return script_template
    
    def extract_version_from_filename(self, filename):
        """从版本文件名中提取目标版本号"""
        if not filename:
            return None
            
        # 匹配类似 S6800G-CMW710-R8307P60.ipe 的文件名
        # 提取R后面的版本号部分
        pattern = r"R(\d+P\d+)"
        match = re.search(pattern, filename)
        if match:
            return match.group(1)
        
        # 匹配类似 S6520SI_S6520XSI-CMW710-R6526.ipe 的文件名
        # 提取R后面的纯数字版本号
        pattern = r"R(\d+)"
        match = re.search(pattern, filename)
        if match:
            return match.group(1)
        
        # 如果没有匹配到，尝试其他可能的模式
        # 匹配类似 8307P60 的版本号
        pattern = r"(\d+P\d+)"
        match = re.search(pattern, filename)
        if match:
            return match.group(1)
            
        return None
    
    def save_script(self):
        """保存脚本到文件"""
        if not hasattr(self, 'script_text'):
            return
            
        content = self.script_text.get(1.0, tk.END).strip()
        if not content:
            messagebox.showwarning("警告", "没有脚本内容可保存")
            return
        
        # 获取选中的设备名称作为默认文件名
        selected_device = self.script_device_var.get()
        default_filename = f"ztp_script_{selected_device}.py" if selected_device else "ztp_script.py"
        
        filename = filedialog.asksaveasfilename(
            defaultextension=".py",
            filetypes=[("Python文件", "*.py"), ("所有文件", "*.*")],
            title="保存ZTP脚本文件",
            initialfile=default_filename
        )
        
        if filename:
            try:
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(content)
                messagebox.showinfo("成功", f"ZTP脚本已保存到: {filename}")
                self.log_message(f"保存ZTP脚本: {filename}")
            except Exception as e:
                messagebox.showerror("错误", f"保存脚本失败: {str(e)}")
                self.log_message(f"保存脚本失败: {str(e)}")
    
    def clear_script(self):
        """清空脚本"""
        if hasattr(self, 'script_text'):
            self.script_text.delete(1.0, tk.END)
    
    def on_script_type_changed(self):
        """脚本类型切换事件处理"""
        script_type = self.script_type_var.get()
        
        if script_type == "single":
            # 显示单设备选择，隐藏多设备选择
            self.single_device_frame.pack(fill=tk.X, padx=5, pady=5)
            self.multi_device_frame.pack_forget()
        else:
            # 显示多设备选择，隐藏单设备选择
            self.single_device_frame.pack_forget()
            self.multi_device_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
            # 更新多设备列表
            self.update_multi_device_list()
    
    def select_all_devices(self):
        """全选设备"""
        self.device_listbox.select_set(0, tk.END)
    
    def deselect_all_devices(self):
        """全不选设备"""
        self.device_listbox.selection_clear(0, tk.END)
    
    def invert_device_selection(self):
        """反选设备"""
        selected = set(self.device_listbox.curselection())
        all_indices = set(range(self.device_listbox.size()))
        
        # 清除当前选择
        self.device_listbox.selection_clear(0, tk.END)
        
        # 选择未选中的项
        for i in all_indices - selected:
            self.device_listbox.select_set(i)
    
    def update_multi_device_list(self):
        """更新多设备选择列表"""
        if hasattr(self, 'device_listbox'):
            # 清空列表
            self.device_listbox.delete(0, tk.END)
            
            # 添加设备到列表
            for device_name in self.devices.keys():
                device_info = self.devices[device_name]
                model = device_info.get('model', '未知型号')
                display_text = f"{device_name} ({model})"
                self.device_listbox.insert(tk.END, display_text)
    
    def update_script_device_list(self):
        """更新脚本生成页面的设备列表"""
        if hasattr(self, 'script_device_combobox'):
            device_names = list(self.devices.keys())
            self.script_device_combobox['values'] = device_names
            if device_names and not self.script_device_var.get():
                self.script_device_var.set(device_names[0])
            elif self.script_device_var.get() not in device_names:
                # 如果当前选中的设备已被删除，清空选择
                self.script_device_var.set('')
        
        # 同时更新多设备列表
        if hasattr(self, 'device_listbox'):
            self.update_multi_device_list()
    
    def clear_log(self):
        """清空日志（内存缓冲一并清空，避免收回/弹出后被回填回来）"""
        try:
            self._monitor_get_log_buffer()[:] = []
        except Exception:
            pass
        lt = getattr(self, 'log_text', None)
        if lt is not None:
            try:
                lt.delete(1.0, tk.END)
            except Exception:
                pass

    def export_log(self):
        """导出日志"""
        messagebox.showinfo("提示", "导出日志功能")
    
    def load_config(self):
        """加载配置"""
        try:
            if os.path.exists(self.config_file):
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                
                # 加载设备列表
                devices_data = config.get('devices', {})
                if isinstance(devices_data, list):
                    # 如果是数组格式，转换为字典格式
                    self.devices = {}
                    for device in devices_data:
                        device_name = device.get('name', '')
                        if device_name:
                            self.devices[device_name] = {
                                'device_name': device_name,
                                'sn': device.get('model', ''),  # 这里model字段实际是SN
                                'model': device.get('version_file', ''),  # 这里version_file字段实际是型号
                                'version_file': device.get('config_file', ''),  # 这里config_file字段实际是版本文件
                                'config_file': device.get('patch_file', ''),  # 这里patch_file字段实际是配置文件
                                'patch_file': ''
                            }
                else:
                    self.devices = devices_data
                
                # 清理旧数据中的 nan/None/null 字符串，并给配置文件自动补 .cfg
                for dev in self.devices.values():
                    for key in ('version_file', 'config_file', 'patch_file'):
                        if key in dev:
                            dev[key] = _format_field(dev[key])
                    cf = dev.get('config_file', '')
                    if cf and not cf.lower().endswith(('.cfg', '.txt', '.conf')):
                        dev['config_file'] = cf + '.cfg'
                
                # 加载设备型号
                if 'device_models' in config:
                    self.device_models.update(config['device_models'])
                    for model_info in self.device_models.values():
                        for key in ('series', 'default_version', 'upgrade_command',
                                    'upgrade_with_patch_command', 'reboot_command',
                                    'default_patch', 'patch_command', 'commit_command'):
                            if key in model_info:
                                model_info[key] = _format_field(model_info[key])
                    # 更新型号列表显示
                    if hasattr(self, 'model_tree'):
                        self.update_model_list()
                
                # 加载目录设置
                self.version_dir = config.get('version_dir', self.version_dir)
                self.config_dir = config.get('config_dir', self.config_dir)

                # 加载DHCP设置
                dhcp = config.get('dhcp', {})
                if dhcp:
                    self.dhcp_server_ip = dhcp.get('server_ip', self.dhcp_server_ip)
                    self.dhcp_pool_start = dhcp.get('pool_start', self.dhcp_pool_start)
                    self.dhcp_pool_end = dhcp.get('pool_end', self.dhcp_pool_end)
                    self.dhcp_subnet = dhcp.get('subnet', self.dhcp_subnet)
                    self.dhcp_gateway = dhcp.get('gateway', self.dhcp_gateway)
                    self.dhcp_lease = dhcp.get('lease', self.dhcp_lease)
                    self.dhcp_tftp = dhcp.get('tftp', self.dhcp_tftp)
                    self.dhcp_bootfile = dhcp.get('bootfile', self.dhcp_bootfile)
                    # 同步到界面控件
                    for var_name, attr in [('dhcp_server_ip_var', 'dhcp_server_ip'),
                                           ('dhcp_pool_start_var', 'dhcp_pool_start'),
                                           ('dhcp_pool_end_var', 'dhcp_pool_end'),
                                           ('dhcp_subnet_var', 'dhcp_subnet'),
                                           ('dhcp_gateway_var', 'dhcp_gateway'),
                                           ('dhcp_lease_var', 'dhcp_lease'),
                                           ('dhcp_tftp_var', 'dhcp_tftp'),
                                           ('dhcp_bootfile_var', 'dhcp_bootfile')]:
                        if hasattr(self, var_name):
                            getattr(self, var_name).set(str(getattr(self, attr)))

                # 加载TFTP设置
                tftp = config.get('tftp', {})
                if tftp:
                    self.tftp_root_dir = tftp.get('root_dir', self.tftp_root_dir)
                    self.tftp_port = tftp.get('port', self.tftp_port)
                    self.tftp_blksize = tftp.get('blksize', self.tftp_blksize)
                    # 同步到界面控件
                    if hasattr(self, 'tftp_root_var'):
                        self.tftp_root_var.set(str(self.tftp_root_dir))
                    if hasattr(self, 'tftp_port_var'):
                        self.tftp_port_var.set(str(self.tftp_port))
                    if hasattr(self, 'tftp_blksize_var'):
                        self.tftp_blksize_var.set(str(self.tftp_blksize))

                # 加载「脚本服务器 IP」手动指定（上一次选的网卡）
                scr = config.get('script', {})
                if isinstance(scr, dict) and scr:
                    self.script_server_ip = (scr.get('server_ip') or '').strip()
                    self.script_server_nic = (scr.get('server_nic') or '').strip()
                    if hasattr(self, 'script_ip_cb'):
                        self.refresh_script_ip_options()

                # 更新界面
                if hasattr(self, 'version_dir_var'):
                    self.version_dir_var.set(self.version_dir)
                if hasattr(self, 'config_dir_var'):
                    self.config_dir_var.set(self.config_dir)
                
                # 更新设备列表显示
                if hasattr(self, 'device_tree'):
                    self.update_device_list()
                
                self.log_message("配置加载成功")
        except Exception as e:
            self.log_message(f"加载配置失败: {str(e)}")
    
    def save_config(self):
        """保存配置"""
        try:
            # 保存前统一清理空值，避免写入 nan/None 等字符串
            for dev in self.devices.values():
                for key in ('version_file', 'config_file', 'patch_file'):
                    if key in dev:
                        dev[key] = _format_field(dev[key])
            for model_info in getattr(self, 'device_models', {}).values():
                for key in ('series', 'default_version', 'upgrade_command',
                            'upgrade_with_patch_command', 'reboot_command',
                            'default_patch', 'patch_command', 'commit_command'):
                    if key in model_info:
                        model_info[key] = _format_field(model_info[key])

            config = {
                'devices': self.devices,
                'device_models': getattr(self, 'device_models', {}),
                'version_dir': self.version_dir,
                'config_dir': self.config_dir,
                'dhcp': {
                    'server_ip': self.dhcp_server_ip,
                    'pool_start': self.dhcp_pool_start,
                    'pool_end': self.dhcp_pool_end,
                    'subnet': self.dhcp_subnet,
                    'gateway': self.dhcp_gateway,
                    'lease': self.dhcp_lease,
                    'tftp': self.dhcp_tftp,
                    'bootfile': self.dhcp_bootfile,
                },
                'tftp': {
                    'root_dir': self.tftp_root_dir,
                    'port': self.tftp_port,
                    'blksize': self.tftp_blksize,
                },
                # 脚本生成页手动指定的服务器 IP（空 = 自动推断）
                'script': {
                    'server_ip': getattr(self, 'script_server_ip', ''),
                    'server_nic': getattr(self, 'script_server_nic', ''),
                }
            }
            
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
            
            self.log_message("配置保存成功")
        except Exception as e:
            self.log_message(f"保存配置失败: {str(e)}")

    def save_config_with_feedback(self):
        """保存配置并给用户弹窗反馈，用于手动点击的保存按钮"""
        try:
            self.save_config()
            messagebox.showinfo("保存成功", "设备与型号配置已保存到:\n%s" % self.config_file)
        except Exception as e:
            messagebox.showerror("保存失败", "保存配置失败：%s" % str(e))
    
    def export_config(self):
        """导出配置"""
        file_path = filedialog.asksaveasfilename(
            title="导出配置",
            defaultextension=".json",
            filetypes=[("JSON文件", "*.json"), ("所有文件", "*.*")]
        )
        
        if file_path:
            try:
                config = {
                    'devices': self.devices,
                    'device_models': getattr(self, 'device_models', {}),
                    'version_dir': self.version_dir,
                    'config_dir': self.config_dir
                }
                
                with open(file_path, 'w', encoding='utf-8') as f:
                    json.dump(config, f, ensure_ascii=False, indent=2)
                
                self.log_message(f"配置已导出到: {file_path}")
                messagebox.showinfo("导出成功", "配置导出成功！")
            except Exception as e:
                messagebox.showerror("导出失败", f"导出配置失败：{str(e)}")
    
    def import_config(self):
        """导入配置"""
        file_path = filedialog.askopenfilename(
            title="导入配置",
            filetypes=[("JSON文件", "*.json"), ("所有文件", "*.*")]
        )
        
        if file_path:
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                
                # 导入设备列表
                if 'devices' in config:
                    self.devices.update(config['devices'])
                
                # 导入设备型号
                if 'device_models' in config:
                    if not hasattr(self, 'device_models'):
                        self.device_models = {}
                    self.device_models.update(config['device_models'])
                
                # 更新界面
                if hasattr(self, 'device_tree'):
                    self.update_device_list()
                if hasattr(self, 'model_tree'):
                    self.update_model_list()
                
                self.log_message("配置导入成功")
                messagebox.showinfo("导入成功", "配置导入成功！")
            except Exception as e:
                messagebox.showerror("导入失败", f"导入配置失败：{str(e)}")
    
    
    def _ensure_runtime_dirs(self):
        """确保程序运行所需的所有目录存在。

        设计目标（针对打包为 exe 供同事使用的场景）：
        同事解压后双击 exe 即可运行，无需任何手动建目录操作。
        本方法在启动时自动创建全部运行时目录（可写，落在 exe 同目录）。
        """
        dirs = [self.version_dir, self.config_dir]
        if getattr(self, 'tftp_root_dir', None):
            dirs += [
                os.path.join(self.tftp_root_dir, 'scripts'),        # 设备脚本 ztp_script.py
                os.path.join(self.tftp_root_dir, 'configuration'),  # 设备配置文件 <sn>.cfg
                os.path.join(self.tftp_root_dir, 'logs'),           # TFTP 传输日志
            ]
        for d in dirs:
            try:
                if d and not os.path.isdir(d):
                    os.makedirs(d, exist_ok=True)
                    self.log_message("已自动创建目录: %s" % d)
            except Exception as e:
                self.log_message("创建目录失败 %s: %s" % (d, e))

    def create_default_dirs(self):
        """创建默认目录（菜单“工具”→“创建默认目录”入口，亦在启动时自动调用）"""
        try:
            before = []
            for d in (self.version_dir, self.config_dir,
                      os.path.join(self.tftp_root_dir, 'scripts'),
                      os.path.join(self.tftp_root_dir, 'configuration'),
                      os.path.join(self.tftp_root_dir, 'logs')):
                if d and not os.path.isdir(d):
                    before.append(d)
            self._ensure_runtime_dirs()
            if before:
                messagebox.showinfo("成功", "已创建 %d 个目录：\n%s" % (len(before), "\n".join(before)))
            else:
                messagebox.showinfo("提示", "所有目录已存在")
        except Exception as e:
            messagebox.showerror("错误", "创建目录失败：%s" % str(e))
    
    def clear_cache(self):
        """清空缓存"""
        self.log_message("缓存已清空")
        messagebox.showinfo("提示", "缓存清空功能")
    
    def show_help(self):
        """显示帮助信息"""
        help_text = """
ZTP 快速上手指南：

1. 准备型号模板
   进入“型号管理” → 点击“添加型号”，填好型号名称、版本文件、升级命令等。
   可点“保存配置”把模板写入本地。

2. 录入设备
   进入“设备管理” → 点击“添加设备”，填写设备 SN、选择对应型号、分配版本/配置文件。
   同样记得点“保存配置”。

3. 生成脚本
   进入“脚本生成” → 点击“生成统一脚本”，系统会根据设备信息自动生成 ztp_script.py。
   设备走 ZTP 时会自动下载并执行这个脚本。

4. 启动服务
   进入“服务 DHCP/TFTP” → 先配置服务器 IP、地址池、版本/配置目录，再点“一键启动 DHCP+TFTP”。
   首次启动建议右键“以管理员身份运行”本程序，否则 DHCP/TFTP 可能无法绑定端口。

5. 设备上电
   给设备通电并开启 ZTP/自动部署模式，设备会自动获取 IP，然后从本工具下载脚本和版本文件。

6. 查看进度
   进入“监控”或“连接记录”，可看到设备是否已连上、下载了哪些文件、耗时多久、是否成功。

小提示：任何改动后只要点了“保存配置”，下次打开程序数据都还在。
"""
        messagebox.showinfo("使用说明", help_text)
    
    # ------------------------------------------------------------------ 在线更新（v1.0.0 起）
    def _check_update(self, manual=True):
        """检查 GitHub Releases 是否有新版本。

        manual=True：菜单/侧边栏「检查更新」触发，任何结果都给明确反馈；
        manual=False：启动后静默检查，只在确实有新版时提示，网络失败只写日志不打扰。
        """
        if updater is None:
            if manual:
                messagebox.showinfo("检查更新", "更新模块不可用（缺少 updater.py）。")
            return
        if getattr(self, '_update_busy', False):
            if manual:
                messagebox.showinfo("检查更新", "正在检查更新，请稍候…")
            return
        self._update_busy = True
        if manual:
            self.log_message("检查更新：正在查询最新版本…")
            self._set_update_link_text("检查中…")

        def _worker():
            info, err = None, ''
            try:
                info = updater.fetch_latest_release(APP_REPO)
            except Exception as e:
                err = str(e)
            try:
                self.root.after(0, lambda: self._on_update_checked(manual, info, err))
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _set_update_link_text(self, text):
        try:
            lbl = getattr(self, '_update_link', None)
            if lbl is not None:
                self._update_link_text = text or "检查更新"
                lbl.configure(text=self._update_link_text)
        except Exception:
            pass

    def _on_update_checked(self, manual, info, err):
        self._update_busy = False
        self._set_update_link_text(None)
        if err:
            self.log_message("检查更新失败：%s" % err)
            if manual:
                messagebox.showwarning(
                    "检查更新",
                    "获取最新版本失败：\n%s\n\n可稍后再试，或到 GitHub Releases 手动下载。" % err)
            return
        latest = (info or {}).get('version') or ''
        if not updater.is_newer(latest, APP_VERSION):
            self.log_message("检查更新：当前 v%s 已是最新" % APP_VERSION)
            if manual:
                messagebox.showinfo("检查更新", "当前版本 v%s 已是最新版本。" % APP_VERSION)
            return
        notes = ((info or {}).get('notes') or '').strip()
        if len(notes) > 700:
            notes = notes[:700] + '…'
        self.log_message("检查更新：发现新版本 v%s（当前 v%s）" % (latest, APP_VERSION))
        if not (info or {}).get('exe_url'):
            messagebox.showinfo(
                "发现新版本 v%s" % latest,
                "最新版本 v%s 没有提供 exe 资产，请手动下载：\n%s"
                % (latest, (info or {}).get('url') or ''))
            return
        if not messagebox.askyesno(
                "发现新版本 v%s" % latest,
                "当前版本：v%s\n最新版本：v%s\n\n%s\n\n现在下载并安装？安装完成后程序会自动重启。"
                % (APP_VERSION, latest, notes or '（该版本没有填写更新说明）')):
            return
        self._download_update(info)

    def _download_update(self, info):
        """下载新 exe → 写 update.cmd → 退出由脚本替换并重启（失败回滚旧 exe）。"""
        exe = None
        try:
            exe = updater.current_exe()
        except Exception:
            exe = None
        if not exe:
            messagebox.showinfo(
                "手动更新",
                "当前是源码运行模式，自动替换只在打包后的 exe 中生效。\n"
                "请下载后解压覆盖同名 exe：\n%s" % (info.get('url') or ''))
            return
        latest = info.get('version') or ''
        dlg = tk.Toplevel(self.root)
        dlg.title("正在更新到 v%s" % latest)
        dlg.transient(self.root)
        dlg.resizable(False, False)
        dlg.configure(bg=COLORS['panel'])
        try:
            dlg.grab_set()
        except Exception:
            pass
        ttk.Label(dlg, text="正在下载 v%s，完成后自动重启…" % latest).pack(padx=20, pady=(18, 8))
        pct = tk.DoubleVar(value=0.0)
        ttk.Progressbar(dlg, orient='horizontal', length=380, maximum=100,
                        variable=pct).pack(padx=20, pady=(0, 6))
        tip = tk.StringVar(value="0%")
        ttk.Label(dlg, textvariable=tip, foreground=COLORS['muted']).pack(padx=20, pady=(0, 16))
        new_file = exe + '.new'

        def _progress(done, total):
            try:
                p = (done * 100.0 / total) if total else 0.0
                msg = ('%.0f%%  %.1f MB' % (p, done / 1048576.0))
                if total:
                    msg += ' / %.1f MB' % (total / 1048576.0)
            except Exception:
                return
            try:
                self.root.after(0, lambda: (pct.set(p), tip.set(msg)))
            except Exception:
                pass

        def _worker():
            try:
                updater.download_file(info['exe_url'], new_file, progress=_progress)
                if not updater.verify_new_exe(new_file):
                    raise updater.UpdateError('下载到的文件不是有效的 exe（可能被网络网关拦截）')
                updater.apply_update(exe, new_file, os.getpid())
            except Exception as e:
                try:
                    self.root.after(0, lambda: self._update_failed(dlg, new_file, str(e)))
                except Exception:
                    pass
                return
            try:
                self.root.after(0, lambda: self._update_restart(dlg))
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _update_failed(self, dlg, new_file, msg):
        try:
            dlg.destroy()
        except Exception:
            pass
        try:
            if new_file and os.path.isfile(new_file):
                os.remove(new_file)
        except Exception:
            pass
        self.log_message("更新失败：%s" % msg)
        messagebox.showerror(
            "更新失败",
            "下载或准备更新时出错：\n%s\n\n当前版本 v%s 未改动，可继续使用。" % (msg, APP_VERSION))

    def _update_restart(self, dlg):
        try:
            dlg.destroy()
        except Exception:
            pass
        self.log_message("更新包已就绪，正在退出并替换 exe，随后自动重启…")
        try:
            self._shutdown(tray_too=True)
        except Exception:
            try:
                self.root.destroy()
            except Exception:
                pass

    def show_about(self):
        """显示关于信息"""
        about_text = """
ZTP 综合工具 v%s

一个用于网络设备零接触部署的集成管理工具

功能特性：
- HTTP文件服务器
- 设备型号管理
- 设备信息管理
- ZTP脚本生成
- 实时监控

开发者：小范
版本：%s（GitHub Releases 可在线升级）
"""
        messagebox.showinfo("关于", about_text % (APP_VERSION, APP_VERSION))
    
    def on_closing(self):
        """程序关闭事件：
        提供三选项——退出（保存+关服务+关托盘）/ 最小化到托盘（隐藏窗口，托盘常驻）/
        取消（什么都不做）。DHCP/TFTP 服务运行中强制二次确认。
        """
        # 1) 托盘已建好 + 窗口可见 → 弹"三选项"对话框
        if getattr(self, '_tray_icon', None) is not None and self.root.winfo_viewable():
            try:
                choice = messagebox.askyesnocancel(
                    "关闭确认",
                    "请选择操作：\n"
                    "  是（Yes）：完全退出 ZTP\n"
                    "  否（No）：最小化到系统托盘（仍在后台运行）\n"
                    "  取消：什么都不做")
            except Exception:
                choice = True
            if choice is None:
                return
            if choice is False:
                self._minimize_to_tray()
                return
            # choice is True → 走真正的退出流程

        # 2) 真正退出：服务在跑时二次确认 → 关服务 → 收尾
        running = getattr(self, 'dhcp_running', False) or getattr(self, 'tftp_running', False)
        if running:
            if not messagebox.askyesno("确认", "DHCP/TFTP 服务正在运行，确定要退出吗？"):
                return
            try:
                if getattr(self, 'tftp_running', False):
                    self.stop_tftp()
                if getattr(self, 'dhcp_running', False):
                    self.stop_dhcp()
            except Exception:
                pass
        self._shutdown(tray_too=True)

    def _shutdown(self, tray_too=True):
        """统一收尾：保存配置 → 关托盘（可选）→ 销毁窗口。"""
        # 取消状态刷新定时器，避免窗口销毁后继续回调
        try:
            t = getattr(self, '_status_timer', None)
            if t is not None:
                self.root.after_cancel(t)
        except Exception:
            pass
        # 取消网卡热插拔轮询定时器
        try:
            t = getattr(self, '_nic_timer', None)
            if t is not None:
                self.root.after_cancel(t)
        except Exception:
            pass
        try:
            self.save_config()
        except Exception:
            pass
        if tray_too:
            try:
                ti = getattr(self, '_tray_icon', None)
                if ti is not None:
                    try:
                        ti.visible = False
                    except Exception:
                        pass
                    try:
                        ti.stop()
                    except Exception:
                        pass
            except Exception:
                pass
        try:
            self.root.destroy()
        except Exception:
            pass

    def _minimize_to_tray(self):
        """最小化到系统托盘：隐藏窗口，托盘图标始终可见。"""
        try:
            # 确保托盘已建好（首次最小化时再触发）
            if getattr(self, '_tray_icon', None) is None:
                self._init_system_tray()
            ti = self._tray_icon
            if ti is not None:
                try:
                    ti.visible = True
                except Exception:
                    pass
            try:
                self.root.withdraw()
            except Exception:
                try:
                    self.root.iconify()
                except Exception:
                    pass
            try:
                self.log_message("已最小化到系统托盘（双击托盘图标或菜单「显示主窗口」可恢复）")
            except Exception:
                pass
        except Exception as e:
            try:
                messagebox.showerror("错误", "最小化到托盘失败：%s" % e)
            except Exception:
                pass

    def _show_window_from_tray(self):
        """从托盘恢复主窗口（pystray 在子线程，UI 操作必须走 root.after）。"""
        try:
            self.root.after(0, self._show_window_unsafe)
        except Exception:
            pass

    def _show_window_unsafe(self):
        """实际显示主窗口的逻辑（在 Tk 主线程里跑）。"""
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
            try:
                self.root.attributes('-topmost', True)
                self.root.update_idletasks()
                self.root.attributes('-topmost', False)
            except Exception:
                pass
        except Exception:
            try:
                self.root.iconify()
                self.root.deiconify()
            except Exception:
                pass

    def _init_system_tray(self):
        """启动系统托盘图标。在子线程跑 pystray.Icon.run(detached=True)。
        失败时静默，不影响窗口启动。"""
        if getattr(self, '_tray_icon', None) is not None:
            return
        try:
            from pystray import Icon, MenuItem as _PMI, Menu as _PM
        except Exception:
            return
        try:
            image = self._tiger_ico_image()
            if image is None:
                try:
                    from PIL import Image
                    image = Image.new('RGBA', (64, 64), (255, 140, 0, 255))
                except Exception:
                    return

            def _on_show(icon, item):
                self._show_window_from_tray()

            def _on_quit(icon, item):
                try:
                    self.root.after(0, lambda: self._shutdown(tray_too=False))
                except Exception:
                    self._shutdown(tray_too=False)

            def _on_create_shortcut(icon, item):
                try:
                    self.root.after(0, self.create_desktop_shortcut)
                except Exception:
                    pass

            def _on_about(icon, item):
                try:
                    self.root.after(0, self.show_about)
                except Exception:
                    pass

            menu = _PM(
                _PMI("显示主窗口", _on_show, default=True),
                _PMI("创建设备桌面快捷方式", _on_create_shortcut),
                _PM.SEPARATOR,
                _PMI("关于 ZTP", _on_about),
                _PM.SEPARATOR,
                _PMI("退出 ZTP", _on_quit),
            )

            icon = Icon(
                name="ZTP",
                icon=image,
                title="ZTP 设备零配置部署工具",
                menu=menu,
            )
            self._tray_icon = icon

            import threading as _th

            def _run_icon():
                # pystray Windows 后端 run(setup=None) 无 detached 参数（平台差异）；
                # detached 仅部分后端支持。子线程里本来就异步，try 回退即可。
                try:
                    icon.run(detached=True)
                except TypeError:
                    icon.run()

            _th.Thread(target=_run_icon, daemon=True).start()
        except Exception:
            self._tray_icon = None

    # ------------------------------------------------------------------ 桌面快捷方式
    def create_desktop_shortcut(self):
        """创建 Windows 桌面快捷方式（.lnk）。使用系统 PowerShell + WScript.Shell COM，
        避免引入第三方依赖（pywin32）也能在任意 Windows 上跑。
        """
        try:
            desktop = os.path.join(os.path.expanduser("~"), "Desktop")
            if not os.path.isdir(desktop):
                os.makedirs(desktop, exist_ok=True)
            lnk_name = "ZTP 设备零配置部署工具.lnk"
            lnk_path = os.path.join(desktop, lnk_name)
            if os.path.isfile(lnk_path):
                if not messagebox.askyesno("已存在",
                        "桌面快捷方式已存在：\n%s\n\n是否覆盖？" % lnk_path):
                    return

            if getattr(sys, 'frozen', False):
                target = sys.executable
                args = ""
                work_dir = os.path.dirname(sys.executable)
            else:
                # 开发模式：链接到 .bat 一样启动
                target = sys.executable
                script = os.path.abspath(__file__)
                args = '"%s"' % script
                work_dir = os.path.dirname(script)

            # 图标：frozen 时让 .lnk 从 exe 取嵌入图标；dev 模式直接指向 ico
            if getattr(sys, 'frozen', False):
                icon_loc = sys.executable + ",0"
            else:
                ico_abs = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                       "assets", "ztp_tiger.ico")
                icon_loc = ico_abs if os.path.isfile(ico_abs) else target

            ps_script = (
                "$ws = New-Object -ComObject WScript.Shell;"
                "$sc = $ws.CreateShortcut('REPL_LNK');"
                "$sc.TargetPath = 'REPL_TARGET';"
                "$sc.Arguments = 'REPL_ARGS';"
                "$sc.WorkingDirectory = 'REPL_WORK';"
                "$sc.IconLocation = 'REPL_ICON';"
                "$sc.Description = 'ZTP 设备零配置部署工具';"
                "$sc.Save();"
            )
            repl = {
                'REPL_LNK': lnk_path.replace("'", "''"),
                'REPL_TARGET': target.replace("'", "''"),
                'REPL_ARGS': args.replace("'", "''"),
                'REPL_WORK': work_dir.replace("'", "''"),
                'REPL_ICON': icon_loc.replace("'", "''"),
            }
            for k, v in repl.items():
                ps_script = ps_script.replace(k, v)

            r = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_script],
                capture_output=True, text=True, timeout=15,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if r.returncode != 0:
                raise RuntimeError(r.stderr or r.stdout or "PowerShell 调用失败")
            try:
                self.log_message("已创建桌面快捷方式：%s" % lnk_path)
            except Exception:
                pass
            messagebox.showinfo("成功", "桌面快捷方式已创建：\n%s" % lnk_path)
        except Exception as e:
            try:
                messagebox.showerror("失败", "创建桌面快捷方式失败：\n%s" % e)
            except Exception:
                pass

# 设备对话框类
class DeviceDialog:
    def __init__(self, parent, title, device_data=None, app_instance=None):
        self.result = None
        self.app_instance = app_instance
        
        # 创建对话框窗口
        self.dialog = tk.Toplevel(parent)
        self.dialog.title(title)
        self.dialog.geometry("500x400")
        self.dialog.transient(parent)
        self.dialog.grab_set()
        
        # 居中显示
        self.dialog.geometry("+%d+%d" % (parent.winfo_rootx() + 50, parent.winfo_rooty() + 50))
        
        # 创建界面
        self.create_widgets(device_data)
        
        # 等待对话框关闭
        self.dialog.wait_window()
    
    def create_widgets(self, device_data):
        """创建对话框界面"""
        main_frame = ttk.Frame(self.dialog)
        main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # 设备名称
        ttk.Label(main_frame, text="设备名称:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.device_name_var = tk.StringVar(value=device_data.get("device_name", "") if device_data else "")
        ttk.Entry(main_frame, textvariable=self.device_name_var, width=30).grid(row=0, column=1, sticky=tk.W, pady=5)
        
        # SN序列号
        ttk.Label(main_frame, text="SN序列号:").grid(row=1, column=0, sticky=tk.W, pady=5)
        self.sn_var = tk.StringVar(value=device_data.get("sn", "") if device_data else "")
        ttk.Entry(main_frame, textvariable=self.sn_var, width=30).grid(row=1, column=1, sticky=tk.W, pady=5)
        
        # 绑定SN变化事件
        self.sn_var.trace('w', self.on_sn_changed)
        # 记录上次自动填入设备名称的值，用于判断是否覆盖用户手动输入
        self._last_autofill_name = ""
        
        # 设备型号
        ttk.Label(main_frame, text="设备型号:").grid(row=2, column=0, sticky=tk.W, pady=5)
        self.model_var = tk.StringVar(value=device_data.get("model", "") if device_data else "")
        model_combobox = ZTPCombobox(main_frame, textvariable=self.model_var, width=27)
        if self.app_instance:
            model_combobox['values'] = self.app_instance.get_model_names()
        model_combobox.grid(row=2, column=1, sticky=tk.W, pady=5)
        
        # 绑定型号变化事件
        self.model_var.trace('w', self.on_model_changed)
        
        # 版本文件
        ttk.Label(main_frame, text="版本文件:").grid(row=3, column=0, sticky=tk.W, pady=5)
        self.version_file_var = tk.StringVar(value=device_data.get("version_file", "") if device_data else "")
        ttk.Entry(main_frame, textvariable=self.version_file_var, width=30).grid(row=3, column=1, sticky=tk.W, pady=5)
        
        # 配置文件
        ttk.Label(main_frame, text="配置文件:").grid(row=4, column=0, sticky=tk.W, pady=5)
        self.config_file_var = tk.StringVar(value=device_data.get("config_file", "") if device_data else "")
        ttk.Entry(main_frame, textvariable=self.config_file_var, width=30).grid(row=4, column=1, sticky=tk.W, pady=5)
        
        # 补丁文件
        ttk.Label(main_frame, text="补丁文件:").grid(row=5, column=0, sticky=tk.W, pady=5)
        self.patch_file_var = tk.StringVar(value=device_data.get("patch_file", "") if device_data else "")
        ttk.Entry(main_frame, textvariable=self.patch_file_var, width=30).grid(row=5, column=1, sticky=tk.W, pady=5)
        
        # 按钮
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=6, column=0, columnspan=2, pady=20)
        
        ttk.Button(button_frame, text="确定", style="Primary.TButton", command=self.ok_clicked).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="取消", command=self.cancel_clicked).pack(side=tk.LEFT, padx=5)
    
    def on_sn_changed(self, *args):
        """SN输入变化时自动加载配置文件"""
        sn = self.sn_var.get().strip()
        if not sn:
            return
        
        # 自动加载配置文件（委托给 app 统一查找，避免重复逻辑）
        if self.app_instance and hasattr(self.app_instance, '_find_config_file_for_sn'):
            config_file = self.app_instance._find_config_file_for_sn(sn)
            if config_file:
                self.config_file_var.set(config_file)

        # 自动填充设备名称 = SN（仅在用户未手动改名时，避免覆盖手动输入）
        cur_name = self.device_name_var.get().strip()
        if not cur_name or cur_name == getattr(self, '_last_autofill_name', ''):
            self.device_name_var.set(sn)
            self._last_autofill_name = sn
    
    def on_model_changed(self, *args):
        """设备型号变化时自动填充默认版本文件和补丁文件"""
        selected_model = self.model_var.get().strip()
        if not selected_model or not self.app_instance:
            return
        
        # 检查型号管理中是否有该型号的默认配置
        if hasattr(self.app_instance, 'device_models') and selected_model in self.app_instance.device_models:
            model_config = self.app_instance.device_models[selected_model]
            
            # 自动填充默认版本文件
            default_version = _format_field(model_config.get('default_version', ''))
            if default_version:
                self.version_file_var.set(default_version)
            
            # 自动填充默认补丁文件
            default_patch = _format_field(model_config.get('default_patch', ''))
            if default_patch:
                self.patch_file_var.set(default_patch)
    
    def select_template(self):
        """选择模板"""
        # 定义模板选项
        templates = {
            "H3C S6800G": {
                "default_version": "S6800G-CMW710-R8307P60.ipe",
                "upgrade_command": "boot-loader file flash:/{ipe} all main",
                "upgrade_with_patch_command": "boot-loader file flash:/{ipe} patch flash:/{patch} all main",
                "reboot_command": "reboot force",
                "default_patch": "s6800g-cmw710-system-patch-r8307p60hs01.bin",
                "patch_command": "install activate patch flash:/{patch} all main",
                "commit_command": "install commit"
            },
            "H3C S5560": {
                "default_version": "s5560-cmw710-boot-r6555p01.bin",
                "upgrade_command": "boot-loader file flash:/{ipe} main",
                "upgrade_with_patch_command": "boot-loader file flash:/{ipe} patch flash:/{patch} main",
                "reboot_command": "reboot force",
                "default_patch": "s5560-cmw710-system-patch-r6555p01hs01.bin",
                "patch_command": "install activate patch flash:/{patch} all main",
                "commit_command": "install commit"
            },
            "H3C S5130": {
                "default_version": "s5130-cmw710-boot-r3507p09.bin",
                "upgrade_command": "boot-loader file flash:/{ipe} main",
                "upgrade_with_patch_command": "boot-loader file flash:/{ipe} patch flash:/{patch} main",
                "reboot_command": "reboot force",
                "default_patch": "s5130-cmw710-system-patch-r3507p09hs01.bin",
                "patch_command": "install activate patch flash:/{patch} all main",
                "commit_command": "install commit"
            },
            "H3C F5000 (防火墙 cfa0)": {
                "default_version": "F5000-CMW710-R9333P21.ipe",
                "upgrade_command": "boot-loader file cfa0:/{ipe} all main",
                "upgrade_with_patch_command": "boot-loader file cfa0:/{ipe} patch cfa0:/{patch} all main",
                "reboot_command": "reboot force",
                "default_patch": "",
                "patch_command": "install activate patch cfa0:/{patch} all main",
                "commit_command": "install commit"
            }
        }
        
        # 创建选择对话框
        template_dialog = tk.Toplevel(self.dialog)
        template_dialog.title("选择模板")
        template_dialog.geometry("300x200")
        template_dialog.transient(self.dialog)
        template_dialog.grab_set()
        
        # 居中显示
        template_dialog.geometry("+%d+%d" % (self.dialog.winfo_rootx() + 100, self.dialog.winfo_rooty() + 100))
        
        # 创建列表框
        frame = ttk.Frame(template_dialog)
        frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        ttk.Label(frame, text="选择设备模板:").pack(pady=5)
        
        listbox = tk.Listbox(frame)
        for template_name in templates.keys():
            listbox.insert(tk.END, template_name)
        listbox.pack(fill=tk.BOTH, expand=True, pady=5)
        
        # 按钮框架
        btn_frame = ttk.Frame(frame)
        btn_frame.pack(pady=5)
        
        def apply_template():
            selection = listbox.curselection()
            if selection:
                template_name = listbox.get(selection[0])
                template = templates[template_name]
                
                # 应用模板
                self.model_name_var.set(template_name)
                self.series_var.set("H3C")
                self.default_version_var.set(template["default_version"])
                self.upgrade_command_text.delete(1.0, tk.END)
                self.upgrade_command_text.insert(tk.END, template["upgrade_command"])
                self.upgrade_with_patch_command_text.delete(1.0, tk.END)
                self.upgrade_with_patch_command_text.insert(tk.END, template.get("upgrade_with_patch_command", ""))
                self.reboot_command_var.set(template["reboot_command"])
                self.default_patch_var.set(template["default_patch"])
                self.patch_command_text.delete(1.0, tk.END)
                self.patch_command_text.insert(tk.END, template["patch_command"])
                self.commit_command_var.set(template.get("commit_command", "install commit"))
                
                template_dialog.destroy()
        
        ttk.Button(btn_frame, text="应用", style="Primary.TButton", command=apply_template).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="取消", command=template_dialog.destroy).pack(side=tk.LEFT, padx=5)
    
    def on_version_changed(self, *args):
        """版本文件变化时动态更新命令"""
        version_file = self.default_version_var.get().strip()
        if not version_file:
            return
        
        # 根据文件名推断设备类型和命令
        if "S6800G" in version_file.upper():
            # H3C S6800G 系列
            upgrade_cmd = f"boot-loader file flash:/{version_file} all main"
            patch_file = version_file.replace(".ipe", "").lower() + "-system-patch.bin"
            patch_cmd = f"install activate patch flash:/{patch_file} all main"
        elif "S5560" in version_file.upper():
            # H3C S5560 系列
            upgrade_cmd = f"boot-loader file flash:/{version_file} main"
            patch_file = version_file.replace(".bin", "").lower() + "-system-patch.bin"
            patch_cmd = f"install activate patch flash:/{patch_file} all main"
        elif "S5130" in version_file.upper():
            # H3C S5130 系列
            upgrade_cmd = f"boot-loader file flash:/{version_file} main"
            patch_file = version_file.replace(".bin", "").lower() + "-system-patch.bin"
            patch_cmd = f"install activate patch flash:/{patch_file} all main"
        elif "WX" in version_file.upper():
            # WX 系列无线控制器为独立设备，不支持 all main
            upgrade_cmd = f"boot-loader file flash:/{version_file} main"
            patch_file = version_file.replace(".ipe", "").lower() + "-system-patch.bin"
            patch_cmd = f"install activate patch flash:/{patch_file} all main"
        else:
            # 通用华三命令格式：.ipe 默认按堆叠/框式用 all main，其他用 main
            if version_file.endswith(".ipe"):
                upgrade_cmd = f"boot-loader file flash:/{version_file} all main"
            else:
                upgrade_cmd = f"boot-loader file flash:/{version_file} main"
            patch_file = "patch_file.bin"
            patch_cmd = f"install activate patch flash:/{patch_file} all main"
        
        # 更新升级命令
        self.upgrade_command_text.delete(1.0, tk.END)
        self.upgrade_command_text.insert(tk.END, upgrade_cmd)
        
        # 更新补丁命令
        self.patch_command_text.delete(1.0, tk.END)
        self.patch_command_text.insert(tk.END, patch_cmd)
    
    def ok_clicked(self):
        """确定按钮点击事件"""
        if not self.device_name_var.get().strip():
            messagebox.showerror("错误", "请输入设备名称！")
            return
        
        config_file = self.config_file_var.get().strip()
        if config_file and not config_file.lower().endswith(('.cfg', '.txt', '.conf')):
            config_file += '.cfg'
        self.result = {
            "device_name": self.device_name_var.get().strip(),
            "sn": self.sn_var.get().strip(),
            "model": self.model_var.get().strip(),
            "version_file": self.version_file_var.get().strip(),
            "config_file": config_file,
            "patch_file": self.patch_file_var.get().strip()
        }
        self.dialog.destroy()
    
    def cancel_clicked(self):
        """取消按钮点击事件"""
        self.dialog.destroy()

# 型号对话框类
class ModelDialog:
    def __init__(self, parent, title, model_data=None):
        self.result = None
        
        # 创建对话框窗口
        self.dialog = tk.Toplevel(parent)
        self.dialog.title(title)
        self.dialog.geometry("500x600")
        self.dialog.transient(parent)
        self.dialog.grab_set()
        
        # 居中显示
        self.dialog.geometry("+%d+%d" % (parent.winfo_rootx() + 50, parent.winfo_rooty() + 50))
        
        # 创建界面
        self.create_widgets(model_data)
        
        # 等待对话框关闭
        self.dialog.wait_window()
    
    def create_widgets(self, model_data):
        """创建对话框界面"""
        main_frame = ttk.Frame(self.dialog)
        main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # 设备型号
        ttk.Label(main_frame, text="设备型号:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.model_name_var = tk.StringVar(value=model_data.get("model_name", "") if model_data else "")
        ttk.Entry(main_frame, textvariable=self.model_name_var, width=40).grid(row=0, column=1, sticky=tk.W, pady=5)
        
        # 厂商
        ttk.Label(main_frame, text="厂商:").grid(row=1, column=0, sticky=tk.W, pady=5)
        self.series_var = tk.StringVar(value=model_data.get("series", "") if model_data else "")
        vendor_frame = ttk.Frame(main_frame)
        vendor_frame.grid(row=1, column=1, sticky=tk.W, pady=5)
        ttk.Entry(vendor_frame, textvariable=self.series_var, width=30).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(vendor_frame, text="H3C模板", command=self.apply_h3c_template).pack(side=tk.LEFT)
        
        # 默认版本文件
        ttk.Label(main_frame, text="默认版本文件:").grid(row=2, column=0, sticky=tk.W, pady=5)
        self.default_version_var = tk.StringVar(value=model_data.get("default_version", "") if model_data else "")
        self.version_entry = ttk.Entry(main_frame, textvariable=self.default_version_var, width=40)
        self.version_entry.grid(row=2, column=1, sticky=tk.W, pady=5)
        
        # 绑定版本文件变化事件
        self.default_version_var.trace('w', self.on_version_changed)
        
        # 升级命令
        ttk.Label(main_frame, text="升级命令:").grid(row=3, column=0, sticky=tk.W, pady=5)
        self.upgrade_command_var = tk.StringVar(value=model_data.get("upgrade_command", "") if model_data else "")
        upgrade_entry = tk.Text(main_frame, width=50, height=3)
        upgrade_entry.insert(tk.END, self.upgrade_command_var.get())
        upgrade_entry.grid(row=3, column=1, sticky=tk.W, pady=5)
        self.upgrade_command_text = upgrade_entry
        
        # 升级+补丁合一命令(版本与补丁都不一致时，用一条命令同时下发)
        ttk.Label(main_frame, text="升级+补丁命令:").grid(row=4, column=0, sticky=tk.W, pady=5)
        self.upgrade_with_patch_command_var = tk.StringVar(value=model_data.get("upgrade_with_patch_command", "") if model_data else "")
        combined_entry = tk.Text(main_frame, width=50, height=3)
        combined_entry.insert(tk.END, self.upgrade_with_patch_command_var.get())
        combined_entry.grid(row=4, column=1, sticky=tk.W, pady=5)
        self.upgrade_with_patch_command_text = combined_entry

        # 重启命令
        ttk.Label(main_frame, text="重启命令:").grid(row=5, column=0, sticky=tk.W, pady=5)
        self.reboot_command_var = tk.StringVar(value=model_data.get("reboot_command", "") if model_data else "")
        ttk.Entry(main_frame, textvariable=self.reboot_command_var, width=40).grid(row=5, column=1, sticky=tk.W, pady=5)
        
        # 补丁文件
        ttk.Label(main_frame, text="补丁文件:").grid(row=6, column=0, sticky=tk.W, pady=5)
        self.default_patch_var = tk.StringVar(value=model_data.get("default_patch", "") if model_data else "")
        ttk.Entry(main_frame, textvariable=self.default_patch_var, width=40).grid(row=6, column=1, sticky=tk.W, pady=5)
        
        # 补丁命令
        ttk.Label(main_frame, text="补丁命令:").grid(row=7, column=0, sticky=tk.W, pady=5)
        self.patch_command_var = tk.StringVar(value=model_data.get("patch_command", "") if model_data else "")
        patch_entry = tk.Text(main_frame, width=50, height=3)
        patch_entry.insert(tk.END, self.patch_command_var.get())
        patch_entry.grid(row=7, column=1, sticky=tk.W, pady=5)
        self.patch_command_text = patch_entry

        # 补丁提交命令(热补丁需 install commit 才能持久生效)
        ttk.Label(main_frame, text="提交命令:").grid(row=8, column=0, sticky=tk.W, pady=5)
        self.commit_command_var = tk.StringVar(value=(model_data.get("commit_command", "") if model_data else "") or "install commit")
        ttk.Entry(main_frame, textvariable=self.commit_command_var, width=40).grid(row=8, column=1, sticky=tk.W, pady=5)

        # 占位符说明
        ttk.Label(
            main_frame,
            text="提示: 命令中可用 {ipe} / {patch} 占位符，生成脚本时自动替换为实际文件名；\n"
                 "介质前缀(flash:/、cfa0:/)按型号在命令里写死即可。",
            foreground="#8B9BB0",
            justify=tk.LEFT
        ).grid(row=9, column=0, columnspan=2, sticky=tk.W, pady=(8, 0))
        
        # 按钮
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=10, column=0, columnspan=2, pady=20)
        
        ttk.Button(button_frame, text="确定", style="Primary.TButton", command=self.ok_clicked).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="取消", command=self.cancel_clicked).pack(side=tk.LEFT, padx=5)
    

    def _current_media(self):
        """从已填写的升级命令里推断介质前缀(flash:/ 或 cfa0:/ 等)，默认 flash:/"""
        try:
            existing = self.upgrade_command_text.get(1.0, tk.END)
        except Exception:
            existing = ""
        match = re.search(r'([A-Za-z0-9_]+:/)', existing or "")
        return match.group(1) if match else "flash:/"

    def on_version_changed(self, *args):
        """版本文件变化时自动更新各命令(统一使用 {ipe}/{patch} 占位符)"""
        new_version = self.default_version_var.get().strip()
        if not new_version:
            return

        media = self._current_media()

        # 独立无线控制器(WX 开头)使用 'main' 而非 'all main'，其余型号用 'all main'
        use_all = not new_version.upper().startswith('WX')
        suffix = 'all main' if use_all else 'main'

        # 升级命令(占位符形式，与型号无关，生成脚本时再填实际文件名)
        upgrade_command = ("boot-loader file {media}{{ipe}} " + suffix).format(media=media)
        self.upgrade_command_text.delete(1.0, tk.END)
        self.upgrade_command_text.insert(1.0, upgrade_command)

        # 升级+补丁合一命令
        combined_command = ("boot-loader file {media}{{ipe}} patch {media}{{patch}} " + suffix).format(media=media)
        self.upgrade_with_patch_command_text.delete(1.0, tk.END)
        self.upgrade_with_patch_command_text.insert(1.0, combined_command)

        # 补丁命令
        patch_command = "install activate patch {media}{{patch}} all main".format(media=media)
        self.patch_command_text.delete(1.0, tk.END)
        self.patch_command_text.insert(1.0, patch_command)

        # 提交命令(热补丁必须 commit 才能持久生效)
        if not self.commit_command_var.get().strip():
            self.commit_command_var.set("install commit")

        # 根据版本文件自动推断补丁文件名(仅当补丁文件为空时填充，避免覆盖用户手填值)
        if new_version.endswith('.ipe') and not self.default_patch_var.get().strip():
            base_name = new_version.replace('.ipe', '').lower()
            # S6800G-CMW710-R8307P60.ipe -> s6800g-cmw710-system-patch-r8307p60hs01.bin
            parts = base_name.split('-')
            if len(parts) >= 3:
                patch_file = "{0}-{1}-system-patch-{2}hs01.bin".format(parts[0], parts[1], parts[2])
            else:
                patch_file = base_name + "-system-patch-hs01.bin"
            self.default_patch_var.set(patch_file)
    
    def apply_h3c_template(self):
        """应用H3C模板"""
        # 自动填充H3C厂商信息
        self.series_var.set("H3C")
        
        # 自动填充默认版本文件（S6800G系列示例）
        self.default_version_var.set("xxx.ipe")
        
        # 自动填充重启命令
        self.reboot_command_var.set("reboot force")

        # 提交命令
        self.commit_command_var.set("install commit")
        
        # 触发版本文件变化事件，自动填充相关命令
        self.on_version_changed()
    
    def ok_clicked(self):
        """确定按钮点击事件"""
        if not self.model_name_var.get().strip():
            messagebox.showerror("错误", "请输入型号名称！")
            return
        
        self.result = {
            "model_name": self.model_name_var.get().strip(),
            "series": self.series_var.get().strip(),
            "default_version": self.default_version_var.get().strip(),
            "upgrade_command": self.upgrade_command_text.get(1.0, tk.END).strip(),
            "upgrade_with_patch_command": self.upgrade_with_patch_command_text.get(1.0, tk.END).strip(),
            "reboot_command": self.reboot_command_var.get().strip(),
            "default_patch": self.default_patch_var.get().strip(),
            "patch_command": self.patch_command_text.get(1.0, tk.END).strip(),
            "commit_command": self.commit_command_var.get().strip()
        }
        self.dialog.destroy()
    
    def cancel_clicked(self):
        """取消按钮点击事件"""
        self.dialog.destroy()

# =====================================================================
# 纯标准库 xlsx 读写（零第三方依赖，避免打包后因缺少 pandas/openpyxl 报错）
# 生成的 xlsx 使用 inlineStr 单元格，结构最简单；导入端用
# read_xlsx_simple 解析我们自己导出的这种格式即可。
# =====================================================================

def _xml_escape(s):
    """转义 XML 文本中的特殊字符。"""
    return (str(s).replace('&', '&amp;').replace('<', '&lt;')
            .replace('>', '&gt;').replace('"', '&quot;'))


def write_xlsx(path, headers, rows, sheet_name="Sheet1"):
    """用标准库 zipfile 写出最小可打开的 .xlsx（inlineStr，无 sharedStrings）。

    headers: 表头列表；rows: 二维数据（每行与 headers 等长或更长均可）。
    数字按 <v> 写入，其余按 inlineStr 文本写入。
    """
    import zipfile

    def col_letter(idx):
        s = ""
        n = idx
        while n > 0:
            n, r = divmod(n - 1, 26)
            s = chr(65 + r) + s
        return s

    def sheet_xml():
        out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
               '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>']
        all_rows = [list(headers)] + [list(r) for r in rows]
        for ri, row in enumerate(all_rows, start=1):
            out.append('<row r="%d">' % ri)
            for ci, val in enumerate(row, start=1):
                ref = "%s%d" % (col_letter(ci), ri)
                if isinstance(val, bool):
                    out.append('<c r="%s" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, _xml_escape(val)))
                elif isinstance(val, (int, float)):
                    out.append('<c r="%s"><v>%s</v></c>' % (ref, val))
                else:
                    out.append('<c r="%s" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, _xml_escape(val)))
            out.append('</row>')
        out.append('</sheetData></worksheet>')
        return "".join(out)

    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
          '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
          '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    wb = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
          '<sheets><sheet name="%s" sheetId="1" r:id="rId1"/></sheets></workbook>' % _xml_escape(sheet_name))
    wb_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')

    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', ct)
        z.writestr('_rels/.rels', rels)
        z.writestr('xl/workbook.xml', wb)
        z.writestr('xl/_rels/workbook.xml.rels', wb_rels)
        z.writestr('xl/worksheets/sheet1.xml', sheet_xml())


def read_xlsx_simple(path):
    """只读我们自己导出的 inlineStr 格式 xlsx，返回 (headers, rows)。

    仅解析第一行表头与后续数据行，不依赖 pandas/openpyxl。
    """
    import zipfile
    import xml.etree.ElementTree as ET

    ns = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    with zipfile.ZipFile(path) as z:
        xml_text = z.read('xl/worksheets/sheet1.xml').decode('utf-8')
    root = ET.fromstring(xml_text)
    data = root.find('%ssheetData' % ns)
    rows = []
    for row in data.findall('%srow' % ns):
        cells = []
        for c in row.findall('%sc' % ns):
            t = c.find('%sis/%st' % (ns, ns))
            v = c.find('%sv' % ns)
            if t is not None and t.text is not None:
                cells.append(t.text)
            elif v is not None and v.text is not None:
                cells.append(v.text)
            else:
                cells.append('')
        rows.append(cells)
    headers = rows[0] if rows else []
    body = rows[1:] if len(rows) > 1 else []
    return headers, body


def _cell_str(row, col_map, key):
    """按列名从 read_xlsx_simple 返回的行里取单元格字符串（空/nan 转空串）。"""
    idx = col_map.get(key)
    if idx is None or idx >= len(row):
        return ''
    v = row[idx]
    if v is None:
        return ''
    s = str(v).strip()
    if s.lower() in ('nan', 'none', 'null', '<na>'):
        return ''
    return s


def _format_field(value):
    """统一字段显示：空值、NaN、None 等统一显示为空字符串"""
    if value is None:
        return ""
    try:
        import pandas as pd
        if pd.isna(value):
            return ""
    except Exception:
        pass
    s = str(value).strip()
    if s.lower() in ("nan", "none", "null", "<na>"):
        return ""
    return s


def _ensure_all_runtime_dirs():
    """在创建任何 GUI 之前，确保程序运行所需目录全部存在。

    设计目标（针对打包为 exe 供同事使用的场景）：
    同事解压后双击 exe 即可运行，无需任何手动建目录操作。
    目录创建与 GUI 构建完全解耦——即便后续界面初始化在某些环境下
    卡住，目录也已提前建好，同事直接可用。
    """
    if getattr(sys, 'frozen', False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.abspath('.')
    required = ['version', '\u914d\u7f6e\u6587\u4ef6', 'scripts', 'configuration', 'logs']
    for d in required:
        try:
            p = os.path.join(base, d)
            if not os.path.isdir(p):
                os.makedirs(p, exist_ok=True)
        except Exception:
            pass


def main():
    """主函数"""
    # 提前创建运行所需目录（与 GUI 构建解耦，确保同事双击 exe 即可用，无需手动建目录）
    try:
        _ensure_all_runtime_dirs()
    except Exception:
        pass

    # 高分屏 DPI 感知：必须在创建 Tk 根窗口之前设置，
    # 否则整窗会被 Windows 按缩放比拉伸，表格小字发虚/糊状。
    try:
        if hasattr(ctypes, "windll") and hasattr(ctypes.windll, "shcore"):
            # PROCESS_SYSTEM_DPI_AWARE = 1
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    root = tk.Tk()

    # 让 Tk 按系统真实 DPI 计算控件尺寸与字号（配合上面的 DPI 感知，文字更锐利）
    try:
        if hasattr(ctypes, "windll") and hasattr(ctypes.windll, "user32"):
            try:
                # Windows 8.1+
                _dpi = ctypes.windll.user32.GetDpiForSystem()
            except Exception:
                # 旧版 Windows 回退方案
                _hdc = ctypes.windll.user32.GetDC(0)
                _dpi = ctypes.windll.gdi32.GetDeviceCaps(_hdc, 88)  # LOGPIXELSX = 88
                ctypes.windll.user32.ReleaseDC(0, _hdc)
            if _dpi and _dpi > 0:
                # Tk 缩放因子 = 每英寸像素数 / 72（1 point = 1/72 inch）
                root.tk.call('tk', 'scaling', _dpi / 72.0)
    except Exception:
        pass

    app = ZTPIntegratedTool(root)
    
    # 首次启动：若 exe 同目录没有设备导入模板则自动生成（纯标准库，无 pandas 依赖）
    try:
        app.ensure_device_template()
    except Exception:
        pass

    # 启动设备开局状态自动刷新（每 3 秒刷新状态列与汇总）
    try:
        app.start_status_refresh()
    except Exception:
        pass

    # 启动网卡热插拔轮询（每 5 秒比对，变化时自动刷新 DHCP IP 下拉）
    try:
        app.start_nic_poll()
    except Exception:
        pass

    # 设置关闭事件
    root.protocol("WM_DELETE_WINDOW", app.on_closing)
    
    # 启动后静默检查更新（延后 6 秒，避开预检/状态刷新；失败只写日志不弹窗）
    try:
        root.after(6000, lambda: app._check_update(manual=False))
    except Exception:
        pass

    # 启动主循环
    root.mainloop()

if __name__ == "__main__":
    main()