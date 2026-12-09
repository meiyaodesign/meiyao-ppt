# -*- coding: utf-8 -*-
"""Render slide HTML to a text-selectable (vector) PDF.

Each slide is placed in an iframe at 1280x720 with a 0.8 zoom, then Chrome
prints the combined page set in one pass. Printing each page separately and
merging with PDFKit loses the text layer; the iframe approach keeps it vector.

Usage:
    python3 render_pdf.py "slides/*.html" --out deck.pdf --work build/pdf
"""
import argparse
import glob
import re
import shutil
import subprocess
import sys
from pathlib import Path
import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from platform_compat import find_chrome, file_url, file_base_href

CHROME = find_chrome(required=False)


def _chrome_or_die():
    global CHROME
    if not CHROME:
        CHROME = find_chrome(required=True)
    return CHROME


def zoom_css(w, h):
    page_w_in = 13.333333
    page_h_in = page_w_in * h / w
    scale = (page_w_in * 96.0) / w
    return (
        '<style>html,body{margin:0;width:%.2fpx;height:%.2fpx;overflow:hidden}'
        'body{zoom:%.6f}'
        '*{-webkit-print-color-adjust:exact;print-color-adjust:exact}'
        '</style>' % (page_w_in * 96.0, page_h_in * 96.0, scale)
    )


def combined_css(w, h):
    page_w_in = 13.333333
    page_h_in = page_w_in * h / w
    page_w_px = page_w_in * 96.0
    page_h_px = page_h_in * 96.0
    return (
        '<style>@page{size:%.6fin %.6fin;margin:0}'
        'html,body{margin:0;padding:0;background:#fff}'
        '.page{width:%.2fpx;height:%.2fpx;overflow:hidden;page-break-after:always}'
        'iframe{border:0;width:%.2fpx;height:%.2fpx;display:block}'
        '*{-webkit-print-color-adjust:exact;print-color-adjust:exact}'
        '</style>' % (page_w_in, page_h_in, page_w_px, page_h_px, page_w_px, page_h_px)
    )


def chrome_pdf(html, out_pdf):
    subprocess.run([_chrome_or_die(), '--headless=new', '--disable-gpu', '--hide-scrollbars',
                    '--allow-file-access-from-files', '--no-pdf-header-footer',
                    '--virtual-time-budget=10000',
                    '--print-to-pdf=' + str(out_pdf), file_url(html)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def main(argv=None):
    ap = argparse.ArgumentParser(description='HTML slides -> text-selectable PDF')
    ap.add_argument('pages', nargs='+')
    ap.add_argument('--out', required=True)
    ap.add_argument('--work', default='build/pdf')
    ap.add_argument('--size', default='1600x900')
    ap.add_argument('--keep-work', action='store_true')
    args = ap.parse_args(argv)

    w, h = [int(v) for v in args.size.lower().split('x')]
    files = []
    for p in args.pages:
        files.extend(sorted(glob.glob(p)) or [p])
    files = [Path(f).resolve() for f in files]
    if not files:
        sys.exit('no pages matched')
    dirs = {f.parent for f in files}
    if len(dirs) != 1:
        sys.exit('render_pdf.py 需要所有 HTML 在同一目录；当前：%s'
                 % ', '.join(str(d) for d in dirs))
    src_dir = files[0].parent

    work = Path(args.work).resolve()
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)
    work_src = work / 'src'

    def ignore(dirpath, names):
        out = []
        for n in names:
            p = (Path(dirpath) / n).resolve()
            if p == work or work in p.parents or n in ('_build', '_cache'):
                out.append(n)
            elif p.suffix.lower() in ('.pptx', '.pdf'):
                out.append(n)
        return out

    shutil.copytree(src_dir, work_src, ignore=ignore)

    zoom = zoom_css(w, h)
    frame_pages = []
    for i, f in enumerate(files, 1):
        rel = f.name
        html = f.read_text(encoding='utf-8')
        html = re.sub(r'<base[^>]*>', '', html, flags=re.I)
        html = re.sub(r'(<head[^>]*>)', r'\1<base href="%s">' % file_base_href(work_src),
                      html, count=1)
        html = html.replace('</head>', zoom + '</head>')
        name = 'p%02d.html' % i
        (work_src / name).write_text(html, encoding='utf-8')
        frame_pages.append('<div class="page"><iframe src="%s"></iframe></div>' % name)

    combined = ('<!doctype html><html><head><meta charset="utf-8">%s</head><body>%s</body></html>'
                % (combined_css(w, h), '\n'.join(frame_pages)))
    combined_path = work_src / '_combined.html'
    combined_path.write_text(combined, encoding='utf-8')
    out = Path(args.out).resolve()
    chrome_pdf(combined_path, out)
    print('saved %s (%d pages, text selectable)' % (out, len(files)))
    if not args.keep_work:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
