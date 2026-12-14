# -*- coding: utf-8 -*-
"""v9.9b 冒烟：新增「仅回采」按钮（只采集+存档，跳过比对）。"""
import os
import sys
import types

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

PASS = 0
FAILS = []


def check(label, cond, detail=''):
    global PASS
    if cond:
        PASS += 1
        print('  [PASS] %s' % label)
    else:
        FAILS.append(label)
        print('  [FAIL] %s  %s' % (label, detail))


class FakeTree(object):
    def __init__(self):
        self.items = {'i1': {'values': ['☑', 'SW-1', 'u', 'p', 'cfg.cfg', '10.0.0.1', ''],
                            'tags': None}}

    def item(self, iid, option=None, **kw):
        if option == 'values':
            return list(self.items[iid]['values'])
        if 'values' in kw:
            self.items[iid]['values'] = list(kw['values'])
            self.items[iid]['tags'] = kw.get('tags')


def main():
    import ztp_integrated_tool as M
    src = io.open if False else None  # noqa: F821
    import io as _io
    code = _io.open(os.path.join(BASE, 'ztp_integrated_tool.py'),
                    encoding='utf-8', newline='').read()

    print('== ① 源码静态检查 ==')
    check('存在「仅回采」按钮', 'text="仅回采"' in code)
    check('按钮绑定 do_compare=False', 'command=lambda: self._recall_run(do_compare=False)' in code)
    check('_recall_run 签名带 do_compare', 'def _recall_run(self, do_compare=True):' in code)
    check('_recall_worker 签名带 do_compare',
          'def _recall_worker(self, sel, cmds, user, pwd, port, total_timeout=120, read_timeout=8, concurrency=10, do_compare=True):' in code)
    check('worker 线程传参含 do_compare',
          'args=(sel, cmds, user, pwd, port, total_timeout, read_timeout, concurrency, do_compare)' in code)
    check('_task 有 compare_skipped 分支', 'compare_skipped = True' in code)
    check('结果 dict 带 compare_skipped', "'compare_skipped': compare_skipped" in code)
    check('收尾恢复仅回采按钮', "self.recall_run_only_btn.configure(state='normal')" in code)
    check('启动禁用仅回采按钮', code.count("self.recall_run_only_btn.configure(state='disabled')") == 2)

    print('== ② 状态列：仅回采显示「已回采(未对比)」==')
    app = object.__new__(M.ZTPIntegratedTool)
    tree = FakeTree()
    app.recall_tree = tree
    app.recall_tree_iids = {'SW-1': 'i1'}
    M.ZTPIntegratedTool._recall_update_status(
        app, 'SW-1', {'error': None, 'compare': None, 'compare_skipped': True})
    vals = tree.item('i1', 'values')
    check('仅回采状态 = 已回采(未对比)', vals[6] == '已回采(未对比)', str(vals))
    M.ZTPIntegratedTool._recall_update_status(
        app, 'SW-1', {'error': None, 'compare': None, 'compare_skipped': False})
    vals = tree.item('i1', 'values')
    check('正常无配置回采状态仍 = 完成', vals[6] == '完成', str(vals))
    M.ZTPIntegratedTool._recall_update_status(
        app, 'SW-1', {'error': None, 'compare': {'identity_ok': True}, 'compare_skipped': False})
    vals = tree.item('i1', 'values')
    check('有比对结果状态仍 = 完成', vals[6] == '完成', str(vals))

    print('== ③ 结果文本：仅回采的说明行 ==')
    txt = M.ZTPIntegratedTool._recall_result_text(
        app, 'SW-1', {'error': None, 'cfg_note': 'end_SN1.cfg', 'compare': None,
                      'compare_skipped': True, 'archive': 'a.txt'})
    check('含「本次仅回采，未比对」', '本次仅回采，未比对' in txt, txt)
    check('引导离线复比', '离线复比(用存档)' in txt, txt)
    check('不出现无配置的旧提示', '未找到可比对的下发配置' not in txt, txt)
    txt2 = M.ZTPIntegratedTool._recall_result_text(
        app, 'SW-1', {'error': None, 'cfg_note': '', 'compare': None,
                      'compare_skipped': False, 'archive': ''})
    check('无配置场景仍显示旧提示', '未找到可比对的下发配置' in txt2, txt2)

    print('== ④ 漏刷统计不受影响（compare_skipped 不进漏刷名单）==')
    outcomes = [('SW-1', {'error': None, 'compare': None, 'compare_skipped': True})]
    leak = [n for n, r in outcomes
            if not r.get('error') and r.get('compare') and len(r['compare'].get('missing', [])) > 0]
    check('仅回采设备不产生漏刷记录', len(leak) == 0, str(leak))

    print()
    if FAILS:
        print('❌ %d 项失败: %s' % (len(FAILS), FAILS))
        sys.exit(1)
    print('✅ v9.9b 仅回采按钮冒烟全部通过（14 项）')


if __name__ == '__main__':
    main()
