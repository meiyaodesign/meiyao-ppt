# -*- coding: utf-8 -*-
"""Diff two plan.json versions and list pages that need re-rendering.

Usage:
    python3 diff_plan.py old/plan.json new/plan.json --out build/plan-diff
"""
import argparse
import json
from pathlib import Path


def sig(p):
    return json.dumps({
        'layout': p.get('layout'), 'title': p.get('title'), 'lead': p.get('lead'),
        'items': [i.get('text') for i in p.get('items') or []],
        'table': p.get('table'), 'images': p.get('images'),
        'notes': p.get('notes'), 'relation': p.get('relation'),
    }, ensure_ascii=False, sort_keys=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description='diff two plan.json versions')
    ap.add_argument('old')
    ap.add_argument('new')
    ap.add_argument('--out', default='build/plan-diff')
    args = ap.parse_args(argv)

    old = {p.get('no'): p for p in json.loads(Path(args.old).read_text(encoding='utf-8'))['pages']}
    new = {p.get('no'): p for p in json.loads(Path(args.new).read_text(encoding='utf-8'))['pages']}
    added = sorted(set(new) - set(old))
    removed = sorted(set(old) - set(new))
    changed = sorted(n for n in set(old) & set(new) if sig(old[n]) != sig(new[n]))
    # removing a page shifts later numbers; rebuild everything from the first change
    full = bool(removed)
    tail = [n for n in new if removed and n >= min(removed)]
    affected = sorted(set(added) | set(changed) | set(tail))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {'added': added, 'removed': removed, 'changed': changed,
               'affected': affected, 'full_rebuild': full}
    (out.with_suffix('.json')).write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                         encoding='utf-8')
    lines = ['# 计划差异', '', '新增：%s' % (added or '无'), '',
             '删除：%s' % (removed or '无'), '',
             '修改：%s' % (changed or '无'), '',
             '需要重渲：%s' % ('全部（删除页会改变页码）' if full else (affected or '无'))]
    (out.with_suffix('.md')).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))
    print('saved %s.json / .md' % out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
