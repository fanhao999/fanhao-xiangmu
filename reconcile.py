"""Local sales-order reconciliation for CSV and XLSX spreadsheets."""
from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from zipfile import BadZipFile

ORDER = ('订单号', '行号', '订购数量', '承诺发货日')
SHIP = ('发货单号', '订单号', '行号', '发货数量')
COLUMNS = ('订单号', '行号', '承诺发货日', '订购数量', '已发数量', '欠发数量', '超发数量', '状态')

class InputError(ValueError):
    """An input is unsuitable for reconciliation."""

def cell(value):
    return '' if value is None else str(value).strip()

def sheet_rows(path):
    if path.suffix.lower() == '.csv':
        data = path.read_bytes()
        for encoding in ('utf-8-sig', 'gb18030'):
            try:
                content = data.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise InputError(f'{path.name}：请保存为 UTF-8 或 GB18030 CSV')
        # newline="" semantics preserve quoted line breaks.
        from io import StringIO
        yield from csv.reader(StringIO(content, newline=''), strict=True)
    elif path.suffix.lower() == '.xlsx':
        from openpyxl import load_workbook
        try:
            wb = load_workbook(path, read_only=True, data_only=False)
        except (BadZipFile, KeyError) as exc:
            raise InputError(f'{path.name}：无法读取 Excel 文件，请重新另存为 .xlsx') from exc
        try:
            yield from wb.worksheets[0].iter_rows(values_only=True)
        finally:
            wb.close()
    else:
        raise InputError(f'{path.name}：只支持 .csv 或 .xlsx')

def read_table(path, required):
    with_rows = sheet_rows(path)
    try:
        headers = list(map(cell, next(with_rows, ())))
        missing = [v for v in required if v not in headers]
        duplicates = [v for v, n in Counter(v for v in headers if v).items() if n > 1]
        if missing:
            raise InputError(f'{path.name}：缺少列：{"、".join(missing)}')
        if duplicates:
            raise InputError(f'{path.name}：列名重复：{"、".join(duplicates)}')
        indexes = [headers.index(v) for v in required]
        for index, values in enumerate(with_rows, 2):
            if not any(cell(v) for v in values):
                continue
            yield index, [values[i] if i < len(values) else None for i in indexes]
    finally:
        with_rows.close()

def identifier(value, label):
    if isinstance(value, bool) or not cell(value) or cell(value).startswith('='):
        raise ValueError(f'{label}不能为空或公式')
    return cell(value)

def quantity(value, label):
    value = cell(value)
    if not re.fullmatch(r'[0-9]{1,12}(?:\.0+)?', value):
        raise ValueError(f'{label}必须是正整数')
    result = int(value.split('.')[0])
    if result < 1:
        raise ValueError(f'{label}必须是正整数')
    return result

def read_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    value = cell(value)
    if re.fullmatch(r'\d{4}[-/]\d{1,2}[-/]\d{1,2}', value):
        try:
            return date(*map(int, re.split('[-/]', value)))
        except ValueError:
            pass
    raise ValueError('承诺发货日必须是有效日期，如 2026-12-19')

@dataclass
class Result:
    rows: list
    issues: list[str]

def reconcile(orders_path, shipments_path, as_of):
    issues, orders, ship_ids = [], {}, set()
    totals = defaultdict(int)
    for index, row in read_table(Path(orders_path), ORDER):
        try:
            key = tuple(identifier(v, label) for v, label in zip(row[:2], ORDER[:2]))
            if key in orders:
                raise ValueError('订单号＋行号重复')
            orders[key] = quantity(row[2], ORDER[2]), read_date(row[3])
        except ValueError as exc:
            issues.append(f'订单表第 {index} 行：{exc}')
    if not orders and not issues:
        issues.append('订单表没有数据行')
    for index, row in read_table(Path(shipments_path), SHIP):
        try:
            sid = identifier(row[0], SHIP[0])
            key = tuple(identifier(v, label) for v, label in zip(row[1:3], SHIP[1:3]))
            ship_key = (sid, *key)
            if ship_key in ship_ids:
                raise ValueError('发货单号＋订单号＋行号重复')
            if key not in orders:
                raise ValueError('找不到对应订单行')
            units = quantity(row[3], SHIP[3])
            ship_ids.add(ship_key)
            totals[key] += units
        except ValueError as exc:
            issues.append(f'发货表第 {index} 行：{exc}')
    if issues:
        return Result([], issues)
    rows = []
    for (number, line), (ordered, due) in orders.items():
        shipped = totals[(number, line)]
        gap = ordered - shipped
        state = '超发' if gap < 0 else '已发齐' if gap == 0 else '逾期欠发' if due < as_of else '未到期欠发'
        rows.append((number, line, due.isoformat(), ordered, shipped, max(gap, 0), max(-gap, 0), state))
    order = {'逾期欠发': 0, '超发': 1, '未到期欠发': 2, '已发齐': 3}
    return Result(sorted(rows, key=lambda row: (order[row[-1]], row[2], row[0], row[1])), [])

def csv_safe(v):
    if isinstance(v, str) and (v.lstrip().startswith(('=', '+', '-', '@')) or v.startswith(('\t','\r','\n'))):
        return "'" + v
    return v

def export(result, path):
    if result.issues:
        raise InputError('请先修复输入错误再导出')
    with Path(path).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        w.writerows([csv_safe(v) for v in row] for row in result.rows if row[-1] != '已发齐')

def main():
    p = argparse.ArgumentParser(description='在本地将订单表与发货表对账')
    p.add_argument('orders', type=Path)
    p.add_argument('shipments', type=Path)
    p.add_argument('--as-of', type=date.fromisoformat, default=date.today(), help='截止日 YYYY-MM-DD')
    p.add_argument('--output', type=Path, default=Path('订单差异.csv'))
    a = p.parse_args()
    if a.output.resolve() in {a.orders.resolve(), a.shipments.resolve()}:
        p.error('导出路径不能和输入相同')
    try:
        r = reconcile(a.orders, a.shipments, a.as_of)
        if r.issues:
            print('\n'.join(r.issues), file=sys.stderr)
            return 2
        export(r, a.output)
    except ImportError:
        print('缺少 Excel 依赖，请运行 python -m pip install -r requirements.txt', file=sys.stderr)
        return 2
    except (OSError, ValueError, csv.Error) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f'检查 {len(r.rows)} 条订单行，差异已导出至 {a.output}')
    return 0

if __name__ == '__main__':
    sys.exit(main())
