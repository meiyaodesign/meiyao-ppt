#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-command parallel QA + Build + Strict Inspect + Optional Real Render for meiyao-ppt.

Runs lint_pages.py and visual_qa.py concurrently, then builds the native-editable
PPTX (with optional --animate and --safe-font), runs inspect_deck.py --strict,
and optionally renders real LibreOffice PNGs.

Usage:
    python3 quick_build.py --src decks/demo/slides --out decks/demo/final.pptx \\
        --deck decks/demo --animate executive [--safe-font] [--real]
"""
import argparse
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _run(cmd, label):
    res = subprocess.run(cmd, capture_output=True, text=True)
    return label, res.returncode, res.stdout, res.stderr


def main():
    ap = argparse.ArgumentParser(description='One-command parallel QA + build + strict inspect')
    ap.add_argument('--src', required=True, help='Slides HTML directory')
    ap.add_argument('--out', required=True, help='Output PPTX path')
    ap.add_argument('--deck', default='', help='Deck root directory (defaults to parent of --src)')
    ap.add_argument('--animate', choices=('none', 'executive', 'storytelling', 'minimal'), default='none')
    ap.add_argument('--safe-font', action='store_true')
    ap.add_argument('--real', action='store_true', help='Also run LibreOffice real_render.py')
    ap.add_argument('--pages', default='', help='Optional comma-separated page numbers for partial real_render')
    ap.add_argument('--jobs', type=int, default=4)
    args = ap.parse_args()

    src_dir = Path(args.src).resolve()
    deck_dir = Path(args.deck).resolve() if args.deck else src_dir.parent
    build_dir = deck_dir / 'build'
    build_dir.mkdir(parents=True, exist_ok=True)
    py = sys.executable
    glob_pat = str(src_dir / '*.html')

    # 1. Parallel lint_pages + visual_qa
    lint_cmd = [py, str(HERE / 'lint_pages.py'), glob_pat, '--out', str(build_dir / 'lint'), '--jobs', str(args.jobs)]
    vqa_cmd = [py, str(HERE / 'visual_qa.py'), glob_pat, '--out', str(build_dir / 'visual'),
               '--json', str(build_dir / 'visual' / 'report.json'), '--deck', str(deck_dir),
               '--incremental', '--fail-on', 'error', '--jobs', str(args.jobs)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(_run, lint_cmd, 'lint_pages'), pool.submit(_run, vqa_cmd, 'visual_qa')]
        for f in futs:
            label, rc, out, err = f.result()
            print(f'=== {label} (rc={rc}) ===')
            if out.strip():
                print(out.strip())
            if err.strip():
                print(err.strip(), file=sys.stderr)
            if rc != 0:
                raise SystemExit(rc)

    # 2. Build PPTX
    build_cmd = [
        py, str(HERE / 'build_deck.py'),
        '--src', str(src_dir), '--out', str(Path(args.out).resolve()),
        '--verify-text', '--jobs', str(args.jobs),
        '--editable-report', str(build_dir / 'editable.md'),
        '--editable-json', str(build_dir / 'editable.json'),
        '--text-source', str(build_dir / 'full-text.json'),
    ]
    if args.animate and args.animate != 'none':
        build_cmd += ['--animate', args.animate]
    if args.safe_font:
        build_cmd += ['--safe-font']
    subprocess.run(build_cmd, check=True)

    # 3. Strict PPTX inspection
    subprocess.run([
        py, str(HERE / 'inspect_deck.py'), str(Path(args.out).resolve()),
        '--json', str(build_dir / 'inspect.json'), '--md', str(build_dir / 'inspect.md'), '--strict',
    ], check=True)

    # 4. Optional real render
    if args.real:
        rr_cmd = [py, str(HERE / 'real_render.py'), str(Path(args.out).resolve()), '--out', str(build_dir / 'real')]
        if args.pages:
            rr_cmd += ['--pages', args.pages]
        subprocess.run(rr_cmd, check=True)


if __name__ == '__main__':
    main()
