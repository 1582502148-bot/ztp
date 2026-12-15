# -*- coding: utf-8 -*-
"""后端 HTTP 服务（进程内线程）：只绑 127.0.0.1 + 随机端口。

desktop.py 与调试脚本共用：start() 返回 ServerHandle，stop() 可干净退出。
随机端口（port=0）由系统分配，避免与 v1 或第二个实例抢 80/8000。
"""

import threading
import time

import uvicorn

from .app import create_app


class ServerHandle(object):
    def __init__(self, server, thread, port):
        self.server = server
        self.thread = thread
        self.port = port
        self.base_url = 'http://127.0.0.1:%d' % port
        self.ws_url = 'ws://127.0.0.1:%d/ws' % port

    def stop(self, timeout=5.0):
        self.server.should_exit = True
        self.thread.join(timeout)
        return not self.thread.is_alive()


def start(host='127.0.0.1', port=0, state=None, timeout=10.0):
    """启动后端并等待就绪；失败抛 RuntimeError（调用方负责提示用户）。"""
    app = create_app(state)
    config = uvicorn.Config(app, host=host, port=port, log_level='warning',
                            access_log=False, log_config=None)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name='ztp-v2-http', daemon=True)
    thread.start()
    deadline = time.time() + timeout
    while time.time() < deadline:
        if server.started:
            break
        if not thread.is_alive():
            break
        time.sleep(0.02)
    if not server.started:
        raise RuntimeError('后端启动失败：uvicorn 未就绪（请检查依赖与端口占用）')
    actual = server.servers[0].sockets[0].getsockname()[1]
    return ServerHandle(server, thread, actual)
