#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""plan.json -> slides/*.html, using the meiyao starter class vocabulary.

This is the P1 layout-mapping layer: it turns the outline plan into real pages
without inventing or rewording content. Every text node comes from the plan.

    python3 render_plan.py decks/x/plan/plan.json --out decks/x/slides --tone light

Rules
  * one layout function per plan layout (cover / agenda / section / bullets /
    cards / steps / compare / table / image-text / image-full / images / quote /
    closing), all on the same 1600x900 grid: 96px margins, content 160..800
  * a layout that cannot hold the content degrades along a fixed chain
    (steps -> cards -> bullets, image-* -> bullets, table -> bullets) and the
    downgrade is written to render_report.md
  * no truncation: if a string does not fit, the renderer says so and keeps the
    text; the fix belongs in plan.json, not in the HTML
"""
import argparse
import html
import json
import math
import os
import re
import shutil
import sys
from pathlib import Path

from font_paths import rewrite
from platform_compat import find_assets_dir
from template_modules import adapt_modules, ModuleFitError

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
ASSETS = find_assets_dir(SKILL)
sys.path.insert(0, str(HERE))
from plan_deck import wchars  # noqa: E402

STYLE_TONE = {'l1': 'light', 'l2': 'light', 'l3': 'light', 'l4': 'light',
              'l5': 'light', 'l6': 'light',
              'd1': 'dark', 'd2': 'dark', 'd3': 'dark', 'd4': 'dark'}


def approved_style(plan_path):
    """Read the preset written by design_directions.py, if any."""
    p = Path(plan_path).resolve()
    for parent in (p.parent, p.parent.parent):
        f = parent / 'direction-approved.md'
        if f.is_file():
            m = re.search(r'[（(]([ld][1-6])[）)]', f.read_text(encoding='utf-8'))
            if m and m.group(1) in STYLE_TONE:
                return m.group(1)
    return ''


PALETTE = {
    'light': {'accent': '1E62FF', 'accent2': '4FA6FF', 'ink': '0B2A5B',
              'muted': '5A718F', 'line': 'D9E3F3', 'zebra': 'F2F6FF',
              'surface': 'FFFFFF', 'head_text': 'FFFFFF'},
    'dark': {'accent': '3FE0FF', 'accent2': '6AA8FF', 'ink': 'EAF3FF',
             'muted': '7E93B4', 'line': '2A4568', 'zebra': '16304F',
             'surface': '0E2038', 'head_text': '08121F'},
}

TIME_CAT = re.compile(
    r'^((19|20)\d{2}(年|年度)?|(第?[一二三四1-4]季度)|Q[1-4]|\d{1,2}\s*月(份)?|'
    r'\d{4}[-/.]\d{1,2}([-/.]\d{1,2})?|\d{1,2}[-/.]\d{1,2})$')

MARGIN = 96
CONTENT_RIGHT = 1504
CONTENT_BOTTOM = 804
TOP = 74

EXTRA_CSS = """
.p-title{position:absolute;left:96px;width:1320px;font-family:'APHT Black';color:var(--ink);
  letter-spacing:.005em;line-height:1.22;margin:0}
.p-lead{position:absolute;left:96px;width:1240px;font-size:17px;line-height:1.55;color:var(--muted)}
.p-kick{position:absolute;left:96px;top:40px;color:var(--accent);font-weight:700;letter-spacing:.14em}
.hdr-rule{position:absolute;left:96px;width:1408px;height:1px;background:var(--line)}
.ftr-rule{position:absolute;left:96px;top:836px;width:1408px;height:1px;background:var(--line)}
.rule{position:absolute;left:96px;height:4px;border-radius:2px;background:var(--accent)}
.rowline{position:absolute;left:96px;width:1408px;height:1px;background:var(--line)}
.rownum{font-family:'DDIN';font-size:18px;font-weight:700;color:var(--accent);letter-spacing:.06em}
.rowtext{font-size:20px;line-height:1.55;color:var(--ink);letter-spacing:.005em}
.cardname{font-family:'APHT Heavy';font-size:22px;color:var(--ink);letter-spacing:.01em;line-height:1.35}
.carddesc{font-size:16px;line-height:1.68;color:var(--body);margin-top:8px}
.cardidx{position:absolute;right:24px;top:20px;font-family:'DDIN';font-size:16px;font-weight:700;color:var(--muted);letter-spacing:.08em}
.icon-badge{width:46px;height:46px;border-radius:10px;background:var(--accent-soft,#EAF3F0);display:flex;align-items:center;justify-content:center;flex-shrink:0}
.card-accent{position:absolute;left:0;top:0;width:100%;height:4px;background:var(--accent);border-radius:10px 10px 0 0}
.tblhead{position:absolute;left:96px;width:1408px;background:var(--accent);border-radius:8px}
.tblcell{position:absolute;font-size:16px;color:var(--ink);line-height:1.4;padding:0 18px;
  display:flex;align-items:center}
.tblcell.hd{color:#fff;background:var(--accent);font-family:'APHT Heavy';font-size:16px;letter-spacing:.04em}
.tblrowbg{position:absolute;left:96px;width:1408px;background:var(--zebra,#F3EFE8);border-radius:6px}
.tblcap{position:absolute;left:96px;width:1408px;font-family:'DDIN';font-size:11px;
  letter-spacing:.18em;color:var(--muted)}
.artbox{position:absolute;border-radius:16px;overflow:hidden;border:1px solid var(--line);
  background:rgba(255,255,255,.5);box-shadow:var(--shadow)}
.artbox img{display:block;width:100%;height:100%;object-fit:cover}
.imgcap{position:absolute;font-size:12.5px;color:var(--muted);letter-spacing:.04em}
.vs{position:absolute;width:82px;height:82px;border-radius:50%;background:var(--accent);color:#fff;
  display:flex;align-items:center;justify-content:center;font-family:'DDIN';font-size:22px;
  letter-spacing:.06em;box-shadow:var(--shadow)}
.chipnum{font-family:'DDIN';font-size:34px;color:var(--accent)}
.chipcap{font-size:12.5px;color:var(--muted);letter-spacing:.14em;margin-left:6px}
.stepnum{font-family:'DDIN';font-size:40px;color:var(--accent);letter-spacing:.02em}
.sectnum{position:absolute;right:96px;top:180px;font-family:'DDIN';font-size:300px;line-height:.9;
  color:rgba(30,98,255,.08);letter-spacing:0}
.quotemark{position:absolute;left:96px;top:250px;font-family:'Mont Black';font-size:140px;
  line-height:1;color:rgba(30,98,255,.12)}
.quotetext{position:absolute;left:210px;width:1180px;font-family:'APHT Heavy';font-size:34px;
  line-height:1.6;color:var(--ink)}
.quoteby{position:absolute;left:212px;font-size:14px;color:var(--muted);letter-spacing:.12em}
.bigclose{position:absolute;right:60px;top:120px;font-family:'Mont Black';font-size:150px;
  line-height:1;color:var(--wm);letter-spacing:.01em}
.darkpanel{position:absolute;background:linear-gradient(120deg,#0B2A5B,#163E7A);border-radius:0}
.ucrow{position:absolute;display:flex;flex-wrap:wrap;gap:10px}
.uc{display:inline-flex;align-items:center;height:38px;padding:0 16px;border-radius:10px;
  background:rgba(30,98,255,.07);border:1px solid var(--line);font-size:12.5px;color:var(--ink);
  letter-spacing:.04em}
.featimg{position:absolute;border-radius:14px;overflow:hidden;border:1px solid var(--line);
  box-shadow:var(--shadow);background:rgba(255,255,255,.6)}
.featimg img{display:block;width:100%;height:100%;object-fit:cover}
.featbul{position:absolute;font-size:17px;line-height:1.65;color:var(--body)}
.theme-dark .darkpanel{background:linear-gradient(120deg,#081426,#0E2038)}

/* composed layouts: hero element / numbered evidence / hub / funnel / kpi */
.hero-el{position:absolute;display:flex;align-items:center;justify-content:center;pointer-events:none}
.hero-el img{display:block;max-width:100%;max-height:100%;object-fit:contain;
  filter:drop-shadow(0 24px 50px rgba(11,42,91,.20))}
.ev-num{position:absolute;font-family:'DDIN';font-size:44px;line-height:1;
  color:transparent;-webkit-text-stroke:1.5px var(--accent);letter-spacing:.02em}
.hub-ring{position:absolute;border-radius:50%;border:1px dashed var(--line);
  background:radial-gradient(circle,rgba(30,98,255,.07),rgba(30,98,255,0) 68%)}
.hub-center{position:absolute;width:190px;height:190px;border-radius:50%;
  display:flex;align-items:center;justify-content:center;text-align:center;
  background:linear-gradient(140deg,var(--accent),var(--accent-2));color:#fff;
  font-family:'APHT Heavy';font-size:22px;line-height:1.35;letter-spacing:.04em;
  box-shadow:0 24px 60px rgba(30,98,255,.32)}
.hub-node{position:absolute;display:flex;align-items:center;justify-content:center;
  text-align:center;padding:0 18px;border-radius:14px;background:var(--card);
  border:1px solid var(--line);box-shadow:var(--shadow);
  font-size:15.5px;line-height:1.5;color:var(--ink)}
.funnel-row{position:absolute;height:64px;display:flex;align-items:center;justify-content:center;
  gap:14px;border-radius:10px;background:linear-gradient(90deg,rgba(30,98,255,.92),rgba(79,166,255,.72));
  color:#fff;font-family:'APHT Heavy';font-size:18px;letter-spacing:.04em;
  box-shadow:0 14px 34px rgba(30,98,255,.20)}
.funnel-row:nth-of-type(even){background:linear-gradient(90deg,rgba(11,42,91,.90),rgba(30,98,255,.62))}
.kpi-card{position:absolute;display:flex;flex-direction:column;justify-content:center;
  padding:0 30px;border-radius:18px;background:var(--card);border:1px solid var(--line);
  box-shadow:var(--shadow)}
.kpi-num{font-family:'DDIN';font-size:72px;line-height:1;color:var(--accent);letter-spacing:.01em}
.kpi-label{margin-top:16px;font-size:16px;line-height:1.6;color:var(--body)}
.theme-dark .hero-el img{filter:drop-shadow(0 24px 50px rgba(0,0,0,.45))}
.theme-dark .icon-badge{background:rgba(63,224,255,.14);border:1px solid rgba(63,224,255,.28)}
.theme-dark .card{background:rgba(20,44,78,.82);border-color:rgba(120,180,255,.28)}
"""


def asset_rel(asset, out):
    """资源相对输出目录的 URL 路径，兼容 /tmp 与 /private/tmp 软链。"""
    return os.path.relpath(os.path.realpath(str(asset)),
                           os.path.realpath(str(out))).replace(os.sep, '/')


def _rgb(value):
    text = str(value or '').strip().lstrip('#')
    if len(text) == 3:
        text = ''.join(ch * 2 for ch in text)
    if len(text) != 6:
        return None
    try:
        return [int(text[i:i + 2], 16) for i in (0, 2, 4)]
    except ValueError:
        return None


def modified_color(value, modifiers=None):
    """把 OOXML 的 tint/shade/lumMod/lumOff 合成为浏览器可用的 RGB。"""
    modifiers = modifiers or {}
    rgb = _rgb(value)
    if not rgb:
        return value
    tint = float(modifiers.get('tint') or 0)
    shade = float(modifiers.get('shade') or 0)
    rgb = [round(max(0, min(255, channel * (1 - shade) * (1 - tint) + 255 * tint)))
           for channel in rgb]
    lum_mod = modifiers.get('lum_mod')
    lum_off = modifiers.get('lum_off')
    if lum_mod is not None or lum_off is not None:
        import colorsys
        hue, lightness, saturation = colorsys.rgb_to_hls(*(channel / 255.0 for channel in rgb))
        lightness = max(0.0, min(1.0, lightness * float(lum_mod if lum_mod is not None else 1.0)
                                 + float(lum_off or 0)))
        rgb = [round(channel * 255) for channel in colorsys.hls_to_rgb(hue, lightness, saturation)]
    return '#%02X%02X%02X' % tuple(rgb)


def color_css(value, modifiers=None):
    """保留 alpha 的 CSS 颜色；builder 会将其还原为原生透明度。"""
    rgb = _rgb(value)
    if not rgb:
        return value or 'transparent'
    alpha = max(0.0, min(1.0, float((modifiers or {}).get('alpha', 1.0))))
    if alpha >= 0.999:
        return '#%02X%02X%02X' % tuple(rgb)
    return 'rgba(%d,%d,%d,%.4f)' % (*rgb, alpha)


def fill_color_css(detail, fallback='transparent'):
    if not isinstance(detail, dict) or detail.get('kind') != 'solid':
        return fallback
    return color_css(modified_color(detail.get('color'), detail), detail)


def gradient_css(spec):
    """把提取到的渐变换算成 CSS，兼容 DSH 色标对与 profile 的字典色标。"""
    spec = spec or {}
    stops = spec.get('stops') or []
    modifiers = spec.get('stop_modifiers') or []
    painted = []
    for index, stop in enumerate(stops):
        mods = modifiers[index] if index < len(modifiers) else {}
        if isinstance(stop, dict):
            color = stop.get('color')
            position = float(stop.get('pos') or 0)
            if position <= 1:
                position *= 100
            mods = stop.get('modifiers') or mods
        elif isinstance(stop, (list, tuple)) and len(stop) >= 2:
            position, color = float(stop[0]), stop[1]
        else:
            continue
        if not _rgb(color):
            continue
        painted.append('%s %.1f%%' % (color_css(modified_color(color, mods), mods), position))
    if len(painted) < 2:
        return ''
    if spec.get('kind') == 'radial':
        return 'radial-gradient(circle at 50% 50%, ' + ', '.join(painted) + ')'
    return 'linear-gradient(' + ('%.1f' % float(spec.get('angle', 90))) + 'deg, ' + ', '.join(painted) + ')'


def custom_path_css(path):
    points = (path or {}).get('points') or []
    if len(points) < 3:
        return ''
    return 'polygon(' + ', '.join('%.2f%% %.2f%%' % (float(x) * 100, float(y) * 100)
                                  for x, y in points) + ')'


def esc(s):
    return html.escape(str(s or ''), quote=True)


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


INDEX_HEAD = re.compile(r'^(序号|序|编号|No\.?|#)$', re.I)


def table_widths(head, total, ncols, default_first):
    """Index columns stay narrow; other tables use the design's first width."""
    if ncols < 2:
        return [total]
    if head and INDEX_HEAD.match(str(head[0]).strip()):
        first = max(32, min(84, int(total * 0.06)))
        rest = int((total - first) / (ncols - 1))
        return [first] + [rest] * (ncols - 1)
    rest = int((total - default_first) / (ncols - 1))
    return [default_first] + [rest] * (ncols - 1)


def nice_max(v):
    """坐标轴上界取整到 1/2/2.5/5×10^n，原生图表与预览用同一把尺。"""
    if v <= 0:
        return 1.0
    exp = math.floor(math.log10(v))
    base = 10 ** exp
    for m in (1, 1.5, 2, 2.5, 3, 4, 5, 10):
        if v <= m * base:
            return float(m * base)
    return float(10 * base)


def norm(s):
    return re.sub(r'[\s，。；：、！？,.;:!?（）()“”"\'‘’]', '', s or '')


def fit_title(title, width=1320):
    """返回 (字号, 行数)；编辑风克制大标题，优先单行利落呈现。"""
    for size in (44, 40, 36, 32):
        cpl = width / (float(size) * 1.08)
        lines = max(1, int(math.ceil(wchars(title) / cpl)))
        if lines <= 1:
            return size, 1
    for size in (38, 34):
        cpl = width / (float(size) * 1.08)
        lines = max(1, int(math.ceil(wchars(title) / cpl)))
        if lines <= 2:
            return size, lines
    return 32, 3


def line_count(text, width, size):
    return max(1, int(math.ceil(wchars(text) / (width / float(size) * 1.02))))


def body_size(items):
    if not items:
        return 22
    m = max(wchars(t) for t in items)
    if m <= 22:
        return 24
    if m <= 34:
        return 22
    if m <= 46:
        return 20
    return 18


class Renderer(object):
    def __init__(self, plan, tone='light', style='', brand='', brand_sub='', meta='', year='',
                 media_dir=None, plan_dir=None, charts='auto', chart_type='auto',
                 template_profile=None, template_css_path=None, template_assets_dir=None,
                 template_page_map=None, taste=None):
        self.plan = plan
        self.tone = tone
        self.style = style
        self.taste = taste or {}
        self.template_profile = template_profile
        self.template_css_path = Path(template_css_path) if template_css_path else None
        self.template_assets_dir = Path(template_assets_dir) if template_assets_dir else None
        self.template_page_map = template_page_map or {}
        slide_size = (template_profile or {}).get('slide_size') or {}
        emu_width = slide_size.get('emu', [None])[0]
        self.template_px_per_pt = (slide_size.get('design_space') or {}).get('px_per_pt') or (
            1600.0 / (float(emu_width) / 914400.0 * 72.0) if emu_width else 2.0)
        self.brand = brand or plan.get('brand') or (plan['source'].get('title') or '演示文稿')[:14]
        self.brand_sub = brand_sub or plan.get('brand_sub') or ''
        self.meta = meta or plan.get('meta') or 'DOCUMENT / DECK'
        self.year = year or plan.get('year') or (plan['source'].get('created') or '')[:4] or '2026'
        self.media_dir = Path(media_dir) if media_dir else None
        self.plan_dir = Path(plan_dir) if plan_dir else Path('.')
        self.total = int(plan.get('_orig_total') or len(plan['pages']))
        self.charts = charts
        self.chart_type = chart_type
        self.palette = dict(PALETTE.get(tone, PALETTE['light']))
        if style:
            preset_css = ASSETS / 'styles' / (style + '.css')
            if preset_css.is_file():
                ptxt = preset_css.read_text(encoding='utf-8')
                for css_var, pal_key in (('--accent', 'accent'), ('--accent-2', 'accent2'),
                                         ('--ink', 'ink'), ('--muted', 'muted'),
                                         ('--surface', 'surface'), ('--line', 'line'),
                                         ('--zebra', 'zebra'), ('--accent-soft', 'accent_soft')):
                    mm = re.search(rf'{re.escape(css_var)}\s*:\s*#([0-9A-Fa-f]{{6}})\b', ptxt)
                    if mm:
                        self.palette[pal_key] = mm.group(1).upper()
        self.native = []
        self.upgrades = []
        # 被拆成多页的表：整张表都不升级成图表，避免同一张表一半图一半表
        self.split_captions = {
            str((pg.get('table') or {}).get('caption') or '').replace('（续）', '').strip()
            for pg in plan.get('pages', [])
            if str((pg.get('table') or {}).get('caption') or '').endswith('（续）')}
        self.rows = []
        self.warnings = []
        self.media_used = {}
        self._icon_cache = {}

    def semantic_icon_html(self, text, explicit_hint='', size=None):
        """Resolve a themed SVG icon from the 2,310-icon shared library when taste enables semantic icons."""
        ic_cfg = (self.taste.get('icons') or {})
        policy = (ic_cfg.get('policy') or '').strip().lower()
        if not policy and not explicit_hint:
            return ''
        if policy == 'none':
            return ''
        if self.template_profile:
            return ''
        q = re.sub(r'[_\s]+', ' ', (explicit_hint or '').strip())
        if not q:
            # Extract concise Chinese/English keyword from item title
            t = re.sub(r'[（(].*?[)）]', '', str(text or '')).strip()
            q = re.split(r'[：:，,。；;\s]', t)[0][:10]
        if not q:
            return ''
        px = int(size or ic_cfg.get('size') or 34)
        variant = ic_cfg.get('variant') or '48'
        color_hex = '#' + (self.palette.get('accent') or '1E62FF').lstrip('#')
        ckey = (q, color_hex, variant)
        rel = self._icon_cache.get(ckey)
        if rel is None:
            rel = ''
            try:
                import icon_helper
                hits = icon_helper.search_icons(q.replace(' ', '-'), limit=1, variant=variant) or icon_helper.search_icons(q, limit=1, variant=variant)
                if not hits and len(q) >= 2:
                    for tok in re.split(r'[\s\-]+', q):
                        if len(tok) >= 2:
                            hits = icon_helper.search_icons(tok, limit=1, variant=variant)
                            if hits:
                                break
                if not hits and len(q) >= 2:
                    for n in range(len(q) - 1):
                        hits = icon_helper.search_icons(q[n:n + 2], limit=1, variant=variant)
                        if hits:
                            break
                if hits and hits[0]['path'].is_file():
                    svg_txt = icon_helper.recolor_svg(hits[0]['path'].read_text(encoding='utf-8'), color_hex)
                    out_name = f"ic-{hits[0]['slug']}-{color_hex.lstrip('#')}.svg"
                    media_out = self.out / 'media'
                    media_out.mkdir(parents=True, exist_ok=True)
                    (media_out / out_name).write_text(svg_txt, encoding='utf-8')
                    rel = f'media/{out_name}'
            except Exception:
                rel = ''
            self._icon_cache[ckey] = rel
        if not rel:
            return ''
        return ('<img src="%s" data-icon="1" alt="" style="width:%dpx;height:%dpx;'
                'object-fit:contain;display:block;flex-shrink:0">' % (esc(rel), px, px))

    # ---------- shared ----------
    def chrome(self, page):
        no = page['no']
        sec = page.get('section') or page.get('kicker') or ''
        foot_left = '%s · %s' % (esc(self.brand), esc(self.meta)) if self.meta and self.meta != 'DOCUMENT / DECK' else esc(self.brand)
        return (
            '<div class="topbar"></div>\n'
            '  <div class="pg" style="top:36px;right:96px;font-size:14px;color:var(--muted)">%02d<i>/ %d</i></div>\n'
            '  <div class="ftr-rule"></div>\n'
            '  <div class="foot" style="left:96px;right:96px;bottom:22px;font-size:12px;letter-spacing:.08em">'
            '<span>%s</span><span>%s</span><span>%s</span></div>'
            % (no, self.total, foot_left, esc(sec)[:40], esc(self.year))
        )

    def kicker(self, page, text=None, x=None):
        t = text if text is not None else (page.get('kicker') or (self.brand.upper() if self.brand else ''))
        if not t:
            return ''
        left = 'left:%dpx;' % x if x is not None else ''
        return '<div class="kick p-kick" style="%s">%s</div>' % (left, esc(t))

    def heading(self, page, width=1320, top=TOP, x=None):
        title = page.get('title') or ''
        size, lines = fit_title(title, width)
        if lines > 2:
            self.warn(page, '标题约 %d 字宽，超过两行，已压到 32px，建议缩短' % int(wchars(title)))
        used_lines = min(lines, 2)
        dy = int(size * 1.32 * used_lines)
        shown = title
        if lines >= 2 and len(title) >= 8:
            cut = (len(title) + 1) // 2
            while cut < len(title) - 2 and title[cut - 1].isascii() and title[cut - 1].isalnum() \
                    and title[cut].isascii() and title[cut].isalnum():
                cut += 1
            shown = esc(title[:cut]) + '<br>' + esc(title[cut:])
        else:
            shown = esc(title)
        left = 'left:%dpx;' % x if x is not None else ''
        html_title = ('<div class="p-title" style="%stop:%dpx;font-size:%dpx;width:%dpx">%s</div>'
                      % (left, top, size, width, shown))
        return html_title, top + dy

    def lead(self, page, top, width=1240, x=None):
        lead = page.get('lead') or ''
        if not lead:
            return '<div class="hdr-rule" style="top:%dpx"></div>' % (top + 14), top + 28
        size = 17 if width > 600 else 16
        lines = line_count(lead, width, size)
        if lines > 2 and width > 600:
            self.warn(page, '导语 %d 行，超过两行，建议压到 90 字以内' % lines)
        h = int(size * 1.55 * lines)
        left = 'left:%dpx;' % x if x is not None else ''
        rule_y = top + 12 + h + 14
        block = ('<div class="p-lead" style="%stop:%dpx;width:%dpx;font-size:%dpx">%s</div>\n'
                 '  <div class="hdr-rule" style="top:%dpx"></div>'
                 % (left, top + 10, width, size, esc(lead), rule_y))
        return block, rule_y + 18

    def content_top(self, y):
        return max(206, min(y + 14, CONTENT_BOTTOM - 260))

    def notes_text(self, page):
        bits = []
        raw_notes = page.get('notes')
        notes_dict = raw_notes if isinstance(raw_notes, dict) else {}
        script = raw_notes.strip() if isinstance(raw_notes, str) else notes_dict.get('script')
        if script:
            bits.append('备注：' + str(script))
        if page.get('lead'):
            bits.append('导语：' + str(page['lead']))
        dropped = notes_dict.get('dropped') or []
        if dropped:
            bits.append('未上屏（可作口播）：' + ' ／ '.join(dropped))
        trace = notes_dict.get('trace') or []
        if trace:
            bits.append('原文：' + '、'.join(trace))
        s = ' ｜ '.join(bits)
        return s[:1800]

    def warn(self, page, msg):
        self.warnings.append((page['no'], msg))

    # ---------- media ----------
    def image_html(self, page, im, x, y, w, h, radius=16):
        src = self.resolve_media(page, im)
        if not src:
            return ''
        cap = im.get('caption') or ''
        out = ('<div class="artbox" style="left:%dpx;top:%dpx;width:%dpx;height:%dpx;border-radius:%dpx">'
               '<img src="%s" alt="%s"></div>' % (x, y, w, h, radius, esc(src), esc(im.get('alt') or '')))
        if cap:
            out += '<div class="imgcap" style="left:%dpx;top:%dpx;width:%dpx">%s</div>' % (
                x, y + h + 12, w, esc(cap))
        return out

    def element_html(self, page, x, y, w, h):
        el = page.get('hero_element') or {}
        src = el.get('src') or ''
        if not src:
            return ''
        p = Path(src)
        if not p.is_absolute():
            p = SKILL / p
        if not p.exists():
            self.warn(page, '找不到视觉元素 %s' % src)
            return ''
        dst = self.slides_dir / 'media' / ('el-' + el.get('id', p.stem) + p.suffix)
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists() or dst.stat().st_size != p.stat().st_size:
            shutil.copyfile(str(p), str(dst))
        return ('<div class="hero-el" style="left:%dpx;top:%dpx;width:%dpx;height:%dpx">'
                '<img src="media/%s" alt="%s"></div>' % (
                    x, y, w, h, esc(dst.name), esc(el.get('id') or '')))

    def find_media(self, im):
        path = im.get('path')
        if not path:
            return None
        if path in self.media_used:
            return self.media_used[path]
        cands = []
        if self.media_dir:
            cands += [self.media_dir / Path(path).name, self.media_dir / path]
        cands += [self.plan_dir / path, self.plan_dir.parent / path,
                  self.plan_dir.parent / 'ingest' / path,
                  self.plan_dir / 'media' / Path(path).name]
        for c in cands:
            if c.exists():
                return c
        return None

    def resolve_media(self, page, im):
        path = im.get('path')
        src = self.find_media(im)
        if not src:
            self.warn(page, '找不到图片 %s，已改用无图版式' % path)
            return ''
        if self.media_used.get(path):
            return self.media_used[path]
        dst = self.slides_dir / 'media' / Path(path).name
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists() or dst.stat().st_size != src.stat().st_size:
            shutil.copyfile(str(src), str(dst))
        rel = 'media/' + Path(path).name
        self.media_used[path] = rel
        return rel

    # ---------- layouts ----------
    def l_cover(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page, 'COVER / 方案'))
        wide = 860 if not (page.get('images') or []) else 760
        title, y = self.heading(page, width=wide, top=252)
        out.append(title)
        out.append('<div class="rule" style="top:%dpx;width:120px"></div>' % (y + 6))
        if page.get('lead'):
            out.append('<div class="p-lead" style="top:%dpx;width:%dpx;font-size:20px">%s</div>'
                       % (y + 34, wide, esc(page['lead'])))
        chips = []
        for num, cap in (page.get('stats') or [])[:3]:
            chips.append('<div class="chip"><b>%s</b><span>%s</span></div>' % (esc(num), esc(cap)))
        if chips:
            out.append('<div style="position:absolute;left:96px;top:648px;display:flex;gap:16px">%s</div>'
                       % ''.join(chips))
        imgs = page.get('images') or []
        if imgs:
            out.append(self.image_html(page, imgs[0], 940, 180, 600, 520))
        else:
            out.append(self.cover_info())
        out.append('<div class="wm" style="left:96px;bottom:70px;font-size:150px">%s</div>' % esc(self.year))
        return '\n  '.join(out)

    def cover_info(self):
        src = self.plan.get('source') or {}
        sm = self.plan.get('summary') or {}
        rows = [('DOCUMENT', src.get('file') or ''),
                ('AUTHOR', src.get('author') or '—'),
                ('DATE', (src.get('created') or '')[:10] or '—'),
                ('PAGES', '%d 页 / %d 节' % (sm.get('pages') or self.total, sm.get('sections') or 0))]
        out = ['<div style="position:absolute;left:1000px;top:250px;width:504px;height:1px;'
               'background:var(--line)"></div>']
        for i, (label, value) in enumerate(rows):
            y = 286 + i * 82
            out.append('<div class="sub" style="position:absolute;left:1000px;top:%dpx">%s</div>'
                       % (y, esc(label)))
            out.append('<div style="position:absolute;left:1000px;top:%dpx;width:470px;font-size:17px;'
                       'line-height:1.5;color:var(--ink)">%s</div>' % (y + 24, esc(value)))
            out.append('<div style="position:absolute;left:1000px;top:%dpx;width:504px;height:1px;'
                       'background:var(--line)"></div>' % (y + 64))
        return '\n  '.join(out)

    def l_agenda(self, page):
        """Editorial 2-column agenda: left architectural accent anchor panel + right hairline chapter list."""
        out = [self.chrome(page)]
        items = page.get('items') or []
        if len(items) > 8:
            self.warn(page, '目录 %d 条，只放前 8 条' % len(items))
            items = items[:8]
        # Left deep-accent architectural panel
        out.append('<div style="position:absolute;left:96px;top:92px;width:420px;height:696px;'
                   'border-radius:14px;background:var(--accent);padding:52px 44px">'
                   '<div style="font-family:\'DDIN\';font-size:13px;letter-spacing:.22em;color:rgba(255,255,255,.72)">CONTENTS / 目录</div>'
                   '<div style="font-family:\'APHT Black\';font-size:48px;line-height:1.2;color:#FFFFFF;margin-top:22px">%s</div>'
                   '<div style="width:64px;height:4px;background:var(--accent-2);border-radius:2px;margin-top:28px"></div>'
                   '<div style="position:absolute;left:44px;bottom:48px;right:44px;font-size:16px;line-height:1.65;color:rgba(255,255,255,.82)">%s</div>'
                   '</div>' % (esc(page.get('title') or '汇报目录'), esc(self.plan.get('title') or self.brand)))
        # Right spacious chapter rows with hairline dividers
        rx, rw = 576, 928
        n = max(1, len(items))
        top_y = 112
        avail = 660
        step = min(156, avail // n)
        for i, it in enumerate(items):
            name, desc = self.split_name(it['text'])
            yy = top_y + i * step
            out.append('<div style="position:absolute;left:%dpx;top:%dpx;width:%dpx;height:1px;background:var(--line)"></div>'
                       % (rx, yy, rw))
            out.append('<div style="position:absolute;left:%dpx;top:%dpx;font-family:\'DDIN\';'
                       'font-size:38px;font-weight:700;color:var(--accent);line-height:1">%02d</div>'
                       % (rx, yy + 28, i + 1))
            out.append('<div class="cardname" style="position:absolute;left:%dpx;top:%dpx;width:%dpx;font-size:26px">%s</div>'
                       % (rx + 84, yy + 24, rw - 92, esc(name)))
            if desc:
                out.append('<div class="carddesc" style="position:absolute;left:%dpx;top:%dpx;width:%dpx;font-size:16px;margin-top:0">%s</div>'
                           % (rx + 84, yy + 64, rw - 92, esc(desc)))
        out.append('<div style="position:absolute;left:%dpx;top:%dpx;width:%dpx;height:1px;background:var(--line)"></div>'
                   % (rx, top_y + n * step, rw))
        return '\n  '.join(out)

    def l_section(self, page):
        out = [self.chrome(page)]
        no = page.get('chapter_no') or page.get('no')
        out.append('<div class="sectnum">%02d</div>' % int(no))
        out.append(self.kicker(page, page.get('kicker') or ('CHAPTER %02d' % int(no))))
        out.append('<div class="p-title" style="top:360px;font-size:72px">%s</div>' % esc(page['title']))
        out.append('<div class="rule" style="top:470px;width:150px"></div>')
        return '\n  '.join(out)

    def l_bullets(self, page, top=None):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page, top=top or TOP)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        items = page.get('items') or []
        size = body_size([it['text'] for it in items])
        if len(items) <= 2:
            size = max(size, 24)
        start = self.content_top(y)
        n = max(1, len(items))
        cap = 150 if n <= 2 else (110 if n == 3 else 96)
        step = int(min(cap, (CONTENT_BOTTOM - start) / n))
        if step < 58:
            self.warn(page, '要点 %d 条，行高 %dpx 偏挤' % (len(items), step))
        out.append('<div class="rowline" style="top:%dpx"></div>' % (start - 16))
        for i, it in enumerate(items):
            yy = start + i * step
            out.append('<div class="rownum" style="position:absolute;left:96px;top:%dpx">%02d</div>'
                       % (yy + 8, i + 1))
            lines = line_count(it['text'], 1330, size)
            if lines > 2:
                self.warn(page, '第 %d 条要点 %d 行，建议压到 46 字以内' % (i + 1, lines))
            out.append('<div class="rowtext" style="position:absolute;left:160px;top:%dpx;'
                       'width:1320px;font-size:%dpx">%s</div>'
                       % (yy, size, esc(it['text'])))
            if i < len(items) - 1:
                out.append('<div class="rowline" style="top:%dpx"></div>' % (yy + step - 14))
        return '\n  '.join(out)

    def split_name(self, text):
        """卡片需要短标题：在第一个逗号处断开，不重新造句。"""
        m = re.match(r'^([^，。；：,:;]{2,16})[，。；：,:;]\s*(.+)$', text)
        if m and wchars(m.group(2)) >= 6:
            return m.group(1), m.group(2)
        return text, ''

    def l_cards(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        items = page.get('items') or []
        icons_hint = page.get('icons') or []
        variant = (page.get('variant') or '').strip().lower()
        n = min(len(items), 8)
        top_zone = self.content_top(y)
        avail_h = CONTENT_BOTTOM - top_zone
        max_desc_len = max((len(self.split_name(it['text'])[1]) for it in items[:8]), default=0)
        compact_copy = max_desc_len <= 32
        gap_x, gap_y = 28, 28
        rects = []
        if n <= 3 or variant == '3col':
            cols = max(1, min(n, 3))
            cw = int((1408 - (cols - 1) * gap_x) / cols)
            rows = 1 if n <= 3 else 2
            ch = min(320 if compact_copy else 380, avail_h - 40) if rows == 1 else min(210 if compact_copy else 256, (avail_h - gap_y) // 2)
            total_h = rows * ch + (rows - 1) * gap_y
            start = top_zone + max(0, (avail_h - total_h) // 2)
            for i in range(n):
                r, c = i // cols, i % cols
                rects.append((MARGIN + c * (cw + gap_x), start + r * (ch + gap_y), cw, ch, cols))
        elif n == 4 or variant == '2x2':
            cols, cw, rows = 2, (1408 - gap_x) // 2, 2
            ch = min(196 if compact_copy else 224, (avail_h - gap_y) // 2)
            start = top_zone + max(0, (avail_h - (2 * ch + gap_y)) // 2)
            for i in range(4):
                rects.append((MARGIN + (i % 2) * (cw + gap_x), start + (i // 2) * (ch + gap_y), cw, ch, 2))
        elif n == 5:
            ch = min(200 if compact_copy else 232, (avail_h - gap_y) // 2)
            start = top_zone + max(0, (avail_h - (2 * ch + gap_y)) // 2)
            cw1 = (1408 - 2 * gap_x) // 3
            for i in range(3):
                rects.append((MARGIN + i * (cw1 + gap_x), start, cw1, ch, 3))
            cw2 = (1408 - gap_x) // 2
            for i in range(2):
                rects.append((MARGIN + i * (cw2 + gap_x), start + ch + gap_y, cw2, ch, 2))
        elif n == 6 or variant == '2x3':
            cols, cw, rows = 3, (1408 - 2 * gap_x) // 3, 2
            ch = min(200 if compact_copy else 228, (avail_h - gap_y) // 2)
            start = top_zone + max(0, (avail_h - (2 * ch + gap_y)) // 2)
            for i in range(n):
                rects.append((MARGIN + (i % 3) * (cw + gap_x), start + (i // 3) * (ch + gap_y), cw, ch, 3))
        elif n == 7:
            ch = min(200 if compact_copy else 232, (avail_h - gap_y) // 2)
            start = top_zone + max(0, (avail_h - (2 * ch + gap_y)) // 2)
            cw1 = (1408 - 3 * gap_x) // 4
            for i in range(4):
                rects.append((MARGIN + i * (cw1 + gap_x), start, cw1, ch, 4))
            cw2 = (1408 - 2 * gap_x) // 3
            for i in range(3):
                rects.append((MARGIN + i * (cw2 + gap_x), start + ch + gap_y, cw2, ch, 3))
        else:
            cols, cw, rows = 4, (1408 - 3 * gap_x) // 4, 2
            ch = min(200 if compact_copy else 228, (avail_h - gap_y) // 2)
            start = top_zone + max(0, (avail_h - (2 * ch + gap_y)) // 2)
            for i in range(n):
                rects.append((MARGIN + (i % 4) * (cw + gap_x), start + (i // 4) * (ch + gap_y), cw, ch, 4))
        for i, it in enumerate(items[:n]):
            x, yy, cw, ch, cols = rects[i]
            name, desc = self.split_name(it['text'])
            hint = icons_hint[i] if i < len(icons_hint) else ''
            ic_html = self.semantic_icon_html(name, explicit_hint=hint, size=26)
            stripe_col = 'var(--accent-2)' if (i == 0 and n <= 4) else 'var(--accent)'
            out.append('<div class="card" style="left:%dpx;top:%dpx;width:%dpx;height:%dpx;padding:26px 26px 22px">'
                       '<div class="card-accent" style="background:%s"></div>'
                       '<div class="cardidx">%02d</div>'
                       % (x, yy, cw, ch, stripe_col, i + 1))
            if ic_html:
                out.append('<div style="display:flex;align-items:center;gap:14px">'
                           '<div class="icon-badge">%s</div>'
                           '<div class="cardname" style="width:%dpx;font-size:%dpx">%s</div></div>'
                           % (ic_html, cw - 148, 21 if cols >= 4 else 23, esc(name)))
            else:
                out.append('<div class="cardname" style="width:%dpx;font-size:%dpx">%s</div>'
                           % (cw - 88, 21 if cols >= 4 else 23, esc(name)))
            if desc:
                out.append('<div class="carddesc" style="width:%dpx;font-size:%dpx;margin-top:16px;line-height:1.68">%s</div>'
                           % (cw - 52, 16 if cols >= 4 else 18, esc(desc)))
            out.append('</div>')
        return '\n  '.join(out)

    def l_feature_split(self, page):
        """Golden Family #5: Editorial showcase split — frameless hairline insights + crisp browser-bezel visual."""
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        imgs = [im for im in (page.get('images') or []) if self.find_media(im)]
        items = page.get('items') or []
        icons_hint = page.get('icons') or []
        variant = (page.get('variant') or 'img-right').strip().lower()
        top = self.content_top(y) + 8
        avail_h = CONTENT_BOTTOM - top - 8
        if not imgs:
            return self.l_cards(page) if 3 <= len(items) <= 6 else self.l_bullets(page)
        im0 = imgs[0]
        src = self.resolve_media(page, im0)

        def _device_frame(fx, fy, fw, fh):
            bar_h = 34
            return (
                '<div class="card" style="left:%dpx;top:%dpx;width:%dpx;height:%dpx;padding:0;overflow:hidden">'
                '<div style="position:absolute;left:0;top:0;width:%dpx;height:%dpx;background:var(--zebra,#F3EFE8);'
                'border-bottom:1px solid var(--line);display:flex;align-items:center;gap:8px;padding:0 16px">'
                '<span style="width:9px;height:9px;border-radius:50%%;background:#E07A5F"></span>'
                '<span style="width:9px;height:9px;border-radius:50%%;background:#E9C46A"></span>'
                '<span style="width:9px;height:9px;border-radius:50%%;background:#2A9D8F"></span>'
                '<span style="margin-left:10px;font-family:\'DDIN\';font-size:11px;color:var(--muted);letter-spacing:.08em">%s</span>'
                '</div>'
                '<div style="position:absolute;left:12px;top:%dpx;width:%dpx;height:%dpx;display:flex;align-items:center;justify-content:center">'
                '<img src="%s" alt="%s" style="width:100%%;height:100%%;object-fit:contain"></div></div>'
                % (fx, fy, fw, fh, fw, bar_h, esc(im0.get('alt') or 'LIVE SYSTEM PREVIEW'),
                   bar_h + 10, fw - 24, fh - bar_h - 20, esc(src), esc(im0.get('alt') or page.get('title') or ''))
            )

        if variant == 'top-visual':
            ih = int(avail_h * 0.62)
            out.append(_device_frame(MARGIN, top, 1408, ih))
            cols = max(1, min(len(items), 3))
            cw = int((1408 - (cols - 1) * 32) / cols)
            by = top + ih + 26
            for i, it in enumerate(items[:3]):
                name, desc = self.split_name(it['text'])
                x = MARGIN + i * (cw + 32)
                ic = self.semantic_icon_html(name, icons_hint[i] if i < len(icons_hint) else '', size=24)
                out.append('<div style="position:absolute;left:%dpx;top:%dpx;width:%dpx;height:2px;background:var(--accent)"></div>' % (x, by, cw))
                out.append('<div style="position:absolute;left:%dpx;top:%dpx;width:%dpx;display:flex;align-items:center;gap:10px">%s'
                           '<div class="cardname" style="font-size:19px">%s</div></div>' % (x, by + 16, cw, ic, esc(name)))
                if desc:
                    out.append('<div class="carddesc" style="position:absolute;left:%dpx;top:%dpx;width:%dpx;font-size:15px;margin-top:0">%s</div>'
                               % (x, by + 52, cw, esc(desc)))
            return '\n  '.join(out)

        img_w, txt_w, gap = 856, 504, 48
        img_x = MARGIN if variant in ('img-left', 'right') else (MARGIN + txt_w + gap)
        txt_x = (MARGIN + img_w + gap) if variant in ('img-left', 'right') else MARGIN
        out.append(_device_frame(img_x, top, img_w, avail_h))
        # Frameless editorial hairline insight list (inspired by Claude Editorial Minimal)
        n = max(1, min(len(items), 5))
        step = min(172, avail_h // n)
        start_y = top + max(0, (avail_h - n * step) // 2)
        for i, it in enumerate(items[:5]):
            name, desc = self.split_name(it['text'])
            yy = start_y + i * step
            ic = self.semantic_icon_html(name, icons_hint[i] if i < len(icons_hint) else '', size=24)
            out.append('<div style="position:absolute;left:%dpx;top:%dpx;width:%dpx;height:1px;background:var(--line)"></div>'
                       % (txt_x, yy, txt_w))
            if ic:
                out.append('<div style="position:absolute;left:%dpx;top:%dpx;width:%dpx;display:flex;align-items:center;gap:14px">'
                           '<div class="icon-badge" style="width:40px;height:40px">%s</div>'
                           '<div><div style="font-family:\'DDIN\';font-size:12px;font-weight:700;color:var(--accent);letter-spacing:.1em">0%d · KEY FEATURE</div>'
                           '<div class="cardname" style="font-size:21px;margin-top:2px">%s</div></div></div>'
                           % (txt_x, yy + 20, txt_w, ic, i + 1, esc(name)))
            else:
                out.append('<div style="position:absolute;left:%dpx;top:%dpx;width:%dpx">'
                           '<div style="font-family:\'DDIN\';font-size:12px;font-weight:700;color:var(--accent);letter-spacing:.1em">0%d · KEY FEATURE</div>'
                           '<div class="cardname" style="font-size:21px;margin-top:4px">%s</div></div>'
                           % (txt_x, yy + 20, txt_w, i + 1, esc(name)))
            if desc:
                out.append('<div class="carddesc" style="position:absolute;left:%dpx;top:%dpx;width:%dpx;font-size:15.5px;margin-top:0">%s</div>'
                           % (txt_x + (54 if ic else 0), yy + 76, txt_w - (54 if ic else 0), esc(desc)))
        out.append('<div style="position:absolute;left:%dpx;top:%dpx;width:%dpx;height:1px;background:var(--line)"></div>'
                   % (txt_x, start_y + n * step, txt_w))
        return '\n  '.join(out)

    def l_hierarchy(self, page):
        """Golden Family #9: Architectural layered stack with stepped tier badges & pure white content bars."""
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        items = page.get('items') or []
        icons_hint = page.get('icons') or []
        n = max(1, min(len(items), 5))
        top_zone = self.content_top(y) + 12
        avail_h = CONTENT_BOTTOM - top_zone - 12
        gap = 20
        rh = min(118, int((avail_h - (n - 1) * gap) / n))
        total_h = n * rh + (n - 1) * gap
        start_y = top_zone + max(0, (avail_h - total_h) // 2)
        badge_w = 270
        for i, it in enumerate(items[:5]):
            name, desc = self.split_name(it['text'])
            yy = start_y + i * (rh + gap)
            tier = 'L%d' % (n - i)
            ic = self.semantic_icon_html(name, icons_hint[i] if i < len(icons_hint) else '', size=24)
            out.append('<div class="card" style="left:%dpx;top:%dpx;width:1408px;height:%dpx;padding:0;overflow:hidden">'
                       % (MARGIN, yy, rh))
            bg_col = 'var(--accent-2)' if i == 0 else 'var(--accent)'
            out.append('<div style="position:absolute;left:0;top:0;width:%dpx;height:%dpx;background:%s;'
                       'display:flex;align-items:center;gap:14px;padding:0 28px;color:#FFFFFF">'
                       '<span style="font-family:\'DDIN\';font-size:15px;font-weight:700;padding:4px 10px;'
                       'border-radius:6px;background:rgba(255,255,255,.18)">%s</span>'
                       '<span style="font-family:\'APHT Heavy\';font-size:20px">%s</span></div>'
                       % (badge_w, rh, bg_col, tier, esc(name)))
            body_txt = desc or name
            badge_el = ('<div class="icon-badge" style="width:42px;height:42px">%s</div>' % ic) if ic else ''
            out.append('<div style="position:absolute;left:%dpx;top:0;width:%dpx;height:%dpx;'
                       'display:flex;align-items:center;gap:18px;padding:0 32px">%s'
                       '<div class="rowtext" style="font-size:18px;color:var(--ink)">%s</div></div>'
                       % (badge_w, 1408 - badge_w, rh, badge_el, esc(body_txt)))
            out.append('</div>')
        return '\n  '.join(out)

    def l_statement(self, page):
        """Golden Family #10b: Magazine editorial hero-metric slide (inspired by Claude Editorial Minimal)."""
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        items = page.get('items') or []
        hero_stat = page.get('stat') or ''
        if not hero_stat and items:
            m = re.search(r'[+-]?\d+(?:\.\d+)?\s*(?:%|倍|万|亿|天|秒|小时|GW|MW|kW)?', items[0]['text'])
            if m:
                hero_stat = m.group(0).strip()
        top = self.content_top(y) + 24
        avail_h = CONTENT_BOTTOM - top - 16
        if hero_stat:
            out.append('<div style="position:absolute;left:%dpx;top:%dpx;width:510px">'
                       '<div style="font-family:\'DDIN\';font-size:13px;font-weight:700;letter-spacing:.18em;color:var(--accent-2)">KEY IMPACT / 核心量化收益</div>'
                       '<div style="font-family:\'DDIN\';font-size:112px;font-weight:700;line-height:1.05;color:var(--accent);margin-top:18px">%s</div>'
                       '<div style="width:72px;height:4px;background:var(--accent-2);border-radius:2px;margin-top:24px"></div>'
                       '<div style="font-family:\'APHT Heavy\';font-size:24px;line-height:1.45;color:var(--ink);margin-top:24px">%s</div>'
                       '<div style="font-size:16px;line-height:1.7;color:var(--muted);margin-top:14px">%s</div>'
                       '</div>' % (MARGIN, top + 24, esc(hero_stat),
                                   esc(page.get('title') or ''),
                                   esc(page.get('lead') or '基于真实运行结算与全链路实测口径综合核算')))
            out.append('<div style="position:absolute;left:648px;top:%dpx;width:1px;height:%dpx;background:var(--line)"></div>'
                       % (top, avail_h))
            right_x, right_w = 696, 808
        else:
            right_x, right_w = MARGIN, 1408
        n = max(1, min(len(items), 4))
        step = min(170, avail_h // n)
        start_y = top + max(0, (avail_h - n * step) // 2)
        for i, it in enumerate(items[:4]):
            name, desc = self.split_name(it['text'])
            yy = start_y + i * step
            out.append('<div style="position:absolute;left:%dpx;top:%dpx;width:%dpx;height:1px;background:var(--line)"></div>'
                       % (right_x, yy, right_w))
            out.append('<div style="position:absolute;left:%dpx;top:%dpx;font-family:\'DDIN\';font-size:13px;font-weight:700;color:var(--accent-2);letter-spacing:.12em">%02d · VALUE DRIVER</div>'
                       % (right_x, yy + 20, i + 1))
            out.append('<div class="cardname" style="position:absolute;left:%dpx;top:%dpx;width:%dpx;font-size:23px">%s</div>'
                       % (right_x, yy + 44, right_w, esc(name)))
            if desc:
                out.append('<div class="carddesc" style="position:absolute;left:%dpx;top:%dpx;width:%dpx;font-size:16px;margin-top:0">%s</div>'
                           % (right_x, yy + 82, right_w, esc(desc)))
        out.append('<div style="position:absolute;left:%dpx;top:%dpx;width:%dpx;height:1px;background:var(--line)"></div>'
                   % (right_x, start_y + n * step, right_w))
        return '\n  '.join(out)

    def l_steps(self, page):
        """Golden Family #6: Modern connected milestone track with solid circular badges & clean pure-white cards."""
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        items = page.get('items') or []
        icons_hint = page.get('icons') or []
        n = max(1, len(items))
        gap = 26
        cw = int((1408 - (n - 1) * gap) / n)
        size = 18.5 if cw < 320 else 20.5
        top_zone = self.content_top(y)
        avail_h = CONTENT_BOTTOM - top_zone
        ch = min(264, max(224, avail_h - 190))
        track_y = top_zone + max(56, (avail_h - ch - 96) // 2)
        for i, it in enumerate(items):
            x = MARGIN + i * (cw + gap)
            name, desc = self.split_name(it['text'])
            ic = self.semantic_icon_html(name, icons_hint[i] if i < len(icons_hint) else '', size=24)
            badge_bg = 'var(--accent-2)' if i == n - 1 else 'var(--accent)'
            if i < n - 1:
                # Connector segment strictly between circle i and circle i+1 (never crossing text!)
                out.append('<div style="position:absolute;left:%dpx;top:%dpx;width:%dpx;height:2px;background:var(--line)"></div>'
                           % (x + 56, track_y + 24, cw + gap - 64))
            out.append('<div style="position:absolute;left:%dpx;top:%dpx;width:48px;height:48px;border-radius:50%%;'
                       'background:%s;color:#FFFFFF;font-family:\'DDIN\';font-size:18px;font-weight:700;'
                       'display:flex;align-items:center;justify-content:center">%02d</div>'
                       % (x, track_y, badge_bg, i + 1))
            out.append('<div style="position:absolute;left:%dpx;top:%dpx;width:%dpx;font-family:\'DDIN\';font-size:12px;'
                       'font-weight:700;letter-spacing:.14em;color:var(--muted)">PHASE %02d</div>'
                       % (x, track_y - 24, cw, i + 1))
            out.append('<div class="card" style="left:%dpx;top:%dpx;width:%dpx;height:%dpx;padding:24px 22px">'
                       '<div class="card-accent" style="background:%s"></div>'
                       % (x, track_y + 72, cw, ch, badge_bg))
            if ic:
                out.append('<div class="icon-badge" style="width:42px;height:42px;margin-bottom:16px">%s</div>' % ic)
            out.append('<div class="cardname" style="font-size:%dpx">%s</div>' % (int(size), esc(name)))
            if desc:
                out.append('<div class="carddesc" style="font-size:16px;margin-top:12px;line-height:1.68">%s</div>' % esc(desc))
            out.append('</div>')
        return '\n  '.join(out)

    def l_compare(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        table = page.get('table')
        left_title = right_title = ''
        if table and table.get('rows'):
            rows = table['rows']
            head = rows[0] if table.get('header') else ['', '']
            left_title = head[0] if head else ''
            right_title = head[1] if len(head) > 1 else ''
            pairs = rows[1:] if table.get('header') else rows
            lefts = [r[0] for r in pairs if r]
            rights = [r[1] if len(r) > 1 else '' for r in pairs if r]
        else:
            items = [it['text'] for it in page.get('items') or []]
            half = int(math.ceil(len(items) / 2.0))
            lefts, rights = items[:half], items[half:]
        top = max(y + 30, 380)
        colw = 620
        for ci, (title_text, vals) in enumerate(((left_title or 'A', lefts),
                                                 (right_title or 'B', rights))):
            x = 96 + ci * 700
            if title_text:
                out.append('<div class="kick" style="position:absolute;left:%dpx;top:%dpx">%s</div>'
                           % (x, top, esc(title_text)))
            for i, t in enumerate(vals[:6]):
                yy = top + 44 + i * 58
                out.append('<div class="rowtext" style="position:absolute;left:%dpx;top:%dpx;'
                           'width:%dpx;font-size:18.5px">%s</div>'
                           % (x, yy, colw, esc(t)))
                out.append('<div class="rowline" style="left:%dpx;top:%dpx;width:%dpx"></div>'
                           % (x, yy + 44, colw))
        out.append('<div class="vs" style="left:759px;top:%dpx">VS</div>' % (top + 120))
        return '\n  '.join(out)

    def l_table_2up(self, page):
        """两段窄表并排：一页放下原来要拆两页的同一张表。"""
        tables = page.get('tables') or []
        if len(tables) < 2:
            return self.l_table(page)
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        y0 = max(y + 30, 360)
        gap = 16
        w = (1408 - gap) // 2
        head_h = 48
        rows_n = max(len(t.get('rows') or []) for t in tables[:2])
        cap = (tables[0].get('caption') or '')
        cap = cap[:-3] if cap.endswith('（续）') else cap
        cap_h = 26 if cap else 0
        avail = 780 - y0 - cap_h
        row_h = int(min(52, (avail - head_h) / max(1, rows_n - 1)))
        pal = self.palette
        for ti, t in enumerate(tables[:2]):
            rows = [list(r) for r in (t.get('rows') or [])]
            head = rows[0] if t.get('header') else None
            body = rows[1:] if head else rows
            widths = table_widths(head, w, 3, 190)
            x = MARGIN + ti * (w + gap)
            if head:
                out.append('<div class="tblhead" data-native="table" style="left:%dpx;top:%dpx;'
                           'width:%dpx;height:%dpx;border-radius:8px 8px 0 0"></div>'
                           % (x, y0, w, head_h))
            cx = x
            for c in range(3):
                if head and c < len(head):
                    out.append('<div class="tblcell hd" data-native="table" style="left:%dpx;top:%dpx;'
                               'width:%dpx;height:%dpx;display:flex;align-items:center;'
                               'padding:0 12px;font-size:14px">%s</div>'
                               % (cx, y0, widths[c], head_h, esc(head[c])))
                cx += widths[c]
            for r, row in enumerate(body):
                yy = y0 + head_h + 8 + r * row_h
                if r % 2 == 1:
                    out.append('<div class="tblrowbg" data-native="table" style="left:%dpx;top:%dpx;'
                               'width:%dpx;height:%dpx"></div>' % (x, yy, w, row_h - 3))
                cx = x
                for c in range(3):
                    txt = row[c] if c < len(row) else ''
                    out.append('<div class="tblcell" data-native="table" style="left:%dpx;top:%dpx;'
                               'width:%dpx;height:%dpx;display:flex;align-items:center;'
                               'padding:0 12px;font-size:14px">%s</div>'
                               % (cx, yy, widths[c], row_h - 3, esc(txt)))
                    cx += widths[c]
                out.append('<div class="rowline" data-native="table" style="left:%dpx;width:%dpx;'
                           'top:%dpx"></div>' % (x, w, yy + row_h - 4))
            self.native.append({
                'kind': 'table', 'rect': [x, y0, w, head_h + 8 + len(body) * row_h],
                'rows': ([head] if head else []) + body, 'header': bool(head),
                'col_widths': widths,
                'row_heights': ([head_h] if head else []) + [row_h] * len(body),
                'header_fill': pal['accent'], 'header_color': pal['head_text'],
                'body_color': pal['ink'], 'body_fill': pal['surface'],
                'zebra_fill': pal['zebra'], 'border_color': pal['line'],
                'font_px': 14, 'header_font_px': 14,
            })
        if cap:
            out.append('<div class="tblcap" style="top:%dpx">%s</div>'
                       % (y0 + head_h + 8 + (rows_n - 1) * row_h + 8, esc(cap)))
        return '\n  '.join(out)

    def l_table(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        table = page.get('table') or {}
        rows = table.get('rows') or []
        if not rows:
            return self.l_bullets(page)
        head = list(rows[0]) if table.get('header') else None
        body = [list(r) for r in (rows[1:] if head else rows)]
        ncols = min(table.get('ncols') or max(len(r) for r in rows), 5)
        if (table.get('ncols') or 0) > 5:
            self.warn(page, '表格 %d 列，只排前 5 列' % table['ncols'])
        for r in ([head] if head else []) + body:
            while len(r) < ncols:
                r.append('')
        top_zone = self.content_top(y) + 16
        head_h = 62
        gap = 8
        avail = CONTENT_BOTTOM - top_zone - (head_h + gap if head else 0) - 36
        row_h = int(min(74, max(52, avail / max(1, len(body)))))
        rect_h = (head_h + gap if head else 0) + len(body) * row_h
        y0 = top_zone + max(0, (CONTENT_BOTTOM - top_zone - rect_h - 30) // 3)
        widths = table_widths(head, 1408, ncols, 380)

        # 预览层照常画；build_deck 会用 data-native 把它藏掉，换成原生表格
        if head:
            out.append('<div class="tblhead" data-native="table" style="top:%dpx;height:%dpx">'
                       '</div>' % (y0, head_h))
        x = MARGIN
        for c in range(ncols):
            if head:
                out.append('<div class="tblcell hd" data-native="table" '
                           'style="left:%dpx;top:%dpx;width:%dpx;height:%dpx">%s</div>'
                           % (x, y0, widths[c], head_h, esc(head[c])))
            x += widths[c]
        for r, row in enumerate(body):
            yy = y0 + (head_h + gap if head else 0) + r * row_h
            if r % 2 == 1:
                out.append('<div class="tblrowbg" data-native="table" style="top:%dpx;height:%dpx">'
                           '</div>' % (yy, row_h - 4))
            x = MARGIN
            for c in range(ncols):
                out.append('<div class="tblcell" data-native="table" '
                           'style="left:%dpx;top:%dpx;width:%dpx;height:%dpx">%s</div>'
                           % (x, yy, widths[c], row_h - 4, esc(row[c])))
                x += widths[c]
            out.append('<div class="rowline" data-native="table" style="top:%dpx"></div>'
                       % (yy + row_h - 5))
        cap = table.get('caption') or ''
        if cap:
            out.append('<div class="tblcap" style="top:%dpx">%s</div>'
                       % (y0 + rect_h + 10, esc(cap)))

        pal = self.palette
        self.native.append({
            'kind': 'table', 'rect': [MARGIN, y0, 1408, rect_h],
            'rows': ([head] if head else []) + body, 'header': bool(head),
            'col_widths': widths,
            'row_heights': ([head_h] if head else []) + [row_h] * len(body),
            'header_fill': pal['accent'], 'header_color': pal['head_text'],
            'body_color': pal['ink'], 'body_fill': 'FFFFFF',
            'zebra_fill': pal['zebra'], 'border_color': pal['line'],
            'font_px': 16, 'header_font_px': 16,
        })
        return '\n  '.join(out)

    def chart_data(self, table):
        """表格 -> 图表数据；有一格不是数字就返回 None，不猜。"""
        if not table or not table.get('rows'):
            return None
        rows = table['rows']
        head = rows[0] if table.get('header') else None
        body = rows[1:] if head else rows
        if not (2 <= len(body) <= 8):
            return None
        cats = [str(r[0]).strip() for r in body if r and str(r[0]).strip()]
        if len(cats) != len(body):
            return None
        ncols = min(3, max(len(r) for r in rows))
        if ncols < 2:
            return None
        series, units = [], []
        for c in range(1, ncols):
            vals = []
            for r in body:
                cell = str(r[c]) if c < len(r) else ''
                m = re.match(r'^\s*[^\d+\-]{0,8}([+-]?\d[\d,]*(?:\.\d+)?)\s*(.*)$', cell)
                if not m:
                    return None
                vals.append(float(m.group(1).replace(',', '')))
                units.append(m.group(2).strip())
            name = str(head[c]) if head and c < len(head) and head[c] else '系列 %d' % c
            series.append({'name': name, 'values': vals})
        unit = units[0] if units and all(u == units[0] for u in units) else ''
        return {'categories': cats, 'series': series, 'unit': unit}

    def pick_chart_type(self, data):
        """auto：时间类目（年份/季度/月份）走折线，其余走条形；堆叠只显式指定。"""
        if self.chart_type != 'auto':
            return self.chart_type
        cats = [c.strip() for c in data['categories']]
        hits = sum(1 for c in cats if TIME_CAT.match(c))
        return 'line' if hits >= max(3, int(math.ceil(len(cats) * 0.6))) else 'bar'

    def _chart_legend(self, series, left=1000):
        out = []
        for si, s in enumerate(series):
            out.append('<span style="position:absolute;left:%dpx;top:2px;font-size:12px;'
                       'color:var(--muted)">■ %s</span>'
                       % (left + si * 160, esc(s.get('name') or '')))
        return ''.join(out)

    def _chart_bar(self, cats, series, y0, h, unit, stacked=False):
        raw = (max(sum(s['values'][i] for s in series) for i in range(len(cats)))
               if stacked else max(max(s['values']) for s in series)) or 1
        vmax = nice_max(raw * 1.02)
        label_w, track_x, track_w = 250, 380, 940
        row_h = int((h - 46) / max(1, len(cats)))
        group = max(12, row_h - 16)
        bar_h = max(8, int((group - (len(series) - 1) * 6) / len(series))) if not stacked \
            else max(12, int(group * 0.62))
        parts = ['<div data-native="chart" style="position:absolute;left:96px;top:%dpx;'
                 'width:1408px;height:%dpx">' % (y0, h)]
        for g in range(5):
            gx = track_x + int(track_w * g / 4.0)
            parts.append('<div style="position:absolute;left:%dpx;top:26px;width:1px;height:%dpx;'
                         'background:var(--line)"></div>' % (gx - 96, h - 52))
        for i, cat in enumerate(cats):
            yy = 26 + i * row_h
            parts.append('<div style="position:absolute;left:24px;top:%dpx;width:%dpx;'
                         'font-size:15px;line-height:1.4;color:var(--ink)">%s</div>'
                         % (yy + 4, label_w - 40, esc(cat)))
            if stacked:
                x = track_x
                for si, s in enumerate(series):
                    v = s['values'][i]
                    bw = max(2, int(track_w * v / float(vmax)))
                    color = 'var(--accent)' if si == 0 else 'var(--accent-2)'
                    parts.append('<div style="position:absolute;left:%dpx;top:%dpx;width:%dpx;'
                                 'height:%dpx;background:%s"></div>'
                                 % (x - 96, yy + 8, bw, bar_h, color))
                    if bw >= 34:
                        parts.append('<div style="position:absolute;left:%dpx;top:%dpx;width:%dpx;'
                                     'text-align:center;font-family:\'DDIN\';font-size:12px;'
                                     'color:#fff">%g</div>' % (x - 96, yy + 11, bw, v))
                    x += bw
                total = sum(s['values'][i] for s in series)
                parts.append('<div style="position:absolute;left:%dpx;top:%dpx;font-family:\'DDIN\';'
                             'font-size:14px;color:var(--accent)">%g%s</div>'
                             % (x - 96 + 10, yy + 8, total, (' ' + unit) if unit else ''))
            else:
                for si, s in enumerate(series):
                    v = s['values'][i]
                    bw = max(3, int(track_w * v / float(vmax)))
                    by = yy + 4 + si * (bar_h + 6)
                    parts.append('<div style="position:absolute;left:%dpx;top:%dpx;width:%dpx;'
                                 'height:%dpx;border-radius:3px;background:%s"></div>'
                                 % (track_x - 96, by, bw, bar_h,
                                    'var(--accent)' if si == 0 else 'var(--accent-2)'))
                    val = ('%g' % v) + ((' ' + unit) if unit else '')
                    parts.append('<div style="position:absolute;left:%dpx;top:%dpx;'
                                 'font-family:\'DDIN\';font-size:14px;color:var(--accent)">%s</div>'
                                 % (track_x - 96 + bw + 10, by - 1, esc(val)))
        if len(series) > 1:
            parts.append(self._chart_legend(series))
        parts.append('</div>')
        return ''.join(parts)

    def _chart_line(self, cats, series, y0, h, unit):
        n = len(cats)
        left, right, top, bottom = 96 + 74, 1408 - 40, 44, h - 46
        plot_w, plot_h = right - left, bottom - top
        vmax = nice_max((max(max(s['values']) for s in series) or 1) * 1.02)
        xs = [left + (plot_w * i / max(1, n - 1)) for i in range(n)]
        parts = ['<div data-native="chart" style="position:absolute;left:96px;top:%dpx;'
                 'width:1408px;height:%dpx">' % (y0, h)]
        for g in range(5):
            gy = bottom - plot_h * g / 4.0
            parts.append('<div style="position:absolute;left:%dpx;top:%.1fpx;width:%dpx;height:1px;'
                         'background:var(--line)"></div>' % (left - 96, gy, plot_w))
            parts.append('<div style="position:absolute;left:0;top:%.1fpx;width:%dpx;'
                         'text-align:right;font-family:\'DDIN\';font-size:11px;color:var(--muted)">%s</div>'
                         % (gy - 7, left - 106, ('%g' % (vmax * g / 4.0)).replace('.0', '')))
        for i, cat in enumerate(cats):
            if n > 8 and i % 2 == 1:
                continue
            parts.append('<div style="position:absolute;left:%.1fpx;top:%dpx;width:100px;'
                         'margin-left:-50px;text-align:center;font-size:12px;color:var(--muted)">%s</div>'
                         % (xs[i] - 96, bottom + 10, esc(cat)))
        for si, s in enumerate(series):
            color = 'var(--accent)' if si == 0 else 'var(--accent-2)'
            pts = []
            for i, v in enumerate(s['values']):
                px = xs[i] - 96
                py = bottom - plot_h * v / float(vmax)
                pts.append('%0.1f,%0.1f' % (px, py))
            parts.append('<svg width="1408" height="%d" style="position:absolute;left:0;top:0" '
                         'xmlns="http://www.w3.org/2000/svg">'
                         '<polyline points="%s" fill="none" stroke="%s" stroke-width="3" '
                         'stroke-linejoin="round" stroke-linecap="round"/></svg>'
                         % (h, ' '.join(pts), '#1E62FF' if si == 0 else '#4FA6FF'))
            for i, v in enumerate(s['values']):
                px = xs[i] - 96
                py = bottom - plot_h * v / float(vmax)
                parts.append('<div style="position:absolute;left:%.1fpx;top:%.1fpx;width:10px;'
                             'height:10px;margin-left:-5px;margin-top:-5px;border-radius:50%%;'
                             'background:%s"></div>' % (px, py, color))
                if n <= 5:
                    # 首末数据标签向绘图区内收，避免与左侧 y 轴刻度相撞。
                    if i == 0:
                        label_left, label_margin, label_align = left - 96, 0, 'left'
                    elif i == n - 1:
                        label_left, label_margin, label_align = px - 100, 0, 'right'
                    else:
                        label_left, label_margin, label_align = px, -50, 'center'
                    parts.append('<div style="position:absolute;left:%.1fpx;top:%.1fpx;width:100px;'
                                 'margin-left:%dpx;text-align:%s;font-family:\'DDIN\';'
                                 'font-size:11px;color:%s">%g%s</div>'
                                 % (label_left, py - 26, label_margin, label_align,
                                    color, v, (' ' + unit) if unit else ''))
        if len(series) > 1:
            parts.append(self._chart_legend(series))
        parts.append('</div>')
        return ''.join(parts)

    def _chart_pie(self, cats, series, y0, h, unit):
        vals = [abs(float(v)) for v in (series[0].get('values') or [])]
        total = sum(vals) or 1.0
        colors = ['#1E62FF', '#4FA6FF', '#8FD3FF', '#FFB27A', '#6A8DFF', '#B9CBE6']
        parts = ['<div data-native="chart" style="position:absolute;left:96px;top:%dpx;width:1408px;'
                 'height:%dpx">' % (y0, h)]
        acc = 0.0
        stops = []
        for i, (cat, v) in enumerate(zip(cats, vals)):
            pct = v / total * 100.0
            color = colors[i % len(colors)]
            stops.append('%s %.2f%% %.2f%%' % (color, acc, acc + pct))
            acc += pct
            yy = y0 + 24 + i * 46
            parts.append('<span style="position:absolute;left:0;top:%dpx;width:12px;height:12px;'
                         'border-radius:3px;background:%s"></span>' % (yy - y0, color))
            parts.append('<span style="position:absolute;left:24px;top:%dpx;font-size:15px;'
                         'color:var(--ink)">%s</span>' % (yy - y0 - 4, esc(cat)))
            parts.append('<span style="position:absolute;left:300px;top:%dpx;font-family:\'DDIN\';'
                         'font-size:15px;color:var(--accent)">%g%s · %.1f%%</span>'
                         % (yy - y0 - 4, v, (' ' + unit) if unit else '', pct))
        size = min(400, max(240, h - 20))
        left = 860
        top = max(20, (h - size) / 2.0)
        parts.append('<div style="position:absolute;left:%dpx;top:%.1fpx;width:%dpx;height:%dpx;'
                     'border-radius:50%%;background:conic-gradient(%s)"></div>'
                     % (left, top, size, size, ','.join(stops)))
        inner = int(size * 0.56)
        parts.append('<div style="position:absolute;left:%dpx;top:%.1fpx;width:%dpx;height:%dpx;'
                     'border-radius:50%%;background:var(--surface)"></div>'
                     % (left + (size - inner) // 2, top + (size - inner) / 2.0, inner, inner))
        parts.append('<div style="position:absolute;left:%dpx;top:%.1fpx;width:%dpx;text-align:center;'
                     'font-family:\'DDIN\';font-size:34px;color:var(--ink)">%g</div>'
                     % (left, top + size / 2.0 - 28, size, total))
        parts.append('</div>')
        return ''.join(parts)

    def l_chart(self, page):
        explicit = page.get('chart') if isinstance(page.get('chart'), dict) else None
        if explicit and explicit.get('categories') and explicit.get('series'):
            data = {
                'categories': list(explicit['categories']),
                'series': list(explicit['series']),
                'unit': explicit.get('unit') or '',
                'type': explicit.get('type') or '',
                'secondary_series': explicit.get('secondary_series') or [],
            }
        else:
            data = self.chart_data(page.get('table'))
        if not data:
            return self.l_table(page)
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        cats, series = data['categories'], data['series']
        unit = data.get('unit') or ''
        ctype = data.get('type') or self.pick_chart_type(data)
        pal = self.palette
        items = page.get('items') or []
        has_side = bool(items)
        chart_x = MARGIN if not has_side else 564
        chart_w = 1408 if not has_side else 940
        y0 = self.content_top(y) + 18
        h = int(min(540, CONTENT_BOTTOM - y0 - 14))

        if has_side:
            # Frameless editorial takeaway list on the left (like Claude Editorial Minimal!)
            n = min(len(items), 4)
            step = min(176, h // max(1, n))
            sy = y0 + max(0, (h - n * step) // 2)
            for i, it in enumerate(items[:4]):
                name, desc = self.split_name(it['text'])
                yy = sy + i * step
                out.append('<div style="position:absolute;left:%dpx;top:%dpx;width:424px;height:1px;background:var(--line)"></div>'
                           % (MARGIN, yy))
                out.append('<div style="position:absolute;left:%dpx;top:%dpx;font-family:\'DDIN\';font-size:12px;font-weight:700;color:var(--accent-2);letter-spacing:.12em">%02d · INSIGHT</div>'
                           % (MARGIN, yy + 18, i + 1))
                out.append('<div class="cardname" style="position:absolute;left:%dpx;top:%dpx;width:424px;font-size:21px">%s</div>'
                           % (MARGIN, yy + 40, esc(name)))
                if desc:
                    out.append('<div class="carddesc" style="position:absolute;left:%dpx;top:%dpx;width:424px;font-size:15px;margin-top:0">%s</div>'
                               % (MARGIN, yy + 76, esc(desc)))
            out.append('<div style="position:absolute;left:%dpx;top:%dpx;width:424px;height:1px;background:var(--line)"></div>'
                       % (MARGIN, sy + n * step))
            out.append('<div style="position:absolute;left:540px;top:%dpx;width:1px;height:%dpx;background:var(--line)"></div>'
                       % (y0, h))

        if not has_side and ctype == 'line':
            h = int(min(420, max(280, h)))
            out.append(self._chart_line(cats, series, y0, h, unit))
        elif not has_side and ctype in ('pie', 'doughnut'):
            h = int(min(440, max(280, 56 * len(cats) + 40)))
            out.append(self._chart_pie(cats, series, y0, h, unit))
        elif not has_side and ctype in ('stacked', 'bar'):
            out.append(self._chart_bar(cats, series, y0, h, unit, stacked=(ctype == 'stacked')))
        else:
            # Preview placeholder for column / stacked_column / combo / side-split charts
            out.append('<div data-native="chart" style="position:absolute;left:%dpx;top:%dpx;width:%dpx;height:%dpx;'
                       'background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:24px">'
                       '<div style="font-size:14px;color:var(--muted);margin-bottom:16px">%s</div>'
                       % (chart_x, y0, chart_w, h, esc(' · '.join(s.get('name') or '' for s in series))))
            raw_max = max(max(s['values']) for s in series) or 1
            col_w = max(36, int((chart_w - 80) / max(1, len(cats))))
            for ci, cat in enumerate(cats):
                bx = 40 + ci * col_w + int(col_w * 0.2)
                bw = max(16, int(col_w * 0.6))
                val = series[0]['values'][ci] if ci < len(series[0]['values']) else 0
                bh = max(8, int((h - 120) * val / float(raw_max)))
                out.append('<div style="position:absolute;left:%dpx;bottom:48px;width:%dpx;height:%dpx;'
                           'background:var(--accent);border-radius:4px 4px 0 0"></div>' % (bx, bw, bh))
                out.append('<div style="position:absolute;left:%dpx;bottom:16px;width:%dpx;text-align:center;'
                           'font-size:13px;color:var(--muted)">%s</div>' % (bx - 10, bw + 20, esc(cat)))
            out.append('</div>')

        if ctype in ('stacked', 'stacked_column'):
            raw = max(sum(s['values'][i] for s in series) for i in range(len(cats))) or 1
        else:
            raw = max(max(s['values']) for s in series) or 1
        axis_max = nice_max(raw * 1.05)
        native_obj = {
            'kind': 'chart', 'type': ctype, 'rect': [chart_x, y0, chart_w, h],
            'categories': cats, 'series': series,
            'colors': [pal['accent'], pal['accent2'], '#0EA5E9', '#F59E0B'],
            'bg': pal['surface'], 'ink': pal['ink'], 'muted': pal['muted'],
            'line': pal['line'], 'font_px': 13,
            'number_format': ('0.#' if any(v != int(v) for s in series for v in s['values'])
                              else ('#,##0' if max(v for s in series for v in s['values']) >= 1000 else '0')),
            'unit': unit, 'axis_max': axis_max,
        }
        if data.get('secondary_series'):
            native_obj['secondary_series'] = data['secondary_series']
        self.native.append(native_obj)
        return '\n  '.join(out)

    def chips(self, items, x, y, width):
        if not items:
            return ''
        out = ['<div class="ucrow" style="left:%dpx;top:%dpx;width:%dpx">' % (x, y, width)]
        for t in items[:4]:
            out.append('<span class="uc">%s</span>' % esc(t))
        out.append('</div>')
        return ''.join(out)

    def l_feature(self, page):
        """一功能一页：左文右图（1 图）或上文下图（2 图），底部场景标签。"""
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        imgs = [im for im in (page.get('images') or []) if self.find_media(im)]
        items = page.get('items') or []
        chips = page.get('usecases') or []
        if len(imgs) >= 2:
            title, y = self.heading(page)
            out.append(title)
            lead, y = self.lead(page, y)
            out.append(lead)
            top = max(y + 20, 336)
            out.append(self.image_html(page, imgs[0], 96, top, 660, 345, radius=14))
            out.append(self.image_html(page, imgs[1], 772, top, 660, 345, radius=14))
            out.append(self.chips(chips, 96, 764, 1340))
            return '\n  '.join(out)

        title, y = self.heading(page, width=470)
        out.append(title)
        lead, y = self.lead(page, y, width=430)
        out.append(lead)
        size = 16 if not items or max(wchars(it['text']) for it in items) <= 44 else 15
        yy = max(y + 20, 360)
        shown = 0
        for i, it in enumerate(items[:4]):
            lines = line_count(it['text'], 380, size)
            h = int(lines * size * 1.7) + 16
            if yy + h > 706:
                self.warn(page, '要点放不下，已省略 %d 条（见备注）' % (len(items) - i))
                break
            out.append('<div class="rownum" style="position:absolute;left:96px;top:%dpx">%02d</div>'
                       % (yy + 4, i + 1))
            out.append('<div class="featbul" style="left:136px;top:%dpx;width:420px;font-size:%dpx">%s</div>'
                       % (yy, size, esc(it['text'])))
            yy += h
            shown += 1
        if shown < len(items[:4]):
            self.warn(page, '本页只放得下前 %d 条要点，其余保留在备注' % shown)
        if imgs:
            out.append(self.image_html(page, imgs[0], 600, 292, 860, 450, radius=14))
        out.append(self.chips(chips, 96, 726, 470))
        return '\n  '.join(out)

    def l_image_text(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page, width=760)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        imgs = page.get('images') or []
        out.append(self.image_html(page, imgs[0], 940, 300, 564, 400))
        items = page.get('items') or []
        size = 19 if len(items) >= 4 else 21
        start = max(y + 18, 420)
        step = int(min(88, (CONTENT_BOTTOM - start) / max(1, len(items))))
        for i, it in enumerate(items[:4]):
            yy = start + i * step
            out.append('<div class="rownum" style="position:absolute;left:96px;top:%dpx">%02d</div>'
                       % (yy + 6, i + 1))
            out.append('<div class="rowtext" style="position:absolute;left:160px;top:%dpx;width:680px;'
                       'font-size:%dpx">%s</div>' % (yy, size, esc(it['text'])))
        return '\n  '.join(out)

    def l_image_full(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page, width=760)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        im = (page.get('images') or [None])[0]
        if im:
            out.append(self.image_html(page, im, 620, 64, 980, 836, radius=0))
        items = page.get('items') or []
        start = min(700, max(y + 30, 560))
        for i, it in enumerate(items[:3]):
            yy = start + i * 62
            out.append('<div class="rowtext" style="position:absolute;left:100px;top:%dpx;width:480px;'
                       'font-size:17.5px">%s</div>' % (yy, esc(it['text'])))
        cap = im.get('caption') if im else ''
        if cap:
            out.append('<div class="imgcap" style="left:640px;top:846px;width:900px">%s</div>' % esc(cap))
        return '\n  '.join(out)

    def l_images(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        imgs = page.get('images') or []
        for i, im in enumerate(imgs[:2]):
            x = 96 + i * 716
            out.append(self.image_html(page, im, x, 340, 660, 345))
        return '\n  '.join(out)

    def l_quote(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        out.append('<div class="quotemark">“</div>')
        quote = page.get('quote') or ' '.join(it['text'] for it in page.get('items') or [])
        size = 34 if wchars(quote) <= 60 else 30
        out.append('<div class="quotetext" style="top:300px;font-size:%dpx">%s</div>' % (size, esc(quote)))
        if page.get('title'):
            out.append('<div class="quoteby" style="top:640px">%s</div>' % esc(page['title']))
        return '\n  '.join(out)

    def l_closing(self, page):
        """Architectural editorial closing slide matching the active deck skin."""
        out = [self.chrome(page)]
        out.append('<div style="position:absolute;right:0;top:0;width:540px;height:900px;background:var(--accent)">'
                   '<div style="position:absolute;left:56px;top:310px;width:72px;height:4px;background:var(--accent-2);border-radius:2px"></div>'
                   '<div style="position:absolute;left:56px;top:340px;width:440px;font-family:\'DDIN\';font-size:44px;font-weight:700;color:rgba(255,255,255,.28)">THANK YOU</div>'
                   '<div style="position:absolute;left:56px;bottom:84px;width:440px;font-size:16px;color:rgba(255,255,255,.82)">%s · %s</div>'
                   '</div>' % (esc(self.brand), esc(self.year)))
        out.append('<div style="position:absolute;left:96px;top:256px;font-family:\'DDIN\';font-size:13px;font-weight:700;letter-spacing:.2em;color:var(--accent-2)">CLOSING / 感谢聆听</div>')
        out.append('<div class="p-title" style="left:96px;top:298px;font-size:56px;width:880px">%s</div>'
                   % esc(page['title']))
        out.append('<div class="rule" style="left:96px;top:410px;width:96px;background:var(--accent)"></div>')
        items = page.get('items') or []
        for i, it in enumerate(items[:4]):
            yy = 468 + i * 74
            out.append('<div class="rownum" style="position:absolute;left:96px;top:%dpx">%02d</div>'
                       % (yy + 4, i + 1))
            out.append('<div class="rowtext" style="position:absolute;left:148px;top:%dpx;width:780px;'
                       'font-size:19px">%s</div>' % (yy, esc(it['text'])))
        return '\n  '.join(out)

    # ---------- composed variants ----------
    def l_cover_hero(self, page):
        return self.l_cover(page)

    def l_navigation_agenda(self, page):
        return self.l_agenda(page)

    def l_navigation_section(self, page):
        if not page.get('hero_element'):
            return self.l_section(page)
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page, width=700)
        out.append(title)
        lead, y = self.lead(page, y, width=680)
        out.append(lead)
        out.append(self.element_html(page, 820, 230, 680, 500))
        out.append(self.chips(page.get('usecases') or [], 96, 740, 680))
        return '\n  '.join(out)

    def l_cards_grid(self, page):
        return self.l_cards(page)

    def l_process_horizontal(self, page):
        return self.l_steps(page)

    def l_data_chart(self, page):
        return self.l_chart(page)

    def l_closing_cta(self, page):
        return self.l_closing(page)

    def l_statement_big_number(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        text = ' '.join([page.get('title') or '', page.get('lead') or ''] +
                        [it['text'] for it in page.get('items') or []])
        m = re.search(r'\d+(?:\.\d+)?\s*[%万亿]?', text)
        num = m.group(0).strip() if m and page.get('variant') != 'quote' else ''
        title, y = self.heading(page, width=860, top=286)
        out.append(title)
        out.append('<div class="rule" style="top:%dpx;width:120px"></div>' % (y + 4))
        lead, y = self.lead(page, y + 30, width=780)
        out.append(lead)
        items = page.get('items') or []
        for i, it in enumerate(items[:2]):
            yy = y + 52 + i * 54
            out.append('<div class="rowtext" style="position:absolute;left:100px;top:%dpx;width:760px;'
                       'font-size:18px">%s</div>' % (yy, esc(it['text'])))
        if page.get('hero_element'):
            out.append(self.element_html(page, 980, 250, 520, 480))
        elif num:
            out.append('<div class="bigclose" style="right:70px;top:300px;font-size:230px;'
                       'color:rgba(30,98,255,.10)">%s</div>' % esc(num))
        return '\n  '.join(out)

    def l_feature_split_legacy(self, page):
        if page.get('variant') == 'right':
            return self.l_feature_right(page)
        return self.l_feature(page)

    def l_feature_top(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        imgs = [im for im in (page.get('images') or []) if self.find_media(im)]
        if len(imgs) < 2:
            return self.l_feature(page)
        top = max(y + 20, 336)
        out.append(self.image_html(page, imgs[0], 96, top, 660, 345, radius=14))
        out.append(self.image_html(page, imgs[1], 772, top, 660, 345, radius=14))
        out.append(self.chips(page.get('usecases') or [], 96, 764, 1340))
        return '\n  '.join(out)

    def l_feature_right(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page, x=700))
        title, y = self.heading(page, width=760, x=700)
        out.append(title)
        lead, y = self.lead(page, y, width=760, x=700)
        out.append(lead)
        imgs = [im for im in (page.get('images') or []) if self.find_media(im)]
        if imgs:
            out.append(self.image_html(page, imgs[0], 96, 292, 560, 450, radius=14))
        items = page.get('items') or []
        size = 16 if not items or max(wchars(it['text']) for it in items) <= 44 else 15
        yy = max(y + 20, 360)
        for i, it in enumerate(items[:4]):
            lines = line_count(it['text'], 700, size)
            h = int(lines * size * 1.7) + 16
            if yy + h > 706:
                self.warn(page, '要点放不下，已省略 %d 条（见备注）' % (len(items) - i))
                break
            out.append('<div class="rownum" style="position:absolute;left:700px;top:%dpx">%02d</div>'
                       % (yy + 4, i + 1))
            out.append('<div class="featbul" style="left:740px;top:%dpx;width:740px;font-size:%dpx">%s</div>'
                       % (yy, size, esc(it['text'])))
            yy += h
        out.append(self.chips(page.get('usecases') or [], 700, 726, 760))
        return '\n  '.join(out)

    def l_feature_full(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page, width=470)
        out.append(title)
        lead, y = self.lead(page, y, width=450)
        out.append(lead)
        imgs = [im for im in (page.get('images') or []) if self.find_media(im)]
        if imgs:
            out.append(self.image_html(page, imgs[0], 620, 292, 884, 450, radius=14))
        items = page.get('items') or []
        yy = max(y + 20, 380)
        for i, it in enumerate(items[:3]):
            out.append('<div class="rownum" style="position:absolute;left:96px;top:%dpx">%02d</div>'
                       % (yy + 4, i + 1))
            out.append('<div class="featbul" style="left:136px;top:%dpx;width:430px;font-size:16px">%s</div>'
                       % (yy, esc(it['text'])))
            yy += 88
        out.append(self.chips(page.get('usecases') or [], 96, 744, 430))
        return '\n  '.join(out)

    def l_evidence_annotated(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page, width=900)
        out.append(title)
        lead, y = self.lead(page, y, width=900)
        out.append(lead)
        imgs = [im for im in (page.get('images') or []) if self.find_media(im)]
        if not imgs:
            return self.l_feature(page)
        out.append(self.image_html(page, imgs[0], 96, 330, 900, 450, radius=14))
        items = page.get('items') or []
        for i, it in enumerate(items[:4]):
            yy = 340 + i * 100
            out.append('<div class="ev-num" style="left:1040px;top:%dpx">%02d</div>' % (yy, i + 1))
            out.append('<div class="featbul" style="left:1088px;top:%dpx;width:420px;font-size:16px">%s</div>'
                       % (yy + 2, esc(it['text'])))
        out.append(self.chips(page.get('usecases') or [], 96, 792, 900))
        return '\n  '.join(out)

    def l_evidence_grid(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        imgs = [im for im in (page.get('images') or []) if self.find_media(im)]
        if len(imgs) < 2:
            return self.l_feature(page)
        if len(imgs) >= 4:
            cells = [(96, 330), (812, 330), (96, 560), (812, 560)]
            for (x, yy), im in zip(cells, imgs[:4]):
                out.append(self.image_html(page, im, x, yy, 696, 210, radius=12))
        else:
            out.append(self.image_html(page, imgs[0], 96, 330, 696, 330, radius=14))
            out.append(self.image_html(page, imgs[1], 812, 330, 696, 330, radius=14))
        out.append(self.chips(page.get('usecases') or [], 96, 792, 1340))
        return '\n  '.join(out)

    def l_evidence_before_after(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        imgs = [im for im in (page.get('images') or []) if self.find_media(im)]
        if len(imgs) < 2:
            return self.l_feature(page)
        out.append(self.image_html(page, imgs[0], 96, 330, 696, 330, radius=14))
        out.append(self.image_html(page, imgs[1], 812, 330, 696, 330, radius=14))
        out.append('<div class="sub" style="position:absolute;left:96px;top:300px;color:var(--accent)">BEFORE</div>')
        out.append('<div class="sub" style="position:absolute;left:812px;top:300px;color:var(--accent)">AFTER</div>')
        out.append(self.chips(page.get('usecases') or [], 96, 792, 1340))
        return '\n  '.join(out)

    def l_process_evidence(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        imgs = [im for im in (page.get('images') or []) if self.find_media(im)]
        top = max(y + 16, 292)
        if len(imgs) >= 2:
            out.append(self.image_html(page, imgs[0], 96, top, 660, 280, radius=14))
            out.append(self.image_html(page, imgs[1], 772, top, 660, 280, radius=14))
        items = page.get('items') or []
        if not items:
            return '\n  '.join(out)
        base = 650
        n = min(4, len(items))
        gap = 24
        cw = int((1408 - (n - 1) * gap) / n)
        for i, it in enumerate(items[:n]):
            x = 96 + i * (cw + gap)
            out.append('<div class="stepnum" style="position:absolute;left:%dpx;top:%dpx">%02d</div>'
                       % (x, base - 56, i + 1))
            out.append('<div class="card" style="left:%dpx;top:%dpx;width:%dpx;height:132px;'
                       'display:flex;align-items:center;padding:0 22px">'
                       '<div class="rowtext" style="font-size:16px">%s</div></div>'
                       % (x, base + 10, cw, esc(it['text'])))
        return '\n  '.join(out)

    def l_process_vertical(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        items = page.get('items') or []
        start = max(y + 24, 360)
        bottom = 760
        n = max(1, min(5, len(items)))
        step = int(min(100, (bottom - start) / n))
        out.append('<div style="position:absolute;left:178px;top:%dpx;width:2px;height:%dpx;background:var(--line)"></div>'
                   % (start, max(1, step * n)))
        for i, it in enumerate(items[:5]):
            yy = start + i * step
            out.append('<div class="ev-num" style="left:160px;top:%dpx">%02d</div>' % (yy, i + 1))
            out.append('<div class="rowtext" style="position:absolute;left:230px;top:%dpx;width:1170px;font-size:19px">%s</div>'
                       % (yy - 2, esc(it['text'])))
        return '\n  '.join(out)

    def l_data_kpi(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        items = page.get('items') or []
        n = max(1, min(4, len(items)))
        cw = int((1408 - (n - 1) * 26) / n)
        for i, it in enumerate(items[:4]):
            x = 96 + i * (cw + 26)
            txt = it['text']
            m = re.search(r'\d+(?:\.\d+)?\s*[%万亿]?', txt)
            num = m.group(0) if m else '%02d' % (i + 1)
            label = txt.replace(num, '').strip(' ，,、:：') or txt
            out.append('<div class="kpi-card" style="left:%dpx;top:360px;width:%dpx;height:250px">'
                       '<div class="kpi-num">%s</div><div class="kpi-label">%s</div></div>'
                       % (x, cw, esc(num), esc(label)))
        out.append(self.chips(page.get('usecases') or [], 96, 700, 1340))
        return '\n  '.join(out)

    def l_data_screenshot(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page, width=900)
        out.append(title)
        lead, y = self.lead(page, y, width=900)
        out.append(lead)
        imgs = [im for im in (page.get('images') or []) if self.find_media(im)]
        if not imgs:
            return self.l_chart(page) if page.get('table') else self.l_feature(page)
        out.append(self.image_html(page, imgs[0], 96, 320, 900, 420, radius=14))
        items = page.get('items') or []
        for i, it in enumerate(items[:2]):
            yy = 340 + i * 150
            txt = it['text']
            m = re.search(r'\d+(?:\.\d+)?\s*[%万亿]?', txt)
            num = m.group(0) if m else '—'
            label = txt.replace(num, '').strip(' ，,、:：') or txt
            out.append('<div class="kpi-card" style="left:1040px;top:%dpx;width:440px;height:130px">'
                       '<div class="kpi-num" style="font-size:42px">%s</div>'
                       '<div class="kpi-label">%s</div></div>'
                       % (yy, esc(num), esc(label)))
        out.append(self.chips(page.get('usecases') or [], 96, 792, 900))
        return '\n  '.join(out)

    def l_data_funnel(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        if page.get('hero_element'):
            out.append(self.element_html(page, 96, 320, 700, 420))
            items = page.get('items') or []
            for i, it in enumerate(items[:4]):
                yy = 340 + i * 100
                out.append('<div class="ev-num" style="left:860px;top:%dpx">%02d</div>' % (yy, i + 1))
                out.append('<div class="featbul" style="left:908px;top:%dpx;width:560px;font-size:16px">%s</div>'
                           % (yy + 2, esc(it['text'])))
            return '\n  '.join(out)
        items = page.get('items') or []
        for i, it in enumerate(items[:5]):
            w = 1200 - i * 180
            x = 800 - w // 2
            yy = 350 + i * 80
            txt = it['text']
            m = re.search(r'\d+(?:\.\d+)?\s*[%万亿]?', txt)
            val = ('<span style="font-family:\'DDIN\';font-size:24px">%s</span>' % esc(m.group(0))) if m else ''
            out.append('<div class="funnel-row" style="left:%dpx;top:%dpx;width:%dpx">'
                       '<span>%s</span>%s</div>' % (x, yy, w, esc(txt), val))
        return '\n  '.join(out)

    def l_hierarchy_layered(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        if page.get('hero_element'):
            top = max(y + 18, 310)
            out.append(self.element_html(page, 96, top, 1408, max(220, 760 - top)))
            out.append(self.chips(page.get('usecases') or [], 96, 760, 1408))
            return '\n  '.join(out)
        items = page.get('items') or []
        for i, it in enumerate(items[:5]):
            w = 1200 - i * 120
            x = 800 - w // 2
            yy = 340 + i * 82
            out.append('<div class="card" style="left:%dpx;top:%dpx;width:%dpx;height:62px;'
                       'display:flex;align-items:center;justify-content:center;font-family:\'APHT Heavy\';'
                       'font-size:20px;color:var(--ink)">%s</div>'
                       % (x, yy, w, esc(it['text'])))
        return '\n  '.join(out)

    def l_hierarchy_hub(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        out.append('<div class="hub-ring" style="left:500px;top:280px;width:600px;height:600px"></div>')
        out.append('<div class="hub-center" style="left:705px;top:485px">%s</div>'
                   % esc((page.get('title') or '平台')[:10]))
        items = page.get('items') or []
        pos = [(250, 360), (1030, 360), (1180, 520), (1030, 680), (250, 680), (100, 520)]
        for (x, yy), it in zip(pos, items[:6]):
            out.append('<div class="hub-node" style="left:%dpx;top:%dpx;width:270px;height:88px">%s</div>'
                       % (x, yy, esc(it['text'])))
        return '\n  '.join(out)

    def l_timeline_horizontal(self, page):
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page)
        out.append(title)
        lead, y = self.lead(page, y)
        out.append(lead)
        items = page.get('items') or []
        n = max(1, min(6, len(items)))
        step = 1340 // max(1, n - 1) if n > 1 else 0
        out.append('<div style="position:absolute;left:120px;top:500px;width:1340px;height:2px;background:var(--line)"></div>')
        for i, it in enumerate(items[:6]):
            x = 120 + i * step
            out.append('<div style="position:absolute;left:%dpx;top:492px;width:18px;height:18px;'
                       'border-radius:50%%;background:var(--accent)"></div>' % (x - 9))
            out.append('<div class="rowtext" style="position:absolute;left:%dpx;top:540px;width:190px;'
                       'font-size:17px;line-height:1.5">%s</div>' % (x - 40, esc(it['text'])))
        return '\n  '.join(out)

    def l_comparison_split(self, page):
        if page.get('table') or page.get('tables'):
            return self.l_compare(page)
        imgs = [im for im in (page.get('images') or []) if self.find_media(im)]
        items = page.get('items') or []
        if not imgs:
            return self.l_compare(page)
        out = [self.chrome(page)]
        out.append(self.kicker(page))
        title, y = self.heading(page, width=760)
        out.append(title)
        lead, y = self.lead(page, y, width=760)
        out.append(lead)
        out.append(self.image_html(page, imgs[0], 930, 300, 574, 420, radius=14))
        for i, it in enumerate(items[:6]):
            x = 96 if i % 2 == 0 else 540
            yy = 360 + (i // 2) * 120
            out.append('<div class="rownum" style="position:absolute;left:%dpx;top:%dpx">%02d</div>'
                       % (x, yy + 4, i + 1))
            out.append('<div class="rowtext" style="position:absolute;left:%dpx;top:%dpx;width:380px;font-size:17px">%s</div>'
                       % (x + 40, yy, esc(it['text'])))
        return '\n  '.join(out)

    def l_comparison_table(self, page):
        if len(page.get('tables') or []) >= 2:
            return self.l_table_2up(page)
        if page.get('table'):
            return self.l_table(page)
        return self.l_compare(page)

    # ---------- dispatch ----------
    def resolve(self, page):
        """版式降级链：缺素材或装不下就退到更稳的版式。"""
        layout = page.get('layout') or 'bullets'
        if layout in ('gb-system-architecture', 'gb-capability-matrix', 'gb-product-showcase'):
            return layout, []
        items = page.get('items') or []
        imgs = [im for im in (page.get('images') or []) if self.find_media(im)]
        table = page.get('table')
        reasons = []

        def down(why):
            reasons.append(why)

        cap = str((table or {}).get('caption') or '')
        splitting = cap.endswith('（续）') or cap.replace('（续）', '').strip() in self.split_captions
        if layout == 'table' and table and page.get('chart_candidate') \
                and self.charts == 'auto' and not splitting and self.chart_data(table):
            layout = 'chart'
            self.upgrades.append({'no': page['no'], 'title': page.get('title'),
                                  'what': '表格数值完整，升级为原生图表'})

        for _ in range(4):
            if layout in ('image-text', 'image-full', 'images', 'feature-split') and not imgs:
                down('%s 需要图片，plan 里没有，改卡片/要点页' % layout)
                layout = 'cards' if (2 <= len(items) <= 8) else 'bullets'
            elif layout == 'table-2up':
                if len(page.get('tables') or []) < 2:
                    down('双表页只有一张表，改单表页')
                    layout = 'table'
            elif layout == 'table' and not table:
                down('表格页没有表格数据，改要点页')
                layout = 'bullets'
            elif layout == 'cards':
                max_cards = 8 if (page.get('variant') or '').strip().lower() in ('2x4', '4x2') else 6
                if not (3 <= len(items) <= max_cards):
                    down('卡片页需要 3–%d 条，实际 %d 条' % (max_cards, len(items)))
                    layout = 'bullets'
                elif any(wchars(it['text']) > 64 for it in items):
                    down('卡片文字超过 64 字宽，卡片放不下')
                    layout = 'bullets'
            elif layout == 'steps':
                if not (3 <= len(items) <= 6):
                    down('步骤页需要 3–6 条，实际 %d 条' % len(items))
                    layout = 'cards'
            elif layout == 'hierarchy':
                if not (2 <= len(items) <= 5):
                    down('分层架构页需要 2–5 层，实际 %d 条' % len(items))
                    layout = 'cards'
            elif layout == 'compare':
                if not table and len(items) < 4:
                    down('对比页需要两列内容，实际不足')
                    layout = 'bullets'
            elif layout == 'chart':
                explicit_chart = isinstance(page.get('chart'), dict) and page['chart'].get('categories') and page['chart'].get('series')
                if not explicit_chart and not table:
                    down('图表页没有数据，改要点页')
                    layout = 'bullets'
                elif not explicit_chart and not self.chart_data(table):
                    down('表格里有非数字单元格，图表化会失真，改回表格')
                    layout = 'table'
            elif layout == 'closing' and 1 <= len(items) < 3:
                down('收尾页要点不足 3 条')
                layout = 'bullets'
            else:
                break
        return layout, reasons

    def prepare(self, page):
        """同页重复条目只留第一条；与导语重复的条目也不重复上屏。"""
        p = dict(page)
        lead_key = norm(page.get('lead'))
        seen, kept, dup = set(), [], []
        for it in page.get('items') or []:
            k = norm(it.get('text'))
            if not k:
                continue
            if k == lead_key or k in seen:
                dup.append(it['text'])
                continue
            seen.add(k)
            kept.append(it)
        if not kept and (page.get('items') or []):
            # 全被去重时不能让页面空着：保留第一条，改由它承担导语
            kept = [page['items'][0]]
            dup = dup[1:]
            p['lead'] = ''
            self.warn(page, '导语与要点重复，已保留一条要点、去掉导语')
        if dup:
            self.warn(page, '同页重复或与导语重复 %d 条，已合并' % len(dup))
            raw_notes = page.get('notes')
            notes = (
                dict(raw_notes) if isinstance(raw_notes, dict)
                else ({'script': raw_notes.strip()} if isinstance(raw_notes, str) and raw_notes.strip() else {})
            )
            notes['dropped'] = list(notes.get('dropped') or []) + dup
            p['notes'] = notes
        p['items'] = kept
        return p

    def template_slide_for(self, page):
        slides = (self.template_profile or {}).get('slides') or []
        if not slides:
            return None
        plan_no = page.get('_plan_no') or page.get('no')
        mapped = next((row for row in self.template_page_map.get('pages') or []
                       if row.get('page_no') == plan_no), None)
        wanted = mapped.get('template_slide') if mapped else page.get('template_slide')
        if wanted:
            match = next((slide for slide in slides if slide.get('no') == int(wanted)), None)
            if match:
                if page.get('template_modules'):
                    try:
                        match, audit = adapt_modules(page, match, self.template_px_per_pt)
                    except ModuleFitError as exc:
                        raise SystemExit('第 %s 页模块适配失败：%s' % (plan_no, exc))
                    if not mapped or mapped.get('module_adaptation') != audit:
                        raise SystemExit('第 %s 页模块适配与映射记录不一致；重新运行 map_template_pages.py' % plan_no)
                return match
        layout = page.get('layout') or ''
        if layout in ('cover', 'closing'):
            return slides[0] if layout == 'cover' else slides[-1]
        if layout in ('table', 'chart'):
            match = next((slide for slide in slides if slide.get('has_table') or slide.get('has_chart')), None)
            if match:
                return match
        match = next((slide for slide in slides if slide.get('text_shapes', 0) >= 2 and slide.get('decor')), None)
        return match or slides[min(1, len(slides) - 1)]

    def template_decor(self, page):
        if not self.template_profile or not self.template_assets_dir:
            return ''
        slide = self.template_slide_for(page)
        if not slide:
            return ''
        parts = []
        replacements = [im for im in (page.get('images') or []) if self.find_media(im)]
        picture_index = 0
        for item in slide.get('decor') or []:
            x, y, w, h = item.get('rect') or [0, 0, 0, 0]
            transform = 'rotate(%.1fdeg)' % item.get('rotation', 0)
            if item.get('kind') == 'picture':
                src = ''
                if picture_index < len(replacements):
                    src = self.resolve_media(page, replacements[picture_index])
                picture_index += 1
                if not src and item.get('path'):
                    asset = self.template_assets_dir / item['path']
                    if asset.exists():
                        src = asset_rel(asset, self.out)
                if not src:
                    continue
                parts.append('<img class="tpl-pic" data-template-decor="picture" src="%s" alt="" '
                             'style="left:%spx;top:%spx;width:%spx;height:%spx;transform:%s">'
                             % (esc(src), x, y, w, h, transform))
            elif item.get('kind') == 'shape':
                geom = item.get('geometry') or 'rect'
                if geom == 'ellipse':
                    radius = '50%'
                elif geom == 'roundRect':
                    adj = item.get('adj')
                    radius = '%spx' % round(min(w, h) * float(adj), 1) if adj is not None else '16px'
                else:
                    radius = '0'
                fill = fill_color_css(item.get('fill_detail'), item.get('fill') or 'transparent')
                gradient = item.get('gradient') or (item.get('fill_detail') or {}).get('gradient')
                if gradient:
                    painted = gradient_css(gradient)
                    if painted:
                        fill = painted
                fill_image = item.get('fill_image')
                if fill_image and self.template_assets_dir:
                    asset = self.template_assets_dir / fill_image
                    if asset.exists():
                        rel = asset_rel(asset, self.out)
                        fill = 'url(%s) center/cover no-repeat' % esc(rel)
                line = item.get('line') or 'transparent'
                thickness = 1 if line != 'transparent' else 0
                clip = custom_path_css(item.get('path'))
                attrs = ['data-template-decor="shape"',
                         'data-template-geometry="%s"' % esc(geom)]
                if item.get('adj') is not None:
                    attrs.append('data-template-adj="%s"' % item['adj'])
                if clip:
                    attrs.append('data-template-custom-path="1"')
                style = ('left:%spx;top:%spx;width:%spx;height:%spx;background:%s;'
                         'border:%spx solid %s;border-radius:%s;transform:%s'
                         % (x, y, w, h, fill, thickness, line, radius, transform))
                if clip:
                    style += ';clip-path:%s' % clip
                parts.append('<div class="tpl-shape" %s style="%s"></div>'
                             % (' '.join(attrs), style))
        audit = slide.get('module_adaptation')
        marker = ' data-template-adaptation="%s"' % audit['sha256'] if audit else ''
        return '<div class="template-decor" data-template-slide="%s"%s>%s%s</div>' % (
            slide.get('no'), marker, self.template_background_html(slide), ''.join(parts))

    def template_background_html(self, slide):
        """页面背景层：模板的底色/渐变/背景图。

        背景画在 content 之下、decor 之前；标 data-bg，构建时按「唯一允许的底图」
        处理，内容模块仍然全部是原生对象。
        """
        background = slide.get('background') or {}
        if background.get('kind') == 'picture' and background.get('path') and self.template_assets_dir:
            asset = self.template_assets_dir / background['path']
            if asset.exists():
                src = asset_rel(asset, self.out)
                return ('<img class="tpl-bg" data-bg src="%s" alt="" '
                        'style="position:absolute;left:0;top:0;width:1600px;height:900px;'
                        'object-fit:cover;z-index:0">' % esc(src))
        if background.get('kind') == 'gradient':
            painted = gradient_css(background.get('gradient') or {})
            if painted:
                return ('<div class="tpl-bg" data-bg style="position:absolute;left:0;top:0;'
                        'width:1600px;height:900px;background:%s;z-index:0"></div>' % painted)
        if background.get('kind') == 'solid':
            color = color_css(modified_color(background.get('color'), background), background)
            return ('<div class="tpl-bg" data-bg style="position:absolute;left:0;top:0;'
                    'width:1600px;height:900px;background:%s;z-index:0"></div>' % color)
        return ''

    def template_text_values(self, page, layout):
        items = page.get('items') or []
        values = []
        if page.get('title'):
            values.append(('title', page['title']))
        if page.get('lead'):
            values.append(('lead', page['lead']))
        if layout == 'cards':
            for item in items:
                if isinstance(item, dict):
                    name = item.get('name') or item.get('title') or ''
                    desc = item.get('desc') or item.get('text') or ''
                    if name:
                        values.append(('body', name))
                    if desc and desc != name:
                        values.append(('body', desc))
                else:
                    values.append(('body', str(item)))
        else:
            for item in items:
                if isinstance(item, dict):
                    values.append(('body', item.get('text') or item.get('name') or item.get('title') or ''))
                else:
                    values.append(('body', str(item)))
        for stat in page.get('stats') or []:
            if isinstance(stat, (list, tuple)) and len(stat) >= 2:
                values.append(('body', '%s %s' % (stat[0], stat[1])))
        return [(role, str(value)) for role, value in values if str(value).strip()]

    def template_content_buckets(self, page, layout):
        """把页面内容按语义分桶，供槽位按语义取用。"""
        values = self.template_text_values(page, layout)
        buckets = {'title': [], 'kicker': [], 'lead': [], 'body': []}
        for role, value in values:
            if role == 'title':
                buckets['title'].append(value)
            elif role == 'lead':
                buckets['lead'].append(value)
            else:
                buckets['body'].append(value)
        if page.get('kicker'):
            buckets['kicker'].append(page['kicker'])
        return buckets

    def template_text_html(self, page, slide, layout=None):
        layout = layout or page.get('layout') or ''
        slots = list(slide.get('text_slots') or [])
        values = self.template_text_values(page, layout)
        buckets = self.template_content_buckets(page, layout)
        keep_furniture = {'decorative', 'logo', 'footer'}
        structural = {'title', 'kicker', 'lead'}
        has_semantics = any(slot.get('semantic') for slot in slots)
        if has_semantics:
            # 中文真标题优先；装饰巨字、logo、页脚保留模板原文。
            slots.sort(key=lambda slot: (slot.get('rect', [0, 0])[1], slot.get('rect', [0, 0])[0]))
        else:
            # 旧 profile 没有 semantic 时保留 Qoder 原有 role + 位置映射，避免升级后回归。
            slots.sort(key=lambda slot: ({'title': 0, 'lead': 1, 'body': 2}.get(slot.get('role'), 3),
                                         slot.get('rect', [0, 0])[1], slot.get('rect', [0, 0])[0]))
        parts = []
        for index, slot in enumerate(slots):
            semantic = slot.get('semantic') or ''
            if 'bound_text' in slot:
                role, value = slot.get('role') or 'body', slot['bound_text']
            elif semantic in keep_furniture:
                role, value = 'body', slot.get('text') or ''
            elif has_semantics and semantic in structural:
                role, value = semantic, (buckets[semantic].pop(0) if buckets[semantic] else '')
            elif has_semantics and semantic:
                role, value = 'body', (buckets['body'].pop(0) if buckets['body'] else '')
            elif index < len(values):
                role, value = values[index]
            else:
                # 保留空槽位，严格模板门禁需要完整骨架；旧 profile 也不能缺槽。
                role, value = slot.get('role') or 'body', ''
            x, y, w, h = slot.get('rect') or [0, 0, 0, 0]
            size = slot.get('font_size_pt')
            px = round(float(size) * self.template_px_per_pt, 1) if size else (44 if role == 'title' else 20)
            if w > 0 and h > 0:
                estimated_lines = max(1, math.ceil(wchars(value) * px / max(1, w)))
                available_lines = max(1, int(h / max(1, px * 1.2)))
                if estimated_lines > available_lines and 'bound_text' not in slot:
                    px = round(max(12, px * available_lines / estimated_lines * 0.92), 1)
            color = slot.get('color') or 'var(--ink)'
            weight = 700 if slot.get('bold') or role == 'title' else 400
            align = slot.get('align') or 'left'
            font_css = ('font-family:%s;' % esc(json.dumps(slot['font'], ensure_ascii=False))) \
                if slot.get('font') else ''
            furniture = ' data-template-furniture="1"' if semantic in keep_furniture else ''
            parts.append('<div class="tpl-text" data-template-slot="%s"%s '
                         'style="left:%spx;top:%spx;width:%spx;height:%spx;font-size:%spx;'
                         'color:%s;font-weight:%d;text-align:%s;%sline-height:1.2;overflow:hidden">%s</div>'
                         % (esc(slot.get('slot_id') or index), furniture, x, y, w, h, px, color,
                            weight, align, font_css, esc(value).replace('\n', '<br>')))
        return ''.join(parts)

    def template_table_html(self, page, slot):
        table = page.get('table') or {}
        rows = table.get('rows') or []
        if not rows:
            return ''
        x, y, w, h = slot.get('rect') or [0, 0, 0, 0]
        head = list(rows[0]) if table.get('header') else None
        body = [list(row) for row in (rows[1:] if head else rows)]
        ncols = min(5, max(len(row) for row in rows))
        for row in ([head] if head else []) + body:
            while len(row) < ncols:
                row.append('')
        header_h = int(h * 0.16) if head else 0
        row_h = (h - header_h) / max(1, len(body))
        widths = table_widths(head, w, ncols, w * 0.28)
        pal = self.palette
        parts = []
        if head:
            parts.append('<div class="tblhead" data-native="table" style="left:%spx;top:%spx;width:%spx;height:%spx"></div>'
                         % (x, y, w, header_h))
        xx = x
        for col in range(ncols):
            if head:
                parts.append('<div class="tblcell hd" data-native="table" style="left:%spx;top:%spx;width:%spx;height:%spx">%s</div>'
                             % (xx, y, widths[col], header_h, esc(head[col])))
            xx += widths[col]
        for r, row in enumerate(body):
            yy = y + header_h + r * row_h
            if r % 2 == 1:
                parts.append('<div class="tblrowbg" data-native="table" style="left:%spx;top:%spx;width:%spx;height:%spx"></div>'
                             % (x, yy, w, row_h))
            xx = x
            for col in range(ncols):
                parts.append('<div class="tblcell" data-native="table" style="left:%spx;top:%spx;width:%spx;height:%spx">%s</div>'
                             % (xx, yy, widths[col], row_h, esc(row[col])))
                xx += widths[col]
        self.native.append({
            'kind': 'table', 'rect': [x, y, w, h], 'rows': ([head] if head else []) + body,
            'header': bool(head), 'col_widths': widths,
            'row_heights': ([header_h] if head else []) + [row_h] * len(body),
            'header_fill': pal['accent'], 'header_color': pal['head_text'],
            'body_color': pal['ink'], 'body_fill': pal['surface'],
            'zebra_fill': pal['zebra'], 'border_color': pal['line'],
            'font_px': 16, 'header_font_px': 16,
        })
        return ''.join(parts)

    def template_chart_html(self, page, slot):
        data = self.chart_data(page.get('table'))
        if not data:
            return self.template_table_html(page, slot)
        x, y, w, h = slot.get('rect') or [0, 0, 0, 0]
        cats, series = data['categories'], data['series']
        ctype = self.pick_chart_type(data)
        pal = self.palette
        parts = ['<div data-native="chart" style="position:absolute;left:%spx;top:%spx;width:%spx;height:%spx">'
                 % (x, y, w, h)]
        if ctype == 'pie' and len(series) == 1 and len(cats) <= 5:
            total = sum(series[0]['values']) or 1
            start = 0
            for index, value in enumerate(series[0]['values']):
                end = start + value / total * 360
                parts.append('<div style="position:absolute;inset:0;border-radius:50%%;background:conic-gradient(%s %sdeg,%s %sdeg,transparent %sdeg)"></div>'
                             % (pal['accent'] if index % 2 == 0 else pal['accent2'], start,
                                pal['accent'] if index % 2 == 0 else pal['accent2'], end, end))
                start = end
        else:
            max_value = max(max(item['values']) for item in series) or 1
            group_w = w / max(1, len(cats))
            bar_w = group_w * 0.55 / max(1, len(series))
            for ci, cat in enumerate(cats):
                for si, item in enumerate(series):
                    value = item['values'][ci]
                    bh = h * 0.72 * value / max_value
                    parts.append('<div style="position:absolute;left:%spx;bottom:%spx;width:%spx;height:%spx;background:%s"></div>'
                                 % (x + ci * group_w + group_w * 0.18 + si * bar_w,
                                    y + h * 0.84 - bh, bar_w, bh,
                                    pal['accent'] if si % 2 == 0 else pal['accent2']))
                parts.append('<div style="position:absolute;left:%spx;top:%spx;width:%spx;text-align:center;font-size:12px;color:%s">%s</div>'
                             % (x + ci * group_w, y + h * 0.86, group_w, pal['muted'], esc(cat)))
        parts.append('</div>')
        raw = max(max(item['values']) for item in series) or 1
        self.native.append({
            'kind': 'chart', 'type': ctype, 'rect': [x, y, w, h],
            'categories': cats, 'series': series,
            'colors': [pal['accent'], pal['accent2']],
            'bg': pal['surface'], 'ink': pal['ink'], 'muted': pal['muted'],
            'line': pal['line'], 'font_px': 13,
            'number_format': '0.#', 'unit': data.get('unit') or '',
            'axis_max': nice_max(raw * 1.02),
        })
        return ''.join(parts)

    def render_template_page(self, page, layout):
        slide = self.template_slide_for(page)
        if not slide:
            raise SystemExit('第 %s 页没有匹配到模板页' % page.get('no'))
        parts = [self.template_decor(page), self.template_text_html(page, slide, layout)]
        for slot in slide.get('native_slots') or []:
            if slot.get('kind') == 'table' and (page.get('table') or layout == 'table'):
                parts.append(self.template_table_html(page, slot))
            elif slot.get('kind') == 'chart' and layout == 'chart':
                parts.append(self.template_chart_html(page, slot))
        parts.append('<div class="pg" style="color:var(--accent)">%02d<i>/ %d</i></div>'
                     % (page.get('no') or 0, self.total))
        return '\n'.join(parts)

    def _stage_gb_media_file(self, page, file_val):
        """Copy an image referenced by a verified GB component into slides/media/ and return its basename."""
        if not file_val:
            return ''
        s = str(file_val).strip()
        if not s:
            return ''
        p = Path(s)
        media_dir = self.out / 'media'
        media_dir.mkdir(parents=True, exist_ok=True)
        # Already present inside output media dir
        if (media_dir / p.name).is_file():
            return p.name
        src = None
        if p.is_absolute() and p.is_file():
            src = p
        else:
            found = self.find_media({'path': s})
            if isinstance(found, Path) and found.is_file():
                src = found
            elif isinstance(found, str) and (self.out / found).is_file():
                return Path(found).name
        if src and src.is_file():
            dst = media_dir / src.name
            if not dst.exists() or dst.stat().st_size != src.stat().st_size:
                shutil.copyfile(str(src), str(dst))
            return dst.name
        self.warn(page, '未找到组件图片素材 %s' % s)
        return p.name

    def render_gb_component_page(self, page, layout):
        """Render one of the verified GB001-derived enterprise components with zero silent truncation."""
        import gb_components
        theme_name = (page.get('theme') or self.plan.get('theme') or 'energy-blue').strip()
        stage_mode = (page.get('stage') or self.plan.get('stage')
                      or ('dark' if self.tone == 'dark' else 'light')).strip()
        spec = dict(page)
        spec.setdefault('page_no', page.get('no') or 1)
        spec.setdefault('total', self.total)
        if not spec.get('title_hl') and not spec.get('title_rest') and page.get('title'):
            spec['title_hl'] = ''
            spec['title_rest'] = page['title']
        if not spec.get('brand') and self.plan.get('brand'):
            spec['brand'] = self.plan['brand']
        if not spec.get('brand_sub') and self.plan.get('brand_sub'):
            spec['brand_sub'] = self.plan['brand_sub']
        if not spec.get('footer') and self.plan.get('meta'):
            spec['footer'] = self.plan['meta']
        # Stage any referenced screenshot files into self.out/media/
        if spec.get('screens'):
            staged = []
            for sc in spec['screens']:
                sc2 = dict(sc)
                if sc2.get('file'):
                    sc2['file'] = self._stage_gb_media_file(page, sc2['file'])
                staged.append(sc2)
            spec['screens'] = staged
        for key in ('main_screen', 'side_screen'):
            if isinstance(spec.get(key), dict) and spec[key].get('file'):
                sc2 = dict(spec[key])
                sc2['file'] = self._stage_gb_media_file(page, sc2['file'])
                spec[key] = sc2
        theme = gb_components.resolve_theme(theme_name, stage_mode)
        renderer = gb_components.COMPONENT_RENDERERS[layout]
        doc = renderer(spec, self.out / 'media', theme,
                       page_no=int(page.get('no') or 1), total=int(self.total or 1))
        notes = esc(self.notes_text(page))
        if notes and '<meta name="notes"' not in doc:
            doc = doc.replace('<head>\n', '<head>\n<meta name="notes" content="%s">\n' % notes, 1)
        plan_no = page.get('_plan_no') or page.get('no')
        doc = doc.replace('<div class="stage" ', '<div class="stage" data-plan-no="%s" ' % plan_no, 1)
        self.rows.append({'no': page['no'], 'layout': layout, 'planned': page.get('layout'),
                          'reasons': [], 'composed': False,
                          'family': 'gb-verified', 'variant': f'{theme_name}:{stage_mode}',
                          'title': page.get('title') or (spec.get('title_hl', '') + spec.get('title_rest', '')),
                          'chart': False})
        return doc

    def render_page(self, page):
        adapted = bool(self.template_profile and page.get('template_modules'))
        page = dict(page) if adapted else self.prepare(page)
        self.native = []
        composed = bool(page.get('pattern'))
        if adapted:
            layout, reasons = page.get('layout') or 'cards', []
        elif composed:
            layout = page['pattern']
            reasons = []
        else:
            layout, reasons = self.resolve(page)
        if not self.template_profile and layout in ('gb-system-architecture', 'gb-capability-matrix', 'gb-product-showcase'):
            return self.render_gb_component_page(page, layout)
        fn = getattr(self, 'l_' + layout.replace('-', '_'), None)
        if fn is None:
            self.warn(page, '没有版式 %s，回退 bullets' % layout)
            layout = 'bullets'
            fn = self.l_bullets
        if self.template_profile:
            body = self.render_template_page(page, layout)
        else:
            body = fn(page)
        notes = esc(self.notes_text(page))
        native = ''
        if self.native:
            native = ('\n<script type="application/json" id="__native">%s</script>'
                      % json.dumps({'objects': self.native}, ensure_ascii=False))
        template_meta = ''
        if self.template_profile:
            template_meta = ('<meta name="template-profile" content="%s">'
                             % esc(self.template_profile.get('source_sha256') or ''))
        doc = ('<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
               '<meta name="notes" content="%s">\n%s<link rel="stylesheet" href="style.css">\n'
               '<style>%s</style>\n</head>\n<body>\n<div class="stage" data-layout="%s" data-plan-no="%s">\n  %s\n</div>%s\n</body>\n</html>\n'
               % (notes, template_meta, EXTRA_CSS, layout, page.get('_plan_no') or page.get('no'), body, native))
        self.rows.append({'no': page['no'], 'layout': layout, 'planned': page.get('layout'),
                          'reasons': reasons, 'composed': composed,
                          'family': page.get('family'), 'variant': page.get('variant'),
                          'title': page.get('title'),
                          'chart': bool(page.get('chart_candidate'))})
        return doc

    def render(self):
        self.slides_dir = self.out
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / 'media').mkdir(exist_ok=True)
        starter = ASSETS / 'starters' / self.tone / 'style.css'
        css = rewrite(starter.read_text(encoding='utf-8'))
        if self.style:
            preset = ASSETS / 'styles' / (self.style + '.css')
            if not preset.exists():
                raise SystemExit('未知风格 preset：%s' % self.style)
            css += '\n\n/* ===== style preset %s ===== */\n' % self.style
            css += preset.read_text(encoding='utf-8')
        if self.template_profile:
            if not self.template_css_path or not self.template_css_path.exists():
                raise SystemExit('严格模板模式缺少 template.css')
            css += '\n\n/* ===== strict template profile ===== */\n'
            css += self.template_css_path.read_text(encoding='utf-8')
        if self.taste:
            border_cfg = self.taste.get('border') or {}
            b_rad = border_cfg.get('radius')
            b_wid = border_cfg.get('width')
            b_shd = border_cfg.get('shadow')
            overrides = []
            if b_rad is not None:
                overrides.append('border-radius:%dpx !important;' % int(b_rad))
            if b_wid is not None:
                overrides.append('border-width:%dpx !important;' % int(b_wid))
            if b_shd in (False, 'none', 'off'):
                overrides.append('box-shadow:none !important;')
            if overrides:
                css += '\n\n/* ===== taste.json overrides ===== */\n.card, .featimg { %s }\n' % ' '.join(overrides)
        (self.out / 'style.css').write_text(css, encoding='utf-8')
        files = []
        for page in self.plan['pages']:
            doc = self.render_page(page)
            path = self.out / ('%02d.html' % page['no'])
            path.write_text(doc, encoding='utf-8')
            files.append(path)
        self.report()
        return files

    def report(self):
        template_label = ((self.template_profile or {}).get('source') or '—')
        lines = ['# 版式渲染报告', '',
                 '来源：`%s` · %d 页 · 色调 %s · preset %s · 严格模板 %s' % (
                     self.plan['source'].get('file'), self.total, self.tone,
                     self.style or '—', template_label), '',
                 '| # | 最终版式 | 计划版式 | 标题 |', '| --- | --- | --- | --- |']
        for r in self.rows:
            if r['reasons']:
                mark = ' ⤵'
            elif r.get('composed'):
                mark = ' ◆'
            elif r['layout'] != r['planned']:
                mark = ' ↑'
            else:
                mark = ''
            hint = ' ·可转图表' if r.get('chart') else ''
            lines.append('| %02d | %s%s | %s | %s%s |'
                         % (r['no'], r['layout'], mark, r['planned'],
                            (r['title'] or '').replace('|', '/'), hint))
        composed = [r for r in self.rows if r.get('composed')]
        if composed:
            lines += ['', '## 组合版式（compose.py）']
            for r in composed:
                lines.append('- 第 %02d 页「%s」：%s / %s · %s' % (
                    r['no'], r['title'], r.get('family') or '—',
                    r.get('variant') or '—', r['layout']))
        if self.upgrades:
            lines += ['', '## 原生对象']
            for u in self.upgrades:
                lines.append('- 第 %02d 页「%s」：%s' % (u['no'], u['title'], u['what']))
        downs = [r for r in self.rows if r['reasons']]
        if downs:
            lines += ['', '## 版式降级']
            for r in downs:
                lines.append('- 第 %02d 页「%s」：%s' % (r['no'], r['title'], '；'.join(r['reasons'])))
        if self.warnings:
            lines += ['', '## 需要回 plan 修的地方']
            for no, msg in self.warnings:
                lines.append('- 第 %02d 页：%s' % (no, msg))
        lines += ['', '---', '渲染只做映射，不改文案；上面每一条都要回到 plan.json 处理。']
        (self.out / 'render_report.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')



def main(argv=None):
    ap = argparse.ArgumentParser(description='plan.json -> slides/*.html')
    ap.add_argument('plan')
    ap.add_argument('--out', required=True)
    ap.add_argument('--tone', choices=['light', 'dark'], default='')
    ap.add_argument('--style', choices=sorted(STYLE_TONE), default='',
                    help='套用 assets/styles/<preset>.css；不传则读取 direction-approved.md')
    ap.add_argument('--template', default='',
                    help='严格模板 template.json；不传时自动读取项目 template/template.json')
    ap.add_argument('--only', default='',
                    help='只渲染指定页（1-based，逗号分隔），用于代表页 / 构图 Demo')
    ap.add_argument('--renumber', action='store_true',
                    help='配合 --only：把选中的页重编号为 1..n')
    ap.add_argument('--brand', default='')
    ap.add_argument('--brand-sub', default='')
    ap.add_argument('--meta', default='')
    ap.add_argument('--year', default='')
    ap.add_argument('--media', default=None, help='原图目录（默认 plan 同级的 ingest/media）')
    ap.add_argument('--charts', choices=['auto', 'off'], default='auto',
                    help='auto：数值表升级为原生图表；off：全部按原生表格')
    ap.add_argument('--chart-type', choices=['auto', 'bar', 'line', 'stacked', 'pie'], default='auto',
                    help='auto：时间类目走折线、其余走条形；也可强制 bar/line/stacked')
    ap.add_argument('--taste', default='',
                    help='可选审美约束 JSON（如 ~/.meiyao-ppt-assets/taste/default.json）')
    args = ap.parse_args(argv)

    plan_path = Path(args.plan)
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    only = [int(x) for x in args.only.split(',') if x.strip()]
    if only:
        orig_total = len(plan['pages'])
        by_no = {pg['no']: pg for pg in plan['pages']}
        missing = [n for n in only if n not in by_no]
        if missing:
            raise SystemExit('--only 指定的页不存在：%s（plan 共 %d 页）'
                             % (', '.join(map(str, missing)), orig_total))
        pages = []
        for i, n in enumerate(only, 1):
            pg = dict(by_no[n])
            pg['_plan_no'] = n
            if args.renumber:
                pg['no'] = i
            pages.append(pg)
        plan = dict(plan)
        plan['pages'] = pages
        if not args.renumber:
            plan['_orig_total'] = orig_total
    media = Path(args.media) if args.media else plan_path.parent.parent / 'ingest' / 'media'
    if not media.exists():
        media = None

    template_path = Path(args.template) if args.template else None
    from workflow_state import (require_outline, require_design_entry,
                                require_reference_review)
    require_outline(plan_path.parent.parent, optional=True)
    require_design_entry(plan_path.parent.parent, optional=True)
    require_reference_review(plan_path.parent.parent, optional=True)
    selection_path = plan_path.parent.parent / 'template-selection.json'
    if template_path is None and selection_path.exists():
        selection = json.loads(selection_path.read_text(encoding='utf-8'))
        if selection.get('mode') == 'template':
            template_path = plan_path.parent.parent / 'template' / 'template.json'
    template_profile = None
    template_css_path = None
    template_assets_dir = None
    template_page_map = {}
    if template_path:
        if not template_path.exists():
            raise SystemExit('严格模板 profile 不存在：%s' % template_path)
        template_profile = json.loads(template_path.read_text(encoding='utf-8'))
        lock_path = template_path.parent / 'template-lock.json'
        if not lock_path.exists():
            raise SystemExit('严格模板缺少 template-lock.json；先运行 pptx_template.py')
        lock = json.loads(lock_path.read_text(encoding='utf-8'))
        if lock.get('mode') != 'strict-template' or lock.get('source_sha256') != template_profile.get('source_sha256'):
            raise SystemExit('template-lock.json 与 template.json 不一致')
        template_css_path = template_path.parent / lock.get('css_file', 'template.css')
        template_assets_dir = template_path.parent / 'assets'
        map_path = template_path.parent / 'page-map.json'
        if not map_path.exists():
            raise SystemExit('严格模板缺少 page-map.json；先运行 map_template_pages.py')
        template_page_map = json.loads(map_path.read_text(encoding='utf-8'))
        if template_page_map.get('template_sha256') != template_profile.get('source_sha256'):
            raise SystemExit('page-map.json 与模板 profile 哈希不一致')
        if template_page_map.get('status') != 'mapped':
            raise SystemExit('模板逐页映射未完成；先解决 needs-custom 页')

    taste_cfg = {}
    if args.taste and Path(args.taste).exists():
        try:
            taste_cfg = json.loads(Path(args.taste).read_text(encoding='utf-8'))
        except Exception:
            taste_cfg = {}

    style = '' if template_profile else (args.style or plan.get('skin') or taste_cfg.get('skin') or approved_style(plan_path))
    if style and style not in STYLE_TONE:
        style = ''
    tone = args.tone or ('light' if template_profile else (STYLE_TONE[style] if style else 'light'))
    if style and tone != STYLE_TONE[style]:
        raise SystemExit('style %s 属于 %s tone，和 --tone %s 不一致'
                         % (style, STYLE_TONE[style], tone))

    r = Renderer(plan, tone=tone, style=style, brand=args.brand, brand_sub=args.brand_sub,
                 meta=args.meta, year=args.year, media_dir=media,
                 plan_dir=plan_path.parent, charts=args.charts,
                 chart_type=args.chart_type,
                 template_profile=template_profile,
                 template_css_path=template_css_path,
                 template_assets_dir=template_assets_dir,
                 template_page_map=template_page_map,
                 taste=taste_cfg)
    r.out = Path(args.out)
    files = r.render()
    print('saved %d pages -> %s' % (len(files), Path(args.out)))
    downs = [x for x in r.rows if x['reasons']]
    print('  layouts: %s' % ', '.join('%s×%d' % (k, sum(1 for x in r.rows if x['layout'] == k))
                                      for k in sorted({x['layout'] for x in r.rows})))
    if downs:
        print('  %d 页版式降级（见 render_report.md）' % len(downs))
    if r.warnings:
        print('  %d 条告警（见 render_report.md）' % len(r.warnings))
    return 0


if __name__ == '__main__':
    sys.exit(main())
