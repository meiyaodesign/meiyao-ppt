# -*- coding: utf-8 -*-
"""Render a .pptx with WPS Office (wpscli) as a third compatibility target.

WPS often matches Chinese business-recipient rendering better than LibreOffice,
but it is not a substitute for Microsoft PowerPoint. Use it as an additional
golden-render target, especially when the audience uses WPS.

WPS CLI is sandboxed on macOS: the input must live under ~/Documents (or a
user-authorized folder). This script copies the deck there, converts, and moves
the PDF/pages back.

Usage:
    python3 wps_render.py deck.pptx --out build/wps-render
"""
import argparse
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import shutil

WPS = Path('/Applications/wpsoffice.app/Contents/MacOS/wpscli')
if not WPS.exists():
    _w = shutil.which('wpscli')
    WPS = Path(_w) if _w else WPS


def main(argv=None):
    ap = argparse.ArgumentParser(description='WPS ppt2pdf + page images')
    ap.add_argument('pptx')
    ap.add_argument('--out', default='build/wps-render')
    ap.add_argument('--keep-work', action='store_true')
    ap.add_argument('--timeout', type=int, default=300)
    args = ap.parse_args(argv)

    if not WPS.exists():
        print('没有找到 WPS CLI：%s' % WPS)
        print('请用 WPS 打开 PPTX 导出 PDF，再运行 pdf_ingest.py。')
        return 2

    deck = Path(args.pptx).resolve()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    work = Path.home() / 'Documents' / '.meiyao-ppt-wps' / uuid.uuid4().hex[:8]
    work.mkdir(parents=True, exist_ok=True)
    local = work / deck.name
    shutil.copy2(deck, local)
    pdf = work / (deck.stem + '.pdf')

    try:
        r = subprocess.run([str(WPS), 'ppt2pdf', str(local), '-o', str(pdf),
                            '--timeout', str(args.timeout)],
                           capture_output=True, text=True,
                           timeout=args.timeout + 30)
    except subprocess.TimeoutExpired:
        print('WPS 转换超时；可能是登录/VIP 弹窗。请在 WPS 里登录后重试。')
        return 1
    if r.returncode != 0 or not pdf.exists():
        print((r.stdout or '') + (r.stderr or ''))
        print('WPS 转换失败；如果提示 VIP/登录，请在 WPS 里登录后再试。')
        return 1

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from pdf_ingest import ingest
    rep, backend = ingest(pdf, out, want_pages=True)
    shutil.copy2(pdf, out / pdf.name)
    (out / 'wps-render.md').write_text(
        '# WPS 渲染\n\n来源：`%s`\n\nPDF：`%s`\n\n页面图：`pages/`\n\n'
        'WPS 只作为兼容性目标，不替代 Microsoft PowerPoint。\n'
        % (deck, pdf.name), encoding='utf-8')
    print('saved %s (%d pages, backend %s)' % (out / 'pages', rep.get('pages', 0), backend))
    if not args.keep_work:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
