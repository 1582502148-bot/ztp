# -*- mode: python ; coding: utf-8 -*-
# ZTP Tool v2 打包配置（PyInstaller 6.x，onedir 目录形态）
#
# 与 v1（onefile 单 exe）的关键差异
# ----------------------------------
#   · onedir：启动不必每次解压到临时目录，秒开；更新走「整目录替换」而非单 exe 替换。
#   · 数据目录 = exe 同目录（ztp_config.json / configuration / version / logs / recall_*），
#     由 backend/__init__.py 的 APP_ROOT 在 frozen 下指向 sys.executable 所在目录；
#     所以 ztp_config.json 绝不能作为 datas 打进包（会被只读 _MEIPASS 抢走）。
#   · frontend/dist 作为资源打进 _MEIPASS/frontend/dist，由后端做静态托管。
#   · 不收集 tkinter（v2 用 pywebview，不再需要 v1 的 Tk 界面）。
#
# 用法（在仓库根目录执行）：
#     pyinstaller v2/build.spec --clean --noconfirm
# 产物：dist/ZTP_Tool/ZTP_Tool.exe（整个目录一起分发）

import os

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = os.path.dirname(os.path.abspath(SPECPATH))  # SPECPATH = v2/ 目录，其父即仓库根

block_cipher = None

excluded_modules = [
    'tkinter', '_tkinter',
    'numpy', 'pandas', 'scipy', 'matplotlib', 'PIL', 'Pillow',
    'pytest', 'unittest', 'coverage', 'mypy', 'IPython', 'jupyter', 'notebook',
    'PyQt5', 'PyQt6', 'PySide2', 'PySide6', 'wx', 'kivy',
    'docx', 'openpyxl', 'xlrd', 'xlwt', 'pdfplumber', 'PyPDF2',
    'lxml', 'bs4',
]

hidden = [
    # v2 后端包与 API 子模块
    'backend', 'backend.app', 'backend.state', 'backend.server', 'backend.ws', 'backend.nets',
    'backend.dhcp_tracker', 'backend.netconf_manager', 'backend.recall_manager', 'backend.update_manager',
    'backend.api', 'backend.api.system', 'backend.api.dashboard', 'backend.api.preflight',
    'backend.api.services', 'backend.api.devices', 'backend.api.models', 'backend.api.tftp',
    'backend.api.dhcp', 'backend.api.monitor', 'backend.api.script', 'backend.api.netconf',
    'backend.api.connections', 'backend.api.recall',
    # 仓库根业务模块（v1/v2 共用）
    'bus', 'tftp_service', 'dhcp_service', 'device_assets', 'deploy_preflight',
    'xlsx_io', 'model_store', 'ztp_script_integration', 'netconf_client', 'ztp_recall',
    'auto_recall', 'updater',
    # FastAPI / ASGI 链路（uvicorn 动态 import，必须显式收集）
    'fastapi', 'starlette', 'starlette.concurrency', 'pydantic', 'pydantic_core',
    'anyio', 'anyio._backends._asyncio', 'sniffio', 'h11', 'httptools',
    'uvicorn', 'uvicorn.loops.auto', 'uvicorn.loops.asyncio',
    'uvicorn.protocols.http.h11_impl', 'uvicorn.protocols.http.httptools_impl',
    'uvicorn.protocols.websockets.websockets_impl', 'uvicorn.protocols.websockets.wsproto_impl',
    'uvicorn.lifespan.on', 'uvicorn.lifespan.off', 'uvicorn.logging',
    'websockets', 'websockets.legacy', 'websockets.legacy.server',
    # pywebview（Windows：WebView2 + winforms）
    'webview', 'webview.platforms.winforms', 'webview.platforms.edgechromium',
    'webview.platforms.mshtml', 'webview.js', 'webview.util',
    # clr 是 pythonnet 的加载入口；hiddenimports 里有它才会触发 hook-clr / hook-clr_loader
    'clr', 'pythonnet', 'clr_loader',
    # paramiko（NETCONF / SSH 回采）
    'paramiko', 'paramiko.transport', 'paramiko.channel', 'paramiko.client',
    'paramiko.ssh_exception', 'paramiko._winapi', 'paramiko.win_pageant', 'paramiko.win_openssh',
    'bcrypt', 'nacl', 'nacl.bindings', 'cryptography',
    'cryptography.hazmat', 'cryptography.hazmat.bindings', 'cryptography.hazmat.bindings._rust',
    'cryptography.hazmat.primitives.serialization', '_cffi_backend',
    # 网卡枚举
    'psutil',
    # stdlib：frozen 下 socket/ssl 链路隐式需要
    'encodings.idna', 'encodings.punycode', 'encodings.utf_8', 'encodings.ascii',
]

# ---------------------------------------------------------------- 窗口内核原生文件
# pywebview 的 Windows 后端跑在 pythonnet / clr_loader 上，缺了这些原生文件就会在
# webview.start 抛「Failed to resolve Python.Runtime.Loader.Initialize from …」，用户
# 只能看到一句浏览器兜底提示，很难定位：
#   pythonnet/runtime/Python.Runtime.dll        .NET 侧运行库（pythonnet.load 按包目录找）
#   clr_loader/ffi/dlls/{amd64,x86}/ClrLoader.dll  netfx 的 AppDomain 垫片
#   webview/lib/*.dll                            WebView2 互操作 + WebView2Loader
# hooks-contrib 的 hook-clr / hook-clr_loader 与 pywebview 自带钩子一般能收集到，
# 但前者依赖 import 图里出现 clr，这里显式再收一遍兜底。重复条目由 PyInstaller 的
# normalize_toc 按 BINARY 优先去重，不会冲突。
gui_datas = collect_data_files('pythonnet')
gui_datas += collect_data_files('webview', subdir='lib')
gui_binaries = collect_dynamic_libs('clr_loader')
gui_binaries += collect_dynamic_libs('webview')

a = Analysis(
    [os.path.join(ROOT, 'v2', 'desktop.py')],
    pathex=[ROOT, os.path.join(ROOT, 'v2')],
    binaries=gui_binaries,
    datas=[
        # 前端产物 → _MEIPASS/frontend/dist（只读资源，由后端托管）
        (os.path.join(ROOT, 'v2', 'frontend', 'dist'), 'frontend/dist'),
        # 窗口图标 → _MEIPASS/assets（frozen 下 desktop.py 从这里取图标）
        (os.path.join(ROOT, 'assets', 'ztp_v2.ico'), 'assets'),
        # 更新日志 → _MEIPASS/CHANGELOG.md（界面「更新日志」读取）
        (os.path.join(ROOT, 'CHANGELOG.md'), '.'),
    ] + gui_datas,
    hiddenimports=hidden,
    # hooks/ 里是仓库自带的钩子（hook-paramiko）；留空的话这些钩子不会生效
    hookspath=[os.path.join(ROOT, 'hooks')],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excluded_modules,
    noarchive=False,
)

_excluded_set = set(excluded_modules)
a.pure = [x for x in a.pure if x[0] not in _excluded_set]
a.binaries = [x for x in a.binaries if x[0] not in _excluded_set]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='ZTP_Tool',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # 无控制台窗口（pywebview 桌面应用）
    icon=os.path.join(ROOT, 'assets', 'ztp_tiger.ico') if os.path.isfile(
        os.path.join(ROOT, 'assets', 'ztp_tiger.ico')) else None,
    disable_windowed_traceback=False,
    target_arch=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='ZTP_Tool',
)
