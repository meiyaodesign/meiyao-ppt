# -*- coding: utf-8 -*-
"""Turn a structured Markdown script into plan.json for render_plan.py.

This is the non-Word batch entrance: write one page per block, then let
render_plan.py map each page to a layout instead of hand-writing every HTML.

Format:
    # 项目标题

    ## 01 cover
    title: 主标题
    lead: 一句副标题
    stat: 1,240 | 在线设备
    stat: 98.6 | % 可用率
    image: hero.png | 主视觉

    ## 02 cards
    title: 三个能力
    relation: hierarchy
    lead: 一句导语
    - 统一接入：多协议设备接入。
    - 实时感知：秒级采集与告警。
    - 协同处置：工单闭环。

    ## 03 table
    title: 指标
    caption: 表 1 关键指标
    | 指标 | 2024 | 2025 |
    | --- | --- | --- |
    | 在线率 | 96% | 98.6% |

    ## 04 closing
    title: 下一步
    - 先试点
    - 再推广

Layouts: cover agenda section bullets cards steps compare table chart
         image-text image-full images quote closing feature table-2up

Usage:
    python3 script_to_plan.py script.md --out decks/x/plan
"""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

LAYOUTS = {'cover', 'agenda', 'section', 'bullets', 'cards', 'steps', 'compare',
           'table', 'chart', 'image-text', 'image-full', 'images', 'quote',
           'closing', 'feature', 'table-2up'}
RELATIONS = {'比较': 'comparison', '流程': 'process', '层级': 'hierarchy',
             '构成': 'composition', '支撑': 'support', '时间': 'time',
             '开篇': 'frame', '收束': 'frame'}


def relation_of(value, layout):
    v = (value or '').strip()
    if v in RELATIONS:
        return RELATIONS[v]
    if v in RELATIONS.values():
        return v
    if layout in ('cover', 'closing', 'agenda', 'section'):
        return 'frame'
    if layout == 'steps':
        return 'process'
    if layout in ('compare', 'table-2up'):
        return 'comparison'
    if layout in ('table', 'chart'):
        return 'composition'
    if layout == 'cards':
        return 'hierarchy'
    return 'support'


def parse_table(lines):
    if not lines:
        return None
    rows = []
    header = False
    body = list(lines)
    if len(body) >= 2 and re.match(r'^\|[\s:|\-]+\|?$', body[1].strip()):
        header = True
        body = [body[0]] + body[2:]
    for line in body:
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if any(cells):
            rows.append(cells)
    if not rows:
        return None
    ncols = max(len(r) for r in rows)
    rows = [r + [''] * (ncols - len(r)) for r in rows]
    return {'header': header, 'rows': rows, 'ncols': ncols, 'caption': ''}


def parse(md, source_name='script.md'):
    lines = md.splitlines()
    deck_title = ''
    pages = []
    cur = None
    table_lines = []

    def flush_table():
        nonlocal table_lines
        if cur is not None and table_lines:
            t = parse_table(table_lines)
            if t:
                t['caption'] = cur.get('caption') or ''
                cur['table'] = t
                cur['chart_candidate'] = cur['layout'] == 'chart' or bool(cur.get('_chart'))
        table_lines = []

    def ensure_page():
        nonlocal cur
        if cur is None:
            cur = {'no': len(pages) + 1, 'layout': 'bullets', 'title': '',
                   'kicker': '', 'lead': '', 'items': [], 'images': [], 'stats': [],
                   'table': None, 'relation': '', 'section': '', 'quote': '',
                   'notes': {'script': '', 'trace': [], 'dropped': [], 'dropped_blocks': []}}
        return cur

    for raw in lines:
        line = raw.rstrip()
        if line.startswith('|'):
            table_lines.append(line)
            continue
        flush_table()
        if not line.strip() or line.strip() == '---':
            continue
        if line.startswith('# ') and not line.startswith('## '):
            deck_title = line[2:].strip()
            continue
        if line.startswith('## '):
            cur = {'no': len(pages) + 1, 'layout': 'bullets', 'title': '',
                   'kicker': '', 'lead': '', 'items': [], 'images': [], 'stats': [],
                   'table': None, 'relation': '', 'section': '', 'quote': '',
                   'notes': {'script': '', 'trace': [], 'dropped': [], 'dropped_blocks': []}}
            head = line[3:].strip()
            m = re.match(r'^(\d{1,3})[\s.、\-:：]*(.*)$', head)
            if m:
                cur['no'] = int(m.group(1))
                head = m.group(2).strip()
            parts = head.split(None, 1)
            if parts and parts[0].lower() in LAYOUTS:
                cur['layout'] = parts[0].lower()
                cur['title'] = parts[1].strip() if len(parts) > 1 else ''
            else:
                cur['title'] = head
            pages.append(cur)
            continue

        p = ensure_page()
        low = line.strip()
        m = re.match(r'^(title|lead|kicker|section|relation|notes|caption|quote|chart|source|evidence)[:：]\s*(.*)$',
                     low, re.I)
        if m:
            key, val = m.group(1).lower(), m.group(2).strip()
            if key == 'notes':
                p['notes']['script'] = val
            elif key == 'source':
                p['notes']['trace'].append(val)
            elif key == 'evidence':
                p['notes']['script'] = (p['notes']['script'] + ' 证据：' + val).strip()
            elif key == 'caption':
                p['caption'] = val
                if p.get('table'):
                    p['table']['caption'] = val
            elif key == 'chart':
                p['_chart'] = val.lower() not in ('false', '0', 'no', 'off')
            else:
                p[key] = val
            continue
        if low.startswith('- ') or low.startswith('* '):
            p['items'].append({'text': low[2:].strip(), 'kind': 'bullet'})
            continue
        if low.startswith('> '):
            p['lead'] = (p['lead'] + ' ' + low[2:].strip()).strip()
            continue
        m = re.match(r'^image[:：]\s*(.+)$', low, re.I)
        if m:
            bits = [b.strip() for b in m.group(1).split('|')]
            p['images'].append({'path': bits[0], 'caption': bits[1] if len(bits) > 1 else '',
                                'alt': bits[2] if len(bits) > 2 else ''})
            continue
        m = re.match(r'^stat[:：]\s*(.+)$', low, re.I)
        if m:
            bits = [b.strip() for b in m.group(1).split('|')]
            if len(bits) >= 2:
                p['stats'].append([bits[0], bits[1]])
            continue
        # unmarked text is kept as a note, not silently turned into a bullet
        p['notes']['script'] = (p['notes']['script'] + ' ' + low).strip()

    flush_table()
    if not pages:
        raise SystemExit('没有找到 ## 页；每页用 "## 01 cover 标题" 开头。')
    for p in pages:
        p.pop('caption', None)
        p.pop('_chart', None)
        p['relation'] = relation_of(p.get('relation'), p['layout'])
        p['section'] = p.get('section') or p['title']
        p['notes'].setdefault('script', '')
        p['notes'].setdefault('trace', [])
        p['notes'].setdefault('dropped', [])
        p['notes'].setdefault('dropped_blocks', [])
    return deck_title or '演示文稿', pages


def main(argv=None):
    ap = argparse.ArgumentParser(description='structured Markdown script -> plan.json')
    ap.add_argument('script')
    ap.add_argument('--out', required=True)
    ap.add_argument('--title', default='')
    args = ap.parse_args(argv)

    src = Path(args.script)
    title, pages = parse(src.read_text(encoding='utf-8'), src.name)
    title = args.title or title
    chars = sum(len(it['text']) for p in pages for it in p['items'])
    tables = sum(1 for p in pages if p['table'])
    images = sum(len(p['images']) for p in pages)
    warnings = []
    for p in pages:
        if p['layout'] not in ('cover', 'closing', 'agenda', 'section') \
                and not p['notes']['trace']:
            warnings.append('第 %02d 页没有 source，内容保真无法追溯' % p['no'])
    plan = {
        'schema': 'deck-plan/1',
        'source': {'file': src.name, 'title': title},
        'stats': {'chars': chars, 'blocks': len(pages), 'headings': 0,
                  'tables': tables, 'images': images},
        'params': {'editor': 'script_to_plan', 'keep_structure': True},
        'summary': {'pages': len(pages), 'chapters': 1, 'sections': len(pages),
                    'target': None, 'on_slide_chars': chars, 'slide_ratio': 1.0,
                    'lang': 'zh', 'notes_items': 0,
                    'layouts': dict(Counter(p['layout'] for p in pages)),
                    'relations': dict(Counter(p['relation'] for p in pages))},
        'warnings': warnings,
        'pages': pages,
    }
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2),
                                   encoding='utf-8')
    try:
        import plan_deck
        (out / 'plan.md').write_text(plan_deck.to_markdown(plan), encoding='utf-8')
    except Exception:  # noqa: BLE001
        pass
    print('saved %s' % (out / 'plan.json'))
    print('  %d pages · %d tables · %d images · %d warnings'
          % (len(pages), tables, images, len(warnings)))
    for w in warnings[:6]:
        print('  ! %s' % w)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
