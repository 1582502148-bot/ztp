"""无 Tk 冒烟：验证 _recall_export_summary_xlsx 导出每台一行对账汇总。
monkeypatch messagebox 捕获提示；用临时目录写出并 read_xlsx_simple 回读校验。
"""
import sys, os, tempfile, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ztp_integrated_tool as M

tmp = tempfile.mkdtemp()
calls = []
class FakeMB:
    @staticmethod
    def showinfo(title, msg):
        calls.append(('info', title, msg))
    @staticmethod
    def showerror(title, msg):
        calls.append(('error', title, msg))
    @staticmethod
    def showwarning(title, msg):
        calls.append(('warn', title, msg))
M.messagebox = FakeMB

class FakeSelf:
    def __init__(self):
        self.tftp_root_dir = tmp
        self.devices = {
            'SW-A': {'sn': 'SN-A', 'model': 'S5130'},
            'SW-B': {'sn': 'SN-B', 'model': 'S5560'},
            'SW-FAIL': {'sn': 'SN-F', 'model': 'S5130'},
            'SW-SKIP': {'sn': 'SN-S', 'model': 'S5130'},
        }
        self.recall_ips = {'SW-A': '10.0.0.1', 'SW-B': '10.0.0.2', 'SW-FAIL': '10.0.0.9', 'SW-SKIP': ''}
        self._recall_outcomes = [
            # SW-A 漏 2 条 + 1 真多余 + 1 干扰项，身份相符
            ('SW-A', {'error': None, 'truncated': False, 'compare': {'identity_ok': True,
                       'missing': ['vlan 10', 'interface LoopBack0'],
                       'extra_real': ['description x'], 'extra_interference': ['default line']}}),
            # SW-B 一致
            ('SW-B', {'error': None, 'truncated': False, 'compare': {'identity_ok': True,
                       'missing': [], 'extra_real': [], 'extra_interference': []}}),
            # SW-FAIL 失败
            ('SW-FAIL', {'error': '连接超时', 'compare': None}),
            # SW-SKIP 未配置管理IP（跳过）
            ('SW-SKIP', {'error': '未配置管理IP', 'compare': None}),
        ]

fake = FakeSelf()
M.ZTPIntegratedTool._recall_export_summary_xlsx(fake)
xlsx_files = [f for f in os.listdir(tmp) if f.startswith('recall_summary_') and f.endswith('.xlsx')]
assert xlsx_files, "应生成 recall_summary_*.xlsx"
path = os.path.join(tmp, xlsx_files[0])
headers, rows = M.read_xlsx_simple(path)
print("headers:", headers)
print("rows count:", len(rows))
assert headers == ["设备名称", "SN", "型号", "管理IP", "回采状态", "漏刷条数", "真多余条数", "干扰项条数", "身份配对"], headers
assert len(rows) == 4, rows

by_name = {r[0]: r for r in rows}
# SW-A
a = by_name['SW-A']
assert '漏刷2条' in a[4] and '真多余1条' in a[4], a[4]
assert int(a[5]) == 2 and int(a[6]) == 1 and int(a[7]) == 1, a
assert a[8] == '是', a
# SW-B 一致
b = by_name['SW-B']
assert a and b[4] == '一致', b[4]
assert int(b[5]) == 0, b
# SW-FAIL 失败
f = by_name['SW-FAIL']
assert f[4].startswith('失败'), f[4]
# SW-SKIP 跳过
s = by_name['SW-SKIP']
assert '跳过' in s[4], s[4]
# 身份配对列
assert b[8] == '是', b
print("正常导出 OK:", xlsx_files[0])

# 无结果场景
calls.clear()
fake2 = FakeSelf()
fake2._recall_outcomes = []
M.ZTPIntegratedTool._recall_export_summary_xlsx(fake2)
assert any(c[0] == 'info' and '暂无可导出' in c[2] for c in calls), calls
print("无结果提示 OK")

print("\nALL_SMOKE_SUMMARY_XLSX_OK")
