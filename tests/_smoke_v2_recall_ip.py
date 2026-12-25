# -*- coding: utf-8 -*-
"""验证回采「从下发配置提取管理IP」：接口分级 / 优先模式 / 端到端落盘。"""
import json
import os
import sys
import tempfile

sys.path.insert(0, r'e:\ZTP2\tftp_root')

from v2.backend.recall_manager import RecallManager

CFG_TEXT = """#
 sysname SW-1
#
interface Vlan-interface1
 ip address 10.10.10.1 255.255.255.0
#
interface Vlan-interface401
 ip address 10.40.1.1 255.255.255.0
#
interface M-GigabitEthernet0/0/0
 ip address 192.168.100.1 255.255.255.0
#
local-user admin class manage
 password simple Admin@123
 service-type ssh
 authorization-attribute user-role network-admin
#
line vty 0 63
 authentication-mode scheme
#
"""


class FakeState(object):
    def __init__(self, root):
        self.tftp_root = root
        self.config_dir = os.path.join(root, 'configuration')
        self.devices = {'SW-1': {'sn': 'SN0001', 'config_file': 'SN0001.cfg'}}


def main():
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, 'configuration'))
    with open(os.path.join(root, 'configuration', 'SN0001.cfg'), 'w', encoding='utf-8') as f:
        f.write(CFG_TEXT)

    st = FakeState(root)
    rm = RecallManager(st)

    # ① 接口分级
    cases = [
        ('M-GigabitEthernet0/0/0', 0),
        ('M-GE0/0/0', 0),
        ('OOB1/0/1', 0),
        ('Vlan-interface1', 1),
        ('Vlan-interface10', 3),      # 精确匹配：不能被 vlan-interface1 误吞
        ('Vlan-interface401', 3),
        ('LoopBack0', 2),
        ('GigabitEthernet1/0/1', 4),
    ]
    bad = [(n, rm._iface_tier(n), exp) for n, exp in cases if rm._iface_tier(n) != exp]
    print(('PASS' if not bad else 'FAIL') + ' ① 接口分级 | 错误项=%s' % bad)

    # ② 候选解析
    cands = rm._ip_candidates(os.path.join(root, 'configuration', 'SN0001.cfg'))
    print(('PASS' if len(cands) == 3 else 'FAIL') + ' ② 解析出 3 个三层口 | %s' % cands)

    # ③ 各优先模式挑选
    expect = {'auto': '192.168.100.1', 'mgt': '192.168.100.1',
              'vlan1': '10.10.10.1', 'vlan': '10.40.1.1',
              'loopback': '192.168.100.1'}  # 无 loopback → 回退默认
    got = {m: (rm._pick_ip(cands, m) or {}).get('ip') for m in expect}
    ok3 = got == expect
    print(('PASS' if ok3 else 'FAIL') + ' ③ 优先模式挑选 | %s' % got)

    # ④ 端到端：默认 auto 提取 → IP + 账号 + 密码都落盘
    res = rm.extract_creds('SW-1')
    saved = rm.load()
    ok4 = (res.get('ok') and saved['ips'].get('SW-1') == '192.168.100.1'
           and saved['creds']['SW-1']['user'] == 'admin'
           and saved['creds']['SW-1']['pwd'] == 'Admin@123')
    print(('PASS' if ok4 else 'FAIL') + ' ④ auto 端到端 | %s | ips=%s' % (res.get('message'), saved['ips']))

    # ⑤ 切换为 vlan1 后重提取，已填 IP 被覆盖并提示原值
    rm.update_settings({'ip_prefer': 'vlan1'})
    res5 = rm.extract_creds('SW-1')
    saved5 = rm.load()
    ok5 = (saved5['ips'].get('SW-1') == '10.10.10.1' and '原值' in res5.get('message', ''))
    print(('PASS' if ok5 else 'FAIL') + ' ⑤ 切换优先接口后覆盖 | %s | ip=%s'
          % (res5.get('message'), saved5['ips'].get('SW-1')))

    # ⑥ 设置持久化 + 非法值拒绝
    rm2 = RecallManager(FakeState(root))
    persisted = rm2.load().get('ip_prefer')
    rej = rm2.update_settings({'ip_prefer': 'bogus'})
    ok6 = persisted == 'vlan1' and rej.get('ok') is False
    print(('PASS' if ok6 else 'FAIL') + ' ⑥ 设置持久化=%s 非法值拒绝=%s' % (persisted, not rej.get('ok')))

    # ⑦ view 带出 ip_prefer
    v = rm2.view()
    print(('PASS' if v.get('ip_prefer') == 'vlan1' else 'FAIL') + ' ⑦ view.ip_prefer=%s' % v.get('ip_prefer'))

    # ⑧ 无三层口的配置 → 明确报「没有 IP 可提取」
    with open(os.path.join(root, 'configuration', 'SN0002.cfg'), 'w', encoding='utf-8') as f:
        f.write('#\n sysname SW-2\n#\n')
    st.devices['SW-2'] = {'sn': 'SN0002', 'config_file': 'SN0002.cfg'}
    res8 = rm.extract_creds('SW-2')
    ok8 = res8.get('ok') is False and '没有三层口' in res8.get('message', '')
    print(('PASS' if ok8 else 'FAIL') + ' ⑧ 无三层口 | %s' % res8.get('message'))


main()
