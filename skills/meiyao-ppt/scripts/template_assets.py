#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Extract reusable raster assets from a selected PPTX template."""
import argparse
import hashlib
import io
import json
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE


def image_size(blob):
    with Image.open(io.BytesIO(blob)) as image:
        return image.size


def full_bleed(shape, width, height):
    try:
        return (shape.left is not None and shape.top is not None
                and shape.width and shape.height
                and shape.left <= width * 0.02 and shape.top <= height * 0.02
                and shape.width >= width * 0.96 and shape.height >= height * 0.96)
    except Exception:
        return False


def extract(template, out):
    prs = Presentation(str(template))
    width, height = prs.slide_width, prs.slide_height
    records = {}
    sources = [('slide', index, slide) for index, slide in enumerate(prs.slides, 1)]
    sources += [('layout', layout.name, layout) for layout in prs.slide_layouts]
    sources += [('master', 'master', prs.slide_master)]
    for source_type, source_name, container in sources:
        for shape in container.shapes:
            if shape.shape_type != MSO_SHAPE_TYPE.PICTURE:
                continue
            try:
                blob = shape.image.blob
                ext = shape.image.ext
                px_w, px_h = image_size(blob)
            except Exception:
                continue
            digest = hashlib.sha1(blob).hexdigest()
            filename = digest[:16] + '.' + ext
            rect = [shape.left, shape.top, shape.width, shape.height]
            area = float(shape.width or 0) * float(shape.height or 0)
            ratio = area / float(width * height)
            is_full = full_bleed(shape, width, height)
            if source_type != 'slide' or is_full:
                role = 'background'
            elif min(px_w, px_h) < 180 or ratio < 0.025:
                role = 'logo-or-icon'
            else:
                role = 'photo-or-illustration'
            reusable = role in ('background', 'photo-or-illustration')
            occurrence = {
                'source_type': source_type,
                'source': source_name,
                'rect_emu': rect,
                'full_bleed': is_full,
            }
            if digest not in records:
                media = Path(out) / 'media'
                media.mkdir(parents=True, exist_ok=True)
                (media / filename).write_bytes(blob)
                records[digest] = {
                    'id': 'img-' + digest[:10],
                    'path': 'media/' + filename,
                    'width': px_w,
                    'height': px_h,
                    'role': role,
                    'reusable': reusable,
                    'sha1': digest,
                    'occurrences': [occurrence],
                }
            else:
                records[digest]['occurrences'].append(occurrence)
    assets = sorted(records.values(), key=lambda item: (
        not item['reusable'], item['role'], -len(item['occurrences']), item['id']))
    manifest = {
        'schema_version': 1,
        'template': str(Path(template).resolve()),
        'asset_count': len(assets),
        'reusable_count': sum(1 for item in assets if item['reusable']),
        'assets': assets,
        'note': ('图片只作背景、主视觉或插图；关键文字、数据、logo、按钮与内容模块底必须回原生可编辑对象。'
                 'logo-or-icon 默认不作为内容插图复用。'),
    }
    target = Path(out) / 'manifest.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description='extract images from a selected PPTX template')
    ap.add_argument('template')
    ap.add_argument('--out', required=True)
    args = ap.parse_args(argv)
    manifest = extract(Path(args.template), Path(args.out))
    print('模板图片：%d 张，可复用 %d 张' % (
        manifest['asset_count'], manifest['reusable_count']))
    print(Path(args.out) / 'manifest.json')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
