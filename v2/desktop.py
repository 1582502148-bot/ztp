# -*- coding: utf-8 -*-
"""ZTP Tool v2 桌面壳：起后端（127.0.0.1 随机端口）→ pywebview 开窗口 → 关闭时停服务。

为什么还要 pywebview
--------------------
  · 统一窗口标题 / 最小化 / 关闭拦截（关闭前先停 TFTP、DHCP，避免 UDP 67/69 残留）；
  · 原生文件夹 / CSV 选择对话框只能由 Python 侧弹，前端通过 window.pywebview.api 调用；
  · 打包成 exe 时前端 dist 直接由后端做静态托管，不需要额外 web 服务器。

WebView2 缺失引导
-----------------
  · 启动前探测 WebView2 运行时（注册表 pv 值 + 标准安装目录双探）；
  · 缺失时弹原生对话框三选一：打开官方下载页 / 改用系统浏览器 / 退出；
  · 预检通过但 webview.start 运行期仍失败（组件损坏等）时自动转浏览器模式，
    不再黑屏退出（打包后 console=False，print 对用户不可见）。

调试
----
    python v2/desktop.py --debug      # 打开 devtools + 右键检查
    python v2/desktop.py --browser    # 跳过预检，直接用系统浏览器打开（开发前端时用）
"""

import os
import sys

_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.server import start          # noqa: E402
from backend.state import AppState        # noqa: E402

APP_TITLE = 'ZTP'
WEBVIEW2_URL = 'https://developer.microsoft.com/microsoft-edge/webview2/'
# EdgeUpdate 里 WebView2 Runtime 的产品 GUID（按 per-machine WOW64 / per-machine / per-user 三处探）
_WEBVIEW2_GUID = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'


def _asset(*parts):
    """随包资源路径：源码运行取仓库根目录，打包后取 _MEIPASS。"""
    base = getattr(sys, '_MEIPASS', None) or os.path.dirname(_ROOT)
    return os.path.join(base, *parts)


# 窗口/任务栏图标：与界面侧边栏品牌标一致，避免显示成 python.exe 的默认图标
APP_ICON = _asset('assets', 'ztp_v2.ico')
# 进程级应用标识：不设置时 Windows 会把窗口归到 python.exe 分组并显示它的图标
APP_USER_MODEL_ID = 'ZTP.Tool.v2'


def set_app_user_model_id():
    """声明本进程是独立应用，任务栏才会用窗口图标而不是解释器图标。"""
    if os.name != 'nt':
        return False
    try:
        import ctypes
        return ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            ctypes.c_wchar_p(APP_USER_MODEL_ID)) == 0
    except Exception:
        return False


def set_window_theme(window, dark=True):
    """设置 Windows 原生标题栏明暗，保留系统窗口边框和控制按钮。"""
    if os.name != 'nt':
        return False
    try:
        import ctypes
        from ctypes import wintypes

        handle = window.native.Handle
        hwnd = handle.ToInt64() if hasattr(handle, 'ToInt64') else handle.ToInt32()
        value = wintypes.BOOL(1 if dark else 0)
        set_attribute = ctypes.windll.dwmapi.DwmSetWindowAttribute
        set_attribute.argtypes = [
            wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        set_attribute.restype = ctypes.c_long
        # Windows 10 1809+ 使用 20；早期版本使用未公开但兼容的 19。
        for attribute in (20, 19):
            result = set_attribute(
                hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value))
            if result == 0:
                return True
    except Exception:
        pass
    return False


class NativeBridge(object):
    """暴露给前端的原生能力（window.pywebview.api.*），只做对话框与资源管理器。"""

    def __init__(self, state=None, handle=None):
        self.window = None
        self.base_url = ''
        self.dark = False
        # 给 quit() 用：更新时必须先停服务再关窗口，否则非守护线程会拖住进程，
        # 导致 update.cmd 等 60 秒后才替换、且文件仍被占用而拷不全。
        self._state = state
        self._handle = handle

    def popout(self, path='/monitor', title='ZTP · 下发监控'):
        """把某个页面弹成独立窗口（监控/NETCONF 需要宽屏时用）。

        独立窗口最大化打开并带 popout=1 标记：前端据此隐藏侧边栏和顶栏，
        变成只有该页面的干净视图，而不是把主窗口原样复制一份。
        """
        try:
            popup = webview.create_window(
                title or 'ZTP', '%s/?popout=1#%s' % (self.base_url, path or '/'),
                width=1440, height=900, min_size=(1024, 640), maximized=True,
                background_color='#0f1115')
            popup.events.shown += lambda: set_window_theme(popup, self.dark)
            return True
        except Exception:
            return False

    def set_theme(self, dark=True):
        """前端切换主题时，同步所有原生窗口的标题栏。"""
        self.dark = bool(dark)
        for window in list(webview.windows):
            set_window_theme(window, self.dark)
        return True

    @staticmethod
    def _dialog_types(raw):
        """把前端传的 Win32 过滤器（描述\\0通配\\0…）转成 pywebview 需要的描述元组。"""
        text = str(raw or '').replace('\\0', '\x00')
        parts = [p.strip() for p in text.split('\x00') if p.strip()]
        descs = tuple(p for p in parts if '(' in p and p.endswith(')'))
        return descs or tuple(parts)

    def pick_folder(self, initial=''):
        try:
            res = self.window.create_file_dialog(webview.FOLDER_DIALOG, directory=initial or '')
        except Exception:
            return ''
        return res[0] if res else ''

    def pick_file(self, title='选择文件', file_filter='', initial=''):
        """前端调用形式：pick_file(title, '描述 (*.xlsx;*.csv)\\0*.xlsx;*.csv\\0')。"""
        try:
            res = self.window.create_file_dialog(
                webview.OPEN_DIALOG, directory=initial or '',
                file_types=self._dialog_types(file_filter) or ('全部文件 (*.*)',))
        except Exception:
            return ''
        return res[0] if res else ''

    def save_file(self, title='导出文件', filename='', file_filter='', initial=''):
        """前端调用形式：save_file(title, '默认文件名', '描述 (*.xlsx)\\0*.xlsx\\0')。"""
        try:
            res = self.window.create_file_dialog(
                webview.SAVE_DIALOG, directory=initial or '',
                save_filename=filename or '', file_types=self._dialog_types(file_filter))
        except Exception:
            return ''
        return res if isinstance(res, str) else (res[0] if res else '')

    def open_path(self, path):
        path = path or ''
        if path and os.path.exists(path) and hasattr(os, 'startfile'):
            os.startfile(path)
            return True
        return False

    def quit(self):
        # 手动退出路径（更新替换 / 设置菜单退出）：先停网络服务与后端，再销毁窗口。
        # window.destroy() 不会触发 closing 事件，所以这里必须显式做一次清理。
        try:
            if self._state is not None:
                try:
                    self._state.stop_tftp()
                except Exception:
                    pass
                try:
                    self._state.stop_dhcp()
                except Exception:
                    pass
            if self._handle is not None:
                try:
                    self._handle.stop()
                except Exception:
                    pass
        finally:
            try:
                self.window.destroy()
            except Exception:
                pass


# ------------------------------------------------------------------ WebView2 引导
def webview2_available():
    """WebView2 运行时是否可用：注册表 pv 值 + 标准安装目录双探；非 Windows 视为可用。"""
    if os.name != 'nt':
        return True
    try:
        import winreg
    except Exception:
        return True
    for hive, path in (
            (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\%s' % _WEBVIEW2_GUID),
            (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\EdgeUpdate\Clients\%s' % _WEBVIEW2_GUID),
            (winreg.HKEY_CURRENT_USER, r'SOFTWARE\Microsoft\EdgeUpdate\Clients\%s' % _WEBVIEW2_GUID)):
        try:
            with winreg.OpenKey(hive, path) as key:
                if str(winreg.QueryValueEx(key, 'pv')[0] or '').strip() not in ('', '0.0.0.0'):
                    return True
        except OSError:
            continue
    # 目录兜底：绿色版 / 离线安装可能不写 EdgeUpdate 键
    for env in ('ProgramFiles(x86)', 'ProgramFiles', 'LocalAppData'):
        base = os.environ.get(env) or ''
        if base and os.path.isdir(os.path.join(base, 'Microsoft', 'EdgeWebView', 'Application')):
            return True
    return False


def msg_box(text, title='ZTP 部署工具 v2', warn=False):
    """原生 MessageBox（无控制台也能弹，纯 ctypes，不引 tkinter）。"""
    import ctypes
    MB_ICONWARNING, MB_ICONINFORMATION, MB_SETFOREGROUND = 0x30, 0x40, 0x00010000
    try:
        ctypes.windll.user32.MessageBoxW(
            0, text, title, (MB_ICONWARNING if warn else MB_ICONINFORMATION) | MB_SETFOREGROUND)
    except Exception:
        pass


def guide_webview2_missing():
    """WebView2 缺失时的原生引导。

    返回 'download'（已打开下载页，安装后重启程序）/ 'browser'（本次用系统浏览器）/
    'quit'（用户取消）。弹窗失败（无桌面会话等）按浏览器模式处理，保住可用性。
    """
    MB_YESNOCANCEL, MB_ICONWARNING, MB_SETFOREGROUND, IDYES, IDNO = 0x3, 0x30, 0x00010000, 6, 7
    text = ('未检测到 Microsoft WebView2 运行时，桌面窗口无法启动。\n\n'
            '「是」：打开官方下载页，安装完成后重新运行本程序（推荐）\n'
            '「否」：本次改用系统浏览器继续使用（功能相同）\n'
            '「取消」：退出程序')
    try:
        import ctypes
        code = ctypes.windll.user32.MessageBoxW(
            0, text, 'ZTP 部署工具 v2', MB_YESNOCANCEL | MB_ICONWARNING | MB_SETFOREGROUND)
    except Exception:
        code = IDNO
    if code == IDYES:
        try:
            import webbrowser
            webbrowser.open(WEBVIEW2_URL)
        except Exception:
            pass
        msg_box('已在浏览器打开 WebView2 官方下载页。\n安装完成后重新启动本程序即可。')
        return 'download'
    if code == IDNO:
        return 'browser'
    return 'quit'


def run_browser_mode(state, handle, banner=''):
    """浏览器模式兜底：打开页面 → 用户确认后干净停服退出。"""
    import webbrowser
    webbrowser.open(handle.base_url)
    if banner or getattr(sys, 'frozen', False):
        # 打包后没有控制台，input() 不可用：用原生对话框做「退出确认」
        msg_box(banner or '工具已在系统浏览器中打开。\n用完后点击「确定」停止 TFTP/DHCP 并退出。')
    else:
        try:
            input('按回车退出（会停止 TFTP/DHCP）...')
        except Exception:
            msg_box('工具已在系统浏览器中打开。\n点击「确定」停止 TFTP/DHCP 并退出。')
    state.stop_tftp()
    state.stop_dhcp()
    handle.stop()
    return 0


def main():
    debug = '--debug' in sys.argv
    use_browser = '--browser' in sys.argv

    # 必须在建窗口之前设置，任务栏才会按独立应用显示图标
    set_app_user_model_id()

    # 启动前预检：缺 WebView2 先引导，不白起后端
    if not use_browser and not webview2_available():
        action = guide_webview2_missing()
        if action != 'browser':
            return 0
        use_browser = True

    state = AppState()
    handle = start(state=state)
    print('[v2] 后端已启动：%s' % handle.base_url)

    if use_browser:
        return run_browser_mode(state, handle)

    global webview
    import webview  # noqa: F401  (NativeBridge 在方法里用到这个模块级名字)

    bridge = NativeBridge(state=state, handle=handle)
    window = webview.create_window(APP_TITLE, handle.base_url, width=1440, height=900,
                                   min_size=(1180, 720), background_color='#0f1115')
    bridge.window = window
    bridge.base_url = handle.base_url
    for fn in (bridge.pick_folder, bridge.pick_file, bridge.save_file,
               bridge.open_path, bridge.quit, bridge.popout, bridge.set_theme):
        window.expose(fn)

    def on_shown():
        set_window_theme(window, bridge.dark)

    def on_closing():
        # 先停网络服务再关窗口：端口立即释放，下次启动不会被自己占住
        try:
            state.stop_tftp()
            state.stop_dhcp()
        finally:
            handle.stop()
        return True

    window.events.shown += on_shown
    window.events.closing += on_closing

    try:
        webview.start(debug=debug,
                      icon=APP_ICON if os.path.isfile(APP_ICON) else None)
    except Exception as e:
        # 预检通过但运行期仍起不来（组件损坏等）→ 转浏览器兜底，不黑屏退出
        print('[v2] pywebview 启动失败：%s' % e)
        return run_browser_mode(state, handle,
                                '桌面窗口启动失败（%s）。\n已转用系统浏览器，功能不受影响；\n'
                                '点击「确定」停止 TFTP/DHCP 并退出。' % e)
    return 0


if __name__ == '__main__':
    sys.exit(main())
