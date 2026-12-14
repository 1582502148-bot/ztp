# -*- coding: utf-8 -*-
"""临时冒烟：验证批量解析管理IP/账号密码（无需 Tk GUI）。"""
import re
import ztp_integrated_tool as M


class FakeSelf:
    def __init__(self, devices):
        self.devices = devices
        self.recall_ips = {}
        self.recall_creds = {}

    def _recall_looks_like_ip(self, s):
        return bool(re.match(r'^\d{1,3}(\.\d{1,3}){3}$', (s or '').strip()))


devices = {
    'SW-A': {'sn': 'SN001', 'model': 'S5130', 'config_file': 'SN001.cfg'},
    'SW-B': {'sn': 'SN002', 'model': 'S5130', 'config_file': 'SN002.cfg'},
    'SW-C': {'sn': 'SN003', 'model': 'S5560', 'config_file': 'SN003.cfg'},
}
fs = FakeSelf(devices)

# 1) 设备名,IP  2) 设备名,IP,用户,密码  3) 单列 IP（按列表顺序填首个空设备 SW-C）
text = """SW-A,192.168.1.11
SW-B,192.168.1.12,admin,Admin@123
10.0.0.5
"""
applied, not_found = M.ZTPIntegratedTool._recall_parse_batch(fs, text)
print("applied=", applied, "not_found=", not_found)
print("ips=", fs.recall_ips)
print("creds=", fs.recall_creds)

assert fs.recall_ips.get('SW-A') == '192.168.1.11', fs.recall_ips
assert fs.recall_ips.get('SW-B') == '192.168.1.12', fs.recall_ips
assert fs.recall_creds.get('SW-B') == {'user': 'admin', 'pwd': 'Admin@123'}, fs.recall_creds
# 单列 IP 落到首个空设备 SW-C
assert fs.recall_ips.get('SW-C') == '10.0.0.5', fs.recall_ips
assert applied == 3, applied
assert not_found == [], not_found

# 4) 设备名不匹配 → 进 not_found
fs2 = FakeSelf(devices)
applied2, nf2 = M.ZTPIntegratedTool._recall_parse_batch(fs2, "UNKNOWN,9.9.9.9")
assert applied2 == 0 and nf2 == ['UNKNOWN'], (applied2, nf2)

# 5) 制表符/分号分隔同样可用
fs3 = FakeSelf(devices)
applied3, nf3 = M.ZTPIntegratedTool._recall_parse_batch(fs3, "SW-A\t192.168.9.1;ops;Ops@1")
assert fs3.recall_ips['SW-A'] == '192.168.9.1', fs3.recall_ips
assert fs3.recall_creds['SW-A'] == {'user': 'ops', 'pwd': 'Ops@1'}, fs3.recall_creds
assert applied3 == 1 and nf3 == [], (applied3, nf3)

print("批量解析冒烟 OK")
