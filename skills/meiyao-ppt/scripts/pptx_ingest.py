# -*- coding: utf-8 -*-
"""Read an existing .pptx into a content inventory.

Outputs:
  inventory.json  machine-readable per-slide shapes, text, tables, charts, notes
  inventory.md    human-readable slide-by-slide readout
  content.md      text-only version for the per-page script
  media/          exported pictures (unless --no-media)

This cannot render PowerPoint pages; page screenshots still come from
PowerPoint/Keynote or the user. It does read the editable objects: text frames,
tables, charts and notes.

Usage:
    python3 pptx_ingest.py old-deck.pptx --out decks/x/ingest/pptx
"""
import argparse
import hashlib
import json
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE


def walk(shapes, prefix=''):
    for sh in shapes:
        name = ('%s/%s' % (prefix, sh.name)) if prefix else sh.name
        if getattr(sh, 'shape_type', None) == MSO_SHAPE_TYPE.GROUP:
            yield from walk(sh.shapes, name)
        else:
            yield name, sh


def chart_info(ch):
    plot = ch.plots[0] if ch.plots else None
    cats = [str(c) for c in plot.categories] if plot is not None else []
    series = []
    for s in ch.series:
        series.append({
            'name': s.name or '',
            'values': [None if v is None else float(v) for v in s.values],
        })
    return {'type': str(ch.chart_type), 'categories': cats, 'series': series}


def extract(path, out, export_media=True):
    prs = Presentation(path)
    out.mkdir(parents=True, exist_ok=True)
    media = out / 'media'
    if export_media:
        media.mkdir(exist_ok=True)

    slides = []
    for no, slide in enumerate(prs.slides, 1):
        info = {'no': no, 'layout': slide.slide_layout.name, 'shapes': [],
                'text': [], 'tables': [], 'charts': [], 'images': [], 'notes': ''}
        for pi, (name, sh) in enumerate(walk(slide.shapes), 1):
            item = {
                'name': name,
                'type': str(getattr(sh, 'shape_type', '')),
                'left_px': round(sh.left / 7620.0, 1) if sh.left is not None else None,
                'top_px': round(sh.top / 7620.0, 1) if sh.top is not None else None,
                'width_px': round(sh.width / 7620.0, 1) if sh.width is not None else None,
                'height_px': round(sh.height / 7620.0, 1) if sh.height is not None else None,
            }
            if sh.has_table:
                rows = [[cell.text for cell in row.cells] for row in sh.table.rows]
                item['table'] = {'rows': rows, 'nrows': len(rows),
                                 'ncols': len(rows[0]) if rows else 0}
                info['tables'].append(item['table'])
            elif sh.has_chart:
                item['chart'] = chart_info(sh.chart)
                info['charts'].append(item['chart'])
            elif sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                img = {'name': name, 'left_px': item['left_px'],
                       'top_px': item['top_px'], 'width_px': item['width_px'],
                       'height_px': item['height_px'],
                       'sha256': hashlib.sha256(sh.image.blob).hexdigest()}
                if export_media:
                    ext = sh.image.ext or 'png'
                    fn = 's%02d_%02d.%s' % (no, pi, ext)
                    (media / fn).write_bytes(sh.image.blob)
                    img['path'] = 'media/' + fn
                info['images'].append(img)
                item['image'] = img
            elif sh.has_text_frame and sh.text_frame.text.strip():
                text = sh.text_frame.text.strip()
                item['text'] = text
                info['text'].append(text)
            info['shapes'].append(item)

        try:
            if slide.has_notes_slide:
                info['notes'] = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:  # noqa: BLE001
            info['notes'] = ''
        slides.append(info)

    return {
        'source': str(path),
        'source_sha256': hashlib.sha256(Path(path).read_bytes()).hexdigest(),
        'slide_size': {'emu': [prs.slide_width, prs.slide_height],
                       'px': [round(prs.slide_width / 7620.0, 1),
                              round(prs.slide_height / 7620.0, 1)]},
        'slides': slides,
        'summary': {
            'slides': len(slides),
            'text_shapes': sum(len(s['text']) for s in slides),
            'tables': sum(len(s['tables']) for s in slides),
            'charts': sum(len(s['charts']) for s in slides),
            'images': sum(len(s['images']) for s in slides),
            'with_notes': sum(1 for s in slides if s['notes']),
        },
    }


def markdown(rep):
    s = rep['summary']
    lines = ['# PPTX 摄取清单', '',
             '来源：`%s` · %d 页 · 文本框 %d · 表格 %d · 图表 %d · 图片 %d · 有备注 %d 页'
             % (rep['source'], s['slides'], s['text_shapes'], s['tables'],
                s['charts'], s['images'], s['with_notes']), '']
    for sl in rep['slides']:
        lines.append('## Slide %02d · %s' % (sl['no'], sl['layout']))
        lines.append('')
        for t in sl['text']:
            lines.append('- 文字：%s' % t.replace('\n', ' / '))
        for tb in sl['tables']:
            lines.append('- 表格 %d×%d：%s' % (
                tb['nrows'], tb['ncols'],
                ' ｜ '.join(' / '.join(row) for row in tb['rows'][:4])))
        for ch in sl['charts']:
            lines.append('- 图表 %s：%s · %s' % (
                ch['type'], ' / '.join(ch['categories'][:8]),
                '；'.join('%s=%s' % (se['name'], se['values']) for se in ch['series'])))
        for im in sl['images']:
            lines.append('- 图片：%s（%s×%s px）' % (
                im.get('path', '(未导出)'), im.get('width_px'), im.get('height_px')))
        if sl['notes']:
            lines.append('- 备注：%s' % sl['notes'].replace('\n', ' / '))
        if not any([sl['text'], sl['tables'], sl['charts'], sl['images'], sl['notes']]):
            lines.append('- （空页）')
        lines.append('')
    lines += ['---', '页面截图仍从 PowerPoint/Keynote 导出；本清单只读可编辑对象。']
    return '\n'.join(lines) + '\n'


def content_md(rep):
    lines = ['# 已有 PPT 文字稿', '']
    for sl in rep['slides']:
        lines.append('## %02d · %s' % (sl['no'], sl['layout']))
        for t in sl['text']:
            lines.append(t)
        for tb in sl['tables']:
            for row in tb['rows']:
                lines.append(' | '.join(row))
        if sl['notes']:
            lines.append('> 备注：%s' % sl['notes'].replace('\n', ' '))
        lines.append('')
    return '\n'.join(lines) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description='read an existing .pptx into an inventory')
    ap.add_argument('pptx')
    ap.add_argument('--out', required=True)
    ap.add_argument('--no-media', action='store_true')
    args = ap.parse_args(argv)

    rep = extract(Path(args.pptx), Path(args.out), export_media=not args.no_media)
    out = Path(args.out)
    (out / 'inventory.json').write_text(json.dumps(rep, ensure_ascii=False, indent=2),
                                        encoding='utf-8')
    (out / 'inventory.md').write_text(markdown(rep), encoding='utf-8')
    (out / 'content.md').write_text(content_md(rep), encoding='utf-8')
    print('saved %s' % (out / 'inventory.md'))
    print('  %d slides · %d tables · %d charts · %d images'
          % (rep['summary']['slides'], rep['summary']['tables'],
             rep['summary']['charts'], rep['summary']['images']))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
