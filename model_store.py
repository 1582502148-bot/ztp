# -*- coding: utf-8 -*-
"""设备型号库（自 ztp_integrated_tool.py 抽出，v1/v2 共用同一份实现）

职责
----
  · 默认型号模板：升级/补丁命令统一用 {ipe} / {patch} 占位符，介质 flash:/ 与 cfa0:/
    按型号区分（交换机与防火墙命令不同，不要合并成一套）
  · 字段清洗：nan / None / "none" / "<NA>" 统一成空串
  · 外部文件（xlsx / csv / json）读入与合并：列名多别名、按型号名去重、缺省值兜底
  · 导出序列化（xlsx / csv / json）

不含 GUI：不弹对话框、不碰控件。v1 的「选文件 + 提示」留在主程序，v2 由接口层负责。

字段口径（内部键 → 导出列名，导入别名见 IMPORT_COLUMN_ALIASES；改这里等于同时改导入/导出/表格）
"""

import copy
import csv
import json

from xlsx_io import cell_str, format_field, read_xlsx_simple, write_xlsx


MODEL_FIELDS = ('series', 'default_version', 'upgrade_command', 'upgrade_with_patch_command',
                'reboot_command', 'default_patch', 'patch_command', 'commit_command')

EXPORT_HEADERS = ['型号名称', '系列', '默认版本文件', '升级命令', '升级+补丁命令',
                  '重启命令', '默认补丁文件', '补丁命令', '提交命令']

# 导入时的列名别名（同一字段可能有多种写法，按顺序取第一个非空）
IMPORT_COLUMN_ALIASES = {
    'model_name': ('型号名称', '设备型号', '型号'),
    'series': ('系列', '设备系列'),
    'default_version': ('默认版本文件', '版本文件'),
    'upgrade_command': ('升级命令',),
    'upgrade_with_patch_command': ('升级+补丁命令', '升级补丁合一命令'),
    'reboot_command': ('重启命令',),
    'default_patch': ('默认补丁文件', '补丁文件'),
    'patch_command': ('补丁命令',),
    'commit_command': ('提交命令',),
}

# 导入时的缺省值（列缺失但不能为空的字段）
IMPORT_DEFAULTS = {
    'series': '导入型号',
    'reboot_command': 'reboot force',
    'commit_command': 'install commit',
}

DEFAULT_MODELS = {
    "H3C S5560": {
        "series": "H3C",
        "default_version": "s5560-cmw710-boot-r6555p01.bin",
        "upgrade_command": "boot-loader file flash:/{ipe} main",
        "upgrade_with_patch_command": "boot-loader file flash:/{ipe} patch flash:/{patch} main",
        "reboot_command": "reboot force",
        "default_patch": "s5560-cmw710-system-patch-r6555p01hs01.bin",
        "patch_command": "install activate patch flash:/{patch} all main",
        "commit_command": "install commit"
    },
    "H3C S5130": {
        "series": "H3C",
        "default_version": "s5130-cmw710-boot-r3507p09.bin",
        "upgrade_command": "boot-loader file flash:/{ipe} main",
        "upgrade_with_patch_command": "boot-loader file flash:/{ipe} patch flash:/{patch} main",
        "reboot_command": "reboot force",
        "default_patch": "s5130-cmw710-system-patch-r3507p09hs01.bin",
        "patch_command": "install activate patch flash:/{patch} all main",
        "commit_command": "install commit"
    },

    "H3C S6800G": {
        "series": "H3C",
        "default_version": "S6800G-CMW710-R8307P60.ipe",
        "upgrade_command": "boot-loader file flash:/{ipe} all main",
        "upgrade_with_patch_command": "boot-loader file flash:/{ipe} patch flash:/{patch} all main",
        "reboot_command": "reboot force",
        "default_patch": "s6800g-cmw710-system-patch-r8307p60hs01.bin",
        "patch_command": "install activate patch flash:/{patch} all main",
        "commit_command": "install commit"
    },

    # 防火墙示例: 介质为 cfa0:/，命令与交换机不同，按型号独立配置
    "H3C F5000": {
        "series": "H3C",
        "default_version": "F5000-CMW710-R9333P21.ipe",
        "upgrade_command": "boot-loader file cfa0:/{ipe} all main",
        "upgrade_with_patch_command": "boot-loader file cfa0:/{ipe} patch cfa0:/{patch} all main",
        "reboot_command": "reboot force",
        "default_patch": "",
        "patch_command": "install activate patch cfa0:/{patch} all main",
        "commit_command": "install commit"
    }
}


def default_models():
    """默认型号模板的深拷贝：调用方随便改，不会污染模板常量。"""
    return copy.deepcopy(DEFAULT_MODELS)


def model_names(models):
    """型号名列表（顺序即字典插入顺序，设备页下拉与型号页表格共用）。"""
    return list(models.keys()) if isinstance(models, dict) else []


def normalize_models(models):
    """清洗型号库里的空值（nan / None / "none" → 空串），保留未知字段。"""
    out = {}
    for name, info in (models or {}).items():
        cleaned = dict(info) if isinstance(info, dict) else {}
        for key in MODEL_FIELDS:
            if key in cleaned:
                cleaned[key] = format_field(cleaned[key])
        out[name] = cleaned
    return out


def _pick(row, col, key):
    """按别名顺序从一行里取第一个非空单元格。"""
    for alias in IMPORT_COLUMN_ALIASES.get(key, ()):
        v = cell_str(row, col, alias)
        if v:
            return v
    return ''


def merge_from_rows(headers, rows, existing):
    """把 (headers, rows) 并入 existing（原地修改），返回 (imported, skipped)。

    型号名已存在则跳过（不覆盖用户已改过的命令），缺列按 IMPORT_DEFAULTS 兜底。
    """
    if not isinstance(existing, dict):
        raise ValueError('existing 必须是 dict')
    col = {h: i for i, h in enumerate(headers or [])}
    imported = skipped = 0
    for row in rows or []:
        name = _pick(row, col, 'model_name')
        if not name:
            continue
        if name in existing:
            skipped += 1
            continue
        existing[name] = dict(
            (key, _pick(row, col, key) or IMPORT_DEFAULTS.get(key, '')) for key in MODEL_FIELDS)
        imported += 1
    return imported, skipped


def merge_from_json(data, existing):
    """把 json 里的型号并入 existing（原地修改），返回 (imported, skipped)。

    与 merge_from_rows 同口径：字段清洗（nan/None → ''）+ IMPORT_DEFAULTS 兜底，
    否则导入的型号缺 reboot_command 时，脚本生成会拿到空命令。
    """
    if not isinstance(existing, dict):
        raise ValueError('existing 必须是 dict')
    imported = skipped = 0
    for name, info in (data or {}).items():
        if name in existing:
            skipped += 1
        else:
            cleaned = dict(info) if isinstance(info, dict) else {}
            for key in MODEL_FIELDS:
                cleaned[key] = format_field(cleaned.get(key)) or IMPORT_DEFAULTS.get(key, '')
            existing[name] = cleaned
            imported += 1
    return imported, skipped


def to_rows(models):
    """(headers, rows) 二元组，供 xlsx 导出（值原样输出，不做格式清洗）。"""
    data = []
    for name, info in (models or {}).items():
        info = info if isinstance(info, dict) else {}
        data.append([name] + [info.get(key, '') for key in MODEL_FIELDS])
    return list(EXPORT_HEADERS), data


def to_dict_rows(models):
    """按导出列名组织的行字典，供 csv DictWriter。"""
    rows = []
    for name, info in (models or {}).items():
        info = info if isinstance(info, dict) else {}
        row = {'型号名称': name}
        for key, label in zip(MODEL_FIELDS, EXPORT_HEADERS[1:]):
            row[label] = info.get(key, '')
        rows.append(row)
    return rows


def read_models_table(path):
    """读 xlsx / csv 成 (headers, rows)。xlsx 优先 pandas，未装则回退标准库解析。"""
    if str(path or '').lower().endswith('.csv'):
        return _read_csv(path)
    return _read_xlsx(path)


def _read_csv(path):
    parsed = None
    for enc in ('utf-8-sig', 'utf-8', 'gbk', 'gb2312'):
        try:
            with open(path, 'r', encoding=enc, newline='') as f:
                parsed = list(csv.reader(f))
            break
        except Exception:
            continue
    if not parsed:
        raise ValueError('无法读取CSV文件，请检查文件编码')
    headers = parsed[0] if parsed else []
    rows = parsed[1:] if len(parsed) > 1 else []
    return headers, rows


def _read_xlsx(path):
    try:
        import pandas as pd
    except ImportError:
        return read_xlsx_simple(path)
    df = None
    for engine in ('openpyxl', 'xlrd'):
        try:
            df = pd.read_excel(path, engine=engine)
            break
        except Exception:
            continue
    if df is None:
        raise ValueError('无法读取Excel文件，请检查文件格式')
    headers = [str(c) for c in df.columns]
    rows = [['' if v is None else str(v).strip() for v in row.tolist()] for _, row in df.iterrows()]
    return headers, rows


def load_models_file(path):
    """读 json 型号文件（导出格式：{型号名: {字段: 值}}）。"""
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def write_models_xlsx(path, models):
    headers, data = to_rows(models)
    write_xlsx(path, headers, data, sheet_name='设备型号列表')


def write_models_csv(path, models):
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=EXPORT_HEADERS)
        w.writeheader()
        for row in to_dict_rows(models):
            w.writerow(row)


def write_models_json(path, models):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(models, f, ensure_ascii=False, indent=2)
