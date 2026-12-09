# -*- coding: utf-8 -*-
"""Clean temporary build files from a deck project.

Usage:
    python3 clean.py decks/x --dry-run
    python3 clean.py decks/x
"""
import argparse
import shutil
from pathlib import Path

TARGETS = [
    'slides/_build', 'slides/_cache', 'build/pdf', 'build/real',
    'build/regression', 'build/visual/_tmp', 'build/lint/_tmp',
    'build/representative-preview', 'ingest/pdf/_pdfkit.js',
]


def main(argv=None):
    ap = argparse.ArgumentParser(description='clean temp build files')
    ap.add_argument('deck')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args(argv)

    root = Path(args.deck)
    removed = []
    for rel in TARGETS:
        p = root / rel
        if not p.exists():
            continue
        removed.append(rel)
        if not args.dry_run:
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            else:
                p.unlink(missing_ok=True)
    print(('would remove' if args.dry_run else 'removed') + ' %d paths:' % len(removed))
    for r in removed:
        print('  ' + r)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
