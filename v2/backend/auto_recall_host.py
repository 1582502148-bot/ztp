# -*- coding: utf-8 -*-
"""自动回采宿主适配（v2）：让 v1 的 AutoRecallEngine 原样跑在 FastAPI 后端。

引擎对宿主的依赖只有一小组接口（见 auto_recall.py 的 FakeApp 自测）：
  · 数据属性 devices / recall_ips / recall_creds
  · _recall_resolve_config(dev) / _recall_save_outputs(...)
  · 可选回调 _auto_recall_log / _auto_recall_refresh_counts / _auto_recall_on_device_result

本适配层把这些委托给 AppState / recall_config.json，回调接 bus；
并订阅 bus 的 tftp.config_downloaded，把开局事件转发给引擎——
v1 里由 TFTP 回调 GUI 做的事，v2 改成事件驱动，引擎本身一行不改。
"""

import os
import threading

from bus import bus
from auto_recall import AutoRecallEngine
import ztp_recall


class AutoRecallHost(object):
    def __init__(self, state):
        self.state = state
        self.engine = AutoRecallEngine(self)
        self._token = None
        self._lock = threading.RLock()

    # ---------------------------------------------------------- 引擎数据接口
    @property
    def devices(self):
        return self.state.devices

    @property
    def recall_ips(self):
        return self.state.recall.load().get('ips') or {}

    @property
    def recall_creds(self):
        return self.state.recall.load().get('creds') or {}

    def _recall_resolve_config(self, dev):
        return self.state.recall._issued_path(dev)

    def _recall_save_outputs(self, name, dev, per_cmd, config_text):
        """存档到 recall_outputs/（与手动回采同目录，Diff 接口直接可用）。"""
        out_dir = self.state.recall.out_dir
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, '%s.txt' % name)
        body = config_text or ''
        if not body and per_cmd:
            body = '\n'.join(per_cmd) if isinstance(per_cmd, (list, tuple)) else str(per_cmd)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(body)
        return path

    # ---------------------------------------------------------- 引擎回调 → bus
    def _auto_recall_log(self, msg):
        bus.log('INFO', '[自动回采] %s' % msg, source='AUTORECALL')

    def _auto_recall_refresh_counts(self):
        bus.emit('autorecall.counts', self.engine.counts(), source='AUTORECALL')

    def _auto_recall_on_device_result(self, name, sn_norm, ok, detail, archive):
        # 顺手把比对结果落到 recall.results，前端「配置回采」页的比对标签同步可见
        result = None
        try:
            dev = self.state.devices.get(name, {}) or {}
            cfg_path = self._recall_resolve_config(dev)
            if cfg_path and os.path.isfile(cfg_path):
                issued = ztp_recall.load_issued_config(cfg_path)
                running = ztp_recall.load_issued_config(archive) if archive and os.path.isfile(archive) else ''
                if issued and running:
                    result = ztp_recall.compare_configs(issued, running, expected_sysname=name)
        except Exception:
            result = None
        self.state.recall.results[name] = {
            'state': '完成' if ok else '失败', 'result': result,
            'error': '' if ok else detail, 'auto': True,
        }
        bus.emit('recall.progress', {'device': name, 'state': '完成' if ok else '失败',
                                     'result': result, 'error': '' if ok else detail, 'auto': True},
                 source='AUTORECALL')

    # ---------------------------------------------------------- 控制
    def start(self, **kw):
        with self._lock:
            if self._token is None:
                self._token = bus.subscribe('tftp.config_downloaded', self._on_download)
            self.engine.start(**kw)
        return {'ok': True, 'message': '自动回采已启动（跟随 TFTP 开局事件）'}

    def stop(self):
        with self._lock:
            if self._token is not None:
                bus.unsubscribe(self._token)
                self._token = None
            self.engine.stop()
        return {'ok': True, 'message': '自动回采已停止'}

    def _on_download(self, ev):
        """TFTP 配置被设备拉走 → 交给引擎（幂等，引擎内部按 SN 去重）。"""
        filename = (ev.get('payload') or {}).get('filename') or ''
        if filename:
            self.engine.notify_config_downloaded(filename)

    def status(self):
        done, failed = self.engine.state_snapshot()
        return {'running': self.engine.is_running(), 'counts': self.engine.counts(),
                'done': done, 'failed': failed}
