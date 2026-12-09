# -*- coding: utf-8 -*-
"""Rewrite starter/layout font URLs to a font directory on this machine.

Usage:
    python3 fix_font_paths.py
    python3 fix_font_paths.py --root ~/.gemini/config/plugins/meiyao-ppt/skills/meiyao-ppt
"""
import argparse
from pathlib import Path

import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from font_paths import rewrite_file

SKILL = Path(__file__).resolve().parent.parent


def main(argv=None):
    ap = argparse.ArgumentParser(description='fix @font-face paths for this user')
    ap.add_argument('--root', default=str(SKILL))
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args(argv)
    from platform_compat import font_install_hint
    changed = []
    missing = set()
    for pattern in ('assets/**/*.css', 'assets/**/*.html',
                    'tests/fixtures/**/*.css', 'tests/fixtures/**/*.html'):
        for p in Path(args.root).glob(pattern):
            if args.dry_run:
                text = p.read_text(encoding='utf-8', errors='ignore')
                if 'file:///' in text and '/Fonts/' in text:
                    changed.append(str(p))
            elif rewrite_file(p):
                changed.append(str(p))
            from font_paths import missing_fonts
            missing.update(missing_fonts(p.read_text(encoding='utf-8', errors='ignore')))
    print('fixed %d file(s)' % len(changed))
    for c in changed:
        print('  ' + c)
    if missing:
        print('fonts not found on this machine: %s' % ', '.join(sorted(missing)))
        print('install: ' + font_install_hint())
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
