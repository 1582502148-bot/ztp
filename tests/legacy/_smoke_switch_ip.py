"""无 Tk 冒烟：验证回采 IP 候选提取与右键切换默认回采IP。
用 FakeSelf（recall_tree=None 让 build_tree 提前返回），monkeypatch _recall_resolve_config 返回临时 .cfg。
"""
import sys, os, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ztp_integrated_tool as M

tmp = tempfile.mkdtemp()
cfg_path = os.path.join(tmp, 'SN1.cfg')
with open(cfg_path, 'w', encoding='utf-8') as f:
    f.write(
        "sysname SW-A\n"
        "interface M-GigabitEthernet0/0/0\n"
        " ip address 12.0.0.1 255.255.255.0\n"
        "interface Vlan-interface1\n"
        " ip address 192.168.1.1 255.255.255.0\n"
    )

class FakeVar:
    def __init__(self): self._v=''
    def set(self, x): self._v = x
    def get(self): return self._v

class FakeSelf:
    def __init__(self):
        self.devices = {'SW-A': {'sn': 'SN1'}}
        self.recall_ips = {'SW-A': ''}
        self.recall_cred_status = {}
        self.recall_tree = None  # build_tree 提前返回
        self.recall_status_var = FakeVar()
        self._saved = False
    def _recall_resolve_config(self, dev):
        return cfg_path
    def _recall_save_config(self):
        self._saved = True
    def _recall_build_tree(self):
        pass

fake = FakeSelf()

# 1) 候选提取（无当前IP）→ 按 .cfg 接口顺序
cands = M.ZTPIntegratedTool._recall_get_ip_candidates(fake, 'SW-A')
assert cands == ['12.0.0.1', '192.168.1.1'], cands
print("候选提取 OK:", cands)

# 2) 当前IP不在候选中 → 前置
fake.recall_ips['SW-A'] = '9.9.9.9'
cands2 = M.ZTPIntegratedTool._recall_get_ip_candidates(fake, 'SW-A')
assert cands2 == ['9.9.9.9', '12.0.0.1', '192.168.1.1'], cands2
print("当前IP前置 OK:", cands2)

# 3) 当前IP已在候选中 → 不重复
fake.recall_ips['SW-A'] = '12.0.0.1'
cands3 = M.ZTPIntegratedTool._recall_get_ip_candidates(fake, 'SW-A')
assert cands3 == ['12.0.0.1', '192.168.1.1'], cands3
print("已在候选不重复 OK:", cands3)

# 4) 切换回采IP
M.ZTPIntegratedTool._recall_set_recall_ip(fake, 'SW-A', '192.168.1.1')
assert fake.recall_ips['SW-A'] == '192.168.1.1'
assert fake._saved is True
assert '192.168.1.1' in fake.recall_status_var.get()
print("切换IP OK:", fake.recall_status_var.get())

# 5) 方法存在性（右键handler/编辑弹窗签名正确）
assert hasattr(M.ZTPIntegratedTool, '_recall_on_right_click')
assert hasattr(M.ZTPIntegratedTool, '_recall_open_edit')
print("方法存在性 OK")

print("\nALL_SMOKE_SWITCH_IP_OK")
