# -*- coding: utf-8 -*-
"""无 Tk 冒烟：验证新增的 Comware 7 默认运行独有行被正确归类为「干扰项」而非「真多余」。
同时确认：漏刷判定不受干扰项规则影响；真正的多余行仍进 extra_real。
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ztp_recall as R

# 下发配置（ZTP 下发件，不含 line vty / telnet / lldp 等系统默认块）
issued = "\n".join([
    "sysname SW-TEST",
    "vlan 100",
    "interface GigabitEthernet1/0/1",
    " port link-mode bridge",
    "ip address 10.0.0.1 255.255.255.0",
])

# 运行配置：在 issued 基础上，多出
#  - 系统默认行（应判为干扰项）：line vty 0 63 + 子命令、telnet server enable、lldp global enable、ftp server enable
#  - 一条真正的业务多余行（应判为真多余）：vlan 999
running = "\n".join([
    "sysname SW-TEST",
    "vlan 100",
    "interface GigabitEthernet1/0/1",
    " port link-mode bridge",
    "ip address 10.0.0.1 255.255.255.0",
    "line vty 0 63",
    " authentication-mode scheme",
    " user-role network-admin",
    "telnet server enable",
    "lldp global enable",
    "ftp server enable",
    "vlan 999",
])

r = R.compare_configs(issued, running, expected_sysname="SW-TEST")
print("identity_ok:", r['identity_ok'])
print("missing:", r['missing'])
print("extra_real:", r['extra_real'])
print("extra_interference:", r['extra_interference'])

# 1) 身份配对 OK，且下发行全部命中 -> 无漏刷
assert r['identity_ok'] is True, r
assert r['missing'] == [], r['missing']

# 2) 真正的业务多余行 vlan 999 进 extra_real
assert 'vlan 999' in r['extra_real'], r['extra_real']

# 3) 系统默认行应进 extra_interference（干扰项），不应进 extra_real
default_lines = ['line vty 0 63', 'telnet server enable', 'lldp global enable', 'ftp server enable']
for dl in default_lines:
    assert dl in r['extra_interference'], "应为干扰项却没出现: " + dl
    assert dl not in r['extra_real'], "不应是真多余: " + dl

# 4) line 块子命令 authentication-mode / user-role 也判为干扰项（不割裂）
assert 'authentication-mode scheme' in r['extra_interference'], r['extra_interference']
assert 'user-role network-admin' in r['extra_interference'], r['extra_interference']

# 5) 反向确认：这些默认行若同时出现在下发件里，则不被误判（matched，不进任何多余清单）
issued2 = issued + "\n" + "\n".join(default_lines)
r2 = R.compare_configs(issued2, running, expected_sysname="SW-TEST")
assert r2['extra_interference'] == ['vlan 999'] or 'vlan 999' in r2['extra_real'], r2
assert 'line vty 0 63' not in r2['extra_interference'], "下发件已有的默认行不应再判干扰项"
print("reverse-check OK:", r2['extra_interference'])

print("\nALL_SMOKE_INTERFERE_OK")
