# -*- coding: utf-8 -*-
"""ZTP 内置 DHCP 服务（自 ztp_integrated_tool.py 抽出，v1/v2 共用同一份实现）

抽离原则
--------
  · 不 import tkinter、不持有任何 GUI 控件引用；
  · 日志与结构化事件全部走 bus：v1 的 Tk 监控页和 v2 的 WebSocket 前端都只是订阅者；
  · app 参数只为兼容 v1 旧调用签名保留，可为 None；服务不再依赖它工作。

协议行为与抽离前完全一致（见类注释里的四条修复说明）。
"""

import ipaddress
import socket
import struct
import threading

from bus import bus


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
        """统一日志出口：优先走事件总线（Tk 界面 / v2 WebSocket 都只是订阅者）。

        总线无人订阅（纯脚本单跑服务）时回退 app.log_message / print，行为与抽离前一致。
        """
        text = "[DHCP] " + msg
        try:
            if bus.log('INFO', text, source='DHCP'):
                return
        except Exception:
            pass
        if self.app is not None and hasattr(self.app, 'log_message'):
            try:
                self.app.log_message(text)
                return
            except Exception:
                pass
        print(text)

    def _emit(self, topic, payload):
        """推结构化事件（v2 实时租约表靠它驱动）；失败绝不影响 DHCP 服务本身。"""
        try:
            bus.emit(topic, payload, source='DHCP')
        except Exception:
            pass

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
            self._emit('dhcp.offer', {'mac': mac, 'ip': self._int2ip(offer), 'state': 'OFFER'})
            self._send(self._build_reply(data, 2, offer), broadcast, ciaddr_int)

        elif msg_type == 3:  # REQUEST
            req = requested_ip
            if req is None and ciaddr_int:
                req = ciaddr_int
            if req is None and mac in self.offered:
                req = self.offered[mac]
            if req is None or not self._in_pool(req) or self._taken(req, mac):
                self._log("REQUEST %s -> NAK (IP=%s 不可用)" % (mac, self._int2ip(req) if req else 'None'))
                self._emit('dhcp.nak', {'mac': mac, 'ip': self._int2ip(req) if req else '',
                                        'state': 'NAK'})
                self._send(self._build_reply(data, 6, 0), broadcast, ciaddr_int)
                return
            self.leases[mac] = req
            if mac in self.offered:
                del self.offered[mac]
            self._log("REQUEST %s -> ACK %s" % (mac, self._int2ip(req)))
            self._emit('dhcp.ack', {'mac': mac, 'ip': self._int2ip(req), 'state': 'ACK',
                                    'lease_time': int(self.lease_time)})
            self._send(self._build_reply(data, 5, req), broadcast, ciaddr_int)

        elif msg_type == 8:  # INFORM
            self._log("INFORM %s -> ACK(仅选项)" % mac)
            self._emit('dhcp.inform', {'mac': mac, 'state': 'INFORM'})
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
