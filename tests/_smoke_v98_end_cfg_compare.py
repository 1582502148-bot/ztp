# -*- coding: utf-8 -*-
"""v9.8 冒烟：下发配置解析必须认 end_<SN>.cfg（设备拉走后 {SN}.cfg 已被重命名消失）。

背景（真机）：设备经 TFTP 拉走配置，服务器执行 os.rename -> end_<SN>.cfg，
磁盘上不再有 {SN}.cfg。比对/凭据提取/IP候选若只认 {SN}.cfg，
设备一开局就变成「未找到下发配置」→ 比对全量漏刷（假故障）。

验证范围：
  ① 八种磁盘状态下的解析结果（end_ 独占 / 原名独占 / 两者并存 mtime 新旧 / .txt / 无 config_file / 已 end_ 前缀 / 全无）
  ② 端到端比对：end_ 文件 vs dis cur 回显，不再出现「未找到下发配置」
  ③ 引擎指纹 _config_fingerprint 在 end_ 场景非 None（幂等跳过依赖它）
  ④ 凭据提取 _recall_extract_creds_from_cfg 能读 end_ 文件
  ⑤ 设备表「配置文件」列显示磁盘真实文件名（end_ 前缀可见）
  ⑥ 源码静态：唯一入口，没有旁路的 {SN}.cfg 硬拼
"""
import os, sys, types, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import ztp_recall
import auto_recall
from ztp_integrated_tool import ZTPIntegratedTool

FAILS = []
TOTAL = [0]


def check(label, cond, detail=''):
    TOTAL[0] += 1
    ok = bool(cond)
    if not ok:
        FAILS.append(label)
    print(('  ✅ ' if ok else '  ❌ ') + label + ((': ' + detail) if detail else ''))
    return ok


SN = '219801A0WJ820BE0000F'
tmp = tempfile.mkdtemp(prefix='ztp_v98_')
cfg_dir = os.path.join(tmp, 'configuration')
os.makedirs(cfg_dir, exist_ok=True)

def _mk_app(devices=None):
    """轻量宿主替身：只提供 _recall_resolve_config 需要的 tftp_root_dir + 方法本体。"""
    o = types.SimpleNamespace(tftp_root_dir=tmp, devices=devices or {},
                              recall_ips={}, recall_creds={})
    o._recall_resolve_config = lambda dev: ZTPIntegratedTool._recall_resolve_config(o, dev)
    return o


app = _mk_app()
resolve = app._recall_resolve_config

CFG_BODY = (
    'sysname SW-TEST\n'
    'local-user admin class manage\n'
    ' password simple h3c@123.com\n'
    ' service-type ssh\n'
    ' authorization-attribute user-role network-admin\n'
    'interface Vlan-interface 1\n'
    ' ip address 192.168.253.2 24\n'
)


def write(name, body=CFG_BODY, mtime=None):
    p = os.path.join(cfg_dir, name)
    with open(p, 'w', encoding='utf-8') as f:
        f.write(body)
    if mtime is not None:
        os.utime(p, (mtime, mtime))
    return p


def clear():
    for f in os.listdir(cfg_dir):
        os.remove(os.path.join(cfg_dir, f))


print('== ① 八种磁盘状态 ==')
# A. 只有 end_<SN>.cfg（真机开局后的常态）
clear(); write('end_%s.cfg' % SN, mtime=1000)
r = resolve({'sn': SN, 'config_file': '%s.cfg' % SN})
check('A 仅 end_<SN>.cfg（开局后常态）→ 命中 end_', r and os.path.basename(r) == 'end_%s.cfg' % SN, str(r))

# B. 只有 <SN>.cfg（未开局 / 手动回采）
clear(); write('%s.cfg' % SN, mtime=1000)
r = resolve({'sn': SN, 'config_file': '%s.cfg' % SN})
check('B 仅 <SN>.cfg（未开局）→ 命中原名', r and os.path.basename(r) == '%s.cfg' % SN, str(r))

# C. 两者并存，end_ 更新（第一轮开局后用户没动）
clear(); write('%s.cfg' % SN, mtime=1000); write('end_%s.cfg' % SN, mtime=2000)
r = resolve({'sn': SN, 'config_file': '%s.cfg' % SN})
check('C 并存且 end_ 更新 → 取 end_', r and os.path.basename(r) == 'end_%s.cfg' % SN, str(r))

# D. 两者并存，原名更新（第二轮开局：end_ 已存在时 TFTP 跳过重命名，新配置以原名留在磁盘）
clear(); write('end_%s.cfg' % SN, mtime=1000); write('%s.cfg' % SN, mtime=2000)
r = resolve({'sn': SN, 'config_file': '%s.cfg' % SN})
check('D 并存且原名更新（第二轮新配置）→ 取原名', r and os.path.basename(r) == '%s.cfg' % SN, str(r))

# E. config_file 为空，靠 SN 兜底
clear(); write('end_%s.cfg' % SN, mtime=1000)
r = resolve({'sn': SN, 'config_file': ''})
check('E config_file 空 + 仅有 end_ → 靠 SN 命中', r and os.path.basename(r) == 'end_%s.cfg' % SN, str(r))

# F. config_file 本身就是 end_ 前缀（不产生 end_end_）
clear(); write('end_%s.cfg' % SN, mtime=1000)
r = resolve({'sn': SN, 'config_file': 'end_%s.cfg' % SN})
check('F config_file 已带 end_ 前缀 → 不拼 end_end_', r and os.path.basename(r) == 'end_%s.cfg' % SN, str(r))
check('F 未生成 end_end_ 文件', not os.path.exists(os.path.join(cfg_dir, 'end_end_%s.cfg' % SN)))

# G. .txt 扩展名
clear(); write('end_%s.txt' % SN, mtime=1000)
r = resolve({'sn': SN, 'config_file': '%s.txt' % SN})
check('G .txt 扩展也认 end_ 前缀', r and os.path.basename(r) == 'end_%s.txt' % SN, str(r))

# H. 全都没有
clear()
r = resolve({'sn': SN, 'config_file': '%s.cfg' % SN})
check('H 无配置 → None', r is None, str(r))

print('\n== ② 端到端比对：end_ 文件 vs dis cur 回显 ==')
clear(); write('end_%s.cfg' % SN, mtime=1000)
cfg_path = resolve({'sn': SN, 'config_file': '%s.cfg' % SN})
issued = ztp_recall.load_issued_config(cfg_path)
check('能 load_issued_config 到 end_ 配置', bool(issued.strip()), '%d 字符' % len(issued))

# 模拟设备回显：缺了 sysname 之外的两条配置，多了一条无关的
dis_cur = (
    'sysname SW-TEST\r\n'
    'interface Vlan-interface 1\r\n'
    ' ip address 192.168.253.2 24\r\n'
    'ntp-service unicast-server 1.1.1.1\r\n'
    'return\r\n'
)
cmp = ztp_recall.compare_configs(issued, dis_cur, expected_sysname='SW-TEST')
missing = cmp.get('missing', [])
extra_real = cmp.get('extra_real', [])
extra_noise = cmp.get('extra_interference', [])
check('比对能跑出 missing（local-user 段未刷）',
      any('local-user admin' in m for m in missing), str(missing)[:120])
# 设备自带项（ntp 等）由 _is_default_running_only 分级为「干扰项」，不进 extra_real → 不误报漏刷
check('设备自带项被分级为 extra_interference（不误报漏刷）',
      any('ntp-service' in e for e in extra_noise), str(extra_noise)[:120])
check('extra_real 为空（本次无真多余配置）', extra_real == [], str(extra_real))
check('下发 6 条 / 命中 3 条统计正常', cmp.get('matched_count') == 3, str(cmp.get('matched_count')))
check('比对源确认为 end_ 文件',
      cfg_path and os.path.basename(cfg_path) == 'end_%s.cfg' % SN)

print('\n== ③ 引擎指纹 _config_fingerprint（幂等跳过依赖它）==')
eng = object.__new__(auto_recall.AutoRecallEngine)
eng.app = _mk_app({'SW-1': {'sn': SN, 'config_file': '%s.cfg' % SN}})
clear(); write('end_%s.cfg' % SN, mtime=1000)
fp = eng._config_fingerprint({'sn': SN, 'config_file': '%s.cfg' % SN})
check('end_ 场景下指纹非 None（不再退化成「无配置」）', fp is not None, str(fp))

clear()
fp_none = eng._config_fingerprint({'sn': SN, 'config_file': '%s.cfg' % SN})
check('确实没有配置时指纹为 None', fp_none is None, str(fp_none))

print('\n== ④ 凭据提取走 end_ 文件 ==')
clear(); write('end_%s.cfg' % SN, mtime=1000)
fake = _mk_app({'SW-1': {'sn': SN, 'config_file': '%s.cfg' % SN}})
u, p, cp = ZTPIntegratedTool._recall_extract_creds_from_cfg(fake, 'SW-1')
check('从 end_ 文件取到明文账号密码', u == 'admin' and p == 'h3c@123.com', '({}, {}, {})'.format(u, p, cp))
check('返回路径带 end_ 前缀', cp and os.path.basename(cp).startswith('end_'), str(cp))

print('\n== ⑤ 设备表「配置文件」列显示磁盘真实名 ==')
with open(os.path.join(ROOT, 'ztp_integrated_tool.py'), 'r', encoding='utf-8') as f:
    content = f.read()
i = content.find('def _recall_build_tree(self):')
j = content.find('\n    def ', i + 10)
src_tree = content[i:j] if i >= 0 and j > 0 else ''
check('build_tree 用 _recall_resolve_config 取真实文件名', '_recall_resolve_config(dev)' in src_tree)
check('build_tree 回写列值 cfg', '_real_cfg' in src_tree and 'os.path.basename(_real_cfg)' in src_tree)

print('\n== ⑥ 唯一入口，无旁路硬拼 ==')
src_resolve = content[content.find('def _recall_resolve_config(self, dev):'):]
src_resolve = src_resolve[:src_resolve.find('\n    def _recall_save_outputs')]
check('解析函数说明里写明 end_ 重命名铁律', 'end_' in src_resolve and 'rename' in src_resolve)
# 其他比对路径必须都走 _recall_resolve_config
for fn in ('_recall_do_recall', '_recall_recompare', '_show_leak_popup'):
    k = content.find('def %s(self' % fn)
    seg = content[k:content.find('\n    def ', k + 10)] if k >= 0 else ''
    if seg:
        check('%s 走统一解析入口' % fn, '_recall_resolve_config' in seg)
eng_src = open(os.path.join(ROOT, 'auto_recall.py'), 'r', encoding='utf-8').read()
k = eng_src.find('def _recall_one(self')
seg = eng_src[k:eng_src.find('\n    def ', k + 10)]
check('引擎 _recall_one 走统一解析入口', '_recall_resolve_config' in seg)

print('\n== 总结 ==')
if FAILS:
    print('❌ 失败 %d 项: %s' % (len(FAILS), '; '.join(FAILS)))
    sys.exit(1)
print('✅ v9.8 end_ 配置解析全部通过（{} 项）'.format(TOTAL[0]))
