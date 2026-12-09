# -*- coding: utf-8 -*-
"""QA a generated pptx by re-rendering it (plate + every text box) in a browser.

This is a layout proxy, not a PowerPoint renderer: it catches collisions,
overflows and misplaced boxes, and it shows which face PowerPoint will pick.

Usage:
    python3 preview_deck.py deck.pptx --out build/preview [--size 1600x900]
"""
import argparse
import base64
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from platform_compat import find_chrome, file_url, file_base_href


def _load_label_font(size):
    from platform_compat import pil_font_candidates
    for path in pil_font_candidates():
        try:
            return ImageFont.truetype(str(path), size)
        except OSError:
            continue
    return ImageFont.load_default()
from pptx.enum.dml import MSO_FILL
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from platform_compat import find_chrome, file_url, file_base_href

CHROME = find_chrome(required=False)


def _chrome_or_die():
    global CHROME
    if not CHROME:
        CHROME = find_chrome(required=True)
    return CHROME
FONT_FACES = {
    # family: [(weight, local file)]
    '阿里巴巴普惠体 3.0': [(700, 'AlibabaPuHuiTi-3-85-Bold.otf'),
                          (400, 'AlibabaPuHuiTi-3-55-Regular.otf')],
}


def color_alpha(run):
    rPr = run._r.find(qn('a:rPr'))
    if rPr is None:
        return None
    fill = rPr.find(qn('a:solidFill'))
    if fill is None:
        return None
    srgb = fill.find(qn('a:srgbClr'))
    if srgb is None:
        return None
    val = srgb.get('val')
    a = srgb.find(qn('a:alpha'))
    alpha = int(a.get('val')) / 100000.0 if a is not None else 1.0
    return tuple(int(val[i:i + 2], 16) for i in (0, 2, 4)), alpha


def para_html(p, px_per_pt):
    parts = []
    for child in p._p:
        tag = child.tag.split('}')[-1]
        if tag == 'br':
            parts.append('<br>')
            continue
        if tag != 'r':
            continue
        r = next((rr for rr in p.runs if rr._r is child), None)
        if r is None:
            continue
        ca = color_alpha(r)
        rgb, alpha = ca if ca else ((11, 42, 91), 1.0)
        size = r.font.size.pt * px_per_pt if r.font.size else 12 * px_per_pt
        fam = r.font.name or 'sans-serif'
        weight = 700 if r.font.bold else 400
        rPr = r._r.find(qn('a:rPr'))
        spc = rPr.get('spc') if rPr is not None else None
        sp = float(spc) / 100.0 * px_per_pt if spc else 0
        parts.append(
            '<span style="font-family:\'%s\';font-size:%.2fpx;font-weight:%d;'
            'letter-spacing:%.2fpx;color:rgba(%d,%d,%d,%.3f)">%s</span>'
            % (fam, size, weight, sp, rgb[0], rgb[1], rgb[2], alpha, escape(r.text)))
    return ''.join(parts)



def _hex(color):
    try:
        return str(color.rgb)
    except Exception:  # noqa: BLE001
        return 'FFFFFF'


def _cell_style(cell, px_per_pt):
    fill = ''
    try:
        if cell.fill.type == MSO_FILL.SOLID:
            fill = 'background:#%s;' % _hex(cell.fill.fore_color)
    except Exception:  # noqa: BLE001
        pass
    size, color, bold = 12.0, '0B2A5B', False
    for p in cell.text_frame.paragraphs:
        for r in p.runs:
            if r.font.size:
                size = r.font.size.pt * px_per_pt
            if r.font.color and r.font.color.type is not None:
                color = _hex(r.font.color)
            bold = bool(r.font.bold)
            break
        break
    return fill, size, color, bold


def table_html(sh, px_per_emu, px_per_pt):
    t = sh.table
    x, y = sh.left / px_per_emu, sh.top / px_per_emu
    cols = [c.width / px_per_emu for c in t.columns]
    rows = [r.height / px_per_emu for r in t.rows]
    cells = []
    for r in range(len(rows)):
        for c in range(len(cols)):
            cell = t.cell(r, c)
            fill, size, color, bold = _cell_style(cell, px_per_pt)
            cells.append(
                '<div style="%sborder:1px solid #D9E3F3;padding:0 8px;display:flex;'
                'align-items:center;font-size:%.2fpx;font-weight:%d;color:#%s;'
                'overflow:hidden">%s</div>'
                % (fill, size, 700 if bold else 400, color, escape(cell.text)))
    return ('<div style="position:absolute;left:%.2fpx;top:%.2fpx;width:%.2fpx;height:%.2fpx;'
            'display:grid;grid-template-columns:%s;grid-template-rows:%s">%s</div>'
            % (x, y, sum(cols), sum(rows),
               ' '.join('%.2fpx' % v for v in cols),
               ' '.join('%.2fpx' % v for v in rows), ''.join(cells)))


def _chart_bg(ch):
    spPr = ch._chartSpace.find(qn('c:spPr'))
    if spPr is not None:
        srgb = spPr.find(qn('a:solidFill'))
        if srgb is not None and srgb.find(qn('a:srgbClr')) is not None:
            return srgb.find(qn('a:srgbClr')).get('val')
    return 'FFFFFF'


def chart_html(sh, px_per_emu, px_per_pt):
    ch = sh.chart
    plot = ch.plots[0]
    cats = [str(c) for c in plot.categories]
    series = []
    for s in ch.series:
        vals = [float(v) if v is not None else 0.0 for v in s.values]
        color = '1E62FF'
        try:
            if s.format.fill.type == MSO_FILL.SOLID:
                color = _hex(s.format.fill.fore_color)
        except Exception:  # noqa: BLE001
            pass
        series.append((s.name or '', vals, color))
    if not cats or not series:
        return ''
    x, y = sh.left / px_per_emu, sh.top / px_per_emu
    w, h = sh.width / px_per_emu, sh.height / px_per_emu
    vmax = max(max(v for v in vals) for _, vals, _ in series) or 1

    def axis_color(axis, fallback):
        try:
            if axis.tick_labels.font.color.type is not None:
                return _hex(axis.tick_labels.font.color)
        except Exception:  # noqa: BLE001
            pass
        return fallback

    ctype = 'line' if 'LINE' in str(ch.chart_type) else (
        'stacked' if 'STACKED' in str(ch.chart_type) else 'bar')
    cat_color = axis_color(ch.category_axis, '2E4467')
    grid = 'E3EBF8'
    try:
        if ch.value_axis.has_major_gridlines:
            grid = _hex(ch.value_axis.major_gridlines.format.line.color)
    except Exception:  # noqa: BLE001
        pass
    value_color = '1E62FF'
    try:
        if plot.data_labels.font.color.type is not None:
            value_color = _hex(plot.data_labels.font.color)
    except Exception:  # noqa: BLE001
        pass
    label_w = min(260, w * 0.28)
    top = 42 if len(series) > 1 else 18
    row_h = (h - top - 16) / len(cats)
    bar_h = max(6, (row_h - 14) / len(series) - 4)
    parts = ['<div style="position:absolute;left:%.2fpx;top:%.2fpx;width:%.2fpx;height:%.2fpx;'
             'background:#%s;border-radius:10px">' % (x, y, w, h, _chart_bg(ch))]

    if ctype == 'line':
        left, right, top, bottom = 90.0, w - 40.0, 46.0, h - 46.0
        pw, ph = right - left, bottom - top
        ys = [v for _, vals, _ in series for v in vals]
        vmax = (max(ys) or 1) * 1.08
        try:
            scale = ch.value_axis.maximum_scale
            if scale:
                vmax = float(scale)
        except Exception:  # noqa: BLE001
            pass
        for g in range(5):
            gy = bottom - ph * g / 4.0
            parts.append('<div style="position:absolute;left:%.1fpx;top:%.1fpx;width:%.1fpx;'
                         'height:1px;background:#%s"></div>' % (left, gy, pw, grid))
            parts.append('<div style="position:absolute;left:0;top:%.1fpx;width:%.1fpx;'
                         'text-align:right;font-family:\'D-DIN-PRO\';font-size:10px;'
                         'color:#%s">%g</div>' % (gy - 6, left - 8, cat_color, vmax * g / 4.0))
        n = len(cats)
        xs = [left + (pw * i / max(1, n - 1)) for i in range(n)]
        for i, cat in enumerate(cats):
            if n > 8 and i % 2 == 1:
                continue
            parts.append('<div style="position:absolute;left:%.1fpx;top:%.1fpx;width:80px;'
                         'margin-left:-40px;text-align:center;font-size:11px;color:#%s">%s</div>'
                         % (xs[i], bottom + 8, cat_color, escape(cat)))
        for si, (name, vals, color) in enumerate(series):
            pts = ' '.join('%.1f,%.1f' % (xs[i], bottom - ph * v / vmax) for i, v in enumerate(vals))
            parts.append('<svg width="%.1f" height="%.1f" style="position:absolute;left:0;top:0">'
                         '<polyline points="%s" fill="none" stroke="#%s" stroke-width="3" '
                         'stroke-linejoin="round" stroke-linecap="round"/></svg>'
                         % (w, h, pts, color))
            for i, v in enumerate(vals):
                py = bottom - ph * v / vmax
                parts.append('<div style="position:absolute;left:%.1fpx;top:%.1fpx;width:9px;'
                             'height:9px;margin-left:-4.5px;margin-top:-4.5px;border-radius:50%%;'
                             'background:#%s"></div>' % (xs[i], py, color))
                if n <= 5:
                    parts.append('<div style="position:absolute;left:%.1fpx;top:%.1fpx;width:80px;'
                                 'margin-left:-40px;text-align:center;font-family:\'D-DIN-PRO\';'
                                 'font-size:10px;color:#%s">%g</div>'
                                 % (xs[i], py - 22, color, v))
        if len(series) > 1:
            for si, (name, _, color) in enumerate(series):
                parts.append('<span style="position:absolute;left:%.1fpx;top:14px;font-size:11px;'
                             'color:#%s">■ %s</span>' % (left + si * 120, cat_color, escape(name)))
        parts.append('</div>')
        return ''.join(parts)
    for g in range(5):
        gx = label_w + (w - label_w - 150) * g / 4.0
        parts.append('<div style="position:absolute;left:%.1fpx;top:%.1fpx;width:1px;height:%.1fpx;'
                     'background:#%s"></div>' % (gx, top, h - top - 16, grid))
    for i, cat in enumerate(cats):
        yy = top + i * row_h
        parts.append('<div style="position:absolute;left:16px;top:%.1fpx;width:%.1fpx;font-size:12px;'
                     'color:#%s;text-align:right;white-space:nowrap;overflow:hidden">%s</div>'
                     % (yy + 2, label_w - 30, cat_color, escape(cat)))
        if ctype == 'stacked':
            total = sum(vals[i] for _, vals, _ in series) or 1
            vmax = max(sum(vals[k] for _, vals, _ in series) for k in range(len(cats))) or 1
            sx = label_w
            for si, (name, vals, color) in enumerate(series):
                bw = (w - label_w - 150) * vals[i] / vmax
                parts.append('<div style="position:absolute;left:%.1fpx;top:%.1fpx;width:%.1fpx;'
                             'height:%.1fpx;background:#%s"></div>'
                             % (sx, yy + 3, max(1, bw), bar_h, color))
                if bw >= 32:
                    parts.append('<div style="position:absolute;left:%.1fpx;top:%.1fpx;width:%.1fpx;'
                                 'text-align:center;font-size:10px;color:#%s">%g</div>'
                                 % (sx + 2, yy + 5, bw - 4, _chart_bg(ch), vals[i]))
                sx += bw
            parts.append('<div style="position:absolute;left:%.1fpx;top:%.1fpx;font-size:11px;'
                         'color:#%s">%g</div>' % (sx + 5, yy + 3, cat_color, total))
            continue
        for si, (name, vals, color) in enumerate(series):
            frac = vals[i] / vmax
            bw = (w - label_w - 150) * frac
            by = yy + 3 + si * (bar_h + 4)
            parts.append('<div style="position:absolute;left:%.1fpx;top:%.1fpx;width:%.1fpx;'
                         'height:%.1fpx;background:#%s;border-radius:3px"></div>'
                         % (label_w, by, max(2, bw), bar_h, color))
            parts.append('<div style="position:absolute;left:%.1fpx;top:%.1fpx;font-size:11px;'
                         'color:#%s">%g</div>'
                         % (label_w + max(2, bw) + 6, by - 1, value_color, vals[i]))
    if len(series) > 1:
        lx = label_w
        for si, (name, _, color) in enumerate(series):
            parts.append('<span style="position:absolute;left:%.1fpx;top:12px;font-size:11px;'
                         'color:#5A718F">■ %s</span>' % (lx + si * 120, escape(name)))
    parts.append('</div>')
    return ''.join(parts)


def slide_bg_data(slide):
    """Plate stored as slide background (template inheritance)."""
    c_sld = slide._element.find(qn('p:cSld'))
    if c_sld is None:
        return ''
    bg = c_sld.find(qn('p:bg'))
    if bg is None:
        return ''
    blip = bg.find('.//' + qn('a:blip'))
    r_id = blip.get(qn('r:embed')) if blip is not None else None
    if not r_id:
        return ''
    try:
        part = slide.part.related_part(r_id)
        return 'data:image/%s;base64,%s' % (
            part.ext, base64.b64encode(part.blob).decode())
    except Exception:  # noqa: BLE001
        return ''


def layout_html(slide, px_per_emu):
    """Draw non-placeholder layout shapes (logo, footer) in the proxy."""
    parts = []
    for sh in slide.slide_layout.shapes:
        if getattr(sh, 'is_placeholder', False):
            continue
        try:
            x, y = sh.left / px_per_emu, sh.top / px_per_emu
            w, h = sh.width / px_per_emu, sh.height / px_per_emu
        except Exception:  # noqa: BLE001
            continue
        if sh.shape_type == 13:
            try:
                blob, ext = sh.image.blob, sh.image.ext
                parts.append('<img src="data:image/%s;base64,%s" style="position:absolute;'
                             'left:%.2fpx;top:%.2fpx;width:%.2fpx;height:%.2fpx">'
                             % (ext, base64.b64encode(blob).decode(), x, y, w, h))
            except Exception:  # noqa: BLE001
                pass
            continue
        if getattr(sh, 'has_text_frame', False) and sh.text_frame.text.strip():
            parts.append('<div style="position:absolute;left:%.2fpx;top:%.2fpx;width:%.2fpx;'
                         'height:%.2fpx;font-size:12px;color:#5A718F">%s</div>'
                         % (x, y, w, h, escape(sh.text_frame.text)))
            continue
        try:
            color = str(sh.fill.fore_color.rgb)
        except Exception:  # noqa: BLE001
            continue
        parts.append('<div style="position:absolute;left:%.2fpx;top:%.2fpx;width:%.2fpx;'
                     'height:%.2fpx;background:#%s"></div>' % (x, y, w, h, color))
    return ''.join(parts)


def shape_html(sh, px_per_emu, px_per_pt):
    """Proxy for native cards / rules so strict-mode decks remain reviewable."""
    try:
        x, y = sh.left / px_per_emu, sh.top / px_per_emu
        w, h = sh.width / px_per_emu, sh.height / px_per_emu
    except Exception:  # noqa: BLE001
        return ''
    if w < 0.5 or h < 0.5:
        return ''
    border = 'none'
    try:
        if sh.line.fill.type is not None and sh.line.color.type is not None:
            bw = max(1.0, (sh.line.width.pt * px_per_pt) if sh.line.width else 1.0)
            border = '%.1fpx solid #%s' % (bw, sh.line.color.rgb)
    except Exception:  # noqa: BLE001
        pass
    fill = 'transparent'
    try:
        ftype = sh.fill.type
        if ftype == 1:
            fill = '#%s' % sh.fill.fore_color.rgb
        elif ftype == 5:
            grad = sh.fill.gradient_stops
            if len(grad):
                fill = '#%s' % grad[0].color.rgb
    except Exception:  # noqa: BLE001
        pass
    radius = 0
    try:
        if len(sh.adjustments):
            radius = float(sh.adjustments[0]) * min(w, h)
    except Exception:  # noqa: BLE001
        pass
    if sh.shape_type == MSO_SHAPE_TYPE.LINE or h <= 2 or w <= 2:
        color = '#888888'
        if border != 'none':
            color = '#' + border.split()[-1].lstrip('#')
        if w <= 2:
            return ('<div style="position:absolute;left:%.2fpx;top:%.2fpx;width:1.5px;'
                    'height:%.2fpx;background:%s"></div>'
                    % (x + w / 2.0 - 0.75, y, h, color))
        return ('<div style="position:absolute;left:%.2fpx;top:%.2fpx;width:%.2fpx;'
                'height:1.5px;background:%s"></div>'
                % (x, y + h / 2.0 - 0.75, w, color))
    return ('<div style="position:absolute;left:%.2fpx;top:%.2fpx;width:%.2fpx;'
            'height:%.2fpx;background:%s;border:%s;border-radius:%.1fpx;box-sizing:border-box"></div>'
            % (x, y, w, h, fill, border, radius))


def build_page(slide, idx, out_dir, px_per_emu, px_per_pt, canvas_w=1600, canvas_h=900):
    bg, boxes = slide_bg_data(slide), []
    boxes.append(layout_html(slide, px_per_emu))
    for sh in slide.shapes:
        if sh.shape_type == 13:
            blob, ext = sh.image.blob, sh.image.ext
            data = 'data:image/%s;base64,%s' % (ext, base64.b64encode(blob).decode())
            try:
                full = (sh.left <= slide.slide_width * 0.01
                        and sh.top <= slide.slide_height * 0.01
                        and sh.width >= slide.slide_width * 0.98
                        and sh.height >= slide.slide_height * 0.98)
            except Exception:  # noqa: BLE001
                full = False
            if full:
                bg = data
            else:
                x, y = sh.left / px_per_emu, sh.top / px_per_emu
                w, h = sh.width / px_per_emu, sh.height / px_per_emu
                boxes.append('<img src="%s" style="position:absolute;left:%.2fpx;top:%.2fpx;'
                             'width:%.2fpx;height:%.2fpx;object-fit:fill">'
                             % (data, x, y, w, h))
            continue
        if sh.shape_type in (MSO_SHAPE_TYPE.AUTO_SHAPE, MSO_SHAPE_TYPE.LINE):
            html = shape_html(sh, px_per_emu, px_per_pt)
            if html:
                boxes.append(html)
            continue
        if sh.has_table:
            boxes.append(table_html(sh, px_per_emu, px_per_pt))
            continue
        if sh.has_chart:
            boxes.append(chart_html(sh, px_per_emu, px_per_pt))
            continue
        if not sh.has_text_frame or not sh.text_frame.text.strip():
            continue
        x, y = sh.left / px_per_emu, sh.top / px_per_emu
        w, h = sh.width / px_per_emu, sh.height / px_per_emu
        tf = sh.text_frame
        anchor = 'center' if tf.vertical_anchor is not None and 'MIDDLE' in str(tf.vertical_anchor) else 'flex-start'
        ws = 'pre-wrap' if tf.word_wrap else 'pre'
        blocks = []
        for p in tf.paragraphs:
            lh = p.line_spacing.pt * px_per_pt if hasattr(p.line_spacing, 'pt') else 20 * 1.3
            al = {PP_ALIGN.CENTER: 'center', PP_ALIGN.RIGHT: 'right'}.get(p.alignment, 'left')
            blocks.append('<div style="line-height:%.2fpx;text-align:%s;white-space:%s">%s</div>'
                          % (lh, al, ws, para_html(p, px_per_pt)))
        boxes.append(
            '<div style="position:absolute;left:%.2fpx;top:%.2fpx;width:%.2fpx;height:%.2fpx;'
            'display:flex;flex-direction:column;justify-content:%s">%s</div>'
            % (x, y, w, h, anchor, ''.join(blocks)))

    faces = ''
    from font_paths import _find_font
    from platform_compat import file_url as _file_url
    for fam, weights in FONT_FACES.items():
        for wt, fname in weights:
            path = _find_font(fname)
            if path:
                faces += ("@font-face{font-family:'%s';font-weight:%d;src:url('%s')}"
                          % (fam, wt, _file_url(path)))
    html = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
%s
html,body{margin:0;width:100%%;height:100%%;overflow:hidden}
.stage{position:relative;width:100%%;height:100%%;background:url(%s) center/100%% 100%% no-repeat}
</style></head><body><div class="stage">%s</div></body></html>""" % (faces, bg, ''.join(boxes))

    path = os.path.abspath(os.path.join(out_dir, 'p%02d.html' % idx))
    open(path, 'w').write(html)
    png = os.path.abspath(os.path.join(out_dir, 'p%02d.png' % idx))
    subprocess.run([_chrome_or_die(), '--headless=new', '--disable-gpu', '--hide-scrollbars',
                    '--allow-file-access-from-files', '--force-device-scale-factor=2',
                    '--window-size=%d,%d' % (canvas_w, canvas_h), '--screenshot=' + png, file_url(path)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return png


def contact_sheet(pngs, out, cols=4, tile_w=480):
    """Tile all rendered pages into one sheet for the full-deck thumbnail review."""
    if not pngs:
        return None
    cols = max(1, cols)
    rows = (len(pngs) + cols - 1) // cols
    probe = Image.open(pngs[0])
    tile_h = round(tile_w * probe.height / probe.width)
    pad, head = 16, 34
    width = pad + cols * (tile_w + pad)
    height = head + rows * (tile_h + pad) + pad
    sheet = Image.new('RGB', (width, height), '#0E1624')
    draw = ImageDraw.Draw(sheet)
    font = _load_label_font(18)
    for i, path in enumerate(pngs):
        r, c = divmod(i, cols)
        x = pad + c * (tile_w + pad)
        y = head + r * (tile_h + pad)
        im = Image.open(path).convert('RGB').resize((tile_w, tile_h), Image.LANCZOS)
        sheet.paste(im, (x, y))
        draw.text((x + 2, y - 24), 'P%02d' % (i + 1), fill='#EAF3FF', font=font)
    sheet.save(out)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pptx')
    ap.add_argument('--out', default='preview')
    ap.add_argument('--canvas-width', type=float, default=1600.0)
    ap.add_argument('--contact', action='store_true',
                    help='also write <out>/contact.png with all pages tiled')
    ap.add_argument('--contact-cols', type=int, default=4)
    ap.add_argument('--jobs', type=int, default=3, help='parallel preview renders (default 3)')
    args = ap.parse_args()

    prs = Presentation(args.pptx)
    canvas_w = args.canvas_width
    canvas_h = canvas_w * prs.slide_height / prs.slide_width
    px_per_emu = prs.slide_width / canvas_w   # EMU per canvas px
    px_per_pt = 12700.0 / px_per_emu          # 1 pt = 12700 EMU
    os.makedirs(args.out, exist_ok=True)
    slides = list(enumerate(prs.slides, 1))
    def one(item):
        i, sl = item
        return build_page(sl, i, args.out, px_per_emu, px_per_pt, canvas_w, canvas_h)
    if args.jobs > 1:
        with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            shots = list(pool.map(one, slides))
    else:
        shots = [one(x) for x in slides]
    if args.contact:
        contact = contact_sheet(shots, os.path.join(args.out, 'contact.png'),
                                cols=args.contact_cols)
        if contact:
            print(contact)


if __name__ == '__main__':
    main()
