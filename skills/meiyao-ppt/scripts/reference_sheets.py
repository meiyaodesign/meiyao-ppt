#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate numbered 4x3 visual selection sheets for all reference-library categories
and resolve picked codes (e.g. '封面#07', '图片排版#03') back to exact image paths.

Why: Instead of blindly opening 50 individual reference images (slow + huge token cost)
or rubber-stamping 'gap', the agent inspects ONE 4x3 sheet per needed category (12 candidates
in a single read_file call), picks the best visual match by code, and extracts its layout blueprint.

Usage:
    python3 reference_sheets.py build                 # generate _sheets/*.jpg + manifest.json
    python3 reference_sheets.py list                  # list all categories & sheet paths
    python3 reference_sheets.py lookup "封面#07" "四段内容#12"
"""
import argparse
import json
import os
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
ASSETS = Path(os.environ.get('MEIYAO_PPT_ASSETS_DIR') or (SKILL / 'assets'))
REF_DIR = ASSETS / 'reference-library'
SHEETS_DIR = REF_DIR / '_sheets'
MANIFEST_PATH = SHEETS_DIR / 'manifest.json'
EXTS = {'.jpg', '.jpeg', '.png', '.webp'}


def _load_font(size=20):
    for cand in (
        '/System/Library/Fonts/PingFang.ttc',
        '/System/Library/Fonts/Hiragino Sans GB.ttc',
        '/System/Library/Fonts/Supplemental/Arial Bold.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    ):
        if os.path.isfile(cand):
            try:
                return ImageFont.truetype(cand, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _fit_tile(img_path, tw, th):
    try:
        im = Image.open(img_path).convert('RGB')
    except Exception:
        im = Image.new('RGB', (tw, th), (230, 232, 236))
    im.thumbnail((tw, th), Image.Resampling.LANCZOS)
    canvas = Image.new('RGB', (tw, th), (245, 247, 250))
    ox = (tw - im.width) // 2
    oy = (th - im.height) // 2
    canvas.paste(im, (ox, oy))
    return canvas


def build_sheets(cols=4, rows=3, tile_w=420, tile_h=240, pad=14, header_h=44):
    if not REF_DIR.is_dir():
        raise SystemExit(f'Reference library not found: {REF_DIR}')
    SHEETS_DIR.mkdir(parents=True, exist_ok=True)
    # Clean old sheets
    for old in SHEETS_DIR.glob('*.jpg'):
        old.unlink()

    font_hd = _load_font(22)
    font_badge = _load_font(18)
    per_sheet = cols * rows
    manifest = {'categories': {}, 'codes': {}}

    cats = sorted(p for p in REF_DIR.iterdir() if p.is_dir() and not p.name.startswith('_'))
    total_imgs = 0
    total_sheets = 0

    for cat_dir in cats:
        cat = cat_dir.name
        imgs = sorted(f for f in cat_dir.iterdir() if f.is_file() and f.suffix.lower() in EXTS)
        if not imgs:
            continue
        cat_sheets = []
        for s_idx in range(0, len(imgs), per_sheet):
            batch = imgs[s_idx:s_idx + per_sheet]
            sheet_no = s_idx // per_sheet + 1
            actual_rows = (len(batch) + cols - 1) // cols
            W = pad + cols * (tile_w + pad)
            H = header_h + pad + actual_rows * (tile_h + pad)
            sheet = Image.new('RGB', (W, H), (24, 27, 33))
            draw = ImageDraw.Draw(sheet)
            draw.text(
                (pad, 10),
                f'{cat} · 选型墙 {sheet_no}（共 {len(imgs)} 张，本页 #{s_idx+1:02d}~#{s_idx+len(batch):02d}）',
                fill=(248, 250, 252),
                font=font_hd,
            )
            for bi, img_path in enumerate(batch):
                num = s_idx + bi + 1
                code = f'{cat}#{num:02d}'
                r, c = divmod(bi, cols)
                x = pad + c * (tile_w + pad)
                y = header_h + pad + r * (tile_h + pad)
                tile = _fit_tile(img_path, tile_w, tile_h)
                sheet.paste(tile, (x, y))
                # Draw subtle border & high-contrast top-left code badge
                draw.rectangle([x, y, x + tile_w - 1, y + tile_h - 1], outline=(71, 85, 105), width=1)
                badge_txt = f'#{num:02d}'
                bw = 62
                bh = 28
                draw.rectangle([x + 6, y + 6, x + 6 + bw, y + 6 + bh], fill=(194, 65, 12))
                draw.text((x + 14, y + 9), badge_txt, fill=(255, 255, 255), font=font_badge)
                manifest['codes'][code] = {
                    'category': cat,
                    'index': num,
                    'rel_path': f'{cat}/{img_path.name}',
                    'sheet': f'_sheets/{cat}_{sheet_no:02d}.jpg',
                }
                total_imgs += 1

            out_jpg = SHEETS_DIR / f'{cat}_{sheet_no:02d}.jpg'
            sheet.save(out_jpg, 'JPEG', quality=84, optimize=True)
            cat_sheets.append(f'_sheets/{out_jpg.name}')
            total_sheets += 1

        manifest['categories'][cat] = {
            'count': len(imgs),
            'sheets': cat_sheets,
        }

    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Built {total_sheets} selection sheets covering {total_imgs} images across {len(manifest["categories"])} categories -> {SHEETS_DIR}')


def list_sheets():
    if not MANIFEST_PATH.is_file():
        raise SystemExit('Manifest not found; run: python3 reference_sheets.py build')
    m = json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))
    print(f'Reference Library Selection Sheets ({REF_DIR}):')
    for cat, info in m['categories'].items():
        first_sheet = REF_DIR / info['sheets'][0]
        more = f' (+{len(info["sheets"])-1} more)' if len(info['sheets']) > 1 else ''
        print(f'  {cat:12s} ({info["count"]:2d}张) -> {first_sheet}{more}')


def lookup_codes(codes):
    if not MANIFEST_PATH.is_file():
        raise SystemExit('Manifest not found; run: python3 reference_sheets.py build')
    m = json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))
    cmap = m.get('codes', {})
    for raw in codes:
        key = raw.strip()
        # Normalize e.g. '封面#7' -> '封面#07'
        if '#' in key:
            c, n = key.rsplit('#', 1)
            if n.isdigit():
                key = f'{c}#{int(n):02d}'
        hit = cmap.get(key)
        if not hit:
            print(f'[NOT FOUND] {raw}')
        else:
            full = REF_DIR / hit['rel_path']
            print(f'{key:16s} -> {full}')


def main():
    ap = argparse.ArgumentParser(description='Build and query numbered visual selection sheets for reference-library')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('build', help='Generate 4x3 numbered JPEG sheets for all categories')
    sub.add_parser('list', help='List categories and their selection sheet paths')
    lp = sub.add_parser('lookup', help='Resolve picked codes like 封面#07 to exact image paths')
    lp.add_argument('codes', nargs='+')
    args = ap.parse_args()
    if args.cmd == 'build':
        build_sheets()
    elif args.cmd == 'list':
        list_sheets()
    elif args.cmd == 'lookup':
        lookup_codes(args.codes)


if __name__ == '__main__':
    main()
