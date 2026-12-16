#!/usr/bin/env python3
"""Scan PPTX templates into a structured slide-capability catalog and recommend Top-2 matches.

Works offline for all built-in templates (writing `template-capabilities.json` next to `catalog.json`)
and on-the-fly (<0.5s) for any user-supplied template PPTX.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

try:
    from platform_compat import find_assets_dir
except Exception:
    find_assets_dir = None  # type: ignore

LATIN_HEAVY_PATTERNS = (
    'montserrat', 'bebas', 'din', 'impact', 'arial black', 'helvetica neue',
    'oswald', 'anton', 'poppins', 'raleway', 'roboto black', 'inter black',
)

CLOSING_KEYWORDS = ('thank', 'thanks', '感谢', '谢谢', '聆听', '敬请', '指正', 'q&a', 'the end', '结束')
TOC_KEYWORDS = ('目录', 'contents', 'agenda', 'content', '导航')
SECTION_KEYWORDS = ('part', 'chapter', '章节', '第一部分', '第二部分', '第三部分', '第四部分', 'section')


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def _clean_text(s: str) -> str:
    return re.sub(r'\s+', ' ', (s or '')).strip()


def _iter_all_shapes(shapes):
    for sh in shapes:
        yield sh
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            try:
                yield from _iter_all_shapes(sh.shapes)
            except Exception:
                pass


def _extract_fonts_and_effects(slide) -> tuple[list[str], list[str], bool, bool]:
    """Return (all_fonts, latin_heavy_fonts, has_shadow_cards, has_dark_contrast)."""
    all_fonts: list[str] = []
    seen_fonts: set[str] = set()
    latin_heavy: list[str] = []
    seen_lh: set[str] = set()
    has_shadow = False
    has_dark_block = False

    xml_str = ''
    try:
        xml_str = slide._element.xml
        if 'outerShdw' in xml_str:
            has_shadow = True
    except Exception:
        pass

    slide_w = slide.part.package.presentation_part.presentation.slide_width or 12192000
    slide_h = slide.part.package.presentation_part.presentation.slide_height or 6858000
    slide_area = float(slide_w * slide_h)

    for sh in _iter_all_shapes(slide.shapes):
        # Detect large dark contrast block
        try:
            area_ratio = float(max(0, sh.width) * max(0, sh.height)) / slide_area
            if area_ratio >= 0.12 and sh.fill and sh.fill.type is not None:
                rgb = getattr(sh.fill.fore_color, 'rgb', None)
                if rgb is not None:
                    r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
                    if (0.299 * r + 0.587 * g + 0.114 * b) < 70:
                        has_dark_block = True
        except Exception:
            pass

        if getattr(sh, 'has_text_frame', False):
            try:
                for p in sh.text_frame.paragraphs:
                    for run in p.runs:
                        fn = run.font.name
                        if fn and fn not in seen_fonts:
                            seen_fonts.add(fn)
                            all_fonts.append(fn)
                        # Check East Asian font too
                        try:
                            ea = run._r.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}ea')
                            if ea is not None:
                                ea_name = ea.get('typeface')
                                if ea_name and ea_name not in seen_fonts:
                                    seen_fonts.add(ea_name)
                                    all_fonts.append(ea_name)
                        except Exception:
                            pass
                        if fn:
                            low = fn.lower()
                            if any(pat in low for pat in LATIN_HEAVY_PATTERNS) or (
                                ('bold' in low or 'heavy' in low or 'black' in low or 'extrabold' in low)
                                and not any('\u4e00' <= c <= '\u9fff' for c in fn)
                                and 'misans' not in low
                                and 'source han' not in low
                                and 'noto' not in low
                                and 'alibaba' not in low
                                and 'pingfang' not in low
                                and 'yahei' not in low
                                and 'simhei' not in low
                            ):
                                if fn not in seen_lh:
                                    seen_lh.add(fn)
                                    latin_heavy.append(fn)
            except Exception:
                pass

    return all_fonts, latin_heavy, has_shadow, has_dark_block


def _detect_template_cjk_fonts(all_fonts_counter: dict[str, int]) -> tuple[str, str]:
    """Infer preferred CJK heavy font and CJK body font from template's own font usage."""
    heavy_candidates = [
        'MiSans Heavy', 'MiSans Bold', 'MiSans Demibold', 'MiSans Semibold',
        'AlibabaPuHuiTi-3-85-Bold', 'Source Han Sans SC Heavy', 'Source Han Sans CN Heavy',
        'Noto Sans CJK SC Bold', 'PingFang SC Semibold', 'Microsoft YaHei',
    ]
    body_candidates = [
        'MiSans Light', 'MiSans Normal', 'MiSans Regular',
        'AlibabaPuHuiTi-3-55-Regular', 'Source Han Sans SC Regular', 'Source Han Sans CN Regular',
        'Noto Sans CJK SC Regular', 'PingFang SC Regular', 'Microsoft YaHei',
    ]
    heavy = ''
    body = ''
    lower_map = {k.lower(): k for k in all_fonts_counter}
    for cand in heavy_candidates:
        if cand.lower() in lower_map:
            heavy = lower_map[cand.lower()]
            break
    for cand in body_candidates:
        if cand.lower() in lower_map:
            body = lower_map[cand.lower()]
            break
    # Fallback when template uses MiSans family
    if not heavy and any('misans' in k for k in lower_map):
        heavy = 'MiSans Heavy'
    if not body and any('misans' in k for k in lower_map):
        body = 'MiSans Light'
    return heavy or 'MiSans Heavy', body or 'MiSans Light'


def _infer_role(
    slide_no: int,
    total_slides: int,
    texts: list[str],
    card_count: int,
    image_slots: int,
    table_slots: int,
    chart_slots: int,
) -> str:
    joined_low = ' '.join(texts).lower()
    if slide_no == 1:
        return 'cover'
    if slide_no == total_slides and (
        any(k in joined_low for k in CLOSING_KEYWORDS) or len(texts) <= 4
    ):
        return 'closing'
    if slide_no <= 3 and any(k in joined_low for k in TOC_KEYWORDS):
        return 'toc'
    if table_slots >= 1:
        return 'table'
    if chart_slots >= 1:
        return 'chart'
    # Section divider: short text, maybe "01" / "PART"
    total_chars = sum(len(t) for t in texts)
    if (
        len(texts) <= 4
        and total_chars <= 70
        and image_slots == 0
        and (any(k in joined_low for k in SECTION_KEYWORDS) or re.search(r'\b0[1-6]\b', joined_low))
    ):
        return 'section'
    if image_slots >= 2:
        return 'photo_grid'
    if card_count == 2:
        return 'compare_2'
    if card_count == 3:
        return 'cards_3'
    if card_count == 4:
        return 'cards_4'
    if card_count >= 5:
        return 'cards_5plus'
    if image_slots == 1:
        return 'text_image'
    return 'content'


def analyze_template_pptx(pptx_path: Path, tid: str = '') -> dict[str, Any]:
    prs = Presentation(str(pptx_path))
    slide_w = int(prs.slide_width or 12192000)
    slide_h = int(prs.slide_height or 6858000)
    slide_area = float(slide_w * slide_h)
    total = len(prs.slides)

    font_counts: dict[str, int] = {}
    slides_info: list[dict[str, Any]] = []

    for idx, slide in enumerate(prs.slides, start=1):
        texts: list[str] = []
        text_slots = 0
        text_capacity = 0
        image_slots = 0
        table_slots = 0
        chart_slots = 0
        shadow_card_boxes = 0
        medium_boxes = 0

        for sh in _iter_all_shapes(slide.shapes):
            area_ratio = float(max(0, sh.width) * max(0, sh.height)) / slide_area
            if getattr(sh, 'has_table', False):
                table_slots += 1
            if getattr(sh, 'has_chart', False):
                chart_slots += 1
            if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                # Ignore full-bleed background images (>70% area) and tiny icons (<0.8% area)
                if 0.008 <= area_ratio <= 0.70:
                    image_slots += 1
            if getattr(sh, 'has_text_frame', False):
                t = _clean_text(sh.text_frame.text)
                if t:
                    texts.append(t)
                    text_slots += 1
                    # Estimate safe char capacity from box area (roughly 1 char per 45000000 EMU^2 at ~14pt)
                    est = max(len(t), int((max(1, sh.width) * max(1, sh.height)) / 4.2e10))
                    text_capacity += min(est, 450)
            # Count card-like rectangles (rounded or regular rects of 4%..35% slide area)
            if sh.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE and 0.04 <= area_ratio <= 0.38:
                try:
                    if 'outerShdw' in sh._element.xml:
                        shadow_card_boxes += 1
                    else:
                        medium_boxes += 1
                except Exception:
                    medium_boxes += 1

        all_fonts, latin_heavy, has_shadow, has_dark = _extract_fonts_and_effects(slide)
        for fn in all_fonts:
            font_counts[fn] = font_counts.get(fn, 0) + 1

        # Infer card count from shadow cards or numbered badges (01/02/03/04)
        num_badges = len({m for t in texts for m in re.findall(r'^0([1-8])$', t)})
        card_count = shadow_card_boxes if shadow_card_boxes >= 2 else (
            num_badges if num_badges >= 2 else (medium_boxes if 2 <= medium_boxes <= 6 else 0)
        )

        role = _infer_role(idx, total, texts, card_count, image_slots, table_slots, chart_slots)
        headings = [t[:28] for t in texts if 2 <= len(t) <= 36][:3]

        slides_info.append({
            'slide_no': idx,
            'role': role,
            'text_slots': text_slots,
            'text_capacity_chars': min(text_capacity, 1500),
            'card_count': card_count,
            'image_slots': image_slots,
            'table_slots': table_slots,
            'chart_slots': chart_slots,
            'has_shadow_cards': has_shadow,
            'has_dark_contrast': has_dark,
            'latin_heavy_fonts': latin_heavy,
            'sample_headings': headings,
        })

    cjk_heavy, cjk_body = _detect_template_cjk_fonts(font_counts)
    return {
        'id': tid or pptx_path.stem,
        'file': pptx_path.name,
        'source_sha256': _sha256_file(pptx_path),
        'slide_count': total,
        'slide_width_emu': slide_w,
        'slide_height_emu': slide_h,
        'cjk_heavy_font': cjk_heavy,
        'cjk_body_font': cjk_body,
        'top_fonts': sorted(font_counts.keys(), key=lambda k: -font_counts[k])[:10],
        'slides': slides_info,
    }


def _infer_source_page_profile(src_slide: dict[str, Any], idx: int, total: int) -> dict[str, Any]:
    texts = []
    for key in ('texts', 'text_blocks', 'shapes'):
        val = src_slide.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    t = _clean_text(item)
                    if t:
                        texts.append(t)
                elif isinstance(item, dict):
                    t = _clean_text(str(item.get('text') or item.get('content') or ''))
                    if t:
                        texts.append(t)
    if not texts and src_slide.get('text'):
        texts = [_clean_text(str(src_slide.get('text')))]

    joined_low = ' '.join(texts).lower()
    total_chars = sum(len(t) for t in texts)
    tables = src_slide.get('tables') or []
    images = src_slide.get('images') or []
    charts = src_slide.get('charts') or []

    # Estimate semantic card/section count from numbered bullets or distinct paragraphs
    numbered = len({m for t in texts for m in re.findall(r'(?:^|\s)(?:0?[1-6][\.、:：\s]|（[一二三四五六]）|[一二三四五六]、)', t)})
    est_cards = numbered if 2 <= numbered <= 6 else (min(4, max(2, len(texts) - 1)) if 3 <= len(texts) <= 6 else 0)

    if idx == 1:
        role = 'cover'
    elif idx == total and (any(k in joined_low for k in CLOSING_KEYWORDS) or total_chars <= 40):
        role = 'closing'
    elif idx <= 2 and any(k in joined_low for k in TOC_KEYWORDS):
        role = 'toc'
    elif len(tables) >= 1:
        role = 'table'
    elif len(charts) >= 1:
        role = 'chart'
    elif len(images) >= 2:
        role = 'photo_grid'
    elif est_cards == 2:
        role = 'compare_2'
    elif est_cards == 3:
        role = 'cards_3'
    elif est_cards == 4:
        role = 'cards_4'
    elif len(images) == 1:
        role = 'text_image'
    else:
        role = 'content'

    return {
        'page_no': int(src_slide.get('no', idx)),
        'role': role,
        'total_chars': total_chars,
        'est_cards': est_cards,
        'table_count': len(tables),
        'image_count': len(images),
        'chart_count': len(charts),
    }


def _score_match(src: dict[str, Any], tpl: dict[str, Any]) -> tuple[float, list[str], str]:
    score = 0.0
    reasons: list[str] = []
    hint = 'clone_direct'

    s_role = src['role']
    t_role = tpl['role']

    # Strong role match
    if s_role == t_role:
        score += 50.0
        reasons.append(f'页型一致({t_role})')
    elif s_role in ('cover', 'closing', 'toc'):
        # Penalize using content slides for cover/closing/toc
        score -= 40.0
    elif t_role in ('cover', 'closing', 'toc', 'section'):
        # Avoid recommending cover/closing/toc for regular content pages
        score -= 35.0

    # Table matching
    if src['table_count'] >= 2:
        if tpl['table_slots'] >= src['table_count']:
            score += 40.0
            reasons.append(f'原生双表槽位({tpl["table_slots"]})')
        else:
            hint = 'custom_html'
            if t_role in ('content', 'compare_2'):
                score += 10.0
                reasons.append('模板缺双表槽位，建议保留页眉底纹走定制页')
    elif src['table_count'] == 1:
        if tpl['table_slots'] >= 1:
            score += 35.0
            reasons.append('含原生表格槽位')
        elif t_role in ('content', 'compare_2'):
            score += 10.0
            hint = 'clone_or_custom'

    # Image matching
    if src['image_count'] >= 2:
        if tpl['image_slots'] >= 2:
            score += 32.0
            reasons.append(f'多图槽位({tpl["image_slots"]})')
        elif tpl['image_slots'] == 1:
            score += 12.0
            hint = 'clone_expand_images'
            reasons.append('含图片区，可扩展多图')
        elif tpl['card_count'] >= 2:
            score += 15.0
            hint = 'clone_insert_photos'
            reasons.append('卡片结构可嵌入等比照片')
    elif src['image_count'] == 1:
        if tpl['image_slots'] >= 1:
            score += 25.0
            reasons.append('图文槽位匹配')

    # Card count matching
    if src['est_cards'] >= 2 and s_role not in ('cover', 'closing', 'toc'):
        if tpl['card_count'] == src['est_cards']:
            score += 28.0
            reasons.append(f'卡片数精确匹配({tpl["card_count"]})')
        elif tpl['card_count'] > 0 and abs(tpl['card_count'] - src['est_cards']) == 1:
            score += 18.0
            hint = 'clone_expand_cards' if src['est_cards'] > tpl['card_count'] else 'clone_trim_cards'
            reasons.append(f'卡片数相近({tpl["card_count"]}→{src["est_cards"]}，可原生克隆增减)')
        elif tpl['card_count'] >= 2:
            score += 10.0
            hint = 'clone_expand_cards'

    # Text capacity bonus
    cap = tpl.get('text_capacity_chars', 0)
    if src['total_chars'] > 0 and s_role not in ('cover', 'closing'):
        if cap >= src['total_chars'] * 0.85:
            score += 12.0
            reasons.append('字数容量充裕')
        elif cap >= src['total_chars'] * 0.55:
            score += 5.0
        else:
            score -= 8.0

    # Visual craft bonus for shadow cards / contrast blocks on content pages
    if s_role not in ('cover', 'closing', 'toc'):
        if tpl.get('has_shadow_cards'):
            score += 4.0
        if tpl.get('has_dark_contrast'):
            score += 2.0

    return round(score, 1), reasons, hint


def recommend_template_slides(
    source_slides: list[dict[str, Any]],
    template_profile: dict[str, Any],
    top_k: int = 2,
) -> list[dict[str, Any]]:
    tpl_slides = template_profile.get('slides') or []
    total_src = len(source_slides)
    recs: list[dict[str, Any]] = []

    for idx, sl in enumerate(source_slides, start=1):
        src_prof = _infer_source_page_profile(sl, idx, total_src)
        scored = []
        for tsl in tpl_slides:
            sc, reasons, hint = _score_match(src_prof, tsl)
            scored.append({
                'template_slide_no': tsl['slide_no'],
                'template_role': tsl['role'],
                'score': sc,
                'adaptation_hint': hint,
                'reasons': reasons or [f'模板{tsl["role"]}页'],
                'card_count': tsl['card_count'],
                'image_slots': tsl['image_slots'],
                'table_slots': tsl['table_slots'],
            })
        scored.sort(key=lambda x: (-x['score'], x['template_slide_no']))
        recs.append({
            'source_page_no': src_prof['page_no'],
            'source_role': src_prof['role'],
            'source_chars': src_prof['total_chars'],
            'source_images': src_prof['image_count'],
            'source_tables': src_prof['table_count'],
            'top_matches': scored[:top_k],
        })
    return recs


def find_builtin_template_previews(template_pptx: Path) -> tuple[str, dict[int, Path]]:
    """Return (template_id, {slide_no: preview_path}) if template matches a built-in catalog entry."""
    if find_assets_dir is None:
        return '', {}
    try:
        assets_dir = find_assets_dir()
    except Exception:
        return '', {}
    if not assets_dir:
        return '', {}
    tpl_root = Path(assets_dir) / 'templates'
    catalog_path = tpl_root / 'catalog.json'
    if not catalog_path.is_file():
        return '', {}
    try:
        catalog = json.loads(catalog_path.read_text(encoding='utf-8'))
    except Exception:
        return '', {}
    tpl_sha = _sha256_file(template_pptx)
    tpl_name = template_pptx.name

    matched = None
    for entry in catalog.get('templates') or []:
        prev = entry.get('preview') or {}
        if prev.get('source_sha256') == tpl_sha:
            matched = entry
            break
    if matched is None:
        for entry in catalog.get('templates') or []:
            if entry.get('original_name') == tpl_name or Path(entry.get('path', '')).name == tpl_name:
                matched = entry
                break
    if matched is None:
        return '', {}

    tid = str(matched.get('id') or '')
    pages: dict[int, Path] = {}
    for pg in (matched.get('preview') or {}).get('pages') or []:
        no = int(pg.get('no', 0))
        rel = pg.get('src') or ''
        if no and rel:
            p = tpl_root / rel
            if p.is_file():
                pages[no] = p
    return tid, pages


def load_or_analyze_template(template_pptx: Path) -> dict[str, Any]:
    """Load precomputed capability profile from template-capabilities.json if sha256 matches, else scan live."""
    tpl_sha = _sha256_file(template_pptx)
    if find_assets_dir is not None:
        try:
            assets_dir = find_assets_dir()
            if assets_dir:
                cap_path = Path(assets_dir) / 'templates' / 'template-capabilities.json'
                if cap_path.is_file():
                    data = json.loads(cap_path.read_text(encoding='utf-8'))
                    for entry in data.get('templates') or []:
                        if entry.get('source_sha256') == tpl_sha:
                            return entry
        except Exception:
            pass
    return analyze_template_pptx(template_pptx)


def build_all_builtin_catalog(templates_root: Path, out_path: Path) -> dict[str, Any]:
    catalog_path = templates_root / 'catalog.json'
    catalog = json.loads(catalog_path.read_text(encoding='utf-8')) if catalog_path.is_file() else {}
    entries = catalog.get('templates') or []
    results: list[dict[str, Any]] = []

    if entries:
        for ent in entries:
            rel = ent.get('path') or ''
            p = templates_root / rel
            if p.is_file():
                prof = analyze_template_pptx(p, tid=str(ent.get('id') or p.stem))
                prof['name'] = ent.get('name', p.stem)
                prof['category'] = ent.get('category', '')
                results.append(prof)
    else:
        for p in sorted((templates_root / 'decks').glob('*.pptx')):
            results.append(analyze_template_pptx(p))

    payload = {
        'version': '2026.12.16',
        'count': len(results),
        'templates': results,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    return payload


def main() -> int:
    ap = argparse.ArgumentParser(description='Build template capability catalog or inspect/match a template')
    ap.add_argument('--build-builtin', action='store_true', help='Scan all built-in templates into template-capabilities.json')
    ap.add_argument('--templates-root', default='', help='Override built-in templates root directory')
    ap.add_argument('--template', default='', help='Analyze a single template PPTX')
    ap.add_argument('--inventory', default='', help='Source PPTX inventory.json for Top-2 slide recommendation')
    ap.add_argument('--out', default='', help='Output JSON path')
    args = ap.parse_args()

    if args.build_builtin:
        if args.templates_root:
            root = Path(args.templates_root).resolve()
        elif find_assets_dir is not None and find_assets_dir():
            root = Path(find_assets_dir()) / 'templates'
        else:
            print('ERROR: cannot locate templates root; pass --templates-root', file=sys.stderr)
            return 1
        out_path = Path(args.out).resolve() if args.out else (root / 'template-capabilities.json')
        payload = build_all_builtin_catalog(root, out_path)
        print(f'OK: indexed {payload["count"]} templates -> {out_path}')
        return 0

    if args.template:
        tpl_path = Path(args.template).resolve()
        if not tpl_path.is_file():
            print(f'ERROR: template not found: {tpl_path}', file=sys.stderr)
            return 1
        prof = load_or_analyze_template(tpl_path)
        out_data: dict[str, Any] = {'template': prof}
        if args.inventory:
            inv = json.loads(Path(args.inventory).read_text(encoding='utf-8'))
            out_data['recommendations'] = recommend_template_slides(inv.get('slides') or [], prof)
        if args.out:
            Path(args.out).write_text(json.dumps(out_data, ensure_ascii=False, indent=2), encoding='utf-8')
            print(f'OK: wrote {args.out}')
        else:
            print(json.dumps(out_data, ensure_ascii=False, indent=2))
        return 0

    ap.print_help()
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
