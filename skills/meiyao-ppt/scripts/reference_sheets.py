#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate numbered 4x3 visual selection sheets for BOTH:
  1) All 18 reference-library categories (524 images)
  2) All 6 template categories across 36 built-in PPTX templates (674 preview pages)
Total: ~1,198 visual layout pages searchable via 1-read contact sheets and exact code lookup.

Usage:
    python3 reference_sheets.py build                 # generate _sheets/*.jpg + manifest.json
    python3 reference_sheets.py list                  # list all reference & template sheet paths
    python3 reference_sheets.py lookup "封面#07" "t01p04" "模板-商务汇报#05"
"""
import argparse
import json
import os
import re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
ASSETS = Path(os.environ.get('MEIYAO_PPT_ASSETS_DIR') or (SKILL / 'assets'))
REF_DIR = ASSETS / 'reference-library'
TPL_DIR = ASSETS / 'templates'
TPL_CATALOG = TPL_DIR / 'catalog.json'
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


def _page_src(p):
    if isinstance(p, str):
        return p
    if isinstance(p, dict):
        return p.get('src') or p.get('image') or p.get('path') or p.get('file') or ''
    return ''


def _render_category_sheets(cat_label, entries, cols, rows, tile_w, tile_h, pad, header_h,
                            font_hd, font_badge, badge_rgb, manifest):
    per_sheet = cols * rows
    cat_sheets = []
    for s_idx in range(0, len(entries), per_sheet):
        batch = entries[s_idx:s_idx + per_sheet]
        sheet_no = s_idx // per_sheet + 1
        actual_rows = (len(batch) + cols - 1) // cols
        W = pad + cols * (tile_w + pad)
        H = header_h + pad + actual_rows * (tile_h + pad)
        sheet = Image.new('RGB', (W, H), (24, 27, 33))
        draw = ImageDraw.Draw(sheet)
        draw.text(
            (pad, 10),
            f'{cat_label} · 选型墙 {sheet_no}（共 {len(entries)} 页，本页 #{s_idx+1:02d}~#{s_idx+len(batch):02d}）',
            fill=(248, 250, 252),
            font=font_hd,
        )
        sheet_rel = f'_sheets/{cat_label}_{sheet_no:02d}.jpg'
        for bi, entry in enumerate(batch):
            num = s_idx + bi + 1
            r, c = divmod(bi, cols)
            x = pad + c * (tile_w + pad)
            y = header_h + pad + r * (tile_h + pad)
            tile = _fit_tile(entry['img_path'], tile_w, tile_h)
            sheet.paste(tile, (x, y))
            draw.rectangle([x, y, x + tile_w - 1, y + tile_h - 1], outline=(71, 85, 105), width=1)
            badge_txt = entry['badge']
            bw = max(62, 16 + len(badge_txt) * 11)
            bh = 28
            draw.rectangle([x + 6, y + 6, x + 6 + bw, y + 6 + bh], fill=badge_rgb)
            draw.text((x + 12, y + 9), badge_txt, fill=(255, 255, 255), font=font_badge)

            code_cat = f'{cat_label}#{num:02d}'
            rec = {
                'source': entry['source'],
                'category': cat_label,
                'index': num,
                'root': entry['root'],
                'rel_path': entry['rel_path'],
                'sheet': sheet_rel,
            }
            if entry.get('template_id'):
                rec['template_id'] = entry['template_id']
                rec['template_name'] = entry.get('template_name', '')
                rec['slide_no'] = entry.get('slide_no', 1)
                rec['deck_rel'] = entry.get('deck_rel', '')
            manifest['codes'][code_cat] = rec
            if entry.get('alias'):
                manifest['codes'][entry['alias']] = rec

        out_jpg = SHEETS_DIR / f'{cat_label}_{sheet_no:02d}.jpg'
        sheet.save(out_jpg, 'JPEG', quality=83, optimize=True)
        cat_sheets.append(sheet_rel)
    manifest['categories'][cat_label] = {
        'source': entries[0]['source'],
        'count': len(entries),
        'sheets': cat_sheets,
    }
    return len(cat_sheets), len(entries)


def build_sheets(cols=4, rows=3, tile_w=420, tile_h=240, pad=14, header_h=44):
    if not REF_DIR.is_dir():
        raise SystemExit(f'Reference library not found: {REF_DIR}')
    SHEETS_DIR.mkdir(parents=True, exist_ok=True)
    for old in SHEETS_DIR.glob('*.jpg'):
        old.unlink()

    font_hd = _load_font(22)
    font_badge = _load_font(17)
    manifest = {'categories': {}, 'codes': {}}

    ref_sheets, ref_imgs = 0, 0
    tpl_sheets, tpl_imgs = 0, 0

    # 1. All 18 reference-library categories (terracotta badge)
    cats = sorted(p for p in REF_DIR.iterdir() if p.is_dir() and not p.name.startswith('_'))
    for cat_dir in cats:
        cat = cat_dir.name
        imgs = sorted(f for f in cat_dir.iterdir() if f.is_file() and f.suffix.lower() in EXTS)
        if not imgs:
            continue
        entries = [
            {
                'source': 'reference',
                'root': 'reference-library',
                'img_path': p,
                'rel_path': f'{cat}/{p.name}',
                'badge': f'#{i:02d}',
            }
            for i, p in enumerate(imgs, start=1)
        ]
        ns, ni = _render_category_sheets(
            cat, entries, cols, rows, tile_w, tile_h, pad, header_h,
            font_hd, font_badge, (194, 65, 12), manifest,
        )
        ref_sheets += ns
        ref_imgs += ni

    # 2. All 36 built-in PPTX template preview pages grouped by category (royal blue badge)
    if TPL_CATALOG.is_file():
        cdata = json.loads(TPL_CATALOG.read_text(encoding='utf-8'))
        by_cat = {}
        for t in cdata.get('templates') or []:
            tid = t.get('id') or ''
            tname = t.get('name') or ''
            tcat = t.get('category') or '其他'
            deck_rel = t.get('file') or t.get('deck') or ''
            pages = (t.get('preview') or {}).get('pages') or []
            for p_idx, p in enumerate(pages, start=1):
                rel = _page_src(p).lstrip('/')
                if not rel:
                    continue
                full = TPL_DIR / rel
                if not full.is_file():
                    continue
                alias = f'{tid}p{p_idx:02d}'
                by_cat.setdefault(tcat, []).append({
                    'source': 'template',
                    'root': 'templates',
                    'img_path': full,
                    'rel_path': rel,
                    'badge': alias,
                    'alias': alias,
                    'template_id': tid,
                    'template_name': tname,
                    'slide_no': p_idx,
                    'deck_rel': deck_rel,
                })
        for tcat in sorted(by_cat):
            ns, ni = _render_category_sheets(
                f'模板-{tcat}', by_cat[tcat], cols, rows, tile_w, tile_h, pad, header_h,
                font_hd, font_badge, (29, 78, 216), manifest,
            )
            tpl_sheets += ns
            tpl_imgs += ni

    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(
        f'Built {ref_sheets + tpl_sheets} selection sheets covering {ref_imgs + tpl_imgs} pages '
        f'(reference-library: {ref_imgs} imgs / {ref_sheets} sheets; '
        f'templates: {tpl_imgs} pages / {tpl_sheets} sheets) -> {SHEETS_DIR}'
    )


def list_sheets():
    if not MANIFEST_PATH.is_file():
        raise SystemExit('Manifest not found; run: python3 reference_sheets.py build')
    m = json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))
    print(f'Dual-Library Visual Selection Sheets ({SHEETS_DIR}):')
    for group, title in (('reference', '一、内置参考图库（18 分类）'), ('template', '二、36 套模板内页库（6 分类）')):
        cats = [(k, v) for k, v in m['categories'].items() if v.get('source', 'reference') == group]
        if not cats:
            continue
        print(f'\n{title}:')
        for cat, info in cats:
            first_sheet = REF_DIR / info['sheets'][0]
            more = f' (+{len(info["sheets"])-1} more)' if len(info['sheets']) > 1 else ''
            print(f'  {cat:14s} ({info["count"]:3d}页) -> {first_sheet}{more}')


def lookup_codes(codes):
    if not MANIFEST_PATH.is_file():
        raise SystemExit('Manifest not found; run: python3 reference_sheets.py build')
    m = json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))
    cmap = m.get('codes', {})
    for raw in codes:
        key = raw.strip()
        # Normalize '封面#7' -> '封面#07' or 't01#4' / 't01p4' -> 't01p04'
        m_tpl = re.fullmatch(r'(t\d+)[#pP](\d+)', key)
        if m_tpl:
            key = f'{m_tpl.group(1)}p{int(m_tpl.group(2)):02d}'
        elif '#' in key:
            c, n = key.rsplit('#', 1)
            if n.isdigit():
                key = f'{c}#{int(n):02d}'
        hit = cmap.get(key)
        if not hit:
            print(f'[NOT FOUND] {raw}')
        else:
            base = TPL_DIR if hit.get('root') == 'templates' else REF_DIR
            full = base / hit['rel_path']
            extra = ''
            if hit.get('template_id'):
                extra = f"  [模板 {hit['template_id']}《{hit.get('template_name','')}》第 {hit.get('slide_no')} 页]"
            print(f'{key:18s} -> {full}{extra}')


def main():
    ap = argparse.ArgumentParser(description='Build and query numbered visual selection sheets (reference-library + templates)')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('build', help='Generate 4x3 numbered JPEG sheets for reference-library & template previews')
    sub.add_parser('list', help='List all categories and their selection sheet paths')
    lp = sub.add_parser('lookup', help='Resolve picked codes like 封面#07 or t01p04 to exact image paths')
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
