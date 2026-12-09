# -*- coding: utf-8 -*-
"""Image quality / dedupe / license audit for a material library.

Checks short side, blur (edge variance), average-hash duplicates and sidecar
license files (`image.png.license.txt`, `image.txt`, `image.json`).

Usage:
    python3 asset_quality.py "$HOME/Documents/PPT素材" --out build/asset-quality
"""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageFilter, ImageStat

EXTS = ('.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tif', '.tiff')


def ahash(im):
    small = im.convert('L').resize((8, 8))
    px = list(small.getdata())
    avg = sum(px) / 64.0
    bits = ''.join('1' if v >= avg else '0' for v in px)
    return '%016x' % int(bits, 2)


def hamming(a, b):
    return bin(int(a, 16) ^ int(b, 16)).count('1')


def blur_score(im):
    g = im.convert('L')
    edges = g.filter(ImageFilter.FIND_EDGES)
    return round(ImageStat.Stat(edges).stddev[0], 2)


def license_of(path):
    for name in (path.name + '.license.txt', path.with_suffix('.txt').name,
                 path.with_suffix('.json').name):
        p = path.parent / name
        if p.exists():
            return p.read_text(encoding='utf-8', errors='ignore').strip()[:160]
    return ''


def main(argv=None):
    ap = argparse.ArgumentParser(description='asset quality / dedupe / license audit')
    ap.add_argument('library')
    ap.add_argument('--out', default='build/asset-quality')
    ap.add_argument('--min-short', type=int, default=900)
    ap.add_argument('--blur-min', type=float, default=4.0)
    ap.add_argument('--hamming', type=int, default=5)
    args = ap.parse_args(argv)

    root = Path(args.library)
    rows = []
    for p in sorted(root.rglob('*')):
        if p.suffix.lower() not in EXTS or '_index' in p.parts:
            continue
        try:
            im = Image.open(p)
            w, h = im.size
        except Exception:  # noqa: BLE001
            continue
        rows.append({'path': str(p), 'rel': str(p.relative_to(root)),
                     'w': w, 'h': h, 'short': min(w, h),
                     'blur': blur_score(im), 'hash': ahash(im),
                     'license': license_of(p)})

    groups = []
    used = set()
    for i, r in enumerate(rows):
        if i in used:
            continue
        group = [i]
        for j in range(i + 1, len(rows)):
            if j not in used and hamming(r['hash'], rows[j]['hash']) <= args.hamming:
                group.append(j)
        if len(group) > 1:
            for j in group:
                used.add(j)
            groups.append([rows[j]['rel'] for j in group])

    issues = []
    for r in rows:
        if r['short'] < args.min_short:
            issues.append('%s：短边 %d < %d' % (r['rel'], r['short'], args.min_short))
        if r['blur'] < args.blur_min:
            issues.append('%s：清晰度 %.1f < %.1f' % (r['rel'], r['blur'], args.blur_min))
        if not r['license']:
            issues.append('%s：没有授权/来源 sidecar' % r['rel'])
    for g in groups:
        issues.append('疑似重复：' + ' / '.join(g[:5]))

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'asset-quality.json').write_text(
        json.dumps({'images': rows, 'duplicates': groups, 'issues': issues},
                   ensure_ascii=False, indent=2), encoding='utf-8')
    lines = ['# 素材质量审计', '', '图片 %d · 重复组 %d · 问题 %d'
             % (len(rows), len(groups), len(issues)), '',
             '| 图片 | 尺寸 | 清晰度 | 授权 |', '| --- | --- | --- | --- |']
    for r in rows:
        lines.append('| %s | %d×%d | %.1f | %s |' % (
            r['rel'], r['w'], r['h'], r['blur'], (r['license'] or '—')[:40]))
    lines += ['', '## 问题', ''] + (['- ' + i for i in issues] or ['没有明显问题。'])
    lines += ['', '提示：授权 sidecar 只是记录，不替代法务审核。']
    (out / 'asset-quality.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines[:12]))
    print('saved %s' % (out / 'asset-quality.md'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
