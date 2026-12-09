# -*- coding: utf-8 -*-
"""Storyline QA for plan.json: one claim per page, relation chain, decision page.

This is a rubric, not an LLM rewrite. It catches the structural problems that
make a deck feel like a document dump.

Usage:
    python3 check_story.py decks/x/plan/plan.json --ledger decks/x/content-ledger.md
"""
import argparse
import json
import re
from pathlib import Path

FRAME = {'cover', 'agenda', 'section', 'closing'}
ACTION = re.compile(r'下一步|行动|建议|决策|落地|路线|计划|推进|结论')


def text_of(page):
    bits = [page.get('title') or '', page.get('lead') or '']
    bits += [it.get('text') or '' for it in page.get('items') or []]
    for row in (page.get('table') or {}).get('rows') or []:
        bits += [str(c) for c in row]
    return ' '.join(bits)


def load_ledger(path):
    if not path:
        return []
    p = Path(path)
    if not p.exists():
        return []
    must = []
    for line in p.read_text(encoding='utf-8').splitlines():
        if not line.strip().startswith('|'):
            continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if len(cells) < 4 or cells[0] in ('事实 / 数据 / 观点', '---'):
            continue
        if '是' in cells[2] or '必须' in cells[2]:
            if cells[0]:
                must.append(cells[0])
    return must


def main(argv=None):
    ap = argparse.ArgumentParser(description='storyline QA for plan.json')
    ap.add_argument('plan')
    ap.add_argument('--ledger', default='')
    ap.add_argument('--brief', default='')
    ap.add_argument('--out', default='')
    ap.add_argument('--strict', action='store_true', help='exit 1 on errors')
    args = ap.parse_args(argv)

    plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
    pages = plan.get('pages') or []
    errors, warns = [], []
    if not pages:
        errors.append('plan 没有页面')

    if args.brief:
        brief = Path(args.brief)
        if not brief.exists():
            warns.append('brief.md 不存在：%s' % brief)
        else:
            b = brief.read_text(encoding='utf-8')
            for key in ('受众', '用途', '篇幅'):
                if not re.search(r'[-*]\s*%s\s*[:：]\s*\S' % key, b):
                    warns.append('brief.md 没有写清「%s」' % key)

    content = [p for p in pages if p.get('layout') not in FRAME]
    for p in content:
        title = (p.get('title') or '').strip()
        if not title:
            errors.append('第 %02d 页没有标题' % p.get('no', 0))
        if len(title) > 34:
            warns.append('第 %02d 页标题 %.0f 字，超过 34 字，建议压成一句结论' % (p.get('no'), len(title)))
        items = p.get('items') or []
        chars = sum(len(i.get('text') or '') for i in items)
        if len(items) > 6 or chars > 280:
            warns.append('第 %02d 页有 %d 条 / %d 字，可能不是“一页一结论”' % (p.get('no'), len(items), chars))
        if not p.get('notes', {}).get('trace') and p.get('layout') not in FRAME:
            warns.append('第 %02d 页没有 source/trace，内容保真不可追溯' % p.get('no'))

    rels = {p.get('relation') for p in pages if p.get('relation')}
    if len(rels) < 3:
        warns.append('全篇只有 %d 种信息关系（%s），叙事可能单一'
                     % (len(rels), '、'.join(sorted(rels)) or '无'))
    if not any(p.get('layout') == 'closing' or ACTION.search(p.get('title') or '')
               for p in pages):
        warns.append('没有“下一步 / 建议 / 决策”页，结尾可能停在信息而不是行动')
    if not any(p.get('layout') == 'cover' for p in pages):
        warns.append('没有封面页')
    if not any(p.get('layout') in ('table', 'chart', 'compare', 'images') for p in pages):
        warns.append('没有数据/对比/图表页，论证可能缺证据')

    if len(pages) >= 10 and not any(
            re.search(r'摘要|结论|一页看懂|executive summary', p.get('title') or '', re.I)
            for p in pages):
        warns.append('10 页以上但没有“摘要 / 核心结论”页，决策者可能抓不到重点')
    if len(pages) >= 16 and not any(
            re.search(r'附录|备份|backup|appendix', p.get('title') or '', re.I)
            for p in pages):
        warns.append('16 页以上没有附录页，细节证据无处放')
    if len(pages) >= 12 and not any(p.get('layout') == 'section' for p in pages):
        warns.append('12 页以上没有章节分隔页，长 deck 的节奏可能偏平')

    must = load_ledger(args.ledger)
    all_text = '\n'.join(text_of(p) for p in pages)
    for m in must:
        key = re.sub(r'\s+', '', m)[:24]
        if key and key not in re.sub(r'\s+', '', all_text):
            warns.append('必含项没有落到页面：%s' % m[:40])

    lines = ['# 叙事检查', '',
             '页数 %d · 内容页 %d · 关系 %s' % (len(pages), len(content),
                                             '、'.join(sorted(rels)) or '无'), '',
             '## 错误', '']
    lines += ['- ' + e for e in errors] or ['没有错误。']
    lines += ['', '## 建议', '']
    lines += ['- ' + w for w in warns] or ['没有建议。']
    lines += ['', '规则：一页一结论、内容页有来源、关系有变化、结尾落到行动、必含项覆盖。']
    report = '\n'.join(lines) + '\n'
    print(report)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(report, encoding='utf-8')
        print('saved %s' % args.out)
    if args.strict and errors:
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
