# -*- coding: utf-8 -*-
"""FastAPI 应用装配：API 路由 + WebSocket + 前端静态托管（SPA fallback）。

对外只监听 127.0.0.1（由 server.py 绑定），不存在局域网访问面。
"""

import asyncio
import os
import sys
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from . import VERSION
from .api import connections, dashboard, devices, dhcp, files, models, monitor, netconf, preflight, recall, script, services, system, tftp
from .state import AppState
from .update_manager import UpdateManager
from .ws import WSManager

# 前端产物：源码在 v2/frontend/dist；onedir 打包时进 _MEIPASS/frontend/dist
from . import BUNDLE_ROOT

_V2_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST_DIR = os.path.normpath(os.path.join(
    BUNDLE_ROOT if getattr(sys, 'frozen', False) else _V2_DIR, 'frontend', 'dist'))

_PLACEHOLDER = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>ZTP Tool v2 - 后端已就绪</title>
<style>
body{background:#0f1115;color:#e6e8ef;font:14px/1.6 system-ui,"Segoe UI",sans-serif;margin:0;padding:48px}
.card{max-width:780px;margin:0 auto;background:#171a21;border:1px solid #262b36;border-radius:14px;padding:28px 32px}
h1{font-size:20px;margin:0 0 10px}
.muted{color:#8b93a7}
code{background:#0f1115;padding:2px 6px;border-radius:6px}
pre{background:#0f1115;border:1px solid #262b36;border-radius:10px;padding:14px;overflow:auto;font-size:12px}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#3ddc84;margin-right:8px}
</style></head><body><div class="card">
<h1><span class="dot"></span>ZTP Tool v2 后端已就绪 <span class="muted">__VERSION__</span></h1>
<p class="muted">前端尚未构建：<code>cd v2/frontend</code> 后执行 <code>npm install</code> 与 <code>npm run build</code>，刷新本页即可。</p>
<p class="muted">接口：<code>/api/overview</code> · <code>/api/preflight</code> · <code>/api/services</code> · <code>/api/devices</code> · WS <code>/ws</code></p>
<pre id="out">加载中…</pre>
<script>
fetch('/api/overview').then(function(r){return r.json()}).then(function(d){
  document.getElementById('out').textContent = JSON.stringify(d, null, 2);
}).catch(function(e){ document.getElementById('out').textContent = '后端未响应: ' + e; });
</script>
</div></body></html>
"""


def create_app(state=None):
    """构造 FastAPI 应用。测试可传自定义 AppState（指向临时目录）。"""
    st = state if state is not None else AppState()
    manager = WSManager()

    @asynccontextmanager
    async def lifespan(_app):
        manager.start(asyncio.get_running_loop())
        try:
            yield
        finally:
            manager.stop()

    app = FastAPI(title='ZTP Tool v2', version=VERSION, lifespan=lifespan)
    app.state.ztp = st
    app.state.ws = manager
    app.state.updates = UpdateManager(VERSION)

    # 仅本机来源放行（Vite dev server 在 5173，打包后同源）
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r'http://(localhost|127\.0\.0\.1)(:\d+)?',
        allow_methods=['*'],
        allow_headers=['*'],
    )

    for mod in (system, dashboard, preflight, services, devices, models, tftp, dhcp, monitor, script, netconf,
                connections, recall, files):
        app.include_router(mod.router)

    @app.get('/api/health')
    def health():
        return {'ok': True, 'version': VERSION, 'ts': time.time()}

    @app.websocket('/ws')
    async def ws_endpoint(ws: WebSocket, topics: str = ''):
        subs = [t.strip() for t in (topics or '').split(',') if t.strip()] or None
        await manager.handle(ws, subs)

    @app.get('/{path:path}', include_in_schema=False)
    async def spa(path: str):
        if path == 'api' or path.startswith('api/'):
            return JSONResponse({'ok': False, 'message': '接口不存在：/%s' % path}, status_code=404)
        index = os.path.join(DIST_DIR, 'index.html')
        if path:
            candidate = os.path.normpath(os.path.join(DIST_DIR, path))
            if candidate.startswith(DIST_DIR + os.sep) and os.path.isfile(candidate):
                return FileResponse(candidate)
        if os.path.isfile(index):
            return FileResponse(index)
        return HTMLResponse(_PLACEHOLDER.replace('__VERSION__', VERSION))

    return app
