# -*- coding: utf-8 -*-
"""v2 桌面壳打包冒烟：窗口内核（pythonnet / clr_loader / WebView2）收集与启动兜底。

背景（v1.1.0 现场问题）：用户双击 exe 只看到
「桌面窗口启动失败（Failed to resolve Python.Runtime.Loader.Initialize from
…\\_internal\\pythonnet\\runtime\\Python.Runtime.dll）」。这句来自 clr_loader 的 netfx
垫片，真实原因被吞掉了（下载 zip 的「来自网络」标记、中文安装路径、缺 .NET Framework 4.7.2+
都会命中）。本用例锁住三件事：

  S1 打包配置：build.spec 显式收集 pythonnet / clr_loader / webview 原生文件，钩子目录生效
  S2 CI 门禁：打包后校验运行库是否齐全（缺文件直接失败，不再流到用户手上）
  S3 桌面壳：解除 MOTW、非 ASCII 路径重定位、.NET 预检、浏览器兜底文案与停服逻辑
  S4 版本一致性：backend.VERSION 在 CHANGELOG 里有对应条目

不碰真实配置、不绑定真实端口、不启动 GUI（Linux 沙箱没有窗口环境）。
"""
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V2 = os.path.join(ROOT, 'v2')
sys.path.insert(0, ROOT)
sys.path.insert(0, V2)

PASS, FAIL = [], []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, (' | ' + str(detail)) if detail else ''))


def read_text(path):
    with open(path, 'r', encoding='utf-8') as fp:
        return fp.read()


# ------------------------------------------------------------------ S1 打包配置
spec_src = read_text(os.path.join(V2, 'build.spec'))
check('S1 spec 收集 pythonnet 运行库', "collect_data_files('pythonnet')" in spec_src)
check('S1 spec 收集 clr_loader 原生库', "collect_dynamic_libs('clr_loader')" in spec_src)
check('S1 spec 收集 webview/lib', "collect_data_files('webview', subdir='lib')" in spec_src)
check('S1 spec 显式导入 clr（触发 hook-clr）', "'clr', 'pythonnet', 'clr_loader'" in spec_src)
check('S1 spec 钩子目录生效（hook-paramiko 不再被忽略）',
      "hookspath=[os.path.join(ROOT, 'hooks')]" in spec_src)
check('S1 spec 用 gui_binaries / gui_datas 装配',
      'binaries=gui_binaries' in spec_src and '] + gui_datas,' in spec_src)
check('S1 仓库钩子文件存在', os.path.isfile(os.path.join(ROOT, 'hooks', 'hook-paramiko.py')))

# ------------------------------------------------------------------ S2 CI 门禁
wf = read_text(os.path.join(ROOT, '.github', 'workflows', 'build-v2.yml'))
check('S2 CI 打包后校验运行库', '校验随包运行库' in wf)
for _needle in ('pythonnet/runtime/Python.Runtime.dll',
                'clr_loader/ffi/dlls/amd64/ClrLoader.dll',
                'webview/lib/Microsoft.Web.WebView2.WinForms.dll'):
    check('S2 CI 校验 %s' % _needle, _needle in wf)

# ------------------------------------------------------------------ S3 桌面壳
import desktop  # noqa: E402  (需要 v2 依赖：fastapi / uvicorn / psutil)

for _fn in ('unblock_bundled_dlls', 'dotnet_framework_release', 'dotnet_framework_ok',
            'prepare_pythonnet_runtime', 'log_desktop_failure', 'desktop_failure_text',
            'guide_netfx_missing'):
    check('S3 函数存在：%s' % _fn, callable(getattr(desktop, _fn, None)))

check('S3 .NET 预检返回布尔', isinstance(desktop.dotnet_framework_ok(), bool))
check('S3 非 Windows 视为 .NET 可用', os.name == 'nt' or desktop.dotnet_framework_ok() is True)
check('S3 非 Windows 不解除 MOTW', os.name == 'nt' or desktop.unblock_bundled_dlls() == 0)

# 非 ASCII 安装路径：运行库要搬到 ASCII 目录，DLL 改写 pythonnet.__file__ 指向新位置
tmp = tempfile.mkdtemp(prefix='ztp_desk_')
try:
    cn_root = os.path.join(tmp, '火狐下载', 'ZTP_Tool-v1.1.0', '_internal')
    cn_rt = os.path.join(cn_root, 'pythonnet', 'runtime')
    os.makedirs(cn_rt)
    for _name, _payload in (('Python.Runtime.dll', b'MZfake'),
                            ('Python.Runtime.deps.json', b'{}'),
                            ('Python.Runtime.pdb', b'pdb')):
        with open(os.path.join(cn_rt, _name), 'wb') as fp:
            fp.write(_payload)

    ascii_root = os.path.join(tmp, 'ProgramData', 'ZTP', 'rt')
    import pythonnet
    original_file = pythonnet.__file__
    dst = desktop.prepare_pythonnet_runtime(bundle_root=cn_root, target_root=ascii_root)
    try:
        check('S3 中文路径触发运行库重定位', bool(dst) and dst.startswith(ascii_root), dst)
        check('S3 重定位后 DLL 就位',
              os.path.isfile(os.path.join(dst, 'Python.Runtime.dll')) if dst else False)
        check('S3 重定位后 deps.json 就位',
              os.path.isfile(os.path.join(dst, 'Python.Runtime.deps.json')) if dst else False)
        check('S3 重定位不带 pdb',
              not os.path.exists(os.path.join(dst, 'Python.Runtime.pdb')) if dst else False)
        check('S3 pythonnet.__file__ 指向 ASCII 目录',
              pythonnet.__file__ == os.path.join(ascii_root, 'pythonnet', '__init__.py'),
              pythonnet.__file__)
    finally:
        pythonnet.__file__ = original_file

    plain_root = os.path.join(tmp, 'plain')
    os.makedirs(os.path.join(plain_root, 'pythonnet', 'runtime'))
    shutil.copy2(os.path.join(cn_rt, 'Python.Runtime.dll'),
                 os.path.join(plain_root, 'pythonnet', 'runtime', 'Python.Runtime.dll'))
    check('S3 ASCII 路径不搬迁',
          desktop.prepare_pythonnet_runtime(bundle_root=plain_root, target_root=ascii_root) == '')
    check('S3 未收集到 DLL 时安静返回',
          desktop.prepare_pythonnet_runtime(bundle_root=os.path.join(tmp, 'empty'),
                                            target_root=ascii_root) == '')
finally:
    shutil.rmtree(tmp, ignore_errors=True)

_text = desktop.desktop_failure_text(
    'Failed to resolve Python.Runtime.Loader.Initialize from '
    r'D:\火狐下载\ZTP_Tool-v1.1.0\_internal\pythonnet\runtime\Python.Runtime.dll')
check('S3 兜底文案保留原始报错', 'Python.Runtime.Loader.Initialize' in _text)
check('S3 兜底文案说明转浏览器且服务照常', '系统浏览器' in _text and 'TFTP/DHCP' in _text)
check('S3 兜底文案点明设备导入限制', '粘贴 SN' in _text)
check('S3 兜底文案给出日志位置', 'desktop_error.log' in _text)
check('S3 兜底文案说明点击确定停服退出', '停止 TFTP/DHCP 并退出' in _text)
check('S3 兜底不再声称「功能不受影响」', '功能不受影响' not in _text)

desk_src = read_text(os.path.join(V2, 'desktop.py'))
check('S3 浏览器兜底会停 TFTP/DHCP 与后端',
      'state.stop_tftp()' in desk_src and 'state.stop_dhcp()' in desk_src
      and 'handle.stop()' in desk_src)
check('S3 桌面窗口显式指定 EdgeChromium', "gui='edgechromium'" in desk_src)
main_src = desk_src[desk_src.index('def main():'):]
check('S3 顺序：解 MOTW → 预检 → 起后端 → 重定位 → 开窗口',
      main_src.index('unblock_bundled_dlls()')
      < main_src.index('dotnet_framework_ok()')
      < main_src.index('prepare_pythonnet_runtime()')
      < main_src.index('_run_window(state, handle, debug)'))
check('S3 失败时写日志再走浏览器兜底',
      desk_src.index('log_desktop_failure(e)') < desk_src.index('desktop_failure_text(e)'))

# ------------------------------------------------------------------ S4 版本一致性
from backend import VERSION  # noqa: E402
changelog = read_text(os.path.join(ROOT, 'CHANGELOG.md'))
check('S4 CHANGELOG 有当前版本条目', '## [%s]' % VERSION in changelog, VERSION)
req = read_text(os.path.join(ROOT, 'requirements-v2.txt'))
check('S4 pywebview 版本已锁定', 'pywebview==' in req)
check('S4 pythonnet 版本已锁定', 'pythonnet==' in req)
check('S4 clr-loader 版本范围已声明', 'clr-loader>=' in req)

print('\n%d passed, %d failed' % (len(PASS), len(FAIL)))
sys.exit(0 if not FAIL else 1)
