# -*- mode: python ; coding: utf-8 -*-
# 优化版 PyInstaller 配置（兼容 PyInstaller 6.x）
# 打包为单文件 exe（onefile）：同事双击即用，运行时自动在 exe 同目录创建所需目录。
#
# 关键约定：
#  - 运行时数据目录（ztp_config.json / version / 配置文件 / scripts / configuration / logs）
#    一律落在 exe 同目录（get_resource_path 在 frozen 模式返回 sys.executable 的目录）。
#  - 因此不要把 ztp_config.json 作为 datas 打进包（onefile 下会解压到临时 _MEIPASS，
#    与 exe 同目录读写逻辑冲突）；程序首次运行自动创建默认配置。
#  - .workbuddy 等目录不会被 PyInstaller 收集（仅收集 import 到的模块），无需显式排除。

block_cipher = None

# 排除的模块列表 - 减小体积（保留 NETCONF 所需的 xml / cryptography / ssl）
excluded_modules = [
    # 数据科学和机器学习库
    'numpy', 'pandas', 'scipy', 'matplotlib', 'seaborn', 'plotly',
    'sklearn', 'tensorflow', 'torch', 'keras', 'cv2', 'PIL', 'Pillow',
    # 开发和测试工具
    'pytest', 'unittest', 'nose', 'coverage', 'tox', 'flake8', 'pylint',
    'black', 'isort', 'mypy', 'jupyter', 'notebook', 'IPython',
    # 网络和HTTP库（如果不需要）
    'requests', 'urllib3', 'certifi', 'charset_normalizer', 'idna',
    'aiohttp', 'httpx', 'websocket', 'tornado',
    # 数据库相关
    'sqlite3', 'pymongo', 'psycopg2', 'mysql', 'sqlalchemy',
    # 其他大型库
    'setuptools', 'wheel', 'pip', 'distutils', 'pkg_resources',
    'pytz', 'dateutil', 'six', 'packaging', 'pyparsing',
    # XML/HTML：xml 标准库必须保留（netconf_client 依赖 xml.etree.ElementTree），
    #           仅排除第三方 lxml / bs4
    'lxml', 'beautifulsoup4', 'bs4',
    # 加密库：cryptography / ssl 必须保留（paramiko 依赖，NETCONF 需要）
    'pyopenssl',
    # 图形界面库（除 tkinter）
    'PyQt5', 'PyQt6', 'PySide2', 'PySide6', 'wx', 'kivy',
    # 文档处理
    'docx', 'openpyxl', 'xlrd', 'xlwt', 'pdfplumber', 'PyPDF2',
    # 其他不常用模块
    'ftplib', 'telnetlib', 'nntp', 'nntplib',
    'gettext',
]

a = Analysis(
    ['ztp_integrated_tool.py'],
    pathex=[],
    binaries=[],
    # 不打包任何 datas：运行时数据目录由程序自动创建于 exe 同目录
    datas=[],
    # 必要隐藏导入（含 NETCONF 链路 + 网卡枚举 + 系统托盘）
    hiddenimports=[
        'tkinter',
        'tkinter.ttk',
        'tkinter.messagebox',
        'tkinter.filedialog',
        'tkinter.scrolledtext',
        'ctypes',
        'comware',
        'ztp_script_integration',
        # 服务层（v2 起抽离到独立模块）：事件总线 + TFTP + DHCP + 设备资产
        'bus',
        'tftp_service',
        'dhcp_service',
        'device_assets',
        'deploy_preflight',
        'xlsx_io',
        'model_store',
        'netconf_client',
        'ztp_recall',
        'auto_recall',
        # 在线更新（v1.0.0 起）：查询 GitHub Releases + 下载 + 替换重启
        'updater',
        'paramiko',
        # 网卡枚举（psutil）：替代 socket.getaddrinfo，能识别所有物理/虚拟网卡
        'psutil',
        # 系统托盘（pystray）：后台图标 + 右键菜单
        'pystray',
        'paramiko._winapi',
        'paramiko.agent',
        'paramiko.auth_handler',
        'paramiko.auth_strategy',
        'paramiko.ber',
        'paramiko.buffered_pipe',
        'paramiko.channel',
        'paramiko.client',
        'paramiko.common',
        'paramiko.compress',
        'paramiko.config',
        'paramiko.ecdsakey',
        'paramiko.ed25519key',
        'paramiko.file',
        'paramiko.hostkeys',
        'paramiko.kex_curve25519',
        'paramiko.kex_ecdh_nist',
        'paramiko.kex_gex',
        'paramiko.kex_group1',
        'paramiko.kex_group14',
        'paramiko.kex_group16',
        'paramiko.kex_gss',
        'paramiko.message',
        'paramiko.packet',
        'paramiko.pipe',
        'paramiko.pkey',
        'paramiko.primes',
        'paramiko.proxy',
        'paramiko.rsakey',
        'paramiko.server',
        'paramiko.sftp',
        'paramiko.sftp_attr',
        'paramiko.sftp_client',
        'paramiko.sftp_file',
        'paramiko.sftp_handle',
        'paramiko.sftp_server',
        'paramiko.sftp_si',
        'paramiko.ssh_exception',
        'paramiko.ssh_gss',
        'paramiko.transport',
        'paramiko.util',
        'paramiko.win_openssh',
        'paramiko.win_pageant',
        'bcrypt',
        'nacl',
        'nacl.bindings',
        'cryptography',
        'cryptography.hazmat',
        'cryptography.hazmat.bindings',
        'cryptography.hazmat.bindings._rust',
        'cryptography.hazmat.primitives',
        'cryptography.hazmat.primitives.serialization',
        'cryptography.x509',
        '_cffi_backend',
        'pystray._win32',
        # stdlib encodings：frozen 下 codecs.lookup('idna') 必需（被 socket/paramiko 链路隐式调用），
        # Analysis 默认会带，这里显式列出防 excludes/后过滤误杀。
        'encodings.idna',
        'encodings.punycode',
        'encodings.utf_8',
        'encodings.ascii',
        'encodings.latin_1',
    ],
    hookspath=['e:\\ZTP2\\tftp_root\\hooks'],
    hooksconfig={},
    runtime_hooks=[],
    # 排除不必要的模块
    excludes=excluded_modules,
    noarchive=False,
)

# 过滤掉不必要的纯Python模块（精确匹配，避免子串误杀 encodings.idna 等 stdlib）
_excluded_set = set(excluded_modules)
a.pure = [x for x in a.pure if x[0] not in _excluded_set]

# 过滤掉不必要的二进制文件
a.binaries = [x for x in a.binaries if x[0] not in _excluded_set]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ZTP_Integrated_Tool',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,  # 禁用符号剥离（避免工具链问题）
    upx=True,     # 启用UPX压缩
    upx_dir=r'e:\ZTP2\tftp_root\upx-5.0.2-win64',  # 指定UPX工具路径
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    icon=r'e:\ZTP2\tftp_root\assets\ztp_tiger.ico',  # 老虎图标
    # exe 文件属性版本信息（右键属性可见 1.0.0），与 ztp_integrated_tool.APP_VERSION 同步维护
    version=r'e:\ZTP2\tftp_root\version_info.txt',
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
