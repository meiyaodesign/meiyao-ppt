# -*- coding: utf-8 -*-
"""Extract brand tokens from an existing .pptx theme.

Reads the Office theme (clrScheme / fontScheme) and slide layout names, then
writes template.json + style.md with light/dark token suggestions.

This is token inheritance, not master-page inheritance: the current HTML
pipeline rebuilds pages with these colors/fonts instead of editing the original
PowerPoint master.

Usage:
    python3 pptx_template.py brand-template.pptx --out decks/x/template
"""
import argparse
import colorsys
import datetime
import hashlib
import json
import re
import zipfile
from collections import Counter
from pathlib import Path

from platform_compat import find_assets_dir

from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.enum.dml import MSO_FILL
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn

A = 'http://schemas.openxmlformats.org/drawingml/2006/main'


def q(tag):
    return '{%s}%s' % (A, tag)


def color_of(node):
    if node is None:
        return None
    srgb = node.find(q('srgbClr'))
    if srgb is not None:
        return '#' + srgb.get('val').upper()
    sysclr = node.find(q('sysClr'))
    if sysclr is not None:
        val = sysclr.get('lastClr') or sysclr.get('val')
        return '#' + val.upper() if val else None
    return None


def font_of(node, lang):
    if node is None:
        return None
    f = node.find(q(lang))
    value = f.get('typeface') if f is not None else None
    if not value and lang == 'ea':
        hans = node.find(q('font') + '[@script="Hans"]')
        value = hans.get('typeface') if hans is not None else None
    return value


def read_theme(pptx):
    with zipfile.ZipFile(pptx) as z:
        names = [n for n in z.namelist() if n.startswith('ppt/theme/theme') and n.endswith('.xml')]
        if not names:
            return {}
        root = etree.fromstring(z.read(sorted(names)[0]))
    scheme = root.find('.//' + q('clrScheme'))
    fonts = root.find('.//' + q('fontScheme'))
    colors, font = {}, {}
    if scheme is not None:
        for key in ('dk1', 'lt1', 'dk2', 'lt2', 'accent1', 'accent2', 'accent3',
                    'accent4', 'accent5', 'accent6', 'hlink', 'folHlink'):
            node = scheme.find(q(key))
            if node is not None:
                colors[key] = color_of(node)
    if fonts is not None:
        for key in ('majorFont', 'minorFont'):
            node = fonts.find(q(key))
            if node is not None:
                font[key] = {
                    'latin': font_of(node, 'latin'),
                    'ea': font_of(node, 'ea'),
                    'cs': font_of(node, 'cs'),
                }
    fills = []
    fill_list = root.find('.//' + q('fmtScheme') + '/' + q('fillStyleLst'))
    if fill_list is not None:
        for node in list(fill_list):
            tag = node.tag.split('}')[-1]
            spec = {'kind': tag}
            if tag == 'solidFill':
                scheme = node.find('.//' + q('schemeClr'))
                placeholder = scheme is not None and (scheme.get('val') or '') == 'phClr'
                spec['ph'] = placeholder
                spec['color'] = None if placeholder else _node_color(node, colors)
                color_node = node.find(q('srgbClr'))
                if color_node is None:
                    color_node = scheme
                if color_node is not None:
                    spec['modifiers'] = _modifiers(color_node)
            elif tag == 'gradFill':
                spec['gradient'] = gradient_of(node, colors)
            fills.append(spec)
    return {
        'name': root.get('name'),
        'colors': colors,
        'fonts': font,
        'fills': fills,
    }


def _modifiers(node):
    """tint / shade / lumMod / lumOff 与 alpha 一起决定最终观感，缺一个就偏色。"""
    out = {}
    for key, tag in (('alpha', 'alpha'), ('tint', 'tint'), ('shade', 'shade'),
                     ('lum_mod', 'lumMod'), ('lum_off', 'lumOff')):
        child = node.find(q(tag))
        if child is not None:
            try:
                out[key] = int(child.get('val')) / 100000.0
            except (TypeError, ValueError):
                pass
    return out


def fill_detail(shape, theme_colors=None, theme_fills=None):
    """把填充读成数据而不是一个十六进制字符串。

    模板装饰常见「同一主题色 + 20%/80% 两档 alpha 叠在照片上」。只取 rgb 会把
    半透明面板压成实心，色相和明度同时走样，所以 alpha 必须随颜色一起带走。
    """
    element = getattr(shape, '_element', None)
    if element is None:
        return None
    sp_pr = element.find(q('spPr'))
    if sp_pr is None:
        sp_pr = getattr(element, 'spPr', None)
    if sp_pr is None:
        return None
    for tag, kind in (('solidFill', 'solid'), ('gradFill', 'gradient'), ('blipFill', 'picture')):
        node = sp_pr.find(q(tag))
        if node is None:
            continue
        if kind == 'solid':
            srgb = node.find(q('srgbClr'))
            scheme = node.find(q('schemeClr'))
            if srgb is not None:
                node, name, scheme_name = srgb, '#' + srgb.get('val').upper(), None
            elif scheme is not None:
                scheme_name = scheme.get('val')
                node = scheme
                mapped = {'bg1': 'lt1', 'tx1': 'dk1', 'bg2': 'lt2', 'tx2': 'dk2'}.get(scheme_name, scheme_name)
                name = (theme_colors or {}).get(mapped)
                if name:
                    name = name.upper() if name.startswith('#') else '#' + name.upper()
            else:
                return None
            detail = {'kind': kind, 'color': name, 'scheme': scheme_name}
            detail.update(_modifiers(node))
            detail.setdefault('alpha', 1.0)
            return detail
        if kind == 'gradient':
            gradient = gradient_of(shape, theme_colors)
            if gradient:
                modifiers = gradient.get('stop_modifiers') or []
                return {'kind': kind, 'gradient': gradient,
                        'stops': [{'color': color, 'pos': position / 100.0,
                                   'modifiers': modifiers[index] if index < len(modifiers) else {}}
                                  for index, (position, color) in enumerate(gradient['stops'])]}
            stops = []
            for stop in node.findall(q('gs')) or node.findall('.//' + q('gs')):
                color_node = stop.find(q('srgbClr'))
                if color_node is None:
                    color_node = stop.find(q('schemeClr'))
                stops.append({'color': _node_color(stop, theme_colors),
                              'pos': int(stop.get('pos') or 0) / 100000.0,
                              'modifiers': _modifiers(color_node) if color_node is not None else {}})
            return {'kind': kind, 'stops': stops}
        sha1 = picture_fill_sha1(shape)
        if node.find(q('blip')) is None and sha1 is None:
            return {'kind': kind, 'sha1': None}
        return {'kind': kind, 'sha1': sha1}
    if sp_pr.find(q('noFill')) is not None:
        return None
    # 无显式填充时走 <p:style>，按主题填充表解析纯色或渐变。
    return style_fill_detail(shape, theme_colors, theme_fills)


def custom_path(shape):
    """custGeom 的路径点（归一化到 0..1），重建斜切/多边形只能靠它，不能目测。"""
    try:
        path = shape._element.find('.//' + q('custGeom') + '//' + q('path'))
    except Exception:  # noqa: BLE001
        return None
    if path is None:
        return None
    try:
        width, height = float(path.get('w') or 0), float(path.get('h') or 0)
    except ValueError:
        return None
    if not width or not height:
        return None
    points = []
    for node in path:
        pt = node.find(q('pt'))
        if pt is None:
            continue
        try:
            points.append([round(int(pt.get('x')) / width, 6),
                           round(int(pt.get('y')) / height, 6)])
        except (TypeError, ValueError):
            continue
    return {'closed': path.find(q('close')) is not None, 'points': points}


def preset_adj(shape):
    try:
        geom = shape._element.find('.//' + q('prstGeom'))
    except Exception:  # noqa: BLE001
        return None
    if geom is None:
        return None
    for gd in geom.findall('.//' + q('gd')):
        if gd.get('name') != 'adj':
            continue
        match = re.search(r'val\s+(\d+)', gd.get('fmla') or '')
        if match:
            return int(match.group(1)) / 100000.0
    return None


def shape_row(shape, theme_colors=None, theme_fills=None, z=0):
    try:
        rect = [shape.left, shape.top, shape.width, shape.height]
    except Exception:  # noqa: BLE001
        rect = [None, None, None, None]
    return {
        'name': shape.name,
        'type': str(shape.shape_type),
        'has_text': bool(getattr(shape, 'has_text_frame', False)
                         and shape.text_frame.text.strip()),
        'placeholder': bool(getattr(shape, 'is_placeholder', False)),
        'rect': rect,
        'z': z,
        'geometry': ('custGeom' if custom_path(shape) else geometry_name(shape)),
        'fill': fill_detail(shape, theme_colors, theme_fills),
        'path': custom_path(shape),
        'adj': preset_adj(shape),
    }


def full_bleed(shape, width, height):
    try:
        return (shape.left is not None and shape.top is not None
                and shape.width and shape.height
                and shape.left <= width * 0.02 and shape.top <= height * 0.02
                and shape.width >= width * 0.96 and shape.height >= height * 0.96)
    except Exception:  # noqa: BLE001
        return False


def solid_rgb(fill):
    try:
        if fill.type == MSO_FILL.SOLID:
            value = fill.fore_color.rgb
            return '#' + str(value).upper()
    except Exception:
        pass
    return None


def _node_color(node, theme_colors, ph=None):
    """读 a:gs / a:blip 里的颜色：srgbClr 直接给值，schemeClr 走主题色表。"""
    srgb = node.find(qn('a:srgbClr'))
    if srgb is not None:
        value = (srgb.get('val') or '').strip()
        return '#' + value.upper() if value else None
    scheme = node.find(qn('a:schemeClr'))
    if scheme is not None:
        key = (scheme.get('val') or '').strip()
        if key == 'phClr':
            # phClr 是「占位色」：真正的颜色来自引用处（fillRef 的子色）。
            return ph
        alias = {'bg1': 'lt1', 'bg2': 'lt2', 'tx1': 'dk1', 'tx2': 'dk2'}.get(key, key)
        value = (theme_colors or {}).get(alias)
        if value:
            return value if value.startswith('#') else '#' + value.upper()
    return None


def gradient_of(shape, theme_colors=None, ph=None):
    """解析 a:gradFill；shape 可以是形状，也可以是 p:bgPr 元素。

    模板的波浪、色带常用渐变填充；只认纯色会把它们渲染成透明，页面上就「少了
    一块」。返回 CSS 能直接用的角度与色标，并保留每个色标的透明度/色调修饰。
    """
    sp_pr = getattr(shape, '_element', None)
    sp_pr = getattr(sp_pr, 'spPr', None) if sp_pr is not None else None
    if sp_pr is None:
        sp_pr = shape if hasattr(shape, 'find') else None
    if sp_pr is None:
        return None
    grad = sp_pr if sp_pr.tag == qn('a:gradFill') else sp_pr.find(qn('a:gradFill'))
    if grad is None:
        return None
    stops, stop_modifiers = [], []
    for stop in grad.iter(qn('a:gs')):
        try:
            position = float(stop.get('pos', '0')) / 1000.0
        except ValueError:
            continue
        color_node = stop.find(qn('a:srgbClr'))
        if color_node is None:
            color_node = stop.find(qn('a:schemeClr'))
        color = _node_color(stop, theme_colors, ph)
        scheme_name = color_node.get('val') if color_node is not None and color_node.tag == qn('a:schemeClr') else None
        if color or scheme_name == 'phClr':
            stops.append([round(position, 1), color.upper() if color else None])
            stop_modifiers.append(_modifiers(color_node) if color_node is not None else {})
    if len(stops) < 2:
        return None
    angle = 90.0
    linear = grad.find(qn('a:lin'))
    if linear is not None:
        try:
            # OOXML 的 ang 为 1/60000 度、0 指向右；CSS 0deg 指向上，故 +90。
            angle = (float(linear.get('ang', '0')) / 60000.0 + 90.0) % 360.0
        except ValueError:
            pass
    radial = grad.find(qn('a:path')) is not None
    ordered = sorted(zip(stops, stop_modifiers), key=lambda item: item[0][0])
    result = {'kind': 'radial' if radial else 'linear',
              'angle': round(angle, 1), 'stops': [item[0] for item in ordered]}
    if any(item[1] for item in ordered):
        result['stop_modifiers'] = [item[1] for item in ordered]
    return result


def picture_fill_sha1(shape):
    """图片填充（a:blipFill）→ 资源清单里的相对路径。"""
    sp_pr = getattr(shape._element, 'spPr', None)
    if sp_pr is None:
        return None
    blip_fill = sp_pr.find(qn('a:blipFill'))
    if blip_fill is None:
        return None
    blip = blip_fill.find(qn('a:blip'))
    if blip is None:
        return None
    rel_id = blip.get(qn('r:embed'))
    if not rel_id:
        return None
    try:
        part = shape.part.related_part(rel_id)
        return hashlib.sha1(part.blob).hexdigest()
    except (KeyError, AttributeError, ValueError):
        return None


def luminance(value):
    rgb = [int(value[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def saturation(value):
    rgb = [int(value[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    return colorsys.rgb_to_hsv(*rgb)[1]


def cover_info(source_path):
    source_path = Path(source_path).resolve()
    templates = find_assets_dir() / 'templates'
    catalog_path = templates / 'catalog.json'
    if source_path.parent != (templates / 'decks').resolve() or not catalog_path.exists():
        return None
    catalog = json.loads(catalog_path.read_text(encoding='utf-8'))
    item = next((item for item in catalog['templates'] if item['original_name'] == source_path.name), None)
    if not item:
        return None
    cover = templates / item['cover']
    if not cover.exists():
        return None
    with Image.open(cover) as image:
        small = image.convert('RGB').resize((64, 36))
        mean = sum(luminance('#%02X%02X%02X' % pixel) for pixel in small.getdata()) / (64 * 36)
    return {'path': str(cover), 'mean_luminance': round(mean, 4),
            'tone': 'dark' if mean < 0.42 else 'light'}


def visual_profile(prs, theme, source_path=None):
    colors = Counter()
    fonts = Counter()
    areas = Counter()
    background_votes = Counter()
    containers = list(prs.slides)[:20] + list(prs.slide_layouts) + [prs.slide_master]
    slide_area = float(prs.slide_width * prs.slide_height)
    for container in containers:
        for shape in container.shapes:
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                continue
            fill = solid_rgb(shape.fill) if hasattr(shape, 'fill') else None
            line = solid_rgb(shape.line.fill) if hasattr(shape, 'line') else None
            for color in (fill, line):
                if color:
                    colors[color] += 1
                    try:
                        areas[color] += min(2.0, float(shape.width * shape.height) / slide_area)
                    except Exception:
                        areas[color] += 0.1
            if fill and full_bleed(shape, prs.slide_width, prs.slide_height):
                background_votes['dark' if luminance(fill) < 0.42 else 'light'] += 1
            if getattr(shape, 'has_text_frame', False):
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        if run.font.name:
                            from font_support import resolve_theme_font
                            fonts[resolve_theme_font(run.font.name, theme.get('fonts') or {})] += 1
                        try:
                            color = run.font.color.rgb
                            if color:
                                colors['#' + str(color).upper()] += 1
                        except Exception:
                            pass
    theme_fonts = []
    for role in ('majorFont', 'minorFont'):
        info = (theme.get('fonts') or {}).get(role) or {}
        for key in ('ea', 'latin', 'cs'):
            if info.get(key) and info[key] not in theme_fonts:
                theme_fonts.append(info[key])
    for name, _ in fonts.most_common():
        if name not in theme_fonts:
            theme_fonts.append(name)
    saturated = sorted(colors, key=lambda c: (-colors[c] * saturation(c), -areas[c], c))
    accents = [c for c in saturated if saturation(c) >= 0.18][:6]
    palette = set(colors) | {value for value in (theme.get('colors') or {}).values() if value}
    darks = sorted(palette, key=lambda c: (luminance(c), -colors[c]))[:8]
    lights = sorted(palette, key=lambda c: (-luminance(c), -colors[c]))[:8]
    cover = cover_info(source_path) if source_path else None
    tone = cover['tone'] if cover else ('dark' if background_votes['dark'] > background_votes['light'] else 'light')
    return {
        'colors': [{'hex': color, 'count': count, 'area_weight': round(areas[color], 3)}
                   for color, count in colors.most_common(24)],
        'accents': accents,
        'darks': darks,
        'lights': lights,
        'tone': tone,
        'cover': cover,
        'background_votes': dict(background_votes),
        'fonts': [{'name': name, 'count': count} for name, count in fonts.most_common(12)],
        'font_priority': theme_fonts,
    }


def recommend_layout(layouts):
    def score(row):
        visual = sum(1 for shape in row['shapes'] if not shape['placeholder'])
        pictures = sum(1 for shape in row['shapes'] if 'PICTURE' in shape['type'])
        return visual + pictures * 2
    best = max(layouts, key=lambda row: (score(row), -len(row['placeholders']), -len(row['full_bleed'])))
    if score(best) == 0:
        return best['name'], '没有额外装饰形状，使用干扰最少的版式'
    return best['name'], '保留最多非占位符装饰元素（%d 个）' % score(best)


def css_font(name):
    return '"%s"' % name.replace('\\', '\\\\').replace('"', '\\"')


def template_css(rep):
    profile = rep['visual_profile']
    c = rep['theme'].get('colors') or {}
    accents = profile['accents'] or [c.get('accent1') or '#1E62FF']
    darks = profile['darks'] or [c.get('dk1') or '#16233B']
    lights = profile['lights'] or [c.get('lt1') or '#FFFFFF', c.get('lt2') or '#F3F6FA']
    accent = accents[0]
    accent2 = accents[1] if len(accents) > 1 else accent
    dark_mode = profile.get('tone') == 'dark'
    if dark_mode:
        ink = lights[0]
        body = lights[min(1, len(lights) - 1)]
        muted = lights[min(2, len(lights) - 1)]
        bg0 = darks[0]
        bg1 = darks[min(1, len(darks) - 1)]
        bg2 = darks[min(2, len(darks) - 1)]
        card = bg0 + 'E6'
    else:
        ink = darks[0]
        body = darks[min(1, len(darks) - 1)]
        muted = darks[min(2, len(darks) - 1)]
        bg0 = lights[0]
        bg1 = lights[min(1, len(lights) - 1)]
        bg2 = lights[min(2, len(lights) - 1)]
        card = '#FFFFFFF2'
    fonts = profile['font_priority'] or ['阿里巴巴普惠体 3.0', 'Microsoft YaHei', 'sans-serif']
    for fallback in ('PingFang SC', 'Microsoft YaHei', 'system-ui', 'sans-serif'):
        if fallback not in fonts:
            fonts.append(fallback)
    family = ','.join(css_font(name) for name in fonts)
    return '' '/* template-profile: strict */\n:root{\n' \
        '  --ink:%s;--body:%s;--muted:%s;--accent:%s;--accent-2:%s;\n' \
        '  --bg0:%s;--bg1:%s;--bg2:%s;--card:%s;\n' \
        '  --line:%s;--wm:%s;--grid:transparent;--shadow:none;\n' \
        '  --rule:linear-gradient(90deg,var(--accent),%s);\n' \
        '  --template-font:%s;\n}\n' \
        '.stage{font-family:var(--template-font);background:linear-gradient(135deg,var(--bg0),var(--bg1));}\n' \
        '.grid,.glow{display:none!important;}\n' \
        '.brand,.meta,.foot{display:none!important;}\n' \
        '.topbar{background:transparent!important;}\n' \
        '.card{border-radius:8px;box-shadow:none;backdrop-filter:none;}\n' \
        '.chip{border-radius:6px;box-shadow:none;}\n' \
        '.mark{border-radius:5px;background:var(--accent);}\n' \
        '.topbar:before{background:var(--accent);}\n' \
        '.p-title,.h1,.cname,.cardname{font-family:var(--template-font);}\n' \
        '.rownum,.statnum,.stepnum,.chipnum{color:var(--accent);}\n' \
        '.template-decor{position:absolute;inset:0;z-index:0;pointer-events:none;}\n' \
        '.tpl-shape,.tpl-pic,.tpl-text{position:absolute;box-sizing:border-box;}\n' \
        '.tpl-pic{object-fit:cover;}\n' \
        % (ink, body, muted, accent, accent2, bg0, bg1, bg2, card,
           accent + '33', accent + '12', accent + '00', family)


def layout_rows(prs, theme_colors=None, theme_fills=None):
    width, height = prs.slide_width, prs.slide_height
    rows = []
    for layout in prs.slide_layouts:
        blockers = [s.name for s in layout.shapes if full_bleed(s, width, height)]
        rows.append({
            'name': layout.name,
            'placeholders': [
                {'idx': ph.placeholder_format.idx,
                 'type': str(ph.placeholder_format.type),
                 'name': ph.name}
                for ph in layout.placeholders
            ],
            'shapes': [shape_row(s, theme_colors, theme_fills, z)
                       for z, s in enumerate(layout.shapes)],
            'full_bleed': blockers,
        })
    return rows


def geometry_name(shape):
    try:
        geom = shape._element.find('.//' + q('prstGeom'))
        return geom.get('prst') if geom is not None else 'rect'
    except Exception:
        return 'rect'


CJK = re.compile(r'[\u4e00-\u9fff]')


def assign_slot_semantics(slots, height=900.0):
    """给每个文字槽打语义，代替「按字体大小猜主标题」。

    模板封面常有一个装饰性英文巨字（如 SIMPLE）压在真正的中文标题上方。只按
    `role=="title"` 再按 y 排序填内容，会把中文标题塞进装饰位、真正的标题位反而
    空着——这正是「套了模板却不像模板」的主要原因。

    语义取值：title / kicker / lead / body / decorative / logo / footer。
    """
    for slot in slots:
        slot['semantic'] = ''
    for slot in slots:
        text = (slot.get('text') or '').strip()
        low = text.lower()
        size = slot.get('font_size_pt') or 0
        y = (slot.get('rect') or [0, 0, 0, 0])[1]
        if low in ('logo', 'your logo') or low.endswith('logo'):
            slot['semantic'] = 'logo'
        elif re.search(r'https?://|www\.|\.com\b', low):
            slot['semantic'] = 'footer'
        elif y >= height * 0.86 and size <= 14:
            slot['semantic'] = 'footer'
    # logo 行通常是「LOGO + 公司名」两个并排小块，一起算作锁版元素。
    logo_rows = [(slot.get('rect') or [0, 0, 0, 0])[1]
                 for slot in slots if slot['semantic'] == 'logo']
    if logo_rows:
        for slot in slots:
            if slot['semantic']:
                continue
            rect = slot.get('rect') or [0, 0, 0, 0]
            if (slot.get('font_size_pt') or 0) <= 12 and any(abs(rect[1] - row) <= 14 for row in logo_rows):
                slot['semantic'] = 'logo'
    titled = [slot for slot in slots if not slot['semantic'] and slot.get('role') == 'title']
    primary = None
    if titled:
        # 中文模板里，带汉字的标题才是真正要被替换的主标题；纯英文巨字是锁版装饰。
        cjk_titles = [slot for slot in titled if CJK.search(slot.get('text') or '')]
        pool = cjk_titles or titled
        primary = max(pool, key=lambda slot: slot.get('font_size_pt') or 0)
        for slot in titled:
            slot['semantic'] = 'title' if slot is primary else 'decorative'
    for slot in slots:
        if slot['semantic']:
            continue
        role = slot.get('role')
        size = slot.get('font_size_pt') or 0
        y = (slot.get('rect') or [0, 0, 0, 0])[1]
        if primary and y + 4 < (primary.get('rect') or [0, 0, 0, 0])[1] and size <= 16:
            slot['semantic'] = 'kicker'
        elif role == 'lead':
            slot['semantic'] = 'lead'
        else:
            slot['semantic'] = 'body'
    return slots


def rect_px(shape, slide_width, slide_height):
    return [round(shape.left * 1600.0 / slide_width, 1),
            round(shape.top * 900.0 / slide_height, 1),
            round(shape.width * 1600.0 / slide_width, 1),
            round(shape.height * 900.0 / slide_height, 1)]


def iter_shapes(shapes, offset_x=0, offset_y=0):
    """递归展开组合形状。

    python-pptx 给出的组合子形状 `left/top` 已经是绝对坐标（实测：组合 left=767px，
    子椭圆 left=988px），所以这里不能再累加组合偏移——累加会把装饰形状推到画布
    外（1600 宽的空间里出现 x=2956），模板的波浪、色带就此消失。

    保留 `offset_x/offset_y` 形参只为兼容既有调用点，恒为 0。
    """
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from iter_shapes(shape.shapes, 0, 0)
        else:
            yield shape, 0, 0


def text_style(shape, theme_fonts=None, theme_colors=None):
    size = None
    font = None
    bold = False
    color = None
    align = 'left'
    for paragraph in shape.text_frame.paragraphs:
        try:
            align = {1: 'left', 2: 'center', 3: 'right'}.get(int(paragraph.alignment or 1), 'left')
        except Exception:
            pass
        for run in paragraph.runs:
            if run.font.size:
                size = run.font.size.pt
            if run.font.name:
                font = run.font.name
            bold = bold or bool(run.font.bold)
            try:
                if run.font.color.rgb:
                    color = '#' + str(run.font.color.rgb).upper()
            except Exception:
                # 主题色文字取不到 rgb；按这一段的 rPr 解析，别退到全形状的第一个
                # solidFill——那个常常是轮廓色（红边黑字就是这么错的）。
                if theme_colors is not None and run._r is not None:
                    r_pr = run._r.find(qn('a:rPr'))
                    solid = r_pr.find(qn('a:solidFill')) if r_pr is not None else None
                    if solid is not None:
                        color = _node_color(solid, theme_colors) or color
    if color is None and theme_colors is not None:
        # 主题色文字（如色带上的白字）python-pptx 拿不到 rgb，回落读 XML。
        for node in shape._element.iter(qn('a:rPr'), qn('a:defRPr')):
            solid = node.find(qn('a:solidFill'))
            if solid is not None:
                color = _node_color(solid, theme_colors)
                if color:
                    break
    if color is None and theme_colors is not None:
        # 还没取到颜色时，看形状样式里的字体引用（色带上的白字常走这条）。
        style = shape._element.find(qn('p:style'))
        if style is not None:
            font_ref = style.find(qn('a:fontRef'))
            if font_ref is not None:
                color = _node_color(font_ref, theme_colors)
    if font and theme_fonts:
        from font_support import resolve_theme_font
        font = resolve_theme_font(font, theme_fonts)
    return {'font_size_pt': size, 'font': font, 'bold': bold,
            'color': color, 'align': align}


def _background_owner(slide):
    """沿 slide → layout → master 找第一个带 p:bgPr 的 owner。"""
    chain = [slide]
    try:
        chain.append(slide.slide_layout)
        chain.append(slide.slide_layout.slide_master)
    except AttributeError:
        pass
    for owner in chain:
        try:
            c_sld = owner._element.cSld
        except AttributeError:
            continue
        if c_sld is None:
            continue
        bg = c_sld.find(qn('p:bg'))
        if bg is None:
            continue
        bg_pr = bg.find(qn('p:bgPr'))
        if bg_pr is not None:
            return owner, bg_pr
    return None, None


def background_blob(slide):
    """背景若为图片，返回 (sha1, bytes, ext)。"""
    owner, bg_pr = _background_owner(slide)
    if owner is None:
        return None
    blip_fill = bg_pr.find(qn('a:blipFill'))
    if blip_fill is None:
        return None
    blip = blip_fill.find(qn('a:blip'))
    rel_id = blip.get(qn('r:embed')) if blip is not None else None
    if not rel_id:
        return None
    try:
        part = owner.part.related_part(rel_id)
        blob = part.blob
        ext = (part.partname.ext or 'png').lower()
        return hashlib.sha1(blob).hexdigest(), blob, 'jpg' if ext == 'jpeg' else ext
    except (KeyError, AttributeError, ValueError):
        return None


def style_fill_detail(shape, theme_colors=None, theme_fills=None):
    """形状走 <p:style><a:fillRef> 时，按主题填充表还原纯色/渐变。"""
    theme_fills = theme_fills or []
    if not hasattr(shape._element, 'find'):
        return None
    ref = shape._element.find(qn('p:style'))
    if ref is None:
        return None
    fill_ref = ref.find(qn('a:fillRef'))
    if fill_ref is None:
        return None
    try:
        idx = int(fill_ref.get('idx') or 0)
    except ValueError:
        return None
    if idx in (0, 1000):
        return None
    placeholder = _node_color(fill_ref, theme_colors)
    if idx == 1001:
        placeholder = theme_colors.get('lt1') if theme_colors else None
    elif idx == 1002:
        placeholder = theme_colors.get('dk1') if theme_colors else None
    elif idx >= 1003:
        accent_key = 'accent%d' % (idx - 1002)
        if accent_key == 'accent10':
            accent_key = 'accent1'
        placeholder = theme_colors.get(accent_key)
    spec = theme_fills[idx - 1] if 0 < idx <= len(theme_fills) else None
    if spec and spec.get('kind') == 'gradFill':
        source = spec.get('gradient') or {}
        gradient = dict(source)
        gradient['stops'] = [[position, color or placeholder]
                             for position, color in source.get('stops') or []]
        if not any(color for _, color in gradient['stops']):
            return None
        return {'kind': 'gradient', 'gradient': gradient}
    if spec and spec.get('kind') == 'solidFill':
        color = spec.get('color') or placeholder
        if not color:
            return None
        detail = {'kind': 'solid', 'color': color.upper() if color.startswith('#') else '#' + color.upper(),
                  'scheme': None}
        detail.update(spec.get('modifiers') or {})
        detail.setdefault('alpha', 1.0)
        return detail
    if placeholder:
        return {'kind': 'solid', 'color': placeholder.upper() if placeholder.startswith('#') else '#' + placeholder.upper(),
                'scheme': None, 'alpha': 1.0}
    return None


def style_fill_color(shape, theme_colors=None, theme_fills=None):
    detail = style_fill_detail(shape, theme_colors, theme_fills)
    return detail.get('color') if detail and detail.get('kind') == 'solid' else None


def solid_fill_of(shape, theme_colors=None, theme_fills=None):
    """纯色填充：先走 python-pptx，再回落到 XML（主题色填充 python-pptx 不给 rgb）。"""
    try:
        if shape.fill.type == MSO_FILL.SOLID:
            return '#' + str(shape.fill.fore_color.rgb).upper()
    except Exception:  # noqa: BLE001
        pass
    sp_pr = getattr(shape._element, 'spPr', None)
    if sp_pr is None:
        return None
    solid = sp_pr.find(qn('a:solidFill'))
    if solid is None:
        return style_fill_color(shape, theme_colors, theme_fills)
    return _node_color(solid, theme_colors)


def background_of(slide, theme_colors=None):
    """取页面实际生效的背景（slide → layout → master）。

    模板常把底色与波浪做成母版背景图；不取它，页面就是一片空白，看起来
    「完全没按模板来」。返回 {kind: picture|solid|gradient, ...} 或 None。
    """
    owner, bg_pr = _background_owner(slide)
    if bg_pr is not None:
        blip_fill = bg_pr.find(qn('a:blipFill'))
        if blip_fill is not None:
            blip = blip_fill.find(qn('a:blip'))
            rel_id = blip.get(qn('r:embed')) if blip is not None else None
            if rel_id:
                try:
                    part = owner.part.related_part(rel_id)
                    return {'kind': 'picture', 'sha1': hashlib.sha1(part.blob).hexdigest()}
                except (KeyError, AttributeError, ValueError):
                    pass
            return None
        gradient = gradient_of(bg_pr, theme_colors)
        if gradient:
            return {'kind': 'gradient', 'gradient': gradient}
        solid = bg_pr.find(qn('a:solidFill'))
        if solid is not None:
            color_node = solid.find(qn('a:srgbClr'))
            if color_node is None:
                color_node = solid.find(qn('a:schemeClr'))
            color = _node_color(solid, theme_colors)
            if color:
                result = {'kind': 'solid', 'color': color.upper()}
                result.update(_modifiers(color_node) if color_node is not None else {})
                return result
    return None


# 模板页的「页型」：映射时先按页型分桶，再桶内打分，避免「能放下就放」。
PAGE_KINDS = ('cover', 'section', 'table', 'chart', 'image', 'cards', 'bullets', 'closing')


def page_kind(slide, total):
    """从已提取的槽位/装饰推断模板页的页型。"""
    if slide.get('has_table'):
        return 'table'
    if slide.get('has_chart'):
        return 'chart'
    slots = slide.get('text_slots') or []
    pictures = sum(1 for item in (slide.get('decor') or [])
                   if item.get('kind') == 'picture' or item.get('fill_image_sha1'))
    no = slide.get('no') or 0
    titles = [slot for slot in slots if slot.get('semantic') == 'title']
    bodies = [slot for slot in slots if slot.get('semantic') == 'body']
    ink = [slot for slot in slots if slot.get('semantic') in ('title', 'decorative')]
    biggest = max([slot.get('font_size_pt') or 0 for slot in ink] or [0])
    if no <= 2 and biggest >= 40:
        return 'cover'
    if no >= total - 1 and len(slots) <= 3:
        return 'closing'
    if len(slots) <= 3 and biggest >= 44:
        return 'section'
    if pictures >= 1 and len(bodies) <= 3:
        return 'image'
    if len(bodies) >= 4:
        return 'cards'
    if titles and bodies:
        return 'bullets'
    return 'section'


def inherit_furniture_colors(slots):
    """锁版文字（色带上的英文题头、网址）常共用同一颜色；个别槽位取不到时，
    按同一 y 带里已解析的颜色补齐，避免深色带压黑字。"""
    furniture = [slot for slot in slots
                 if slot.get('semantic') in ('decorative', 'logo', 'footer')]
    colored = [slot for slot in furniture if slot.get('color')]
    if not colored:
        return slots
    for slot in furniture:
        if slot.get('color'):
            continue
        y = (slot.get('rect') or [0, 0, 0, 0])[1]
        near = [item for item in colored
                if abs((item.get('rect') or [0, 0, 0, 0])[1] - y) <= 180]
        if near:
            slot['color'] = near[0]['color']
    return slots


def template_slides(prs, theme_fonts=None, theme_colors=None, asset_map=None, theme_fills=None):
    rows = []
    theme_colors = theme_colors or {}
    asset_map = asset_map or {}
    theme_fills = theme_fills or []
    for no, slide in enumerate(list(prs.slides), 1):
        slide_fonts = theme_fonts or {}
        for rel in slide.slide_layout.slide_master.part.rels.values():
            if rel.reltype.endswith('/theme'):
                theme_root = etree.fromstring(rel.target_part.blob)
                scheme = theme_root.find('.//' + q('fontScheme'))
                if scheme is not None:
                    slide_fonts = {role: {key: font_of(scheme.find(q(role)), key)
                                          for key in ('latin', 'ea', 'cs')}
                                   for role in ('majorFont', 'minorFont')}
                break
        decor = []
        text_slots = []
        native_slots = []
        for shape, offset_x, offset_y in iter_shapes(slide.shapes):
            if getattr(shape, 'is_placeholder', False):
                # 版式占位符的提示文字不该进内容位；但空的图片/形状占位符常常
                # 承载真正的装饰（整条色带、铺底图片），跳过它们会让页面缺一大块。
                if (getattr(shape, 'has_text_frame', False)
                        and shape.text_frame.text.strip()):
                    continue
            try:
                rect = rect_px(shape, prs.slide_width, prs.slide_height)
                rect[0] = round(rect[0] + offset_x * 1600.0 / prs.slide_width, 1)
                rect[1] = round(rect[1] + offset_y * 900.0 / prs.slide_height, 1)
            except Exception:
                continue
            if getattr(shape, 'has_text_frame', False) and shape.text_frame.text.strip():
                text = shape.text_frame.text.strip()
                low = text.lower()
                if (low.startswith('lorem') or low in ('contents', 'document', 'author', 'date', 'pages')
                        or '公司标志替代位置' in text):
                    continue
                style = text_style(shape, slide_fonts, theme_colors)
                size = style.get('font_size_pt') or 0
                if size >= 28 and len(text) <= 16 and not text.isdigit():
                    role = 'title'
                elif size >= 14 and rect[2] > 300:
                    role = 'lead'
                else:
                    role = 'body'
                text_slots.append({'slot_id': 't%d' % (len(text_slots) + 1),
                                   'text': text, 'rect': rect,
                                   'role': role, **style})
                continue
            if shape.has_table:
                native_slots.append({'kind': 'table', 'rect': rect})
                continue
            if shape.has_chart:
                native_slots.append({'kind': 'chart', 'rect': rect})
                continue
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                blob = shape.image.blob
                sha1 = hashlib.sha1(blob).hexdigest()
                decor.append({'kind': 'picture', 'sha1': sha1,
                              'path': asset_map.get(sha1),
                              'rect': rect, 'rotation': float(shape.rotation or 0)})
            elif shape.shape_type in (MSO_SHAPE_TYPE.AUTO_SHAPE, MSO_SHAPE_TYPE.LINE):
                fill = solid_fill_of(shape, theme_colors, theme_fills) if hasattr(shape, 'fill') else None
                line = solid_rgb(shape.line.fill) if hasattr(shape, 'line') else None
                path = custom_path(shape)
                fill_image_sha1 = picture_fill_sha1(shape)
                detail = fill_detail(shape, theme_colors, theme_fills)
                gradient = gradient_of(shape, theme_colors) or (detail or {}).get('gradient')
                decor.append({'kind': 'shape', 'shape_type': str(shape.shape_type),
                              'geometry': ('custGeom' if path else geometry_name(shape)),
                              'fill': fill, 'fill_detail': detail,
                              'line': line, 'path': path, 'adj': preset_adj(shape),
                              'gradient': gradient,
                              'fill_image_sha1': fill_image_sha1,
                              'fill_image': asset_map.get(fill_image_sha1),
                              'rect': rect, 'rotation': float(shape.rotation or 0)})
            elif picture_fill_sha1(shape):
                # 空的图片占位符在 python-pptx 中是 PLACEHOLDER，不是 PICTURE。
                sha1 = picture_fill_sha1(shape)
                decor.append({'kind': 'picture', 'sha1': sha1,
                              'path': asset_map.get(sha1),
                              'rect': rect, 'rotation': float(shape.rotation or 0)})
        assign_slot_semantics(text_slots, 900.0)
        inherit_furniture_colors(text_slots)
        row = {
            'no': no,
            'background': background_of(slide, theme_colors),
            'layout': slide.slide_layout.name,
            'has_table': any(slot['kind'] == 'table' for slot in native_slots),
            'has_chart': any(slot['kind'] == 'chart' for slot in native_slots),
            'text_shapes': len(text_slots),
            'text_slots': text_slots,
            'native_slots': native_slots,
            'decor': decor,
        }
        rows.append(row)
    total = len(rows) or 1
    for row in rows:
        row['page_kind'] = page_kind(row, total)
    return rows


def extract(pptx):
    prs = Presentation(str(pptx))
    theme = read_theme(pptx)
    c = theme.get('colors', {})
    light = {
        'ink': c.get('dk1'), 'body': c.get('dk2'), 'muted': c.get('dk2'),
        'bg': c.get('lt1'), 'card': c.get('lt2'), 'accent': c.get('accent1'),
        'accent-2': c.get('accent2'), 'line': c.get('dk2'),
    }
    dark = {
        'ink': c.get('lt1'), 'body': c.get('lt2'), 'muted': c.get('lt2'),
        'bg': c.get('dk1'), 'card': c.get('dk2'), 'accent': c.get('accent1'),
        'accent-2': c.get('accent2'), 'line': c.get('lt2'),
    }
    details = layout_rows(prs, theme.get('colors') or {}, theme.get('fills') or [])
    recommended, reason = recommend_layout(details)
    profile = visual_profile(prs, theme, pptx)
    return {
        'source': str(pptx),
        'source_sha256': hashlib.sha256(Path(pptx).read_bytes()).hexdigest(),
        'slide_size': {'emu': [prs.slide_width, prs.slide_height],
                       # 槽位 rect 一律落在 1600×900 的设计坐标系（render_plan 按此排版）；
                       # px 是页面本身的真实像素尺寸，两者不要混用。
                       'design_space': {'width': 1600, 'height': 900,
                                        'px_per_pt': round(1600.0 / (float(prs.slide_width) / 914400.0 * 72.0), 4)
                                        if prs.slide_width else 2.0},
                       'px': [round(prs.slide_width / 7620.0, 1),
                              round(prs.slide_height / 7620.0, 1)]},
        'theme': theme,
        'layouts': [l.name for l in prs.slide_layouts],
        'layout_details': details,
        'master_shapes': [shape_row(s, theme.get('colors') or {}, theme.get('fills') or [], z)
                          for z, s in enumerate(prs.slide_master.shapes)],
        'slides': template_slides(prs, theme.get('fonts') or {},
                                  theme.get('colors') or {},
                                  None, theme.get('fills') or []),
        'recommended_layout': {'name': recommended, 'reason': reason},
        'visual_profile': profile,
        'tokens': {'light': light, 'dark': dark},
    }


def markdown(rep):
    theme = rep['theme']
    lines = ['# 模板 / 品牌 tokens', '',
             '来源：`%s` · 主题「%s」' % (rep['source'], theme.get('name') or '—'), '',
             '## 主题色', '', '| key | color |', '| --- | --- |']
    for k, v in (theme.get('colors') or {}).items():
        lines.append('| %s | %s |' % (k, v or '—'))
    lines += ['', '## 字体', '', '| 角色 | 西文 | 中文 |', '| --- | --- | --- |']
    for k, v in (theme.get('fonts') or {}).items():
        lines.append('| %s | %s | %s |' % (k, v.get('latin') or '—', v.get('ea') or '—'))
    lines += ['', '## 建议 tokens', '']
    for tone in ('light', 'dark'):
        lines.append('### %s' % tone)
        lines.append('')
        for k, v in rep['tokens'][tone].items():
            lines.append('- `--%s`: %s' % (k, v or '—'))
        lines.append('')
    rec = rep.get('recommended_layout') or {}
    profile = rep.get('visual_profile') or {}
    lines += ['## 视觉提取', '',
              '- 主色：%s' % '、'.join(profile.get('accents') or []),
              '- 字体优先级：%s' % '、'.join(profile.get('font_priority') or []),
              '- 推荐版式：**%s**（%s）' % (rec.get('name') or '—', rec.get('reason') or '—'),
              '- 严格模板模式：HTML 必须加载 `template.css`，构建必须传入同一模板与 `template-lock.json`。',
              '- 完整页面库：共 %d 页；每页文字槽、图片、形状、表格/图表位置写入 `template.json`。' % len(rep.get('slides') or []),
              '- 逐页映射：运行 `map_template_pages.py`；代表页只验证转换，不决定其他页排版。', '']
    lines += ['## 版式明细', '',
              '推荐：**%s**（%s）' % (rec.get('name') or '—', rec.get('reason') or '—'), '',
              '| 版式 | 占位符 | 自带形状 | 全屏遮挡 |', '| --- | --- | --- | --- |']
    for row in rep.get('layout_details') or []:
        shapes = '、'.join(s['name'] for s in row['shapes'] if not s['placeholder']) or '—'
        lines.append('| %s | %d | %s | %s |' % (
            row['name'], len(row['placeholders']), shapes,
            '、'.join(row['full_bleed']) or '—'))
    lines += ['', '## 母版形状', '',
              '| 名称 | 类型 | 文字 | 位置 (EMU) |', '| --- | --- | --- | --- |']
    for s in rep.get('master_shapes') or []:
        lines.append('| %s | %s | %s | %s |' % (
            s['name'], s['type'], '有' if s['has_text'] else '—',
            ', '.join(str(v) for v in s['rect'])))
    lines += ['', '## 怎么继承', '',
              '- **母版 / 版式继承**：`build_deck.py --template 客户模板.pptx --layout "%s"`。'
              '保留母版、版式、主题、logo、页脚；删除模板自带示例页和空占位符。' % (rec.get('name') or '内页'),
              '- 底板走 slide background，所以版式上的 logo/页脚会显示在底板上方。',
              '- 版式里若有铺满全屏的纯色矩形，构建时会自动删除（否则会盖住底板）；'
              '母版里的同类矩形不会被改，请在 PowerPoint 里手动删。',
              '- 版式 logo 与页面内 logo 重复时：`--skip-class brand,logo` 跳过 HTML 里的重复 logo。',
              '- 只想要颜色/字体、不希望沿用版式时，仍按 `style.md` 的 tokens 重建。']
    return '\n'.join(lines) + '\n'


def write_profile(pptx, out):
    rep = extract(Path(pptx))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    from template_assets import extract as extract_assets
    manifest = extract_assets(Path(pptx), out / 'assets')
    asset_map = {item['sha1']: item['path'] for item in manifest.get('assets') or []}
    for slide in rep.get('slides') or []:
        for item in slide.get('decor') or []:
            if item.get('kind') == 'picture':
                item['path'] = asset_map.get(item.get('sha1'))
            if item.get('fill_image_sha1'):
                item['fill_image'] = asset_map.get(item.get('fill_image_sha1'))
    from pptx import Presentation as _Presentation
    prs_for_bg = _Presentation(str(pptx))
    media_dir = out / 'assets' / 'media'
    for slide_json, slide_obj in zip(rep.get('slides') or [], prs_for_bg.slides):
        background = slide_json.get('background') or {}
        if background.get('kind') != 'picture' or not background.get('sha1'):
            continue
        background['path'] = asset_map.get(background['sha1'])
        if background['path']:
            continue
        found = background_blob(slide_obj)
        if not found:
            continue
        sha1, blob, ext = found
        media_dir.mkdir(parents=True, exist_ok=True)
        name = 'bg-%s.%s' % (sha1[:16], ext)
        (media_dir / name).write_bytes(blob)
        background['path'] = 'media/' + name
    rep['asset_manifest'] = 'assets/manifest.json'
    (out / 'template.json').write_text(json.dumps(rep, ensure_ascii=False, indent=2),
                                       encoding='utf-8')
    (out / 'template.css').write_text(template_css(rep), encoding='utf-8')
    lock = {
        'schema_version': 1,
        'source': rep['source'],
        'source_sha256': rep['source_sha256'],
        'recommended_layout': rep['recommended_layout']['name'],
        'slide_size': rep['slide_size'],
        'theme': rep['theme'],
        'visual_profile': rep['visual_profile'],
        'asset_manifest': rep['asset_manifest'],
        'css_file': 'template.css',
        'created_at': datetime.date.today().isoformat(),
        'mode': 'strict-template',
    }
    (out / 'template-lock.json').write_text(json.dumps(lock, ensure_ascii=False, indent=2) + '\n',
                                            encoding='utf-8')
    (out / 'style.md').write_text(markdown(rep), encoding='utf-8')
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description='extract theme colors/fonts/layout names from a .pptx')
    ap.add_argument('pptx')
    ap.add_argument('--out', required=True)
    args = ap.parse_args(argv)

    rep = write_profile(args.pptx, args.out)
    print('saved %s' % (Path(args.out) / 'style.md'))
    print('  accent %s · %d layouts · fonts %s'
          % ((rep['visual_profile']['accents'] or ['—'])[0], len(rep['layouts']),
             '、'.join(rep['visual_profile']['font_priority'][:3]) or '—'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
