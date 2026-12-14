#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""content.json -> deck plan (plan.json + plan.md).

Rules-based, deterministic, no model calls: the plan is the outline gate you
review before any styling work happens.

    python3 plan_deck.py content.json --out decks/report/plan --pages 24

Pagination model
  * chapter = level-1 heading; page = level-2 heading (or level 1 when there is none)
  * one page holds ~240 chars / 5 bullets / 1 table / 2 images
  * list items keep their order; paragraphs are split into sentences and only the
    best ones go on the slide, the rest become speaker notes (never silently lost)
  * every page records source block ids, so any claim can be traced back to the doc
"""
import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

BULLETS = 5
BODY_CHARS = 240
TABLE_ROWS = 7
TABLE_COLS = 5
IMAGES = 2
TITLE_CHARS = 30
BULLET_CHARS = 46

SENT = re.compile(r'[^。！？；!?;]+[。！？；!?;]?')
NUMVAL = re.compile(r'^\s*[^\d]{0,8}([+-]?\d[\d,]*(?:\.\d+)?)\s*(%|％|万元|亿元|元|个|台|套|人|次|天|小时|分钟|分|秒|ms|GB|TB|件|条)?[^\d]{0,6}$')
CLOSING = re.compile(r'总结|结论|下一步|展望|致谢|谢谢|结语')
COMPARE = re.compile(r'对比|相比|优势|劣势|现状|目标|替代|自建|VS|vs')
UI_NOISE = {'查看更多', '更多精彩', '阅读全文', '阅读更多', '了解更多', '返回顶部', '更多',
            'Read more', 'Learn more', 'More', 'Back to top', 'See more'}
LAYOUT_CN = {'cover': '封面', 'agenda': '目录', 'section': '章节页', 'bullets': '要点页',
             'cards': '卡片页', 'steps': '步骤页', 'compare': '对比页', 'table': '表格页',
             'chart': '图表页', 'image-text': '图文页', 'image-full': '满图页',
             'images': '双图页', 'quote': '引用页', 'closing': '收尾页',
             'feature': '功能页', 'table-2up': '双表页'}
RELATION_CN = {'comparison': '比较', 'process': '流程', 'hierarchy': '层级',
               'composition': '构成', 'support': '支撑', 'time': '时间',
               'frame': '开篇/收束'}


def chars(s):
    return sum(1 for ch in s if not ch.isspace())


def wchars(s):
    """版面宽度当量：一个汉字 = 1，一个西文字符 ≈ 0.55，数字 ≈ 0.5。"""
    total = 0.0
    for ch in s:
        if ch.isspace():
            continue
        if '\u2e80' <= ch <= '\u9fff' or ch in '，。；：、！？（）“”‘’《》':
            total += 1.0
        elif ch.isdigit():
            total += 0.5
        else:
            total += 0.55
    return total


def sentences(text):
    out = []
    for part in SENT.findall(text):
        s = part.strip()
        if chars(s) < 6:
            continue
        # 整句都在括号里（如「（脚注口径见文末）」）是编辑标记，不上屏
        if re.match(r'^[（(][^（）()]*[）)][。；，]?$', s):
            continue
        out.append(s)
    return out


def split_long(s):
    """把过长的句子在标点处断开，不改一个词。中文一行约 60 字宽，西文约 90。"""
    limit = 60 if lang_of(s) == 'zh' else 90
    if wchars(s) <= limit:
        return [s]
    cuts = [m.start() + 1 for m in re.finditer(r'[，、：,:;；]', s)]
    cuts = [c for c in cuts if wchars(s[:c]) >= 20 and wchars(s[c:]) >= 20]
    if not cuts:
        return [s]
    mid = wchars(s) / 2.0
    cut = min(cuts, key=lambda c: abs(wchars(s[:c]) - mid))
    return [s[:cut].strip(), s[cut:].strip()]


def short_title(s, limit=16):
    s = re.sub(r'^[\s\d一二三四五六七八九十（()）、.．]+', '', s)
    s = re.split(r'[，。；：！？,;:!?]', s)[0].strip()
    return s[:limit] if chars(s) > limit else s


def is_number(s):
    return bool(NUMVAL.match(s.replace(' ', '')))


def lang_of(s):
    cjk = sum(1 for ch in s if '\u4e00' <= ch <= '\u9fff')
    lat = sum(1 for ch in s if ch.isascii() and ch.isalpha())
    if cjk >= 4 and cjk >= lat * 0.6:
        return 'zh'
    if lat >= 4 and lat >= cjk * 2:
        return 'en'
    return 'mix'


def noisy(s):
    t = s.strip().strip('。.，,')
    return t in UI_NOISE


class Planner(object):
    def __init__(self, model, pages=None, max_bullets=None, dividers=None, agenda=None,
                 compact=False, keep_structure=False):
        self.m = model
        self.blocks = model['blocks']
        self.by_id = {b['id']: b for b in self.blocks}
        self.target = pages
        self.cap = max_bullets or BULLETS
        self.keep_structure = keep_structure
        self.force_dividers = dividers
        self.force_agenda = agenda
        self.compact = compact
        self.warnings = []
        self.pages = []
        self.used = set()
        self.notes_only = set()
        self._seen = {}
        self._img_seen = set()
        self.dup_count = 0
        self.skipped = []
        self._warn_seen = set()

    # ---------------- structure ----------------
    def deck_lang(self):
        """整份 deck 的语言看标题，不看正文——中英对照稿的正文会误导判断。"""
        heads = ''.join(b.get('text') or '' for b in self.blocks
                        if b['type'] in ('heading', 'title'))
        lang = lang_of(heads)
        if lang in ('zh', 'en'):
            return lang
        lang = lang_of(''.join(b.get('text') or '' for b in self.blocks))
        return lang if lang in ('zh', 'en') else 'zh'

    def doc_title(self):
        src = self.m['source']
        first_head = next((i for i, b in enumerate(self.blocks)
                           if b['type'] in ('heading', 'title')), 10 ** 6)
        title_block = next((b for i, b in enumerate(self.blocks)
                            if b['type'] == 'title' and i < first_head), None)
        h1 = next((b for b in self.blocks if b['type'] == 'heading' and b['level'] == 1), None)
        early_h1 = h1 if h1 is not None and self.blocks.index(h1) <= 4 else None
        for cand in (src.get('title'), title_block and title_block['text'],
                     early_h1 and early_h1['text']):
            c = (cand or '').strip().rstrip('：:')
            if c and wchars(c) >= 4:
                return c
        stem = Path(src.get('file') or 'untitled').stem
        stem = re.sub(r'[-_ ]*(English|英文版?|中英文|终稿|定稿|[vV]\d+)$', '', stem) or stem
        self.warn('文档没有主标题，封面先用文件名「%s」，出稿前请改' % stem)
        return stem

    def page_level(self):
        """层级靠 H2 分页；只有一个二级标题时不采信（多半是样式误用）。"""
        l2 = sum(1 for b in self.blocks if b['type'] == 'heading' and b['level'] == 2)
        return 2 if l2 >= 2 else 1

    def collect(self):
        level = self.page_level()
        chapters, cur_ch = [], None
        sections, cur = [], None
        for b in self.blocks:
            if b['type'] == 'heading':
                if b['level'] == 1 and level > 1:
                    cur_ch = {'title': b['text'].rstrip('：:'), 'num': b.get('num') or '',
                              'block': b['id'], 'sections': []}
                    chapters.append(cur_ch)
                    cur = None
                    self.used.add(b['id'])
                    continue
                if b['level'] <= level:
                    cur = {'title': b['text'].rstrip('：:'), 'num': b.get('num') or '',
                           'level': b['level'],
                           'block': b['id'], 'chapter': cur_ch, 'blocks': [],
                           'salvaged': bool(b.get('salvaged'))}
                    sections.append(cur)
                    if cur_ch is not None:
                        cur_ch['sections'].append(cur)
                    self.used.add(b['id'])
                    continue
                # 更深的标题（H3）：交给分页时当小标题用
                if cur is not None:
                    cur['blocks'].append(dict(b, _sub=True))
                continue
            if b['type'] in ('title', 'subtitle', 'caption', 'caption_used', 'toc'):
                continue
            if b['type'] == 'para' and b['text'].startswith('适用场景'):
                if cur is not None:
                    cur.setdefault('usecase_blocks', []).append(b['id'])
                    tail = re.split(r'[｜｜:：]', b['text'], 1)
                    chips = re.split(r'[·・、/]', tail[1] if len(tail) > 1 else b['text'])
                    cur.setdefault('usecases', [])
                    cur['usecases'] += [c.strip(' 。；') for c in chips if 2 <= chars(c.strip()) <= 14]
                continue
            if cur is None:
                if level > 1:
                    if cur_ch is None:
                        cur_ch = {'title': '正文', 'num': '', 'block': None, 'sections': []}
                        chapters.append(cur_ch)
                    cur = {'title': cur_ch['title'], 'num': '', 'level': 1, 'block': None,
                           'chapter': cur_ch, 'blocks': [], 'implicit': True}
                else:
                    cur = {'title': '', 'num': '', 'level': 1, 'block': None,
                           'chapter': None, 'blocks': [], 'implicit': True}
                sections.append(cur)
                if cur_ch is not None:
                    cur_ch['sections'].append(cur)
            cur['blocks'].append(b)

        # 没有标题的稿子：按篇幅切成若干「第 N 部分」，标题取首句（不新造内容）
        if not sections:
            self._chunk_flat(chapters, sections)
        if not chapters:
            chapters = [{'title': self.doc_title(), 'num': '', 'block': None,
                         'sections': list(sections)}]
        for s in sections:
            if not s['title']:
                first = next((x.get('text') for x in s['blocks']
                              if x['type'] in ('para', 'list') and x.get('text')), '')
                s['title'] = short_title(first) if first else '开篇'
        if chapters and any(s['chapter'] is None for s in sections):
            home = chapters[0]
            for s in sections:
                if s['chapter'] is None:
                    s['chapter'] = home   # 归属关系即可；build 会按 chapter 重新分组
        return chapters, sections

    def _chunk_flat(self, chapters, sections):
        ch = {'title': '正文', 'num': '', 'block': None, 'sections': []}
        chapters.append(ch)
        buf, buf_chars = [], 0
        for b in self.blocks:
            if b['type'] in ('title', 'subtitle', 'caption', 'caption_used'):
                continue
            buf.append(b)
            buf_chars += b.get('chars', 0)
            if buf_chars >= BODY_CHARS and b['type'] in ('para', 'table'):
                text = next((x['text'] for x in buf if x['type'] == 'para'), '')
                sec = {'title': short_title(text) if text else '内容',
                       'num': '', 'level': 1, 'block': None, 'chapter': ch,
                       'blocks': buf, 'flat': True}
                sections.append(sec)
                ch['sections'].append(sec)
                buf, buf_chars = [], 0
        if buf:
            text = next((x['text'] for x in buf if x['type'] == 'para'), '')
            sec = {'title': short_title(text) if text else '内容', 'num': '', 'level': 1,
                   'block': None, 'chapter': ch, 'blocks': buf, 'flat': True}
            sections.append(sec)
            ch['sections'].append(sec)
        if sections:
            self.warn('文档没有标题层级，已按篇幅切成 %d 页，建议先在 Word 里加一级标题' % len(sections))

    def weight(self, sec):
        """一节的分量：文字按宽度算，图/表折算成等价字数，避免「只有图的一节」被并掉。"""
        w = 0.0
        for b in sec['blocks']:
            if b['type'] in ('image', 'chart'):
                w += 80
            elif b['type'] == 'table':
                w += 40 + 2 * len(b.get('rows') or [])
            else:
                w += wchars(b.get('text') or '')
        return int(w)

    def merge_tiny(self, sections):
        if self.keep_structure:
            return sections
        merged = []
        i = 0
        while i < len(sections):
            sec = sections[i]
            nxt = sections[i + 1] if i + 1 < len(sections) else None
            if nxt and sec['chapter'] is nxt['chapter'] and self.weight(sec) < 40 \
                    and not sec.get('flat') and sec['title']:
                nxt['blocks'] = sec['blocks'] + nxt['blocks']
                nxt.setdefault('merged', []).append(sec['title'])
                self.warn('「%s」内容过少（%d 字），并入「%s」' % (sec['title'], self.weight(sec), nxt['title']))
                i += 1
                continue
            merged.append(sec)
            i += 1
        return merged

    # ---------------- units ----------------
    def units_for(self, sec):
        """把一节内容拆成可排版的单元；段落按句切，超出预算的句子进备注。

        重复段落（模板里常见的大段复制）只保留第一次，其余进备注并标记原因。
        """
        units, para_sents, dropped = [], [], []
        for b in sec['blocks']:
            t = b['type']
            if b.get('_sub'):
                units.append({'kind': 'sub', 'text': b['text'], 'block': b['id']})
            elif t == 'list':
                for s in split_long(b['text']):
                    if noisy(s):
                        dropped.append({'text': s, 'block': b['id'], 'why': 'noise'})
                        continue
                    if self._dup(b['id'], s):
                        dropped.append({'text': s, 'block': b['id'], 'why': 'dup'})
                        continue
                    units.append({'kind': 'bullet', 'text': s, 'block': b['id'],
                                  'ordered': b.get('ordered'), 'marker': b.get('marker'),
                                  'points': 1.2 if wchars(s) > BULLET_CHARS else 1})
            elif t == 'para':
                ss = sentences(b['text'])
                if not ss and b['text']:
                    ss = [b['text']]
                for k, s in enumerate(ss):
                    for piece in split_long(s):
                        if noisy(piece):
                            dropped.append({'text': piece, 'block': b['id'], 'why': 'noise'})
                            continue
                        if self._dup(b['id'], piece):
                            dropped.append({'text': piece, 'block': b['id'], 'why': 'dup'})
                            continue
                        para_sents.append({'text': piece, 'block': b['id'], 'seq': k,
                                           'first': k == 0,
                                           'digits': bool(re.search(r'\d', piece))})
            elif t == 'table':
                # 长表按每页可容纳行数拆开，表头每页重复，不丢行
                rows = [list(r) for r in b['rows']]
                # 合并单元格在 docx 里表现为空串：首列留白沿用上一行，保住行业名
                if b.get('header'):
                    prev = ''
                    for r in rows[1:]:
                        if r and not str(r[0]).strip() and prev:
                            r[0] = prev
                        elif r:
                            prev = str(r[0]).strip()
                head = rows[:1] if b.get('header') else []
                body = rows[1:] if head else rows
                step = TABLE_ROWS - len(head)
                chunks = list(range(0, max(1, len(body)), step))
                if self.compact and len(chunks) > 2:
                    for ci in chunks[2:]:
                        dropped.append({'text': '表格其余行（%s 起，共 %d 行）未上屏，请拆页或关 compact'
                                                % (body[ci][0] if body[ci] else '续', len(body[ci:ci + step])),
                                        'block': b['id'], 'why': 'table-overflow'})
                    print('[plan_deck][warn] 表格 %s 超过 2 页被 compact 截断，剩余 %d 段已记入 dropped'
                          % (b['id'], len(chunks) - 2), file=sys.stderr)
                    chunks = chunks[:2]
                for ci, i in enumerate(chunks):
                    chunk = head + body[i:i + step]
                    if not chunk:
                        continue
                    units.append({'kind': 'table', 'block': b['id'], 'rows': chunk,
                                  'header': b.get('header'), 'ncols': b['ncols'],
                                  'caption': (b.get('caption') or '') + ('（续）' if ci else ''),
                                  'points': 3})
            elif t == 'image':
                sha = b.get('sha1')
                if sha and sha in self._img_seen:
                    dropped.append({'text': '重复图片：%s' % (b.get('caption') or b['id']),
                                    'block': b['id'], 'why': 'dup-img'})
                    continue
                if sha:
                    self._img_seen.add(sha)
                units.append({'kind': 'image', 'block': b['id'], 'path': b['path'],
                              'caption': b.get('caption') or '', 'alt': b.get('alt') or '',
                              'size': b.get('size'), 'points': 2})
            elif t == 'chart':
                ch = b.get('chart') or {}
                cats, sers = ch.get('categories') or [], ch.get('series') or []
                if cats and sers:
                    rows = [['类目'] + [s.get('name') or '系列%d' % (i + 1)
                                        for i, s in enumerate(sers)]]
                    for i, cat in enumerate(cats):
                        row = [str(cat)]
                        for s in sers:
                            vals = s.get('values') or []
                            v = vals[i] if i < len(vals) else None
                            row.append('' if v is None else str(v))
                        rows.append(row)
                    units.append({'kind': 'table', 'block': b['id'], 'rows': rows,
                                  'header': True, 'ncols': len(rows[0]),
                                  'caption': b.get('caption') or '图表数据', 'points': 3})
                else:
                    units.append({'kind': 'image', 'block': b['id'], 'path': None,
                                  'caption': b.get('caption') or '图表', 'alt': '', 'points': 2})
            elif t == 'quote':
                units.append({'kind': 'quote', 'text': b['text'], 'block': b['id'], 'points': 2})

        # 中英对照稿：一页只留全文主语言，另一种语言整句进备注（不删原文）
        deck_lang = self.deck_lang()
        verdicts = {lang_of(u['text']) for u in units if u['kind'] == 'bullet'}
        verdicts |= {lang_of(x['text']) for x in para_sents}
        if 'zh' in verdicts and 'en' in verdicts:
            minority = 'en' if deck_lang == 'zh' else 'zh'
            keep = []
            for u in units:
                if u['kind'] == 'bullet' and lang_of(u['text']) == minority:
                    dropped.append({'text': u['text'], 'block': u['block'], 'why': 'lang'})
                else:
                    keep.append(u)
            units = keep
            keep_s = []
            for x in para_sents:
                if lang_of(x['text']) == minority:
                    dropped.append({'text': x['text'], 'block': x['block'], 'why': 'lang'})
                else:
                    keep_s.append(x)
            para_sents = keep_s
            if not [u for u in units if u['kind'] != 'sub'] and not para_sents:
                back = [d for d in dropped if d['why'] == 'lang'][:self.cap]
                for d in back:
                    dropped.remove(d)
                    units.append({'kind': 'bullet', 'text': d['text'], 'block': d['block'],
                                  'points': 1})
                if back:
                    self.warn('「%s」只有%s内容，已保留 %d 条，建议补译'
                              % (sec['title'], '英文' if minority == 'en' else '中文', len(back)))

        n_img = len([u for u in units if u['kind'] == 'image'])
        n_tab = len([u for u in units if u['kind'] in ('table', 'quote')])
        remaining = sum(wchars(u['text']) for u in units if u['kind'] == 'bullet') + \
            sum(wchars(x['text']) for x in para_sents)
        lead_pre = None
        if self.compact:
            # 一页一功能：先保住导语（第一句），再谈要点预算
            cand = next((x for x in para_sents
                         if x['seq'] == 0 and wchars(x['text']) <= 60), None)
            if cand is None and para_sents:
                cand = next((x for x in para_sents if wchars(x['text']) <= 60),
                            para_sents[0])
            if cand is not None:
                lead_pre = {'text': cand['text'], 'block': cand['block']}
                para_sents.remove(cand)
            kept, seen = [], 0
            for u in units:
                if u['kind'] == 'image':
                    seen += 1
                    if seen > 2:
                        dropped.append({'text': '截图未上屏：' + (u.get('caption') or u['block']),
                                        'block': u['block'], 'why': 'overflow'})
                        continue
                kept.append(u)
            units = kept
            n_img = min(2, n_img)
            pages_hint = 1
        else:
            pages_hint = max(1, int(math.ceil(remaining / float(BODY_CHARS))))
            pages_hint = max(pages_hint, int(math.ceil(n_img / float(IMAGES))), n_tab)
            pages_hint = min(pages_hint, 3)
        list_bullets = len([u for u in units if u['kind'] == 'bullet'])
        if self.compact:
            # 双图页版面留给截图，文字全部进备注；单图页 4 条要点
            budget = 4 if n_img <= 1 else 0
            keep_n = max(0, budget - list_bullets)
        else:
            keep_n = max(0, self.cap * pages_hint - list_bullets)
        kept = self._select(para_sents, keep_n)
        kept_ids = {id(x) for x in kept}
        for s in para_sents:
            if id(s) in kept_ids:
                units.append({'kind': 'bullet', 'text': s['text'], 'block': s['block'],
                              'points': 1.2 if wchars(s['text']) > BULLET_CHARS else 1,
                              'from_para': True, 'seq': s['seq']})
            else:
                dropped.append({'text': s['text'], 'block': s['block'], 'why': 'overflow'})
        order = {b['id']: i for i, b in enumerate(sec['blocks'])}
        units.sort(key=lambda u: order.get(u['block'], 0))

        # 首段首句做得体导语（不重复出现在要点里），前提是这一节内容足够多
        lead = lead_pre
        if lead is None and not sec.get('flat') and len(units) >= 3:
            first = next((u for u in units if u['kind'] == 'bullet' and u.get('from_para')
                          and u.get('seq') == 0 and chars(u['text']) <= 60), None)
            if first is not None:
                units.remove(first)
                lead = {'text': first['text'], 'block': first['block']}
        return units, dropped, pages_hint, lead

    def _dup(self, block_id, text):
        """跨全文去重：只对 >= 40 字的长段落生效。

        短句（规格行、参数行）在不同产品下重复是正常的，不能当冗余删掉。
        """
        if wchars(text) < 40:
            return False
        key = re.sub(r'[\s，。；：、！？,.;:!?（）()“”"\'‘’]', '', text)
        if key in self._seen:
            if key != self._seen[key]:
                self.dup_count += 1
            return True
        self._seen[key] = block_id
        return False

    def _select(self, sents, n):
        if n <= 0:
            return []
        if len(sents) <= n:
            return list(sents)

        def score(s):
            v = 0
            v += 2 if s['digits'] else 0
            v += 2 if 12 <= chars(s['text']) <= BULLET_CHARS else 0
            v += 2 if s['first'] else 0
            return v
        ranked = sorted(enumerate(sents), key=lambda kv: (-score(kv[1]), kv[0]))[:n]
        return [sents[i] for i, _ in sorted(ranked)]

    # ---------------- pagination ----------------
    def paginate(self, sec):
        if self.compact:
            return self.paginate_compact(sec)
        units, dropped, _hint, lead = self.units_for(sec)
        if not units:
            # 整节都是重复内容：不造空页，进备注并提示（标题仍会出现在目录/章节里）
            for d in dropped:
                self.notes_only.add(d['block'])
            if dropped:
                self.skipped.append({'section': sec['title'], 'blocks': sorted({d['block'] for d in dropped})})
                self.warn('「%s」整节内容与上文重复，未单独成页（共 %d 条）'
                          % (sec['title'], len(dropped)))
            return []

        pages = []
        state = {'pending': None}

        def blank(title):
            return {'units': [], 'points': 0.0, 'bullets': 0, 'chars': 0,
                    'tables': 0, 'images': 0, 'title': title, 'lead': None}

        def flush(cur):
            if cur['units']:
                pages.append(dict(cur))
            t = state['pending'] or sec['title']
            state['pending'] = None
            return blank(t)

        cur = blank(sec['title'])
        for u in units:
            if u['kind'] == 'sub':
                if cur['units']:
                    state['pending'] = u['text']
                    cur = flush(cur)
                else:
                    cur['title'] = u['text']
                continue
            size = u.get('points', 1)
            hard = (u['kind'] == 'table' and cur['tables'] >= 1) or \
                   (u['kind'] == 'image' and cur['images'] >= IMAGES) or \
                   (u['kind'] == 'bullet' and cur['bullets'] >= self.cap)
            soft = cur['points'] + size > 6.5 or \
                   (u['kind'] == 'bullet' and cur['chars'] + wchars(u['text']) > BODY_CHARS
                    and cur['bullets'] >= 2)
            if cur['units'] and (hard or soft):
                cur = flush(cur)
            if not cur['units'] and lead and not pages:
                cur['lead'] = lead['text']
                self.used.add(lead['block'])
            cur['units'].append(u)
            cur['points'] += size
            if u['kind'] == 'bullet':
                cur['bullets'] += 1
                cur['chars'] += wchars(u['text'])
            cur['tables'] += 1 if u['kind'] == 'table' else 0
            cur['images'] += 1 if u['kind'] == 'image' else 0
        if cur['units']:
            pages.append(dict(cur))

        for p in pages[1:]:
            if p['title'] == sec['title']:
                p['title'] = sec['title'] + '（续）'
        out = []
        for p in pages:
            page = self.compose(sec, p)
            if page:
                out.append(page)
        if dropped:
            if out:
                self._attach_notes(out[-1], dropped)
            for d in dropped:
                self.notes_only.add(d['block'])
        return self._merge_thin(out)

    def _merge_thin(self, pages):
        """把只有 1–2 条要点的续页并回上一页，避免出现「一页一句话」。"""
        out = []
        for p in pages:
            prev = out[-1] if out else None
            if prev and p['layout'] == 'bullets' and len(p['items']) <= 2 \
                    and not p['images'] and not p['table'] \
                    and prev['layout'] == 'bullets' and not prev['images'] and not prev['table'] \
                    and prev['section'] == p['section'] \
                    and len(prev['items']) + len(p['items']) <= self.cap:
                prev['items'] += p['items']
                prev['notes']['dropped'].extend(p['notes']['dropped'])
                prev['notes']['dropped_blocks'] = sorted(
                    set(prev['notes']['dropped_blocks']) | set(p['notes']['dropped_blocks']))
                prev['notes']['trace'] = sorted(set(prev['notes']['trace']) | set(p['notes']['trace']))
                continue
            out.append(p)
        return out

    def paginate_compact(self, sec):
        """一页一功能：表格单独成页（最多 2 页），其余合成 1 页。"""
        units, dropped, _hint, lead = self.units_for(sec)
        tables = [u for u in units if u['kind'] == 'table']
        rest = [u for u in units if u['kind'] != 'table']
        pages = []

        def blank():
            return {'units': [], 'points': 0.0, 'bullets': 0, 'chars': 0,
                    'tables': 0, 'images': 0, 'title': sec['title'], 'lead': None}

        if tables:
            # 表格页不塞正文：文字进备注，避免表格被挤小
            for d in [{'text': u['text'], 'block': u['block'], 'why': 'overflow'}
                      for u in rest if u['kind'] == 'bullet']:
                dropped.append(d)
            rows_total = sum(len(u['rows']) for u in tables)
            if len(tables) == 2 and rows_total <= 15:
                # 两段能并排放：一页双表，别拆成两页
                p = blank()
                p['units'] = list(tables)
                p['tables'] = 2
                p['multi_table'] = True
                p['title'] = sec['title']
                pages.append(p)
            else:
                for u in tables:
                    p = blank()
                    p['units'] = [u]
                    p['tables'] = 1
                    p['title'] = sec['title'] if u is tables[0] else sec['title'] + '（续）'
                    pages.append(p)
        elif rest:
            p = blank()
            p['units'] = rest
            for u in rest:
                if u['kind'] == 'bullet':
                    p['bullets'] += 1
                    p['chars'] += wchars(u['text'])
                p['images'] += 1 if u['kind'] == 'image' else 0
            if lead:
                p['lead'] = lead['text']
                self.used.add(lead['block'])
            pages.append(p)

        out = []
        for p in pages:
            page = self.compose(sec, p)
            if page:
                out.append(page)
        if dropped and out:
            self._attach_notes(out[-1], dropped)
            for d in dropped:
                self.notes_only.add(d['block'])
        return out

    def _attach_notes(self, page, dropped):
        page['notes']['dropped'].extend(d['text'] for d in dropped)
        page['notes']['dropped_blocks'] = sorted(
            set(page['notes']['dropped_blocks']) | {d['block'] for d in dropped})
        dups = sum(1 for d in dropped if d.get('why') == 'dup')
        if dups:
            page['notes']['note'] = '其中 %d 条与原文其他段落重复，已合并' % dups

    def _time_table(self, table):
        rows = table.get('rows') or []
        sample = ' '.join(str(c) for row in rows[:5] for c in row[:1])
        return bool(re.search(r'20\d{2}|年|季度|Q[1-4]|月', sample))

    def relation_for(self, layout, table, seq, images):
        """Planning hint: what the page is doing, independent of its visual layout."""
        if layout in ('cover', 'closing', 'agenda', 'section'):
            return 'frame'
        if layout == 'steps' or seq:
            return 'process'
        if layout in ('compare', 'table-2up'):
            return 'comparison'
        if layout in ('table', 'chart'):
            if table is not None and self._time_table(table):
                return 'time'
            return 'composition'
        if layout == 'cards':
            return 'hierarchy'
        return 'support'

    def compose(self, sec, p):
        table = next((u for u in p['units'] if u['kind'] == 'table'), None)
        images = [u for u in p['units'] if u['kind'] == 'image']
        bullets = [u for u in p['units'] if u['kind'] == 'bullet']
        quotes = [u for u in p['units'] if u['kind'] == 'quote']
        texts = [u['text'] for u in bullets]
        ordered = [u for u in bullets if u.get('ordered')]
        seq = bool(ordered) and len(ordered) >= len(bullets) * 0.6

        layout = 'bullets'
        if table is not None:
            layout = self.table_layout(table) if not bullets else 'table'
        if images and len(images) >= 2 and not bullets:
            layout = 'images'
        elif images and bullets:
            layout = 'image-text'
        elif images and not bullets and not table:
            layout = 'image-full'
        elif quotes and not bullets:
            layout = 'quote'
        elif seq and 3 <= len(bullets) <= 5 and all(wchars(t) <= 40 for t in texts):
            layout = 'steps'
        elif all(wchars(t) <= 18 for t in texts) and 3 <= len(bullets) <= 6:
            layout = 'cards'
        if not bullets and not table and not images and not quotes:
            return None
        if table is not None and bullets:
            layout = 'table'
        if p.get('multi_table'):
            layout = 'table-2up'
        if self.compact and images and table is None:
            layout = 'feature'

        chapter = sec.get('chapter')
        kicker = ''
        if chapter and sec.get('level', 1) > 1:
            kicker = ((chapter.get('num') + ' ') if chapter.get('num') else '') + \
                     chapter['title'].rstrip('：:')
        elif sec.get('num'):
            kicker = sec['num']
        elif chapter:
            kicker = chapter.get('num') or ''

        if CLOSING.search(sec['title']) and len(bullets) >= 3:
            layout = 'closing'

        title = p['title'].rstrip('：:')
        if wchars(title) > TITLE_CHARS:
            self.warn('「%s」标题约 %d 字宽，超出 %d 字上限，建议压句'
                      % (title, int(wchars(title)), TITLE_CHARS))

        for bid in sec.get('usecase_blocks') or []:
            self.used.add(bid)
        notes = {
            'script': '',
            'trace': sorted({u['block'] for u in p['units']}
                            | set(sec.get('usecase_blocks') or [])
                            | ({sec['block']} if sec['block'] else set())),
            'dropped': [],
            'dropped_blocks': [],
        }
        page = {
            'layout': layout,
            'relation': self.relation_for(layout, table, seq, images),
            'title': title,
            'kicker': kicker,
            'lead': p.get('lead') or '',
            'items': [{'text': t, 'kind': 'bullet'} for t in texts],
            'table': None,
            'images': [{'path': im.get('path'), 'caption': im.get('caption'),
                        'alt': im.get('alt')} for im in images],
            'notes': notes,
            'usecases': list(sec.get('usecases') or [])[:4],
            'section': sec['title'],
            'salvaged_title': bool(sec.get('salvaged')),
        }
        page['tables'] = [
            {'header': u.get('header', False),
             'rows': u['rows'],
             'ncols': u.get('ncols', len(u['rows'][0]) if u['rows'] else 0),
             'caption': u.get('caption') or ''}
            for u in p['units'] if u['kind'] == 'table']
        if table is not None:
            rows = table['rows']
            page['chart_candidate'] = self.is_chart(table)
            page['table'] = {'header': table.get('header', False),
                             'rows': rows,
                             'ncols': table.get('ncols', len(rows[0]) if rows else 0),
                             'caption': table.get('caption') or ''}
            if page['table']['ncols'] > TABLE_COLS:
                self.warn('「%s」的表格有 %d 列，超出 %d 列，排版时需合并列' %
                          (sec['title'], page['table']['ncols'], TABLE_COLS))
        if quotes:
            page['quote'] = quotes[0]['text']
            page['items'] = []
        for u in bullets:
            self.used.add(u['block'])
        for im in images:
            self.used.add(im['block'])
        if table is not None:
            self.used.add(table['block'])
        for u in quotes:
            self.used.add(u['block'])
        return page

    def table_layout(self, table):
        rows = table['rows']
        if len(rows) <= 1:
            return 'table'
        body = rows[1:] if table.get('header') else rows
        pairs = 0
        if table.get('ncols') == 2:
            pairs = sum(1 for r in body if len(r) == 2 and is_number(r[1]))
        if table.get('ncols') == 2 and pairs >= max(2, len(body) // 2):
            return 'compare'
        return 'table'

    def is_chart(self, table):
        rows = table['rows']
        ncols = table.get('ncols') or 0
        if not (3 <= len(rows) <= 8) or ncols not in (2, 3):
            return False
        body = rows[1:] if table.get('header') else rows
        numeric = 0
        total = 0
        for r in body:
            for cell in r[1:]:
                total += 1
                numeric += 1 if is_number(cell) else 0
        return total > 0 and numeric / float(total) >= 0.6

    # ---------------- front matter ----------------
    def cover(self, chapters):
        title = self.doc_title()
        sub = self.m['source'].get('subject') or ''
        if not sub:
            sub_block = next((b for b in self.blocks if b['type'] == 'subtitle'), None)
            sub = sub_block['text'] if sub_block else ''
        n_units = len(chapters) if len(chapters) > 1 else len(chapters[0]['sections'])
        stats = [
            ['%d' % n_units, '章节'],
            ['%d' % self.m['stats']['tables'], '表格'],
            ['%d' % self.m['stats']['images'], '图片'],
        ]
        return {'layout': 'cover', 'relation': 'frame', 'title': title, 'kicker': '', 'lead': sub,
                'items': [], 'table': None, 'images': [], 'stats': stats,
                'notes': {'script': '', 'trace': [], 'dropped': [], 'dropped_blocks': []},
                'section': ''}

    def agenda(self, chapters):
        items = [{'text': ch['title'], 'kind': 'bullet'} for ch in chapters[:8]]
        if len(chapters) > 8:
            self.warn('章节 %d 个，目录页只放前 8 个，其余合并' % len(chapters))
        return {'layout': 'agenda', 'relation': 'frame', 'title': '目录', 'kicker': '', 'lead': '',
                'items': items, 'table': None, 'images': [],
                'notes': {'script': '', 'trace': [], 'dropped': [], 'dropped_blocks': []},
                'section': ''}

    def divider(self, ch, idx):
        return {'layout': 'section', 'relation': 'frame', 'title': ch['title'], 'kicker': 'CHAPTER %02d' % idx,
                'lead': '', 'items': [], 'table': None, 'images': [], 'chapter_no': idx,
                'notes': {'script': '', 'trace': [ch['block']] if ch['block'] else [],
                          'dropped': [], 'dropped_blocks': []},
                'section': ''}

    # ---------------- assemble ----------------
    def build(self):
        chapters, sections = self.collect()
        sections = self.merge_tiny(sections)
        for ch in chapters:
            ch['sections'] = [s for s in sections if s['chapter'] is ch]
        chapters = [c for c in chapters if c['sections']]

        body = []
        for ch in chapters:
            ch_pages = []
            for sec in ch['sections']:
                ch_pages.extend(self.paginate(sec))
            if not ch_pages:
                continue
            ch['pages'] = ch_pages
            body.extend(ch_pages)

        dividers = self.force_dividers
        if dividers is None:
            dividers = len(chapters) >= 3 and len(body) >= 12
        agenda = self.force_agenda
        if agenda is None:
            agenda = len(chapters) >= 3 and len(body) >= 8

        pages = [self.cover(chapters)]
        if agenda:
            pages.append(self.agenda(chapters))
        for i, ch in enumerate(chapters, 1):
            if dividers:
                pages.append(self.divider(ch, i))
            pages.extend(ch['pages'])

        for i, p in enumerate(pages, 1):
            p['no'] = i
        self.pages = pages
        self.finish(chapters)

    def finish(self, chapters):
        src = self.m['source']
        on_slide_chars = sum(sum(chars(it['text']) for it in p['items']) for p in self.pages)
        total_chars = max(1, self.m['stats']['chars'])
        noted = sum(len(p['notes']['dropped']) for p in self.pages)
        untraced = []
        for b in self.blocks:
            if b['type'] in ('title', 'subtitle', 'caption', 'caption_used', 'toc'):
                continue
            if b['id'] in self.used or b['id'] in self.notes_only:
                continue
            untraced.append(b['id'])
        if untraced:
            self.warn('%d 个内容块既没上屏也没进备注：%s' % (len(untraced), '、'.join(untraced[:10])))
        salv = sorted({p.get('section') for p in self.pages if p.get('salvaged_title')})
        if salv:
            self.warn('补出 %d 个小标题（原文没有标题样式），涉及 %d 页，请核对：%s'
                      % (len(salv), sum(1 for p in self.pages if p.get('salvaged_title')),
                         '、'.join(salv[:6]) + ('…' if len(salv) > 6 else '')))
        if self.dup_count:
            self.warn('合并了 %d 处重复内容，只保留首次出现（其余块见 skipped_sections）' % self.dup_count)
        per_section = Counter(p.get('section') for p in self.pages if p.get('section'))
        for title, n in per_section.items():
            if n > 4:
                self.warn('「%s」占 %d 页，建议压成一页参数表或只留重点' % (title, n))
        dup_titles = [t for t, n in Counter(p.get('section') for p in self.pages
                                            if p.get('section')).items() if n and sum(
            1 for b in self.blocks if b['type'] == 'heading' and b['text'] == t) > 1]
        if dup_titles:
            self.warn('%d 个节标题在原文里重复出现：%s，请确认是否要合并'
                      % (len(dup_titles), '、'.join(dup_titles[:4])))
        if len(self.pages) > 40:
            self.warn('自然排布 %d 页，远超汇报篇幅；这份文档更像产品册/手册，建议先限定章节、'
                      '按产品线拆成多份，或只保留重点' % len(self.pages))
        if self.target:
            delta = len(self.pages) - self.target
            if delta > 0:
                self.warn('自然排布 %d 页，超出目标 %d 页；可删目录/章节页、合并薄章节，或接受当前页数'
                          % (len(self.pages), self.target))
            elif delta < -2:
                self.warn('自然排布 %d 页，比目标 %d 页少；可加章节页或扩写要点' % (len(self.pages), self.target))
        # 上屏率 = 上屏字数 / 全文正文字数（表格按单元格算），两边口径一致，永远 <= 100%
        denom, slide_w = 0.0, 0.0
        for b in self.blocks:
            if b['type'] in ('title', 'subtitle', 'caption', 'caption_used'):
                continue
            if b['type'] == 'table':
                denom += sum(wchars(c) for r in b['rows'] for c in r)
            else:
                denom += wchars(b.get('text') or '')
        for p in self.pages:
            slide_w += wchars(p.get('lead') or '')
            slide_w += sum(wchars(it['text']) for it in p['items'])
            if p.get('table'):
                slide_w += sum(wchars(c) for r in p['table']['rows'] for c in r)
        self.summary = {
            'pages': len(self.pages),
            'chapters': len(chapters),
            'sections': sum(len(c['sections']) for c in chapters),
            'target': self.target,
            'total_chars': self.m['stats']['chars'],
            'slide_ratio': round(slide_w / max(1.0, denom), 2),
            'on_slide_chars': int(round(slide_w)),
            'lang': self.deck_lang(),
            'notes_items': noted,
            'duplicates': self.dup_count,
            'skipped_sections': self.skipped,
            'untraced': untraced,
            'layouts': dict(Counter(p['layout'] for p in self.pages)),
            'relations': dict(Counter(p.get('relation') for p in self.pages)),
        }

    def warn(self, msg):
        if msg not in self._warn_seen:
            self._warn_seen.add(msg)
            self.warnings.append(msg)

    # ---------------- outputs ----------------
    def plan(self):
        return {
            'schema': 'deck-plan/1',
            'source': self.m['source'],
            'stats': self.m['stats'],
            'params': {'max_bullets': self.cap, 'body_chars': BODY_CHARS,
                       'table_rows': TABLE_ROWS, 'table_cols': TABLE_COLS,
                       'images': IMAGES, 'title_chars': TITLE_CHARS,
                       'keep_structure': self.keep_structure},
            'summary': self.summary,
            'warnings': self.warnings,
            'pages': self.pages,
        }


def to_markdown(plan):
    s = plan['summary']
    src = plan['source']
    out = ['# 分页方案 · %s' % (src.get('title') or src.get('file')), '']
    out.append('素材：`%s` · %s 字 · %d 段落 / %d 标题 / %d 表 / %d 图' % (
        src.get('file'), format(plan['stats']['chars'], ','), plan['stats']['blocks'],
        plan['stats']['headings'], plan['stats']['tables'], plan['stats']['images']))
    target = ('目标 %d 页，' % s['target']) if s['target'] else ''
    out.append('建议 %d 页（%s上屏 %d 字，占全文 %d%%）· %d 章 / %d 节' % (
        s['pages'], target, s['on_slide_chars'], int(s['slide_ratio'] * 100),
        s['chapters'], s['sections']))
    out.append('')
    out.append('| # | 版式 | 关系 | 标题 | 要点 | 备注承接 |')
    out.append('| --- | --- | --- | --- | --- | --- |')
    for p in plan['pages']:
        what = []
        if p['table']:
            what.append('表 %d 行' % len(p['table']['rows']))
        if p['images']:
            what.append('图 %d' % len(p['images']))
        items = len(p['items'])
        out.append('| %02d | %s | %s | %s | %s%s | %d 条 |' % (
            p['no'], LAYOUT_CN.get(p['layout'], p['layout']),
            RELATION_CN.get(p.get('relation'), p.get('relation') or '—'),
            p['title'].replace('|', '/'),
            ('%d 条' % items) if items else '—',
            (' · ' + ' · '.join(what)) if what else '',
            len(p['notes']['dropped'])))
    out.append('')
    if plan['warnings']:
        out.append('## 待确认（%d）' % len(plan['warnings']))
        for i, w in enumerate(plan['warnings'], 1):
            out.append('%d. %s' % (i, w))
        out.append('')
    noted = [(p['no'], p['title'], p['notes']['dropped']) for p in plan['pages'] if p['notes']['dropped']]
    if noted:
        out.append('## 未上屏（转入备注）')
        for no, title, dropped in noted:
            out.append('- 第 %02d 页「%s」：%d 条' % (no, title, len(dropped)))
        out.append('')
    out.append('---')
    out.append('核对顺序：页码 → 版式 → 标题 → 上屏要点 → 待确认 → 未上屏。'
               '确认后再定风格、出代表页 Demo，避免返工。')
    return '\n'.join(out) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description='content.json -> plan.json + plan.md')
    ap.add_argument('content')
    ap.add_argument('--out', required=True)
    ap.add_argument('--pages', type=int, default=None, help='目标页数（只做对比告警，不硬裁内容）')
    ap.add_argument('--max-bullets', type=int, default=None, help='每页要点上限，默认 5')
    ap.add_argument('--dividers', dest='dividers', action='store_true', default=None)
    ap.add_argument('--no-dividers', dest='dividers', action='store_false')
    ap.add_argument('--compact', action='store_true',
                    help='一功能一页：每节 1 页，截图最多 2 张，其余进备注')
    ap.add_argument('--keep-structure', action='store_true',
                    help='保留原结构：不把内容过少的小节并入下一节')
    ap.add_argument('--agenda', dest='agenda', action='store_true', default=None)
    ap.add_argument('--no-agenda', dest='agenda', action='store_false')
    args = ap.parse_args(argv)

    model = json.loads(Path(args.content).read_text(encoding='utf-8'))
    planner = Planner(model, pages=args.pages, max_bullets=args.max_bullets,
                      dividers=args.dividers, agenda=args.agenda, compact=args.compact,
                      keep_structure=args.keep_structure)
    planner.build()
    plan = planner.plan()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
    (out / 'plan.md').write_text(to_markdown(plan), encoding='utf-8')
    s = plan['summary']
    print('saved %s' % (out / 'plan.json'))
    print('  %d pages (%s) · %d chapters · %d sections · on-slide %d%% of text · %d notes items · %d warnings'
          % (s['pages'], ', '.join('%s×%d' % (LAYOUT_CN.get(k, k), v) for k, v in sorted(s['layouts'].items())),
             s['chapters'], s['sections'], int(s['slide_ratio'] * 100), s['notes_items'],
             len(plan['warnings'])))
    for w in plan['warnings'][:6]:
        print('  ! %s' % w)
    return 0


if __name__ == '__main__':
    sys.exit(main())
