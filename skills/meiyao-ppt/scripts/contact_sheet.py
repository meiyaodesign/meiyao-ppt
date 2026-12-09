#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stitch slide screenshots into numbered 3x3 contact sheets for fast, low-token visual review.

For a 36-page deck, produces 4 crisp contact sheets (9 slides per sheet) instead
of opening 36 individual images — cutting vision token usage by ~85%.

Usage:
    python3 contact_sheet.py 'decks/demo/build/real/pages/*.png' --out decks/demo/build/sheets
"""
import argparse
import glob
import math
import re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


def _natural_key(path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', Path(path).name)]


def _load_font(size):
    for cand in (
        '/System/Library/Fonts/Helvetica.ttc',
        '/System/Library/Fonts/SFNS.ttf',
        '/Library/Fonts/Arial Bold.ttf',
    ):
        if Path(cand).is_file():
            try:
                return ImageFont.truetype(cand, size)
            except OSError:
                pass
    return ImageFont.load_default()


def build_sheets(paths, out_dir, cols=3, rows=3, tile_w=640, tile_h=360, gap=16, margin=20):
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    per_sheet = cols * rows
    total = len(paths)
    if total == 0:
        raise SystemExit('No images matched')

    sheet_w = margin * 2 + cols * tile_w + (cols - 1) * gap
    sheet_h = margin * 2 + rows * tile_h + (rows - 1) * gap
    font = _load_font(22)
    written = []

    for s_idx in range(math.ceil(total / per_sheet)):
        chunk = paths[s_idx * per_sheet:(s_idx + 1) * per_sheet]
        canvas = Image.new('RGB', (sheet_w, sheet_h), (241, 245, 249))
        draw = ImageDraw.Draw(canvas)

        for i, img_path in enumerate(chunk):
            r, c = divmod(i, cols)
            x = margin + c * (tile_w + gap)
            y = margin + r * (tile_h + gap)
            im = Image.open(img_path).convert('RGB')
            im.thumbnail((tile_w, tile_h), Image.Resampling.LANCZOS)
            # Center inside tile
            ox = x + (tile_w - im.width) // 2
            oy = y + (tile_h - im.height) // 2
            draw.rectangle([x - 1, y - 1, x + tile_w + 1, y + tile_h + 1], outline=(203, 213, 225), width=2)
            canvas.paste(im, (ox, oy))

            # High-contrast page badge in top-left corner
            page_no = s_idx * per_sheet + i + 1
            label = f'P{page_no:02d}'
            draw.rectangle([x + 8, y + 8, x + 76, y + 40], fill=(15, 23, 42))
            draw.text((x + 18, y + 12), label, fill=(245, 158, 11), font=font)

        sheet_path = out / f'sheet_{s_idx + 1:02d}.png'
        canvas.save(sheet_path, 'PNG', optimize=True)
        written.append(sheet_path)
        print(f'sheet -> {sheet_path} ({len(chunk)} slides)')
    return written


def main():
    ap = argparse.ArgumentParser(description='Create 3x3 numbered contact sheets from slide PNGs')
    ap.add_argument('inputs', nargs='+', help='Image paths or glob patterns')
    ap.add_argument('--out', required=True, help='Output directory for sheet_XX.png')
    ap.add_argument('--cols', type=int, default=3)
    ap.add_argument('--rows', type=int, default=3)
    args = ap.parse_args()

    matched = []
    for pat in args.inputs:
        hits = glob.glob(pat)
        matched.extend(hits if hits else ([pat] if Path(pat).is_file() else []))
    matched = sorted(dict.fromkeys(matched), key=_natural_key)
    build_sheets(matched, args.out, cols=args.cols, rows=args.rows)


if __name__ == '__main__':
    main()
