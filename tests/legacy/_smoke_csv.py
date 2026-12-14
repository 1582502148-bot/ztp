import sys, os, tempfile, csv
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ztp_integrated_tool as M

tmp = tempfile.mkdtemp()
export_path = os.path.join(tmp, 'out.csv')
import_csv_path = os.path.join(tmp, 'in.csv')
import2 = os.path.join(tmp, 'in2.csv')
import3 = os.path.join(tmp, 'in3.csv')

M.filedialog.asksaveasfilename = lambda **k: export_path
M.filedialog.askopenfilename = lambda **k: import_csv_path
M.messagebox.showinfo = lambda *a, **k: None
M.messagebox.showerror = lambda *a, **k: None


class FakeVar:
    def __init__(self):
        self._v = ''
    def set(self, x):
        self._v = x
    def get(self):
        return self._v


class FakeSelf:
    def __init__(self):
        self.devices = {
            'SW-A': {'sn': 'SN111', 'model': 'S5130'},
            'SW-B': {'sn': 'SN222', 'model': 'S5560'},
        }
        self.recall_ips = {'SW-A': '10.0.0.1'}
        self.recall_creds = {'SW-A': {'user': 'admin', 'pwd': 'P@ss1'}}
        self.recall_cred_status = {'SW-A': 'ok'}
        self.tftp_root_dir = tmp
        self.recall_status_var = FakeVar()
        self.recall_tree = None
        self._saved = False
        self._built = False
    def _recall_save_config(self):
        self._saved = True
    def _recall_build_tree(self):
        self._built = True
    def _recall_resolve_config(self, dev):
        return None


self = FakeSelf()

# 1) export
M.ZTPIntegratedTool._recall_export_csv(self)
assert os.path.exists(export_path), "export file not created"
with open(export_path, encoding='utf-8-sig') as f:
    rows = list(csv.reader(f))
assert rows[0][:5] == ['设备名称', 'SN', '管理IP', '用户名', '密码'], rows[0]
assert 'IP候选' in rows[0][5], rows[0]
assert rows[1][0] == 'SW-A' and rows[1][2] == '10.0.0.1' and rows[1][4] == 'P@ss1', rows[1]
print("EXPORT_OK rows=", len(rows))

# 2) prepare 5-col import csv (SW-A full, SW-B only ip)
with open(import_csv_path, 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f)
    w.writerow(['设备名称', 'SN', '管理IP', '用户名', '密码'])
    w.writerow(['SW-A', 'SN111', '10.0.0.9', 'admin', 'NEWPASS'])
    w.writerow(['SW-B', 'SN222', '10.0.0.2'])

# 3) prepare 2-col import csv (name, ip only)
with open(import2, 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f)
    w.writerow(['设备名称', '管理IP'])
    w.writerow(['SW-B', '10.0.0.2'])

# 4) prepare not-found import csv
with open(import3, 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f)
    w.writerow(['设备名称', '管理IP'])
    w.writerow(['UNKNOWN', '9.9.9.9'])

# import 5-col
self.recall_ips = {}; self.recall_creds = {}; self.recall_cred_status = {}
M.filedialog.askopenfilename = lambda **k: import_csv_path
M.ZTPIntegratedTool._recall_import_csv(self)
assert self.recall_ips.get('SW-A') == '10.0.0.9', self.recall_ips
assert self.recall_creds['SW-A']['pwd'] == 'NEWPASS', self.recall_creds
assert self.recall_cred_status['SW-A'] == 'ok'
print("IMPORT_5COL_OK", self.recall_ips, self.recall_creds)

# import 2-col (name, ip)
self.recall_ips = {}; self.recall_creds = {}; self.recall_cred_status = {}
M.filedialog.askopenfilename = lambda **k: import2
M.ZTPIntegratedTool._recall_import_csv(self)
assert self.recall_ips.get('SW-B') == '10.0.0.2', self.recall_ips
assert 'SW-B' not in self.recall_creds, "2-col import should not set creds when no pwd"
print("IMPORT_2COL_OK", self.recall_ips)

# import not-found
self.recall_ips = {}; self.recall_creds = {}; self.recall_cred_status = {}
M.filedialog.askopenfilename = lambda **k: import3
M.ZTPIntegratedTool._recall_import_csv(self)
assert self.recall_ips == {}, self.recall_ips
print("IMPORT_NOTFOUND_OK status=", self.recall_status_var.get())

print("ALL_SMOKE_CSV_OK")
