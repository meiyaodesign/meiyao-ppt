#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stitch slide screenshots into numbered 3x3 contact sheets for fast, low-token visual review.

v2.1 improvements:
- Places page labels in a dedicated header strip OUTSIDE each slide image so
  labels never cover slide titles, logos, or top-left badges.
- Supports explicit source page number mapping (--page-numbers, --labels,
  --page-map) so representative slides 1,2,3 corresponding to source pages
  1,3,4 display P01, P03, P04 instead of sequential P01, P02, P03.
- Writes sheets-manifest.json with source file sha256 digests so updated images
  at the same path can be detected reliably.

Usage:
    python3 contact_sheet.py 'decks/demo/build/real/pages/*.png' --out decks/demo/build/sheets
    python3 contact_sheet.py p1.png p2.png p3.png --page-numbers 1,3,4 --out build/sheets
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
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


def _format_label(val) -> str:
    if isinstance(val, int):
        return f'P{val:02d}'
    s = str(val).strip()
    if s.isdigit():
        return f'P{int(s):02d}'
    return s


def _infer_label_from_name(path: Path, fallback_index: int) -> str:
    m = re.search(r'(?:^|[^0-9])(?:p|page|slide)[-_]?(\d+)(?:[^0-9]|$)', path.stem, re.IGNORECASE)
    if m:
        return f'P{int(m.group(1)):02d}'
    if path.stem.isdigit():
        return f'P{int(path.stem):02d}'
    return f'P{fallback_index:02d}'


def resolve_labels(paths, page_numbers=None, labels=None, page_map=None) -> list[str]:
    total = len(paths)
    if labels:
        if len(labels) != total:
            raise SystemExit(f'--labels 数量 ({len(labels)}) 与图片数量 ({total}) 不一致')
        return [_format_label(x) for x in labels]

    if page_numbers:
        if len(page_numbers) != total:
            raise SystemExit(f'--page-numbers 数量 ({len(page_numbers)}) 与图片数量 ({total}) 不一致')
        return [_format_label(x) for x in page_numbers]

    if page_map is not None:
        if isinstance(page_map, list):
            if len(page_map) != total:
                raise SystemExit(f'--page-map 列表长度 ({len(page_map)}) 与图片数量 ({total}) 不一致')
            return [_format_label(x) for x in page_map]
        if isinstance(page_map, dict):
            # Support {"pages": [...]} or {"slides": [...]} or filename/index dict
            if isinstance(page_map.get('pages'), list) and len(page_map['pages']) == total:
                return [_format_label(x) for x in page_map['pages']]
            resolved = []
            for idx, p in enumerate(paths, start=1):
                pp = Path(p)
                hit = None
                for key in (str(pp), pp.name, pp.stem, str(idx)):
                    if key in page_map:
                        hit = page_map[key]
                        break
                if hit is None:
                    raise SystemExit(f'--page-map 中缺少图片 {pp.name} (第 {idx} 张) 的页号映射')
                resolved.append(_format_label(hit))
            return resolved
        raise SystemExit('--page-map JSON 必须是列表或对象')

    return [_infer_label_from_name(Path(p), idx) for idx, p in enumerate(paths, start=1)]


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_sheets(
    paths,
    out_dir,
    cols=3,
    rows=3,
    tile_w=640,
    tile_h=360,
    header_h=34,
    gap=16,
    margin=20,
    page_numbers=None,
    labels=None,
    page_map=None,
):
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    per_sheet = cols * rows
    total = len(paths)
    if total == 0:
        raise SystemExit('No images matched')

    tile_labels = resolve_labels(paths, page_numbers=page_numbers, labels=labels, page_map=page_map)

    cell_h = header_h + tile_h
    sheet_w = margin * 2 + cols * tile_w + (cols - 1) * gap
    sheet_h = margin * 2 + rows * cell_h + (rows - 1) * gap
    font = _load_font(20)
    small_font = _load_font(14)
    written = []
    manifest_sheets = []

    for s_idx in range(math.ceil(total / per_sheet)):
        start = s_idx * per_sheet
        end = min(total, start + per_sheet)
        chunk = paths[start:end]
        chunk_labels = tile_labels[start:end]
        canvas = Image.new('RGB', (sheet_w, sheet_h), (241, 245, 249))
        draw = ImageDraw.Draw(canvas)
        tile_records = []

        for i, (img_path, label) in enumerate(zip(chunk, chunk_labels)):
            r, c = divmod(i, cols)
            x = margin + c * (tile_w + gap)
            y = margin + r * (cell_h + gap)
            img_y = y + header_h

            # Outer frame around header + image
            draw.rectangle([x - 1, y - 1, x + tile_w + 1, y + cell_h + 1], outline=(203, 213, 225), width=2)

            # Dedicated header strip OUTSIDE the slide image
            draw.rectangle([x, y, x + tile_w, img_y], fill=(15, 23, 42))
            draw.text((x + 12, y + 6), label, fill=(245, 158, 11), font=font)
            src_name = Path(img_path).name
            draw.text((x + 92, y + 10), src_name, fill=(148, 163, 184), font=small_font)

            # Slide image background + centered thumbnail strictly below header strip
            draw.rectangle([x, img_y, x + tile_w, img_y + tile_h], fill=(255, 255, 255))
            p = Path(img_path)
            im = Image.open(p).convert('RGB')
            im.thumbnail((tile_w, tile_h), Image.Resampling.LANCZOS)
            ox = x + (tile_w - im.width) // 2
            oy = img_y + (tile_h - im.height) // 2
            canvas.paste(im, (ox, oy))

            tile_records.append({
                'label': label,
                'source': str(p.resolve()),
                'filename': p.name,
                'sha256': _sha256_file(p),
                'slot': {'row': r, 'col': c, 'header_box': [x, y, x + tile_w, img_y], 'image_box': [x, img_y, x + tile_w, img_y + tile_h]},
            })

        sheet_path = out / f'sheet_{s_idx + 1:02d}.png'
        canvas.save(sheet_path, 'PNG', optimize=True)
        written.append(sheet_path)
        manifest_sheets.append({'sheet': sheet_path.name, 'tiles': tile_records})
        print(f'sheet -> {sheet_path} ({len(chunk)} slides: {", ".join(chunk_labels)})')

    manifest = {'version': 2, 'header_outside_image': True, 'sheets': manifest_sheets}
    (out / 'sheets-manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return written


def main(argv=None):
    ap = argparse.ArgumentParser(description='Create 3x3 numbered contact sheets from slide PNGs')
    ap.add_argument('inputs', nargs='+', help='Image paths or glob patterns')
    ap.add_argument('--out', required=True, help='Output directory for sheet_XX.png')
    ap.add_argument('--cols', type=int, default=3)
    ap.add_argument('--rows', type=int, default=3)
    ap.add_argument('--page-numbers', default='', help='Comma-separated source page numbers matching inputs (e.g. 1,3,4)')
    ap.add_argument('--labels', default='', help='Comma-separated explicit labels matching inputs (e.g. P01,P03,P04)')
    ap.add_argument('--page-map', default='', help='JSON file mapping input filenames/indices to source page numbers')
    ap.add_argument('--preserve-order', action='store_true', help='Keep exact input order instead of natural sorting')
    args = ap.parse_args(argv)

    matched = []
    for pat in args.inputs:
        hits = glob.glob(pat)
        matched.extend(sorted(hits, key=_natural_key) if hits else ([pat] if Path(pat).is_file() else []))
    matched = list(dict.fromkeys(matched))
    if not args.preserve_order:
        matched = sorted(matched, key=_natural_key)

    page_numbers = [int(x.strip()) for x in args.page_numbers.split(',') if x.strip()] if args.page_numbers.strip() else None
    labels = [x.strip() for x in args.labels.split(',') if x.strip()] if args.labels.strip() else None
    page_map = json.loads(Path(args.page_map).read_text(encoding='utf-8')) if args.page_map.strip() else None

    build_sheets(
        matched,
        args.out,
        cols=args.cols,
        rows=args.rows,
        page_numbers=page_numbers,
        labels=labels,
        page_map=page_map,
    )


if __name__ == '__main__':
    main()
