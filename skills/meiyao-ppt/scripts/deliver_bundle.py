#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-command delivery bundle generator for meiyao-ppt.

Produces in --out-dir:
  1. <name>_高颜动画版.pptx      (native-editable + animations)
  2. <name>_微软雅黑外发版.pptx  (cross-machine Microsoft YaHei + animations)
  3. <name>_逐页预览.pdf         (LibreOffice HD PDF preview)
  4. <name>_演讲逐字稿.md        (auto-compiled from slide <meta name="notes">)
"""
import argparse
import glob
import html
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def extract_notes_md(src_dir, deck_name):
    pages = sorted(glob.glob(os.path.join(src_dir, '*.html')))
    lines = [f'# {deck_name} · 演讲逐字稿', '']
    for idx, p in enumerate(pages, start=1):
        txt = Path(p).read_text(encoding='utf-8', errors='ignore')
        m_notes = re.search(r'<meta\s+name="notes"\s+content="([^"]*)"', txt, re.I)
        notes = html.unescape(m_notes.group(1)).strip() if m_notes else '（本页无备注）'
        m_title = re.search(r'class="(?:header-title|title-main|main-title)"[^>]*>([^<]+)<', txt)
        title = html.unescape(m_title.group(1)).strip() if m_title else Path(p).stem
        lines.append(f'## P{idx:02d} · {title}')
        lines.append('')
        lines.append(notes)
        lines.append('')
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser(description='Generate complete PPTX + Safe-Font PPTX + PDF + Speaker Notes bundle')
    ap.add_argument('--src', required=True, help='Slides HTML directory')
    ap.add_argument('--out-dir', required=True, help='Delivery output directory')
    ap.add_argument('--name', required=True, help='Base delivery file name')
    ap.add_argument('--animate', choices=('none', 'executive', 'storytelling', 'minimal'), default='executive')
    args = ap.parse_args()

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    py = sys.executable
    build_py = str(HERE / 'build_deck.py')

    primary_pptx = out_dir / f'{args.name}_高颜动画版.pptx'
    safe_pptx = out_dir / f'{args.name}_微软雅黑外发版.pptx'
    notes_md = out_dir / f'{args.name}_演讲逐字稿.md'

    # 1 & 2. Build High-res animated PPTX and Microsoft YaHei PPTX in parallel (0 extra tokens)
    from concurrent.futures import ThreadPoolExecutor
    cmd_primary = [py, build_py, '--src', args.src, '--out', str(primary_pptx), '--animate', args.animate]
    cmd_safe = [py, build_py, '--src', args.src, '--out', str(safe_pptx), '--safe-font', '--animate', args.animate]
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(subprocess.run, cmd_primary, check=True)
        f2 = pool.submit(subprocess.run, cmd_safe, check=True)
        f1.result()
        f2.result()
    # 3. Speaker notes Markdown
    notes_md.write_text(extract_notes_md(args.src, args.name), encoding='utf-8')
    print(f'speaker notes -> {notes_md}')
    # 4. HD PDF via shared real_render cache (build/real) or real_render.py fallback
    final_pdf = out_dir / f'{args.name}_逐页预览.pdf'
    cached_pdf = None
    src_parent = Path(args.src).resolve().parent
    real_dir = src_parent / 'build' / 'real'
    sig_path = real_dir / 'render-signature.json'
    if sig_path.is_file():
        try:
            import hashlib, json as _json
            sys.path.insert(0, str(HERE))
            import real_render
            pptx_sha = hashlib.sha256(primary_pptx.read_bytes()).hexdigest()
            expected_pages = real_render._expected_pptx_pages(primary_pptx)
            sig = _json.loads(sig_path.read_text(encoding='utf-8'))
            sig_source = (sig.get('signature') or {}).get('source') if isinstance(sig.get('signature'), dict) else sig.get('source')
            is_complete = sig.get('complete', True) if sig.get('version', 2) >= 3 else True
            if sig_source == pptx_sha and is_complete:
                cand_pdf = real_dir / f'{primary_pptx.stem}.pdf'
                if not cand_pdf.is_file():
                    pdfs = list(real_dir.glob('*.pdf'))
                    cand_pdf = pdfs[0] if pdfs else cand_pdf
                if cand_pdf.is_file() and real_render._verify_pdf_pages(cand_pdf, expected_pages):
                    cached_pdf = cand_pdf
        except Exception:
            cached_pdf = None
    if cached_pdf:
        shutil.copy2(str(cached_pdf), str(final_pdf))
        print(f'pdf preview (cached) -> {final_pdf}')
    else:
        r = subprocess.run([py, str(HERE / 'real_render.py'), str(primary_pptx), '--out', str(real_dir)], check=False)
        generated_pdf = real_dir / f'{primary_pptx.stem}.pdf'
        if r.returncode == 0 and generated_pdf.is_file():
            shutil.copy2(str(generated_pdf), str(final_pdf))
            print(f'pdf preview -> {final_pdf}')
        else:
            print('LibreOffice not found or render skipped; skipped PDF preview.')

    print(f'\nDelivery bundle ready in: {out_dir}')


if __name__ == '__main__':
    main()
