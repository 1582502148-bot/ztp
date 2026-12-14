"""无 Tk 冒烟：验证 _recall_export_leak_xlsx 导出漏刷清单 Excel。
monkeypatch messagebox 捕获提示；用临时目录写出并 read_xlsx_simple 回读校验。
"""
import sys, os, tempfile, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ztp_integrated_tool as M

tmp = tempfile.mkdtemp()

# 捕获 messagebox 调用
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
            'SW-WRONG': {'sn': 'SN-W', 'model': 'S5130'},
        }
        self.recall_ips = {'SW-A': '10.0.0.1', 'SW-B': '10.0.0.2', 'SW-FAIL': '10.0.0.9', 'SW-WRONG': '10.0.0.7'}
        self._recall_outcomes = [
            # SW-A 漏 2 条，且带 1 条真多余 + 1 条干扰项
            ('SW-A', {'error': None, 'compare': {'identity_ok': True,
                       'missing': ['vlan 10', 'interface LoopBack0'],
                       'extra_real': ['description to-be-removed'],
                       'extra_interference': ['some default line']}}),
            # SW-B 无漏刷
            ('SW-B', {'error': None, 'compare': {'identity_ok': True,
                       'missing': [], 'extra_real': [], 'extra_interference': []}}),
            # SW-FAIL 失败（不应进漏刷）
            ('SW-FAIL', {'error': '连接超时', 'compare': None}),
            # SW-WRONG 身份不符但带漏刷行（假差异，应进表但标 身份配对=否）
            ('SW-WRONG', {'error': None, 'compare': {'identity_ok': False,
                       'missing': ['vlan 99', 'interface LoopBack9'],
                       'extra_real': ['description ghost'],
                       'extra_interference': ['some default line']}}),
        ]

fake = FakeSelf()

# 1) 正常导出
M.ZTPIntegratedTool._recall_export_leak_xlsx(fake)
xlsx_files = [f for f in os.listdir(tmp) if f.startswith('recall_leak_') and f.endswith('.xlsx')]
assert xlsx_files, "应生成 recall_leak_*.xlsx"
path = os.path.join(tmp, xlsx_files[0])
headers, rows = M.read_xlsx_simple(path)
print("headers:", headers)
print("rows count:", len(rows))
assert headers == ["设备名称", "SN", "型号", "管理IP", "漏刷条数", "漏刷配置行", "真多余条数", "干扰项条数", "身份配对"], headers
# SW-A(2) + SW-WRONG(2) = 4 行漏刷
assert len(rows) == 4, rows
names = {r[0] for r in rows}
assert names == {'SW-A', 'SW-WRONG'}, names
# 每行的真多余/干扰项计数应一致（各 1）
for r in rows:
    assert int(r[6]) == 1, r   # 真多余条数
    assert int(r[7]) == 1, r   # 干扰项条数
# 身份配对列：SW-A=是，SW-WRONG=否
for r in rows:
    if r[0] == 'SW-A':
        assert r[8] == '是', r
    else:
        assert r[8] == '否', r
text = '\n'.join(str(r) for r in rows)
assert 'vlan 10' in text and 'interface LoopBack0' in text
assert 'vlan 99' in text and 'interface LoopBack9' in text
assert 'SW-FAIL' not in text and 'SW-B' not in text
# 身份不符提醒应出现
assert any(c[0] == 'info' and '身份不符' in c[2] for c in calls), calls
print("正常导出 OK:", xlsx_files[0])

# 2) 无漏刷场景
calls.clear()
fake2 = FakeSelf()
fake2._recall_outcomes = [
    ('SW-B', {'error': None, 'compare': {'identity_ok': True, 'missing': [], 'extra_real': [], 'extra_interference': []}}),
]
M.ZTPIntegratedTool._recall_export_leak_xlsx(fake2)
assert any(c[0] == 'info' and '无漏刷' in c[2] for c in calls), calls
print("无漏刷提示 OK")

# 3) 无结果场景
calls.clear()
fake3 = FakeSelf()
fake3._recall_outcomes = []
M.ZTPIntegratedTool._recall_export_leak_xlsx(fake3)
assert any(c[0] == 'info' and '暂无可导出' in c[2] for c in calls), calls
print("无结果提示 OK")

print("\nALL_SMOKE_LEAK_XLSX_OK")
