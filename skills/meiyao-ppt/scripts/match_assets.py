# -*- coding: utf-8 -*-
"""Suggest images per page from plan text + the asset index.

Not a vision model: it scores tags / category / tone / aspect / accent color.
It is still a big step up from picking by filename, and it gives the per-page
asset-map a starting point.

Usage:
    python3 match_assets.py plan/plan.json --index "$HOME/Documents/PPT素材/_index/index.json" \
        --tone light --out build/asset-suggestions.md
"""
import argparse
import json
import re
from pathlib import Path

CATEGORY_FOR = {
    'cover': {'3D主视觉', '封面参考', '主视觉', '模板插图'},
    'image-text': {'截图图表', '3D主视觉', '模板插图'},
    'image-full': {'场景', '3D主视觉', '模板插图'},
    'images': {'截图图表', '模板插图', '场景'},
    'feature': {'截图图表', '3D主视觉'},
    'cards': {'图标', '3D主视觉'},
}
ASPECT_FOR = {
    'cover': (1.0, 2.2),
    'image-text': (1.1, 1.9),
    'image-full': (1.2, 2.6),
    'images': (1.0, 2.0),
    'feature': (1.1, 2.0),
}
SYNONYMS = {
    '无人机': ['drone', 'aircraft', 'quadcopter'],
    '电塔': ['tower', 'transmission', 'power'],
    '输电': ['power', 'line', 'transmission', 'wire'],
    '城市': ['city', 'urban', 'skyline'],
    '夜景': ['night', 'dark', 'evening'],
    '山': ['mountain', 'hill', 'landscape'],
    '天空': ['sky', 'cloud'],
    '团队': ['team', 'people', 'group'],
    '会议': ['meeting', 'conference', 'people'],
    '图表': ['chart', 'graph', 'diagram', 'plot'],
    '数据': ['data', 'dashboard', 'chart', 'screen'],
    '界面': ['screen', 'ui', 'display', 'monitor'],
    '建筑': ['building', 'architecture', 'city'],
    '工厂': ['factory', 'industrial', 'plant'],
    '机器人': ['robot', 'machine', 'device'],
    '能源': ['energy', 'power', 'electricity'],
    '地图': ['map', 'geography', 'terrain'],
    '产品': ['product', 'device', 'object'],
}


def text_of(p):
    bits = [p.get('title') or '', p.get('lead') or '']
    bits += [i.get('text') or '' for i in p.get('items') or []]
    return ' '.join(bits)


def tokens(s):
    out = set()
    for w in re.findall(r'[\u4e00-\u9fa5]{2,}|[A-Za-z0-9]+', s or ''):
        if re.match(r'^[\u4e00-\u9fa5]+$', w):
            out.add(w)
            for i in range(len(w) - 1):
                out.add(w[i:i + 2])
        else:
            out.add(w.lower())
    return out


def hex_rgb(s):
    s = (s or '').lstrip('#')
    if len(s) != 6:
        return None
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def color_near(a, b, limit=90):
    if not a or not b:
        return False
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5 <= limit


def score(asset, page, tone, accent, vision=None):
    layout = page.get('layout') or 'bullets'
    text = text_of(page)
    toks = tokens(text)
    score = 0.0
    why = []
    tags = set(asset.get('tags') or [])
    if tags & toks:
        score += 3 * len(tags & toks)
        why.append('标签命中：' + '、'.join(sorted(tags & toks))[:30])
    if vision:
        ocr = ' '.join(vision.get('text') or [])
        ocr_toks = tokens(ocr)
        hit = toks & ocr_toks
        if hit:
            score += 4 * min(3, len(hit))
            why.append('截图文字命中：' + '、'.join(sorted(hit))[:30])
        labels = ' '.join((l.get('label') or '') for l in (vision.get('labels') or [])).lower()
        for zh, ens in SYNONYMS.items():
            if zh in text and any(en in labels for en in ens):
                score += 2
                why.append('图像标签命中：%s→%s' % (zh, ens[0]))
                break
    cats = CATEGORY_FOR.get(layout, set())
    if asset.get('category') in cats:
        score += 2
        why.append('页型匹配：' + asset['category'])
    if tone and asset.get('tone'):
        want = '深底' if tone == 'dark' else '浅底'
        if asset['tone'] == want or asset['tone'] == '中性':
            score += 1.2
            why.append('色调匹配：' + asset['tone'])
    lo, hi = ASPECT_FOR.get(layout, (0.6, 3.0))
    if lo <= (asset.get('aspect') or 0) <= hi:
        score += 1
        why.append('比例合适：%.2f' % asset['aspect'])
    if accent:
        for c in asset.get('colors') or []:
            if color_near(hex_rgb(c.get('hex')), accent):
                score += 0.8
                why.append('主色接近强调色')
                break
    if '白底' in (asset.get('tone') or '') and tone == 'light':
        score += 0.4
    return score, why


def main(argv=None):
    ap = argparse.ArgumentParser(description='per-page asset suggestions')
    ap.add_argument('plan')
    ap.add_argument('--index', required=True)
    ap.add_argument('--tone', choices=['light', 'dark'], default='')
    ap.add_argument('--accent', default='#1E62FF')
    ap.add_argument('--vision', default='',
                    help='vision_index.py output (labels + OCR)')
    ap.add_argument('--top', type=int, default=3)
    ap.add_argument('--out', default='build/asset-suggestions.md')
    args = ap.parse_args(argv)

    plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
    assets = json.loads(Path(args.index).read_text(encoding='utf-8'))
    vision = {}
    if args.vision:
        for v in json.loads(Path(args.vision).read_text(encoding='utf-8')):
            vision[v.get('rel') or v.get('path')] = v
    accent = hex_rgb(args.accent)
    lines = ['# 逐页选片建议', '',
             '规则：标签 + 页型 + 色调 + 比例 + 主色 + Vision 标签/OCR；最终以真实预览为准。', '']
    for p in plan.get('pages') or []:
        layout = p.get('layout')
        if layout not in CATEGORY_FOR:
            continue
        ranked = []
        for a in assets:
            if a.get('usage_status') == 'reference-only':
                continue
            v = vision.get(a.get('rel') or a.get('file'))
            s, why = score(a, p, args.tone, accent, v)
            if s > 0:
                ranked.append((s, a, why))
        ranked.sort(key=lambda x: -x[0])
        lines += ['## %02d %s · %s' % (p.get('no', 0), p.get('title') or '', layout), '']
        if not ranked:
            lines.append('没有候选；补素材或改用图形/文字结构。')
        else:
            for s, a, why in ranked[:args.top]:
                lines.append('- `%s`（%s，%.2f）— %s'
                             % (a.get('prepared_file') or a.get('rel') or a.get('file'), a.get('category'), s,
                                '；'.join(why)))
        lines.append('')
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('saved %s' % out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
