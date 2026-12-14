# -*- coding: utf-8 -*-
"""自动回采引擎（纯新增模块，不依赖 ztp_config.json / 现有页面逻辑）。

职责：跟随 TFTP 开局事件自动回采设备配置，无人值守跑完一批设备。

事件流：
  notify_config_downloaded(filename)   TFTP 配置下载完成（宿主在传输完成后调用）
    -> 解析 SN -> 匹配设备表 -> 幂等检查 -> 启动探测线程
    -> L2 就绪探测（TCP 22 + SSH banner 握手，指数退避 15/30/60/120s，
       总超时上限可配，默认 600s）
    -> 就绪即提交 ThreadPoolExecutor(max_workers=N)（池内排队 = 就绪池，并发闸门）
    -> ztp_recall.ssh_recall_commands 回采 + 比对 + 存档

幂等：
  - 成功 SN 记入 self.done，同 SN 再次下载且下发配置未更新（mtime/size 指纹一致）则跳过；
  - 配置更新（重新放置文件 / mtime 变化）或宿主调用 reset_done() 后才会重采。

失败兜底：
  - 探测超时 / 未配置管理IP / 回采异常 -> 记入 self.failed（可 retry_failed 重采）。

宿主回调（线程安全由宿主保证，宿主内部用 root.after 切主线程）：
  app._auto_recall_log(msg)
  app._auto_recall_refresh_counts()
  app._auto_recall_on_device_result(name, sn_norm, ok, detail, archive)
"""

import os
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor

# v9.7：SSH 就绪探测第二层（Transport 握手）需要 paramiko。
# 主程序里有 paramiko；探测模块轻量化导入，失败时 _probe_once 退化为 banner-only。
try:
    import paramiko
except Exception:
    paramiko = None

try:
    import ztp_recall
except Exception:
    ztp_recall = None


def _norm_sn(sn):
    """SN 归一化：大写 + 去冒号/破折号（与主程序 _normalize_sn 保持一致）。"""
    return str(sn or '').upper().replace(':', '').replace('-', '')


class AutoRecallEngine:
    """跟随 TFTP 开局事件自动回采设备配置。"""

    # 探测重试间隔（秒）；v9.9d 改为固定间隔（原指数退避 15/30/60/120s 会把
    # 已就绪设备空等 2 分钟以上）。保留元组形式便于自检时缩短。
    PROBE_INTERVALS = (15,)
    # L2 就绪探测：TCP 连接 + banner 读取单次超时
    PROBE_CONNECT_TIMEOUT = 5
    # 单台回采预算（与方案确认值一致，全部可改）：
    SSH_CONNECT_TIMEOUT = 10    # SSH 连接/认证超时
    SSH_READ_IDLE = 30          # 单次读空闲（静默窗口，30s 无数据才唤醒检查）
    SSH_TOTAL_FUSE = 120        # 单台总保险丝：任一步超时即判定失败、释放名额
    DEFAULT_CMDS = ["scr dis", "dis cur", "dis version", "dis dev man", "dis ll ne l"]
    # v9.7 新增：SSH 就绪预热（v8 之前直接探测导致"入队 1 秒就绪"假阳性——
    # 设备刚下完配置尚未重启，旧 SSH session 与新凭据不一致，banner 探测通过
    # 但实际回采会认证失败）。给设备重启/凭据切换留 30s 缓冲。
    PROBE_WARMUP_SEC = 30

    def __init__(self, app):
        self.app = app
        self._lock = threading.RLock()
        self._running = False
        self._stop_event = threading.Event()
        self._executor = None
        self._probe_threads = {}     # sn_norm -> Thread
        self._in_probe = {}          # sn_norm -> name（探测中）
        self._pending = {}           # sn_norm -> name（已提交，池内排队/执行中）
        self.done = {}               # sn_norm -> {name, ts}（回采成功）
        self.failed = {}             # sn_norm -> {name, reason, ts}（失败可重试）
        self._fp_cache = {}          # sn_norm -> (mtime, size) 下发配置指纹
        self._cred_extract_enabled = True  # 默认开启"从下发配置提取凭据"
        self._cfg_cred_cache = {}    # sn_norm -> (user, pwd, size, mtime, cfg_path)
        self._concurrency = 10
        self._probe_total_timeout = 600
        self._cmds = list(self.DEFAULT_CMDS)
        self._user = ''
        self._pwd = ''
        self._port = 22

    # ---------------------------------------------------------------- 宿主控制
    def start(self, concurrency=10, probe_total_timeout=600,
              user='', pwd='', port=22, cmds=None, cred_extract=True):
        """启动自动回采。done/failed 历史保留（场景2 分批部署跨重启不重采）。

        cred_extract=True 时，引擎从下发 end_<SN>.cfg 自动取 SSH 账号密码
        （优先级：下发配置 > 设备级 recall_creds > 全局凭据）。
        """
        self.stop()
        with self._lock:
            try:
                self._concurrency = max(1, min(int(concurrency or 10), 50))
            except Exception:
                self._concurrency = 10
            try:
                self._probe_total_timeout = max(30, int(probe_total_timeout or 600))
            except Exception:
                self._probe_total_timeout = 600
            self._stop_event = threading.Event()
            self._executor = ThreadPoolExecutor(
                max_workers=self._concurrency, thread_name_prefix='auto-recall')
            self._user = user or ''
            self._pwd = pwd or ''
            try:
                self._port = int(port or 22)
            except Exception:
                self._port = 22
            self._cmds = [c.strip() for c in (cmds or []) if c.strip()] or list(self.DEFAULT_CMDS)
            self._cred_extract_enabled = bool(cred_extract)
            self._cfg_cred_cache.clear()  # 重启开关后清缓存，避免旧凭据混用
            self._running = True
        self._emit_log('自动回采已启动：并发 {}，探测总超时 {}s，单台保险丝 {}s，凭据自动提取={}'.format(
            self._concurrency, self._probe_total_timeout, self.SSH_TOTAL_FUSE,
            '开' if self._cred_extract_enabled else '关'))
        # v9.9 存量扫描：下载信号只在 TFTP 完成瞬间发一次且不补发，
        # 「先批量下发、后启动自动回采」的设备必须在这里补入队，否则永远等不到回采。
        self._seed_existing()
        self._emit_counts()

    def _seed_existing(self):
        """启动存量扫描：磁盘上已是 end_<SN>.cfg（设备已拉走配置）的设备直接入队。

        未拉走的（磁盘只有原名 {SN}.cfg）不动，继续等下载信号；
        已 done 且配置指纹未变的跳过（幂等，与 notify_config_downloaded 同规则）。
        """
        try:
            devices = dict(getattr(self.app, 'devices', {}) or {})
        except Exception:
            return
        seeded = 0
        for name, dev in devices.items():
            if not self._running or self._stop_event.is_set():
                return
            dev = dev or {}
            sn_norm = _norm_sn(str(dev.get('sn', '') or ''))
            if not sn_norm:
                continue
            with self._lock:
                if sn_norm in self._in_probe or sn_norm in self._pending:
                    continue
                if sn_norm in self.done:
                    fp = self._config_fingerprint(dev)
                    old_fp = self._fp_cache.get(sn_norm)
                    if fp is not None and old_fp is not None and old_fp == fp:
                        continue
            try:
                cfg_path = self.app._recall_resolve_config(dev)
            except Exception:
                cfg_path = None
            if not cfg_path:
                continue
            if not os.path.basename(cfg_path).lower().startswith('end_'):
                continue  # 还没被设备拉走，等下载信号
            with self._lock:
                self._fp_cache[sn_norm] = self._config_fingerprint(dev)
            seeded += 1
            self._enqueue(sn_norm, name)
        if seeded:
            self._emit_log('存量扫描：{} 台设备已拉走配置（end_ 文件在盘），补入队探测'.format(seeded))
        else:
            self._emit_log('存量扫描：暂无已拉走配置的设备（继续等待下载信号）')

    def stop(self):
        """停止：不再入队、探测线程尽快退出；已在池内的回采任务自然收尾（有保险丝）。"""
        with self._lock:
            was = self._running
            self._running = False
        self._stop_event.set()
        ex = self._executor
        if ex is not None:
            try:
                ex.shutdown(wait=False)
            except Exception:
                pass
        if was:
            self._emit_log('自动回采已停止（已入队的回采任务将跑完收尾）')
        self._emit_counts()

    def is_running(self):
        with self._lock:
            return self._running

    def counts(self):
        with self._lock:
            return {
                'probing': len(self._in_probe),
                'pending': len(self._pending),         # 排队的 + 执行中的，UI 上显示为"采集中"
                'done': len(self.done),
                'failed': len(self.failed),
            }

    def state_snapshot(self):
        """返回 (done, failed) 的浅拷贝，供宿主持久化（带锁，避免与引擎线程竞争）。"""
        with self._lock:
            return dict(self.done), dict(self.failed)

    def restore_state(self, done, failed):
        """宿主启动时从持久化恢复成功/失败标记（幂等基础）。"""
        with self._lock:
            if isinstance(done, dict):
                for k, v in done.items():
                    if isinstance(v, dict):
                        self.done[str(k)] = v
            if isinstance(failed, dict):
                for k, v in failed.items():
                    if isinstance(v, dict):
                        self.failed[str(k)] = v

    def retry_failed(self):
        """把失败清单重新入队（先清掉失败标记，避免重复入队被挡）。"""
        with self._lock:
            items = [(sn, d.get('name', '')) for sn, d in list(self.failed.items())]
            for sn, _ in items:
                self.failed.pop(sn, None)
                self.done.pop(sn, None)
                self._fp_cache.pop(sn, None)
        if not items:
            self._emit_log('没有可重试的失败设备')
            return
        self._emit_log('重试失败设备 {} 台…'.format(len(items)))
        for sn, name in items:
            if name:
                self._enqueue(sn, name)
        self._emit_counts()

    def reset_done(self):
        """清空「已成功」标记：配置重新下发后将重新回采。"""
        with self._lock:
            n = len(self.done)
            self.done.clear()
            self._fp_cache.clear()
        self._emit_log('已重置已成功标记 {} 台（配置重新下发后将重新回采）'.format(n))
        self._emit_counts()

    def purge_sns(self, sn_norms):
        """设备删除/清空已下发标记时联动清理引擎状态；None 表示全清。"""
        if sn_norms is None:
            with self._lock:
                n = (len(self.done) + len(self.failed) +
                     len(self._in_probe) + len(self._pending))
                self.done.clear()
                self.failed.clear()
                self._in_probe.clear()
                self._pending.clear()
                self._fp_cache.clear()
            if n:
                self._emit_counts()
            return n
        targets = set(_norm_sn(s) for s in sn_norms if _norm_sn(s))
        if not targets:
            return 0
        n = 0
        with self._lock:
            for key in list(self.done):
                if key in targets:
                    self.done.pop(key, None)
                    self._fp_cache.pop(key, None)
                    n += 1
            for key in list(self.failed):
                if key in targets:
                    self.failed.pop(key, None)
                    n += 1
            for key in list(self._in_probe):
                if key in targets:
                    self._in_probe.pop(key, None)
                    n += 1
            for key in list(self._pending):
                if key in targets:
                    self._pending.pop(key, None)
                    n += 1
        if n:
            self._emit_counts()
        return n

    # ---------------------------------------------------------------- 事件入口
    def notify_config_downloaded(self, filename):
        """TFTP 配置下载完成事件（宿主在传输完成后调用，任意线程安全）。"""
        if not self._running:
            self._emit_log('[信号] {} 下载完成，但自动回采未启动（该次不入队）'.format(filename or '?'))
            return
        try:
            fn_base = os.path.basename(str(filename or ''))
            if fn_base.lower().startswith('end_'):
                fn_base = fn_base[4:]
            name_part, ext = os.path.splitext(fn_base)
            if ext.lower() != '.cfg':
                self._emit_log('[信号] {} 下载完成（非 .cfg，不入回采队列）'.format(fn_base))
                return
            sn_norm = _norm_sn(name_part)
            if not sn_norm:
                self._emit_log('[信号] {} 下载完成（文件名解析不出 SN，不入回采队列）'.format(fn_base))
                return
        except Exception:
            return
        dev = self._find_device_by_sn(sn_norm)
        if dev is None:
            # v9.9c：非登记设备也留痕，方便发现「文件名与设备表 SN 对不上」的问题
            self._emit_log('[信号] {}（SN={}）下载完成，设备表中未找到该 SN，忽略'.format(fn_base, sn_norm))
            return
        name = dev['name']
        fp = self._config_fingerprint(dev['dev'])
        with self._lock:
            if sn_norm in self._in_probe or sn_norm in self._pending:
                return
            if sn_norm in self.done:
                old_fp = self._fp_cache.get(sn_norm)
                if old_fp is not None and fp is not None and old_fp == fp:
                    self._emit_log('[跳过] {} 已回采成功且配置未更新'.format(name))
                    return
            self._fp_cache[sn_norm] = fp
        self._enqueue(sn_norm, name)

    def _enqueue(self, sn_norm, name):
        """入队：检查 IP -> 启动探测线程（固定间隔重试）。"""
        if not self._running:
            return
        with self._lock:
            if sn_norm in self._in_probe or sn_norm in self._pending:
                return
            ip = (self.app.recall_ips.get(name, '') or '').strip()
            if not ip:
                self.failed[sn_norm] = {
                    'name': name,
                    'reason': '未配置管理IP（自动回采跳过）',
                    'ts': time.strftime('%H:%M:%S')}
                self._emit_log('[失败] {}：未配置管理IP（回采页填好后点「重试失败」）'.format(name))
                self._emit_counts()
                return
            self._in_probe[sn_norm] = name
            t = threading.Thread(target=self._probe_loop, args=(sn_norm, name, ip),
                                 name='probe-{}'.format(sn_norm), daemon=True)
            self._probe_threads[sn_norm] = t
        self._emit_log('[入队] {}（SN={}）配置已下发，等待 SSH 就绪（探测目标 {}:{}）'.format(
            name, sn_norm, ip, self._port))
        self._emit_counts()
        t.start()

    # ---------------------------------------------------------------- 就绪探测
    def _probe_loop(self, sn_norm, name, ip):
        start = time.time()
        deadline = start + self._probe_total_timeout
        try:
            # v9.7：30s 预热。配置刚下发完，设备可能尚未重启，旧 SSH session 用旧
            # 凭据但 cfg 已切换——banner 探测会通过但认证失败。先 wait 一个固定缓冲期。
            warmup = max(0, self.PROBE_WARMUP_SEC)
            if warmup > 0:
                remain_warmup = deadline - time.time()
                if remain_warmup > 0:
                    if self._stop_event.wait(min(warmup, remain_warmup)):
                        return  # 收到停止信号
                    if not self._running:
                        return
            self._emit_log('[探测] {}（{}:{}）开始探测 SSH（预热 {}s，重试间隔 {}s，总超时 {}s）'.format(
                name, ip, self._port, int(warmup),
                '/'.join(str(x) for x in self.PROBE_INTERVALS), self._probe_total_timeout))
            idx = 0
            while time.time() < deadline:
                if self._stop_event.is_set() or not self._running:
                    return
                try:
                    ok, reason = self._probe_once(ip, self._port)
                except Exception as e:
                    # v9.9c：探测异常不再无声死线程，留痕后按重试间隔继续
                    self._emit_log('[探测] {} 第 {} 次探测异常: {}'.format(name, idx + 1, str(e)[:80]))
                    ok = False
                    reason = '探测异常'
                if ok:
                    self._on_ready(sn_norm, name)
                    return
                interval = self.PROBE_INTERVALS[min(idx, len(self.PROBE_INTERVALS) - 1)]
                # v9.9d：失败日志带上卡在哪一层（TCP 不通 / SSH 握手失败:<原因>）
                self._emit_log('[探测] {}（{}:{}）第 {} 次未就绪（{}），{}s 后重试'.format(
                    name, ip, self._port, idx + 1, reason or '未知原因', interval))
                idx += 1
                remain = deadline - time.time()
                if remain <= 0:
                    break
                self._stop_event.wait(min(interval, remain))
            if self._stop_event.is_set() or not self._running:
                return
            self._mark_failed(sn_norm, name,
                              'SSH {}s 内未就绪（设备未重启/SSH 未开启）'.format(self._probe_total_timeout))
        finally:
            with self._lock:
                self._in_probe.pop(sn_norm, None)
                self._probe_threads.pop(sn_norm, None)
            self._emit_counts()

    def _probe_once(self, ip, port):
        """L2 就绪探测：TCP 连接 + paramiko SSH 握手（含 banner 校验）。

        v9.9d 修复关键 bug：旧实现先手动 sock.recv(256) 读 banner 判 SSH- 前缀，
        再把**同一个 socket** 交给 paramiko.Transport 做握手——banner 字节已被
        recv 从内核缓冲区吃掉，Transport.start_client 再读 banner 时永远读不到
        → 等满超时 → 每次探测必失败（设备就绪也白搭，v9.7 以来从未成功过）。
        现改为不做手动 recv，由 paramiko 自己读并校验 banner（非 SSH 服务
        start_client 直接报错），拿 remote_version 判就绪；不验认证（认证留给
        _recall_one）。

        返回 (ok, reason)：ok=True 时 reason 为空；失败时 reason 说明卡在哪层
        （TCP 不通 / SSH 握手失败:<异常>），供探测日志分层定位。
        """
        try:
            sock = socket.create_connection((ip, int(port)), timeout=self.PROBE_CONNECT_TIMEOUT)
        except Exception as e:
            return False, 'TCP 不通:{}'.format(type(e).__name__)
        try:
            transport = None
            try:
                transport = paramiko.Transport(sock)
                transport.start_client(timeout=self.PROBE_CONNECT_TIMEOUT)
                # 拿到 remote_version（banner+版本协商完成）即视为协议层可用
                if bool(transport.remote_version):
                    return True, ''
                return False, 'SSH 握手未完成版本协商'
            except Exception as e:
                return False, 'SSH 握手失败:{}'.format(str(e)[:60])
            finally:
                if transport is not None:
                    try:
                        transport.close()
                    except Exception:
                        pass
        finally:
            try:
                sock.close()
            except Exception:
                pass

    def _on_ready(self, sn_norm, name):
        """探测成功 -> 提交回采任务（ThreadPoolExecutor 内部排队，天然限并发 N）。"""
        with self._lock:
            if self._stop_event.is_set() or not self._running or self._executor is None:
                return
            self._pending[sn_norm] = name
        self._emit_log('[就绪] {} SSH 已就绪，开始回采…'.format(name))
        self._emit_counts()
        try:
            self._executor.submit(self._recall_one, sn_norm, name)
        except Exception as e:
            with self._lock:
                self._pending.pop(sn_norm, None)
            self._mark_failed(sn_norm, name, '提交回采任务失败: {}'.format(e))

    # ---------------------------------------------------------------- 回采
    def _recall_one(self, sn_norm, name):
        """单台 SSH 回采 + 比对 + 存档（运行在工作池线程）。"""
        try:
            if ztp_recall is None:
                self._mark_failed(sn_norm, name, '回采模块未加载（ztp_recall.py 缺失）')
                return
            dev = self.app.devices.get(name, {}) or {}
            ip = (self.app.recall_ips.get(name, '') or '').strip()
            if not ip:
                self._mark_failed(sn_norm, name, '未配置管理IP')
                return
            user, pwd, cred_src = self._creds_for(name, sn_norm)
            per_cmd, raw, err, truncated = ztp_recall.ssh_recall_commands(
                ip, user, pwd, self._cmds, port=self._port,
                connect_timeout=self.SSH_CONNECT_TIMEOUT,
                read_timeout=self.SSH_READ_IDLE,
                total_timeout=self.SSH_TOTAL_FUSE)
            if err:
                self._mark_failed(sn_norm, name, err)
                return
            config_text = ztp_recall.find_config_block(per_cmd)
            cmp = None
            cfg_note = '未找到下发配置'
            try:
                cfg_path = self.app._recall_resolve_config(dev)
                if cfg_path:
                    cfg_note = os.path.basename(cfg_path)
                    issued_text = ztp_recall.load_issued_config(cfg_path)
                    if issued_text:
                        expected = ztp_recall.extract_sysname(issued_text)
                        cmp = ztp_recall.compare_configs(issued_text, config_text,
                                                         expected_sysname=expected)
            except Exception as e:
                self._emit_log('[警告] {} 比对失败: {}'.format(name, e))
            archive = ''
            try:
                archive = self.app._recall_save_outputs(name, dev, per_cmd, config_text)
            except Exception:
                pass
            with self._lock:
                self.done[sn_norm] = {'name': name, 'ts': time.strftime('%H:%M:%S')}
                self.failed.pop(sn_norm, None)
            leak_n = 0
            if cmp:
                leak_n = len(cmp.get('missing', []) or [])
            detail = '完成'
            if truncated:
                detail = '完成(可能不完整)'
            elif cmp and cmp.get('identity_ok') is False:
                detail = '身份不符(比对不可信)'
            elif leak_n:
                # v9.7：UI 引导到「查看漏刷详情」弹窗（弹窗里展示 missing 列表）
                detail = '完成(漏刷{}条·查看详情)'.format(leak_n)
            self._emit_device_result(name, sn_norm, True, detail, archive)
            self._emit_log('[完成] {}：{}（凭据源={} 存档 {}）'.format(
                name, detail, cred_src, archive or '无'))
        except Exception as e:
            self._mark_failed(sn_norm, name, '回采异常: {}'.format(e))
        finally:
            with self._lock:
                self._pending.pop(sn_norm, None)
            self._emit_counts()

    def _creds_from_cfg(self, name, sn_norm):
        """从下发 end_<SN>.cfg 里正则取账号密码；按 mtime+size 缓存。

        返回 (user, pwd, cfg_path) 或 (None, None, cfg_path)——cfg_path 用于日志。
        """
        if not self._cred_extract_enabled:
            return None, None, None
        try:
            dev = self.app.devices.get(name, {}) or {}
            cfg_path = self.app._recall_resolve_config(dev)
        except Exception:
            cfg_path = None
        if not cfg_path or not os.path.isfile(cfg_path):
            return None, None, cfg_path
        try:
            st = os.stat(cfg_path)
            size, mtime = st.st_size, int(st.st_mtime)
        except Exception:
            return None, None, cfg_path
        cached = self._cfg_cred_cache.get(sn_norm)
        if cached and cached[2] == size and cached[3] == mtime and cached[4] == cfg_path:
            return cached[0], cached[1], cfg_path
        if ztp_recall is None:
            return None, None, cfg_path
        try:
            user, pwd = ztp_recall.extract_ssh_creds_from_cfg(cfg_path)
        except Exception:
            user, pwd = (None, None)
        if user and pwd:
            self._cfg_cred_cache[sn_norm] = (user, pwd, size, mtime, cfg_path)
            return user, pwd, cfg_path
        return None, None, cfg_path

    def _creds_for(self, name, sn_norm=None):
        """设备凭据三级优先级：下发配置（自动提取）> 设备级 recall_creds > 全局凭据。

        返回 (user, pwd, src_label)；src_label 取值：'下发配置' / '设备级' / '全局'。
        """
        if sn_norm is None:
            sn_norm = name
        user, pwd = self._user, self._pwd
        src = '全局'
        # 1) 下发配置提取（默认开启；缓存命中秒回）
        try:
            if self._cred_extract_enabled:
                cu, cp, cpath = self._creds_from_cfg(name, sn_norm)
                if cu and cp:
                    return cu, cp, '下发配置'
        except Exception:
            pass
        # 2) 设备级手动覆盖
        try:
            creds = self.app.recall_creds.get(name)
            if isinstance(creds, dict):
                if creds.get('user'):
                    user = creds['user']; src = '设备级'
                if creds.get('pwd'):
                    pwd = creds['pwd']
        except Exception:
            pass
        return user, pwd, src

    def _mark_failed(self, sn_norm, name, reason):
        with self._lock:
            self.failed[sn_norm] = {
                'name': name, 'reason': reason, 'ts': time.strftime('%H:%M:%S')}
            self.done.pop(sn_norm, None)
            self._pending.pop(sn_norm, None)
        self._emit_log('[失败] {}：{}'.format(name, reason))
        self._emit_counts()

    # ---------------------------------------------------------------- 工具
    def _find_device_by_sn(self, sn_norm):
        """按归一化 SN 在设备表里找设备（SN 字段匹配；找不到返回 None）。"""
        devices = getattr(self.app, 'devices', None) or {}
        for name, dev in devices.items():
            if isinstance(dev, dict) and _norm_sn(dev.get('sn', '')) == sn_norm:
                return {'name': name, 'dev': dev}
        return None

    def _config_fingerprint(self, dev):
        """下发配置指纹 (mtime, size)；用于判断「配置是否更新」以决定是否重采。"""
        try:
            path = self.app._recall_resolve_config(dev)
            if not path or not os.path.isfile(path):
                return None
            st = os.stat(path)
            return (round(st.st_mtime, 1), st.st_size)
        except Exception:
            return None

    # ---------------------------------------------------------------- 宿主回调
    def _emit_log(self, msg):
        try:
            fn = getattr(self.app, '_auto_recall_log', None)
            if fn:
                fn('[{}] {}'.format(time.strftime('%H:%M:%S'), msg))
        except Exception:
            pass

    def _emit_counts(self):
        try:
            fn = getattr(self.app, '_auto_recall_refresh_counts', None)
            if fn:
                fn()
        except Exception:
            pass

    def _emit_device_result(self, name, sn_norm, ok, detail, archive):
        try:
            fn = getattr(self.app, '_auto_recall_on_device_result', None)
            if fn:
                fn(name, sn_norm, ok, detail, archive)
        except Exception:
            pass


if __name__ == '__main__':
    # 离线自检：用模拟宿主验证 入队/幂等/失败清单/重试/重置/purge 主链路（不连真实设备）
    import json

    class FakeApp:
        """最小模拟宿主：只实现引擎依赖的接口。"""
        def __init__(self):
            self.devices = {
                'SW-A': {'sn': 'S210235A1', 'config_file': 'S210235A1.cfg'},
                'SW-B': {'sn': 'S210235B2', 'config_file': 'S210235B2.cfg'},
            }
            self.recall_ips = {'SW-A': '192.168.253.10', 'SW-B': ''}
            self.recall_creds = {}
            self.logs = []

        def _recall_resolve_config(self, dev):
            import tempfile
            base = os.path.join(tempfile.gettempdir(), 'auto_recall_selftest')
            os.makedirs(base, exist_ok=True)
            p = os.path.join(base, dev.get('config_file', 'x.cfg'))
            if not os.path.isfile(p):
                with open(p, 'w', encoding='utf-8') as f:
                    f.write('sysname {}\n'.format(dev.get('sn', 'x')))
            return p

        def _recall_save_outputs(self, name, dev, per_cmd, config_text):
            return 'fake_archive.txt'

        def _auto_recall_log(self, msg):
            self.logs.append(msg)

        def _auto_recall_refresh_counts(self):
            pass

        def _auto_recall_on_device_result(self, name, sn_norm, ok, detail, archive):
            pass

    # 场景1：入队 + 缺IP失败
    app = FakeApp()
    eng = AutoRecallEngine(app)
    eng.start(concurrency=4, probe_total_timeout=60)
    eng.notify_config_downloaded('configuration/S210235B2.cfg')   # SW-B 未配 IP
    assert 'S210235B2' in eng.failed, '缺IP应进失败清单'
    assert eng.failed['S210235B2']['reason'].startswith('未配置管理IP'), eng.failed
    print('场景1 OK: 缺IP设备直接进失败清单')

    # 场景2：非登记设备忽略
    eng.notify_config_downloaded('configuration/UNKNOWN123.cfg')
    assert 'UNKNOWN123' not in eng.failed and 'UNKNOWN123' not in eng._in_probe
    print('场景2 OK: 非登记设备忽略')

    # 场景3：登记设备入队（探测线程跑起来，马上 stop 避免真探测）
    eng.notify_config_downloaded('configuration/S210235A1.cfg')
    assert 'S210235A1' in eng._in_probe, '应进入探测中'
    print('场景3 OK: 登记设备入队探测')

    # 场景4：stop 后不再入队
    eng.stop()
    eng.notify_config_downloaded('configuration/S210235A1.cfg')
    assert 'S210235A1' in eng._in_probe or 'S210235A1' in eng.done  # 已在流程中
    print('场景4 OK: stop 后状态保留')

    # 场景5：幂等 —— 同 SN 重复事件不重复入队
    eng2 = AutoRecallEngine(app)
    eng2.start(concurrency=4, probe_total_timeout=60)
    eng2.done['S210235A1'] = {'name': 'SW-A', 'ts': 'x'}
    eng2._fp_cache['S210235A1'] = eng2._config_fingerprint(app.devices['SW-A'])
    eng2.notify_config_downloaded('configuration/S210235A1.cfg')   # 配置未更新
    assert 'S210235A1' not in eng2._in_probe, '已成功且配置未更新应跳过'
    assert any('跳过' in x for x in app.logs), app.logs
    print('场景5 OK: 已成功且配置未更新则跳过')

    # 场景6：retry_failed 重新入队（前提：管理IP已填好；缺IP重试会再次失败，属合理行为）
    eng2.failed['S210235B2'] = {'name': 'SW-B', 'reason': '测试', 'ts': 'x'}
    app.recall_ips['SW-B'] = '192.168.253.11'   # 补上 IP 再重试
    eng2.retry_failed()
    assert 'S210235B2' not in eng2.failed, '重试后失败标记应清掉'
    assert 'S210235B2' in eng2._in_probe, '重试应重新探测'
    print('场景6 OK: retry_failed 重新入队')

    # 场景7：reset_done 清空成功标记
    eng2.reset_done()
    assert not eng2.done, 'reset_done 应清空'
    print('场景7 OK: reset_done 清空成功标记')

    # 场景8：purge_sns 单设备清理（先收尾探测线程，避免 in_probe 干扰计数）
    eng2.stop()
    eng2._in_probe.clear()
    eng2.done['S210235A1'] = {'name': 'SW-A', 'ts': 'x'}
    eng2.failed['S210235B2'] = {'name': 'SW-B', 'reason': 'x', 'ts': 'x'}
    n = eng2.purge_sns(['S210235A1'])
    assert n == 1 and 'S210235A1' not in eng2.done
    n = eng2.purge_sns(None)
    assert n == 1 and not eng2.failed
    print('场景8 OK: purge_sns 单设备/全量清理')

    # 场景9：探测退避序列与总超时 —— 用不可路由地址(192.0.2.1)验证永不就绪 -> 超时失败
    app3 = FakeApp()
    app3.recall_ips['SW-B'] = '192.0.2.1'   # TEST-NET 保留地址，TCP 必超时
    eng3 = AutoRecallEngine(app3)
    eng3.PROBE_INTERVALS = (1, 2, 3)        # 缩短退避便于自检
    eng3.start(concurrency=2, probe_total_timeout=8)
    eng3._probe_total_timeout = 8   # 自检直接覆盖（start 的 max(30,..) 为产品保护下限）
    eng3.notify_config_downloaded('configuration/S210235B2.cfg')
    eng3._stop_event.wait(16)               # 覆盖 connect 5s 超时 + 退避 + 总超时
    assert 'S210235B2' in eng3.failed, '探测超时应进失败清单: {}'.format(eng3.failed)
    assert '未就绪' in eng3.failed['S210235B2']['reason'], eng3.failed
    print('场景9 OK: 探测总超时后进失败清单')
    eng3.stop()

    print('\n全部自检通过 (auto_recall.py)')
