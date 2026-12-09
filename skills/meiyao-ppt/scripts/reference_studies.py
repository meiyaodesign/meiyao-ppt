#!/usr/bin/env python3
"""Retrieve visually authored page studies. Never infer image content or aesthetic scores."""
import argparse
import hashlib
import json
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
REQUIRED = ('color', 'layout', 'typography', 'image_treatment', 'creative_mechanism',
            'use_when', 'avoid_when', 'transfer')


def load(indexes):
    result = []
    seen = set()
    for index in indexes:
        data = json.loads(index.read_text(encoding='utf-8'))
        # Stored asset paths are relative to skill root, not the current working directory.
        root = index.parents[3]
        sources = {s['id']: s for s in data['sources']}
        for page in data['pages']:
            if page['id'] in seen:
                raise ValueError('duplicate study ID: ' + page['id'])
            seen.add(page['id'])
            row = dict(page)
            row['family'] = sources[page['source_id']]['family']
            row['source'] = sources[page['source_id']]
            row['image_path'] = str((root / page['crop']).resolve())
            row['source_path'] = str((root / row['source']['file']).resolve())
            row['analysis_path'] = str(index.with_name(page['source_id'] + '.md'))
            result.append(row)
    return result


def query(rows, page_type='', relation='', role='', keyword='', top=12, scope='slide'):
    results = []
    for row in rows:
        if scope and scope != 'all' and row.get('analysis_scope', 'slide') != scope:
            continue
        if page_type and page_type not in row['page_types']:
            continue
        if relation and relation not in row['relations']:
            continue
        if role and role not in row['image_roles']:
            continue
        blob = json.dumps(row, ensure_ascii=False).casefold()
        if keyword and keyword.casefold() not in blob:
            continue
        results.append(row)
    return results[:top]


def as_reference(row):
    """Compatibility row for the existing per-page reference mapper."""
    return {'path': row['image_path'], 'relative': row['image_path'],
            'kind': 'image', 'name': row['name'], 'layout': row['page_types'],
            'relation': row['relations'], 'keywords': [row['name']] + row['image_roles'],
            'tone': 'any', 'note': row['layout'], 'study_id': row['id'],
            'analysis_path': row['analysis_path'], 'borrow': row['transfer'],
            'avoid': row['avoid_when'], 'image_roles': row['image_roles'],
            'analysis_scope': row.get('analysis_scope', 'slide')}


def verify(rows):
    from PIL import Image
    sources_checked = set()
    for row in rows:
        for key in REQUIRED:
            if not row.get(key, '').strip():
                raise ValueError(row['id'] + ': missing ' + key)
        crop = Path(row['image_path'])
        if hashlib.sha256(crop.read_bytes()).hexdigest() != row['crop_sha256']:
            raise ValueError(row['id'] + ': crop hash mismatch')
        with Image.open(crop) as im:
            if list(im.size) != row['crop_size']:
                raise ValueError(row['id'] + ': crop dimensions mismatch')
        source = Path(row['source_path'])
        if source not in sources_checked:
            if hashlib.sha256(source.read_bytes()).hexdigest() != row['source']['sha256']:
                raise ValueError(row['id'] + ': source hash mismatch')
            sources_checked.add(source)
        with Image.open(source) as im:
            x1, y1, x2, y2 = row['crop_box_px']
            if not (0 <= x1 < x2 <= im.width and 0 <= y1 < y2 <= im.height):
                raise ValueError(row['id'] + ': crop outside source')
        if not Path(row['analysis_path']).is_file():
            raise ValueError(row['id'] + ': missing analysis')
    return {'pages': len(rows), 'sources': len(sources_checked), 'integrity': 'passed',
            'aesthetic_acceptance': 'not-assessed'}


def contact(rows, out):
    from PIL import Image, ImageDraw, ImageOps
    cols, w, h, gap = 4, 400, 225, 18
    canvas = Image.new('RGB', (cols * (w + gap) + gap,
                       ((len(rows) + cols - 1) // cols) * (h + 35 + gap) + gap), '#e7ebf0')
    draw = ImageDraw.Draw(canvas)
    for i, row in enumerate(rows):
        x = gap + i % cols * (w + gap)
        y = gap + i // cols * (h + 35 + gap)
        with Image.open(row['image_path']) as im:
            panel = ImageOps.contain(im.convert('RGB'), (w, h))
        canvas.paste(panel, (x + (w - panel.width) // 2, y))
        draw.text((x, y + h + 6), row['id'], fill='#18212b')
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--index', type=Path, action='append', help='optional explicit study index')
    ap.add_argument('--page-type', default='')
    ap.add_argument('--relation', default='')
    ap.add_argument('--role', default='')
    ap.add_argument('--keyword', default='')
    ap.add_argument('--scope', choices=['slide', 'atlas', 'asset', 'all'], default='slide',
                    help='default individual slides; atlases and raw assets stay separate')
    ap.add_argument('--top', type=int, default=12)
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--verify', action='store_true', help='verify all loaded sources/crops, not aesthetics')
    ap.add_argument('--contact', help='make contact board of selected studies; default individual slides, explicit scope for atlases/assets')
    args = ap.parse_args()
    if args.top < 1:
        ap.error('--top must be positive')
    indexes = args.index or sorted((SKILL / 'references/studies').glob('*/index.json'))
    if not indexes:
        ap.error('no authored study index found')
    rows = load(indexes)
    if args.verify:
        print(json.dumps(verify(rows), ensure_ascii=False))
        return
    selected = query(rows, args.page_type, args.relation, args.role, args.keyword, args.top, args.scope)
    if args.contact and selected:
        contact(selected, args.contact)
    if args.json:
        print(json.dumps(selected, ensure_ascii=False, indent=2))
    else:
        for row in selected:
            print(row['id'] + ' | ' + row['name'] + ' | ' + ', '.join(row['page_types']))
            print('  单页: ' + row['image_path'])
            print('  分析: ' + row['analysis_path'])
            print('  适用: ' + row['use_when'])
            print('  边界: ' + row['avoid_when'])
        print(str(len(selected)) + ' matches; open the page and read the study before transfer.')


if __name__ == '__main__':
    main()
