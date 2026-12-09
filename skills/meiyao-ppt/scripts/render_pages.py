# -*- coding: utf-8 -*-
"""Render slide HTML at 2x and optionally bundle it into a reference PDF.

Usage:
    python3 render_pages.py slides/*.html --out build/shots --pdf preview.pdf
"""
import argparse
import glob
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image
import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from platform_compat import find_chrome, file_url, file_base_href
from incremental_cache import dirty_pages, page_name, write_snapshot

CHROME = find_chrome(required=False)


def _chrome_or_die():
    global CHROME
    if not CHROME:
        CHROME = find_chrome(required=True)
    return CHROME


def render(html, png, w, h, scale=2):
    subprocess.run([_chrome_or_die(), '--headless=new', '--disable-gpu', '--hide-scrollbars',
                    '--allow-file-access-from-files',
                    '--force-device-scale-factor=%d' % scale,
                    '--window-size=%d,%d' % (w, h),
                    '--virtual-time-budget=6000',
                    '--screenshot=' + png, file_url(html)],
                   check=True, timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return png


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pages', nargs='+', help='slide html files or globs')
    ap.add_argument('--out', default='shots')
    ap.add_argument('--size', default='1600x900')
    ap.add_argument('--pdf', default='', help='raster reference PDF; use render_pdf.py for selectable text')
    ap.add_argument('--scale', type=int, default=2)
    ap.add_argument('--jobs', type=int, default=4, help='parallel Chrome renders (default 4)')
    ap.add_argument('--deck', default='', help='managed deck root for incremental cache')
    ap.add_argument('--incremental', action='store_true', help='skip unchanged pages when --deck is set')
    args = ap.parse_args()

    w, h = [int(v) for v in args.size.lower().split('x')]
    files = []
    for p in args.pages:
        files.extend(sorted(glob.glob(p)) or [p])
    if not files:
        sys.exit('no pages matched')

    os.makedirs(args.out, exist_ok=True)
    jobs = max(1, args.jobs)
    output_map = {page_name(f): os.path.join(args.out, page_name(f) + '.png') for f in files}
    render_files = files
    if args.incremental and args.deck:
        dirty = set(dirty_pages(args.deck, 'render-pages', files, output_map))
        render_files = [f for f in files if str(Path(f).resolve()) in dirty]
        for f in files:
            if f not in render_files:
                print('%s (cached)' % output_map[page_name(f)])

    def one(f):
        name = os.path.splitext(os.path.basename(f))[0]
        return render(f, os.path.join(args.out, name + '.png'), w, h, args.scale)

    if jobs == 1:
        rendered = [one(f) for f in render_files]
    else:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            rendered = list(pool.map(one, render_files))
    shots = [output_map[page_name(f)] for f in files]
    if args.incremental and args.deck:
        write_snapshot(args.deck, 'render-pages', files, output_map)
    for png in shots:
        print(png)

    if args.pdf:
        imgs = [Image.open(p).convert('RGB') for p in shots]
        dpi = 72.0 * args.scale * 120.0 / 72.0  # canvas is 120 px per inch
        imgs[0].save(args.pdf, save_all=True, append_images=imgs[1:],
                     resolution=dpi, quality=92)
        print('pdf %s (%d pages)' % (args.pdf, len(imgs)))


if __name__ == '__main__':
    main()
