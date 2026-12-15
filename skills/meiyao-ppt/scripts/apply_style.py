# -*- coding: utf-8 -*-
"""Create a page folder from a starter + a named style preset.

Usage:
    python3 apply_style.py decks/x/style-samples/l2 --style l2
    python3 apply_style.py decks/x/samples/a --style d2

The starter supplies the class vocabulary and page skeletons; the preset
overrides tokens (and a few material rules). This is still a starting point,
not a final page: edit markup and tokens per deck.
"""
import argparse
import shutil
from pathlib import Path

from font_paths import rewrite
from platform_compat import find_assets_dir

SKILL = Path(__file__).resolve().parent.parent
ASSETS = find_assets_dir(SKILL)
STYLE_TONE = {'l1': 'light', 'l2': 'light', 'l3': 'light', 'l4': 'light',
              'l5': 'light', 'l6': 'light',
              'd1': 'dark', 'd2': 'dark', 'd3': 'dark', 'd4': 'dark'}


def main(argv=None):
    ap = argparse.ArgumentParser(description='starter + style preset -> page folder')
    ap.add_argument('out')
    ap.add_argument('--style', required=True, choices=sorted(STYLE_TONE))
    ap.add_argument('--tone', choices=['light', 'dark'], default='')
    ap.add_argument('--with-complex', action='store_true',
                    help='also copy complex.html when the starter has it')
    args = ap.parse_args(argv)

    tone = args.tone or STYLE_TONE[args.style]
    if tone != STYLE_TONE[args.style]:
        raise SystemExit('style %s 属于 %s tone，和 --tone %s 不一致'
                         % (args.style, STYLE_TONE[args.style], tone))

    src = ASSETS / 'starters' / tone
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    style = rewrite((src / 'style.css').read_text(encoding='utf-8'))
    (out / 'style.css').write_text(style, encoding='utf-8')
    for name in ('cover.html', 'content.html'):
        shutil.copyfile(str(src / name), str(out / name))
    if args.with_complex and (src / 'complex.html').exists():
        shutil.copyfile(str(src / 'complex.html'), str(out / 'complex.html'))

    preset = ASSETS / 'styles' / (args.style + '.css')
    with open(out / 'style.css', 'a', encoding='utf-8') as f:
        f.write('\n\n/* ===== preset %s ===== */\n' % args.style)
        f.write(preset.read_text(encoding='utf-8'))
    print('saved %s (%s + %s)' % (out, tone, args.style))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
