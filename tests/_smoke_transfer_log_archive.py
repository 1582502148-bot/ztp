# -*- coding: utf-8 -*-
"""smoke: 删除设备联动清理传输记录（归档 log + 删 end_*.cfg）

场景：
  A 归档指定 SN：主 log 只留其它 SN / 脚本 / 坏行；归档目录生成 <ts>_<SN>.log
  B 归档全部（None）：主 log 清空，归档目录含所有 SN
  C 坏行与 END_ 结果行保护：原样保留、不归档
  D 无扩展名（脚本路径）行：保留不归档
  E _restore_end_cfg_for_sn：各配置目录 end_<sn>.cfg 回滚为原名（不删除）
  F 主 log 不存在：安全返回 0
"""
import os
import sys
import json
import tempfile
import shutil

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import ztp_integrated_tool as app


def make_stub(root):
    class Stub(app.ZTPIntegratedTool):
        def __init__(self, root):
            self.tftp_root_dir = root
            self.config_dir = os.path.join(root, 'configuration')
            self._log = []
            os.makedirs(self.config_dir, exist_ok=True)
        def log_message(self, msg):
            self._log.append(msg)
    return Stub(root)


def write_log(root, lines):
    lp = os.path.join(root, 'logs', 'tftp_transfers.log')
    os.makedirs(os.path.dirname(lp), exist_ok=True)
    with open(lp, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    return lp


def read_log(root):
    lp = os.path.join(root, 'logs', 'tftp_transfers.log')
    if not os.path.isfile(lp):
        return []
    with open(lp, 'r', encoding='utf-8') as f:
        return [x for x in f.read().splitlines() if x.strip()]


def lines_with_sn(lines, sn):
    out = []
    for line in lines:
        try:
            rec = json.loads(line)
        except Exception:
            continue
        fn = str(rec.get('filename', ''))
        base = os.path.basename(fn).upper().replace(':', '').replace('-', '')
        if base.startswith('END_'):
            continue
        parts = base.rsplit('.', 1)
        if len(parts) == 2 and parts[0] == sn.upper():
            out.append(line)
    return out


def arc_files(root):
    d = os.path.join(root, 'logs', 'tftp_transfers_archive')
    if not os.path.isdir(d):
        return []
    return os.listdir(d)


def scenario_a_archive_specific_sn():
    root = tempfile.mkdtemp(prefix='arc_a_')
    try:
        stub = make_stub(root)
        lines = [
            json.dumps({'filename': '219801A0WJ820BE0000.cfg', 'status': '完成', 'timestamp': '2026-09-01 10:00:00'}),
            json.dumps({'filename': '219801A0WJ820BE0000.ipe', 'status': '完成', 'timestamp': '2026-09-01 10:01:00'}),
            json.dumps({'filename': '219801A4Q78266X1001C.cfg', 'status': '完成', 'timestamp': '2026-09-01 10:02:00'}),
        ]
        write_log(root, lines)
        n = stub._archive_transfer_log_for_sns(['219801A0WJ820BE0000'])
        assert n == 2, '应归档 2 条，实际 {}'.format(n)
        remain = read_log(root)
        assert lines_with_sn(remain, '219801A0WJ820BE0000') == [], '目标 SN 不应残留'
        assert len(lines_with_sn(remain, '219801A4Q78266X1001C')) == 1, '其它 SN 应保留'
        files = arc_files(root)
        assert any('219801A0WJ820BE0000' in f for f in files), '归档文件应含目标 SN: {}'.format(files)
        print('[PASS] A 指定 SN 归档：主 log 只留其它 SN，归档目录生成')
    finally:
        shutil.rmtree(root, ignore_errors=True)


def scenario_b_archive_all():
    root = tempfile.mkdtemp(prefix='arc_b_')
    try:
        stub = make_stub(root)
        lines = [
            json.dumps({'filename': 'AAA.cfg', 'status': '完成', 'timestamp': '2026-09-01 10:00:00'}),
            json.dumps({'filename': 'BBB.cfg', 'status': '完成', 'timestamp': '2026-09-01 10:01:00'}),
        ]
        write_log(root, lines)
        n = stub._archive_transfer_log_for_sns(None)
        assert n == 2, '全量归档应为 2 条，实际 {}'.format(n)
        assert read_log(root) == [], '主 log 应清空'
        assert len(arc_files(root)) >= 2, '归档目录应有 2 个 SN 文件'
        print('[PASS] B 全量归档（None）：主 log 清空，归档目录齐全')
    finally:
        shutil.rmtree(root, ignore_errors=True)


def scenario_c_bad_and_end_lines_protected():
    root = tempfile.mkdtemp(prefix='arc_c_')
    try:
        stub = make_stub(root)
        lines = [
            json.dumps({'filename': '219801A0WJ820BE0000.cfg', 'status': '完成', 'timestamp': '2026-09-01 10:00:00'}),
            'THIS IS NOT JSON',
            json.dumps({'filename': 'end_219801A0WJ820BE0000.cfg', 'status': '完成', 'timestamp': '2026-09-01 10:01:00'}),
        ]
        write_log(root, lines)
        n = stub._archive_transfer_log_for_sns(['219801A0WJ820BE0000'])
        assert n == 1, '坏行与 END_ 不应归档，应只归档 1 条，实际 {}'.format(n)
        remain = read_log(root)
        assert 'THIS IS NOT JSON' in remain, '坏行应原样保留'
        assert any('end_' in l for l in remain), 'END_ 结果行应保留在主 log'
        print('[PASS] C 坏行 + END_ 结果行保护：不归档、原样保留')
    finally:
        shutil.rmtree(root, ignore_errors=True)


def scenario_d_no_ext_line_kept():
    root = tempfile.mkdtemp(prefix='arc_d_')
    try:
        stub = make_stub(root)
        lines = [
            json.dumps({'filename': '219801A0WJ820BE0000.cfg', 'status': '完成', 'timestamp': '2026-09-01 10:00:00'}),
            json.dumps({'filename': 'scripts/ztp_script.py', 'status': '完成', 'timestamp': '2026-09-01 10:01:00'}),
        ]
        write_log(root, lines)
        n = stub._archive_transfer_log_for_sns(['219801A0WJ820BE0000'])
        assert n == 1, '脚本行不应归档，实际 {}'.format(n)
        remain = read_log(root)
        assert any('ztp_script' in l for l in remain), '脚本行应保留'
        print('[PASS] D 无扩展名/脚本行保护：保留不归档')
    finally:
        shutil.rmtree(root, ignore_errors=True)


def scenario_e_restore_end_cfg():
    """v9.8b：end_<原名>.cfg 是原始配置的唯一副本（os.rename 得来），
    清空标记 / 删除设备时必须**回滚为原名**而不是 os.remove，
    否则用户清一次标记配置源文件就永久丢失。"""
    root = tempfile.mkdtemp(prefix='arc_e_')
    try:
        stub = make_stub(root)
        for d in ('configuration', '配置文件', 'config'):
            os.makedirs(os.path.join(root, d), exist_ok=True)
            with open(os.path.join(root, d, 'end_219801A0WJ820BE0000.cfg'), 'w', encoding='utf-8') as f:
                f.write('# target config')
            with open(os.path.join(root, d, 'end_OTHER00000000000.cfg'), 'w', encoding='utf-8') as f:
                f.write('# t')
        n = stub._restore_end_cfg_for_sn('219801A0WJ820BE0000')
        assert n == 3, '三个目录各回滚 1 个，实际 {}'.format(n)
        for d in ('configuration', '配置文件', 'config'):
            # 核心断言：内容必须还在（不能丢）
            restored = os.path.join(root, d, '219801A0WJ820BE0000.cfg')
            assert os.path.isfile(restored), '应回滚成原名: {}'.format(d)
            with open(restored, encoding='utf-8') as f:
                assert f.read() == '# target config', '回滚后内容必须原样保留: {}'.format(d)
            assert not os.path.isfile(os.path.join(root, d, 'end_219801A0WJ820BE0000.cfg')), 'end_ 副本不应残留: {}'.format(d)
            assert os.path.isfile(os.path.join(root, d, 'end_OTHER00000000000.cfg')), '其它 end 文件应保留: {}'.format(d)
        print('[PASS] E _restore_end_cfg_for_sn：回滚为原名且内容不丢，其它 SN 不受影响')
    finally:
        shutil.rmtree(root, ignore_errors=True)


def scenario_f_no_log_safe():
    root = tempfile.mkdtemp(prefix='arc_f_')
    try:
        stub = make_stub(root)
        assert stub._archive_transfer_log_for_sns(['X']) == 0, '无 log 应返回 0'
        assert stub._archive_transfer_log_for_sns(None) == 0, '无 log 全量应返回 0'
        print('[PASS] F 主 log 不存在：安全返回 0')
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main():
    scenario_a_archive_specific_sn()
    scenario_b_archive_all()
    scenario_c_bad_and_end_lines_protected()
    scenario_d_no_ext_line_kept()
    scenario_e_restore_end_cfg()
    scenario_f_no_log_safe()
    print('\n全部 6 场景 ALL PASSED')


if __name__ == '__main__':
    main()
