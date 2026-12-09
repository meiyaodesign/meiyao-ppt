#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate an in-chat Qoder Canvas template picker with embedded full-deck previews."""
import argparse
import base64
import io
import json
from pathlib import Path

from PIL import Image

from build_template_selector import CATALOG, CONFIG, SKILL, TEMPLATES, check

# Qoder rejects Canvas source at 16 MiB, including base64 and UTF-8 text.
# Leave headroom for host metadata and future UI changes.
CANVAS_MAX_BYTES = 14 * 1024 * 1024
PREVIEW_PROFILES = ((720, 48), (640, 44), (560, 40))

def cover_data_uri(path, width=480, quality=68):
    with Image.open(path) as source:
        image = source.convert('RGB')
        height = round(image.height * width / image.width)
        image = image.resize((width, height), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        image.save(buffer, 'WEBP', quality=quality, method=4)
    return 'data:image/webp;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')


def canvas_source(deck='decks/<slug>', max_bytes=CANVAS_MAX_BYTES):
    for width, quality in PREVIEW_PROFILES:
        source = _canvas_source(deck, width, quality)
        if len(source.encode('utf-8')) <= max_bytes:
            return source
    raise ValueError('整套 Canvas 预览超过体积预算，未写入不可预览文件。请按分类拆分或使用网页完整预览。')


def _canvas_source(deck, preview_width, preview_quality):
    catalog = json.loads(CATALOG.read_text(encoding='utf-8'))
    config = json.loads(CONFIG.read_text(encoding='utf-8'))
    templates = []
    for item in catalog['templates']:
        if not item.get('preview') or len(item['preview']['pages']) != item['slide_count']:
            raise SystemExit('模板缺少整套预览；先运行 build_template_previews.py：' + item['id'])
        templates.append({
            'id': item['id'],
            'name': item['name'],
            'category': item['category'],
            'description': item['description'],
            'tags': item['tags'],
            'pages': [{**page, 'src': cover_data_uri(TEMPLATES / page['src'], width=preview_width, quality=preview_quality)} for page in item['preview']['pages']],
            'slide_count': item['slide_count'],
            'aspect_ratio': item['aspect_ratio'],
            'cover': cover_data_uri(TEMPLATES / item['cover']),
        })
    data = json.dumps(templates, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    deck_json = json.dumps(deck, ensure_ascii=False)
    platform_json = json.dumps(config['platform_label'], ensure_ascii=False)
    count_json = json.dumps(config['template_count'])
    categories_json = json.dumps(['全部', *catalog['categories']], ensure_ascii=False)
    source = (TEMPLATES / 'canvas-picker.tsx').read_text(encoding='utf-8')
    return source.replace('__DATA__', data).replace('__DECK__', deck_json).replace('__PLATFORM__', platform_json).replace('__COUNT__', count_json).replace('__CATEGORIES__', categories_json)



def main(argv=None):
    ap = argparse.ArgumentParser(description='generate a Qoder Canvas template picker')
    ap.add_argument('--out', required=True, help='artifactDirectory returned by get_canvas_directories')
    ap.add_argument('--deck', default='decks/<slug>')
    args = ap.parse_args(argv)
    check()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    target = out / 'meiyao-template-picker.canvas.tsx'
    # Build and validate before touching an existing working artifact.
    source = canvas_source(args.deck)
    target.write_text(source, encoding='utf-8')
    print(target)
    print('Canvas 大小：%s 字节 / 预算 %s 字节（宿主上限 16777216 字节）' %
          (len(source.encode('utf-8')), CANVAS_MAX_BYTES))
    print('Canvas 使用内嵌全套预览，不访问网络；用户点击后把选择回填到聊天。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
