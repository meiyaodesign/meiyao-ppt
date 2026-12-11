#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Dual-library visual selection sheets & dynamic Top-12 best-fit search for meiyao-ppt.

Covers BOTH:
  1) All 18 reference-library categories (524 images)
  2) All 6 template categories across 36 built-in PPTX templates (674 preview pages)
Total: ~1,198 pages indexed with local Pillow visual features (tone: light/dark,
dominant color families: red/blue/green/warm/purple/neutral) + layout/style metadata.

Usage:
    python3 reference_sheets.py build
    python3 reference_sheets.py list
    python3 reference_sheets.py search --category 封面 --tone light --color red --query "企业 商务" --out /tmp/pick.jpg
    python3 reference_sheets.py lookup "封面#07" "t01p04"
"""
import argparse
import colorsys
import json
import os
import re
from collections import Counter
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
ASSETS = Path(os.environ.get('MEIYAO_PPT_ASSETS_DIR') or (SKILL / 'assets'))
REF_DIR = ASSETS / 'reference-library'
REF_META_PATH = REF_DIR / '_refs' / 'references.json'
TPL_DIR = ASSETS / 'templates'
TPL_CATALOG = TPL_DIR / 'catalog.json'
SHEETS_DIR = REF_DIR / '_sheets'
MANIFEST_PATH = SHEETS_DIR / 'manifest.json'
EXTS = {'.jpg', '.jpeg', '.png', '.webp'}

COLOR_ALIAS = {
    '红': 'red', '赤': 'red', '绛': 'red', '粉': 'red', 'red': 'red',
    '蓝': 'blue', '青': 'blue', '靛': 'blue', '科技蓝': 'blue', 'blue': 'blue',
    '绿': 'green', '墨绿': 'green', '森': 'green', '青绿': 'green', 'green': 'green', 'teal': 'green',
    '暖': 'warm', '橙': 'warm', '黄': 'warm', '金': 'warm', '米': 'warm', '棕': 'warm', 'warm': 'warm', 'orange': 'warm', 'yellow': 'warm',
    '紫': 'purple', 'purple': 'purple',
    '黑': 'neutral', '白': 'neutral', '灰': 'neutral', '极简': 'neutral', 'neutral': 'neutral',
}
TONE_ALIAS = {
    '深': 'dark', '暗': 'dark', '黑': 'dark', 'dark': 'dark',
    '浅': 'light', '亮': 'light', '白': 'light', 'light': 'light',
}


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


def _analyze_visuals(img_path):
    """Fast local Pillow tone (light/dark) + accent color family extractor."""
    try:
        im = Image.open(img_path).convert('RGB').resize((64, 36), Image.Resampling.BILINEAR)
        px = list(im.getdata())
    except Exception:
        return 'light', ['neutral']
    n = len(px) or 1
    lum_sum = 0.0
    buckets = Counter()
    sat_cnt = 0
    for r, g, b in px:
        lum_sum += 0.299 * r + 0.587 * g + 0.114 * b
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        if s >= 0.22 and v >= 0.16:
            sat_cnt += 1
            deg = h * 360.0
            if deg < 18 or deg >= 335:
                buckets['red'] += 1
            elif deg < 68:
                buckets['warm'] += 1
            elif deg < 178:
                buckets['green'] += 1
            elif deg < 258:
                buckets['blue'] += 1
            else:
                buckets['purple'] += 1
    tone = 'dark' if (lum_sum / n) < 118 else 'light'
    if sat_cnt / n < 0.035 or not buckets:
        colors = ['neutral']
    else:
        colors = [c for c, cnt in buckets.most_common(2) if cnt >= sat_cnt * 0.18]
        if not colors:
            colors = [buckets.most_common(1)[0][0]]
    return tone, colors


def _page_src(p):
    if isinstance(p, str):
        return p
    if isinstance(p, dict):
        return p.get('src') or p.get('image') or p.get('path') or p.get('file') or ''
    return ''


def _draw_sheet_image(title_text, tile_items, out_path, cols=4, rows=3, tile_w=420, tile_h=240, pad=14, header_h=44):
    font_hd = _load_font(22)
    font_badge = _load_font(16)
    actual_rows = max(1, (len(tile_items) + cols - 1) // cols)
    W = pad + cols * (tile_w + pad)
    H = header_h + pad + actual_rows * (tile_h + pad)
    sheet = Image.new('RGB', (W, H), (24, 27, 33))
    draw = ImageDraw.Draw(sheet)
    draw.text((pad, 10), title_text, fill=(248, 250, 252), font=font_hd)
    for bi, item in enumerate(tile_items):
        r, c = divmod(bi, cols)
        x = pad + c * (tile_w + pad)
        y = header_h + pad + r * (tile_h + pad)
        tile = _fit_tile(item['img_path'], tile_w, tile_h)
        sheet.paste(tile, (x, y))
        draw.rectangle([x, y, x + tile_w - 1, y + tile_h - 1], outline=(71, 85, 105), width=1)
        badge_txt = item['badge']
        cjk = sum(1 for ch in badge_txt if ord(ch) > 127)
        latin = len(badge_txt) - cjk
        bw = max(62, int(20 + cjk * 17 + latin * 10))
        bh = 28
        draw.rectangle([x + 6, y + 6, x + 6 + bw, y + 6 + bh], fill=item['badge_rgb'])
        draw.text((x + 12, y + 8), badge_txt, fill=(255, 255, 255), font=font_badge)
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, 'JPEG', quality=84, optimize=True)


def _render_category_sheets(cat_label, entries, cols, rows, badge_rgb, manifest):
    per_sheet = cols * rows
    cat_sheets = []
    for s_idx in range(0, len(entries), per_sheet):
        batch = entries[s_idx:s_idx + per_sheet]
        sheet_no = s_idx // per_sheet + 1
        sheet_rel = f'_sheets/{cat_label}_{sheet_no:02d}.jpg'
        tile_items = []
        for bi, entry in enumerate(batch):
            num = s_idx + bi + 1
            code_cat = f'{cat_label}#{num:02d}'
            primary_code = entry.get('alias') or code_cat
            rec = {
                'code': primary_code,
                'source': entry['source'],
                'category': cat_label,
                'index': num,
                'root': entry['root'],
                'rel_path': entry['rel_path'],
                'sheet': sheet_rel,
                'tone': entry['tone'],
                'colors': entry['colors'],
                'tags': entry.get('tags') or [],
            }
            if entry.get('template_id'):
                rec['template_id'] = entry['template_id']
                rec['template_name'] = entry.get('template_name', '')
                rec['slide_no'] = entry.get('slide_no', 1)
                rec['deck_rel'] = entry.get('deck_rel', '')
            manifest['items'].append(rec)
            manifest['codes'][code_cat] = rec
            if entry.get('alias'):
                manifest['codes'][entry['alias']] = rec
            tile_items.append({
                'img_path': entry['img_path'],
                'badge': entry['badge'],
                'badge_rgb': badge_rgb,
            })
        out_jpg = SHEETS_DIR / f'{cat_label}_{sheet_no:02d}.jpg'
        _draw_sheet_image(
            f'{cat_label} · 选型墙 {sheet_no}（共 {len(entries)} 页，本页 #{s_idx+1:02d}~#{s_idx+len(batch):02d}）',
            tile_items, out_jpg, cols=cols, rows=rows,
        )
        cat_sheets.append(sheet_rel)
    manifest['categories'][cat_label] = {
        'source': entries[0]['source'],
        'count': len(entries),
        'sheets': cat_sheets,
    }
    return len(cat_sheets), len(entries)


def build_sheets(cols=4, rows=3):
    if not REF_DIR.is_dir():
        raise SystemExit(f'Reference library not found: {REF_DIR}')
    SHEETS_DIR.mkdir(parents=True, exist_ok=True)
    for old in SHEETS_DIR.glob('*.jpg'):
        old.unlink()

    # Load existing references.json tags if present
    ref_meta = {}
    if REF_META_PATH.is_file():
        try:
            rd = json.loads(REF_META_PATH.read_text(encoding='utf-8'))
            for a in rd.get('assets') or []:
                rel = a.get('relative') or ''
                if rel:
                    ref_meta[rel] = a
        except Exception:
            pass

    manifest = {'categories': {}, 'codes': {}, 'items': []}
    ref_sheets, ref_imgs = 0, 0
    tpl_sheets, tpl_imgs = 0, 0

    # 1. All 18 reference-library categories
    cats = sorted(p for p in REF_DIR.iterdir() if p.is_dir() and not p.name.startswith('_'))
    for cat_dir in cats:
        cat = cat_dir.name
        imgs = sorted(f for f in cat_dir.iterdir() if f.is_file() and f.suffix.lower() in EXTS)
        if not imgs:
            continue
        entries = []
        for i, p in enumerate(imgs, start=1):
            rel = f'{cat}/{p.name}'
            tone, colors = _analyze_visuals(p)
            meta = ref_meta.get(rel) or {}
            tags = list({cat, *(meta.get('layout') or []), *(meta.get('relation') or []), *(meta.get('keywords') or [])})
            entries.append({
                'source': 'reference',
                'root': 'reference-library',
                'img_path': p,
                'rel_path': rel,
                'badge': f'#{i:02d}',
                'tone': tone,
                'colors': colors,
                'tags': tags,
            })
        ns, ni = _render_category_sheets(cat, entries, cols, rows, (194, 65, 12), manifest)
        ref_sheets += ns
        ref_imgs += ni

    # 2. All 36 built-in PPTX template preview pages (interleaved across templates per category)
    if TPL_CATALOG.is_file():
        cdata = json.loads(TPL_CATALOG.read_text(encoding='utf-8'))
        by_cat_tpls = {}
        for t in cdata.get('templates') or []:
            tid = t.get('id') or ''
            tname = t.get('name') or ''
            tcat = t.get('category') or '其他'
            deck_rel = t.get('file') or t.get('deck') or ''
            base_tags = [tcat, tname, *(t.get('tags') or [])]
            if t.get('description'):
                base_tags.append(t['description'])
            pages = (t.get('preview') or {}).get('pages') or []
            tpl_entries = []
            for p_idx, p in enumerate(pages, start=1):
                rel = _page_src(p).lstrip('/')
                if not rel:
                    continue
                full = TPL_DIR / rel
                if not full.is_file():
                    continue
                tone, colors = _analyze_visuals(full)
                alias = f'{tid}p{p_idx:02d}'
                role_tags = []
                if p_idx == 1:
                    role_tags.append('封面')
                elif p_idx == 2:
                    role_tags.append('目录页')
                elif p_idx == len(pages):
                    role_tags.append('结尾页')
                tpl_entries.append({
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
                    'tone': tone,
                    'colors': colors,
                    'tags': base_tags + role_tags,
                })
            if tpl_entries:
                by_cat_tpls.setdefault(tcat, []).append(tpl_entries)

        # Round-robin interleave across templates in each category so every sheet shows diverse templates
        for tcat in sorted(by_cat_tpls):
            lists = by_cat_tpls[tcat]
            interleaved = []
            max_len = max(len(lst) for lst in lists)
            for idx in range(max_len):
                for lst in lists:
                    if idx < len(lst):
                        interleaved.append(lst[idx])
            ns, ni = _render_category_sheets(f'模板-{tcat}', interleaved, cols, rows, (29, 78, 216), manifest)
            tpl_sheets += ns
            tpl_imgs += ni

    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(
        f'Built {ref_sheets + tpl_sheets} selection sheets with visual tone/color index covering '
        f'{ref_imgs + tpl_imgs} pages (refs: {ref_imgs}, templates: {tpl_imgs}) -> {SHEETS_DIR}'
    )


def search_best_fit(category='', tone='', color='', query='', source='all', page=1, limit=12, out=''):
    if not MANIFEST_PATH.is_file():
        raise SystemExit('Manifest not found; run: python3 reference_sheets.py build')
    m = json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))
    items = m.get('items') or []
    cat_q = (category or '').strip()
    tone_q = TONE_ALIAS.get((tone or '').strip().lower(), (tone or '').strip().lower())
    color_q = COLOR_ALIAS.get((color or '').strip().lower(), (color or '').strip().lower())
    q_terms = [w.strip().lower() for w in re.split(r'[\s,，、/]+', query or '') if w.strip()]

    scored = []
    for it in items:
        if source != 'all' and it.get('source') != source:
            continue
        score = 0
        it_cat = it.get('category') or ''
        tags_str = ' '.join(str(x) for x in (it.get('tags') or [])).lower()
        # 1. Category / page-type relevance (highest weight)
        if cat_q:
            if it_cat == cat_q:
                score += 60
            elif cat_q in it_cat or cat_q.lower() in tags_str:
                score += 42
            else:
                continue  # Keep category filter strict when explicitly requested
        # 2. Tone match (light / dark)
        if tone_q:
            if it.get('tone') == tone_q:
                score += 24
            else:
                score -= 10
        # 3. Color family match
        if color_q:
            it_cols = it.get('colors') or []
            if it_cols and it_cols[0] == color_q:
                score += 28
            elif color_q in it_cols:
                score += 18
            elif color_q in tags_str:
                score += 14
        # 4. Query keyword matching
        for qt in q_terms:
            mapped_c = COLOR_ALIAS.get(qt)
            mapped_t = TONE_ALIAS.get(qt)
            if qt in tags_str or qt in it_cat.lower():
                score += 15
            if mapped_c and mapped_c in (it.get('colors') or []):
                score += 12
            if mapped_t and it.get('tone') == mapped_t:
                score += 10
        # Slight preference for non-neutral rich layouts if no filter specified
        if not cat_q and not tone_q and not color_q and not q_terms:
            score += 1
        scored.append((score, it))

    scored.sort(key=lambda kv: (-kv[0], kv[1].get('code', '')))
    start = max(0, (page - 1) * limit)
    batch = scored[start:start + limit]
    if not batch:
        print('未匹配到符合条件的素材页，请放宽 --category / --tone / --color 条件重试。')
        return

    tile_items = []
    print(f'精准选型 Top {start+1}~{start+len(batch)}（总命中 {len(scored)} 页）:')
    for rank, (sc, it) in enumerate(batch, start=start + 1):
        base = TPL_DIR if it.get('root') == 'templates' else REF_DIR
        full = base / it['rel_path']
        code = it['code']
        extra = f" [{it['template_id']}《{it.get('template_name','')}》p{it.get('slide_no')}]" if it.get('template_id') else ''
        print(f"  {rank:2d}. {code:16s} score={sc:3d} tone={it['tone']:5s} color={','.join(it['colors']):12s}{extra}  {full}")
        tile_items.append({
            'img_path': full,
            'badge': code,
            'badge_rgb': (29, 78, 216) if it.get('source') == 'template' else (194, 65, 12),
        })

    if out:
        desc = ' '.join(x for x in (
            f'页型:{cat_q}' if cat_q else '',
            f'明暗:{tone_q}' if tone_q else '',
            f'色系:{color_q}' if color_q else '',
            f'关键词:{query}' if query else '',
        ) if x) or '全库综合'
        _draw_sheet_image(f'精准选型墙（{desc} · 第 {page} 页，共命中 {len(scored)} 页）', tile_items, out)
        print(f'sheet -> {Path(out).resolve()}')


def list_sheets():
    if not MANIFEST_PATH.is_file():
        raise SystemExit('Manifest not found; run: python3 reference_sheets.py build')
    m = json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))
    print(f'Dual-Library Visual Selection Sheets ({SHEETS_DIR}):')
    for group, title in (('reference', '一、内置参考图库（18 分类）'), ('template', '二、36 套模板内页库（6 分类 · 已跨模板混排）')):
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
    ap = argparse.ArgumentParser(description='Dual-library visual selection sheets & best-fit Top-12 search')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('build', help='Generate 4x3 sheets + local visual tone/color index')
    sub.add_parser('list', help='List all categories and their selection sheet paths')

    sp = sub.add_parser('search', help='Dynamically build a Top-12 best-fit 4x3 sheet by category/tone/color/query')
    sp.add_argument('--category', default='', help='Page type, e.g. 封面, 目录页, 四段内容, 逻辑图示, 图片排版')
    sp.add_argument('--tone', default='', help='light / dark (或 浅 / 深)')
    sp.add_argument('--color', default='', help='red / blue / green / warm / purple / neutral (或 红/蓝/绿/暖/黑白)')
    sp.add_argument('--query', default='', help='Style/industry keywords, e.g. "政企 科技 商务"')
    sp.add_argument('--source', default='all', choices=['all', 'reference', 'template'])
    sp.add_argument('--page', type=int, default=1, help='Pagination (1 = Top 1-12, 2 = Top 13-24)')
    sp.add_argument('--out', default='', help='Output JPEG path for dynamic 4x3 selection sheet')

    lp = sub.add_parser('lookup', help='Resolve picked codes like 封面#07 or t01p04 to exact image paths')
    lp.add_argument('codes', nargs='+')

    args = ap.parse_args()
    if args.cmd == 'build':
        build_sheets()
    elif args.cmd == 'list':
        list_sheets()
    elif args.cmd == 'search':
        search_best_fit(args.category, args.tone, args.color, args.query, args.source, args.page, 12, args.out)
    elif args.cmd == 'lookup':
        lookup_codes(args.codes)


if __name__ == '__main__':
    main()
