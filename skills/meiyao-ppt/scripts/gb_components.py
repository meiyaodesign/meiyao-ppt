#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GB001-derived enterprise component engine (VERIFIED status — default verified components in lite lane).

Implements 3 reverse-engineered enterprise inner-slide components:
  1. gb-system-architecture  (from GB001-P08: 2-5 layers; 2-screen / 1-screen / 0-screen pillars / 0-screen full-width)
  2. gb-capability-matrix    (from GB001-P09: 1-8 cards auto-grid; optional workflow ribbon; optional English sub-label)
  3. gb-product-showcase     (from GB001-P10: 2-screen / 1-screen hairline value stack; aspect-ratio-safe contain framing)

Core engineering principles:
  - ZERO silent truncation: any spec exceeding component capacity raises ComponentCapacityError
    (or returns status='unfit' from validate_spec) with explicit split-slide / switch-layout guidance.
  - ZERO fabricated business facts: never injects default pillars, compliance claims, fake English labels,
    fake brand names, or placeholder KPIs when omitted by the user.
  - Full Raw Spec -> HTML -> Final PPTX content fidelity verification via verify_content_fidelity().
"""
from __future__ import annotations

import html
import re
import subprocess
import sys
from html import escape as esc
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import icon_helper  # noqa: E402
from font_paths import rewrite  # noqa: E402
from platform_compat import find_chrome, file_url  # noqa: E402

STATUS = 'verified'  # Visually approved by user (V3/V4 LibreOffice PPTX review)
VERIFIED_COMPONENTS = {
    'gb-system-architecture': {'source': 'GB001-P08', 'status': 'verified', 'approved_at': '2026-12-15'},
    'gb-capability-matrix': {'source': 'GB001-P09', 'status': 'verified', 'approved_at': '2026-12-15'},
    'gb-product-showcase': {'source': 'GB001-P10', 'status': 'verified', 'approved_at': '2026-12-15'},
}


class ComponentCapacityError(ValueError):
    """Raised when input business content exceeds a component's safe capacity (no silent truncation)."""
    def __init__(self, component: str, issues: list[dict]):
        self.component = component
        self.issues = issues
        summary = '; '.join(f"{it['field']}={it['actual']} (allowed {it['allowed']}, {it['suggested_action']})"
                            for it in issues)
        super().__init__(f"[{component}] capacity unfit: {summary}")


# 4 Industry Palettes x (dark / light) stage tokens — analogous gradients only (zero muddy cross-wheel blends)
THEMES: dict[str, dict] = {
    'energy-blue': {
        'label': '电力蓝',
        'primary': '#1D4ED8',
        'primary_dark': '#1E3A8A',
        'secondary': '#0284C7',
        'highlight': '#EA580C',
        'primary_tint': '#EFF6FF',
        'primary_border': '#BFDBFE',
        'secondary_tint': '#F0F9FF',
        'secondary_border': '#BAE6FD',
        'highlight_tint': '#FFF7ED',
        'highlight_border': '#FED7AA',
        'slate_dark': '#334155',
        'slate_tint': '#F8FAFC',
        'slate_border': '#E2E8F0',
        'bezel_bg': '#0B1220',
        'kpi_div': '#60A5FA',
        'pill_grad': 'linear-gradient(90deg,#1E3A8A,#1D4ED8,#0284C7)',
        'right_badge_grad': 'linear-gradient(90deg,#EA580C,#F97316)',
        'dark': {
            'stage_bg': '#07111F',
            'glow_a': 'rgba(29,78,216,.38)',
            'glow_b': 'rgba(14,165,233,.20)',
            'title_hl': '#38BDF8',
            'title_fg': '#FFFFFF',
            'kicker_fg': '#93C5FD',
            'foot_fg': '#94A3B8',
            'ribbon_bg': '#0F1B2E',
            'ribbon_border': '#1E3A5F',
            'ribbon_pill_bg': '#16253D',
            'ribbon_pill_fg': '#E2E8F0',
            'shell_border': 'none',
            'card_border': 'none',
        },
        'light': {
            'stage_bg': '#EEF3FA',
            'glow_a': 'rgba(29,78,216,.11)',
            'glow_b': 'rgba(2,132,199,.08)',
            'title_hl': '#1D4ED8',
            'title_fg': '#0F172A',
            'kicker_fg': '#1E40AF',
            'foot_fg': '#475569',
            'ribbon_bg': '#FFFFFF',
            'ribbon_border': '#CBD5E1',
            'ribbon_pill_bg': '#F1F5F9',
            'ribbon_pill_fg': '#1E293B',
            'shell_border': '1px solid #D5E0EE',
            'card_border': '1px solid #D5E0EE',
        },
    },
    'gov-red': {
        'label': '政企红',
        'primary': '#C8161D',
        'primary_dark': '#991B1B',
        'secondary': '#EA580C',
        'highlight': '#D97706',
        'primary_tint': '#FEF2F2',
        'primary_border': '#FECACA',
        'secondary_tint': '#FFF7ED',
        'secondary_border': '#FED7AA',
        'highlight_tint': '#FFFBEB',
        'highlight_border': '#FDE68A',
        'slate_dark': '#44403C',
        'slate_tint': '#F5F5F4',
        'slate_border': '#E7E5E4',
        'bezel_bg': '#141012',
        'kpi_div': '#FCA5A5',
        'pill_grad': 'linear-gradient(90deg,#C8161D,#EA580C)',
        'right_badge_grad': 'linear-gradient(90deg,#EA580C,#F59E0B)',
        'dark': {
            'stage_bg': '#160B0D',
            'glow_a': 'rgba(200,22,29,.40)',
            'glow_b': 'rgba(234,88,12,.22)',
            'title_hl': '#FB923C',
            'title_fg': '#FFFFFF',
            'kicker_fg': '#FCA5A5',
            'foot_fg': '#A8A29E',
            'ribbon_bg': '#1F1214',
            'ribbon_border': '#4C1D24',
            'ribbon_pill_bg': '#2C1A1D',
            'ribbon_pill_fg': '#F5F5F4',
            'shell_border': 'none',
            'card_border': 'none',
        },
        'light': {
            'stage_bg': '#F7F3F0',
            'glow_a': 'rgba(200,22,29,.09)',
            'glow_b': 'rgba(234,88,12,.08)',
            'title_hl': '#C8161D',
            'title_fg': '#1C1917',
            'kicker_fg': '#991B1B',
            'foot_fg': '#57534E',
            'ribbon_bg': '#FFFFFF',
            'ribbon_border': '#E7DDD8',
            'ribbon_pill_bg': '#FAF5F2',
            'ribbon_pill_fg': '#292524',
            'shell_border': '1px solid #E5D9D3',
            'card_border': '1px solid #E5D9D3',
        },
    },
    'eco-green': {
        'label': '生态绿',
        'primary': '#0E6B5E',
        'primary_dark': '#094D43',
        'secondary': '#0D9488',
        'highlight': '#C2592B',
        'primary_tint': '#ECFDF5',
        'primary_border': '#A7F3D0',
        'secondary_tint': '#F0FDFA',
        'secondary_border': '#99F6E4',
        'highlight_tint': '#FFF7ED',
        'highlight_border': '#FED7AA',
        'slate_dark': '#334155',
        'slate_tint': '#F8FAFC',
        'slate_border': '#E2E8F0',
        'bezel_bg': '#0C1715',
        'kpi_div': '#5EEAD4',
        'pill_grad': 'linear-gradient(90deg,#094D43,#0E6B5E,#0D9488)',
        'right_badge_grad': 'linear-gradient(90deg,#C2592B,#D97706)',
        'dark': {
            'stage_bg': '#071714',
            'glow_a': 'rgba(14,107,94,.42)',
            'glow_b': 'rgba(194,89,43,.18)',
            'title_hl': '#5EEAD4',
            'title_fg': '#FFFFFF',
            'kicker_fg': '#99F6E4',
            'foot_fg': '#94A3B8',
            'ribbon_bg': '#0D211D',
            'ribbon_border': '#1E463F',
            'ribbon_pill_bg': '#132E29',
            'ribbon_pill_fg': '#E2E8F0',
            'shell_border': 'none',
            'card_border': 'none',
        },
        'light': {
            'stage_bg': '#EFF5F2',
            'glow_a': 'rgba(14,107,94,.11)',
            'glow_b': 'rgba(194,89,43,.07)',
            'title_hl': '#0E6B5E',
            'title_fg': '#14221E',
            'kicker_fg': '#094D43',
            'foot_fg': '#4B635C',
            'ribbon_bg': '#FFFFFF',
            'ribbon_border': '#CBE0D8',
            'ribbon_pill_bg': '#F2F8F5',
            'ribbon_pill_fg': '#14221E',
            'shell_border': '1px solid #CEE0D8',
            'card_border': '1px solid #CEE0D8',
        },
    },
    'tech-slate': {
        'label': '科技深灰',
        'primary': '#2563EB',
        'primary_dark': '#1E293B',
        'secondary': '#475569',
        'highlight': '#D97706',
        'primary_tint': '#EFF6FF',
        'primary_border': '#BFDBFE',
        'secondary_tint': '#F1F5F9',
        'secondary_border': '#CBD5E1',
        'highlight_tint': '#FFFBEB',
        'highlight_border': '#FDE68A',
        'slate_dark': '#1E293B',
        'slate_tint': '#F8FAFC',
        'slate_border': '#E2E8F0',
        'bezel_bg': '#0F131A',
        'kpi_div': '#94A3B8',
        'pill_grad': 'linear-gradient(90deg,#1E293B,#1D4ED8,#2563EB)',
        'right_badge_grad': 'linear-gradient(90deg,#D97706,#F59E0B)',
        'dark': {
            'stage_bg': '#10141B',
            'glow_a': 'rgba(59,130,246,.26)',
            'glow_b': 'rgba(217,119,6,.16)',
            'title_hl': '#60A5FA',
            'title_fg': '#FFFFFF',
            'kicker_fg': '#CBD5E1',
            'foot_fg': '#94A3B8',
            'ribbon_bg': '#171D26',
            'ribbon_border': '#2D3748',
            'ribbon_pill_bg': '#202836',
            'ribbon_pill_fg': '#E2E8F0',
            'shell_border': 'none',
            'card_border': 'none',
        },
        'light': {
            'stage_bg': '#F1F3F6',
            'glow_a': 'rgba(37,99,235,.09)',
            'glow_b': 'rgba(71,85,105,.08)',
            'title_hl': '#2563EB',
            'title_fg': '#0F172A',
            'kicker_fg': '#334155',
            'foot_fg': '#475569',
            'ribbon_bg': '#FFFFFF',
            'ribbon_border': '#D4DAE3',
            'ribbon_pill_bg': '#F4F6F9',
            'ribbon_pill_fg': '#1E293B',
            'shell_border': '1px solid #D4DAE3',
            'card_border': '1px solid #D4DAE3',
        },
    },
}

COMMON_INK = {'ink': '#0F172A', 'body': '#334155', 'muted': '#57657A', 'line': '#E2E8F0'}


def resolve_theme(theme_name: str = 'energy-blue', stage: str = 'dark') -> dict:
    base = THEMES.get(theme_name) or THEMES['energy-blue']
    mode = 'light' if str(stage).lower() == 'light' else 'dark'
    out = dict(COMMON_INK)
    for k, v in base.items():
        if k not in ('dark', 'light'):
            out[k] = v
    out.update(base[mode])
    out['bezel_tag_fg'] = base['dark']['title_hl']
    out['theme_name'] = theme_name if theme_name in THEMES else 'energy-blue'
    out['stage'] = mode
    return out


# ==============================================================================
# STRICT CAPACITY VALIDATION (ZERO SILENT TRUNCATION)
# ==============================================================================
def validate_spec(component: str, spec: dict) -> dict:
    """Validate whether a business spec fits cleanly in a component without dropping any data."""
    issues: list[dict] = []

    def bad(field: str, actual: int, allowed: str, action: str, detail: str):
        issues.append({
            'field': field, 'actual': actual, 'allowed': allowed,
            'suggested_action': action, 'detail': detail,
        })

    if component == 'gb-system-architecture':
        layers = list(spec.get('layers') or [])
        screens = [s for s in (spec.get('screens') or []) if s and s.get('file')]
        pillars = list(spec.get('pillars') or [])
        highlights = list(spec.get('highlights') or [])
        kpis = list(spec.get('kpis') or [])
        full_width = (len(screens) == 0 and len(pillars) == 0)
        max_mods = 6 if full_width else 5

        if not (2 <= len(layers) <= 5):
            bad('layers', len(layers), '2..5',
                'split-slide' if len(layers) > 5 else 'switch-layout',
                f'架构层数 {len(layers)} 超出单页清晰容量（2–5 层）')
        for idx, layer in enumerate(layers, 1):
            mods = list(layer.get('modules') or [])
            if len(mods) > max_mods:
                bad(f'layers[{idx}].modules', len(mods), f'0..{max_mods}', 'split-slide',
                    f'第 {idx} 层模块数 {len(mods)} 超过单行容量 {max_mods}，禁止静默裁切')
        if len(screens) > 2:
            bad('screens', len(screens), '0..2', 'split-slide',
                f'架构页右侧最多展示 2 张实景截图，实际 {len(screens)} 张，请拆出独立产品展示页')
        if len(pillars) > 2:
            bad('pillars', len(pillars), '0..2', 'switch-layout',
                f'右侧纵柱最多 2 列，实际 {len(pillars)} 列')
        if screens and pillars:
            bad('screens+pillars', len(screens) + len(pillars), 'screens OR pillars', 'split-slide',
                '右侧不能同时塞入截图与双纵柱，请拆页或二选一')
        for pi, pil in enumerate(pillars, 1):
            pitems = list(pil.get('items') or [])
            if not (1 <= len(pitems) <= 5):
                bad(f'pillars[{pi}].items', len(pitems), '1..5', 'split-slide',
                    f'第 {pi} 纵柱条目 {len(pitems)} 超出容量（1–5 条）')
        if len(screens) == 1 and len(highlights) > 2:
            bad('highlights', len(highlights), '0..2', 'split-slide',
                f'单截图模式下右侧亮点卡最多 2 条，实际 {len(highlights)} 条')
        if len(screens) != 1 and highlights:
            bad('highlights', len(highlights), '0 (only used with 1 screen)', 'switch-layout',
                f'传入了 {len(highlights)} 条 highlights，但当前截图数为 {len(screens)}，禁止静默丢弃')
        if len(kpis) > 3:
            bad('kpis', len(kpis), '0..3', 'switch-layout',
                f'底部 KPI 横幅最多 3 项，实际 {len(kpis)} 项')

    elif component == 'gb-capability-matrix':
        cards = list(spec.get('cards') or [])
        workflow = list(spec.get('workflow') or [])
        if not (1 <= len(cards) <= 8):
            bad('cards', len(cards), '1..8',
                'split-slide' if len(cards) > 8 else 'switch-layout',
                f'能力矩阵单页支持 1–8 张卡片，实际 {len(cards)} 张，请拆分为两页而非静默丢弃')
        if len(workflow) > 5:
            bad('workflow', len(workflow), '0..5', 'switch-layout',
                f'底部闭环流程条最多 5 步，实际 {len(workflow)} 步')
        # Narrow cards (5..8) support compact metric badges; reject overly long metrics instead of dropping/colliding
        n_cards = len(cards)
        if 5 <= n_cards <= 8:
            max_metric_w = 11.0 if n_cards >= 7 else 14.0
            for ci, card in enumerate(cards, 1):
                m_txt = str(card.get('metric') or '').strip()
                if m_txt:
                    mw = sum(1.0 if ord(ch) > 127 else 0.58 for ch in m_txt)
                    if mw > max_metric_w:
                        bad(f'cards[{ci}].metric', round(mw, 1), f'<= {max_metric_w} chars', 'split-slide',
                            f'第 {ci} 张窄卡片指标「{m_txt}」过长，无法在不碰撞的前提下完整呈现，请精简指标或拆页（禁止静默忽略）')

    elif component == 'gb-product-showcase':
        main_screen = spec.get('main_screen') or {}
        side_screen = spec.get('side_screen') or {}
        has_side = bool(side_screen.get('file'))
        left_callouts = list(spec.get('left_callouts') or [])
        right_cards = list(spec.get('right_cards') or [])
        kpis = list(spec.get('kpis') or [])
        if not main_screen.get('file'):
            bad('main_screen', 0, '1 required', 'switch-layout',
                '产品截图展示页缺少主界面截图 main_screen.file，请改用无图版式')
        if len(left_callouts) > 2:
            bad('left_callouts', len(left_callouts), '0..2', 'split-slide',
                f'主图下方特性解读最多 2 列，实际 {len(left_callouts)} 条')
        max_rc = 2 if has_side else 3
        if len(right_cards) > max_rc:
            bad('right_cards', len(right_cards), f'0..{max_rc}', 'split-slide',
                f'右侧解读卡上限 {max_rc} 条，实际 {len(right_cards)} 条，禁止静默截断')
        if len(kpis) > 3:
            bad('kpis', len(kpis), '0..3', 'switch-layout',
                f'右下 KPI 横幅最多 3 项，实际 {len(kpis)} 项')
    else:
        bad('component', 0, 'known component', 'switch-layout', f'未知组件：{component}')

    return {'fit': len(issues) == 0, 'status': 'ok' if not issues else 'unfit', 'issues': issues}


# ==============================================================================
# RAW INPUT -> HTML -> PPTX CONTENT FIDELITY VERIFIER
# ==============================================================================
def _norm_text(s: str) -> str:
    return re.sub(r'[\s·•・—–\-_/|,:;，。；：、（）()【】\[\]「」"\'‘’“”]+', '', str(s or '')).lower()


def extract_spec_texts(component: str, spec: dict) -> list[str]:
    """Extract every user-supplied business text fragment from a component spec."""
    out: list[str] = []

    def add(v):
        s = str(v or '').strip()
        if s:
            out.append(s)

    for k in ('chapter', 'title_hl', 'title_rest', 'brand', 'brand_en', 'footer'):
        add(spec.get(k))

    if component == 'gb-system-architecture':
        for k in ('left_title', 'left_sub', 'right_title', 'bottom_note'):
            add(spec.get(k))
        for layer in spec.get('layers') or []:
            for k in ('tier', 'name', 'role'):
                add(layer.get(k))
            for m in layer.get('modules') or []:
                add(m)
        for scr in spec.get('screens') or []:
            add(scr.get('caption'))
        for hl in spec.get('highlights') or []:
            add(hl.get('name'))
            add(hl.get('desc'))
        for pil in spec.get('pillars') or []:
            add(pil.get('name'))
            for it in pil.get('items') or []:
                add(it)
        for kv, kl in spec.get('kpis') or []:
            add(kv)
            add(kl)

    elif component == 'gb-capability-matrix':
        for c in spec.get('cards') or []:
            for k in ('name', 'en', 'desc', 'metric'):
                add(c.get(k))
        for st in spec.get('workflow') or []:
            add(st)

    elif component == 'gb-product-showcase':
        for k in ('left_badge', 'left_title', 'left_sub', 'right_badge', 'right_title'):
            add(spec.get(k))
        ms = spec.get('main_screen') or {}
        add(ms.get('caption'))
        add(ms.get('tags'))
        ss = spec.get('side_screen') or {}
        add(ss.get('caption'))
        for c in spec.get('left_callouts') or []:
            add(c.get('name'))
            add(c.get('desc'))
        for c in spec.get('right_cards') or []:
            add(c.get('name'))
            add(c.get('desc'))
        for kv, kl in spec.get('kpis') or []:
            add(kv)
            add(kl)

    return out


def verify_content_fidelity(component: str, spec: dict, html_path: Path,
                            pptx_path: Path, slide_index: int = 0) -> dict:
    """Verify 100% of raw user spec strings survive in BOTH HTML and the final PPTX slide."""
    from pptx import Presentation

    expected = extract_spec_texts(component, spec)
    raw_html = Path(html_path).read_text(encoding='utf-8')
    # Strip tags/styles/scripts from HTML
    body_only = html.unescape(re.sub(r'<style[\s\S]*?</style>|<script[\s\S]*?</script>|<[^>]+>', ' ', raw_html))
    norm_html = _norm_text(body_only)

    prs = Presentation(str(pptx_path))
    slide = prs.slides[slide_index]
    pptx_chunks = []
    for sh in slide.shapes:
        if sh.has_text_frame:
            pptx_chunks.append(sh.text)
        if sh.has_table:
            for row in sh.table.rows:
                for cell in row.cells:
                    pptx_chunks.append(cell.text)
    norm_pptx = _norm_text(' '.join(pptx_chunks))

    missing_html = [t for t in expected if _norm_text(t) not in norm_html]
    missing_pptx = [t for t in expected if _norm_text(t) not in norm_pptx]
    return {
        'ok': not missing_html and not missing_pptx,
        'total_inputs': len(expected),
        'missing_in_html': missing_html,
        'missing_in_pptx': missing_pptx,
    }


# ==============================================================================
# SHARED VISUAL INFRASTRUCTURE
# ==============================================================================
def ensure_stage_backdrop(theme: dict, media_dir: Path) -> str:
    """Render and cache a crisp 1600x900 atmospheric industry backdrop PNG (dark or light)."""
    media_dir.mkdir(parents=True, exist_ok=True)
    fname = f"bg-{theme['theme_name']}-{theme['stage']}.png"
    out_png = media_dir / fname
    if out_png.is_file() and out_png.stat().st_size > 4096:
        return fname
    is_light = theme['stage'] == 'light'
    line_rgba = 'rgba(15,23,42,.045)' if is_light else 'rgba(148,163,184,.24)'
    vig = (
        'linear-gradient(180deg, rgba(255,255,255,.35) 0%, rgba(255,255,255,0) 55%, rgba(15,23,42,.04) 100%)'
        if is_light else
        'linear-gradient(180deg, rgba(0,0,0,.22) 0%, rgba(0,0,0,.04) 45%, rgba(0,0,0,.52) 100%)'
    )
    tmp_html = media_dir / f"._{fname}.html"
    tmp_html.write_text(f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
    *{{margin:0;padding:0;box-sizing:border-box}}
    body{{width:1600px;height:900px;overflow:hidden;background:{theme['stage_bg']};position:relative}}
    .g1{{position:absolute;width:1120px;height:840px;right:-220px;top:-260px;border-radius:50%;
      background:radial-gradient(circle, {theme['glow_a']} 0%, transparent 70%)}}
    .g2{{position:absolute;width:900px;height:720px;left:-220px;bottom:-260px;border-radius:50%;
      background:radial-gradient(circle, {theme['glow_b']} 0%, transparent 72%)}}
    .lines{{position:absolute;inset:0;opacity:.9;
      background-image:repeating-linear-gradient(-28deg, {line_rgba} 0px, {line_rgba} 1px, transparent 1px, transparent 24px)}}
    .vig{{position:absolute;inset:0;background:{vig}}}
    </style></head><body><div class="g1"></div><div class="g2"></div><div class="lines"></div><div class="vig"></div></body></html>""", encoding='utf-8')
    chrome = find_chrome(required=True)
    subprocess.run([
        chrome, '--headless=new', '--disable-gpu', '--hide-scrollbars',
        '--allow-file-access-from-files', '--window-size=1600,900',
        f'--screenshot={out_png}', file_url(tmp_html),
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    try:
        tmp_html.unlink()
    except OSError:
        pass
    return fname


def export_icon(query: str, color_hex: str, media_dir: Path, size: int = 34) -> str:
    """Resolve and recolor an SVG icon from the 2,310-icon shared library."""
    q = (query or '').strip()
    hits = icon_helper.search_icons(q.replace('_', '-'), limit=1, variant='48') if q else []
    if not hits and q:
        hits = icon_helper.search_icons(q, limit=1, variant='48')
    if not hits and q:
        for tok in re.split(r'[\s_\-]+', q):
            if len(tok) >= 2:
                hits = icon_helper.search_icons(tok, limit=1, variant='48')
                if hits:
                    break
    if not hits:
        hits = icon_helper.search_icons('grid', limit=1, variant='48')
    if not hits:
        return ''
    svg = icon_helper.recolor_svg(hits[0]['path'].read_text(encoding='utf-8'), color_hex)
    fname = f"ic-{hits[0]['slug']}-{color_hex.lstrip('#')}.svg"
    media_dir.mkdir(parents=True, exist_ok=True)
    (media_dir / fname).write_text(svg, encoding='utf-8')
    return f'<img src="media/{fname}" data-icon="1" alt="" style="width:{size}px;height:{size}px;object-fit:contain;display:block">'


def _shell_wrap(theme: dict, bg_file: str, page_no: int, total: int, chapter: str,
                title_hl: str, title_rest: str, brand: str, brand_en: str,
                footer_text: str, body_html: str, layout_tag: str) -> str:
    font_css = rewrite(f"""
@font-face{{font-family:'APHT Black';src:url('{SKILL}/assets/fonts/AlibabaPuHuiTi-3-115-Black.otf')}}
@font-face{{font-family:'APHT Heavy';src:url('{SKILL}/assets/fonts/AlibabaPuHuiTi-3-105-Heavy.otf')}}
@font-face{{font-family:'APHT Reg';src:url('{SKILL}/assets/fonts/AlibabaPuHuiTi-3-55-Regular.otf')}}
@font-face{{font-family:'DDIN';src:url('{SKILL}/assets/fonts/D-DIN-PRO-900-Heavy.otf')}}
""")
    brand_html = ''
    if brand or brand_en:
        brand_mark_char = (brand_en[:1] or brand[:1]).upper()
        brand_en_fg = '#FFFFFF' if theme['stage'] == 'dark' else theme['ink']
        brand_zh_fg = theme['kicker_fg']
        brand_html = (
            f'<div class="brand-badge">'
            f'<div class="brand-txt">'
            f'{f"<div class=brand-en>{esc(brand_en)}</div>" if brand_en else ""}'
            f'{f"<div class=brand-zh>{esc(brand)}</div>" if brand else ""}'
            f'</div><div class="brand-mark">{esc(brand_mark_char)}</div></div>'
        )
    else:
        brand_en_fg = '#FFFFFF'
        brand_zh_fg = theme['kicker_fg']

    ch_html = ''
    if chapter:
        ch_html = f'<div class="ch-pill"></div>\n  <div class="ch-txt">{esc(chapter)}</div>'

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<style>
{font_css}
*{{box-sizing:border-box;margin:0;padding:0}}
html,body{{width:1600px;height:900px;overflow:hidden;background:{theme['stage_bg']};font-family:'APHT Reg',sans-serif}}
.stage{{position:relative;width:1600px;height:900px;overflow:hidden;background:{theme['stage_bg']}}}
.bg-img{{position:absolute;left:0;top:0;width:1600px;height:900px;object-fit:cover}}
.ch-pill{{position:absolute;left:91px;top:45px;width:36px;height:7px;border-radius:4px;background:linear-gradient(90deg,{theme['primary']},{theme['secondary']})}}
.ch-txt{{position:absolute;left:138px;top:36px;font-family:'APHT Heavy';font-size:16.5px;color:{theme['kicker_fg']};letter-spacing:.05em}}
.h-title{{position:absolute;left:91px;top:68px;width:1160px;font-family:'APHT Black';font-size:52px;line-height:1.18;color:{theme['title_fg']};letter-spacing:.01em}}
.h-title .hl{{color:{theme['title_hl']}}}
.brand-badge{{position:absolute;right:91px;top:52px;display:flex;align-items:center;gap:12px}}
.brand-mark{{width:42px;height:42px;border-radius:10px;background:linear-gradient(135deg,{theme['primary']},{theme['secondary']});display:flex;align-items:center;justify-content:center;font-family:'DDIN';font-size:20px;color:#FFFFFF}}
.brand-txt{{text-align:right}}
.brand-en{{font-family:'DDIN';font-size:14px;color:{brand_en_fg};letter-spacing:.12em}}
.brand-zh{{font-family:'APHT Heavy';font-size:15px;color:{brand_zh_fg};letter-spacing:.06em;margin-top:2px}}
.foot-l{{position:absolute;left:91px;top:856px;width:960px;font-size:15px;color:{theme['foot_fg']};letter-spacing:.04em}}
.foot-r{{position:absolute;right:91px;top:854px;width:140px;text-align:right;font-family:'DDIN';font-size:17px;color:{theme['foot_fg']}}}
.foot-r b{{color:{theme['title_hl']}}}
.white-shell{{position:absolute;left:91px;top:168px;width:1417px;height:665px;background:#FFFFFF;border-radius:24px;border:{theme['shell_border']}}}
.bezel{{position:absolute;background:{theme['bezel_bg']};border-radius:14px;overflow:hidden;border:1px solid #1E293B}}
.bezel-bar{{position:absolute;left:0;top:0;width:100%;height:32px;display:flex;align-items:center;padding:0 14px;gap:8px}}
.dot{{width:9px;height:9px;border-radius:50%;display:inline-block}}
.bezel-cap{{font-size:13.5px;color:#CBD5E1;margin-left:4px}}
.bezel-tag{{margin-left:auto;font-size:13px;color:{theme['bezel_tag_fg']}}}
.kpi-banner{{position:absolute;border-radius:14px;background:linear-gradient(90deg,{theme['primary_dark']},{theme['primary']},{theme['secondary']});display:flex;align-items:center}}
.kpi-cell{{flex:1;text-align:center;padding:0 8px}}
.kpi-val{{font-family:'DDIN';font-size:30px;color:#FFFFFF;line-height:1.1}}
.kpi-lbl{{font-size:13px;color:#FFFFFF;margin-top:4px}}
.kpi-div{{width:1px;height:44px;background:{theme['kpi_div']}}}
</style>
</head>
<body>
<div class="stage" data-layout="{esc(layout_tag)}">
  <img class="bg-img" data-bg src="media/{esc(bg_file)}" alt="">
  {ch_html}
  <div class="h-title"><span class="hl">{esc(title_hl)}</span>{esc(title_rest)}</div>
  {brand_html}
  {body_html}
  {f'<div class="foot-l">{esc(footer_text)}</div>' if footer_text else ''}
  <div class="foot-r"><b>{page_no:02d}</b> / {total:02d}</div>
</div>
</body>
</html>
"""


def _kpi_banner_html(kpis: list, left: int, top: int, width: int, height: int, val_fs: int = 30) -> str:
    k_html = []
    for ki, item in enumerate(kpis):
        kv, kl = item[0], item[1]
        if ki > 0:
            k_html.append('<div class="kpi-div"></div>')
        fs = max(20, val_fs - 8) if len(str(kv)) > 6 else val_fs
        k_html.append(f'<div class="kpi-cell"><div class="kpi-val" style="font-size:{fs}px">{esc(str(kv))}</div>'
                      f'<div class="kpi-lbl">{esc(str(kl))}</div></div>')
    return f'<div class="kpi-banner" style="left:{left}px;top:{top}px;width:{width}px;height:{height}px">{"".join(k_html)}</div>'


# ==============================================================================
# 1. SYSTEM ARCHITECTURE (GB001-P08) — 2-5 layers; 2-screen / 1-screen / pillars / full-width
# ==============================================================================
def render_system_architecture(spec: dict, media_dir: Path, theme: dict,
                               page_no: int = 1, total: int = 1) -> str:
    check = validate_spec('gb-system-architecture', spec)
    if not check['fit']:
        raise ComponentCapacityError('gb-system-architecture', check['issues'])

    bg_file = ensure_stage_backdrop(theme, media_dir)
    layers = list(spec.get('layers') or [])
    screens = [s for s in (spec.get('screens') or []) if s and s.get('file')]
    pillars = list(spec.get('pillars') or [])
    highlights = list(spec.get('highlights') or [])
    kpis = list(spec.get('kpis') or [])

    n_layers = len(layers)
    n_screens = len(screens)
    full_width = (n_screens == 0 and len(pillars) == 0)

    if full_width:
        left_w = 1345
    elif len(pillars) > 0:
        left_w, div_x, right_x, right_w = 880, 940, 968, 412
    else:
        left_w, div_x, right_x, right_w = 775, 840, 869, 511

    layer_styles = [
        (theme['primary'], theme['primary_tint'], theme['primary_border']),
        (theme['highlight'], theme['highlight_tint'], theme['highlight_border']),
        (theme['secondary'], theme['secondary_tint'], theme['secondary_border']),
        (theme['primary_dark'], theme['primary_tint'], theme['primary_border']),
        (theme['slate_dark'], theme['slate_tint'], theme['slate_border']),
    ]

    parts = ['<div class="white-shell">']
    has_left_hdr = bool(spec.get('left_title') or spec.get('left_sub'))
    if has_left_hdr:
        lt_span = f"<span style=\"font-family:'APHT Heavy';font-size:25px;color:{theme['ink']}\">{esc(spec['left_title'])}</span>" if spec.get('left_title') else ''
        ls_span = f"<span style=\"font-size:15.5px;color:{theme['muted']}\">{esc(spec['left_sub'])}</span>" if spec.get('left_sub') else ''
        parts.append(
            f'<div style="position:absolute;left:36px;top:26px;width:{left_w}px;display:flex;align-items:baseline;gap:18px">{lt_span}{ls_span}</div>'
        )

    # Calculate vertical zone cleanly for 2, 3, 4, or 5 layers (and optional bottom KPI in full-width mode!)
    stack_top = 74 if has_left_hdr else 32
    bottom_reserve = 0
    if full_width and kpis:
        bottom_reserve = 104
    elif spec.get('bottom_note'):
        bottom_reserve = 44
    stack_avail = 665 - stack_top - bottom_reserve - 16
    arrow_gap = 18 if n_layers <= 4 else 14
    row_h = min(156, (stack_avail - (n_layers - 1) * arrow_gap) // n_layers)
    total_stack_h = n_layers * row_h + (n_layers - 1) * arrow_gap
    stack_start = stack_top + max(0, (stack_avail - total_stack_h) // 2)

    compact_5 = (n_layers == 5)
    badge_w = 84 if not compact_5 else 78
    ic_sz = 32 if not compact_5 else 26
    name_fs = 21 if not compact_5 else 19
    chip_h = 40 if not compact_5 else 34

    for i, layer in enumerate(layers):
        solid, tint, bdr = layer_styles[i % len(layer_styles)]
        yy = stack_start + i * (row_h + arrow_gap)
        ic_html = export_icon(layer.get('icon') or 'server', '#FFFFFF', media_dir, size=ic_sz)
        tier_txt = layer.get('tier') or f'L{i+1}'
        role_txt = layer.get('role') or ''

        # Lightweight full-width color-band architecture (less nested boxes!) vs split architecture
        band = [
            f'<div style="position:absolute;left:36px;top:{yy}px;width:{left_w}px;height:{row_h}px;'
            f'background:{tint};border:1px solid {bdr};border-radius:14px">',
            # Left solid tier ribbon
            f'<div style="position:absolute;left:8px;top:8px;width:{badge_w}px;height:{row_h - 16}px;'
            f'background:{solid};border-radius:10px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px">'
            f'{ic_html}<div style="font-family:\'DDIN\';font-size:{16 if not compact_5 else 14.5}px;color:#FFFFFF">{esc(tier_txt)}</div></div>',
        ]
        txt_x = badge_w + 24
        txt_w = left_w - txt_x - 16
        name_y = 10 if compact_5 else (13 if row_h < 140 else 20)
        band.append(
            f'<div style="position:absolute;left:{txt_x}px;top:{name_y}px;width:{min(240, txt_w)}px;'
            f'font-family:\'APHT Heavy\';font-size:{name_fs}px;color:{theme["ink"]}">{esc(layer.get("name") or "")}</div>'
        )
        if role_txt:
            band.append(
                f'<div style="position:absolute;left:{txt_x + 256}px;top:{name_y + 3}px;width:{txt_w - 256}px;'
                f'text-align:right;font-size:{13.5 if compact_5 else 14.5}px;color:{theme["muted"]}">{esc(role_txt)}</div>'
            )
        mods = list(layer.get('modules') or [])
        if mods:
            mc = len(mods)
            chip_gap = 10
            chip_w = int((txt_w - (mc - 1) * chip_gap) / mc)
            chip_y = row_h - chip_h - (10 if compact_5 else (16 if row_h < 140 else 24))
            for mi, mod in enumerate(mods):
                cx = txt_x + mi * (chip_w + chip_gap)
                band.append(
                    f'<div style="position:absolute;left:{cx}px;top:{chip_y}px;width:{chip_w}px;height:{chip_h}px;'
                    f'background:#FFFFFF;border:1px solid {bdr};border-radius:8px;display:flex;align-items:center;'
                    f'justify-content:center;padding:0 6px;font-size:{13 if compact_5 else 13.8}px;color:{theme["body"]}">{esc(mod)}</div>'
                )
        band.append('</div>')
        parts.append(''.join(band))
        if i < n_layers - 1:
            ay = yy + row_h + 2
            parts.append(
                f'<div style="position:absolute;left:{36 + left_w // 2 - 12}px;top:{ay}px;width:24px;height:{arrow_gap - 4}px;'
                f'display:flex;align-items:center;justify-content:center;font-size:13px;color:{solid}">▲</div>'
            )

    if full_width:
        if kpis:
            parts.append(_kpi_banner_html(kpis, 36, 566, left_w, 78, val_fs=28))
        elif spec.get('bottom_note'):
            parts.append(
                f'<div style="position:absolute;left:36px;top:624px;width:{left_w}px;font-size:14px;color:{theme["muted"]}">{esc(spec["bottom_note"])}</div>'
            )
    else:
        if spec.get('bottom_note'):
            parts.append(
                f'<div style="position:absolute;left:36px;top:624px;width:{left_w}px;font-size:14px;color:{theme["muted"]}">{esc(spec["bottom_note"])}</div>'
            )
        parts.append(f'<div style="position:absolute;left:{div_x}px;top:32px;width:1px;height:602px;background:{theme["line"]}"></div>')
        if spec.get('right_title'):
            parts.append(
                f'<div style="position:absolute;left:{right_x}px;top:26px;width:{right_w}px;font-family:\'APHT Heavy\';font-size:25px;color:{theme["ink"]}">{esc(spec["right_title"])}</div>'
            )

        right_top = 74 if spec.get('right_title') else 32
        right_bottom = 556 if kpis else 638
        right_avail = right_bottom - right_top

        if n_screens == 2:
            h1 = int((right_avail - 18) * 0.53)
            h2 = right_avail - 18 - h1
            parts.append(
                f'<div class="bezel" style="left:{right_x}px;top:{right_top}px;width:{right_w}px;height:{h1}px">'
                f'<div class="bezel-bar"><span class="dot" style="background:{theme["highlight"]}"></span>'
                f'<span class="dot" style="background:{theme["bezel_tag_fg"]}"></span>'
                f'<span class="bezel-cap">{esc(screens[0].get("caption") or "")}</span></div>'
                f'<img src="media/{esc(screens[0]["file"])}" alt="" style="position:absolute;left:6px;top:32px;width:{right_w-12}px;height:{h1-38}px;object-fit:contain"></div>'
            )
            parts.append(
                f'<div class="bezel" style="left:{right_x}px;top:{right_top+h1+18}px;width:{right_w}px;height:{h2}px">'
                f'<div class="bezel-bar"><span class="dot" style="background:{theme["bezel_tag_fg"]}"></span>'
                f'<span class="bezel-cap">{esc(screens[1].get("caption") or "")}</span></div>'
                f'<img src="media/{esc(screens[1]["file"])}" alt="" style="position:absolute;left:6px;top:32px;width:{right_w-12}px;height:{h2-38}px;object-fit:contain"></div>'
            )
        elif n_screens == 1:
            scr_h = 278 if highlights else right_avail
            parts.append(
                f'<div class="bezel" style="left:{right_x}px;top:{right_top}px;width:{right_w}px;height:{scr_h}px">'
                f'<div class="bezel-bar"><span class="dot" style="background:{theme["highlight"]}"></span>'
                f'<span class="dot" style="background:{theme["bezel_tag_fg"]}"></span>'
                f'<span class="bezel-cap">{esc(screens[0].get("caption") or "")}</span></div>'
                f'<img src="media/{esc(screens[0]["file"])}" alt="" style="position:absolute;left:6px;top:32px;width:{right_w-12}px;height:{scr_h-38}px;object-fit:contain"></div>'
            )
            for hi, hitem in enumerate(highlights):
                hy = right_top + scr_h + 16 + hi * 94
                acc = theme['primary'] if hi == 0 else theme['highlight']
                tint = theme['primary_tint'] if hi == 0 else theme['highlight_tint']
                bdr = theme['primary_border'] if hi == 0 else theme['highlight_border']
                ic = export_icon(hitem.get('icon') or 'shield', acc, media_dir, size=24)
                parts.append(
                    f'<div style="position:absolute;left:{right_x}px;top:{hy}px;width:{right_w}px;height:82px;'
                    f'border-radius:12px;background:#F8FAFC;border:1px solid #E6ECF2">'
                    f'<div style="position:absolute;left:14px;top:19px;width:44px;height:44px;border-radius:10px;'
                    f'background:{tint};border:1px solid {bdr};display:flex;align-items:center;justify-content:center">{ic}</div>'
                    f'<div style="position:absolute;left:72px;top:12px;width:{right_w-86}px;font-family:\'APHT Heavy\';font-size:17.5px;color:{theme["ink"]}">{esc(hitem["name"])}</div>'
                    f'<div style="position:absolute;left:72px;top:38px;width:{right_w-86}px;font-size:14px;line-height:1.45;color:{theme["body"]}">{esc(hitem["desc"])}</div></div>'
                )
        elif pillars:
            pn = len(pillars)
            pw = (right_w - (pn - 1) * 16) // pn
            ph = right_avail
            for pi, pil in enumerate(pillars):
                px = right_x + pi * (pw + 16)
                solid = theme['primary'] if pi == 0 else theme['secondary']
                tint = theme['primary_tint'] if pi == 0 else theme['secondary_tint']
                bdr = theme['primary_border'] if pi == 0 else theme['secondary_border']
                ic = export_icon(pil.get('icon') or 'shield', '#FFFFFF', media_dir, size=24)
                pbuf = [
                    f'<div style="position:absolute;left:{px}px;top:{right_top}px;width:{pw}px;height:{ph}px;'
                    f'border-radius:14px;background:{tint};border:1px solid {bdr};overflow:hidden">',
                    f'<div style="position:absolute;left:0;top:0;width:{pw}px;height:86px;background:{solid};'
                    f'display:flex;flex-direction:column;align-items:center;justify-content:center;gap:5px">'
                    f'{ic}<div style="font-family:\'APHT Heavy\';font-size:17.5px;color:#FFFFFF">{esc(pil["name"])}</div></div>',
                ]
                pitems = list(pil.get('items') or [])
                step = (ph - 106) // max(1, len(pitems))
                for ii, txt in enumerate(pitems):
                    iy = 100 + ii * step
                    pbuf.append(
                        f'<div style="position:absolute;left:12px;top:{iy}px;width:{pw-24}px;height:{min(54, step-10)}px;'
                        f'background:#FFFFFF;border:1px solid {bdr};border-radius:8px;display:flex;align-items:center;'
                        f'justify-content:center;padding:0 8px;text-align:center;font-size:14px;font-family:\'APHT Heavy\';color:{theme["ink"]}">{esc(txt)}</div>'
                    )
                pbuf.append('</div>')
                parts.append(''.join(pbuf))

        if kpis:
            parts.append(_kpi_banner_html(kpis, right_x, 574, right_w, 78, val_fs=28 if right_w >= 480 else 24))

    parts.append('</div>')

    return _shell_wrap(
        theme, bg_file, page_no, total,
        spec.get('chapter') or '',
        spec.get('title_hl') or '',
        spec.get('title_rest') or '',
        spec.get('brand') or '',
        spec.get('brand_en') or '',
        spec.get('footer') or '',
        '\n  '.join(parts),
        'gb-system-architecture',
    )


# ==============================================================================
# 2. CAPABILITY MATRIX (GB001-P09) — 1-8 cards auto-grid; optional en & workflow
# ==============================================================================
def render_capability_matrix(spec: dict, media_dir: Path, theme: dict,
                             page_no: int = 1, total: int = 1) -> str:
    check = validate_spec('gb-capability-matrix', spec)
    if not check['fit']:
        raise ComponentCapacityError('gb-capability-matrix', check['issues'])

    bg_file = ensure_stage_backdrop(theme, media_dir)
    cards = list(spec.get('cards') or [])
    n = len(cards)
    workflow = list(spec.get('workflow') or [])
    has_wf = bool(workflow)
    area_top = 178
    area_h = 554 if has_wf else 646

    rects = []
    if n <= 3:
        gap = 30
        cw = int((1417 - (n - 1) * gap) / n)
        ch = min(380, area_h - 40)
        sy = area_top + (area_h - ch) // 2
        for i in range(n):
            rects.append((91 + i * (cw + gap), sy, cw, ch))
    elif n == 4:
        gap_x, gap_y = 29, 28
        cw = (1417 - gap_x) // 2
        ch = min(262, (area_h - gap_y) // 2)
        sy = area_top + (area_h - (2 * ch + gap_y)) // 2
        for i in range(4):
            rects.append((91 + (i % 2) * (cw + gap_x), sy + (i // 2) * (ch + gap_y), cw, ch))
    elif n == 5:
        gap_x, gap_y = 28, 28
        ch = min(260, (area_h - gap_y) // 2)
        sy = area_top + (area_h - (2 * ch + gap_y)) // 2
        cw1 = (1417 - 2 * gap_x) // 3
        for i in range(3):
            rects.append((91 + i * (cw1 + gap_x), sy, cw1, ch))
        cw2 = 580
        sx2 = 91 + (1417 - (2 * cw2 + gap_x)) // 2
        for i in range(2):
            rects.append((sx2 + i * (cw2 + gap_x), sy + ch + gap_y, cw2, ch))
    elif n == 6:
        gap_x, gap_y = 28, 28
        cw = (1417 - 2 * gap_x) // 3
        ch = min(260, (area_h - gap_y) // 2)
        sy = area_top + (area_h - (2 * ch + gap_y)) // 2
        for i in range(6):
            rects.append((91 + (i % 3) * (cw + gap_x), sy + (i // 3) * (ch + gap_y), cw, ch))
    elif n == 7:
        gap_x, gap_y = 27, 26
        ch = min(262, (area_h - gap_y) // 2)
        sy = area_top + (area_h - (2 * ch + gap_y)) // 2
        cw1 = (1417 - 3 * gap_x) // 4
        for i in range(4):
            rects.append((91 + i * (cw1 + gap_x), sy, cw1, ch))
        cw2 = (1417 - 2 * gap_x) // 3
        for i in range(3):
            rects.append((91 + i * (cw2 + gap_x), sy + ch + gap_y, cw2, ch))
    else:  # 8 cards
        gap_x, gap_y = 27, 26
        cw = (1417 - 3 * gap_x) // 4
        ch = min(262, (area_h - gap_y) // 2)
        sy = area_top + (area_h - (2 * ch + gap_y)) // 2
        for i in range(8):
            rects.append((91 + (i % 4) * (cw + gap_x), sy + (i // 4) * (ch + gap_y), cw, ch))

    parts = []
    for i, c in enumerate(cards):
        x, y, cw, ch = rects[i]
        is_alt = (i % 2 == 1)
        acc = theme['secondary'] if is_alt else theme['primary']
        tint = theme['secondary_tint'] if is_alt else theme['primary_tint']
        bdr = theme['secondary_border'] if is_alt else theme['primary_border']
        if n >= 6 and i in (3, 5):
            acc, tint, bdr = theme['highlight'], theme['highlight_tint'], theme['highlight_border']
        elif n in (4, 5) and i == n - 1:
            acc, tint, bdr = theme['highlight'], theme['highlight_tint'], theme['highlight_border']
        ic_html = export_icon(c.get('icon') or 'smart-grid', acc, media_dir, size=32)
        wide_card = cw >= 500
        title_fs = 27 if wide_card else (25 if cw >= 420 else 24)
        desc_txt = str(c.get('desc') or '')
        # Adaptive font size for mixed short/long descriptions so long copy never overflows
        base_desc_fs = 16.5 if wide_card else (15.5 if cw >= 420 else 14.5)
        if len(desc_txt) > (95 if wide_card else 54):
            desc_fs = max(13.5, base_desc_fs - 1.5)
        else:
            desc_fs = base_desc_fs
        en_lbl = str(c.get('en') or '').strip()
        pad = 30 if wide_card else 24
        metric_html = ''
        m_txt = str(c.get('metric') or '').strip()
        if m_txt:
            if wide_card:
                metric_html = (
                    f'<div style="position:absolute;right:92px;top:36px;padding:6px 14px;border-radius:8px;'
                    f'background:{tint};border:1px solid {bdr};font-family:\'DDIN\';font-size:15px;color:{acc}">{esc(m_txt)}</div>'
                )
            else:
                # Compact metric pill neatly placed between icon badge and watermark index on narrow cards
                m_fs = 12.5 if cw < 380 else 13.5
                m_left = pad + 66
                m_max_w = max(90, cw - m_left - pad - 54)
                metric_html = (
                    f'<div style="position:absolute;left:{m_left}px;top:38px;max-width:{m_max_w}px;'
                    f'padding:4px 10px;border-radius:7px;background:{tint};border:1px solid {bdr};'
                    f'font-family:\'DDIN\';font-size:{m_fs}px;color:{acc};white-space:nowrap">{esc(m_txt)}</div>'
                )
        en_html = (
            f'<div style="position:absolute;left:{pad}px;top:140px;width:{cw-2*pad}px;font-family:\'DDIN\';font-size:12px;letter-spacing:.1em;color:{acc}">{esc(en_lbl)}</div>'
            if en_lbl else ''
        )
        desc_top = 166 if en_lbl else 146
        parts.append(
            f'<div style="position:absolute;left:{x}px;top:{y}px;width:{cw}px;height:{ch}px;'
            f'background:#FFFFFF;border:{theme["card_border"]};border-radius:16px">'
            f'<div style="position:absolute;left:{pad}px;top:0;width:74px;height:5px;border-radius:0 0 4px 4px;background:{acc}"></div>'
            f'<div style="position:absolute;left:{pad}px;top:26px;width:56px;height:56px;border-radius:12px;'
            f'background:{tint};border:1px solid {bdr};display:flex;align-items:center;justify-content:center">{ic_html}</div>'
            f'{metric_html}'
            f'<div class="wm" style="position:absolute;right:{pad}px;top:24px;font-family:\'DDIN\';font-size:38px;color:#DCE2EA;line-height:1">{i+1:02d}</div>'
            f'<div style="position:absolute;left:{pad}px;top:102px;width:{cw-2*pad}px;font-family:\'APHT Heavy\';font-size:{title_fs}px;color:{theme["ink"]}">{esc(c["name"])}</div>'
            f'{en_html}'
            f'<div style="position:absolute;left:{pad}px;top:{desc_top}px;width:{cw-2*pad}px;font-size:{desc_fs}px;line-height:1.56;color:{theme["body"]}">{esc(desc_txt)}</div>'
            f'</div>'
        )

    if has_wf:
        parts.append(
            f'<div style="position:absolute;left:91px;top:752px;width:1417px;height:76px;border-radius:16px;'
            f'background:{theme["ribbon_bg"]};border:1px solid {theme["ribbon_border"]}"></div>'
        )
        m = len(workflow)
        chev_w = 40
        pill_w = min(240, int((1340 - (m - 1) * chev_w) / m))
        row_w = m * pill_w + (m - 1) * chev_w
        start_x = 91 + (1417 - row_w) // 2
        hi_idx = spec.get('workflow_highlight', m // 2)
        for si, st in enumerate(workflow):
            sx = start_x + si * (pill_w + chev_w)
            if si == hi_idx:
                bg = theme['pill_grad']
                bdr_css = 'none'
                fg = '#FFFFFF'
            else:
                bg = theme['ribbon_pill_bg']
                bdr_css = f'1px solid {theme["ribbon_border"]}'
                fg = theme['ribbon_pill_fg']
            parts.append(
                f'<div style="position:absolute;left:{sx}px;top:768px;width:{pill_w}px;height:44px;border-radius:12px;'
                f'background:{bg};border:{bdr_css};display:flex;align-items:center;justify-content:center;'
                f'font-family:\'APHT Heavy\';font-size:15.5px;color:{fg}">{esc(st)}</div>'
            )
            if si < m - 1:
                parts.append(
                    f'<div style="position:absolute;left:{sx+pill_w}px;top:768px;width:{chev_w}px;height:44px;'
                    f'display:flex;align-items:center;justify-content:center;font-family:\'DDIN\';font-size:24px;color:{theme["title_hl"]}">›</div>'
                )

    return _shell_wrap(
        theme, bg_file, page_no, total,
        spec.get('chapter') or '',
        spec.get('title_hl') or '',
        spec.get('title_rest') or '',
        spec.get('brand') or '',
        spec.get('brand_en') or '',
        spec.get('footer') or '',
        '\n  '.join(parts),
        'gb-capability-matrix',
    )


# ==============================================================================
# 3. PRODUCT SHOWCASE (GB001-P10) — 2-screen or 1-screen frameless hairline stack
# ==============================================================================
def render_product_showcase(spec: dict, media_dir: Path, theme: dict,
                            page_no: int = 1, total: int = 1) -> str:
    check = validate_spec('gb-product-showcase', spec)
    if not check['fit']:
        raise ComponentCapacityError('gb-product-showcase', check['issues'])

    bg_file = ensure_stage_backdrop(theme, media_dir)
    main_screen = spec.get('main_screen') or {}
    side_screen = spec.get('side_screen') or {}
    has_side = bool(side_screen.get('file'))
    left_callouts = list(spec.get('left_callouts') or [])
    right_cards = list(spec.get('right_cards') or [])
    kpis = list(spec.get('kpis') or [])

    parts = ['<div class="white-shell">']
    # Left header (only render badge if provided — zero fabricated labels!)
    left_badge = str(spec.get('left_badge') or '').strip()
    if left_badge:
        parts.append(
            f'<div style="position:absolute;left:39px;top:34px;width:142px;height:36px;border-radius:10px;'
            f'background:linear-gradient(90deg,{theme["primary"]},{theme["secondary"]});display:flex;align-items:center;'
            f'justify-content:center;font-family:\'APHT Heavy\';font-size:15px;color:#FFFFFF">{esc(left_badge)}</div>'
        )
        lt_x = 195
    else:
        lt_x = 39
    if spec.get('left_title') or spec.get('left_sub'):
        lt_span = f"<span style=\"font-family:'APHT Heavy';font-size:26px;color:{theme['ink']}\">{esc(spec['left_title'])}</span>" if spec.get('left_title') else ''
        ls_span = f"<span style=\"font-size:16px;color:{theme['muted']}\">{esc(spec['left_sub'])}</span>" if spec.get('left_sub') else ''
        parts.append(
            f'<div style="position:absolute;left:{lt_x}px;top:33px;width:{898-lt_x}px;display:flex;align-items:baseline;gap:16px">{lt_span}{ls_span}</div>'
        )
    main_tags = f"<span class=\"bezel-tag\">{esc(main_screen['tags'])}</span>" if main_screen.get('tags') else ''
    main_h = 458 if left_callouts else 552
    parts.append(
        f'<div class="bezel" style="left:39px;top:82px;width:859px;height:{main_h}px">'
        f'<div class="bezel-bar"><span class="dot" style="background:{theme["highlight"]}"></span>'
        f'<span class="dot" style="background:{theme["bezel_tag_fg"]}"></span>'
        f'<span class="bezel-cap">{esc(main_screen.get("caption") or "")}</span>'
        f'{main_tags}</div>'
        f'<img src="media/{esc(main_screen["file"])}" alt="" style="position:absolute;left:7px;top:33px;width:845px;height:{main_h-40}px;object-fit:contain"></div>'
    )
    for ci, call in enumerate(left_callouts):
        cw_call = 859 if len(left_callouts) == 1 else 418
        cx = 39 + ci * 441
        acc = theme['primary'] if ci == 0 else theme['highlight']
        tint = theme['primary_tint'] if ci == 0 else theme['highlight_tint']
        bdr = theme['primary_border'] if ci == 0 else theme['highlight_border']
        ic_html = export_icon(call.get('icon') or 'smart-grid', acc, media_dir, size=30)
        parts.append(
            f'<div style="position:absolute;left:{cx}px;top:562px;width:54px;height:54px;border-radius:12px;'
            f'background:{tint};border:1px solid {bdr};display:flex;align-items:center;justify-content:center">{ic_html}</div>'
            f'<div style="position:absolute;left:{cx+66}px;top:558px;width:{cw_call-66}px;font-family:\'APHT Heavy\';font-size:19px;color:{theme["ink"]}">{esc(call["name"])}</div>'
            f'<div style="position:absolute;left:{cx+66}px;top:587px;width:{cw_call-66}px;font-size:14.5px;line-height:1.52;color:{theme["body"]}">{esc(call["desc"])}</div>'
        )

    parts.append(f'<div style="position:absolute;left:924px;top:38px;width:1px;height:592px;background:{theme["line"]}"></div>')

    right_badge = str(spec.get('right_badge') or '').strip()
    if right_badge:
        parts.append(
            f'<div style="position:absolute;left:951px;top:34px;width:142px;height:36px;border-radius:10px;'
            f'background:{theme["right_badge_grad"]};display:flex;align-items:center;'
            f'justify-content:center;font-family:\'APHT Heavy\';font-size:15px;color:#FFFFFF">{esc(right_badge)}</div>'
        )
        rt_x = 1105
    else:
        rt_x = 951
    if spec.get('right_title'):
        parts.append(
            f'<div style="position:absolute;left:{rt_x}px;top:33px;width:{1379-rt_x}px;font-family:\'APHT Heavy\';font-size:26px;color:{theme["ink"]}">{esc(spec["right_title"])}</div>'
        )

    right_bottom = 540 if kpis else 634
    if has_side:
        parts.append(
            f'<div class="bezel" style="left:951px;top:82px;width:428px;height:232px">'
            f'<div class="bezel-bar"><span class="dot" style="background:{theme["highlight"]}"></span>'
            f'<span class="bezel-cap">{esc(side_screen.get("caption") or "")}</span></div>'
            f'<img src="media/{esc(side_screen["file"])}" alt="" style="position:absolute;left:6px;top:32px;width:416px;height:194px;object-fit:contain"></div>'
        )
        # Clean flat soft-neutral cards below side screenshot (shadowless & GB001-P10 faithful!)
        rn = max(1, len(right_cards))
        cgap = 14
        ch = min(98, (right_bottom - 332 - (rn - 1) * cgap) // rn)
        for di, card in enumerate(right_cards):
            dy = 332 + di * (ch + cgap)
            acc = theme['primary'] if di == 0 else theme['highlight']
            tint = theme['primary_tint'] if di == 0 else theme['highlight_tint']
            bdr = theme['primary_border'] if di == 0 else theme['highlight_border']
            ic_html = export_icon(card.get('icon') or 'monitor', acc, media_dir, size=26)
            parts.append(
                f'<div style="position:absolute;left:951px;top:{dy}px;width:428px;height:{ch}px;border-radius:14px;'
                f'background:#F8FAFC;border:1px solid #E6ECF2">'
                f'<div style="position:absolute;left:15px;top:{(ch-48)//2}px;width:48px;height:48px;border-radius:12px;'
                f'background:{tint};border:1px solid {bdr};display:flex;align-items:center;justify-content:center">{ic_html}</div>'
                f'<div style="position:absolute;left:76px;top:14px;width:336px;font-family:\'APHT Heavy\';font-size:18px;color:{theme["ink"]}">{esc(card["name"])}</div>'
                f'<div style="position:absolute;left:76px;top:42px;width:336px;font-size:14px;line-height:1.48;color:{theme["body"]}">{esc(card["desc"])}</div></div>'
            )
    else:
        # 1-screenshot mode: clean flat soft-neutral cards with left accent strip (zero dark divider lines, zero heavy shadow!)
        cn = max(1, len(right_cards))
        cgap = 16
        avail_r = right_bottom - 84
        ch = min(142, (avail_r - (cn - 1) * cgap) // cn)
        sy = 84 + max(0, (avail_r - (cn * ch + (cn - 1) * cgap)) // 2)
        for di, card in enumerate(right_cards):
            dy = sy + di * (ch + cgap)
            acc = [theme['primary'], theme['secondary'], theme['highlight']][di % 3]
            tint = [theme['primary_tint'], theme['secondary_tint'], theme['highlight_tint']][di % 3]
            bdr = [theme['primary_border'], theme['secondary_border'], theme['highlight_border']][di % 3]
            ic_html = export_icon(card.get('icon') or 'monitor', acc, media_dir, size=28)
            parts.append(
                f'<div style="position:absolute;left:951px;top:{dy}px;width:428px;height:{ch}px;border-radius:14px;'
                f'background:#F8FAFC;border:1px solid #E6ECF2">'
                f'<div style="position:absolute;left:0;top:18px;width:4px;height:{ch-36}px;border-radius:0 3px 3px 0;background:{acc}"></div>'
                f'<div style="position:absolute;left:20px;top:{(ch-52)//2}px;width:52px;height:52px;border-radius:12px;'
                f'background:{tint};border:1px solid {bdr};display:flex;align-items:center;justify-content:center">{ic_html}</div>'
                f'<div style="position:absolute;left:86px;top:20px;width:326px;font-family:\'APHT Heavy\';font-size:19.5px;color:{theme["ink"]}">{esc(card["name"])}</div>'
                f'<div style="position:absolute;left:86px;top:52px;width:326px;font-size:14.8px;line-height:1.58;color:{theme["body"]}">{esc(card["desc"])}</div></div>'
            )

    if kpis:
        parts.append(_kpi_banner_html(kpis, 951, 554, 428, 79, val_fs=27))
    parts.append('</div>')

    return _shell_wrap(
        theme, bg_file, page_no, total,
        spec.get('chapter') or '',
        spec.get('title_hl') or '',
        spec.get('title_rest') or '',
        spec.get('brand') or '',
        spec.get('brand_en') or '',
        spec.get('footer') or '',
        '\n  '.join(parts),
        'gb-product-showcase',
    )


COMPONENT_RENDERERS = {
    'gb-system-architecture': render_system_architecture,
    'gb-capability-matrix': render_capability_matrix,
    'gb-product-showcase': render_product_showcase,
}
