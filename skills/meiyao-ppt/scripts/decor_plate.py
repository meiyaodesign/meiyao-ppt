#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Rebuild inherited PPTX decoration as an explicit SVG/JSON contract.

Master -> layout -> slide paint order, solid colours, alpha, custom paths and
preset adjustments come from DrawingML, never from guessed values.  Unsupported
fills/geometry are omitted from the SVG but recorded in decor.json; an incomplete
rebuild exits non-zero instead of claiming success.
"""
import argparse
import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn

from pptx_template import read_theme

DESIGN_W, DESIGN_H = 1600.0, 900.0
REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
CLR_MAP = {'bg1': 'lt1', 'tx1': 'dk1', 'bg2': 'lt2', 'tx2': 'dk2'}


def _pct(node, tag):
    child = node.find(qn(tag)) if node is not None else None
    if child is None:
        return None
    try:
        return int(child.get('val')) / 100000.0
    except (TypeError, ValueError):
        return None


def node_color(node, colors):
    """Return (hex, scheme, alpha, modifiers) from a colour or fill container."""
    if node is None:
        return None, None, 1.0, {}
    target = node if node.tag in (qn('a:srgbClr'), qn('a:schemeClr')) else None
    if target is None:
        target = node.find(qn('a:srgbClr'))
    if target is None:
        target = node.find(qn('a:schemeClr'))
    name = scheme = None
    if target is not None and target.tag == qn('a:srgbClr'):
        name = '#' + (target.get('val') or '').upper()
    elif target is not None:
        scheme = target.get('val')
        raw = (colors or {}).get(CLR_MAP.get(scheme, scheme))
        if raw:
            name = raw.upper() if raw.startswith('#') else '#' + raw.upper()
    modifiers = {key: _pct(target, 'a:' + key) for key in
                 ('tint', 'shade', 'lumMod', 'lumOff', 'satMod', 'satOff')}
    modifiers = {key: value for key, value in modifiers.items() if value is not None}
    alpha = _pct(target, 'a:alpha')
    return name, scheme, alpha if alpha is not None else 1.0, modifiers


def _picture_sha1(shape):
    try:
        return hashlib.sha1(shape.image.blob).hexdigest()
    except Exception:  # noqa: BLE001 - malformed/unsupported relationship
        return None


def fill_of(shape, colors):
    element = shape._element
    sp_pr = element.find(qn('p:spPr'))
    if sp_pr is None:
        sp_pr = getattr(element, 'spPr', None)
    if sp_pr is None:
        return None
    solid = sp_pr.find(qn('a:solidFill'))
    if solid is not None:
        name, scheme, alpha, modifiers = node_color(solid, colors)
        return {'kind': 'solid', 'color': name, 'scheme': scheme,
                'alpha': alpha, 'modifiers': modifiers}
    grad = sp_pr.find(qn('a:gradFill'))
    if grad is not None:
        stops = []
        for stop in grad.findall(qn('a:gsLst') + '/' + qn('a:gs')):
            name, scheme, alpha, modifiers = node_color(stop, colors)
            try:
                pos = int(stop.get('pos') or 0) / 100000.0
            except ValueError:
                pos = 0.0
            stops.append({'pos': pos, 'color': name, 'scheme': scheme,
                          'alpha': alpha, 'modifiers': modifiers})
        lin = grad.find(qn('a:lin'))
        angle = None
        if lin is not None:
            try:
                angle = int(lin.get('ang') or 0) / 60000.0
            except ValueError:
                pass
        return {'kind': 'gradient', 'stops': stops, 'angle': angle,
                'radial': grad.find(qn('a:path')) is not None}
    blip_fill = sp_pr.find(qn('a:blipFill'))
    if blip_fill is not None:
        return {'kind': 'picture', 'sha1': _picture_sha1(shape)}
    return None


def geometry_of(shape):
    element = shape._element
    custom = element.find('.//' + qn('a:custGeom'))
    if custom is not None:
        path = custom.find('.//' + qn('a:path'))
        if path is not None:
            try:
                w, h = float(path.get('w') or 0), float(path.get('h') or 0)
            except ValueError:
                w = h = 0
            points = []
            if w and h:
                for node in path:
                    pt = node.find(qn('a:pt'))
                    if pt is not None:
                        points.append([round(int(pt.get('x')) / w, 6),
                                       round(int(pt.get('y')) / h, 6)])
            return 'custGeom', {'closed': path.find(qn('a:close')) is not None,
                                'points': points}, None
    preset = element.find('.//' + qn('a:prstGeom'))
    if preset is not None:
        adj = None
        for gd in preset.findall('.//' + qn('a:gd')):
            if gd.get('name') == 'adj':
                import re
                match = re.search(r'val\s+(\d+)', gd.get('fmla') or '')
                if match:
                    adj = int(match.group(1)) / 100000.0
        return preset.get('prst'), None, adj
    return 'rect', None, None


def walk(shapes, depth=0):
    for z, shape in enumerate(shapes):
        yield shape, z, depth
        if str(shape.shape_type).startswith('GROUP'):
            yield from walk(shape.shapes, depth + 1)


def shape_row(shape, layer, z, colors):
    left, top, width, height = shape.left, shape.top, shape.width, shape.height
    geom, path, adj = geometry_of(shape)
    xfrm = shape._element.find('.//' + qn('a:xfrm'))
    is_picture = str(shape.shape_type).startswith('PICTURE')
    row = {
        'layer': layer, 'z': z, 'name': shape.name, 'type': str(shape.shape_type),
        'rect_emu': [left, top, width, height], 'geometry': geom, 'path': path, 'adj': adj,
        'rotation': float(getattr(shape, 'rotation', 0) or 0),
        'flip_h': bool(xfrm is not None and xfrm.get('flipH') in ('1', 'true')),
        'flip_v': bool(xfrm is not None and xfrm.get('flipV') in ('1', 'true')),
        'fill': fill_of(shape, colors),
        'image_sha1': _picture_sha1(shape) if is_picture else None,
        'image': shape.image.blob if is_picture else None,
    }
    return row


def background_of(holder, colors):
    chain = [holder]
    if getattr(holder, 'slide_layout', None) is not None:
        chain.extend((holder.slide_layout, holder.slide_layout.slide_master))
    elif getattr(holder, 'slide_master', None) is not None:
        chain.append(holder.slide_master)
    for part in chain:
        bg = part._element.find(qn('p:cSld') + '/' + qn('p:bg'))
        if bg is None:
            continue
        blip_fill = bg.find('.//' + qn('a:blipFill'))
        if blip_fill is not None:
            blip = blip_fill.find(qn('a:blip'))
            rid = blip.get(REL + 'embed') if blip is not None else None
            sha1 = None
            if rid:
                try:
                    sha1 = hashlib.sha1(part.part.related_part(rid).blob).hexdigest()
                except (KeyError, AttributeError, ValueError):
                    pass
            return {'kind': 'picture', 'sha1': sha1}
        grad = bg.find('.//' + qn('a:gradFill'))
        if grad is not None:
            return {'kind': 'gradient', 'xml': _xml_string(grad)}
        solid = bg.find('.//' + qn('a:solidFill'))
        if solid is not None:
            name, scheme, alpha, modifiers = node_color(solid, colors)
            return {'kind': 'solid', 'color': name, 'scheme': scheme,
                    'alpha': alpha, 'modifiers': modifiers}
    return None


def _xml_string(node):
    from lxml import etree
    return etree.tostring(node, encoding='unicode')


def file_record(path):
    path = Path(path).resolve()
    return {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def collect(prs, slide_no=None, layout_name=None, colors=None):
    if bool(slide_no) == bool(layout_name):
        raise SystemExit('需要且只能提供 --slide 或 --layout')
    if slide_no:
        if not 1 <= slide_no <= len(prs.slides):
            raise SystemExit('幻灯片页码超出范围')
        slide = list(prs.slides)[slide_no - 1]
        layout = slide.slide_layout
    else:
        slide = None
        layout = next((item for item in prs.slide_layouts if item.name == layout_name), None)
        if layout is None:
            raise SystemExit('找不到版式：' + layout_name)
    rows, groups = [], []
    for layer, shapes in (('master', layout.slide_master.shapes), ('layout', layout.shapes),
                          ('slide', slide.shapes if slide is not None else [])):
        for shape, z, depth in walk(shapes):
            if depth:
                continue
            if str(shape.shape_type).startswith('GROUP'):
                groups.append({'layer': layer, 'name': shape.name,
                               'reason': '组合形状的子图层变换未重建'})
                continue
            rows.append(shape_row(shape, layer, z, colors or {}))
    return {
        'size_emu': [prs.slide_width, prs.slide_height],
        'layout': layout.name,
        'background': background_of(slide if slide is not None else layout, colors),
        'shapes': rows,
        'unsupported_groups': groups,
    }


def to_px(value, total_emu, total_px):
    return 0.0 if value is None else value * total_px / total_emu


def rect_px(row, total_w, total_h):
    x, y, w, h = row['rect_emu']
    if None in (x, y, w, h) or total_w <= 0 or total_h <= 0:
        return None
    return (to_px(x, total_w, DESIGN_W), to_px(y, total_h, DESIGN_H),
            to_px(w, total_w, DESIGN_W), to_px(h, total_h, DESIGN_H))


def polygon(row, total_w, total_h):
    rect = rect_px(row, total_w, total_h)
    if rect is None:
        return None
    x, y, w, h = rect
    if row['geometry'] == 'custGeom' and row.get('path'):
        pts = [[x + u * w, y + v * h] for u, v in row['path']['points']]
    elif row['geometry'] == 'parallelogram':
        adj = 0.25 if row.get('adj') is None else row['adj']
        d = adj * min(w, h)
        pts = [[x, y + h], [x + d, y], [x + w, y], [x + w - d, y + h]]
        if row.get('flip_h'):
            pts = [[2 * x + w - px, py] for px, py in pts]
    elif row['geometry'] in ('rect', 'roundRect'):
        pts = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
    else:
        return None
    if row.get('flip_v'):
        pts = [[px, 2 * y + h - py] for px, py in pts]
    return pts


def _limitation(row, reason, kind='shape'):
    return {'layer': row.get('layer'), 'name': row.get('name'), 'kind': kind,
            'fill_kind': (row.get('fill') or {}).get('kind'), 'reason': reason}


def build_svg(deck, prs=None, base_png=None):
    total_w, total_h = deck['size_emu']
    skipped = list(deck.get('unsupported_groups') or [])
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{DESIGN_W:.0f}" '
             f'height="{DESIGN_H:.0f}" viewBox="0 0 {DESIGN_W:.0f} {DESIGN_H:.0f}">']
    bg = deck.get('background') or {}
    if base_png:
        data = base64.b64encode(Path(base_png).read_bytes()).decode()
        mime = 'image/png' if str(base_png).lower().endswith('.png') else 'image/jpeg'
        parts.append(f'<image x="0" y="0" width="{DESIGN_W:.0f}" height="{DESIGN_H:.0f}" '
                     f'preserveAspectRatio="none" href="data:{mime};base64,{data}"/>')
    elif bg.get('kind') == 'solid' and bg.get('color'):
        if bg.get('modifiers'):
            skipped.append({'name': 'background', 'kind': 'background',
                            'reason': '背景色包含 tint/shade/lum/sat 修饰，未近似'})
        else:
            alpha = bg.get('alpha', 1.0)
            parts.append(f'<rect width="100%" height="100%" fill="{bg["color"]}" '
                         f'fill-opacity="{alpha:.4f}"/>')
    elif bg:
        skipped.append({'name': 'background', 'kind': 'background',
                        'fill_kind': bg.get('kind'),
                        'reason': '渐变或图片背景未重建；请用 --base 提供底部图片'})
    for row in deck['shapes']:
        fill = row.get('fill') or {}
        transform = ''
        rect = rect_px(row, total_w, total_h)
        if rect and row.get('rotation'):
            x, y, w, h = rect
            transform = (f' transform="rotate({row["rotation"]:.3f} '
                         f'{x + w / 2:.2f} {y + h / 2:.2f})"')
        if row['type'].startswith('PICTURE') and row.get('image'):
            if row.get('rotation') or row.get('flip_h') or row.get('flip_v'):
                skipped.append(_limitation(row, '图片旋转/翻转未重建'))
            x, y, w, h = rect
            mime = 'image/jpeg' if row['image'][:2] == b'\xff\xd8' else 'image/png'
            data = base64.b64encode(row['image']).decode()
            parts.append(f'<image x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" '
                         f'preserveAspectRatio="none"{transform} href="data:{mime};base64,{data}"/>')
            continue
        if fill.get('kind') in ('gradient', 'picture'):
            skipped.append(_limitation(row, '%s 填充未重建；请保留原生 PPTX 形状或人工处理'
                                       % fill['kind']))
            continue
        color = fill.get('color') if fill.get('kind') == 'solid' else None
        if not color:
            if fill:
                skipped.append(_limitation(row, '主题色无法解析，未使用猜测颜色'))
            continue
        if fill.get('modifiers'):
            skipped.append(_limitation(row, '纯色包含 tint/shade/lum/sat 修饰，未近似'))
            continue
        if row['geometry'] == 'ellipse' and rect:
            x, y, w, h = rect
            body = (f'<ellipse cx="{x + w / 2:.2f}" cy="{y + h / 2:.2f}" '
                    f'rx="{w / 2:.2f}" ry="{h / 2:.2f}"')
        else:
            pts = polygon(row, total_w, total_h)
            if not pts:
                skipped.append(_limitation(row, '几何 %s 未重建' % row['geometry']))
                continue
            body = '<polygon points="%s"' % ' '.join(f'{px:.2f},{py:.2f}' for px, py in pts)
        alpha = fill.get('alpha', 1.0)
        parts.append(body + f' fill="{color}" fill-opacity="{alpha:.4f}"{transform}/>')
    parts.append('</svg>')
    return ''.join(parts), skipped


def render_png(svg_path, out_png):
    from platform_compat import file_url, find_chrome
    chrome = find_chrome(required=False)
    if not chrome:
        return False, '没有找到 Chrome/Chromium'
    html = svg_path.with_suffix('.html')
    html.write_text('<!doctype html><style>html,body{margin:0;padding:0;overflow:hidden}'
                    '</style><img src="%s" width="1600" height="900">' % svg_path.name,
                    encoding='utf-8')
    try:
        result = subprocess.run([chrome, '--headless=new', '--disable-gpu', '--hide-scrollbars',
                                 '--allow-file-access-from-files', '--window-size=1600,900',
                                 '--screenshot=' + str(out_png), file_url(html)],
                                capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    if result.returncode or not Path(out_png).is_file():
        return False, (result.stderr or '浏览器未生成 PNG').strip()
    return True, ''


def main(argv=None):
    ap = argparse.ArgumentParser(description='按 PPTX 自身属性重建继承装饰（不猜测颜色/坐标）')
    ap.add_argument('pptx')
    ap.add_argument('--slide', type=int)
    ap.add_argument('--layout')
    ap.add_argument('--out', required=True)
    ap.add_argument('--base', help='底部照片（替代未重建的图片背景）')
    ap.add_argument('--png', action='store_true', help='用无头 Chrome 出 1600x900 PNG')
    args = ap.parse_args(argv)
    source = Path(args.pptx).resolve()
    if args.base and not Path(args.base).is_file():
        raise SystemExit('底部图片不存在：' + args.base)
    prs = Presentation(str(source))
    colors = read_theme(source).get('colors') or {}
    deck = collect(prs, args.slide, args.layout, colors)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    svg, skipped = build_svg(deck, prs, args.base)
    svg_path = out / 'decor.svg'
    svg_path.write_text(svg, encoding='utf-8')
    for row in deck['shapes']:
        row.pop('image', None)
    made = {'decor': str((out / 'decor.json').resolve()),
            'svg': str(svg_path.resolve())}
    png_error = ''
    if args.png:
        ok, png_error = render_png(svg_path, out / 'decor.png')
        made['png'] = str((out / 'decor.png').resolve()) if ok else None
        if not ok:
            skipped.append({'name': 'decor.png', 'kind': 'render', 'reason': png_error})
    complete = not skipped
    manifest = {
        'schema_version': 2, 'status': 'complete' if complete else 'incomplete',
        'complete': complete, 'source': file_record(source), 'slide': args.slide,
        'layout': deck['layout'], 'base': str(Path(args.base).resolve()) if args.base else None,
        'unsupported': skipped, **deck,
    }
    (out / 'decor.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n',
                                    encoding='utf-8')
    if skipped:
        print('重建不完整（未伪造成功）：' + '；'.join(
            '%s: %s' % (item.get('name'), item.get('reason')) for item in skipped), file=sys.stderr)
    print(json.dumps({'status': manifest['status'], **made}, ensure_ascii=False))
    return 0 if complete else 1


if __name__ == '__main__':
    sys.exit(main())
