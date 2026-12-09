# -*- coding: utf-8 -*-
"""Try a real PowerPoint/Keynote/LibreOffice render instead of the browser proxy.

On machines with LibreOffice this converts the .pptx to PDF and renders every
page with a cross-platform PDF backend (PyMuPDF / pypdfium2 / PDFKit). Without a
real renderer it prints the manual check and exits 2 — it never pretends the
browser preview is PowerPoint.

Usage:
    python3 real_render.py deck.pptx --out build/real
"""
import argparse
import shutil
import subprocess
import sys
import hashlib
import json
import tempfile
from pathlib import Path
from font_support import libreoffice_env
from platform_compat import find_soffice


def main(argv=None):
    ap = argparse.ArgumentParser(description='real PPTX render via LibreOffice + PDFKit')
    ap.add_argument('pptx')
    ap.add_argument('--out', default='build/real')
    ap.add_argument('--force', action='store_true', help='re-render even if a cached PDF exists')
    ap.add_argument('--pages', default='', help='optional comma-separated 1-based page numbers to render (e.g. 4,6,9)')
    args = ap.parse_args(argv)

    deck = Path(args.pptx).resolve()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    pdf = out / (deck.stem + '.pdf')
    pages = out / 'pages'
    soffice = find_soffice()
    if not soffice:
        print('没有找到 LibreOffice，无法自动做真实渲染。')
        print('请用 PowerPoint / Keynote 打开这份 PPTX，确认代表页和最终稿：')
        print('  %s' % deck.resolve())
        print('把确认结果写进 change-notes.md。')
        return 2

    env = libreoffice_env()
    config = Path(env.get('FONTCONFIG_FILE', '/nonexistent'))
    signature = dict(source=hashlib.sha256(deck.read_bytes()).hexdigest(),
                     renderer=soffice, renderer_mtime=Path(soffice).stat().st_mtime_ns,
                     version=2, fontconfig={})
    for file in (config, config.parent / 'template-fonts.conf'):
        if file.is_file():
            signature['fontconfig'][str(file)] = hashlib.sha256(file.read_bytes()).hexdigest()
    cache = out / 'render-signature.json'
    if not args.force and pdf.exists() and pages.exists() and cache.exists():
        try:
            same = json.loads(cache.read_text()) == signature
        except (ValueError, OSError):
            same = False
        if same:
            print('cached %s (%d page images)' % (pdf, len(list(pages.glob('*.png')))))
            return 0
    # A unique profile avoids conversion being silently routed to a running
    # office window. A fresh output directory prevents stale PDFs passing.
    with tempfile.TemporaryDirectory(prefix='office-render-', dir=str(out)) as tmp:
        tmp = Path(tmp)
        converted = tmp / pdf.name
        result = subprocess.run([soffice, '-env:UserInstallation=' + (tmp / 'profile').as_uri(),
                                 '--headless', '--convert-to',
                                 'pdf:impress_pdf_Export:{"ExportHiddenSlides":{"type":"boolean","value":"true"}}',
                                 '--outdir', str(tmp), str(deck)],
                                check=True, timeout=90, env=env, capture_output=True, text=True)
        if not converted.is_file():
            raise SystemExit('LibreOffice 没有生成本次文件的 PDF：' + result.stdout + result.stderr)
        import zipfile
        from pdf_ingest import ingest
        # PDF loading below performs a real decode; do not accept a successful
        # process exit by itself. Page count is checked against the source.
        import xml.etree.ElementTree as ET
        with zipfile.ZipFile(deck) as z:
            root = ET.fromstring(z.read('ppt/presentation.xml'))
            expected = len(root.findall('.//{http://schemas.openxmlformats.org/presentationml/2006/main}sldId'))
        checked, _ = ingest(converted, tmp / 'verify', want_pages=False)
        actual = checked.get('pages', 0)
        if actual != expected:
            raise SystemExit('真实渲染页数不符：期望 %d，实际 %d' % (expected, actual))
        shutil.copy2(converted, pdf)
    if args.pages.strip():
        wanted = sorted({int(x.strip()) for x in args.pages.split(',') if x.strip().isdigit()})
        pages.mkdir(parents=True, exist_ok=True)
        import fitz
        doc = fitz.open(str(pdf))
        rendered = 0
        for pno in wanted:
            if 1 <= pno <= len(doc):
                pix = doc[pno - 1].get_pixmap(dpi=150)
                pix.save(str(pages / f'p{pno}.png'))
                rendered += 1
        doc.close()
        print('partial render %d pages -> %s (%s)' % (rendered, pages, ','.join(str(x) for x in wanted)))
        return 0
    if pages.exists():
        shutil.rmtree(pages)

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from pdf_ingest import ingest
    rep, backend = ingest(pdf, out, want_pages=True)
    cache.write_text(json.dumps(signature, ensure_ascii=False, indent=2), encoding='utf-8')
    (out / 'real-render.md').write_text(
        '# 真实渲染\n\n来源：`%s`\n\nPDF：`%s`\n\n页面图：`pages/`\n\n'
        '这是 LibreOffice 的渲染结果；和 PowerPoint 仍可能有字体差异，交付前请再看一眼。\n'
        % (deck, pdf.name), encoding='utf-8')
    print('saved %s (backend %s)' % (out / 'real-render.md', backend))
    print('  %d pages -> %s' % (rep.get('pages', 0), out / 'pages'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
