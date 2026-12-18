#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Normalize sectioned Markdown (outline.md) or shallow JSON (outline.json) into a render-ready plan.json.

Design principles (3-party consensus):
  - Input is sectioned Markdown (`## 1. 标题` + `key: value` + `- 要点`) OR shallow JSON,
    NEVER fragile single-line Markdown tables that break on commas/semicolons/pipes.
  - 10 Golden Structural Families are the *preferred recommendation set*, NEVER a closed whitelist;
    all 24 existing render_plan layouts and `mode: hero` custom HTML slides are preserved.
  - Automatically derives internal bookkeeping artifacts (`plan.json`, `normalize-report.md`,
    `capacity-check.json`, `design-spec.md`, `style.md`, `tone.txt`, `asset-map.md`),
    while NEVER fabricating user authorization (`outline-approval.json`, `image-policy.json`,
    `representative-approval.json` must come from real user confirmation).
  - Provides source-vs-PPTX content completeness verification (`--verify-pptx`).

Usage:
    python3 plan_lite.py --deck decks/demo
    python3 plan_lite.py --deck decks/demo --input plan/outline.md
    python3 plan_lite.py --deck decks/demo --verify-pptx decks/demo/final.pptx
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
from platform_compat import find_assets_dir

SKILL = HERE.parent
ASSETS = find_assets_dir(SKILL)
DEFAULT_TASTE = ASSETS / 'taste' / 'default.json'

# 10 Golden Structural Families (preferred recommendation set, NOT a closed whitelist)
GOLDEN_FAMILIES = (
    'cover',          # 1. cover-hero / cover-split
    'agenda',         # 2. navigation-agenda
    'section',        # 3. navigation-section
    'cards',          # 4. cards-grid (2x2 / 3col / 2x3 / 2x4)
    'feature-split',  # 5. image-text / big-screenshot split (mandatory for enterprise/software decks)
    'steps',          # 6. process-horizontal
    'table',          # 7. comparison-table
    'chart',          # 8. data-chart (column / stacked_column / combo / doughnut / line)
    'hierarchy',      # 9. hierarchy-layered (layered architecture)
    'closing',        # 10. closing-cta (+ statement-big-number alias)
)

LAYOUT_ALIASES = {
    'cover-hero': 'cover',
    'cover-split': 'cover',
    'navigation-agenda': 'agenda',
    'navigation-section': 'section',
    'cards-grid': 'cards',
    'image-text': 'feature-split',
    'evidence-split': 'feature-split',
    'screenshot-split': 'feature-split',
    'process-horizontal': 'steps',
    'timeline-horizontal': 'steps',
    'comparison-table': 'table',
    'data-chart': 'chart',
    'hierarchy-layered': 'hierarchy',
    'architecture': 'hierarchy',
    'statement-big-number': 'statement',
    'closing-cta': 'closing',
}

RELATION_TO_LAYOUT = {
    'framing': 'cover',
    'cover': 'cover',
    'agenda': 'agenda',
    'navigation': 'agenda',
    'section': 'section',
    'parallel': 'cards',
    'parallel-points': 'cards',
    'pain-points': 'cards',
    'capabilities': 'cards',
    'evidence': 'feature-split',
    'screenshot': 'feature-split',
    'product-ui': 'feature-split',
    'process': 'steps',
    'sequence': 'steps',
    'workflow': 'steps',
    'timeline': 'steps',
    'comparison': 'compare',
    'table': 'table',
    'data': 'chart',
    'trend': 'chart',
    'breakdown': 'chart',
    'architecture': 'hierarchy',
    'layered': 'hierarchy',
    'hierarchy': 'hierarchy',
    'statement': 'statement',
    'kpi': 'statement',
    'closing': 'closing',
}

STYLE_TONE = {
    'l1': 'light', 'l2': 'light', 'l3': 'light', 'l4': 'light', 'l5': 'light', 'l6': 'light',
    'd1': 'dark', 'd2': 'dark', 'd3': 'dark', 'd4': 'dark',
}

SKIN_TO_THEME = {
    'l1': 'energy-blue',
    'l2': 'eco-green',
    'l3': 'tech-slate',
    'l4': 'gov-red',
    'l5': 'eco-green',
    'l6': 'energy-blue',
    'd1': 'tech-slate',
    'd2': 'tech-slate',
    'd3': 'energy-blue',
    'd4': 'gov-red',
}

GB_VERIFIED_LAYOUTS = ('gb-system-architecture', 'gb-capability-matrix', 'gb-product-showcase')


def _split_item_title_desc(text: str) -> tuple[str, str]:
    """Split '标题：说明' or 'Title: desc' into (name, desc) without inventing any copy."""
    s = str(text or '').strip()
    if not s:
        return '', ''
    for sep in ('：', ':'):
        idx = s.find(sep)
        if 0 < idx <= 28:
            left = s[:idx].strip()
            right = s[idx + 1:].strip()
            if left:
                return left, right
    return s, ''


def _adapt_to_gb_component(page: dict, target_layout: str) -> tuple[dict | None, list[dict]]:
    """Adapt flat outline items/images into a verified gb-* component spec without fabricating facts.

    Returns (adapted_fields_dict, issues). When adapted_fields_dict is None, the page cannot
    safely fit the component without truncation and should keep its fallback layout.
    """
    import gb_components

    items = page.get('items') or []
    imgs = [im for im in (page.get('images') or []) if isinstance(im, dict) and str(im.get('path') or '').strip()]
    icons_hint = page.get('icons') or []
    candidate = dict(page)

    if target_layout == 'gb-capability-matrix':
        if not candidate.get('cards'):
            if not (1 <= len(items) <= 8):
                return None, [{'detail': f'cards count {len(items)} out of 1..8'}]
            cards = []
            for i, it in enumerate(items):
                name, desc = _split_item_title_desc(it.get('text') if isinstance(it, dict) else str(it))
                card = {'name': name, 'desc': desc}
                if i < len(icons_hint) and str(icons_hint[i]).strip():
                    card['icon'] = str(icons_hint[i]).strip()
                else:
                    card['icon'] = name
                cards.append(card)
            candidate['cards'] = cards
        chk = gb_components.validate_spec('gb-capability-matrix', candidate)
        if not chk['fit']:
            return None, chk['issues']
        return {'cards': candidate['cards']}, []

    if target_layout == 'gb-system-architecture':
        if not candidate.get('layers'):
            if not (2 <= len(items) <= 5):
                return None, [{'detail': f'layers count {len(items)} out of 2..5'}]
            n_layers = len(items)
            layers = []
            for i, it in enumerate(items):
                name, desc = _split_item_title_desc(it.get('text') if isinstance(it, dict) else str(it))
                raw_mods = [m.strip() for m in re.split(r'[、，,;；]+', desc) if m.strip()] if desc else []
                max_mods = 6 if (not imgs and not candidate.get('pillars')) else 5
                if 2 <= len(raw_mods) <= max_mods and all(len(m) <= 20 for m in raw_mods):
                    mods, role = raw_mods, ''
                elif desc:
                    if len(desc) <= 28:
                        mods, role = [desc], ''
                    else:
                        mods, role = [], desc
                else:
                    mods, role = [], ''
                layers.append({
                    'tier': f'L{n_layers - i}',
                    'name': name,
                    'role': role,
                    'modules': mods,
                    'icon': (str(icons_hint[i]).strip() if i < len(icons_hint) and str(icons_hint[i]).strip() else name),
                })
            candidate['layers'] = layers
        if imgs and not candidate.get('screens') and not candidate.get('pillars') and len(imgs) <= 2:
            candidate['screens'] = [
                {'file': str(im['path']).strip(), 'caption': str(im.get('alt') or '').strip()}
                for im in imgs
            ]
        if page.get('lead') and not candidate.get('left_sub'):
            candidate['left_sub'] = str(page['lead']).strip()
        chk = gb_components.validate_spec('gb-system-architecture', candidate)
        if not chk['fit']:
            return None, chk['issues']
        out = {'layers': candidate['layers']}
        if candidate.get('screens'):
            out['screens'] = candidate['screens']
        if candidate.get('left_sub'):
            out['left_sub'] = candidate['left_sub']
        return out, []

    if target_layout == 'gb-product-showcase':
        if not candidate.get('main_screen'):
            if not (1 <= len(imgs) <= 2):
                return None, [{'detail': f'images count {len(imgs)} out of 1..2'}]
            candidate['main_screen'] = {
                'file': str(imgs[0]['path']).strip(),
                'caption': str(imgs[0].get('alt') or '').strip(),
            }
            if len(imgs) == 2 and not candidate.get('side_screen'):
                candidate['side_screen'] = {
                    'file': str(imgs[1]['path']).strip(),
                    'caption': str(imgs[1].get('alt') or '').strip(),
                }
        has_side = bool((candidate.get('side_screen') or {}).get('file'))
        max_rc = 2 if has_side else 3
        if items and not candidate.get('right_cards') and not candidate.get('left_callouts'):
            if len(items) > max_rc + 2:
                return None, [{'detail': f'items count {len(items)} exceeds showcase capacity {max_rc + 2}'}]
            rc = []
            lc = []
            for i, it in enumerate(items):
                name, desc = _split_item_title_desc(it.get('text') if isinstance(it, dict) else str(it))
                entry = {
                    'name': name,
                    'desc': desc,
                    'icon': (str(icons_hint[i]).strip() if i < len(icons_hint) and str(icons_hint[i]).strip() else name),
                }
                if i < max_rc:
                    rc.append(entry)
                else:
                    lc.append(entry)
            candidate['right_cards'] = rc
            if lc:
                candidate['left_callouts'] = lc
        if page.get('lead') and not candidate.get('left_sub'):
            candidate['left_sub'] = str(page['lead']).strip()
        chk = gb_components.validate_spec('gb-product-showcase', candidate)
        if not chk['fit']:
            return None, chk['issues']
        out = {'main_screen': candidate['main_screen']}
        if candidate.get('side_screen'):
            out['side_screen'] = candidate['side_screen']
        if candidate.get('right_cards'):
            out['right_cards'] = candidate['right_cards']
        if candidate.get('left_callouts'):
            out['left_callouts'] = candidate['left_callouts']
        if candidate.get('left_sub'):
            out['left_sub'] = candidate['left_sub']
        return out, []

    return None, [{'detail': f'unknown target {target_layout}'}]


def stable_page_id(no: int, title: str) -> str:
    h = hashlib.sha256(f'{no}:{title}'.encode('utf-8')).hexdigest()[:12]
    return f'p-{h}'


def _parse_media_spec(val: str) -> tuple[list[dict], str | None]:
    images = []
    table_ref = None
    for tok in re.split(r'[,，]\s*', (val or '').strip()):
        tok = tok.strip()
        if not tok:
            continue
        if tok.startswith('table:'):
            table_ref = tok[6:].strip()
        elif tok.startswith('img:'):
            images.append({'path': tok[4:].strip()})
        elif tok.lower().endswith(('.png', '.jpg', '.jpeg', '.webp', '.svg')):
            images.append({'path': tok})
    return images, table_ref


def parse_sectioned_markdown(md_text: str) -> dict:
    """Parse clean sectioned Markdown (`# Title` + `## 1. Slide Title` + `key: val` + `- item`)."""
    doc = {'title': '', 'skin': '', 'brand': '', 'brand_sub': '', 'year': '', 'pages': []}
    cur = None
    for raw in md_text.splitlines():
        line = raw.strip()
        if not line or line.startswith('<!--'):
            continue
        if line.startswith('# ') and not doc['title']:
            doc['title'] = line[2:].strip()
            continue
        m_h2 = re.match(r'^##\s+(?:(?:第\s*)?(\d+)\s*[.、:：\s页]*\s*)?(.+)$', line)
        if m_h2:
            if cur is not None:
                doc['pages'].append(cur)
            no = int(m_h2.group(1)) if m_h2.group(1) else (len(doc['pages']) + 1)
            cur = {
                'no': no,
                'title': m_h2.group(2).strip(),
                'layout': '',
                'relation': '',
                'mode': 'golden',
                'variant': '',
                'lead': '',
                'items': [],
                'images': [],
                'table_ref': None,
                'chart': None,
                'icons': [],
                'notes': '',
            }
            continue
        # Key-value metadata (header or per-slide)
        m_kv = re.match(r'^([a-zA-Z_\u4e00-\u9fff-]+)\s*[:：]\s*(.+)$', line)
        if m_kv and not line.startswith('- '):
            k = m_kv.group(1).strip().lower()
            v = m_kv.group(2).strip()
            if cur is None:
                if k in ('skin', 'style', '皮肤'):
                    doc['skin'] = v
                elif k in ('brand', '品牌'):
                    doc['brand'] = v
                elif k in ('brand_sub', '副品牌'):
                    doc['brand_sub'] = v
                elif k in ('year', '年份'):
                    doc['year'] = v
                elif k in ('theme', '行业色', '主题色'):
                    doc['theme'] = v
                elif k in ('stage', '舞台', '明暗舞台'):
                    doc['stage'] = v
            else:
                if k in ('layout', '版式', 'component', '组件'):
                    cur['layout'] = v
                elif k in ('theme', '行业色'):
                    cur['theme'] = v
                elif k in ('stage', '舞台'):
                    cur['stage'] = v
                elif k in ('relation', '关系'):
                    cur['relation'] = v
                elif k in ('mode', '模式'):
                    cur['mode'] = v.lower()
                elif k in ('variant', '变体'):
                    cur['variant'] = v.lower()
                elif k in ('lead', '导语', '副标题'):
                    cur['lead'] = v
                elif k in ('media', '素材', 'image', 'images', '图片'):
                    imgs, tref = _parse_media_spec(v)
                    cur['images'].extend(imgs)
                    if tref:
                        cur['table_ref'] = tref
                elif k in ('icons', '图标'):
                    cur['icons'] = [x.strip() for x in re.split(r'[,，、\s]+', v) if x.strip()]
                elif k in ('notes', '备注', '讲稿'):
                    cur['notes'] = v
            continue
        if cur is not None and (line.startswith('- ') or line.startswith('* ')):
            txt = line[2:].strip()
            if txt:
                cur['items'].append({'text': txt})
    if cur is not None:
        doc['pages'].append(cur)
    return doc


def infer_layout(page: dict, idx: int, total: int) -> tuple[str, str]:
    """Infer best layout from explicit layout / relation / content. Preserves any explicit layout."""
    explicit = (page.get('component') or page.get('layout') or '').strip().lower()
    if explicit in ('gb-system-architecture', 'gb-capability-matrix', 'gb-product-showcase'):
        return explicit, 'verified:gb-component'
    if explicit:
        return LAYOUT_ALIASES.get(explicit, explicit), 'explicit'
    rel = (page.get('relation') or '').strip().lower()
    if rel in RELATION_TO_LAYOUT:
        return RELATION_TO_LAYOUT[rel], f'relation:{rel}'
    title = page.get('title') or ''
    items = page.get('items') or []
    imgs = page.get('images') or []
    if idx == 1:
        return 'cover', 'auto:first-page'
    if idx == total and any(k in title for k in ('致谢', '谢谢', '总结', '联系', 'Q&A', 'Thanks')):
        return 'closing', 'auto:closing-title'
    if any(k in title for k in ('目录', '议程', 'Agenda', 'Contents')):
        return 'agenda', 'auto:agenda-title'
    if page.get('chart'):
        return 'chart', 'auto:has-chart'
    if page.get('table'):
        return 'table', 'auto:has-table'
    if imgs:
        return 'feature-split', 'auto:has-image'
    if any(k in title for k in ('架构', '体系', '分层', '底座', '中台')):
        return 'hierarchy', 'auto:arch-title'
    if any(k in title for k in ('流程', '步骤', '路径', '实施', '演进', '阶段', '闭环')):
        return 'steps', 'auto:process-title'
    if 3 <= len(items) <= 8 and all(len(str(it.get('text') or it)) <= 64 for it in items):
        return 'cards', 'auto:3-8-cards'
    if len(items) == 0 and page.get('lead'):
        return 'section', 'auto:section-divider'
    return 'bullets', 'auto:safe-fallback'


def load_taste(deck: Path) -> dict:
    for cand in (deck / 'taste.json', DEFAULT_TASTE):
        if cand.is_file():
            try:
                return json.loads(cand.read_text(encoding='utf-8'))
            except Exception:
                pass
    return {'skin': 'l2', 'tone': 'light'}


def normalize_deck(deck: Path, input_path: Path | None = None, skin_override: str = '',
                   theme_override: str = '', stage_override: str = '') -> dict:
    deck.mkdir(parents=True, exist_ok=True)
    plan_dir = deck / 'plan'
    build_dir = deck / 'build'
    plan_dir.mkdir(parents=True, exist_ok=True)
    build_dir.mkdir(parents=True, exist_ok=True)

    # Pick input source: explicit --input > plan/outline.json > plan/outline.md > outline.json > outline.md > plan/plan.json
    src = input_path
    if src is None:
        for cand in (plan_dir / 'outline.json', plan_dir / 'outline.md',
                     deck / 'outline.json', deck / 'outline.md', plan_dir / 'plan.json'):
            if cand.is_file():
                src = cand
                break
    if src is None or not src.is_file():
        raise SystemExit(f'未找到输入大纲（期望 {plan_dir}/outline.md 或 outline.json 或 plan.json）')

    taste = load_taste(deck)
    if src.suffix.lower() == '.md':
        raw = parse_sectioned_markdown(src.read_text(encoding='utf-8'))
    else:
        raw = json.loads(src.read_text(encoding='utf-8'))

    raw_pages = raw.get('pages') or []
    if not raw_pages:
        raise SystemExit(f'输入大纲没有任何页面：{src}')

    skin = skin_override or raw.get('skin') or taste.get('skin') or 'l2'
    if skin not in STYLE_TONE:
        skin = 'l2'
    tone = STYLE_TONE[skin]

    existing_ids = {}
    existing_plan_path = plan_dir / 'plan.json'
    if existing_plan_path.is_file():
        try:
            old_plan = json.loads(existing_plan_path.read_text(encoding='utf-8'))
            for opg in old_plan.get('pages') or []:
                if isinstance(opg, dict) and opg.get('page_id'):
                    existing_ids[(opg.get('no'), str(opg.get('title') or '').strip())] = opg['page_id']
        except Exception:
            pass

    pages = []
    report_rows = []
    cap_issues = []
    total = len(raw_pages)

    for idx, rp in enumerate(raw_pages, start=1):
        p = dict(rp)
        p['no'] = idx
        p['title'] = str(p.get('title') or f'第 {idx} 页').strip()
        p['page_id'] = (
            p.get('page_id')
            or existing_ids.get((idx, p['title']))
            or stable_page_id(idx, p['title'])
        )
        # Normalize items into list[dict(text=...)]
        norm_items = []
        for it in (p.get('items') or []):
            if isinstance(it, str):
                if it.strip():
                    norm_items.append({'text': it.strip()})
            elif isinstance(it, dict) and str(it.get('text') or '').strip():
                norm_items.append(it)
        p['items'] = norm_items
        # Normalize lead (str/list/None -> str)
        raw_lead = p.get('lead')
        if isinstance(raw_lead, list):
            p['lead'] = '；'.join(str(x).strip() for x in raw_lead if str(x or '').strip())
        elif raw_lead is None:
            p['lead'] = ''
        else:
            p['lead'] = str(raw_lead).strip()
        # Normalize images (list[str|dict] -> list[dict(path=...)])
        norm_imgs = []
        raw_imgs = p.get('images')
        if isinstance(raw_imgs, str) and raw_imgs.strip():
            raw_imgs = [raw_imgs.strip()]
        for im in (raw_imgs or []):
            if isinstance(im, str) and im.strip():
                norm_imgs.append({'path': im.strip()})
            elif isinstance(im, dict):
                path_val = str(im.get('path') or im.get('file') or '').strip()
                if path_val:
                    im2 = dict(im)
                    im2['path'] = path_val
                    norm_imgs.append(im2)
        p['images'] = norm_imgs
        # Normalize icons (str/list -> list[str])
        raw_icons = p.get('icons')
        if isinstance(raw_icons, str):
            p['icons'] = [x.strip() for x in re.split(r'[,，、\s]+', raw_icons) if x.strip()]
        elif isinstance(raw_icons, list):
            p['icons'] = [str(x).strip() for x in raw_icons if str(x or '').strip()]
        else:
            p['icons'] = []
        # Normalize notes (list -> str, None -> '', preserve dict/str)
        raw_notes = p.get('notes')
        if isinstance(raw_notes, list):
            p['notes'] = '；'.join(str(x).strip() for x in raw_notes if str(x or '').strip())
        elif raw_notes is None:
            p['notes'] = ''
        # Resolve external table json if referenced
        if p.get('table_ref') and not p.get('table'):
            tp = Path(p['table_ref'])
            if not tp.is_absolute():
                tp = deck / tp
            if tp.is_file():
                tdata = json.loads(tp.read_text(encoding='utf-8'))
                if isinstance(tdata, dict) and tdata.get('series'):
                    p['chart'] = tdata
                else:
                    p['table'] = tdata
        p['mode'] = (p.get('mode') or 'golden').strip().lower()
        layout, how = infer_layout(p, idx, total)
        explicit_raw = (p.get('component') or p.get('layout') or '').strip().lower()

        # Auto-upgrade eligible standard structures to verified GB enterprise components
        # unless the caller explicitly pinned a legacy layout name (e.g. `layout: cards`) or `legacy: true`.
        auto_gb_map = {
            'cards': 'gb-capability-matrix',
            'hierarchy': 'gb-system-architecture',
            'feature-split': 'gb-product-showcase',
        }
        if (
            not explicit_raw
            and not p.get('legacy')
            and p['mode'] != 'hero'
            and layout in auto_gb_map
        ):
            gb_target = auto_gb_map[layout]
            adapted, _ = _adapt_to_gb_component(p, gb_target)
            if adapted is not None:
                p.update(adapted)
                layout = gb_target
                how = f'auto-gb:{gb_target}({how})'
        elif layout in GB_VERIFIED_LAYOUTS:
            # Also support outline.md authors who explicitly write `layout: gb-*` with flat `- item` bullets
            needs_adapt = (
                (layout == 'gb-capability-matrix' and not p.get('cards') and p.get('items'))
                or (layout == 'gb-system-architecture' and not p.get('layers') and p.get('items'))
                or (layout == 'gb-product-showcase' and not p.get('main_screen') and p.get('images'))
            )
            if needs_adapt:
                adapted, _ = _adapt_to_gb_component(p, layout)
                if adapted is not None:
                    p.update(adapted)

        # Capacity safety: never silently truncate
        if layout in GB_VERIFIED_LAYOUTS:
            import gb_components
            chk = gb_components.validate_spec(layout, p)
            if not chk['fit']:
                for iss in chk['issues']:
                    cap_issues.append({
                        'no': idx,
                        'page_id': p['page_id'],
                        'kind': 'gb-unfit',
                        'status': 'unfit',
                        'detail': f"{layout} 容量不适配：{iss['detail']}（建议：{iss['suggested_action']}）",
                    })
        elif layout == 'cards' and len(norm_items) > 8:
            cap_issues.append({'no': idx, 'page_id': p['page_id'], 'kind': 'cards-overflow',
                               'detail': f'{len(norm_items)} 条要点超过 cards 容量，已降级为 bullets（建议拆页）'})
            layout = 'bullets'
            how = 'downgrade:cards>8'
        elif layout not in ('cover', 'section', 'closing', 'quote') and not norm_items and not p.get('images') and not p.get('table') and not p.get('chart') and not p.get('lead'):
            cap_issues.append({'no': idx, 'page_id': p['page_id'], 'kind': 'empty-content',
                               'detail': '非封面/章节页缺少正文与素材'})
        if layout not in ('gb-system-architecture', 'gb-capability-matrix', 'gb-product-showcase'):
            char_count = sum(len(it['text']) for it in norm_items) + len(p.get('lead') or '')
            if char_count > 220 and layout not in ('table', 'bullets'):
                cap_issues.append({'no': idx, 'page_id': p['page_id'], 'kind': 'dense-copy',
                                   'detail': f'单页正文 {char_count} 字（建议 ≤180 字或拆页）'})
        p['layout'] = layout
        p['layout_source'] = how
        pages.append(p)
        report_rows.append((idx, p['page_id'], layout, p['mode'], how, p['title']))

    theme_val = (theme_override or raw.get('theme') or SKIN_TO_THEME.get(skin, 'energy-blue')).strip()
    stage_val = (stage_override or raw.get('stage') or ('dark' if tone == 'dark' else 'light')).strip()
    plan = {
        'schema_version': 1,
        'title': raw.get('title') or pages[0]['title'],
        'skin': skin,
        'tone': tone,
        'brand': raw.get('brand') or '',
        'brand_sub': raw.get('brand_sub') or '',
        'meta': raw.get('meta') or '',
        'year': raw.get('year') or '',
        'source': {'file': str(src.name), 'generator': 'plan_lite.py'},
        'pages': pages,
    }
    if theme_val:
        plan['theme'] = theme_val
    if stage_val:
        plan['stage'] = stage_val
    plan_out = plan_dir / 'plan.json'
    plan_out.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    # Auto-derive internal bookkeeping files (NEVER fabricating user approvals!)
    (build_dir / 'capacity-check.json').write_text(
        json.dumps({'schema_version': 1, 'status': 'warn' if cap_issues else 'clear', 'issues': cap_issues},
                   ensure_ascii=False, indent=2) + '\n',
        encoding='utf-8',
    )
    (deck / 'tone.txt').write_text(tone + '\n', encoding='utf-8')
    if not (deck / 'style.md').exists():
        (deck / 'style.md').write_text(
            f"# 视觉样式（自动派生）\n\n- 皮肤预设：`{skin}`（{tone}）\n"
            f"- 审美基线：`assets/taste/default.json`\n"
            f"- 正文字体：`font-family: 'Alibaba PuHuiTi 3.0';`\n",
            encoding='utf-8',
        )
    if not (deck / 'design-spec.md').exists():
        hero_nos = [str(p['no']) for p in pages if p.get('mode') == 'hero']
        (deck / 'design-spec.md').write_text(
            f'# 设计规范（自动派生）\n\n- 共 {total} 页，皮肤 `{skin}`\n'
            f'- Hero 自由构图页：{", ".join(hero_nos) if hero_nos else "无（全套走黄金版式）"}\n',
            encoding='utf-8',
        )
    if not (deck / 'asset-map.md').exists():
        alines = ['# 素材映射（自动派生）', '']
        for p in pages:
            imgs = [im.get('path') for im in (p.get('images') or []) if isinstance(im, dict) and im.get('path')]
            if imgs:
                alines.append(f"- P{p['no']:02d} {p['title']}：{', '.join(imgs)}")
        if len(alines) == 2:
            alines.append('- 本套以原生图形、图标与图表为主，暂无外链图片。')
        (deck / 'asset-map.md').write_text('\n'.join(alines) + '\n', encoding='utf-8')

    rlines = [
        '# 大纲归一化报告（plan_lite）', '',
        f'来源：`{src.name}` · 共 {total} 页 · 皮肤 `{skin}`（{tone}）', '',
        '| # | page_id | 版式 | 模式 | 推断来源 | 标题 |',
        '| --- | --- | --- | --- | --- | --- |',
    ]
    for no, pid, lay, md, how, ttl in report_rows:
        rlines.append(f"| {no:02d} | `{pid}` | `{lay}` | `{md}` | {how} | {ttl.replace('|', '/')} |")
    if cap_issues:
        rlines += ['', '## 容量告警', '']
        for ci in cap_issues:
            rlines.append(f"- 第 {ci['no']:02d} 页 [{ci['kind']}]：{ci['detail']}")
    (plan_dir / 'normalize-report.md').write_text('\n'.join(rlines) + '\n', encoding='utf-8')
    print(f'plan_lite: {total} pages normalized -> {plan_out} (skin={skin}, warnings={len(cap_issues)})')
    return plan


def verify_plan_vs_pptx(plan_path: Path, pptx_path: Path) -> list[str]:
    """Deterministic source->PPTX content check: ensure every slide's title survived in PPTX."""
    from pptx import Presentation
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    prs = Presentation(str(pptx_path))
    pages = plan.get('pages') or []
    errors = []
    if len(prs.slides) != len(pages):
        errors.append(f'页数不一致：plan={len(pages)} 页，PPTX={len(prs.slides)} 页')
    for idx, pg in enumerate(pages):
        if idx >= len(prs.slides):
            break
        sl = prs.slides[idx]
        blob = []
        for sh in sl.shapes:
            if sh.has_text_frame:
                blob.append(sh.text_frame.text)
            if sh.has_table:
                for row in sh.table.rows:
                    for cell in row.cells:
                        blob.append(cell.text)
        joined = re.sub(r'\s+', '', ' '.join(blob))
        layout = (pg.get('layout') or '').strip().lower()
        gb_display_title = (pg.get('title_hl') or '') + (pg.get('title_rest') or '')
        if layout in ('gb-system-architecture', 'gb-capability-matrix', 'gb-product-showcase') and gb_display_title.strip():
            title_clean = re.sub(r'\s+', '', gb_display_title)
        else:
            title_clean = re.sub(r'\s+', '', pg.get('title') or '') or re.sub(r'\s+', '', gb_display_title)
        if title_clean and title_clean not in joined:
            errors.append(f"第 {idx+1} 页标题缺失：{gb_display_title or pg.get('title') or title_clean}")
        # Deep Raw Spec -> HTML -> Final PPTX fidelity check for verified GB components
        if layout in ('gb-system-architecture', 'gb-capability-matrix', 'gb-product-showcase'):
            import gb_components
            slides_dir = plan_path.parent.parent / 'slides'
            cand_html = slides_dir / f'{idx+1:02d}.html'
            if cand_html.is_file():
                fid = gb_components.verify_content_fidelity(layout, pg, cand_html, pptx_path, slide_index=idx)
                if not fid['ok']:
                    if fid['missing_in_html']:
                        errors.append(f"第 {idx+1} 页 ({layout}) HTML 漏内容：{fid['missing_in_html']}")
                    if fid['missing_in_pptx']:
                        errors.append(f"第 {idx+1} 页 ({layout}) PPTX 漏内容：{fid['missing_in_pptx']}")
    return errors


def main(argv=None):
    ap = argparse.ArgumentParser(description='Normalize outline.md/outline.json -> plan.json & auto-derive internal artifacts')
    ap.add_argument('--deck', required=True)
    ap.add_argument('--input', default='', help='Optional explicit outline.md / outline.json / plan.json')
    ap.add_argument('--skin', default='', help='Optional skin override (l1-l6 / d1-d4)')
    ap.add_argument('--theme', default='', help='Optional GB component theme override (energy-blue/gov-red/eco-green/tech-slate)')
    ap.add_argument('--stage-mode', default='', help='Optional GB component stage mode override (dark/light)')
    ap.add_argument('--verify-pptx', default='', help='Verify plan.json titles & page count against built PPTX')
    args = ap.parse_args(argv)

    deck = Path(args.deck).resolve()
    if args.verify_pptx:
        errs = verify_plan_vs_pptx(deck / 'plan' / 'plan.json', Path(args.verify_pptx).resolve())
        if errs:
            print('FAIL plan->PPTX 内容核对：')
            for e in errs:
                print('  - ' + e)
            return 1
        print('PASS plan->PPTX 内容核对（0 处标题与组件内容缺失，页数一致）')
        return 0

    inp = Path(args.input).resolve() if args.input else None
    normalize_deck(
        deck,
        input_path=inp,
        skin_override=args.skin,
        theme_override=args.theme,
        stage_override=args.stage_mode,
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
