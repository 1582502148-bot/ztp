# -*- coding: utf-8 -*-
"""最小 xlsx 读写（自 ztp_integrated_tool.py 抽出，v1/v2 共用）

  · write_xlsx      纯标准库 zipfile 拼 OOXML（inlineStr），不依赖 openpyxl
  · read_xlsx_simple 只解析本模块自己写出的 xlsx（读别人的表请走 pandas 分支）
  · cell_str / format_field 统一空值口径：None / nan / "none" / "<NA>" 一律空串
"""

import os
import re
import zipfile


def xml_escape(s):
    """转义 XML 文本中的特殊字符。"""
    return (str(s).replace('&', '&amp;').replace('<', '&lt;')
            .replace('>', '&gt;').replace('"', '&quot;'))


def write_xlsx(path, headers, rows, sheet_name="Sheet1"):
    """用标准库 zipfile 写出最小可打开的 .xlsx（inlineStr，无 sharedStrings）。

    headers: 表头列表；rows: 二维数据（每行与 headers 等长或更长均可）。
    数字按 <v> 写入，其余按 inlineStr 文本写入。
    """
    import zipfile

    def col_letter(idx):
        s = ""
        n = idx
        while n > 0:
            n, r = divmod(n - 1, 26)
            s = chr(65 + r) + s
        return s

    def sheet_xml():
        out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
               '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>']
        all_rows = [list(headers)] + [list(r) for r in rows]
        for ri, row in enumerate(all_rows, start=1):
            out.append('<row r="%d">' % ri)
            for ci, val in enumerate(row, start=1):
                ref = "%s%d" % (col_letter(ci), ri)
                if isinstance(val, bool):
                    out.append('<c r="%s" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, xml_escape(val)))
                elif isinstance(val, (int, float)):
                    out.append('<c r="%s"><v>%s</v></c>' % (ref, val))
                else:
                    out.append('<c r="%s" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, xml_escape(val)))
            out.append('</row>')
        out.append('</sheetData></worksheet>')
        return "".join(out)

    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
          '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
          '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    wb = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
          '<sheets><sheet name="%s" sheetId="1" r:id="rId1"/></sheets></workbook>' % xml_escape(sheet_name))
    wb_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')

    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', ct)
        z.writestr('_rels/.rels', rels)
        z.writestr('xl/workbook.xml', wb)
        z.writestr('xl/_rels/workbook.xml.rels', wb_rels)
        z.writestr('xl/worksheets/sheet1.xml', sheet_xml())


def read_xlsx_simple(path):
    """只读我们自己导出的 inlineStr 格式 xlsx，返回 (headers, rows)。

    仅解析第一行表头与后续数据行，不依赖 pandas/openpyxl。
    """
    import zipfile
    import xml.etree.ElementTree as ET

    ns = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    with zipfile.ZipFile(path) as z:
        xml_text = z.read('xl/worksheets/sheet1.xml').decode('utf-8')
    root = ET.fromstring(xml_text)
    data = root.find('%ssheetData' % ns)
    rows = []
    for row in data.findall('%srow' % ns):
        cells = []
        for c in row.findall('%sc' % ns):
            t = c.find('%sis/%st' % (ns, ns))
            v = c.find('%sv' % ns)
            if t is not None and t.text is not None:
                cells.append(t.text)
            elif v is not None and v.text is not None:
                cells.append(v.text)
            else:
                cells.append('')
        rows.append(cells)
    headers = rows[0] if rows else []
    body = rows[1:] if len(rows) > 1 else []
    return headers, body


def cell_str(row, col_map, key):
    """按列名从 read_xlsx_simple 返回的行里取单元格字符串（空/nan 转空串）。"""
    idx = col_map.get(key)
    if idx is None or idx >= len(row):
        return ''
    v = row[idx]
    if v is None:
        return ''
    s = str(v).strip()
    if s.lower() in ('nan', 'none', 'null', '<na>'):
        return ''
    return s


def format_field(value):
    """统一字段显示：空值、NaN、None 等统一显示为空字符串"""
    if value is None:
        return ""
    try:
        import pandas as pd
        if pd.isna(value):
            return ""
    except Exception:
        pass
    s = str(value).strip()
    if s.lower() in ("nan", "none", "null", "<na>"):
        return ""
    return s
