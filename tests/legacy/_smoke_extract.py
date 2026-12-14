# -*- coding: utf-8 -*-
"""冒烟：批量解析空字段不覆盖 + IP 候选建议 + 从下发配置提取流程（无 Tk 替身）。"""
import os
import re
import tempfile
import types
import ztp_recall
import ztp_integrated_tool as M


class FakeSelf:
    def __init__(self, devices):
        self.devices = devices
        self.recall_ips = {}
        self.recall_creds = {}
        self.recall_cred_status = {}
        self.recall_status_var = types.SimpleNamespace(set=lambda *a, **k: None)

    def _recall_looks_like_ip(self, s):
        return bool(re.match(r'^\d{1,3}(\.\d{1,3}){3}$', (s or '').strip()))

    _recall_pick_suggested_ip = M.ZTPIntegratedTool._recall_pick_suggested_ip


# 1) 空字段不覆盖：先预填 IP，再粘贴「设备名,,,密码」应只补密码
fs = FakeSelf({'SW-A': {'sn': 'A'}, 'SW-B': {'sn': 'B'}})
fs.recall_ips['SW-A'] = '10.0.0.1'
applied, nf = M.ZTPIntegratedTool._recall_parse_batch(fs, "SW-A,,,Cmb@2025\nSW-B,10.0.0.2,admin,Cmb@2025")
assert fs.recall_ips['SW-A'] == '10.0.0.1', fs.recall_ips      # IP 未被清空
assert fs.recall_creds['SW-A'] == {'user': '', 'pwd': 'Cmb@2025'}, fs.recall_creds
assert fs.recall_ips['SW-B'] == '10.0.0.2'
assert fs.recall_creds['SW-B'] == {'user': 'admin', 'pwd': 'Cmb@2025'}
assert applied == 2 and nf == [], (applied, nf)
print("空字段不覆盖 OK:", fs.recall_ips, fs.recall_creds)

# 2) 只补账号密码不碰 IP
fs2 = FakeSelf({'SW-C': {'sn': 'C'}})
fs2.recall_ips['SW-C'] = '192.168.1.1'
M.ZTPIntegratedTool._recall_parse_batch(fs2, "SW-C,,ops,Cmb@2025")
assert fs2.recall_ips['SW-C'] == '192.168.1.1'
assert fs2.recall_creds['SW-C'] == {'user': 'ops', 'pwd': 'Cmb@2025'}
print("只补账号密码 OK")

# 3) 制表符分隔 + 空格分隔
fs3 = FakeSelf({'SW-D': {'sn': 'D'}})
M.ZTPIntegratedTool._recall_parse_batch(fs3, "SW-D\t10.0.0.9\tadmin\tCmb@2025")
assert fs3.recall_ips['SW-D'] == '10.0.0.9'
assert fs3.recall_creds['SW-D'] == {'user': 'admin', 'pwd': 'Cmb@2025'}
print("制表符分隔 OK")

# 4) IP 候选建议优先级（M-GE/OOB > Vlan1 > LoopBack > 其他）
fs4 = FakeSelf({})
cands = [('Vlan-interface401', '21.0.0.1', '255.255.255.0'),
         ('M-GigabitEthernet0/0/0', '12.0.0.1', '255.255.255.0'),
         ('LoopBack1', '11.0.0.1', '255.255.255.255')]
picked = M.ZTPIntegratedTool._recall_pick_suggested_ip(fs4, cands)
assert picked == '12.0.0.1', picked
print("IP候选建议 OK:", picked)

# 5) 提取流程集成：临时 .cfg + monkeypatch resolve
fs5 = FakeSelf({'SW-E': {'sn': 'SN-E'}})
cfg = """
sysname SW-E
interface M-GigabitEthernet0/0/0
 ip address 12.9.9.9 255.255.255.0
local-user admin class manage
 password simple Cmb@2025
"""
tmp = tempfile.mkdtemp()
cfgpath = os.path.join(tmp, 'SN-E.cfg')
with open(cfgpath, 'w', encoding='utf-8') as f:
    f.write(cfg)
fs5._recall_resolve_config = lambda dev: cfgpath if dev.get('sn') == 'SN-E' else None
fs5._recall_save_config = lambda: None
fs5._recall_build_tree = lambda: None
M.ZTPIntegratedTool._recall_extract_from_configs(fs5)
assert fs5.recall_ips.get('SW-E') == '12.9.9.9', fs5.recall_ips
assert fs5.recall_creds['SW-E'] == {'user': 'admin', 'pwd': 'Cmb@2025'}, fs5.recall_creds
assert fs5.recall_cred_status['SW-E'] == 'ok'
print("提取流程 OK:", fs5.recall_ips, fs5.recall_creds)

# 6) cipher 设备标记 manual（需手动填）
fs6 = FakeSelf({'SW-F': {'sn': 'SN-F'}})
cfg2 = """
sysname SW-F
interface Vlan-interface1
 ip address 13.0.0.1 255.255.255.0
local-user admin class manage
 password cipher $c$HashedXYZ
"""
tmp2 = tempfile.mkdtemp()
cfgpath2 = os.path.join(tmp2, 'SN-F.cfg')
with open(cfgpath2, 'w', encoding='utf-8') as f:
    f.write(cfg2)
fs6._recall_resolve_config = lambda dev: cfgpath2 if dev.get('sn') == 'SN-F' else None
fs6._recall_save_config = lambda: None
fs6._recall_build_tree = lambda: None
M.ZTPIntegratedTool._recall_extract_from_configs(fs6)
assert fs6.recall_ips.get('SW-F') == '13.0.0.1', fs6.recall_ips
assert fs6.recall_cred_status['SW-F'] == 'manual', fs6.recall_cred_status
assert 'SW-F' not in fs6.recall_creds or not fs6.recall_creds['SW-F'].get('pwd')
print("cipher 标黄 OK:", fs6.recall_ips, fs6.recall_cred_status)

print("ALL_SMOKE_EXTRACT_OK")
