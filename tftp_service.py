# -*- coding: utf-8 -*-
"""ZTP 内置 TFTP 服务（自 ztp_integrated_tool.py 抽出，v1/v2 共用同一份实现）

抽离原则
--------
  · 不 import tkinter、不持有任何 GUI 控件引用；
  · 日志与结构化事件全部走 bus：v1 的 Tk 监控页和 v2 的 WebSocket 前端都只是订阅者；
  · app 参数只为兼容 v1 旧调用签名保留，可为 None；服务不再依赖它工作。

协议行为与抽离前完全一致（RRQ / octet / blksize / tsize / timeout 选项协商）。
"""

import json
import os
import socket
import struct
import threading
import time

from bus import bus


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
        """统一日志出口：优先走事件总线（Tk 界面 / v2 WebSocket 都只是订阅者）。

        总线无人订阅（纯脚本单跑服务）时回退 app.log_message / print，行为与抽离前一致。
        """
        text = "[TFTP] " + msg
        try:
            if bus.log('INFO', text, source='TFTP'):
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
        """推结构化事件（v2 传输进度/事件流靠它驱动）；失败绝不影响 TFTP 服务本身。"""
        try:
            bus.emit(topic, payload, source='TFTP')
        except Exception:
            pass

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
            self._emit('tftp.transfer', dict(record))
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
            self._emit('tftp.config_downloaded', {'filename': filename})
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

        self._emit('tftp.transfer_start', {
            'client': '%s:%d' % (addr[0], addr[1]),
            'filename': filename,
            'filesize': filesize,
            'blksize': blksize,
        })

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
