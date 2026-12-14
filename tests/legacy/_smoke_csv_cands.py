import sys, os, tempfile, csv
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ztp_integrated_tool as M

tmp = tempfile.mkdtemp()
export_path = os.path.join(tmp, 'out.csv')

M.filedialog.asksaveasfilename = lambda **k: export_path
M.filedialog.askopenfilename = lambda **k: ''
M.messagebox.showinfo = lambda *a, **k: None
M.messagebox.showerror = lambda *a, **k: None


class FakeVar:
    def __init__(self):
        self._v = ''
    def set(self, x):
        self._v = x
    def get(self):
        return self._v


# 为 SW-A（sn=SN111）准备一个含多个接口 IP 的下发 .cfg（按 SN 命名）
cfg_path = os.path.join(tmp, 'SN111.cfg')
with open(cfg_path, 'w', encoding='utf-8') as f:
    f.write(
        "sysname SW-A\n"
        "interface M-GigabitEthernet0/0/0\n"
        " ip address 12.0.0.1 255.255.255.0\n"
        "interface Vlan-interface1\n"
        " ip address 192.168.1.1 255.255.255.0\n"
    )

# 为 SW-B（sn=SN222）准备一个无 IP 的 .cfg
cfg_path_b = os.path.join(tmp, 'SN222.cfg')
with open(cfg_path_b, 'w', encoding='utf-8') as f:
    f.write("sysname SW-B\n")


class FakeSelf:
    def __init__(self):
        self.devices = {
            'SW-A': {'sn': 'SN111', 'model': 'S5130'},
            'SW-B': {'sn': 'SN222', 'model': 'S5560'},
        }
        self.recall_ips = {'SW-A': '12.0.0.1'}
        self.recall_creds = {}
        self.recall_cred_status = {}
        self.tftp_root_dir = tmp
        self.recall_status_var = FakeVar()
        self.recall_tree = None
    def _recall_save_config(self):
        pass
    def _recall_build_tree(self):
        pass
    def _recall_resolve_config(self, dev):
        sn = dev.get('sn')
        p = os.path.join(tmp, sn + '.cfg')
        return p if os.path.exists(p) else None


self = FakeSelf()
M.ZTPIntegratedTool._recall_export_csv(self)
assert os.path.exists(export_path), "export file not created"
with open(export_path, encoding='utf-8-sig') as f:
    rows = list(csv.reader(f))
assert rows[0][-1] == 'IP候选(分号分隔)', rows[0]
# SW-A 应有 2 个候选 IP
swa = [r for r in rows if r and r[0] == 'SW-A'][0]
assert '12.0.0.1' in swa[-1] and '192.168.1.1' in swa[-1], swa
assert swa[2] == '12.0.0.1', swa  # 管理IP 列仍是建议 IP
# SW-B 无 IP → 候选列为空
swb = [r for r in rows if r and r[0] == 'SW-B'][0]
assert swb[-1] == '', swb
print("EXPORT_CANDIDATES_OK A=", swa[-1], " B=", repr(swb[-1]))
print("ALL_SMOKE_CSV_CANDS_OK")
