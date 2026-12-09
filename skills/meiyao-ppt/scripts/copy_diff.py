# -*- coding: utf-8 -*-
"""Show what changed between two plan.json / script.md versions.

For plan.json it compares page-by-page (title, items, table, notes.trace).
For Markdown it compares page blocks and falls back to a line diff.

Usage:
    python3 copy_diff.py old/plan.json new/plan.json --out build/copy-diff.md
"""
import argparse
import difflib
import json
from pathlib import Path


def page_text(p):
    bits = [p.get('title') or '', p.get('lead') or '']
    bits += [i.get('text') or '' for i in p.get('items') or []]
    for row in (p.get('table') or {}).get('rows') or []:
        bits.append(' | '.join(str(c) for c in row))
    return '\n'.join(bits)


def load(path):
    p = Path(path)
    if p.suffix.lower() == '.json':
        data = json.loads(p.read_text(encoding='utf-8'))
        return {str(pg.get('no')): page_text(pg) for pg in data.get('pages') or []}, 'plan'
    # markdown: split on ## page headers
    blocks, cur = {}, None
    for line in p.read_text(encoding='utf-8').splitlines():
        if line.startswith('## '):
            cur = line[3:].strip()
            blocks[cur] = ''
        elif cur:
            blocks[cur] += line + '\n'
    return blocks, 'script'


def main(argv=None):
    ap = argparse.ArgumentParser(description='diff two plan/script versions')
    ap.add_argument('old')
    ap.add_argument('new')
    ap.add_argument('--out', default='build/copy-diff.md')
    args = ap.parse_args(argv)

    old, kind = load(args.old)
    new, _ = load(args.new)
    lines = ['# 版本差异', '', '旧：`%s`' % args.old, '', '新：`%s`' % args.new, '']
    changed = 0
    for key in sorted(set(old) | set(new), key=lambda x: (len(x), x)):
        a, b = old.get(key, ''), new.get(key, '')
        if a == b:
            continue
        changed += 1
        lines += ['## %s' % key, '']
        diff = difflib.unified_diff(a.splitlines(), b.splitlines(),
                                    fromfile='old', tofile='new', lineterm='')
        lines += ['```diff', *diff, '```', '']
    if not changed:
        lines.append('没有变化。')
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('saved %s (%d changed %s blocks)' % (out, changed, kind))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
