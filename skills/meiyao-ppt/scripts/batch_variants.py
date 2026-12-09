# -*- coding: utf-8 -*-
"""Create shorter/full variants of a plan without touching content.

Usage:
    python3 batch_variants.py plan/plan.json --out variants --pages 8 --pages 12
"""
import argparse
import json
import re
from pathlib import Path

FRAME = {'cover', 'agenda', 'section', 'closing'}


def variant(pages, n):
    if len(pages) <= n:
        return pages
    frame = [p for p in pages if p.get('layout') in FRAME]
    body = [p for p in pages if p.get('layout') not in FRAME]
    keep = max(0, n - len(frame))
    picked = body[:keep] if keep else []
    out = []
    # preserve original order, keep cover/closing even if the body is short
    for p in pages:
        if p in frame or p in picked:
            out.append(dict(p))
    for i, p in enumerate(out, 1):
        p['no'] = i
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description='plan -> length variants')
    ap.add_argument('plan')
    ap.add_argument('--out', default='variants')
    ap.add_argument('--pages', type=int, action='append', default=[])
    args = ap.parse_args(argv)

    plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    numbers = args.pages or [len(plan.get('pages') or [])]
    for n in numbers:
        pages = variant(plan.get('pages') or [], n)
        v = dict(plan)
        v['pages'] = pages
        v['summary'] = dict(plan.get('summary') or {}, pages=len(pages))
        (out / ('plan-%d.json' % n)).write_text(
            json.dumps(v, ensure_ascii=False, indent=2), encoding='utf-8')
        print('saved %s (%d pages)' % (out / ('plan-%d.json' % n), len(pages)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
