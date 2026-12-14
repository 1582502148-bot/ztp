#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自动回采引擎的凭据提取接入冒烟（auto_recall + ztp_recall.extract_ssh_creds_from_cfg）。

不依赖网络，验证：
  1. 下发配置含明文密码 → 引擎从 cfg 提取，优先于全局
  2. 下发配置含 hash → 引擎跳过，回退到全局
  3. cred_extract=False → 引擎直接用全局，不读 cfg
  4. 设备级 recall_creds 覆盖 > 全局
  5. 缓存命中：同一台设备连续调用，第二次不重读文件
"""
import os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CFG_TPL = """\
local-user admin class manage
 password simple {pwd}
 service-type ssh
 authorization-attribute user-role network-admin
#
sysname SW-TEST
interface GE1/0/1
 port link-mode bridge
"""


class FakeApp:
    def __init__(self, devices, ips, creds=None):
        self.devices = devices
        self.recall_ips = ips
        self.recall_creds = creds or {}

    def _recall_resolve_config(self, dev):
        return dev.get('_cfg_path')


def make_dev(name, sn, cfg_path):
    return {'name': name, 'sn': sn, '_cfg_path': cfg_path}


def write_cfg(pwd):
    f = tempfile.NamedTemporaryFile(mode='w', suffix='.cfg',
                                     encoding='utf-8', delete=False)
    f.write(CFG_TPL.format(pwd=pwd))
    f.close()
    return f.name


def run_eng(app, cred_extract=True):
    from auto_recall import AutoRecallEngine
    eng = AutoRecallEngine(app)
    eng._cred_extract_enabled = cred_extract
    eng._user = 'global_user'
    eng._pwd = 'global_pwd'
    eng._port = 22
    eng._cmds = ['dis cur']
    return eng


def main():
    fails = 0
    # 1. cfg 优先于全局
    cfg = write_cfg('cfg_pwd_001')
    try:
        dev = make_dev('SW-A', 'SN001', cfg)
        app = FakeApp({'SW-A': dev}, {'SW-A': '10.0.0.1'})
        eng = run_eng(app)
        u, p, src = eng._creds_for('SW-A', 'SN001')
        print('[1] cfg优先: u={} p={} src={}'.format(u, p, src))
        if u != 'admin' or p != 'cfg_pwd_001' or src != '下发配置':
            print('   FAIL: 期望 admin/cfg_pwd_001/下发配置'); fails += 1
        else:
            print('   OK')
    finally:
        os.unlink(cfg)

    # 2. cfg 是 hash（不可逆）→ 回退全局
    cfg2 = tempfile.NamedTemporaryFile(mode='w', suffix='.cfg',
                                       encoding='utf-8', delete=False)
    cfg2.write("local-user admin class manage\n password hash $h$6$abc\n service-type ssh\n")
    cfg2.close()
    try:
        dev = make_dev('SW-B', 'SN002', cfg2.name)
        app = FakeApp({'SW-B': dev}, {'SW-B': '10.0.0.2'})
        eng = run_eng(app)
        u, p, src = eng._creds_for('SW-B', 'SN002')
        print('[2] cfg为hash: u={} p={} src={}'.format(u, p, src))
        if u != 'global_user' or p != 'global_pwd' or src != '全局':
            print('   FAIL: 期望回退到全局'); fails += 1
        else:
            print('   OK')
    finally:
        os.unlink(cfg2.name)

    # 3. cred_extract=False → 不读 cfg
    cfg3 = write_cfg('cfg_pwd_003')
    try:
        dev = make_dev('SW-C', 'SN003', cfg3)
        app = FakeApp({'SW-C': dev}, {'SW-C': '10.0.0.3'})
        eng = run_eng(app, cred_extract=False)
        u, p, src = eng._creds_for('SW-C', 'SN003')
        print('[3] 关闭提取: u={} p={} src={}'.format(u, p, src))
        if src != '全局':
            print('   FAIL: 关闭提取时应应全局'); fails += 1
        else:
            print('   OK')
    finally:
        os.unlink(cfg3)

    # 4. 设备级 recall_creds 覆盖 > 全局（注意：设备级在 cfg 提取之后判定；优先按 cfg → 设备级 → 全局）
    cfg4 = write_cfg('cfg_pwd_004')
    try:
        dev = make_dev('SW-D', 'SN004', cfg4)
        # 设备级凭据覆盖（cfg 有提取成功时不被设备级覆盖；按当前实现 cfg 优先）
        app = FakeApp({'SW-D': dev}, {'SW-D': '10.0.0.4'},
                      creds={'SW-D': {'user': 'device_user', 'pwd': 'device_pwd'}})
        eng = run_eng(app)
        u, p, src = eng._creds_for('SW-D', 'SN004')
        print('[4] cfg+设备级: u={} p={} src={}'.format(u, p, src))
        if src != '下发配置':
            print('   FAIL: 应取 cfg 优先'); fails += 1
        else:
            print('   OK')
    finally:
        os.unlink(cfg4)

    # 4b. cfg 提取失败 → 设备级凭据兜底
    cfg4b = tempfile.NamedTemporaryFile(mode='w', suffix='.cfg',
                                        encoding='utf-8', delete=False)
    cfg4b.write("sysname SW-D-no-creds\ninterface GE1/0/1\n")
    cfg4b.close()
    try:
        dev = make_dev('SW-Db', 'SN004b', cfg4b.name)
        app = FakeApp({'SW-Db': dev}, {'SW-Db': '10.0.0.4b'},
                      creds={'SW-Db': {'user': 'device_user', 'pwd': 'device_pwd'}})
        eng = run_eng(app)
        u, p, src = eng._creds_for('SW-Db', 'SN004b')
        print('[4b] cfg无凭据+设备级: u={} p={} src={}'.format(u, p, src))
        if u != 'device_user' or p != 'device_pwd' or src != '设备级':
            print('   FAIL: 应回退到设备级'); fails += 1
        else:
            print('   OK')
    finally:
        os.unlink(cfg4b.name)

    # 5. 缓存命中：第二次调用前改 cfg 文件（mtime 变）→ 应重读；改 pwd 但 mtime 变则新值
    cfg5 = write_cfg('first_pwd')
    try:
        dev = make_dev('SW-E', 'SN005', cfg5)
        app = FakeApp({'SW-E': dev}, {'SW-E': '10.0.0.5'})
        eng = run_eng(app)
        u1, p1, src1 = eng._creds_for('SW-E', 'SN005')
        # 改文件内容 + mtime
        time.sleep(1.1)
        with open(cfg5, 'w', encoding='utf-8') as f:
            f.write(CFG_TPL.format(pwd='second_pwd'))
        u2, p2, src2 = eng._creds_for('SW-E', 'SN005')
        print('[5] mtime变化: u1={} p1={} src1={} → u2={} p2={} src2={}'.format(
            u1, p1, src1, u2, p2, src2))
        if p1 != 'first_pwd' or p2 != 'second_pwd':
            print('   FAIL: mtime 变化后应重读'); fails += 1
        else:
            print('   OK')
    finally:
        os.unlink(cfg5)

    if fails:
        print('FAILED: {}'.format(fails))
        sys.exit(1)
    print('ALL {} CASES PASSED'.format(6))


if __name__ == '__main__':
    main()