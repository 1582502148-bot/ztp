# -*- coding: utf-8 -*-
"""v2 第三刀冒烟：部署预检 7 项抽离（deploy_preflight.py 结构化 + v1 渲染不变）。

四段：
  S1 静态：模块存在/LF/无 tkinter、主程序改为收集上下文、文案未漂移
  S2 结构：7 条固定顺序、level 合法、actions 形状可用（v2 直接渲染按钮）
  S3 场景：TFTP 三态 / option66 假成功 / bootfile / 脚本缺失 / 设备表空 / 缺配置 / 缺版本 / DHCP
  S4 联动：主程序把结构化条目投影给原渲染器，7 行全部刷新（行为与抽离前一致）
"""
import io
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from deploy_preflight import (EXPECTED_BOOTFILE, LEVELS, PreflightContext, as_pairs,
                              run_preflight, udp_port_free)

PASS, FAIL = [], []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, (' | ' + str(detail)) if detail else ''))


def read_raw(p):
    return io.open(p, encoding='utf-8', newline='').read()


def by_id(report):
    return dict((r['id'], r) for r in report)


# ---------------------------------------------------------------- S1 静态
mod = os.path.join(ROOT, 'deploy_preflight.py')
check('S1 deploy_preflight.py 存在', os.path.isfile(mod))
mod_src = read_raw(mod)
check('S1 模块无 tkinter', not any(ln.strip().startswith(('import tkinter', 'from tkinter'))
                                for ln in mod_src.splitlines()))
check('S1 模块是 LF', mod_src.count('\r\n') == 0, 'CRLF=%d' % mod_src.count('\r\n'))

MAIN = read_raw(os.path.join(ROOT, 'ztp_integrated_tool.py'))
check('S1 主程序已引入预检模块', 'from deploy_preflight import' in MAIN)
check('S1 主程序只剩委托（无内联判定）',
      '假成功 404' not in MAIN and 'bootfile-name 必须与工具一致' not in MAIN)
check('S1 主程序保留渲染器与占位面板',
      'def _render_preflight_rows(self, results):' in MAIN and 'for _i in range(7):' in MAIN)
check('S1 主程序仍是纯 CRLF', MAIN.count('\n') == MAIN.count('\r\n'),
      'LF-only=%d' % (MAIN.count('\n') - MAIN.count('\r\n')))
check('S1 期望 bootfile 常量一致', "PREFLIGHT_BOOTFILE = 'scripts/ztp_script.py'" in MAIN
      and EXPECTED_BOOTFILE == 'scripts/ztp_script.py')

# ---------------------------------------------------------------- 公共夹具
tmp = tempfile.mkdtemp(prefix='v2_pre_')
CFG = os.path.join(tmp, 'configuration')
VER = os.path.join(tmp, 'version')
SCRIPTS = os.path.join(tmp, 'scripts')
for d in (CFG, VER, SCRIPTS):
    os.makedirs(d, exist_ok=True)


def ctx(**kw):
    """默认：服务全停、端口空闲、脚本与配置齐备，只改需要验证的字段。"""
    kw.setdefault('root_dir', tmp)
    kw.setdefault('config_dir', CFG)
    kw.setdefault('version_dir', VER)
    kw.setdefault('devices', {'A': {'device_name': 'A', 'config_file': 'SN1.cfg'}})
    kw.setdefault('tftp_running', False)
    kw.setdefault('tftp_port', 69)
    kw.setdefault('dhcp_running', False)
    kw.setdefault('option66', '192.168.1.9')
    kw.setdefault('bootfile', EXPECTED_BOOTFILE)
    kw.setdefault('script_server_ip', '192.168.1.9')
    kw.setdefault('port_probe', lambda _p: True)
    return PreflightContext(**kw)


try:
    open(os.path.join(SCRIPTS, 'ztp_script.py'), 'w').close()
    open(os.path.join(CFG, 'SN1.cfg'), 'w').close()

    # ------------------------------------------------------------ S2 结构
    rep = run_preflight(ctx())
    check('S2 固定 7 条', len(rep) == 7, len(rep))
    check('S2 顺序固定', [r['id'] for r in rep] ==
          ['tftp', 'option66', 'option67', 'boot_script', 'config_files', 'version_files', 'dhcp'],
          [r['id'] for r in rep])
    check('S2 level 全部合法', all(r['level'] in LEVELS for r in rep),
          [r['level'] for r in rep])
    check('S2 每条都有 actions 列表', all(isinstance(r['actions'], list) for r in rep))
    check('S2 as_pairs 可直接喂旧渲染器',
          as_pairs(rep) == [(r['level'], r['text']) for r in rep]
          and all(isinstance(p[0], str) and isinstance(p[1], str) for p in as_pairs(rep)))

    # ------------------------------------------------------------ S3 场景
    r = by_id(run_preflight(ctx(tftp_running=True)))
    check('S3 TFTP 运行中 → ok 且无动作', r['tftp']['level'] == 'ok' and r['tftp']['actions'] == [])

    r = by_id(run_preflight(ctx(port_probe=lambda _p: True)))
    check('S3 端口空闲 → warn +「立即启动」',
          r['tftp']['level'] == 'warn'
          and [a['kind'] for a in r['tftp']['actions']] == ['start_tftp'])

    r = by_id(run_preflight(ctx(port_probe=lambda _p: False)))
    check('S3 端口被占用 → error +「查看占用进程」',
          r['tftp']['level'] == 'error'
          and [a['kind'] for a in r['tftp']['actions']] == ['port_owner'])

    r = by_id(run_preflight(ctx(port_probe=lambda _p: None)))
    check('S3 探测失败 → warn +「立即启动」',
          r['tftp']['level'] == 'warn' and r['tftp']['actions'][0]['kind'] == 'start_tftp')

    r = by_id(run_preflight(ctx(option66='10.0.0.1')))
    check('S3 option66 已填 → ok', r['option66']['level'] == 'ok' and '10.0.0.1' in r['option66']['text'])

    r = by_id(run_preflight(ctx(option66='', script_server_ip='192.168.1.10')))
    check('S3 option66 空且回退 192.168.1.10 → error +「同步本机网卡 IP」',
          r['option66']['level'] == 'error'
          and '假成功 404' in r['option66']['text']
          and r['option66']['actions'][0]['kind'] == 'sync_nic_ip')

    r = by_id(run_preflight(ctx(option66='', script_server_ip='192.168.1.9')))
    check('S3 option66 空但本机地址可用 → ok', r['option66']['level'] == 'ok')

    r = by_id(run_preflight(ctx(option66='', script_server_ip='192.168.1.9',
                                script_meta_ip='192.168.1.10')))
    check('S3 脚本烤的 IP 与当前不一致 → 文案带提醒',
          '不一致，请重新生成脚本' in r['option66']['text'])

    r = by_id(run_preflight(ctx(bootfile='ztp_script.py')))
    check('S3 bootfile 错值 → error +「去 DHCP 页修改」',
          r['option67']['level'] == 'error'
          and r['option67']['actions'][0]['kind'] == 'open_dhcp_page')

    os.remove(os.path.join(SCRIPTS, 'ztp_script.py'))
    r = by_id(run_preflight(ctx()))
    check('S3 引导脚本缺失 → warn +「去生成脚本」',
          r['boot_script']['level'] == 'warn'
          and r['boot_script']['actions'][0]['kind'] == 'open_script_page')
    open(os.path.join(SCRIPTS, 'ztp_script.py'), 'w').close()

    r = by_id(run_preflight(ctx(devices={})))
    check('S3 设备表为空 → idle +「去设备页添加」',
          r['config_files']['level'] == 'idle'
          and r['config_files']['actions'][0]['kind'] == 'open_devices_page')

    os.remove(os.path.join(CFG, 'SN1.cfg'))
    r = by_id(run_preflight(ctx()))
    check('S3 配置缺失 → error + 两个直达动作',
          r['config_files']['level'] == 'error'
          and [a['kind'] for a in r['config_files']['actions']] == ['open_devices_page', 'open_config_dir'])
    open(os.path.join(CFG, 'SN1.cfg'), 'w').close()

    r = by_id(run_preflight(ctx()))
    check('S3 配置齐备 → ok +「打开 configuration」',
          r['config_files']['level'] == 'ok'
          and r['config_files']['actions'][0]['kind'] == 'open_config_dir')

    r = by_id(run_preflight(ctx(devices={'A': {'device_name': 'A', 'version_file': 'NOPE.ipe'}})))
    check('S3 版本缺失 → warn +「打开 version 目录」',
          r['version_files']['level'] == 'warn'
          and r['version_files']['actions'][0]['kind'] == 'open_version_dir')

    r = by_id(run_preflight(ctx(dhcp_running=True)))
    check('S3 内置 DHCP 运行中 → warn +「停止内置 DHCP」',
          r['dhcp']['level'] == 'warn' and r['dhcp']['actions'][0]['kind'] == 'stop_dhcp')
    r = by_id(run_preflight(ctx(dhcp_running=False)))
    check('S3 内置 DHCP 未启动 → idle +「启动 DHCP」',
          r['dhcp']['level'] == 'idle' and r['dhcp']['actions'][0]['kind'] == 'start_dhcp')

    check('S3 端口探测函数本身可用（冷门端口）', udp_port_free(6969) is True,
          repr(udp_port_free(6969)))

    # ------------------------------------------------------------ S4 主程序联动
    import tkinter as tk
    import ztp_integrated_tool as zit

    root = tk.Tk()
    root.withdraw()
    app = zit.ZTPIntegratedTool(root)
    check('S4 主程序实例化 OK', app is not None)
    check('S4 _udp_port_free 已委托', app._udp_port_free(6969) is True)

    seen = {}


    def fake_run(ctx_obj):
        seen['ctx'] = ctx_obj
        return [{'id': 'x', 'level': 'ok', 'text': 'SPY-%d' % i, 'actions': []} for i in range(7)]


    orig = zit.run_preflight
    zit.run_preflight = fake_run
    try:
        app.run_deploy_preflight()
        texts = [t.cget('text') for _r, _d, t in app._preflight_rows]
        check('S4 结构化条目已投影到 7 行', texts == ['SPY-%d' % i for i in range(7)], texts[:2])
        check('S4 汇总已刷新（非待检测）', app._preflight_summary_var.get() != '待检测',
              app._preflight_summary_var.get())
        c = seen.get('ctx')
        check('S4 上下文来自主程序真实状态',
              isinstance(c, PreflightContext)
              and c.root_dir == app.tftp_root_dir
              and c.expected_bootfile == app.PREFLIGHT_BOOTFILE
              and c.tftp_port == (app.tftp_port or 69)
              and callable(c.port_probe))
    finally:
        zit.run_preflight = orig

    app.run_deploy_preflight()      # 还原后跑真实判定，确认不炸
    texts = [t.cget('text') for _r, _d, t in app._preflight_rows]
    check('S4 真实判定 7 行全部有文字', all(texts), texts[:1])
    check('S4 首行 TFTP / 末行 DHCP 口径未变',
          'TFTP' in texts[0] and 'DHCP' in texts[6], (texts[0][:12], texts[6][:12]))
    root.destroy()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print('\n%d passed, %d failed' % (len(PASS), len(FAIL)))
sys.exit(1 if FAIL else 0)
