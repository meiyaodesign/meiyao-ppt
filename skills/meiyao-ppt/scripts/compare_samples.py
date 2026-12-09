# -*- coding: utf-8 -*-
"""Lay three composition demos side by side for one-glance comparison.

Expects: <src>/<demo>/01.png, 02.png, 03.png (cover / content / complex page).
Usage:
    python3 compare_samples.py samples/ --out compare.png --labels A,B,C
"""
import argparse
import glob
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

def load_font(size):
    from platform_compat import pil_font_candidates
    for path in pil_font_candidates():
        try:
            return ImageFont.truetype(str(path), size)
        except OSError:
            continue
    return ImageFont.load_default()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('src')
    ap.add_argument('--out', default='compare.png')
    ap.add_argument('--labels', default='')
    ap.add_argument('--width', type=int, default=720, help='width of one page tile')
    args = ap.parse_args()

    dirs = sorted(d for d in glob.glob(os.path.join(args.src, '*')) if os.path.isdir(d))
    if not dirs:
        raise SystemExit('no direction folders in ' + args.src)
    cols = []
    for d in dirs:
        cols.append(sorted(glob.glob(os.path.join(d, '*.png'))))
    rows = max(len(c) for c in cols)

    labels = [s.strip() for s in args.labels.split(',')] if args.labels else \
             [os.path.basename(d) for d in dirs]

    probe = Image.open(cols[0][0])
    tw = args.width
    th = round(tw * probe.height / probe.width)
    pad, head = 18, 46
    W = pad + len(cols) * (tw + pad)
    H = head + rows * (th + pad) + pad
    sheet = Image.new('RGB', (W, H), '#0E1624')
    d = ImageDraw.Draw(sheet)
    font = load_font(20)

    for i, pages in enumerate(cols):
        x = pad + i * (tw + pad)
        label = labels[i] if i < len(labels) else 'DIR %d' % (i + 1)
        d.text((x + 2, 14), label, fill='#EAF3FF', font=font)
        for j, p in enumerate(pages):
            im = Image.open(p).convert('RGB').resize((tw, th), Image.LANCZOS)
            sheet.paste(im, (x, head + j * (th + pad)))

    sheet.save(args.out)
    print('%s (%d directions x %d pages)' % (args.out, len(cols), rows))


if __name__ == '__main__':
    main()
