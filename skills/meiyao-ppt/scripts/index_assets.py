# -*- coding: utf-8 -*-
"""Index a material library so the deck-builder can pick images by type/color.

Writes <library>/_index/index.json (machine readable), INDEX.md (readable
table) and one contact sheet per category under <library>/_index/sheets/.

Usage:
    python3 index_assets.py ~/Documents/PPT素材
    python3 index_assets.py ~/Documents/PPT素材 --query "深蓝 科技 主视觉"
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from collections import defaultdict

from PIL import Image, ImageDraw, ImageFont, ImageOps

def load_font(size):
    from platform_compat import pil_font_candidates
    for path in pil_font_candidates():
        try:
            return ImageFont.truetype(str(path), size)
        except OSError:
            continue
    return ImageFont.load_default()

EXTS = ('.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif', '.tif', '.tiff')

CATEGORIES = [
    ('架构图', ['架构', '逻辑图', '流程', '组织图', '生态图', '拓扑', '链路', '拆解']),
    ('封面参考', ['封面', '海报', 'kv']),
    ('模板插图', ['大图', '插图']),
    ('模板总览', ['总览', '长图', '整份']),
    ('版式参考', ['版式', '内容页', '对比页']),
    ('3D主视觉', ['主视觉', 'kv', 'hero', '3d', '渲染', 'render', '产品', 'product', 'device',
                 'drone', '无人机', '塔', 'tower', '机巢', 'dock', '绝缘子', '机器人', 'robot']),
    ('场景', ['场景', 'scene', '环境', '山', 'mountain', '城市', 'city', 'landscape',
              'land', 'sky', '天空', '夜景', '电网', '工地', '厂区']),
    ('人物', ['人', 'people', 'person', 'team', '团队', '会议', 'meeting', '肖像', 'portrait']),
    ('图标', ['icon', '图标', '符号', 'symbol', 'line', '线性']),
    ('标志', ['logo', '标志', 'brand', '品牌', 'vi']),
    ('背景纹理', ['bg', 'background', '背景', 'texture', '纹理', 'grid', '网格', '渐变',
                  'gradient', '光效', 'glow', '粒子', 'particle', 'abstract']),
    ('截图图表', ['截图', 'screenshot', 'ui', '界面', 'chart', '图表', 'dashboard', '看板',
                  '数据', 'data', '报表']),
]

COLOR_NAMES = {
    '深蓝': (11, 42, 91), '蓝': (30, 98, 255), '电光蓝': (30, 98, 255),
    '青': (63, 224, 255), '浅蓝': (191, 217, 255), '冰蓝': (232, 242, 255),
    '白': (247, 250, 255), '浅灰': (221, 227, 236), '灰': (138, 148, 166),
    '黑': (10, 15, 22), '墨蓝': (5, 9, 15), '金': (201, 162, 39),
    '橙': (255, 138, 61), '绿': (47, 191, 113), '红': (229, 72, 77), '紫': (124, 92, 255),
}


def hit(text, key):
    key = key.lower()
    if re.match(r'^[a-z0-9 ]+$', key):
        return re.search(r'(?<![a-z])' + re.escape(key) + r'(?![a-z])', text) is not None
    return key in text


def classify(rel, alpha, aspect, lum, sat):
    low = rel.lower()
    for cat, keys in CATEGORIES:
        if any(hit(low, k) for k in keys):
            return cat
    if alpha:
        return '图标' if aspect < 2.2 else '主视觉'
    if aspect >= 2.6 or aspect <= 0.42:
        return '背景纹理'
    if lum < 95:
        return '场景'
    if sat < 0.12 and lum > 200:
        return '背景纹理'
    return '待判定'


def analyse(path, root):
    im = Image.open(path)
    im = ImageOps.exif_transpose(im)
    w, h = im.size
    alpha = im.mode in ('RGBA', 'LA') or 'transparency' in im.info
    rgb = im.convert('RGBA')
    if alpha:
        a = rgb.getchannel('A')
        corner = [a.getpixel(xy) for xy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]
        alpha = min(corner) < 16
    # sample the WHOLE frame: white-bg renders are usually blank in one corner
    if alpha:
        flat = Image.new('RGB', (w, h), 'white')
        flat.paste(im.convert('RGB'), (0, 0), im.convert('RGBA'))
    else:
        flat = im.convert('RGB')
    small = flat.resize((96, 96))

    q = small.quantize(colors=8)
    palette = q.getpalette()
    counts = sorted(q.getcolors(), reverse=True)
    total = sum(c for c, _ in counts)
    colors = []
    for cnt, idx in counts[:3]:
        r, g, b = palette[idx * 3:idx * 3 + 3]
        colors.append({'hex': '#%02X%02X%02X' % (r, g, b), 'share': round(cnt / total, 2)})

    gray = small.convert('L')
    px = list(gray.getdata())
    lum = sum(px) / len(px)
    hsv = small.convert('HSV')
    sat = sum(p[1] for p in hsv.getdata()) / (255.0 * small.width * small.height)

    aspect = round(w / h, 3)
    cat = classify(os.path.relpath(path, root), alpha, aspect, lum, sat)
    # white-background renders are their own thing: easy to drop on a light stage
    r0, g0, b0 = hex2rgb(colors[0]['hex'])
    if cat in ('背景纹理', '待判定') and min(r0, g0, b0) > 244 and colors[0]['share'] >= 0.4:
        cat = '白底素材'
    tone = '深底' if lum < 95 else ('浅底' if lum > 200 and sat < 0.2 else '中性')
    return {
        'file': path, 'w': w, 'h': h, 'aspect': aspect, 'alpha': alpha,
        'colors': colors, 'lum': round(lum, 1), 'sat': round(sat, 3),
        'category': cat, 'tone': tone,
    }


def color_dist(a, b):
    return ((a[0] - b[0]) ** 2 * 0.30 + (a[1] - b[1]) ** 2 * 0.59 + (a[2] - b[2]) ** 2 * 0.11) ** 0.5


def hex2rgb(s):
    return tuple(int(s[i:i + 2], 16) for i in (1, 3, 5))


def sheets(assets, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    by_cat = defaultdict(list)
    for a in assets:
        by_cat[a['category']].append(a)
    font = load_font(15)
    for cat, items in by_cat.items():
        items = items[:60]
        cols, tw, th, pad = 4, 340, 200, 14
        rows = (len(items) + cols - 1) // cols
        sheet = Image.new('RGB', (cols * (tw + pad) + pad, rows * (th + 34 + pad) + pad), '#f2f4f8')
        d = ImageDraw.Draw(sheet)
        for i, a in enumerate(items):
            x = pad + (i % cols) * (tw + pad)
            y = pad + (i // cols) * (th + 34 + pad)
            tile = Image.new('RGB', (tw, th), '#ffffff')
            try:
                im = Image.open(a['file'])
                im = ImageOps.exif_transpose(im).convert('RGBA')
                im.thumbnail((tw, th))
                tile.paste(im, ((tw - im.width) // 2, (th - im.height) // 2), im)
            except Exception:
                d.text((x + 8, y + 8), 'unreadable', fill='#c00', font=font)
            sheet.paste(tile, (x, y))
            label = os.path.basename(a['file'])[:38]
            d.text((x + 2, y + th + 6), label, fill='#243043', font=font)
        path = os.path.join(out_dir, re.sub(r'[^\w\u4e00-\u9fa5]+', '_', cat) + '.png')
        sheet.save(path)
        print('sheet', path)


def tone_ok(a, tone):
    """Hard filter for the light/dark gate. Cutouts work on either stage."""
    if not tone:
        return True
    if a['alpha']:
        return True
    if tone == 'light':
        return a['tone'] != '深底'
    return a['tone'] in ('深底', '中性')


def scan_files(root):
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(('.', '_'))]
        for fn in filenames:
            if fn.startswith('.') or not fn.lower().endswith(EXTS):
                continue
            p = os.path.join(dirpath, fn)
            st = os.stat(p)
            review = os.path.splitext(p)[0] + '.review.json'
            review_stamp = os.stat(review).st_mtime_ns if os.path.isfile(review) else None
            out[os.path.relpath(p, root)] = [st.st_size, st.st_mtime_ns, review_stamp]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('library')
    ap.add_argument('--query', default='', help='e.g. "深蓝 科技 主视觉"')
    ap.add_argument('--tone', choices=['light', 'dark'], default='',
                    help='filter by the tone the user picked first')
    ap.add_argument('--all-tones', action='store_true', help='ignore --tone filtering')
    ap.add_argument('--top', type=int, default=12)
    ap.add_argument('--no-sheets', action='store_true')
    ap.add_argument('--refresh', action='store_true', help='re-analyse every file')
    args = ap.parse_args()

    root = os.path.abspath(os.path.expanduser(args.library))
    if not os.path.isdir(root):
        sys.exit('not a folder: ' + root)
    idx_dir = os.path.join(root, '_index')
    os.makedirs(idx_dir, exist_ok=True)

    # reuse the previous scan when nothing on disk changed
    manifest_path = os.path.join(idx_dir, 'manifest.json')
    index_path = os.path.join(idx_dir, 'index.json')
    files = scan_files(root)
    assets, failed, cached = [], [], False
    if not args.refresh and os.path.exists(index_path) and os.path.exists(manifest_path):
        try:
            if json.load(open(manifest_path)) == files:
                assets = json.load(open(index_path))
                cached = True
        except Exception:
            cached = False

    if not cached:
        for rel in sorted(files):
            p = os.path.join(root, rel)
            try:
                a = analyse(p, root)
                a['rel'] = rel
                a['tags'] = list(dict.fromkeys(
                    k for _, keys in CATEGORIES for k in keys
                    if hit(rel.lower(), k)))[:4]
                assets.append(a)
            except Exception as e:
                failed.append((p, str(e)))
        json.dump(assets, open(index_path, 'w'), ensure_ascii=False, indent=1)
        json.dump(files, open(manifest_path, 'w'))
    else:
        print('index cache hit (%d assets, --refresh to rescan)' % len(assets))

    lines = ['# 素材索引', '', '库：`%s`　共 %d 张（失败 %d）' % (root, len(assets), len(failed)), '',
             '| 文件 | 类型 | 尺寸 | 主色 | 明度 | 饱和 | 适合底 |',
             '| --- | --- | --- | --- | --- | --- | --- |']
    for a in sorted(assets, key=lambda x: (x['category'], x['rel'])):
        sw = ' '.join(a['colors'][i]['hex'] for i in range(len(a['colors'])))
        lines.append('| %s | %s | %dx%d | %s | %s | %.2f | %s |'
                     % (a['rel'], a['category'], a['w'], a['h'], sw, a['lum'], a['sat'], a['tone']))
    open(os.path.join(idx_dir, 'INDEX.md'), 'w').write('\n'.join(lines) + '\n')
    print('indexed %d assets -> %s' % (len(assets), os.path.join(idx_dir, 'index.json')))

    sheet_dir = os.path.join(idx_dir, 'sheets')
    if not args.no_sheets and not (cached and os.path.isdir(sheet_dir)):
        sheets(assets, sheet_dir)

    tone = '' if args.all_tones else args.tone
    pool = [a for a in assets if tone_ok(a, tone)]
    if tone:
        print('\ntone=%s -> %d / %d assets' % (tone, len(pool), len(assets)))

    if args.query:
        words = re.findall(r'[\u4e00-\u9fa5A-Za-z]+', args.query)
        anchors = [COLOR_NAMES[w] for w in words if w in COLOR_NAMES]
        print('\n== query: %s ==' % args.query)
        ranked = []
        for a in pool:
            score = 0.0
            if anchors:
                score += max(0.0, 100.0 - min(
                    min(color_dist(hex2rgb(c['hex']), an) for c in a['colors'])
                    for an in anchors))
            for w in words:
                if w in a['category'] or w in a['rel']:
                    score += 35
            if tone and a['tone'] == ('深底' if tone == 'dark' else '浅底'):
                score += 25
            if score > 0:
                ranked.append((score, a))
        ranked.sort(key=lambda x: -x[0])
        for score, a in ranked[:args.top]:
            print('%5.0f  %-8s %-6s %s' % (score, a['category'], a['tone'], a['rel']))
    elif tone:
        print('\n== tone: %s (top %d) ==' % (tone, args.top))
        for a in sorted(pool, key=lambda x: (x['category'], -x['w']))[:args.top]:
            print('%-8s %-6s %4dx%-4d %s' % (a['category'], a['tone'], a['w'], a['h'], a['rel']))


_unreviewed_analyse = analyse
def analyse(path, root):
    from review_metadata import enrich_asset
    return enrich_asset(_unreviewed_analyse(path, root), path)

if __name__ == '__main__':
    main()
