# -*- coding: utf-8 -*-
"""Extract tables from a PDF with pdfplumber (optional dependency).

pdf_ingest.py gives text + page images; table structure needs pdfplumber.
If it is not installed, this script tells you and exits.

    pip install pdfplumber
    python3 pdf_tables.py report.pdf --out decks/x/ingest/pdf-tables
"""
import argparse
import json
from pathlib import Path


def main(argv=None):
    ap = argparse.ArgumentParser(description='PDF tables via pdfplumber')
    ap.add_argument('pdf')
    ap.add_argument('--out', required=True)
    args = ap.parse_args(argv)

    try:
        import pdfplumber
    except ImportError:
        raise SystemExit('缺少 pdfplumber：pip install pdfplumber；或用 Word 原始表格。')

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    pages, lines = [], ['# PDF 表格', '', '来源：`%s`' % args.pdf, '']
    with pdfplumber.open(args.pdf) as pdf:
        for i, page in enumerate(pdf.pages, 1):
            tables = page.extract_tables() or []
            pages.append({'page': i, 'tables': tables})
            if tables:
                lines += ['## 第 %02d 页' % i, '']
                for ti, t in enumerate(tables, 1):
                    rows = [[('' if c is None else str(c).replace('\n', ' ')) for c in row] for row in t]
                    if not rows:
                        continue
                    lines.append('### 表 %d' % ti)
                    lines.append('')
                    lines.append('| ' + ' | '.join(rows[0]) + ' |')
                    lines.append('|' + '---|' * len(rows[0]))
                    for r in rows[1:]:
                        lines.append('| ' + ' | '.join(r) + ' |')
                    lines.append('')
    (out / 'tables.json').write_text(json.dumps(pages, ensure_ascii=False, indent=2),
                                     encoding='utf-8')
    (out / 'tables.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    n = sum(len(p['tables']) for p in pages)
    print('saved %s (%d tables on %d pages)' % (out / 'tables.md', n, len(pages)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
