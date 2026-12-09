# -*- coding: utf-8 -*-
"""Basic accessibility audit for a .pptx or slide HTML.

Checks that can be verified without a full PowerPoint accessibility checker:
  * pictures without alt text
  * tables not marked with a header row
  * text smaller than 6pt
  * slides without speaker notes
  * HTML images without alt / pages without a title

Usage:
    python3 a11y_deck.py deck.pptx --out build/a11y
    python3 a11y_deck.py slides/ --out build/a11y --strict
"""
import argparse
import re
from pathlib import Path
from xml.sax.saxutils import escape


def pptx_report(path):
    from pptx import Presentation
    prs = Presentation(str(path))
    pages = []
    total = {'pictures': 0, 'missing_alt': 0, 'tables': 0, 'missing_header': 0,
             'small_text': 0, 'no_notes': 0, 'missing_lang': 0, 'reading_order': 0}
    for no, slide in enumerate(prs.slides, 1):
        issues = []
        first_large = first_body = None
        idx = 0
        for sh in slide.shapes:
            idx += 1
            if sh.shape_type == 13:
                total['pictures'] += 1
                cNvPr = sh._element.find(
                    './/{http://schemas.openxmlformats.org/drawingml/2006/main}cNvPr')
                if cNvPr is None:
                    cNvPr = sh._element.find(
                        './/{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr')
                alt = (cNvPr.get('descr') if cNvPr is not None else '') or ''
                if cNvPr is not None and cNvPr.get('decorative') == '1':
                    continue
                meaningless = (not alt.strip() or alt.strip() == sh.name
                               or alt.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')))
                if meaningless:
                    total['missing_alt'] += 1
                    issues.append('图片 `%s` 没有有意义的 alt 文本' % sh.name)
            if getattr(sh, 'has_table', False):
                total['tables'] += 1
                t = sh.table
                if not getattr(t, 'first_row', False):
                    total['missing_header'] += 1
                    issues.append('表格 `%s` 没有标记表头行' % sh.name)
            top_px = (sh.top / 7620.0) if sh.top is not None else 0
            chrome = top_px < 70 or top_px > 840
            if getattr(sh, 'has_text_frame', False):
                missing_lang = 0
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        if not chrome and r.font.size and r.font.size.pt < 6.0:
                            total['small_text'] += 1
                            issues.append('文字 %r 字号 %.1fpt < 6.0pt'
                                          % (r.text[:18], r.font.size.pt))
                        if not chrome and r.font.size and r.font.size.pt >= 18 and first_large is None:
                            first_large = idx
                        if not chrome and r.font.size and r.font.size.pt <= 16 and first_body is None:
                            first_body = idx
                        rPr = r._r.find(
                            '{http://schemas.openxmlformats.org/drawingml/2006/main}rPr')
                        if rPr is None or not rPr.get('lang'):
                            missing_lang += 1
                if missing_lang:
                    total['missing_lang'] += missing_lang
                    issues.append('%d 段文字未设置语言（lang）' % missing_lang)
        if first_body is not None and first_large is not None and first_body < first_large:
            total['reading_order'] += 1
            issues.append('阅读顺序里正文早于标题（标题 shape 在后）')
        try:
            notes = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:  # noqa: BLE001
            notes = ''
        if not notes:
            total['no_notes'] += 1
            issues.append('没有演讲备注')
        pages.append({'no': no, 'issues': issues})
    return {'file': str(path), 'kind': 'pptx', 'pages': pages, 'summary': total}


def html_report(path):
    path = Path(path)
    files = sorted(path.glob('*.html')) if path.is_dir() else [path]
    pages = []
    total = {'pictures': 0, 'missing_alt': 0, 'no_title': 0}
    for f in files:
        text = f.read_text(encoding='utf-8')
        issues = []
        if not re.search(r'<title[^>]*>\s*\S', text, re.I):
            total['no_title'] += 1
            issues.append('没有 <title>')
        for m in re.finditer(r'<img\b[^>]*>', text, re.I):
            total['pictures'] += 1
            tag = m.group(0)
            if 'alt=' not in tag.lower() or re.search(r'alt\s*=\s*["\']\s*["\']', tag, re.I):
                total['missing_alt'] += 1
                issues.append('图片没有 alt：%s' % escape(tag[:60]))
        pages.append({'page': f.name, 'issues': issues})
    return {'file': str(path), 'kind': 'html', 'pages': pages, 'summary': total}


def markdown(rep):
    s = rep['summary']
    lines = ['# 无障碍检查', '', '来源：`%s`（%s）' % (rep['file'], rep['kind']), '',
             '图片 %d · 缺 alt %d · 表格缺表头 %d · 过小文字 %d · 无备注 %d · 缺语言 %d · 阅读顺序 %d'
             % (s.get('pictures', 0), s.get('missing_alt', 0),
                s.get('missing_header', 0), s.get('small_text', 0),
                s.get('no_notes', 0), s.get('missing_lang', 0),
                s.get('reading_order', 0)), '']
    for p in rep['pages']:
        if p['issues']:
            lines.append('## %s' % (p.get('no') or p.get('page')))
            lines += ['- ' + i for i in p['issues']]
            lines.append('')
    if not any(p['issues'] for p in rep['pages']):
        lines.append('没有发现基础问题。')
    lines += ['', '注意：这不是完整的 WCAG 审计；阅读顺序、对比度、PDF 标签仍需人工确认。']
    return '\n'.join(lines) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description='basic accessibility audit')
    ap.add_argument('target')
    ap.add_argument('--out', default='build/a11y')
    ap.add_argument('--strict', action='store_true', help='exit 1 when issues exist')
    args = ap.parse_args(argv)
    target = Path(args.target)
    rep = pptx_report(target) if target.suffix.lower() == '.pptx' else html_report(target)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    md = markdown(rep)
    (out / 'a11y.md').write_text(md, encoding='utf-8')
    print(md)
    print('saved %s' % (out / 'a11y.md'))
    if args.strict and any(p['issues'] for p in rep['pages']):
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
