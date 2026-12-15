# -*- coding: utf-8 -*-
"""ZTP 工具在线更新（轻量自更新，纯标准库）

链路：查 GitHub Releases → 比对版本 → 下载新 exe 到 <exe>.new →
生成 update.cmd → 旧进程退出后替换 exe 并重启，替换失败自动回滚。

设计约束：
  · 不做代码签名，Windows SmartScreen 首次运行会提示「未知发布者」，属预期行为。
  · 自动替换只在 PyInstaller 打包后的 exe 运行态可用（源码模式禁止，否则会覆盖源码）。
  · 所有网络请求带超时；GUI 侧一律后台线程调用，避免卡界面。
  · 本模块只做纯函数 + 子进程，不 import tkinter，方便被冒烟用例单独导入。
"""

import json
import os
import re
import subprocess
import sys
import urllib.request

DEFAULT_REPO = '1582502148-bot/ztp'
GITEE_REPO = 'fan-the-young/ztp'
API_LATEST = 'https://api.github.com/repos/{repo}/releases/latest'
GITEE_API_LATEST = 'https://gitee.com/api/v5/repos/{repo}/releases/latest'
USER_AGENT = 'ZTP-Integrated-Tool-Updater'


class UpdateError(Exception):
    """更新链路上的可预期错误（网络失败 / 无 exe 资产 / 非 exe 运行环境）"""


def parse_version(text):
    """把 'v1.0.1' / '1.0' / 'release-1.2.3-beta' 归一成可比较的整数元组。

    只取数字段：'1.0.1' -> (1, 0, 1)，'1.0' -> (1, 0)。无数字返回 ()（视为最小版本）。
    """
    nums = re.findall(r'\d+', str(text or ''))
    return tuple(int(n) for n in nums[:4])


def normalize_tag(tag):
    """去掉版本号前缀 v/V：'v1.0.1' -> '1.0.1'。"""
    s = str(tag or '').strip()
    return s[1:] if s[:1] in ('v', 'V') else s


def is_newer(latest, current):
    """latest 是否比 current 新（数字段缺位补 0，正式版高于同核心预发布版）。"""
    def parts(text):
        s = normalize_tag(text).strip().lower()
        m = re.search(r'\d+(?:\.\d+)*', s)
        if not m:
            return (), 3, ()
        core = parse_version(m.group(0))
        suffix = s[m.end():]
        if not suffix:
            return core, 3, ()
        rank = 0
        for label, value in (('alpha', 0), ('beta', 1), ('rc', 2)):
            if label in suffix:
                rank = value
                break
        return core, rank, parse_version(suffix)

    a, ap, an = parts(latest)
    b, bp, bn = parts(current)
    if not a:
        return False
    n = max(len(a), len(b))
    ac = a + (0,) * (n - len(a))
    bc = b + (0,) * (n - len(b))
    if ac != bc:
        return ac > bc
    if ap != bp:
        return ap > bp
    n = max(len(an), len(bn))
    return an + (0,) * (n - len(an)) > bn + (0,) * (n - len(bn))


def pick_exe_asset(assets):
    """从 release assets 里挑 Windows exe：优先 .exe，多个时取体积最大的。

    返回 (name, browser_download_url)；没有 exe 返回 (None, None)。
    """
    best = None
    for a in assets or []:
        if not isinstance(a, dict):
            continue
        name = a.get('name') or ''
        if not name.lower().endswith('.exe'):
            continue
        if best is None or (a.get('size') or 0) > (best.get('size') or 0):
            best = a
    if not best:
        return None, None
    return best.get('name'), best.get('browser_download_url')


def _release_from_payload(data, source):
    """把 GitHub / Gitee 的 Release JSON 归一成同一个结构（资产字段两边同名）。"""
    if not isinstance(data, dict) or data.get('message'):
        raise UpdateError('仓库没有可用的 Release：%s' % (data or {}).get('message', '未知响应'))
    tag = data.get('tag_name') or ''
    exe_name, exe_url = pick_exe_asset(data.get('assets'))
    return {
        'version': normalize_tag(tag) or normalize_tag(data.get('name')),
        'tag': tag,
        'name': data.get('name') or tag,
        'notes': data.get('body') or '',
        'url': data.get('html_url') or '',
        'exe_name': exe_name,
        'exe_url': exe_url,
        'published_at': data.get('published_at') or data.get('created_at') or '',
        'assets': data.get('assets') or [],
        'source': source,
    }


def _fetch_github(timeout, repo=DEFAULT_REPO):
    req = urllib.request.Request(
        API_LATEST.format(repo=repo),
        headers={'Accept': 'application/vnd.github+json', 'User-Agent': USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode('utf-8', 'replace'))
    except Exception as e:
        raise UpdateError('无法访问 GitHub（%s）' % e)
    return _release_from_payload(data, 'GitHub')


def _fetch_gitee(timeout, repo=GITEE_REPO):
    req = urllib.request.Request(
        GITEE_API_LATEST.format(repo=repo),
        headers={'Accept': 'application/json', 'User-Agent': USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode('utf-8', 'replace'))
    except Exception as e:
        raise UpdateError('无法访问 Gitee（%s）' % e)
    info = _release_from_payload(data, 'Gitee')
    info['url'] = info['url'] or 'https://gitee.com/%s/releases' % repo
    return info


def fetch_latest_release(repo=DEFAULT_REPO, timeout=8, source='github'):
    """查最新 Release，返回 dict(version, tag, name, notes, url, exe_name, exe_url, published_at, assets, source)。

    source='github'（默认，保持旧调用方不变）或 'gitee'。失败一律抛 UpdateError。
    """
    if source == 'gitee':
        return _fetch_gitee(timeout, GITEE_REPO)
    return _fetch_github(timeout, repo)


def fetch_latest_release_any(timeout=6):
    """Gitee 与 GitHub 都查，返回版本号较高的那个。

    原“Gitee 主、GitHub 备”策略有坑：只要 Gitee 发过版，哪怕比 GitHub 旧，
    也会被当成最新，导致客户端永远升不到 GitHub 上的新版。
    改为两个源都抓，按 parse_version 取高的那个；两边都失败才抛错。
    """
    errors = []
    best = None
    for label, fn in (('Gitee', lambda: _fetch_gitee(timeout)),
                      ('GitHub', lambda: _fetch_github(timeout))):
        try:
            info = fn()
            ver = info.get('version') if isinstance(info, dict) else None
            if not ver:
                continue
            if best is None or parse_version(ver) > parse_version(best['version']):
                best = info
        except Exception as e:
            errors.append('%s：%s' % (label, e))
    if best is not None:
        return best
    raise UpdateError('；'.join(errors) or '所有更新源都不可用')


def download_file(url, dest, progress=None, timeout=30, chunk=262144):
    """流式下载到 dest（先写 .part 再改名，避免中断留下半截文件当成品）。

    progress(done_bytes, total_bytes) 每块回调一次；total 未知时为 0。
    """
    tmp = dest + '.part'
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    done = 0
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            try:
                total = int(resp.headers.get('Content-Length') or 0)
            except Exception:
                total = 0
            with open(tmp, 'wb') as f:
                while True:
                    buf = resp.read(chunk)
                    if not buf:
                        break
                    f.write(buf)
                    done += len(buf)
                    if progress is not None:
                        try:
                            progress(done, total)
                        except Exception:
                            pass
    except Exception as e:
        try:
            if os.path.isfile(tmp):
                os.remove(tmp)
        except Exception:
            pass
        raise UpdateError('下载失败：%s' % e)
    try:
        if os.path.isfile(dest):
            os.remove(dest)
        os.replace(tmp, dest)
    except Exception as e:
        raise UpdateError('保存下载文件失败：%s' % e)
    return dest


def verify_new_exe(path, min_size=1048576):
    """粗校验：是 PE 文件（MZ 头）且体积合理，防网关返回 HTML 错误页当 exe。"""
    try:
        if not os.path.isfile(path):
            return False
        if os.path.getsize(path) < min_size:
            return False
        with open(path, 'rb') as f:
            return f.read(2) == b'MZ'
    except Exception:
        return False


def current_exe():
    """打包运行态返回 exe 绝对路径；源码模式返回 None（自动替换不可用）。"""
    if getattr(sys, 'frozen', False):
        return os.path.abspath(sys.executable)
    return None


def build_update_cmd(exe_path, new_file, pid=0):
    """生成替换脚本内容（batch）。

    流程：等旧进程退出（最多 30 秒）→ 旧 exe 改名 .old → 新文件就位 →
    校验失败则回滚 → 启动新 exe → 自删。
    用 @REPL_xxx@ 占位替换，避免 % 格式化与路径引号打架。
    """
    exe_path = os.path.abspath(exe_path)
    bak = exe_path + '.old'
    tpl = (
        '@echo off\r\n'
        'setlocal\r\n'
        'set "T=@REPL_EXE@"\r\n'
        'set "N=@REPL_NEW@"\r\n'
        'set "B=@REPL_BAK@"\r\n'
        'set "P=@REPL_PID@"\r\n'
        'rem 1) 等旧进程退出：每 0.5 秒探一次，最多 60 次（30 秒）\r\n'
        'for /l %%i in (1,1,60) do (\r\n'
        '  tasklist /fi "PID eq %P%" 2>nul | find "%P%" >nul\r\n'
        '  if errorlevel 1 goto swap\r\n'
        '  ping -n 1 -w 500 127.0.0.1 >nul\r\n'
        ')\r\n'
        ':swap\r\n'
        'if exist "%T%" move /y "%T%" "%B%" >nul 2>&1\r\n'
        'move /y "%N%" "%T%" >nul 2>&1\r\n'
        'if not exist "%T%" (\r\n'
        '  if exist "%B%" move /y "%B%" "%T%" >nul 2>&1\r\n'
        '  goto cleanup\r\n'
        ')\r\n'
        'rem 2) 清理备份并启动新版本\r\n'
        'if exist "%B%" del /f /q "%B%" >nul 2>&1\r\n'
        'start "" "%T%"\r\n'
        ':cleanup\r\n'
        'rem 3) 自删：先 goto 释放脚本自身占用\r\n'
        '(goto) 2>nul & del /f /q "%~f0"\r\n'
    )
    repl = {
        '@REPL_EXE@': exe_path,
        '@REPL_NEW@': os.path.abspath(new_file),
        '@REPL_BAK@': bak,
        '@REPL_PID@': str(int(pid or 0)),
    }
    for k, v in repl.items():
        tpl = tpl.replace(k, v.replace('%', '%%'))
    return tpl


def apply_update(exe_path, new_file, pid=0):
    """写 update.cmd 并启动（隐藏窗口），返回 cmd 路径。调用后应立即退出本进程。"""
    exe_dir = os.path.dirname(os.path.abspath(exe_path))
    cmd_path = os.path.join(exe_dir, 'update.cmd')
    body = build_update_cmd(exe_path, new_file, pid)
    # cmd 读 ANSI 代码页：中文路径用 mbcs/gbk 写，写成 UTF-8 会乱码导致替换失败
    enc = 'mbcs'
    try:
        with open(cmd_path, 'w', encoding=enc, newline='') as f:
            f.write(body)
    except Exception:
        try:
            with open(cmd_path, 'w', encoding='gbk', errors='replace', newline='') as f:
                f.write(body)
        except Exception as e:
            raise UpdateError('无法写入更新脚本：%s' % e)
    try:
        flags = 0
        if os.name == 'nt':
            flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'DETACHED_PROCESS', 0)
        subprocess.Popen(['cmd', '/c', cmd_path], cwd=exe_dir,
                         creationflags=flags, close_fds=True)
    except Exception as e:
        raise UpdateError('无法启动更新脚本：%s' % e)
    return cmd_path


# ------------------------------------------------------------------ onedir 整目录替换（v2）
def current_app_dir():
    """onedir 打包运行态返回程序目录（exe 所在目录）；源码/onefile 返回 None。"""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return None


def pick_dir_asset(assets):
    """从 release assets 里挑 onedir 目录包（.zip）。

    与 pick_exe_asset（v1 单 exe）并存：v2 产物是 ZTP_Tool.zip（含 exe + _internal）。
    返回 (name, url) 或 (None, None)。
    """
    for a in assets or []:
        name = (a.get('name') or '')
        if name.lower().endswith('.zip') and 'ztp_tool' in name.lower():
            return name, a.get('browser_download_url')
    for a in assets or []:
        name = (a.get('name') or '')
        if name.lower().endswith('.zip'):
            return name, a.get('browser_download_url')
    return None, None


def build_dir_update_cmd(app_dir, new_dir, exe_name, pid=0):
    """onedir 整目录替换脚本（batch）。

    流程：等旧进程退出（最多 60 秒）→ 旧 _internal/exe 改名 .old →
    新件就位 → 校验失败回滚 → 启动新 exe → 清理并自删。

    用户数据（ztp_config.json / configuration / version / logs / recall_*）都在
    app_dir 根上而不在 _internal 里，所以只需替换 exe 与 _internal，数据天然保留。
    占位符 @REPL_xxx@ 与 build_update_cmd 同一套替换约定。
    """
    app_dir = os.path.abspath(app_dir)
    new_dir = os.path.abspath(new_dir)
    tpl = (
        '@echo off\r\n'
        'setlocal\r\n'
        'set "D=@REPL_DIR@"\r\n'
        'set "N=@REPL_NEW@"\r\n'
        'set "E=@REPL_EXE@"\r\n'
        'set "P=@REPL_PID@"\r\n'
        'rem 1) 等旧进程退出：每 1 秒探一次，最多 30 次（30 秒），超时强杀\r\n'
        'for /l %%i in (1,1,30) do (\r\n'
        '  tasklist /fi "PID eq %P%" 2>nul | find "%P%" >nul\r\n'
        '  if errorlevel 1 goto swap\r\n'
        '  ping -n 2 -w 1000 127.0.0.1 >nul\r\n'
        ')\r\n'
        'taskkill /F /PID %P% >nul 2>&1\r\n'
        'ping -n 3 -w 1000 127.0.0.1 >nul\r\n'
        ':swap\r\n'
        'rem 2) 旧件改名备份（_internal 与 exe 分开处理）\r\n'
        'if exist "%D%\\_internal.old" rmdir /s /q "%D%\\_internal.old" >nul 2>&1\r\n'
        'if exist "%D%\\_internal" move /y "%D%\\_internal" "%D%\\_internal.old" >nul 2>&1\r\n'
        'if exist "%D%\\%E%.old" del /f /q "%D%\\%E%.old" >nul 2>&1\r\n'
        'if exist "%D%\\%E%" move /y "%D%\\%E%" "%D%\\%E%.old" >nul 2>&1\r\n'
        'rem 3) 新件就位：robocopy 递归整目录，失败重试 2 次每次等 2 秒\r\n'
        'robocopy "%N%\\_internal" "%D%\\_internal" /e /r:2 /w:2 /nfl /ndl /njh /njs >nul 2>&1\r\n'
        'set RC=%ERRORLEVEL%\r\n'
        'copy /y "%N%\\%E%" "%D%\\%E%" >nul 2>&1\r\n'
        'rem 4) 校验：exe 或 _internal 没就位则回滚（robocopy 1/2/3 也视为成功）\r\n'
        'if not exist "%D%\\%E%" goto rollback\r\n'
        'if not exist "%D%\\_internal" goto rollback\r\n'
        'goto launch\r\n'
        ':rollback\r\n'
        'if exist "%D%\\_internal" rmdir /s /q "%D%\\_internal" >nul 2>&1\r\n'
        'if exist "%D%\\_internal.old" move /y "%D%\\_internal.old" "%D%\\_internal" >nul 2>&1\r\n'
        'if exist "%D%\\%E%.old" move /y "%D%\\%E%.old" "%D%\\%E%" >nul 2>&1\r\n'
        'rem 回滚后把旧版重新拉起来，避免用户面对一个没反应的桌面\r\n'
        'start "" /D "%D%" "%D%\\%E%"\r\n'
        'goto cleanup\r\n'
        ':launch\r\n'
        'rem 5) 清理备份并启动新版本（/D 指定工作目录，相对资源才能找到）\r\n'
        'if exist "%D%\\_internal.old" rmdir /s /q "%D%\\_internal.old" >nul 2>&1\r\n'
        'if exist "%D%\\%E%.old" del /f /q "%D%\\%E%.old" >nul 2>&1\r\n'
        'start "" /D "%D%" "%D%\\%E%"\r\n'
        ':cleanup\r\n'
        'rem 6) 删除解压出来的新目录与脚本自身\r\n'
        'rmdir /s /q "%N%" >nul 2>&1\r\n'
        '(goto) 2>nul & del /f /q "%~f0"\r\n'
    )
    repl = {
        '@REPL_DIR@': app_dir,
        '@REPL_NEW@': new_dir,
        '@REPL_EXE@': exe_name,
        '@REPL_PID@': str(int(pid or 0)),
    }
    for k, v in repl.items():
        tpl = tpl.replace(k, v.replace('%', '%%'))
    return tpl


def apply_dir_update(app_dir, new_dir, exe_name, pid=0):
    """写 update_dir.cmd 并启动（隐藏窗口），返回 cmd 路径。调用后应立即退出本进程。"""
    app_dir = os.path.abspath(app_dir)
    cmd_path = os.path.join(app_dir, 'update_dir.cmd')
    body = build_dir_update_cmd(app_dir, new_dir, exe_name, pid)
    try:
        with open(cmd_path, 'w', encoding='mbcs', newline='') as f:
            f.write(body)
    except Exception:
        with open(cmd_path, 'w', encoding='gbk', errors='replace', newline='') as f:
            f.write(body)
    try:
        # 只隐藏控制台，不用 DETACHED_PROCESS（部分 Windows 环境下分离进程会让
        # 后续的 start 起不来或拿不到窗口）。CREATE_NO_WINDOW 已足够隐蔽。
        flags = 0
        if os.name == 'nt':
            flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        subprocess.Popen(['cmd', '/c', cmd_path], cwd=app_dir,
                         creationflags=flags, close_fds=True)
    except Exception as e:
        raise UpdateError('无法启动目录更新脚本：%s' % e)
    return cmd_path
