# -*- coding: utf-8 -*-
"""Compare rendered HTML text with the text actually stored in a .pptx.

The build probe can miss text (mixed SVG + bare text, pseudo elements, a
new layout). This script uses an independent source: the browser's own
innerText. It normalizes whitespace / width / commas, then checks every
visible line against the PPTX text, including table cells and chart labels.

Usage:
    python3 verify_text.py deck.pptx --src slides --out build/text-verify.md
    python3 verify_text.py deck.pptx --source build/text-source.json --strict

`--source` is the JSON written by `build_deck.py --text-source`; it skips the
second browser pass. Without it, pass `--src` and each page is rendered again.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import unicodedata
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

PROBE = r"""<script>
window.addEventListener('load', function(){
  var root=document.querySelector('.stage')||document.body;
  var t=root.innerText||'';
  var s=document.createElement('script');
  s.type='application/json'; s.id='__page_text';
  s.textContent=JSON.stringify({text:t});
  document.body.appendChild(s);
});
</script>"""

PUNCT = '，。；、：,.;:!?！？|/·—–()（）【】[]{}“”"\'‘’<>《》'


def norm(s):
    s = unicodedata.normalize('NFKC', s or '')
    s = s.replace('\u200b', '').replace('\xa0', ' ')
    s = re.sub(r'(?<=\d),(?=\d)', '', s)
    return re.sub(r'\s+', '', s).strip().lower()


def loose(s):
    n = norm(s)
    return ''.join(ch for ch in n if ch not in PUNCT)


def lines_of(text):
    out = []
    for line in (text or '').splitlines():
        line = line.strip()
        if loose(line):
            out.append(line)
    return out


def shape_texts(shapes, pieces, charts):
    for shape in shapes:
        try:
            if shape.shape_type is not None and str(shape.shape_type).startswith('GROUP'):
                shape_texts(shape.shapes, pieces, charts)
                continue
        except Exception:  # noqa: BLE001
            pass
        if getattr(shape, 'has_text_frame', False):
            t = shape.text_frame.text.strip()
            if t:
                pieces.append(t)
        if getattr(shape, 'has_table', False):
            for row in shape.table.rows:
                for cell in row.cells:
                    if cell.text.strip():
                        pieces.append(cell.text.strip())
        if getattr(shape, 'has_chart', False):
            chart = shape.chart
            try:
                if chart.has_title and chart.chart_title.has_text_frame:
                    t = chart.chart_title.text_frame.text.strip()
                    if t:
                        charts.append(t)
            except Exception:  # noqa: BLE001
                pass
            for plot in chart.plots:
                try:
                    for cat in plot.categories:
                        if str(cat).strip():
                            charts.append(str(cat))
                except Exception:  # noqa: BLE001
                    pass
                try:
                    for series in plot.series:
                        if series.name:
                            charts.append(str(series.name))
                        for value in series.values:
                            if value is None:
                                continue
                            charts.append('%g' % value)
                except Exception:  # noqa: BLE001
                    pass


def pptx_pages(pptx):
    from pptx import Presentation
    prs = Presentation(str(pptx))
    pages = []
    for i, slide in enumerate(prs.slides, 1):
        pieces, charts = [], []
        shape_texts(slide.shapes, pieces, charts)
        pages.append({'no': i, 'pieces': pieces, 'chart': charts})
    return pages


def render_text(html, canvas):
    base = '<base href="%s">' % file_base_href(os.path.dirname(os.path.abspath(html)))
    src = open(html, encoding='utf-8').read()
    if '<base ' not in src:
        src = re.sub(r'(<head[^>]*>)', r'\1' + base, src, count=1)
    probe = os.path.join(os.path.dirname(os.path.abspath(html)), '_text_probe.html')
    open(probe, 'w', encoding='utf-8').write(src.replace('</body>', PROBE + '</body>'))
    try:
        w, h = [int(v) for v in canvas.lower().split('x')]
        out = subprocess.run(
            [_chrome_or_die(), '--headless=new', '--disable-gpu', '--hide-scrollbars',
             '--allow-file-access-from-files', '--window-size=%d,%d' % (w, h),
             '--virtual-time-budget=9000', '--dump-dom', file_url(probe)],
            check=True, capture_output=True, text=True).stdout
    finally:
        try:
            os.remove(probe)
        except OSError:
            pass
    m = re.search(r'<script type="application/json" id="__page_text">(.*?)</script>', out, re.S)
    if not m:
        raise RuntimeError('no page text from ' + html)
    return json.loads(m.group(1)).get('text', '')


def source_pages(pptx, src='', source='', canvas='1600x900', ignore=()):
    if source:
        data = json.loads(Path(source).read_text(encoding='utf-8'))
        pages = data.get('pages') or []
        return [{'no': i, 'source': p.get('source') or str(i), 'text': p.get('text') or ''}
                for i, p in enumerate(pages, 1)]
    if not src:
        raise SystemExit('need --src (slide html) or --source (text-source.json)')
    files = sorted(glob.glob(os.path.join(src, '*.html')))
    files = [f for f in files if '_build' not in f and '_text_probe' not in f]
    if not files:
        raise SystemExit('no html slides in ' + src)
    pages = []
    for i, f in enumerate(files, 1):
        text = render_text(f, canvas)
        for bad in ignore:
            text = text.replace(bad, '')
        pages.append({'no': i, 'source': os.path.basename(f), 'text': text})
        print('rendered %s' % os.path.basename(f))
    return pages


def compare(pptx, pages, ignore=()):
    ppt = pptx_pages(pptx)
    if len(ppt) != len(pages):
        raise SystemExit('页数不一致：PPTX %d 页，源 %d 页' % (len(ppt), len(pages)))
    report = []
    total = 0
    for src, dst in zip(pages, ppt):
        pieces = list(dst['pieces']) + list(dst['chart'])
        page_all = norm(''.join(pieces))
        page_loose = loose(''.join(pieces))
        def found(text):
            n = norm(text)
            if n and n in page_all:
                return True
            l = loose(text)
            return bool(l and l in page_loose)

        missing = []
        for line in lines_of(src['text']):
            if found(line):
                continue
            # table previews come out as "cell cell cell" on one line; PPTX
            # stores cells in a different order, so check 2+ space chunks.
            chunks = [c.strip() for c in re.split(r'\s{2,}', line) if c.strip()]
            if len(chunks) > 1 and all(found(c) for c in chunks):
                continue
            clauses = []
            for chunk in chunks or [line]:
                clauses.extend(c.strip() for c in
                               re.split('[%s]' % re.escape(PUNCT), chunk) if c.strip())
            lost = []
            for clause in clauses:
                c = loose(clause)
                if len(c) < 2:
                    continue
                if found(clause):
                    continue
                lost.append(clause)
            for bad in ignore:
                if bad in line:
                    lost = []
                    break
            if lost:
                missing.extend(lost)
            elif not clauses:
                missing.append(line)
        # de-duplicate while keeping order
        seen, uniq = set(), []
        for m in missing:
            key = norm(m)
            if key and key not in seen:
                seen.add(key)
                uniq.append(m)
        total += len(uniq)
        extra = []
        html_norm = norm(src['text'])
        for piece in dst['pieces']:
            if norm(piece) and norm(piece) not in html_norm:
                extra.append(piece)
        report.append({'no': src['no'], 'source': src['source'],
                       'missing': uniq, 'extra': extra[:12]})
    return {'pptx': str(pptx), 'pages': report, 'missing': total,
            'pages_checked': len(pages)}


def markdown(rep):
    lines = ['# 导出后丢字校验', '',
             '源：浏览器渲染后的 `innerText`；对照：PPTX 内所有文本框 / 表格单元格 / 图表标签。',
             '', '| 页 | 源 | 缺失片段 | 结果 |', '| --- | --- | --- | --- |']
    for p in rep['pages']:
        if p['missing']:
            snippet = '<br>'.join(m.replace('|', '\\|') for m in p['missing'][:8])
            lines.append('| %d | %s | %s | FAIL |' % (p['no'], p['source'], snippet))
        else:
            lines.append('| %d | %s | — | OK |' % (p['no'], p['source']))
    lines += ['', '**%d 页检查，%d 处缺失。**' % (rep['pages_checked'], rep['missing'])]
    if any(p['extra'] for p in rep['pages']):
        lines += ['', '## 仅 PPTX 有的文字（供核对，不算失败）', '']
        for p in rep['pages']:
            if p['extra']:
                lines.append('- 第 %d 页：%s' % (p['no'], ' / '.join(p['extra'][:8])))
    lines += ['', '缺失通常是：文本节点没被探针捞到、被 `display:none` 隐藏、'
              '表格单元格为空、或构建时跳过了某个 class。回到 HTML / `plan.json` 修源，'
              '不要直接补一个不可见的文本框。']
    return '\n'.join(lines) + '\n'


def verify(pptx, pages, out='', strict=False, extra=False, ignore=()):
    rep = compare(pptx, pages, ignore=ignore)
    md = markdown(rep)
    if out:
        out = os.path.abspath(out)
        os.makedirs(os.path.dirname(out) or '.', exist_ok=True)
        open(out, 'w', encoding='utf-8').write(md)
        print(md)
        print('report -> %s' % out)
    else:
        print(md)
    if extra:
        for p in rep['pages']:
            if p['extra']:
                print('extra p%d: %s' % (p['no'], ' / '.join(p['extra'][:8])))
    if strict and rep['missing']:
        return 1
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description='HTML innerText vs PPTX text loss check')
    ap.add_argument('pptx')
    ap.add_argument('--src', default='', help='folder with slide html files')
    ap.add_argument('--source', default='', help='text-source.json from build_deck --text-source')
    ap.add_argument('--out', default='', help='markdown report path')
    ap.add_argument('--json', default='', help='write full JSON report')
    ap.add_argument('--canvas', default='1600x900')
    ap.add_argument('--strict', action='store_true', help='exit 1 when text is missing')
    ap.add_argument('--extra', action='store_true', help='list text only present in the PPTX')
    ap.add_argument('--ignore', default='', help='comma-separated strings to ignore')
    args = ap.parse_args(argv)

    ignore = tuple(s.strip() for s in args.ignore.split(',') if s.strip())
    pages = source_pages(args.pptx, args.src, args.source, args.canvas, ignore)
    if args.json:
        rep = compare(args.pptx, pages, ignore=ignore)
        os.makedirs(os.path.dirname(os.path.abspath(args.json)) or '.', exist_ok=True)
        open(args.json, 'w', encoding='utf-8').write(
            json.dumps(rep, ensure_ascii=False, indent=1))
    return verify(args.pptx, pages, args.out, args.strict, args.extra, ignore)


if __name__ == '__main__':
    raise SystemExit(main())
