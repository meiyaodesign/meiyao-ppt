# -*- coding: utf-8 -*-
"""Read a PDF into text + page images on macOS, Windows and Linux.

Backends, in order:
  1. PyMuPDF (fitz)      text + images, best quality
  2. pypdfium2           text + images, no extra system deps
  3. pdfplumber + PIL    text only + optional page images via pypdfium2
  4. macOS PDFKit        fallback when no Python PDF library is installed

Outputs:
  content.md      page-by-page text
  inventory.json  page count, text per page, image paths
  pages/pNN.png   page thumbnails (unless --no-pages)

Scanned PDFs without a text layer are reported, not OCR'd. Ask for the source
docx or a text outline instead of guessing numbers from images.

Usage:
    python3 pdf_ingest.py report.pdf --out decks/x/ingest/pdf
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

JXA = r"""
ObjC.import('PDFKit');
ObjC.import('AppKit');
function run(argv) {
  var path = argv[0];
  var outdir = argv[1];
  var wantPages = argv[2] === '1';
  var doc = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(path));
  if (!doc) return JSON.stringify({error: 'cannot open pdf'});
  var n = Number(doc.pageCount);
  var res = {pages: n, texts: [], images: [], errors: []};
  for (var i = 0; i < n; i++) {
    var page = doc.pageAtIndex(i);
    var s = page.string;
    res.texts.push((s && s.js) ? s.js : '');
    if (wantPages) {
      try {
        var img = page.thumbnailOfSizeForBox($.NSMakeSize(1600, 1600), 0);
        var rep = $.NSBitmapImageRep.imageRepWithData(img.TIFFRepresentation);
        var png = rep.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $());
        var fn = 'p' + (i + 1) + '.png';
        png.writeToFileAtomically(outdir + '/' + fn, true);
        res.images.push('pages/' + fn);
      } catch (e) {
        res.errors.push('page ' + (i + 1) + ': ' + e);
      }
    }
  }
  return JSON.stringify(res);
}
"""


def run_pdfkit(pdf, out, want_pages=True):
    js = out / '_pdfkit.js'
    js.write_text(JXA, encoding='utf-8')
    pages = out / 'pages'
    pages.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(['osascript', '-l', 'JavaScript', str(js), str(pdf), str(pages),
                        '1' if want_pages else '0'],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[-1200:])
    try:
        return json.loads(r.stdout.strip())
    except json.JSONDecodeError as e:
        raise RuntimeError('PDFKit 返回无法解析：%s\n%s' % (e, r.stdout[-800:]))


def run_pymupdf(pdf, out, want_pages=True):
    import fitz  # PyMuPDF
    doc = fitz.open(str(pdf))
    pages = out / 'pages'
    pages.mkdir(parents=True, exist_ok=True)
    rep = {'pages': doc.page_count, 'texts': [], 'images': [], 'errors': []}
    for i in range(doc.page_count):
        page = doc.load_page(i)
        rep['texts'].append(page.get_text('text') or '')
        if want_pages:
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            name = 'p%d.png' % (i + 1)
            pix.save(str(pages / name))
            rep['images'].append('pages/' + name)
    doc.close()
    return rep


def run_pypdfium2(pdf, out, want_pages=True):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(str(pdf))
    pages = out / 'pages'
    pages.mkdir(parents=True, exist_ok=True)
    rep = {'pages': len(doc), 'texts': [], 'images': [], 'errors': []}
    # 2x -> about 144 dpi for a Letter page
    scale = 2.0
    for i in range(len(doc)):
        page = doc[i]
        try:
            rep['texts'].append(page.get_textpage().get_text_range() or '')
        except Exception as e:  # noqa: BLE001
            rep['texts'].append('')
            rep['errors'].append('page %d text: %s' % (i + 1, e))
        if want_pages:
            try:
                bitmap = page.render(scale=scale)
                name = 'p%d.png' % (i + 1)
                bitmap.to_pil().save(str(pages / name))
                rep['images'].append('pages/' + name)
            except Exception as e:  # noqa: BLE001
                rep['errors'].append('page %d image: %s' % (i + 1, e))
    return rep


def run_pdfplumber(pdf, out, want_pages=True):
    import pdfplumber
    pages = out / 'pages'
    pages.mkdir(parents=True, exist_ok=True)
    rep = {'pages': 0, 'texts': [], 'images': [], 'errors': []}
    with pdfplumber.open(str(pdf)) as doc:
        rep['pages'] = len(doc.pages)
        for i, page in enumerate(doc.pages, 1):
            rep['texts'].append(page.extract_text() or '')
            if want_pages:
                im = page.to_image(resolution=144).original
                name = 'p%d.png' % i
                im.save(str(pages / name))
                rep['images'].append('pages/' + name)
    return rep


def reader_chain():
    return [
        ('PyMuPDF', run_pymupdf),
        ('pypdfium2', run_pypdfium2),
        ('pdfplumber', run_pdfplumber),
    ]


def ingest(pdf, out, want_pages=True, prefer=''):
    errors = []
    if prefer:
        chosen = [(n, f) for n, f in reader_chain() if n == prefer]
    else:
        chosen = reader_chain()
    for name, fn in chosen:
        try:
            rep = fn(pdf, out, want_pages=want_pages)
            if rep.get('pages'):
                return rep, name
        except ImportError:
            errors.append('%s: 未安装' % name)
        except Exception as e:  # noqa: BLE001
            errors.append('%s: %s' % (name, str(e)[:300]))
    if sys.platform == 'darwin':
        try:
            return run_pdfkit(pdf, out, want_pages=want_pages), 'macOS PDFKit'
        except Exception as e:  # noqa: BLE001
            errors.append('PDFKit: %s' % str(e)[:300])
    raise RuntimeError(
        'PDF 读取失败。请安装 PyMuPDF（pip install pymupdf）或 pypdfium2；'
        '也可以先把 PDF 导出为 docx/图片。\n' + '\n'.join(errors))


def content_md(rep, pdf):
    lines = ['# PDF 文字稿', '', '来源：`%s` · %d 页' % (pdf, rep['pages']), '']
    for i, text in enumerate(rep['texts'], 1):
        lines.append('## 第 %02d 页' % i)
        lines.append('')
        lines.append(text.strip() if text and text.strip() else '（无文字层）')
        lines.append('')
    return '\n'.join(lines) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description='read a PDF into text + page thumbnails')
    ap.add_argument('pdf')
    ap.add_argument('--out', required=True)
    ap.add_argument('--no-pages', action='store_true')
    ap.add_argument('--backend', default='', choices=['', 'PyMuPDF', 'pypdfium2',
                                                      'pdfplumber', 'macOS PDFKit'])
    args = ap.parse_args(argv)

    pdf = Path(args.pdf)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        rep, backend = ingest(pdf, out, want_pages=not args.no_pages,
                              prefer=args.backend)
    except RuntimeError as e:
        raise SystemExit(str(e))

    empty = [i for i, t in enumerate(rep['texts'], 1) if not (t or '').strip()]
    rep.update({'source': str(pdf), 'empty_text_pages': empty,
                'has_text_layer': len(empty) < max(1, rep['pages']),
                'backend': backend})
    (out / 'inventory.json').write_text(json.dumps(rep, ensure_ascii=False, indent=2),
                                        encoding='utf-8')
    (out / 'content.md').write_text(content_md(rep, pdf), encoding='utf-8')
    print('saved %s' % (out / 'content.md'))
    print('  %d pages · %d with text · %d page images · backend %s'
          % (rep['pages'], rep['pages'] - len(empty), len(rep.get('images') or []),
             backend))
    if not rep['has_text_layer']:
        print('  ! 这份 PDF 没有文字层；默认不做 OCR，请提供 docx/原始表格或清晰截图。')
    elif empty:
        print('  ! %d 页没有文字层（可能是扫描页）：%s'
              % (len(empty), ', '.join(map(str, empty[:12]))))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
