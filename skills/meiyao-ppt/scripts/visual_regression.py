# -*- coding: utf-8 -*-
"""Compare proxy preview pages against a real render (LibreOffice/PowerPoint).

Both folders should contain p01.png, p02.png ... in the same order. Writes a
per-page diff report plus side-by-side and heatmap images.

Usage:
    python3 visual_regression.py build/preview build/real/pages \
        --out build/regression --threshold 0.08
"""
import argparse
import json
import re
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageStat


def load_pairs(a, b):
    a = sorted(p for p in Path(a).glob('*.png') if re.fullmatch(r'p\d+\.png', p.name))
    b = sorted(p for p in Path(b).glob('*.png') if re.fullmatch(r'p\d+\.png', p.name))
    return list(zip(a, b)), a, b


def compare(a_path, b_path, out_dir, idx):
    a = Image.open(a_path).convert('RGB')
    b = Image.open(b_path).convert('RGB')
    if a.size != b.size:
        b = b.resize(a.size, Image.LANCZOS)
    diff = ImageChops.difference(a, b)
    stat = ImageStat.Stat(diff)
    mean = sum(stat.mean) / 3.0
    px = list(diff.convert('L').getdata())
    changed = sum(1 for v in px if v > 24)
    ratio = changed / float(max(1, len(px)))
    # heatmap: red where changed, faded original underneath
    heat = Image.new('RGB', a.size, 'white')
    heat.paste(a.point(lambda v: int(v * .35)), (0, 0))
    d = ImageDraw.Draw(heat)
    w, h = a.size
    step = 4
    for y in range(0, h, step):
        for x in range(0, w, step):
            if diff.getpixel((x, y))[0] > 24 or diff.getpixel((x, y))[1] > 24:
                d.rectangle([x, y, x + step - 1, y + step - 1], fill=(255, 45, 85))
    heat.save(out_dir / ('diff-%02d.png' % idx))
    side = Image.new('RGB', (a.width * 2 + 20, a.height), '#0E1624')
    side.paste(a, (0, 0))
    side.paste(b, (a.width + 20, 0))
    side.save(out_dir / ('side-%02d.png' % idx))
    return {'page': idx, 'mean_abs_diff': round(mean, 2),
            'changed_ratio': round(ratio, 4), 'changed_pixels': changed,
            'size': list(a.size)}


def main(argv=None):
    ap = argparse.ArgumentParser(description='proxy vs real render diff')
    ap.add_argument('proxy')
    ap.add_argument('real')
    ap.add_argument('--out', default='build/regression')
    ap.add_argument('--threshold', type=float, default=0.08,
                    help='fail when changed pixel ratio exceeds this (default 0.08)')
    ap.add_argument('--json', default='')
    ap.add_argument('--left-label', default='代理预览')
    ap.add_argument('--right-label', default='真实渲染')
    args = ap.parse_args(argv)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    pairs, a, b = load_pairs(args.proxy, args.real)
    if not pairs:
        raise SystemExit('没有可比较的 PNG；检查目录命名 p01.png / p02.png')
    rows, bad = [], 0
    for i, (pa, pb) in enumerate(pairs, 1):
        r = compare(pa, pb, out, i)
        r['proxy'] = pa.name
        r['real'] = pb.name
        r['ok'] = r['changed_ratio'] <= args.threshold
        rows.append(r)
        if not r['ok']:
            bad += 1
    payload = {'threshold': args.threshold, 'pages': rows,
               'counts': {'proxy': len(a), 'real': len(b), 'compared': len(pairs),
                          'over_threshold': bad}}
    (out / 'regression.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                         encoding='utf-8')
    lines = ['# %s vs %s' % (args.left_label, args.right_label), '',
             '左 %d 页 · 右 %d 页 · 比较 %d 页 · 超阈值 %d 页'
             % (len(a), len(b), len(pairs), bad), '',
             '| 页 | 平均差异 | 变化像素 | 结论 |', '| --- | --- | --- | --- |']
    for r in rows:
        lines.append('| %02d | %.2f | %.1f%% | %s |'
                     % (r['page'], r['mean_abs_diff'], r['changed_ratio'] * 100,
                        'OK' if r['ok'] else 'DIFF'))
    lines += ['', '差异图：`diff-NN.png`；并排图：`side-NN.png`。']
    (out / 'regression.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))
    if args.json:
        Path(args.json).write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                   encoding='utf-8')
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
