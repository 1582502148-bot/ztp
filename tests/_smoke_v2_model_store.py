# -*- coding: utf-8 -*-
"""v2 第四刀冒烟：通用 xlsx 读写 + 设备型号库抽离。

六段：
  S1 静态：xlsx_io.py / model_store.py 存在、LF、无 tkinter；主程序只剩薄壳
  S2 默认模板：4 个型号、深拷贝隔离、命令占位符/介质正确
  S3 导入合并：列名别名、去重、缺省值兜底
  S4 导出序列化：xlsx/csv/json 三种格式往返
  S5 空值口径：format_field / cell_str
  S6 主程序联动：默认模板落地、导入委托、xlsx 往返
"""
import io
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import model_store as ms
from xlsx_io import cell_str, format_field, read_xlsx_simple

PASS, FAIL = [], []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name, (' | ' + str(detail)) if detail else ''))


def read_raw(p):
    return io.open(p, encoding='utf-8', newline='').read()


# ---------------------------------------------------------------- S1 静态
for m in ('xlsx_io.py', 'model_store.py'):
    p = os.path.join(ROOT, m)
    check('S1 %s 存在' % m, os.path.isfile(p))
    t = read_raw(p)
    check('S1 %s 无 tkinter' % m,
          not any(ln.strip().startswith(('import tkinter', 'from tkinter')) for ln in t.splitlines()))
    check('S1 %s 是 LF' % m, t.count('\r\n') == 0, 'CRLF=%d' % t.count('\r\n'))

MAIN = read_raw(os.path.join(ROOT, 'ztp_integrated_tool.py'))
check('S1 主程序引入 xlsx_io', 'from xlsx_io import' in MAIN)
check('S1 主程序引入 model_store', 'from model_store import' in MAIN)
check('S1 主程序不再定义 xlsx 工具',
      'def write_xlsx(' not in MAIN and 'def read_xlsx_simple(' not in MAIN
      and 'def _format_field(' not in MAIN)
check('S1 主程序不再内联默认型号', 'DEFAULT_MODELS =' not in MAIN)
check('S1 主程序保留型号 UI 组',
      all(('def %s(' % m) in MAIN for m in
          ('create_model_tab', 'update_model_list', 'add_model', 'edit_model',
           'delete_model', 'batch_delete_models', 'import_models_from_file',
           'export_models_to_file', '_import_models_from_rows')))
check('S1 主程序仍是纯 CRLF', MAIN.count('\n') == MAIN.count('\r\n'),
      'LF-only=%d' % (MAIN.count('\n') - MAIN.count('\r\n')))

# ---------------------------------------------------------------- S2 默认模板
d1 = ms.default_models()
check('S2 默认 4 个型号', len(d1) == 4, list(d1))
check('S2 深拷贝隔离（改返回值不污染模板）',
      (lambda: (d1['H3C S6800G'].__setitem__('series', 'X'),
                ms.default_models()['H3C S6800G']['series'] == 'H3C')[1])())
check('S2 交换机走 flash:/ 且带 {ipe}',
      'flash:/{ipe}' in d1['H3C S6800G']['upgrade_command'])
check('S2 防火墙走 cfa0:/',
      'cfa0:/{ipe}' in d1['H3C F5000']['upgrade_command'])
check('S2 补丁命令用 {patch}',
      all('{patch}' in v['patch_command'] for v in d1.values()))
check('S2 字段齐备',
      all(set(ms.MODEL_FIELDS).issubset(set(v.keys())) for v in d1.values()))
check('S2 model_names 保序', ms.model_names(d1) == list(d1.keys()))
check('S2 normalize_models 清洗空值',
      ms.normalize_models({'A': {'series': 'nan', 'reboot_command': None}})['A']
      == {'series': '', 'reboot_command': ''})

# ---------------------------------------------------------------- S3 导入合并
tmp = tempfile.mkdtemp(prefix='v2_models_')
try:
    models = {}
    imp, skip = ms.merge_from_rows(
        ['设备型号', '设备系列', '版本文件', '升级补丁合一命令'],
        [['NEW-M1', 'H3C', 'm1.ipe', 'cmd {ipe} {patch}'],
         ['NEW-M1', 'H3C', 'dup.ipe', 'x'],       # 同批重复 → 跳过
         ['', 'H3C', '', ''],                    # 无型号名 → 忽略
         ['NEW-M2', '', '', '']],
        models)
    check('S3 别名列识别 + 去重', imp == 2 and skip == 1, (imp, skip))
    check('S3 缺省值兜底',
          models['NEW-M2']['series'] == '导入型号'
          and models['NEW-M2']['reboot_command'] == 'reboot force'
          and models['NEW-M2']['commit_command'] == 'install commit',
          models['NEW-M2'])
    check('S3 别名命中升级补丁命令', models['NEW-M1']['upgrade_with_patch_command'] == 'cmd {ipe} {patch}')
    check('S3 再次导入同名 → 跳过不覆盖',
          ms.merge_from_rows(['型号名称'], [['NEW-M1']], models) == (0, 1))
    check('S3 json 合并去重',
          ms.merge_from_json({'NEW-M3': {'series': 'S'}, 'NEW-M1': {}}, models) == (1, 1))

    # ------------------------------------------------------------ S4 导出往返
    headers, rows = ms.to_rows(models)
    check('S4 导出表头 9 列', headers == ms.EXPORT_HEADERS and len(rows) == len(models), len(rows))
    check('S4 行字典按列名组织', set(ms.to_dict_rows(models)[0].keys()) == set(ms.EXPORT_HEADERS))

    p_xlsx = os.path.join(tmp, 'models.xlsx')
    ms.write_models_xlsx(p_xlsx, models)
    back_h, back_r = read_xlsx_simple(p_xlsx)
    check('S4 xlsx 写→读 往返表头一致', back_h == ms.EXPORT_HEADERS, back_h)
    check('S4 xlsx 往返行数一致', len(back_r) == len(models), len(back_r))
    round_models = {}
    i2, s2 = ms.merge_from_rows(back_h, back_r, round_models)
    check('S4 xlsx 往返后字段可还原',
          round_models.get('NEW-M1', {}).get('upgrade_command') == '',
          round_models.get('NEW-M1'))

    p_csv = os.path.join(tmp, 'models.csv')
    ms.write_models_csv(p_csv, models)
    ch, cr = ms.read_models_table(p_csv)
    check('S4 csv 写→读 表头一致', ch == ms.EXPORT_HEADERS, ch)
    check('S4 csv 行数一致', len(cr) == len(models), len(cr))

    p_json = os.path.join(tmp, 'models.json')
    ms.write_models_json(p_json, models)
    check('S4 json 往返一致', ms.load_models_file(p_json) == models)

    # ------------------------------------------------------------ S5 空值口径
    check('S5 format_field 空值统一为空串',
          format_field(None) == '' and format_field('nan') == ''
          and format_field('<NA>') == '' and format_field(' x ') == 'x')
    check('S5 cell_str 越界/空列返回空串',
          cell_str([], {'a': 0}, 'a') == '' and cell_str(['x'], {}, 'a') == ''
          and cell_str(['', 'y'], {'b': 1}, 'b') == 'y')

    # ------------------------------------------------------------ S6 主程序联动
    import tkinter as tk
    import ztp_integrated_tool as zit

    root = tk.Tk()
    root.withdraw()
    app = zit.ZTPIntegratedTool(root)
    # 原语义：只有「还没有 device_models」时才灌默认模板，所以这里删掉属性再初始化
    if hasattr(app, 'device_models'):
        del app.device_models
    app.init_default_models()
    check('S6 默认模板已落地到 GUI', len(app.device_models) == 4, list(app.device_models))
    check('S6 get_model_names 委托', app.get_model_names() == list(app.device_models.keys()))
    uniq = 'SMOKE-MODEL-XYZ'
    app.device_models.pop(uniq, None)
    check('S6 _import_models_from_rows 委托',
          app._import_models_from_rows(['型号名称', '系列'], [[uniq, 'H3C']]) == (1, 0)
          and uniq in app.device_models)
    p2 = os.path.join(tmp, 'gui.xlsx')
    ms.write_models_xlsx(p2, app.device_models)
    h2, r2 = app._import_models_from_rows(*read_xlsx_simple(p2))
    check('S6 导出后再导入全被判重', h2 == 0 and r2 == len(app.device_models), (h2, r2))
    root.destroy()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print('\n%d passed, %d failed' % (len(PASS), len(FAIL)))
sys.exit(1 if FAIL else 0)
