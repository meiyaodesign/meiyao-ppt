# -*- coding: utf-8 -*-
"""Local Vision index: image classification labels + OCR text (macOS).

Compiles vision_index.swift once, then writes <library>/_index/vision.json.
No model download; uses Apple Vision framework.

Usage:
    python3 vision_index.py "$HOME/Documents/PPT素材"
    python3 vision_index.py ./assets --out /tmp/vision.json --max 50
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
SRC = SKILL / 'scripts' / 'vision_index.swift'
BIN = SKILL / 'scripts' / 'bin' / 'vision_index'


def ensure_binary():
    if sys.platform != 'darwin':
        raise SystemExit(
            'vision_index 依赖 macOS Vision 框架。Windows/Linux 可跳过这一步：'
            'index_assets.py 仍会给出分类/主色/联系表，只是没有 OCR 与场景标签。'
            ' 如需 OCR，装 pytesseract + Tesseract，并给 match_assets 传 OCR json。')
    if BIN.exists() and BIN.stat().st_mtime >= SRC.stat().st_mtime:
        return BIN
    BIN.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(['swiftc', '-O', str(SRC), '-o', str(BIN)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit('Swift 编译失败：\n' + (r.stderr or r.stdout)[-2000:])
    return BIN


def main(argv=None):
    ap = argparse.ArgumentParser(description='Vision labels + OCR for a material library')
    ap.add_argument('library')
    ap.add_argument('--out', default='')
    ap.add_argument('--max', type=int, default=100000)
    ap.add_argument('--incremental', action='store_true')
    args = ap.parse_args(argv)

    root = Path(args.library).resolve()
    out = Path(args.out) if args.out else root / '_index' / 'vision.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    binary = ensure_binary()
    since = 0.0
    old = []
    if args.incremental and out.exists():
        old = json.loads(out.read_text(encoding='utf-8'))
        since = max((v.get('mtime') or 0) for v in old) if old else 0.0
    r = subprocess.run([str(binary), str(root), str(out), str(args.max), str(since)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit((r.stderr or r.stdout)[-2000:])
    if args.incremental and old:
        new = json.loads(out.read_text(encoding='utf-8'))
        merged = {v.get('rel') or v.get('path'): v for v in old}
        for v in new:
            merged[v.get('rel') or v.get('path')] = v
        out.write_text(json.dumps(list(merged.values()), ensure_ascii=False, indent=2),
                       encoding='utf-8')
    print(r.stdout.strip())
    print('saved %s' % out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
