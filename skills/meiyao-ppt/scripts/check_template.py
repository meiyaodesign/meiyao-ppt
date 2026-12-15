#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Check strict-template geometry, typography, alpha drift and decoration occlusion."""
import argparse
import hashlib
import json
import math
import re
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn

from pptx_template import read_theme, shape_row
from workflow_state import file_sha256, source_fingerprint

SKILL = Path(__file__).resolve().parent.parent
CLR_MAP = {'bg1': 'lt1', 'tx1': 'dk1', 'bg2': 'lt2', 'tx2': 'dk2'}
REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'


def load_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def css_px(style, name):
    match = re.search(r'(?:^|;)\s*%s\s*:\s*(-?[\d.]+)px' % re.escape(name), style or '')
    return float(match.group(1)) if match else None


def _modifiers(node):
    if node.find(qn('a:srgbClr')) is not None:
        node = node.find(qn('a:srgbClr'))
    elif node.find(qn('a:schemeClr')) is not None:
        node = node.find(qn('a:schemeClr'))
    result = {}
    for key in ('alpha', 'tint', 'shade', 'lumMod', 'lumOff', 'satMod', 'satOff'):
        child = node.find(qn('a:' + key))
        if child is not None:
            try:
                result[key] = int(child.get('val')) / 100000.0
            except (TypeError, ValueError):
                pass
    return result


def _color(node, colors):
    if node is None:
        return None, None
    srgb = node.find(qn('a:srgbClr'))
    scheme = node.find(qn('a:schemeClr'))
    if srgb is not None:
        return '#' + (srgb.get('val') or '').upper(), None
    if scheme is not None:
        name = scheme.get('val')
        raw = (colors or {}).get(CLR_MAP.get(name, name))
        return (raw.upper() if raw.startswith('#') else '#' + raw.upper()) if raw else None, name
    return None, None


def fill_detail(shape, colors=None, fills=None):
    """Read fill kind, colour and every alpha/tint/shade modifier from XML.

    Kept local because Qoder's older pptx_template module only exposes RGB fills.
    """
    element = getattr(shape, '_element', None)
    sp_pr = element.find(qn('p:spPr')) if element is not None else None
    if sp_pr is None:
        sp_pr = getattr(element, 'spPr', None)
    if sp_pr is None:
        return None
    solid = sp_pr.find(qn('a:solidFill'))
    if solid is not None:
        color, scheme = _color(solid, colors)
        if color is None:
            try:
                color = '#' + str(shape.fill.fore_color.rgb).upper()
            except (AttributeError, ValueError, TypeError):
                pass
        # Keep alpha even when a caller did not supply the theme colour map;
        # occlusion detection must not depend on resolving the hue first.
        detail = {'kind': 'solid', 'color': color, 'scheme': scheme}
        detail.update(_modifiers(solid))
        detail.setdefault('alpha', 1.0)
        return detail
    grad = sp_pr.find(qn('a:gradFill'))
    if grad is not None:
        stops = []
        for stop in grad.findall(qn('a:gsLst') + '/' + qn('a:gs')):
            color, scheme = _color(stop, colors)
            try:
                pos = int(stop.get('pos') or 0) / 100000.0
            except ValueError:
                pos = 0.0
            stop_row = {'pos': pos, 'color': color, 'scheme': scheme}
            stop_row.update(_modifiers(stop))
            stops.append(stop_row)
        lin = grad.find(qn('a:lin'))
        try:
            angle = int(lin.get('ang') or 0) / 60000.0 if lin is not None else None
        except ValueError:
            angle = None
        return {'kind': 'gradient', 'stops': stops, 'angle': angle,
                'radial': grad.find(qn('a:path')) is not None}
    blip_fill = sp_pr.find(qn('a:blipFill'))
    if blip_fill is not None:
        blip = blip_fill.find(qn('a:blip'))
        rid = blip.get(REL + 'embed') if blip is not None else None
        sha1 = None
        if rid:
            try:
                sha1 = hashlib.sha1(shape.part.related_part(rid).blob).hexdigest()
            except (KeyError, AttributeError, ValueError):
                pass
        return {'kind': 'picture', 'sha1': sha1}
    if sp_pr.find(qn('a:noFill')) is not None:
        return None
    # Style fillRef fallback: never invent alpha for an implicitly styled fill.
    try:
        if shape.fill.type is not None and str(shape.fill.type).startswith('SOLID'):
            return {'kind': 'solid', 'color': '#' + str(shape.fill.fore_color.rgb).upper(),
                    'scheme': None, 'alpha': 1.0}
    except (AttributeError, ValueError, TypeError):
        pass
    return None


def full_bleed(shape, width, height):
    try:
        return (shape.left is not None and shape.top is not None
                and shape.width and shape.height
                and shape.left <= width * 0.02 and shape.top <= height * 0.02
                and shape.width >= width * 0.96 and shape.height >= height * 0.96)
    except (AttributeError, TypeError, ValueError):
        return False


def custom_path(shape):
    try:
        path = shape._element.find('.//' + qn('a:custGeom') + '//' + qn('a:path'))
    except AttributeError:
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
        pt = node.find(qn('a:pt'))
        if pt is not None:
            points.append([round(int(pt.get('x')) / width, 6),
                           round(int(pt.get('y')) / height, 6)])
    return {'closed': path.find(qn('a:close')) is not None, 'points': points}


def preset_adj(shape):
    try:
        geom = shape._element.find('.//' + qn('a:prstGeom'))
    except AttributeError:
        return None
    if geom is None:
        return None
    for gd in geom.findall('.//' + qn('a:gd')):
        if gd.get('name') == 'adj':
            match = re.search(r'val\s+(\d+)', gd.get('fmla') or '')
            if match:
                return int(match.group(1)) / 100000.0
    return None


def geometry_name(shape):
    try:
        geom = shape._element.find('.//' + qn('a:prstGeom'))
        return geom.get('prst') if geom is not None else 'rect'
    except AttributeError:
        return 'rect'


def _slot_elements(text):
    rows = []
    for match in re.finditer(r'<[^>]*\bdata-template-slot\s*=\s*["\']([^"\']+)["\'][^>]*>', text):
        tag = match.group(0)
        style = re.search(r'\bstyle\s*=\s*["\']([^"\']*)["\']', tag)
        rows.append((match.group(1), style.group(1) if style else ''))
    return rows


def _px_per_pt(profile):
    design = (profile.get('slide_size') or {}).get('design_space') or {}
    value = design.get('px_per_pt')
    if isinstance(value, (int, float)) and value > 0:
        return float(value)
    width = ((profile.get('slide_size') or {}).get('emu') or [0])[0]
    return 1600.0 / (float(width) / 914400.0 * 72.0) if width else 2.0


def _inherited_master_font_pt(source_prs, slot):
    """Resolve inherited font size (pt) from source template's slide master p:txStyles when slot lacks explicit font_size_pt."""
    if source_prs is None:
        return None
    try:
        tx = source_prs.slide_master._element.find(qn('p:txStyles'))
        if tx is None:
            return None
        role = str(slot.get('role') or slot.get('slot_id') or '').lower()
        order = ('titleStyle', 'bodyStyle', 'otherStyle') if 'title' in role else ('bodyStyle', 'otherStyle', 'titleStyle')
        for tag in order:
            node = tx.find(qn('p:' + tag))
            if node is None:
                continue
            lvl1 = node.find(qn('a:lvl1pPr'))
            defr = lvl1.find(qn('a:defRPr')) if lvl1 is not None else None
            sz = defr.get('sz') if defr is not None else None
            if sz and str(sz).isdigit() and int(sz) > 0:
                return int(sz) / 100.0
    except Exception:
        return None
    return None


def template_slot_issues(html_files, map_rows, profile, reason, tolerance, source_prs=None):
    """Require every non-adapted slot, all four box declarations and a font size.

    Adapted modules may move/resize, but each rendered module still has to resolve
    to a source slot and retain (or shrink) its source font size.  A declaration of
    hand authorship never waives missing geometry or typography.
    """
    issues, hand_authored = [], []
    slides = {slide.get('no'): slide for slide in profile.get('slides') or []}
    px_per_pt = _px_per_pt(profile)
    for html in html_files:
        text = html.read_text(encoding='utf-8')
        plan_match = re.search(r'data-plan-no="(\d+)"', text)
        row = map_rows.get(int(plan_match.group(1))) if plan_match else {}
        if 'data-template-custom="true"' in text:
            if not row or row.get('status') != 'template-custom' or not str(row.get('template_custom_reason') or '').strip():
                issues.append('%s 声明了 data-template-custom，但未在 page-map.json 中登记 template-custom 与原因' % html.name)
            continue
        slide_match = re.search(r'data-template-slide="(\d+)"', text)
        if not slide_match:
            continue
        elements = _slot_elements(text)
        rendered = bool(re.search(r'class="[^"]*\btpl-(?:text|shape|pic)\b', text))
        if elements and not rendered:
            hand_authored.append(html.name)
            if not reason.strip():
                issues.append('%s 是手写 HTML（只有槽位标记，没有 .tpl-* 骨架）；'
                              '必须用 render_plan.py --template 渲染，或提供 --hand-authored-reason' % html.name)
        slide = slides.get(int(slide_match.group(1))) or {}
        slots = [slot for slot in slide.get('text_slots') or [] if slot.get('slot_id')]
        by_id = {}
        for sid, style in elements:
            by_id.setdefault(str(sid), []).append(style)
        for sid, styles in by_id.items():
            if len(styles) > 1:
                issues.append('%s 的槽位 %s 重复出现 %d 次' % (html.name, sid, len(styles)))
        adaptation = (row or {}).get('module_adaptation')
        module_sources = {sid.split('__module_', 1)[0] for sid in by_id if '__module_' in sid} if adaptation else set()
        used_module_indices = {}
        for source_sid in module_sources:
            match = re.match(r'^(.*?)(\d+)$', source_sid)
            if match:
                used_module_indices.setdefault(match.group(1), set()).add(int(match.group(2)))

        def unused_source_slot(sid):
            match = re.match(r'^(.*?)(\d+)$', sid)
            return bool(adaptation and match and match.group(1) in used_module_indices
                        and int(match.group(2)) not in used_module_indices[match.group(1)])

        if adaptation:
            module_indices = set()
            for sid in by_id:
                if '__module_' in sid:
                    try:
                        module_indices.add(int(sid.rsplit('__module_', 1)[1]))
                    except ValueError:
                        issues.append('%s 的适配槽位 %s 缺少有效模块编号' % (html.name, sid))
            target_modules = adaptation.get('target_modules')
            expected_indices = set(range(1, int(target_modules) + 1)) \
                if isinstance(target_modules, int) and target_modules > 0 else set()
            if module_indices != expected_indices:
                issues.append('%s 的适配模块不完整：期望编号 %s，实际 %s'
                              % (html.name, sorted(expected_indices), sorted(module_indices)))
        region = adaptation.get('region') if adaptation else None
        if adaptation and isinstance(region, list) and len(region) == 4:
            rx, ry, rw, rh = [float(value) for value in region]
            expected = []
            for slot in slots:
                rect = slot.get('rect') or [0, 0, 0, 0]
                inside = (float(rect[0]) >= rx - tolerance and float(rect[1]) >= ry - tolerance
                          and float(rect[0]) + float(rect[2]) <= rx + rw + tolerance
                          and float(rect[1]) + float(rect[3]) <= ry + rh + tolerance)
                if not inside:
                    expected.append(slot)
        else:
            expected = list(slots)
        expected_ids = {str(slot['slot_id']) for slot in expected}
        for slot in slots:
            sid = str(slot['slot_id'])
            source_size = slot.get('font_size_pt')
            if not isinstance(source_size, (int, float)) or source_size <= 0:
                source_size = _inherited_master_font_pt(source_prs, slot)
            if not isinstance(source_size, (int, float)) or source_size <= 0:
                issues.append('%s 的模板槽位 %s 缺少有效字号，无法继续检查' % (html.name, sid))
            if adaptation and (sid in module_sources or unused_source_slot(sid)):
                continue
            styles = by_id.get(sid)
            if not styles:
                issues.append('%s 缺少模板槽位 %s' % (html.name, sid))
                continue
            style = styles[0]
            rect = slot.get('rect') or [0, 0, 0, 0]
            for index, name in enumerate(('left', 'top', 'width', 'height')):
                value = css_px(style, name)
                if value is None or not math.isfinite(value):
                    issues.append('%s 的槽位 %s 缺少有效的 %s 几何声明' % (html.name, sid, name))
                elif abs(value - float(rect[index])) > tolerance:
                    issues.append('%s 的 %s 位 %s=%.1fpx 与模板 %.1fpx 相差超过 %dpx'
                                  % (html.name, sid, name, value, float(rect[index]), tolerance))
        for sid, styles in by_id.items():
            style = styles[0]
            if adaptation and '__module_' in sid:
                source_sid = sid.split('__module_', 1)[0]
                slot = next((s for s in slots if str(s.get('slot_id')) == source_sid), None)
                if slot is None:
                    issues.append('%s 的适配槽位 %s 没有源槽位' % (html.name, sid))
                    continue
                region = adaptation.get('region') or [0, 0, 1600, 900]
                values = [css_px(style, name) for name in ('left', 'top', 'width', 'height')]
                if any(value is None or not math.isfinite(value) for value in values):
                    issues.append('%s 的适配槽位 %s 缺少有效几何声明' % (html.name, sid))
                else:
                    left, top, width, height = values
                    if (width <= 0 or height <= 0 or left < region[0] - tolerance
                            or top < region[1] - tolerance
                            or left + width > region[0] + region[2] + tolerance
                            or top + height > region[1] + region[3] + tolerance):
                        issues.append('%s 的适配槽位 %s 超出模块适配区域或尺寸无效' % (html.name, sid))
            else:
                if sid not in expected_ids:
                    issues.append('%s 出现未登记的模板槽位 %s' % (html.name, sid))
                    continue
                slot = next(s for s in expected if str(s['slot_id']) == sid)
            source_size = slot.get('font_size_pt')
            if not isinstance(source_size, (int, float)) or source_size <= 0:
                source_size = _inherited_master_font_pt(source_prs, slot)
            actual_size = css_px(style, 'font-size')
            if not isinstance(source_size, (int, float)) or source_size <= 0:
                continue  # already reported above
            if actual_size is None or not math.isfinite(actual_size) or actual_size <= 0:
                issues.append('%s 的槽位 %s 缺少有效 font-size，不能继续' % (html.name, sid))
            elif actual_size > source_size * px_per_pt + 0.5:
                issues.append('%s 的槽位 %s 字号 %.1fpx 超过模板 %.1fpx'
                              % (html.name, sid, actual_size, source_size * px_per_pt))
    return issues, hand_authored


def _norm_override_colors(raw):
    out = {}
    for k, v in (raw or {}).items():
        val = str(v or '').strip().lstrip('#').upper()
        if re.fullmatch(r'[0-9A-F]{6}', val):
            out[str(k).strip()] = '#' + val
    return out


def check(deck, src, pptx, visual_note='', final=False, hand_authored_reason='',
          tolerance=16.0, bleed_photo_reason='', theme_override_colors=None):
    deck, src, pptx = Path(deck), Path(src), Path(pptx)
    if final and src.resolve() != (deck / 'slides').resolve():
        raise SystemExit('--final 必须针对 %s 的全套源文件' % (deck / 'slides'))
    from workflow_state import require_outline, require_design_entry, require_reference_review
    require_outline(deck, optional=True)
    design_entry = require_design_entry(deck, optional=True) or {}
    require_reference_review(deck, optional=True)
    issues, checks = [], []
    selection_path = deck / 'template-selection.json'
    if not selection_path.exists():
        raise SystemExit('没有 template-selection.json；非模板项目无需运行此检查')
    selection = load_json(selection_path)
    if selection.get('mode') != 'template':
        raise SystemExit('当前项目不是内置模板模式')
    lock_path, profile_path, css_path = (deck / 'template/template-lock.json',
                                         deck / 'template/template.json',
                                         deck / 'template/template.css')
    for path in (lock_path, profile_path, css_path):
        if not path.exists():
            raise SystemExit('缺少严格模板文件：' + str(path))
    lock, profile = load_json(lock_path), load_json(profile_path)
    template_css = css_path.read_text(encoding='utf-8').strip()
    source = SKILL / selection['template']['path']
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    checks.append(('模板文件哈希', source_hash == lock.get('source_sha256') == profile.get('source_sha256')))
    if not checks[-1][1]:
        issues.append('模板文件、template.json 与 template-lock.json 哈希不一致')

    html_files = sorted(src.glob('*.html'))
    if not html_files:
        issues.append('没有可检查的 HTML 源页')
    rendered_css_path = src / 'style.css'
    rendered_css = rendered_css_path.read_text(encoding='utf-8') if rendered_css_path.exists() else ''
    css_ok = 'template-profile: strict' in rendered_css and template_css in rendered_css
    checks.append(('模板 CSS 完整应用', css_ok))
    if not css_ok:
        issues.append('渲染 style.css 没有完整包含 template/template.css')
    for html in html_files:
        if 'name="template-profile"' not in html.read_text(encoding='utf-8') or source_hash not in html.read_text(encoding='utf-8'):
            issues.append('%s 缺少模板 profile 标记' % html.name)
    checks.append(('每页模板标记', bool(html_files) and all(
        'name="template-profile"' in p.read_text(encoding='utf-8') and source_hash in p.read_text(encoding='utf-8')
        for p in html_files)))

    map_path = deck / 'template/page-map.json'
    page_map = load_json(map_path) if map_path.exists() else {}
    map_rows = {row.get('page_no'): row for row in page_map.get('pages') or []}
    map_ok = page_map.get('status') == 'mapped' and page_map.get('template_sha256') == source_hash
    checks.append(('完整页面库映射', map_ok))
    if not map_ok:
        issues.append('template/page-map.json 缺失、未完成或哈希不一致')
    mapping_ok = bool(html_files)
    custom_shell_pages = []
    for html in html_files:
        text = html.read_text(encoding='utf-8')
        plan_match, slide_match = re.search(r'data-plan-no="(\d+)"', text), re.search(r'data-template-slide="(\d+)"', text)
        if 'data-template-custom="true"' in text:
            if not plan_match:
                mapping_ok = False
                issues.append('%s 声明了 data-template-custom，但缺少 data-plan-no' % html.name)
                continue
            row = map_rows.get(int(plan_match.group(1)))
            if not row or row.get('status') != 'template-custom':
                mapping_ok = False
                issues.append('%s 未在 page-map.json 中登记为 template-custom' % html.name)
                continue
            custom_shell_pages.append({'page': html.name, 'page_no': int(plan_match.group(1)),
                                       'reason': row.get('template_custom_reason') or ''})
            continue
        if not plan_match or not slide_match:
            mapping_ok = False
            issues.append('%s 缺少 data-plan-no 或 data-template-slide' % html.name)
            continue
        row = map_rows.get(int(plan_match.group(1)))
        if not row or row.get('template_slide') != int(slide_match.group(1)):
            mapping_ok = False
            issues.append('%s 的模板页映射与 page-map.json 不一致' % html.name)
        audit = (row or {}).get('module_adaptation')
        adaptation_match = re.search(r'data-template-adaptation="([a-f0-9]{64})"', text)
        if audit or adaptation_match:
            if not audit or not adaptation_match or adaptation_match.group(1) != audit.get('sha256'):
                mapping_ok = False
                issues.append('%s 的模块适配与 page-map.json 不一致' % html.name)
    if page_map.get('ratio_issues'):
        mapping_ok = False
        issues.extend(page_map.get('ratio_issues') or [])
    checks.append(('逐页骨架一致', mapping_ok))

    source_prs = Presentation(str(source))
    slot_issues, hand_authored = template_slot_issues(
        html_files, map_rows, profile, hand_authored_reason, tolerance, source_prs=source_prs)
    issues.extend(slot_issues)
    checks.append(('模板槽位几何与字号', not slot_issues))
    checks.append(('手写页面已声明', not hand_authored or bool(hand_authored_reason.strip())))

    prs = Presentation(str(pptx))
    expected_layout = lock.get('recommended_layout')
    layouts = [slide.slide_layout.name for slide in prs.slides]
    layout_ok = bool(layouts) and all(name == expected_layout for name in layouts)
    checks.append(('锁定版式', layout_ok))
    if not layout_ok:
        issues.append('PPTX 版式不是锁定的「%s」：%s' % (expected_layout, '、'.join(sorted(set(layouts)))))
    checks.append(('HTML / PPTX 页数', bool(html_files) and len(html_files) == len(prs.slides)))
    if len(html_files) != len(prs.slides):
        issues.append('HTML 与 PPTX 页数不一致')

    source_theme, output_theme = read_theme(source), read_theme(pptx)
    declared_override = selection.get('theme_override') if isinstance(selection.get('theme_override'), dict) else {}
    override_colors = _norm_override_colors(declared_override.get('colors'))
    override_colors.update(_norm_override_colors(theme_override_colors))
    expected_theme_colors = dict(source_theme.get('colors') or {})
    expected_theme_colors.update(override_colors)
    theme_ok = expected_theme_colors == output_theme.get('colors') \
        and source_theme.get('fonts') == output_theme.get('fonts')
    checks.append(('主题色与字体继承' + ('（含已声明换肤）' if override_colors else ''), theme_ok))
    if not theme_ok:
        issues.append('输出 PPTX 的主题色或字体与模板不一致')

    source_layout = next((item for item in source_prs.slide_layouts if item.name == expected_layout), None)
    actual_layout = prs.slides[0].slide_layout if len(prs.slides) else None
    output_colors = output_theme.get('colors') or {}
    source_colors = source_theme.get('colors') or {}
    if source_layout is None or actual_layout is None:
        decor_ok = False
        decor_diff = '找不到锁定的源版式或实际输出版式'
    else:
        source_decor = decor_signature(source_layout, source_colors,
                                       width=source_prs.slide_width, height=source_prs.slide_height)
        output_decor = decor_signature(actual_layout, output_colors,
                                       width=prs.slide_width, height=prs.slide_height)
        decor_ok = source_decor == output_decor
        decor_diff = decor_delta(source_decor, output_decor)
    checks.append(('实际锁定版式装饰形状/颜色/透明度保留', decor_ok))
    if not decor_ok:
        issues.append('输出 PPTX 的实际版式装饰与模板不一致：%s' % decor_diff)

    plate_issues = baked_plate_issues(prs, output_colors)
    allow_plate = bool(bleed_photo_reason.strip())
    checks.append(('实际版式装饰未被整幅图覆盖', not plate_issues or allow_plate))
    if plate_issues and not allow_plate:
        issues.extend(plate_issues)

    source_master = [shape_row(shape) for shape in source_prs.slide_master.shapes]
    output_master = [shape_row(shape) for shape in prs.slide_master.shapes]
    master_ok = [(item['name'], item['type'], item['rect']) for item in source_master] == \
                [(item['name'], item['type'], item['rect']) for item in output_master]
    checks.append(('母版形状保留', master_ok))
    if not master_ok:
        issues.append('输出 PPTX 的母版形状与模板不一致')

    policy = load_json(deck / 'image-policy.json') if (deck / 'image-policy.json').exists() else {}
    if policy.get('template_image_policy') == 'reuse-template-images':
        manifest_path = next(
            (p for p in (deck / 'template-assets/manifest.json', deck / 'template/assets/manifest.json') if p.exists()),
            None,
        )
        manifest = load_json(manifest_path) if manifest_path else {}
        reusable_names = set()
        reusable_hashes = set()
        for item in manifest.get('assets') or []:
            if item.get('reusable', True):
                rel = str(item.get('path') or '')
                if rel:
                    reusable_names.add(Path(rel).name)
                    if manifest_path:
                        cand = (manifest_path.parent / rel).resolve()
                        if not cand.is_file():
                            cand = (deck / rel).resolve()
                        if cand.is_file():
                            reusable_hashes.add(file_sha256(cand))
                if item.get('sha256'):
                    reusable_hashes.add(str(item['sha256']))
        # Also include image blobs embedded in the source template PPTX itself
        for part in source_prs.part.package.iter_parts():
            if str(part.partname).startswith('/ppt/media/'):
                reusable_hashes.add(hashlib.sha256(part.blob).hexdigest())
        # Collect content SHA-256s actually used in output PPTX media + HTML-referenced image files
        used_hashes = set()
        for part in prs.part.package.iter_parts():
            if str(part.partname).startswith('/ppt/media/'):
                used_hashes.add(hashlib.sha256(part.blob).hexdigest())
        for hf in html_files:
            htxt = hf.read_text(encoding='utf-8')
            for ref in re.findall(r'(?:src|url)\s*[=(]\s*["\']?([^"\')\s>]+)', htxt):
                if ref.startswith(('http://', 'https://', 'data:')):
                    continue
                cand = (hf.parent / ref).resolve()
                if cand.is_file():
                    used_hashes.add(file_sha256(cand))
        media_names = {path.name for path in (src / 'media').glob('*')} if (src / 'media').exists() else set()
        asset_ok = bool(reusable_hashes & used_hashes) or bool(reusable_names & media_names)
        checks.append(('沿用模板图片', asset_ok))
        if not asset_ok:
            issues.append('图片策略为沿用模板图，但代表页/终稿没有复用来自模板的内容素材（按内容 SHA-256 核对）')

    checks.append(('模板与代表页并排目检', bool(visual_note.strip())))
    if not visual_note.strip():
        issues.append('缺少模板参考页与代表页的并排目检记录；请用 --visual-note 写明实际差异与结论')
    return {
        'schema_version': 2, 'status': 'passed' if not issues else 'failed',
        'scope': 'final' if final else 'representative', 'deck': str(deck.resolve()),
        'src': str(src.resolve()), 'src_sha256': source_fingerprint(src),
        'pptx': str(pptx.resolve()), 'pptx_sha256': file_sha256(pptx),
        'task_type': design_entry.get('task_type', 'generate'),
        'template': selection['template']['name'], 'template_id': selection['template']['id'],
        'source_sha256': source_hash, 'expected_layout': expected_layout,
        'actual_layouts': sorted(set(layouts)),
        'decor_layout': actual_layout.name if actual_layout is not None else None,
        'checks': [{'name': name, 'passed': ok} for name, ok in checks],
        'visual_note': visual_note.strip(), 'hand_authored_pages': hand_authored,
        'hand_authored_reason': hand_authored_reason.strip(),
        'bleed_photo_reason': bleed_photo_reason.strip(),
        'theme_override': override_colors,
        'template_custom_pages': custom_shell_pages,
        'module_adaptations': [{'page_no': row['page_no'], **row['module_adaptation']}
                               for row in map_rows.values() if row.get('module_adaptation')],
        'issues': issues,
        'note': '通过表示严格模板的 CSS、槽位几何/字号、实际锁定版式 alpha、母版与素材链路一致；'
                '视觉相似度仍需人工并排判断。',
    }


def markdown(report):
    lines = ['# 模板遵循度检查', '', '状态：**%s**' % report['status'],
             '模板：**%s**（%s）' % (report['template'], report['template_id']),
             '锁定版式：`%s` · 装饰检查版式：`%s`' % (report['expected_layout'], report['decor_layout']), '',
             '| 检查 | 结果 |', '| --- | --- |']
    for item in report['checks']:
        lines.append('| %s | %s |' % (item['name'], '通过' if item['passed'] else '未通过'))
    if report['visual_note']:
        lines += ['', '## 并排目检记录', '', report['visual_note']]
    if report['issues']:
        lines += ['', '## 未通过', ''] + ['- ' + item for item in report['issues']]
    lines += ['', '> 模板遵循度不是审美评分；用户确认的代表页仍应与模板参考页实际并排查看。', '']
    return '\n'.join(lines)


def decor_signature(layout, colors, fills=None, width=None, height=None):
    rows = []
    for shape in layout.shapes:
        if (width and height and str(shape.shape_type).startswith('PICTURE')
                and full_bleed(shape, width, height)):
            continue  # full-bleed content photo may legitimately change
        rows.append({
            'name': shape.name, 'type': str(shape.shape_type),
            'rect': [shape.left, shape.top, shape.width, shape.height],
            'geometry': 'custGeom' if custom_path(shape) else geometry_name(shape),
            'path': custom_path(shape), 'adj': preset_adj(shape),
            'rotation': float(shape.rotation or 0), 'fill': fill_detail(shape, colors),
        })
    return rows


def decor_delta(expected, actual):
    if len(expected) != len(actual):
        return '形状数量 %d → %d' % (len(expected), len(actual))
    for before, after in zip(expected, actual):
        diff = [key for key in before if before[key] != after.get(key)]
        if diff:
            return '「%s」的 %s 从 %s 变成 %s' % (
                before['name'], '、'.join(diff), {key: before[key] for key in diff},
                {key: after.get(key) for key in diff})
    return '顺序或数量不同'


def baked_plate_issues(prs, colors=None, fills=None, allow=False):
    """Reject opaque full-slide pictures above each slide's actual layout decor."""
    if allow:
        return []
    issues = []
    width, height = prs.slide_width, prs.slide_height
    for index, slide in enumerate(prs.slides, 1):
        decor = []
        for shape in slide.slide_layout.shapes:
            detail = fill_detail(shape, colors) or {}
            if detail.get('kind') == 'solid' and detail.get('alpha', 1.0) < 0.999:
                decor.append(shape.name)
        if not decor:
            continue
        for shape in slide.shapes:
            if str(shape.shape_type).startswith('PICTURE') and full_bleed(shape, width, height):
                issues.append('第 %d 页用整幅图片「%s」盖住了实际版式「%s」的半透明装饰（%s）。'
                              '请保留版式形状，把照片放到 p:bg，不要烘焙成不透明底图。'
                              % (index, shape.name, slide.slide_layout.name, '、'.join(decor)))
    return issues


def main(argv=None):
    ap = argparse.ArgumentParser(description='verify strict template adherence')
    ap.add_argument('--deck', required=True)
    ap.add_argument('--src', required=True)
    ap.add_argument('--pptx', required=True)
    ap.add_argument('--hand-authored-reason', default='')
    ap.add_argument('--geometry-tolerance', type=float, default=16.0)
    ap.add_argument('--visual-note', default='')
    ap.add_argument('--bleed-photo-reason', default='',
                    help='确有设计意图要整幅照片盖住版式装饰时说明原因')
    ap.add_argument('--theme-override', action='append', default=[],
                    help='用户要求模板换肤时声明的主题色覆盖，例如 --theme-override accent1=#FF6A1A')
    ap.add_argument('--final', action='store_true')
    ap.add_argument('--out-json', default='')
    ap.add_argument('--out-md', default='')
    args = ap.parse_args(argv)
    if args.geometry_tolerance < 0:
        ap.error('--geometry-tolerance 不能为负数')
    cli_override = {}
    for item in args.theme_override or []:
        if '=' not in item:
            ap.error('--theme-override 格式应为 slot=#HEX，例如 accent1=#FF6A1A')
        k, v = item.split('=', 1)
        cli_override[k.strip()] = v.strip()
    report = check(args.deck, args.src, args.pptx, args.visual_note, final=args.final,
                   hand_authored_reason=args.hand_authored_reason,
                   tolerance=args.geometry_tolerance, bleed_photo_reason=args.bleed_photo_reason,
                   theme_override_colors=cli_override)
    default_dir = Path(args.deck) / 'build'
    out_json = args.out_json or str(default_dir / ('final-template-adherence.json' if args.final
                                                   else 'template-adherence.json'))
    out_md = args.out_md or str(default_dir / ('final-template-adherence.md' if args.final
                                               else 'template-adherence.md'))
    for target, payload in ((out_json, json.dumps(report, ensure_ascii=False, indent=2) + '\n'),
                            (out_md, markdown(report))):
        path = Path(target)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload, encoding='utf-8')
        print('saved %s' % path)
    print(markdown(report))
    return 0 if report['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
