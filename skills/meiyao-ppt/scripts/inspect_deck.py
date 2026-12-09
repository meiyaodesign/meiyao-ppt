# -*- coding: utf-8 -*-
"""Structural QA for a delivered .pptx.

This is the companion to preview_deck.py: preview_deck renders a *browser proxy*
for layout, while this script inspects the real PowerPoint file for editability
and packaging problems.

Checks:
  * page count
  * native tables / native charts / chart data workbooks / pictures per page
  * shapes outside the slide bounds
  * font families and sizes actually used
  * speaker notes coverage

Usage:
    python3 inspect_deck.py deck.pptx
    python3 inspect_deck.py deck.pptx --json build/inspect.json --strict
"""
import argparse
import json
import sys
from collections import Counter

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

EMU_PER_PX = 7620.0
TOLERANCE = 12000  # ~1.6 px at 1600x900


def walk(shapes):
    for sh in shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from walk(sh.shapes)
        else:
            yield sh


def text_runs(shape):
    if not getattr(shape, 'has_text_frame', False):
        return
    for p in shape.text_frame.paragraphs:
        for r in p.runs:
            yield r


def chart_info(shape):
    chart = shape.chart
    embedded = any(rel.reltype == RT.PACKAGE and not rel.is_external
                   for rel in chart.part.rels.values())
    categories = []
    series = []
    try:
        categories = [str(item) for item in chart.plots[0].categories]
    except Exception:
        pass
    try:
        series = [{'name': item.name, 'values': list(item.values)}
                  for item in chart.series]
    except Exception:
        pass
    has_data = bool(categories and series and all(item.get('values') for item in series))
    return {
        'name': shape.name,
        'chart_type': str(chart.chart_type),
        'embedded_workbook': embedded,
        'categories': categories,
        'series': series,
        'data_editable': bool(embedded and has_data),
    }


def inspect(path):
    prs = Presentation(path)
    w, h = prs.slide_width, prs.slide_height
    pages = []
    fonts = Counter()
    sizes = Counter()
    total = {'text_boxes': 0, 'native_shapes': 0, 'tables': 0, 'charts': 0,
             'charts_data_editable': 0, 'pictures': 0,
             'out_of_bounds': 0, 'pages_without_notes': 0}

    for no, slide in enumerate(prs.slides, 1):
        page = {'no': no, 'layout': slide.slide_layout.name,
                'text_boxes': 0, 'native_shapes': 0, 'tables': 0, 'charts': 0,
                'charts_data_editable': 0, 'chart_details': [],
                'pictures': 0, 'out_of_bounds': [], 'fonts': Counter(), 'notes_chars': 0}
        for sh in walk(slide.shapes):
            if sh.has_table:
                page['tables'] += 1
            elif sh.has_chart:
                page['charts'] += 1
                info = chart_info(sh)
                page['chart_details'].append(info)
                if info['data_editable']:
                    page['charts_data_editable'] += 1
            elif sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                page['pictures'] += 1
            elif sh.shape_type in (MSO_SHAPE_TYPE.AUTO_SHAPE, MSO_SHAPE_TYPE.LINE):
                page['native_shapes'] += 1
            elif sh.has_text_frame and sh.text_frame.text.strip():
                page['text_boxes'] += 1

            if sh.left is not None and sh.top is not None and sh.width is not None \
                    and sh.height is not None:
                left, top = sh.left, sh.top
                right, bottom = left + sh.width, top + sh.height
                if left < -TOLERANCE or top < -TOLERANCE \
                        or right > w + TOLERANCE or bottom > h + TOLERANCE:
                    page['out_of_bounds'].append({
                        'name': sh.name,
                        'left_px': round(left / EMU_PER_PX, 1),
                        'top_px': round(top / EMU_PER_PX, 1),
                        'right_px': round(right / EMU_PER_PX, 1),
                        'bottom_px': round(bottom / EMU_PER_PX, 1),
                    })

            for r in text_runs(sh):
                fam = r.font.name or '(inherit)'
                page['fonts'][fam] += 1
                fonts[fam] += 1
                if r.font.size:
                    pt = round(r.font.size.pt, 1)
                    sizes[pt] += 1

        try:
            notes = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:  # noqa: BLE001
            notes = ''
        page['notes_chars'] = len(notes)
        if not notes:
            total['pages_without_notes'] += 1

        for k in ('text_boxes', 'native_shapes', 'tables', 'charts',
                  'charts_data_editable', 'pictures'):
            total[k] += page[k]
        total['out_of_bounds'] += len(page['out_of_bounds'])
        page['fonts'] = dict(page['fonts'])
        pages.append(page)

    return {
        'file': str(path),
        'slide_size': {'emu': [w, h], 'px_1600x900': [round(w / EMU_PER_PX, 1),
                                                       round(h / EMU_PER_PX, 1)]},
        'pages': pages,
        'summary': dict(total, pages=len(pages),
                        fonts=dict(fonts), sizes_pt=dict(sizes)),
    }


def markdown(rep):
    s = rep['summary']
    lines = ['# PPTX 结构检查', '',
             '文件：`%s`' % rep['file'], '',
             '页数 %d · 文本框 %d · 原生形状 %d · 原生表格 %d · 原生图表 %d · 图片 %d'
             % (s['pages'], s['text_boxes'], s['native_shapes'], s['tables'],
                s['charts'], s['pictures']),
             '图表数据可编辑：%d / %d' % (s['charts_data_editable'], s['charts']), '',
             '## 越界', '']
    bad = [p for p in rep['pages'] if p['out_of_bounds']]
    if not bad:
        lines.append('没有越界框。')
    else:
        for p in bad:
            for b in p['out_of_bounds']:
                lines.append('- 第 %02d 页 `%s`：left %.1f / top %.1f / right %.1f / bottom %.1f px'
                             % (p['no'], b['name'], b['left_px'], b['top_px'],
                                b['right_px'], b['bottom_px']))
    lines += ['', '## 演讲备注', '']
    if s['pages_without_notes']:
        for p in rep['pages']:
            if not p['notes_chars']:
                lines.append('- 第 %02d 页没有备注' % p['no'])
    else:
        lines.append('每页都有备注。')
    lines += ['', '## 字体', '']
    for fam, n in sorted(s['fonts'].items(), key=lambda kv: -kv[1]):
        lines.append('- %s × %d' % (fam, n))
    lines += ['', '## 字号', '']
    for pt, n in sorted(s['sizes_pt'].items(), key=lambda kv: float(kv[0])):
        lines.append('- %s pt × %d' % (pt, n))
    return '\n'.join(lines) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description='inspect a .pptx for editability / bounds / fonts')
    ap.add_argument('pptx')
    ap.add_argument('--json', default='', help='write the full report to this path')
    ap.add_argument('--md', default='', help='write a human report to this path')
    ap.add_argument('--strict', action='store_true',
                    help='exit 1 when any shape is outside the slide')
    args = ap.parse_args(argv)

    rep = inspect(args.pptx)
    print(markdown(rep))
    if args.json:
        with open(args.json, 'w', encoding='utf-8') as f:
            json.dump(rep, f, ensure_ascii=False, indent=2)
        print('saved %s' % args.json)
    if args.md:
        with open(args.md, 'w', encoding='utf-8') as f:
            f.write(markdown(rep))
        print('saved %s' % args.md)
    if args.strict and (rep['summary']['out_of_bounds']
                        or rep['summary']['charts'] != rep['summary']['charts_data_editable']):
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
