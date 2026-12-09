# -*- coding: utf-8 -*-
"""Cross-page consistency: same margins / columns / density across the deck.

Reads the JSON from visual_qa.py (which now includes per-page metrics).

Usage:
    python3 layout_consistency.py build/visual.json --out build/layout.md
"""
import argparse
import json
import statistics
from pathlib import Path

TOL = 6


def main(argv=None):
    ap = argparse.ArgumentParser(description='cross-page layout consistency')
    ap.add_argument('visual_json')
    ap.add_argument('--out', default='build/layout-consistency.md')
    ap.add_argument('--tol', type=int, default=TOL)
    args = ap.parse_args(argv)

    rows = json.loads(Path(args.visual_json).read_text(encoding='utf-8'))
    pages = [r for r in rows if r.get('metrics')]
    skip = ('cover', 'closing', 'section', 'agenda')
    body = [p for p in pages if not any(s in p.get('page', '').lower() for s in skip)]
    issues = []
    vals = [p['metrics'].get('content_left') for p in body if p['metrics'].get('content_left') is not None]
    if vals:
        med = statistics.median(vals)
        for p in body:
            v = p['metrics'].get('content_left')
            if v is not None and abs(v - med) > args.tol:
                issues.append('%s content_left=%s，全篇中位数 %s（差 %+d）'
                              % (p['page'], v, med, v - med))
    fills = [p['metrics'].get('fill_ratio') for p in body if p['metrics'].get('fill_ratio')]
    if fills and max(fills) - min(fills) > 0.25:
        issues.append('内容密度差异过大：fill %.2f–%.2f' % (min(fills), max(fills)))

    lines = ['# 跨页一致性', '', '页数 %d' % len(pages), '',
             '| 页 | left | right | top | fill |', '| --- | --- | --- | --- | --- |']
    for p in pages:
        m = p['metrics']
        lines.append('| %s | %s | %s | %s | %s |' % (
            p['page'], m.get('content_left'), m.get('content_right'),
            m.get('content_top'), m.get('fill_ratio')))
    lines += ['', '## 问题', ''] + (['- ' + i for i in issues] or ['没有明显漂移。'])
    lines += ['', '容差：左边距 %dpx；正文页密度差 >0.25 提醒；封面/章节/收尾不参与比较。' % args.tol]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))
    print('saved %s' % out)
    return 1 if issues else 0


if __name__ == '__main__':
    raise SystemExit(main())
