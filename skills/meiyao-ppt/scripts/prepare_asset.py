# -*- coding: utf-8 -*-
"""Crop an image to a target aspect using edge saliency, then harmonize color.

Usage:
    python3 prepare_asset.py in.jpg --out out.png --aspect 16:9 --width 1600 \
        --harmonize 0.18 --target #1E62FF
"""
import argparse
import re
from pathlib import Path

from PIL import Image, ImageFilter, ImageStat


def parse_aspect(s):
    if ':' in s:
        a, b = s.split(':', 1)
        return float(a) / float(b)
    return float(s)


def crop_saliency(im, aspect):
    w, h = im.size
    target_w = min(w, int(round(h * aspect)))
    target_h = min(h, int(round(target_w / aspect)))
    if target_w == w and target_h == h:
        return im
    # edge energy on a 64px thumbnail, then map the best window back
    tw = 64
    th = max(8, int(round(tw * h / w)))
    small = im.convert('L').resize((tw, th))
    edges = small.filter(ImageFilter.FIND_EDGES)
    px = list(edges.getdata())
    win_w = max(1, int(round(th * aspect)))
    win_h = th
    if win_w > tw:
        win_w, win_h = tw, max(1, int(round(tw / aspect)))
    best, bx, by = -1.0, 0, 0
    for y in range(0, th - win_h + 1, max(1, win_h // 8)):
        for x in range(0, tw - win_w + 1, max(1, win_w // 8)):
            s = sum(px[(y + yy) * tw + (x + xx)]
                    for yy in range(win_h) for xx in range(win_w))
            if s > best:
                best, bx, by = s, x, y
    sx, sy = w / float(tw), h / float(th)
    left = int(bx * sx)
    top = int(by * sy)
    right = min(w, left + int(win_w * sx))
    bottom = min(h, top + int(win_h * sy))
    return im.crop((left, top, right, bottom))


def hex_rgb(s):
    s = (s or '').lstrip('#')
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4)) if len(s) == 6 else None


def main(argv=None):
    ap = argparse.ArgumentParser(description='saliency crop + color harmonize')
    ap.add_argument('src')
    ap.add_argument('--out', required=True)
    ap.add_argument('--aspect', default='16:9')
    ap.add_argument('--width', type=int, default=1600)
    ap.add_argument('--harmonize', type=float, default=0.0,
                    help='0–0.5 blend toward target color')
    ap.add_argument('--target', default='#1E62FF')
    args = ap.parse_args(argv)

    im = Image.open(args.src).convert('RGB')
    im = crop_saliency(im, parse_aspect(args.aspect))
    if args.width and im.width != args.width:
        h = max(1, int(round(args.width * im.height / im.width)))
        im = im.resize((args.width, h), Image.LANCZOS)
    rgb = hex_rgb(args.target)
    if rgb and args.harmonize > 0:
        tint = Image.new('RGB', im.size, rgb)
        im = Image.blend(im, tint, max(0.0, min(0.5, args.harmonize)))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out)
    print('saved %s (%dx%d)' % (out, im.width, im.height))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
