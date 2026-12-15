# -*- coding: utf-8 -*-
"""v2 在线更新状态机：检查 Release → 下载并校验目录包 → 启动替换脚本。"""

import os
import shutil
import tempfile
import threading
import zipfile
from pathlib import PurePosixPath

import updater


EXE_NAME = 'ZTP_Tool.exe'


class UpdateManager(object):
    def __init__(self, current_version):
        self.current_version = current_version
        self._lock = threading.RLock()
        self._phase = 'idle'
        self._release = None
        self._has_update = False
        self._error = ''
        self._message = '尚未检查更新'
        self._done = 0
        self._total = 0
        self._work_dir = ''
        self._package_dir = ''
        self._worker = None

    def snapshot(self):
        with self._lock:
            percent = round(self._done * 100.0 / self._total, 1) if self._total else 0
            return {
                'ok': self._phase != 'error',
                'current_version': self.current_version,
                'can_apply': updater.current_app_dir() is not None,
                'phase': self._phase,
                'has_update': self._has_update,
                'release': dict(self._release) if self._release else None,
                'progress': {'done': self._done, 'total': self._total, 'percent': percent},
                'error': self._error,
                'message': self._message,
            }

    def _reject(self, message):
        data = self.snapshot()
        data.update({'ok': False, 'message': message, 'error': message})
        return data

    def check(self):
        with self._lock:
            if self._phase in ('checking', 'downloading', 'applying'):
                return self._reject('更新操作正在进行，请稍候')
            if self._phase == 'ready':
                return self.snapshot()
            self._phase = 'checking'
            self._release = None
            self._has_update = False
            self._error = ''
            self._message = '正在查询更新源（Gitee → GitHub）…'
            self._done = 0
            self._total = 0
        try:
            info = updater.fetch_latest_release_any(timeout=6)
            asset_name, asset_url = updater.pick_dir_asset(info.get('assets'))
            release = {
                'version': info.get('version') or '',
                'tag': info.get('tag') or '',
                'name': info.get('name') or '',
                'notes': (info.get('notes') or '')[:12000],
                'url': info.get('url') or '',
                'published_at': info.get('published_at') or '',
                'asset_name': asset_name or '',
                'asset_url': asset_url or '',
                'source': info.get('source') or 'GitHub',
            }
            has_update = updater.is_newer(release['version'], self.current_version)
        except Exception as e:
            with self._lock:
                self._phase = 'error'
                self._error = str(e)
                self._message = '检查更新失败'
            return self.snapshot()
        with self._lock:
            self._release = release
            self._has_update = has_update
            self._phase = 'available' if has_update else 'latest'
            self._message = ('发现新版本 v%s' % release['version']) if has_update else '当前已是最新版本'
        return self.snapshot()

    def start_download(self):
        with self._lock:
            if self._phase == 'downloading':
                return self.snapshot()
            if self._phase == 'ready':
                return self.snapshot()
            if updater.current_app_dir() is None:
                return self._reject('源码运行模式不能自动替换，请打开 Release 页面手动下载')
            if not self._release or not self._has_update:
                return self._reject('请先检查更新')
            if not self._release.get('asset_url'):
                return self._reject('该 Release 没有 v2 目录 zip 资产，请手动下载')
            self._phase = 'downloading'
            self._error = ''
            self._message = '正在下载更新包…'
            self._done = 0
            self._total = 0
            self._worker = threading.Thread(target=self._download_worker,
                                            args=(dict(self._release),),
                                            name='ztp-v2-update', daemon=True)
            self._worker.start()
        return self.snapshot()

    def _progress(self, done, total):
        with self._lock:
            self._done = done
            self._total = total

    def _download_worker(self, release):
        work_dir = tempfile.mkdtemp(prefix='ztp_v2_update_')
        zip_path = work_dir + '.zip'
        try:
            with self._lock:
                self._work_dir = work_dir
            updater.download_file(release['asset_url'], zip_path, progress=self._progress)
            self._extract_package(zip_path, work_dir)
            package_dir = self._find_package(work_dir)
            if package_dir != work_dir:
                for name in (EXE_NAME, '_internal'):
                    target = os.path.join(work_dir, name)
                    if os.path.exists(target):
                        raise updater.UpdateError('更新包目录结构冲突：%s' % name)
                    shutil.move(os.path.join(package_dir, name), target)
                package_dir = work_dir
            with self._lock:
                self._package_dir = package_dir
                self._phase = 'ready'
                self._message = '更新包已就绪，可以应用并重启'
        except Exception as e:
            shutil.rmtree(work_dir, ignore_errors=True)
            try:
                os.remove(zip_path)
            except OSError:
                pass
            with self._lock:
                self._work_dir = ''
                self._package_dir = ''
                self._phase = 'error'
                self._error = str(e)
                self._message = '下载或校验更新包失败'

    @staticmethod
    def _extract_package(zip_path, dest):
        if not zipfile.is_zipfile(zip_path):
            raise updater.UpdateError('下载到的文件不是有效 zip（可能被网络网关拦截）')
        with zipfile.ZipFile(zip_path) as zf:
            for item in zf.infolist():
                path = PurePosixPath(item.filename.replace('\\', '/'))
                if path.is_absolute() or '..' in path.parts or (
                        path.parts and path.parts[0].endswith(':')):
                    raise updater.UpdateError('更新包包含不安全路径：%s' % item.filename)
            zf.extractall(dest)
        os.remove(zip_path)

    @staticmethod
    def _find_package(root):
        for current, dirs, files in os.walk(root):
            if EXE_NAME not in files or '_internal' not in dirs:
                continue
            exe_path = os.path.join(current, EXE_NAME)
            if not updater.verify_new_exe(exe_path, min_size=65536):
                raise updater.UpdateError('更新包中的主程序不是有效 exe')
            return current
        raise updater.UpdateError('更新包缺少 %s 或 _internal 目录' % EXE_NAME)

    def apply(self):
        with self._lock:
            app_dir = updater.current_app_dir()
            if app_dir is None:
                return self._reject('源码运行模式不能自动替换')
            if self._phase != 'ready' or not self._package_dir:
                return self._reject('更新包尚未就绪')
            self._phase = 'applying'
            self._message = '正在准备目录替换…'
        try:
            updater.apply_dir_update(app_dir, self._package_dir, EXE_NAME, pid=os.getpid())
        except Exception as e:
            with self._lock:
                self._phase = 'ready'
                self._error = str(e)
                self._message = '启动更新脚本失败'
            return self._reject(str(e))
        data = self.snapshot()
        data.update({
            'ok': True,
            'requires_quit': True,
            'message': '更新脚本已启动；程序关闭后将替换目录并自动重启',
        })
        return data
