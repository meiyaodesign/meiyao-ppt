# -*- coding: utf-8 -*-
"""Build a fallback copy of a deck that uses system fonts.

Use when the recipient cannot install the font pack. It rewrites @font-face
declarations to local() system fonts and writes font-map.json so build_deck.py
writes the same fallback faces into the PPTX.

Usage:
    python3 font_fallback.py slides/ --out fallback-slides
    python3 build_deck.py --src fallback-slides --out deck.pptx \
        --font-map fallback-slides/font-map.json
"""
import argparse
import json
import re
import shutil
from pathlib import Path

import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from platform_compat import cjk_fonts, latin_fonts

CJK = cjk_fonts()[0]
LATIN = latin_fonts()[0]
FALLBACK = {
    'APHT Black': (CJK, 700),
    'APHT Heavy': (CJK, 700),
    'APHT Reg': (CJK, 400),
    'Mont Black': (LATIN, 900),
    'DDIN': (LATIN, 700),
    'DDIN Mid': (LATIN, 400),
}
PPTX_MAP = {
    '阿里巴巴普惠体 3.0': CJK,
    'D-DIN-PRO': LATIN,
    'Montserrat': LATIN,
    'Bebas Neue': LATIN,
}


def rewrite_css(css):
    for fam, (local, weight) in FALLBACK.items():
        css = re.sub(
            r"@font-face\{font-family:'%s';src:url\([^)]+\)\}" % re.escape(fam),
            "@font-face{font-family:'%s';src:local('%s');font-weight:%d}"
            % (fam, local, weight), css)
        css = re.sub(
            r"@font-face\{font-family:'%s';src:url\([^)]+\);" % re.escape(fam),
            "@font-face{font-family:'%s';src:local('%s');font-weight:%d;"
            % (fam, local, weight), css)
    return css


def main(argv=None):
    ap = argparse.ArgumentParser(description='copy a deck and replace custom fonts with system fallbacks')
    ap.add_argument('src')
    ap.add_argument('--out', required=True)
    ap.add_argument('--cjk', default='', help='override CJK fallback family')
    ap.add_argument('--latin', default='', help='override Latin fallback family')
    args = ap.parse_args(argv)

    global FALLBACK, PPTX_MAP, CJK, LATIN
    if args.cjk or args.latin:
        CJK = args.cjk or CJK
        LATIN = args.latin or LATIN
        FALLBACK = {k: (CJK if v[0] == cjk_fonts()[0] else LATIN, v[1])
                    for k, v in FALLBACK.items()}
        PPTX_MAP = {'阿里巴巴普惠体 3.0': CJK, 'D-DIN-PRO': LATIN,
                    'Montserrat': LATIN, 'Bebas Neue': LATIN}
    src = Path(args.src).resolve()
    out = Path(args.out).resolve()
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(src, out, ignore=shutil.ignore_patterns('_build', '_cache', '*.pptx', '*.pdf'))
    css_path = out / 'style.css'
    if not css_path.exists():
        raise SystemExit('没有 style.css：' + str(css_path))
    css_path.write_text(rewrite_css(css_path.read_text(encoding='utf-8')), encoding='utf-8')
    (out / 'font-map.json').write_text(json.dumps(PPTX_MAP, ensure_ascii=False, indent=2),
                                       encoding='utf-8')
    print('saved %s (fallback fonts + font-map.json)' % out)
    print('map: %s' % json.dumps(PPTX_MAP, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
