# -*- coding: utf-8 -*-
"""Read .xlsx / .csv into tables the deck pipeline can use.

Outputs tables.json, tables.md and content.md. Numbers are kept as strings so
the existing plan/number checks can decide what to do with them.

Usage:
    python3 xlsx_ingest.py data.xlsx --out decks/x/ingest/xlsx
    python3 xlsx_ingest.py data.csv --out decks/x/ingest/csv
"""
import argparse
import csv
import json
import re
from pathlib import Path


def read_csv(path, max_rows, max_cols):
    with open(path, encoding='utf-8-sig', newline='') as f:
        sample = f.read(4096)
        f.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample)
        except csv.Error:
            dialect = csv.excel
        rows = []
        for i, row in enumerate(csv.reader(f, dialect)):
            if i >= max_rows:
                break
            rows.append([str(c).strip() for c in row[:max_cols]])
    return [{'sheet': path.stem, 'rows': rows, 'ncols': max((len(r) for r in rows), default=0)}]


def read_xlsx(path, max_rows, max_cols):
    try:
        from openpyxl import load_workbook
    except ImportError:
        raise SystemExit('缺少 openpyxl：pip install openpyxl')
    wb = load_workbook(str(path), data_only=True, read_only=True)
    out = []
    for ws in wb.worksheets:
        rows = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i >= max_rows:
                break
            vals = ['' if v is None else str(v) for v in row[:max_cols]]
            if any(v.strip() for v in vals):
                rows.append(vals)
        if rows:
            out.append({'sheet': ws.title, 'rows': rows,
                        'ncols': max(len(r) for r in rows)})
    return out


def chart_candidate(table):
    rows = table['rows']
    if len(rows) < 3 or table['ncols'] < 2:
        return None
    head = rows[0]
    body = rows[1:]
    numeric_cols = []
    for c in range(1, table['ncols']):
        vals = [r[c] for r in body if c < len(r)]
        nums = 0
        for v in vals:
            try:
                float(v.replace(',', '').replace('%', ''))
                nums += 1
            except ValueError:
                pass
        if vals and nums / len(vals) >= 0.6:
            numeric_cols.append(head[c] if c < len(head) else '列%d' % (c + 1))
    if not numeric_cols:
        return None
    cats = [r[0] for r in body]
    is_time = any(any(k in str(c) for k in ('年', '季度', '月', 'Q')) for c in cats) \
        or bool(re.match(r'^(19|20)\d{2}', str(cats[0] if cats else ''))) \
        or '年' in str(head[0] if head else '')
    return {'type': 'line' if is_time else 'bar', 'categories': cats,
            'series': numeric_cols}


def markdown(tables):
    lines = ['# 表格数据', '']
    for t in tables:
        lines += ['## %s' % t['sheet'], '']
        rows = t['rows']
        if not rows:
            continue
        lines.append('| ' + ' | '.join(rows[0]) + ' |')
        lines.append('|' + '---|' * len(rows[0]))
        for r in rows[1:]:
            lines.append('| ' + ' | '.join(r) + ' |')
        ch = t.get('chart_candidate')
        if ch:
            lines.append('')
            lines.append('图表候选：%s · %s' % (ch['type'], '、'.join(ch['series'])))
        lines.append('')
    return '\n'.join(lines) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description='xlsx/csv -> tables + chart candidates')
    ap.add_argument('file')
    ap.add_argument('--out', required=True)
    ap.add_argument('--max-rows', type=int, default=200)
    ap.add_argument('--max-cols', type=int, default=30)
    args = ap.parse_args(argv)

    path = Path(args.file)
    tables = (read_xlsx(path, args.max_rows, args.max_cols)
              if path.suffix.lower() in ('.xlsx', '.xlsm')
              else read_csv(path, args.max_rows, args.max_cols))
    for t in tables:
        t['chart_candidate'] = chart_candidate(t)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'tables.json').write_text(json.dumps(tables, ensure_ascii=False, indent=2),
                                     encoding='utf-8')
    md = markdown(tables)
    (out / 'tables.md').write_text(md, encoding='utf-8')
    (out / 'content.md').write_text(md, encoding='utf-8')
    print('saved %s (%d sheets/tables)' % (out / 'tables.md', len(tables)))
    for t in tables:
        print('  %s: %d rows x %d cols%s' % (
            t['sheet'], len(t['rows']), t['ncols'],
            ' · chart ' + t['chart_candidate']['type'] if t.get('chart_candidate') else ''))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
