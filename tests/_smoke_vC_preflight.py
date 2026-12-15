# -*- coding: utf-8 -*-
"""vC 冒烟：工作台一键部署预检。

静态断言 + 真实例化 + mock 场景（option66 回退假成功 / bootfile 错值 / TFTP 运行态 /
配置文件扫描）。破坏性操作（临时目录写文件）排在只读断言之后。
"""
import io
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tkinter as tk

import ztp_integrated_tool as zit

PASS = []
FAIL = []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, (' | ' + str(detail)) if detail else ''))


SRC = io.open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           'ztp_integrated_tool.py'), encoding='utf-8', newline='').read()
# v2 起 7 条判定搬到 deploy_preflight.py，文案断言改指实现模块
PRE_SRC = io.open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               'deploy_preflight.py'), encoding='utf-8', newline='').read()

# ---------------------------------------------------------------- 静态断言
check('静态：预检方法组存在',
      all('def %s(self' % m in SRC for m in
          ('_build_preflight_panel', 'run_deploy_preflight', '_udp_port_free',
           '_scan_device_cfg_files', '_scan_device_version_files', '_render_preflight_rows')))
check('静态：PREFLIGHT_BOOTFILE 常量', "PREFLIGHT_BOOTFILE = 'scripts/ztp_script.py'" in SRC)
check('静态：amber_deep 已定义', "'amber_deep': '#B45309'" in SRC)
check('静态：预检面板插入在下半区之前（pack 顺序）',
      0 < SRC.find('self._build_preflight_panel(page)') < SRC.find('# 下半区：仪表盘'))
check('静态：自动检测挂 after', 'self.root.after(250, self.run_deploy_preflight)' in SRC)
check('静态：问候语已改「部署概览」', 'text="部署概览"' in SRC
      and '晚上好，小范' not in SRC)
check('静态：option66 假成功提示在文案里', '假成功 404' in PRE_SRC)
check('静态：bootfile 提示在文案里', 'bootfile-name 必须与工具一致' in PRE_SRC)
check('静态：端口占用提示在文案里', '已被其他程序占用' in PRE_SRC)
check('静态：7 行占位', 'for _i in range(7):' in SRC)
check('静态：无裸 LF（纯 CRLF）', SRC.count('\n') == SRC.count('\r\n'))

# ---------------------------------------------------------------- 真实例化
root = tk.Tk()
root.withdraw()
app = zit.ZTPIntegratedTool(root)
check('主程序实例化 OK', app is not None)
check('预检面板 7 行已建', len(getattr(app, '_preflight_rows', [])) == 7)
check('汇总 var 存在且初值待检测', getattr(app, '_preflight_summary_var', None) is not None
      and app._preflight_summary_var.get() == '待检测')

# ---- 只读场景 1：真实环境直接跑一遍（不 mock），验证结构与汇总更新
app.run_deploy_preflight()
check('直接运行：汇总已更新（非待检测）', app._preflight_summary_var.get() != '待检测',
      app._preflight_summary_var.get())
texts = [t.cget('text') for _r, _d, t in app._preflight_rows]
check('直接运行：7 行全部有文字', all(t for t in texts), texts[:2])
check('直接运行：首行是 TFTP 服务项', 'TFTP' in texts[0], texts[0])
check('直接运行：末行是 DHCP 方案提示', 'DHCP' in texts[6], texts[6])

# ---- 只读场景 2：TFTP 运行态 mock
app.tftp_running = True
app.run_deploy_preflight()
check('mock TFTP 运行中：首行 ok', 'TFTP 服务运行中' in
      app._preflight_rows[0][2].cget('text'))
app.tftp_running = False

# ---- 只读场景 3：bootfile 错值 mock（走成员回退，var 未建时）
app.dhcp_bootfile_var = tk.StringVar(value='ztp_script.py')
app.run_deploy_preflight()
check('mock bootfile 错值：第 3 行 error 提示交换机 bootfile-name',
      'bootfile-name' in app._preflight_rows[2][2].cget('text'))

# ---- 只读场景 4：option66 回退假成功 mock
app.dhcp_tftp_var = tk.StringVar(value='')
app._get_tftp_server_ip = lambda: '192.168.1.10'
app.run_deploy_preflight()
check('mock option66 假成功：第 2 行 error 含 192.168.1.10',
      '192.168.1.10' in app._preflight_rows[1][2].cget('text'),
      app._preflight_rows[1][2].cget('text'))
del app._get_tftp_server_ip

# ---- 只读场景 5：UDP 端口探测（冷门空闲端口）
free = app._udp_port_free(6969)
check('UDP 探测空闲端口返回 True', free is True, repr(free))

# ---- 只读场景 6：版本文件扫描（真实 devices：AC 引用 WX2510H ipe）
miss = app._scan_device_version_files()
check('版本扫描返回列表（真实环境不炸）', isinstance(miss, list), miss)

# ---- 破坏性操作（临时目录）从这之后开始 ----
tmp = tempfile.mkdtemp(prefix='ztp_vC_smoke_')
cfg_dir = os.path.join(tmp, 'configuration')
ver_dir = os.path.join(tmp, 'version')
os.makedirs(cfg_dir)
os.makedirs(ver_dir)
old_root, old_vdir = app.tftp_root_dir, app.version_dir
try:
    app.tftp_root_dir = tmp
    app.version_dir = ver_dir
    app.devices = {'A': {'device_name': 'A', 'config_file': 'X.cfg', 'version_file': 'v.ipe'},
                   'B': {'device_name': 'B', 'config_file': '', 'version_file': ''}}

    m1, d1, t1 = app._scan_device_cfg_files()
    check('扫描：磁盘空 → A 缺失 / B 空配置缺失 / 总数 2',
          m1 == ['A', 'B'] and d1 == 0 and t1 == 2, (m1, d1, t1))

    # 写 end_ 留档 + 原名，验证兼容（铁律 1 的两种合法形态）
    io.open(os.path.join(cfg_dir, 'end_x.cfg'), 'w', encoding='utf-8').close()
    io.open(os.path.join(ver_dir, 'v.ipe'), 'w', encoding='utf-8').close()
    m2, d2, t2 = app._scan_device_cfg_files()
    check('扫描：A 走 end_x.cfg 留档（不再缺失）', m2 == ['B'] and d2 == 1 and t2 == 2, (m2, d2, t2))
    io.open(os.path.join(cfg_dir, 'Y.cfg'), 'w', encoding='utf-8').close()
    app.devices['B']['config_file'] = 'Y.cfg'
    m3, d3, t3 = app._scan_device_cfg_files()
    check('扫描：B 原名补齐后全通过', m3 == [] and d3 == 1 and t3 == 2, (m3, d3, t3))

    mv = app._scan_device_version_files()
    check('版本扫描：v.ipe 补齐后无缺失', mv == [], mv)

    app.run_deploy_preflight()
    texts = [t.cget('text') for _r, _d, t in app._preflight_rows]
    check('渲染：配置齐备行 ok', '配置文件齐备：2 台' in texts[4], texts[4])
    check('渲染：汇总显示全部通过或就绪（无缺失设备）',
          ('全部通过' in app._preflight_summary_var.get()
           or '建议关注' in app._preflight_summary_var.get()),
          app._preflight_summary_var.get())
finally:
    app.tftp_root_dir, app.version_dir = old_root, old_vdir
    app.devices = {}
    shutil.rmtree(tmp, ignore_errors=True)

root.destroy()

print()
if FAIL:
    print('FAIL %d 项: %s' % (len(FAIL), FAIL))
    sys.exit(1)
print('ALL PASS vC 部署预检冒烟（%d 项）' % len(PASS))
