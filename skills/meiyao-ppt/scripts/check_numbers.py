# -*- coding: utf-8 -*-
"""Numeric consistency check for plan.json / script.md.

Catches:
  * the same value written as 1240 and 1,240
  * the same entity carrying different values on different pages
  * percentages without a % sign when a sibling pair has one

This is a heuristic; review the report, don't auto-rewrite.

Usage:
    python3 check_numbers.py decks/x/plan/plan.json --out build/numbers.md
"""
import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

NUM = re.compile(r'([\u4e00-\u9fa5A-Za-z]{2,10})[^\d]{0,6}(-?\d[\d,]*(?:\.\d+)?\s*%?)')


def _flatten_text(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (int, float, bool)):
        return [str(value)]
    if isinstance(value, list):
        out = []
        for item in value:
            out.extend(_flatten_text(item))
        return out
    if isinstance(value, dict):
        if 'text' in value:
            return _flatten_text(value.get('text'))
        out = []
        for v in value.values():
            out.extend(_flatten_text(v))
        return out
    return [str(value)]


def pages_of(path):
    p = Path(path)
    if p.suffix.lower() == '.json':
        data = json.loads(p.read_text(encoding='utf-8'))
        for pg in data.get('pages') or []:
            bits = []
            bits.extend(_flatten_text(pg.get('title')))
            bits.extend(_flatten_text(pg.get('lead')))
            for item in pg.get('items') or []:
                bits.extend(_flatten_text(item))
            for row in (pg.get('table') or {}).get('rows') or []:
                bits.append(' | '.join(_flatten_text(row)))
            yield pg.get('no'), '\n'.join(bits)
    else:
        cur, buf = 1, []
        for line in p.read_text(encoding='utf-8').splitlines():
            if line.startswith('## '):
                if buf:
                    yield cur, '\n'.join(buf)
                cur, buf = cur + 1, []
            else:
                buf.append(line)
        if buf:
            yield cur, '\n'.join(buf)


def norm(v):
    raw = v.strip().replace(' ', '')
    pct = raw.endswith('%')
    raw = raw.rstrip('%').replace(',', '')
    try:
        x = float(raw) if '.' in raw else int(raw)
    except ValueError:
        return None
    return x, pct


def main(argv=None):
    ap = argparse.ArgumentParser(description='numeric consistency check')
    ap.add_argument('plan')
    ap.add_argument('--out', default='build/numbers.md')
    args = ap.parse_args(argv)

    values = defaultdict(set)   # entity -> {(value, pct)}
    where = defaultdict(set)
    formats = defaultdict(set)  # normalized value -> raw forms
    for no, text in pages_of(args.plan):
        for m in NUM.finditer(text):
            ent, raw = m.group(1), m.group(2)
            n = norm(raw)
            if n is None:
                continue
            val, pct = n
            if 1900 <= abs(val) <= 2100:  # years are not metrics
                continue
            key = ent[-6:]
            values[key].add((val, pct))
            where[key].add(no)
            formats[(val, pct)].add(raw.strip())

    warns = []
    for ent, vals in values.items():
        nums = {v for v, _ in vals}
        if len(nums) > 1:
            warns.append('「%s」出现不同数值：%s（页码 %s）'
                         % (ent, '、'.join(sorted(str(v) for v in nums)),
                            '、'.join(map(str, sorted(where[ent])))))
        if len(vals) > 1:
            warns.append('「%s」有的带 %% 有的不带：%s' % (
                ent, '、'.join('%s%s' % (v, '%' if p else '') for v, p in sorted(vals))))
    for (val, pct), forms in formats.items():
        if len(forms) > 1 and any(',' in f for f in forms):
            warns.append('同一个数有不同写法：%s' % '、'.join(sorted(forms)))

    lines = ['# 数字一致性检查', '', '来源：`%s`' % args.plan, '']
    lines += ['## 待确认', ''] + (['- ' + w for w in warns] or ['没有发现明显冲突。'])
    lines += ['', '规则：同实体不同值、同一数值不同写法、百分比符号不一致。']
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))
    print('saved %s' % out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
