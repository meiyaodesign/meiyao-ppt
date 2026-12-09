# -*- coding: utf-8 -*-
"""Knock a near-white studio background out of a render, keep the shadow soft.

    python3 cutout.py in.png out.png                # transparent background
    python3 cutout.py in.png out.png --crop         # trim empty margins too
    python3 cutout.py in.png out.png --fade-bottom  # dissolve the bottom edge

Why not a luminance threshold: shadows and anti-aliased edges are grey, a flat
threshold either eats them or leaves a grey halo. This floods from the border,
so only the background that is actually connected to the frame goes away.
"""
import argparse
import sys

from PIL import Image, ImageDraw, ImageFilter

SENTINEL = (255, 0, 255)


def cutout(src, dst, thresh=16, feather=1.2, crop=False, fade_bottom=0.0):
    im = Image.open(src).convert('RGB')
    w, h = im.size
    work = im.copy()
    # seed from every corner: studio renders are framed by background on all sides
    for xy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (w // 2, 0), (w // 2, h - 1)):
        try:
            ImageDraw.floodfill(work, xy, SENTINEL, thresh=thresh)
        except Exception:
            pass

    px = work.load()
    alpha = Image.new('L', (w, h), 255)
    ap = alpha.load()
    for y in range(h):
        for x in range(w):
            if px[x, y] == SENTINEL:
                ap[x, y] = 0
    if feather:
        alpha = alpha.filter(ImageFilter.GaussianBlur(feather))

    out = im.convert('RGBA')
    out.putalpha(alpha)
    if crop:
        bbox = out.getbbox()
        if bbox:
            out = out.crop(bbox)
    if fade_bottom:
        w2, h2 = out.size
        fade_h = max(1, int(h2 * fade_bottom))
        mask = out.getchannel('A')
        mp = mask.load()
        for y in range(h2 - fade_h, h2):
            k = (h2 - y) / float(fade_h)
            for x in range(w2):
                mp[x, y] = int(mp[x, y] * k)
        out.putalpha(mask)
    out.save(dst)
    print('%s -> %s  %dx%d' % (src, dst, out.size[0], out.size[1]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('src')
    ap.add_argument('dst')
    ap.add_argument('--thresh', type=int, default=16, help='flood tolerance (0-60)')
    ap.add_argument('--feather', type=float, default=1.2, help='edge blur in px, 0 = hard cut')
    ap.add_argument('--crop', action='store_true', help='trim transparent margins')
    ap.add_argument('--fade-bottom', type=float, default=0.0, metavar='RATIO',
                    help='dissolve the last N%% of the height, e.g. 0.2')
    args = ap.parse_args()
    try:
        cutout(args.src, args.dst, args.thresh, args.feather, args.crop, args.fade_bottom)
    except Exception as e:  # noqa: BLE001
        sys.exit('cutout failed: %s' % e)


if __name__ == '__main__':
    main()
