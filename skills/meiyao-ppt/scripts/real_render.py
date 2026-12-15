# -*- coding: utf-8 -*-
"""Try a real PowerPoint/Keynote/LibreOffice render instead of the browser proxy.

On machines with LibreOffice this converts the .pptx to PDF and renders every
page with a cross-platform PDF backend (PyMuPDF / pypdfium2 / PDFKit). Without a
real renderer it prints the manual check and exits 2 — it never pretends the
browser preview is PowerPoint.

Cache integrity (v2.1):
- Verifies source PPTX sha256, renderer binary & mtime, fontconfig hashes, and
  expected PPTX slide count.
- Verifies cached PDF is decodable and matches the expected slide count.
- Verifies every required PNG exists, is a valid decodable PNG, and (for full
  renders) no stale extra PNGs from other versions exist.
- If the cached PDF and signature are valid but some PNGs are missing/corrupt,
  rebuilds only the missing PNGs from the cached PDF without re-running LibreOffice.
- Partial renders (--pages) never masquerade as a full render cache hit.

Usage:
    python3 real_render.py deck.pptx --out build/real
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from font_support import libreoffice_env
from platform_compat import find_soffice

CACHE_VERSION = 3
PAGE_PNG_RE = re.compile(r'^p(\d+)\.png$')


def _expected_pptx_pages(deck: Path) -> int:
    with zipfile.ZipFile(deck) as z:
        root = ET.fromstring(z.read('ppt/presentation.xml'))
        return len(root.findall('.//{http://schemas.openxmlformats.org/presentationml/2006/main}sldId'))


def _is_valid_png(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size < 24:
        return False
    try:
        from PIL import Image
        with Image.open(path) as im:
            if im.format != 'PNG':
                return False
            im.verify()
        return True
    except ImportError:
        with path.open('rb') as f:
            return f.read(8) == b'\x89PNG\r\n\x1a\n'
    except Exception:
        return False


def _verify_pdf_pages(pdf: Path, expected_pages: int) -> bool:
    if not pdf.is_file() or pdf.stat().st_size == 0 or expected_pages <= 0:
        return False
    try:
        import fitz
        doc = fitz.open(str(pdf))
        try:
            return doc.page_count == expected_pages
        finally:
            doc.close()
    except ImportError:
        pass
    except Exception:
        return False

    try:
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(str(pdf))
        return len(doc) == expected_pages
    except ImportError:
        pass
    except Exception:
        return False

    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from pdf_ingest import ingest
        with tempfile.TemporaryDirectory(prefix='pdf-verify-') as tmp:
            checked, _ = ingest(pdf, Path(tmp), want_pages=False)
            return checked.get('pages', 0) == expected_pages
    except Exception:
        return False


def _render_pages_from_pdf(pdf: Path, pages_dir: Path, page_numbers: list[int]) -> int:
    pages_dir.mkdir(parents=True, exist_ok=True)
    rendered = 0
    try:
        import fitz
        doc = fitz.open(str(pdf))
        try:
            for pno in page_numbers:
                if 1 <= pno <= doc.page_count:
                    pix = doc[pno - 1].get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                    pix.save(str(pages_dir / f'p{pno}.png'))
                    rendered += 1
        finally:
            doc.close()
        return rendered
    except ImportError:
        pass

    try:
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(str(pdf))
        for pno in page_numbers:
            if 1 <= pno <= len(doc):
                bitmap = doc[pno - 1].render(scale=2.0)
                bitmap.to_pil().save(str(pages_dir / f'p{pno}.png'))
                rendered += 1
        return rendered
    except ImportError:
        pass

    # Fallback: full pdf_ingest into temp dir and copy requested pages
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from pdf_ingest import ingest
    with tempfile.TemporaryDirectory(prefix='pdf-pages-') as tmp:
        tmp_path = Path(tmp)
        ingest(pdf, tmp_path, want_pages=True)
        for pno in page_numbers:
            src = tmp_path / 'pages' / f'p{pno}.png'
            if src.is_file():
                shutil.copy2(src, pages_dir / f'p{pno}.png')
                rendered += 1
    return rendered


def _inspect_pages_dir(pages_dir: Path, expected_pages: int, wanted: list[int] | None):
    """Return (missing_or_corrupt_page_nums, stale_extra_paths, valid_page_nums)."""
    required = list(range(1, expected_pages + 1)) if not wanted else [p for p in wanted if 1 <= p <= expected_pages]
    allowed_names = {f'p{n}.png' for n in range(1, expected_pages + 1)}
    missing_or_bad = []
    valid = []
    for pno in required:
        png = pages_dir / f'p{pno}.png'
        if _is_valid_png(png):
            valid.append(pno)
        else:
            missing_or_bad.append(pno)

    stale_extra = []
    if pages_dir.is_dir():
        for f in sorted(pages_dir.glob('*.png')):
            if f.name not in allowed_names:
                stale_extra.append(f)
    return missing_or_bad, stale_extra, valid


def _write_cache_meta(cache: Path, signature: dict, expected_pages: int, pages_dir: Path):
    all_valid = []
    for pno in range(1, expected_pages + 1):
        if _is_valid_png(pages_dir / f'p{pno}.png'):
            all_valid.append(pno)
    allowed_names = {f'p{n}.png' for n in range(1, expected_pages + 1)}
    extra = [f.name for f in pages_dir.glob('*.png') if f.name not in allowed_names] if pages_dir.is_dir() else []
    meta = {
        'version': CACHE_VERSION,
        'signature': signature,
        'expected_pages': expected_pages,
        'rendered_pages': all_valid,
        'complete': (len(all_valid) == expected_pages and not extra),
    }
    cache.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
    return meta


def _write_render_md(out: Path, deck: Path, pdf: Path):
    (out / 'real-render.md').write_text(
        '# 真实渲染\n\n来源：`%s`\n\nPDF：`%s`\n\n页面图：`pages/`\n\n'
        '这是 LibreOffice 的渲染结果；和 PowerPoint 仍可能有字体差异，交付前请再看一眼。\n'
        % (deck, pdf.name), encoding='utf-8')


def main(argv=None):
    ap = argparse.ArgumentParser(description='real PPTX render via LibreOffice + PDF backend')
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

    expected = _expected_pptx_pages(deck)
    wanted = []
    if args.pages.strip():
        wanted = sorted({int(x.strip()) for x in args.pages.split(',') if x.strip().isdigit()})
        invalid = [p for p in wanted if p < 1 or p > expected]
        if invalid:
            raise SystemExit('请求的页码超出范围 (1..%d): %s' % (expected, invalid))

    env = libreoffice_env()
    config = Path(env.get('FONTCONFIG_FILE', '/nonexistent'))
    signature = dict(
        source=hashlib.sha256(deck.read_bytes()).hexdigest(),
        expected_pages=expected,
        renderer=soffice,
        renderer_mtime=Path(soffice).stat().st_mtime_ns,
        version=CACHE_VERSION,
        fontconfig={},
    )
    for file in (config, config.parent / 'template-fonts.conf'):
        if file.is_file():
            signature['fontconfig'][str(file)] = hashlib.sha256(file.read_bytes()).hexdigest()

    cache = out / 'render-signature.json'
    if not args.force and cache.exists() and pdf.is_file():
        try:
            cached_meta = json.loads(cache.read_text(encoding='utf-8'))
            sig_same = (
                isinstance(cached_meta, dict)
                and cached_meta.get('version') == CACHE_VERSION
                and cached_meta.get('signature') == signature
            )
        except (ValueError, OSError):
            cached_meta = {}
            sig_same = False

        if sig_same and _verify_pdf_pages(pdf, expected):
            missing_or_bad, stale_extra, _ = _inspect_pages_dir(pages, expected, wanted or None)
            if not wanted:
                if cached_meta.get('complete') is True and not missing_or_bad and not stale_extra:
                    print('cached %s (%d page images)' % (pdf, expected))
                    return 0
                # Same valid version & valid PDF: clean stale pages and rebuild only missing/bad PNGs
                for stale in stale_extra:
                    stale.unlink(missing_ok=True)
                if missing_or_bad:
                    _render_pages_from_pdf(pdf, pages, missing_or_bad)
                meta = _write_cache_meta(cache, signature, expected, pages)
                if not meta['complete']:
                    raise SystemExit('从缓存 PDF 补图失败，未能补齐全部 %d 页' % expected)
                _write_render_md(out, deck, pdf)
                print('rebuilt %d missing page(s) from cached PDF %s (%d page images total)' % (
                    len(missing_or_bad), pdf, expected))
                return 0
            else:
                # Partial render request against valid same-version PDF
                for stale in stale_extra:
                    stale.unlink(missing_ok=True)
                if not missing_or_bad:
                    print('cached partial %s (pages %s)' % (pdf, ','.join(str(x) for x in wanted)))
                    return 0
                rendered = _render_pages_from_pdf(pdf, pages, missing_or_bad)
                _write_cache_meta(cache, signature, expected, pages)
                print('partial render %d missing page(s) from cached PDF -> %s (%s)' % (
                    rendered, pages, ','.join(str(x) for x in missing_or_bad)))
                return 0

    # Full conversion needed: convert in fresh temp dir, verify PDF, wipe stale pages
    with tempfile.TemporaryDirectory(prefix='office-render-', dir=str(out)) as tmp:
        tmp = Path(tmp)
        converted = tmp / pdf.name
        result = subprocess.run(
            [
                soffice, '-env:UserInstallation=' + (tmp / 'profile').as_uri(),
                '--headless', '--convert-to',
                'pdf:impress_pdf_Export:{"ExportHiddenSlides":{"type":"boolean","value":"true"}}',
                '--outdir', str(tmp), str(deck),
            ],
            check=True, timeout=90, env=env, capture_output=True, text=True,
        )
        if not converted.is_file():
            raise SystemExit('LibreOffice 没有生成本次文件的 PDF：' + result.stdout + result.stderr)
        if not _verify_pdf_pages(converted, expected):
            raise SystemExit('真实渲染 PDF 校验失败或页数不符：期望 %d 页' % expected)
        shutil.copy2(converted, pdf)

    # Always wipe old pages/ when source/signature changed so old pages never mix in
    if pages.exists():
        shutil.rmtree(pages)
    pages.mkdir(parents=True, exist_ok=True)

    if wanted:
        rendered = _render_pages_from_pdf(pdf, pages, wanted)
        _write_cache_meta(cache, signature, expected, pages)
        print('partial render %d pages -> %s (%s)' % (rendered, pages, ','.join(str(x) for x in wanted)))
        return 0

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from pdf_ingest import ingest
    rep, backend = ingest(pdf, out, want_pages=True)
    missing_or_bad, _, _ = _inspect_pages_dir(pages, expected, None)
    if missing_or_bad:
        raise SystemExit('真实渲染后缺少有效页面图：%s' % missing_or_bad)
    _write_cache_meta(cache, signature, expected, pages)
    _write_render_md(out, deck, pdf)
    print('saved %s (backend %s)' % (out / 'real-render.md', backend))
    print('  %d pages -> %s' % (rep.get('pages', 0), out / 'pages'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
