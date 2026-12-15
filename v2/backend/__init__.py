# -*- coding: utf-8 -*-
"""ZTP Tool v2 后端包。

约束
----
  · 业务实现全部复用仓库根目录的五个无 GUI 模块（bus / tftp_service / dhcp_service /
    device_assets / deploy_preflight / model_store / xlsx_io），本包只做装配与 HTTP/WS 适配；
  · 只绑定 127.0.0.1，端口由 desktop.py 随机分配（避免与 v1 或其他实例抢端口）；
  · 不 import tkinter，任何界面交互都由前端发起。
"""

import os
import sys

VERSION = '2.0.0-alpha.1'

if getattr(sys, 'frozen', False):
    # 打包（onedir）：数据目录 = exe 同目录（可写，ztp_config.json / configuration / logs …）；
    # 资源与业务模块 = _MEIPASS（只读，PyInstaller 收集，含 frontend/dist）。
    APP_ROOT = os.path.dirname(os.path.abspath(sys.executable))
    BUNDLE_ROOT = getattr(sys, '_MEIPASS', APP_ROOT)
else:
    # 源码：仓库根目录（v2/backend -> v2 -> 仓库根），业务模块与配置都在这里。
    APP_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    BUNDLE_ROOT = APP_ROOT

for _p in (APP_ROOT, BUNDLE_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

__all__ = ['VERSION', 'APP_ROOT', 'BUNDLE_ROOT']
