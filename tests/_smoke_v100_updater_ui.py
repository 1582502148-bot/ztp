# -*- coding: utf-8 -*-
"""v1.0.0 冒烟：界面去框/斑马纹 + 版本入口与在线更新 + 脚本 IP 一致性。

三段：
  S1 静态断言（样式配置、方法齐备、纯 CRLF）
  S2 updater 纯函数（版本比较 / 资产选择 / exe 粗校验 / 替换脚本内容）
  S3 真实例化（样式生效值、斑马纹行为、IP 来源、meta 读写与变更确认）
"""
import io
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tkinter as tk
from tkinter import ttk

import ztp_integrated_tool as zit
import updater

PASS = []
FAIL = []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, (' | ' + str(detail)) if detail else ''))


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = io.open(os.path.join(ROOT, 'ztp_integrated_tool.py'), encoding='utf-8', newline='').read()
USRC = io.open(os.path.join(ROOT, 'updater.py'), encoding='utf-8', newline='').read()
# v2 起部署预检判定搬到 deploy_preflight.py（主程序只剩收集上下文）
PRE_SRC = io.open(os.path.join(ROOT, 'deploy_preflight.py'), encoding='utf-8', newline='').read()

# ---------------------------------------------------------------- S1 静态断言
check('S1 版本常量存在且为 x.y.z',
      bool(re.search(r'APP_VERSION = "(\d+\.\d+\.\d+)"', SRC)),
      re.search(r'APP_VERSION = "([\d.]+)"', SRC).group(1))
check('S1 仓库常量', 'APP_REPO = "1582502148-bot/ztp"' in SRC)
check('S1 旧硬编码版本标签已移除', 'text="v1.0 · 小范"' not in SRC)
check('S1 侧边栏版本入口读常量', 'text="v%s · 小范" % APP_VERSION' in SRC)
check('S1 菜单有「检查更新」', 'label="检查更新", command=lambda: self._check_update(manual=True)' in SRC)
check('S1 窗口标题带版本', 'self.root.title("ZTP 综合工具 v%s" % APP_VERSION)' in SRC)
check('S1 启动静默检查更新', 'root.after(6000, lambda: app._check_update(manual=False))' in SRC)
check('S1 关于框读常量', 'about_text % (APP_VERSION, APP_VERSION)' in SRC)

check('S1 Treeview 去外框', "borderwidth=0, relief='flat', bordercolor=c['panel']" in SRC)
check('S1 表头三色刷成表头底',
      "lightcolor=c['head_bg'], darkcolor=c['head_bg']" in SRC)
check('S1 表头 border 元素已摘除', "st.layout('Treeview.Heading', [" in SRC)
check('S1 表头行高改 30', 'rowheight=30' in SRC and 'rowheight=32' not in SRC)
check('S1 LabelFrame 去框',
      "darkcolor=c['app_bg'], borderwidth=0, relief='flat')" in SRC)
check('S1 ZTPText 类存在', 'class ZTPText(scrolledtext.ScrolledText):' in SRC)
check('S1 文本框全部换 ZTPText', SRC.count('ZTPText(') == 13)  # 12 处调用点 + 1 处类定义
check('S1 未残留 ScrolledText 直调', 'scrolledtext.ScrolledText(' not in SRC)
check('S1 enable_zebra 定义', 'def enable_zebra(tree, respect_tags=()):' in SRC)
check('S1 enable_zebra 覆盖 7 张表', SRC.count('enable_zebra(') == 8)  # 1 定义 + 7 调用
check('S1 回采表斑马纹让位自定义底色', "respect_tags=('cred_manual'" in SRC)
check('S1 页面级滚动条按需显隐', 'def _sync_page_scrollbar(_e=None):' in SRC)

check('S1 IP 来源方法', 'def _tftp_server_ip_with_source(self):' in SRC)
check('S1 IP 三级来源表', '_TFTP_IP_SOURCES = (' in SRC)
check('S1 meta 读写方法',
      all(('def %s(self' % m) in SRC for m in
          ('_script_meta_path', '_read_script_meta', '_write_script_meta')))
check('S1 IP 变更确认方法', 'def _confirm_script_ip(self, server_ip, kind):' in SRC)
check('S1 引导脚本已接入确认+meta',
      '_confirm_script_ip(server_ip, "引导脚本")' in SRC
      and '"引导脚本")' in SRC)
check('S1 统一脚本已接入 meta', 'self._write_script_meta(server_ip, content, "统一脚本")' in SRC)
check('S1 预检带 IP 一致性提示', '请重新生成脚本' in PRE_SRC)
check('S1 更新三方法齐备',
      all(('def %s(' % m) in SRC for m in
          ('_check_update', '_download_update', '_update_restart', '_update_failed')))
check('S1 无裸 LF（纯 CRLF）', SRC.count('\n') == SRC.count('\r\n'))
check('S1 updater.py 无裸 LF', USRC.count('\n') == USRC.count('\r\n'))

# ---------------------------------------------------------------- S2 updater 纯函数
check('S2 parse_version v1.0.1', updater.parse_version('v1.0.1') == (1, 0, 1))
check('S2 parse_version 无数字', updater.parse_version('latest') == ())
check('S2 normalize_tag', updater.normalize_tag('v1.0.1') == '1.0.1'
      and updater.normalize_tag('1.0.1') == '1.0.1')
check('S2 is_newer 高版本 True', updater.is_newer('1.0.1', '1.0.0') is True)
check('S2 is_newer 同版本 False', updater.is_newer('v1.0.0', '1.0.0') is False)
check('S2 is_newer 低版本 False', updater.is_newer('1.0', '1.0.1') is False)
check('S2 is_newer 多位比较', updater.is_newer('1.10.0', '1.9.9') is True)
check('S2 is_newer 空标签 False', updater.is_newer('', '1.0.0') is False)

_assets = [
    {'name': 'notes.txt', 'size': 10, 'browser_download_url': 'u0'},
    {'name': 'ZTP_Integrated_Tool.exe', 'size': 900, 'browser_download_url': 'u1'},
    {'name': 'ZTP_Setup.exe', 'size': 1200, 'browser_download_url': 'u2'},
]
name, url = updater.pick_exe_asset(_assets)
check('S2 资产挑最大 exe', name == 'ZTP_Setup.exe' and url == 'u2', (name, url))
check('S2 无 exe 资产返回 None', updater.pick_exe_asset([{'name': 'a.zip'}]) == (None, None))

_tmp = tempfile.mkdtemp(prefix='ztp_v100_smoke_')
try:
    exe_ok = os.path.join(_tmp, 'ok.exe')
    with open(exe_ok, 'wb') as f:
        f.write(b'MZ' + b'\0' * 4096)
    check('S2 verify_new_exe 认 PE 头', updater.verify_new_exe(exe_ok, min_size=1024) is True)
    exe_bad = os.path.join(_tmp, 'bad.exe')
    with open(exe_bad, 'wb') as f:
        f.write(b'<html>' + b'\0' * 4096)
    check('S2 verify_new_exe 拦 HTML', updater.verify_new_exe(exe_bad, min_size=1024) is False)
    check('S2 verify_new_exe 拦过小文件', updater.verify_new_exe(exe_ok, min_size=1 << 20) is False)

    cmd_txt = updater.build_update_cmd(r'C:\A B\ZTP.exe', r'C:\A B\ZTP.exe.new', 4321)
    check('S2 替换脚本含目标路径', 'set "T=C:\\A B\\ZTP.exe"' in cmd_txt)
    check('S2 替换脚本等进程退出', 'tasklist /fi "PID eq %P%"' in cmd_txt
          and 'set "P=4321"' in cmd_txt)
    check('S2 替换脚本有回滚分支', 'if not exist "%T%" (' in cmd_txt)
    check('S2 替换脚本自删', '(goto) 2>nul & del /f /q "%~f0"' in cmd_txt)
    check('S2 替换脚本启动新 exe', 'start "" "%T%"' in cmd_txt)
    check('S2 源码模式 current_exe 为 None', updater.current_exe() is None)
finally:
    shutil.rmtree(_tmp, ignore_errors=True)

# ---------------------------------------------------------------- S3 真实例化
root = tk.Tk()
root.withdraw()
app = zit.ZTPIntegratedTool(root)
check('S3 主程序实例化 OK', app is not None)
check('S3 模块版本与源码常量一致',
      zit.APP_VERSION == re.search(r'APP_VERSION = "([\d.]+)"', SRC).group(1),
      (zit.APP_VERSION,))
check('S3 侧边栏版本入口已建', getattr(app, '_update_link', None) is not None
      and app._update_link.cget('text') == '检查更新')

st = ttk.Style(root)


def _int_opt(style, opt):
    """lookup 返回 0 时不能用 `or` 兜底（0 是假值），否则永远判失败。"""
    v = st.lookup(style, opt)
    try:
        return int(str(v).strip())
    except Exception:
        return None


check('S3 Treeview borderwidth 生效为 0', _int_opt('Treeview', 'borderwidth') == 0,
      repr(st.lookup('Treeview', 'borderwidth')))
check('S3 TLabelframe borderwidth 生效为 0', _int_opt('TLabelframe', 'borderwidth') == 0,
      repr(st.lookup('TLabelframe', 'borderwidth')))
check('S3 表头布局无 border 元素',
      'Treeheading.border' not in ' '.join(map(str, st.layout('Treeview.Heading'))),
      st.layout('Treeview.Heading'))

# ---- 斑马纹行为
tv = ttk.Treeview(root, columns=('a',), show='headings')
zit.enable_zebra(tv)
for i in range(4):
    tv.insert('', 'end', iid='r%d' % i, values=(i,))
root.update_idletasks()


def _tags(t, iid):
    v = t.item(iid, 'tags')
    return tuple(v) if isinstance(v, (tuple, list)) else ((v,) if v else ())


check('S3 偶数行无斑马纹', 'zebra' not in _tags(tv, 'r0'), _tags(tv, 'r0'))
check('S3 奇数行有斑马纹', 'zebra' in _tags(tv, 'r1'), _tags(tv, 'r1'))
tv.delete('r0')
root.update_idletasks()
check('S3 删行后重排（r1 变首行去纹、r2 变其次行加纹）',
      'zebra' not in _tags(tv, 'r1') and 'zebra' in _tags(tv, 'r2'),
      (_tags(tv, 'r1'), _tags(tv, 'r2')))
tv2 = ttk.Treeview(root, columns=('a',), show='headings')
tv2.tag_configure('keep', background='#FFF3CD')
zit.enable_zebra(tv2, respect_tags=('keep',))
tv2.insert('', 'end', iid='k1', values=(1,), tags=('keep',))
tv2.insert('', 'end', iid='k2', values=(2,))
tv2.insert('', 'end', iid='k3', values=(3,))
root.update_idletasks()
check('S3 respect_tags 行不打斑马纹', 'zebra' not in _tags(tv2, 'k1'), _tags(tv2, 'k1'))
check('S3 respect_tags 不影响其它行', 'zebra' in _tags(tv2, 'k2'), _tags(tv2, 'k2'))

# ---- IP 来源（先清掉可能持久化的「手动网卡」，保证断言的是自动优先级链）
app.script_server_ip = ''
app.script_server_nic = ''
ip, src = app._tftp_server_ip_with_source()
check('S3 IP 来源二元组', isinstance(ip, str) and ip and isinstance(src, str) and src, (ip, src))
check('S3 _get_tftp_server_ip 与来源一致', app._get_tftp_server_ip() == ip)
app.dhcp_tftp_var = tk.StringVar(value='10.9.9.9')
app.dhcp_server_ip_var = tk.StringVar(value='10.1.1.1')
check('S3 option66 优先于本机 IP', app._tftp_server_ip_with_source()[0] == '10.9.9.9',
      app._tftp_server_ip_with_source())
check('S3 来源文案含 option66', 'option66' in app._tftp_server_ip_with_source()[1])
app.dhcp_tftp_var = tk.StringVar(value='')
check('S3 option66 空则回退本机 IP', app._tftp_server_ip_with_source()[0] == '10.1.1.1',
      app._tftp_server_ip_with_source())

# ---- meta 读写 + IP 变更确认
tmp2 = tempfile.mkdtemp(prefix='ztp_v100_meta_')
old_root_dir = app.tftp_root_dir
old_ask = zit.messagebox.askyesno
try:
    app.tftp_root_dir = tmp2
    check('S3 无 meta 时读取为空', app._read_script_meta() == {})
    app._write_script_meta('10.0.0.1', 'print(1)', '测试脚本')
    meta_path = app._script_meta_path()
    check('S3 meta 文件已落 scripts/',
          os.path.isfile(meta_path) and os.path.basename(meta_path) == '.ztp_script.meta.json')
    m = app._read_script_meta()
    check('S3 meta 记录 IP/类型/时间',
          m.get('server_ip') == '10.0.0.1' and m.get('kind') == '测试脚本'
          and len(m.get('sha1') or '') == 40 and m.get('generated_at'), m)
    check('S3 IP 未变时不打扰', app._confirm_script_ip('10.0.0.1', '测试') is True)

    asked = {'n': 0}

    def _no(*a, **k):
        asked['n'] += 1
        return False
    zit.messagebox.askyesno = _no
    check('S3 IP 变了且选「否」→ 放弃生成', app._confirm_script_ip('10.0.0.2', '测试') is False)
    check('S3 确实弹了二次确认', asked['n'] == 1, asked['n'])
finally:
    zit.messagebox.askyesno = old_ask
    app.tftp_root_dir = old_root_dir
    shutil.rmtree(tmp2, ignore_errors=True)

root.destroy()

print()
if FAIL:
    print('FAIL %d 项: %s' % (len(FAIL), FAIL))
    sys.exit(1)
print('ALL PASS v1.0.0 冒烟（%d 项）' % len(PASS))
