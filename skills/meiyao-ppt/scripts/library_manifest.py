# -*- coding: utf-8 -*-
"""Inventory non-image assets in a material library.

index_assets.py indexes pictures; this script lists templates, layouts, deck
sources, brand files and chart sources so the plan can point at real references
instead of guessing from filenames.

Usage:
    python3 library_manifest.py "$HOME/Documents/PPT素材"
    python3 library_manifest.py "$HOME/Documents/PPT素材" --out /tmp/manifest
"""
import argparse
import json
import os
import re
from datetime import datetime
from pathlib import Path

TYPES = {
    '.pptx': 'PPT 模板/成品', '.ppt': 'PPT 模板/成品',
    '.key': 'Keynote', '.fig': 'Figma', '.sketch': 'Sketch',
    '.pdf': 'PDF 参考', '.ai': 'Illustrator', '.psd': 'Photoshop',
    '.svg': '矢量', '.ttf': '字体', '.otf': '字体',
    '.xlsx': '数据表', '.xls': '数据表', '.csv': '数据表',
}
SKIP_DIRS = {'_index', '.git', '__pycache__'}


def pptx_pages(path):
    try:
        from pptx import Presentation
        return len(Presentation(path).slides)
    except Exception:  # noqa: BLE001
        return None


def pdf_pages(path):
    # best-effort: most PDFs expose /Type /Page objects; compressed xref may hide them
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    n = len(re.findall(rb'/Type\s*/Page[^s]', data))
    return n or None


def scan(root):
    root = Path(root)
    rows = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith('.')]
        for fn in filenames:
            p = Path(dirpath) / fn
            ext = p.suffix.lower()
            if ext not in TYPES:
                continue
            stat = p.stat()
            row = {
                'path': str(p),
                'rel': str(p.relative_to(root)),
                'type': TYPES[ext],
                'ext': ext,
                'size_kb': round(stat.st_size / 1024.0, 1),
                'mtime': datetime.fromtimestamp(stat.st_mtime).strftime('%Y-%m-%d'),
            }
            if ext == '.pptx':
                row['pages'] = pptx_pages(p)
            elif ext == '.pdf':
                row['pages'] = pdf_pages(p)
            rows.append(row)
    rows.sort(key=lambda r: (r['type'], r['rel']))
    return rows


def markdown(rows, root):
    lines = ['# 非图片素材清单', '', '库：`%s` · %d 个文件' % (root, len(rows)), '',
             '| 类型 | 文件 | 页数 | 大小 | 更新 |', '| --- | --- | --- | --- | --- |']
    for r in rows:
        lines.append('| %s | `%s` | %s | %s KB | %s |' % (
            r['type'], r.get('usable_path') or r['rel'], r['pages'] if r.get('pages') else '—',
            r['size_kb'], r['mtime']))
    lines += ['', '用法：模板/版式/图表参考先看这张表，再去对应目录看真实预览。']
    return '\n'.join(lines) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description='inventory non-image assets in a library')
    ap.add_argument('library')
    ap.add_argument('--out', default='', help='output folder (default: <library>/_index)')
    args = ap.parse_args(argv)

    root = Path(args.library)
    out = Path(args.out) if args.out else root / '_index'
    out.mkdir(parents=True, exist_ok=True)
    rows = scan(root)
    (out / 'assets.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2),
                                     encoding='utf-8')
    (out / 'ASSETS.md').write_text(markdown(rows, root), encoding='utf-8')
    print('saved %s' % (out / 'ASSETS.md'))
    print('  %d non-image assets' % len(rows))
    return 0


_unreviewed_scan = scan
def scan(root):
    import hashlib
    rows = _unreviewed_scan(root)
    for row in rows:
        p = Path(row['path'])
        side = p.with_suffix('.source-review.json')
        if side.exists():
            review = json.loads(side.read_text(encoding='utf-8'))
            if review.get('sha256') == hashlib.sha256(p.read_bytes()).hexdigest():
                row.update(usable_path=review['usable_path'], repair=review['repair'], pages=review['slides'], source_review='complete')
    return rows

if __name__ == '__main__':
    raise SystemExit(main())
