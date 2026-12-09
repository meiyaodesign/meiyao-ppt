#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""docx -> content model (JSON + Markdown digest).

Zero third-party dependencies: python-docx is not required (and does not expose
numbering, footnotes or comments anyway). We read the OOXML package directly.

    python3 doc_ingest.py report.docx --out decks/report/ingest
    python3 doc_ingest.py report.docx --out ... --no-media

Writes <out>/content.json, <out>/content.md and <out>/media/*.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import zipfile
from pathlib import Path

from lxml import etree

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
WP = 'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing'
V = 'urn:schemas-microsoft-com:vml'
C = 'http://schemas.openxmlformats.org/drawingml/2006/chart'
DGM = 'http://schemas.openxmlformats.org/drawingml/2006/diagram'
DC = 'http://purl.org/dc/elements/1.1/'
DCTERMS = 'http://purl.org/dc/terms/'
PKGREL = 'http://schemas.openxmlformats.org/package/2006/relationships'

def q(ns, tag):
    return '{%s}%s' % (ns, tag)

def local(el):
    return etree.QName(el).localname if isinstance(el.tag, str) else ''

def attr(el, name, ns=W):
    return el.get(q(ns, name)) if el is not None else None

CJK = re.compile(r'[\u2e80-\u9fff\u3000-\u303f\uff00-\uffef]')
NUM = re.compile(r'[0-9A-Za-z]')

# 常见中文层级编号；rank 越小层级越高。只在正文里找不到样式/大纲级别时兜底。
HEAD_NUM = [
    ('chapter', re.compile(r'^第\s*[一二三四五六七八九十百零〇\d]+\s*[章篇]'), 0),
    ('part', re.compile(r'^第\s*[一二三四五六七八九十百零〇\d]+\s*[部分]'), 0),
    ('cn1', re.compile(r'^[一二三四五六七八九十]+\s*[、．.]\s*'), 1),
    ('cn2', re.compile(r'^[（(]\s*[一二三四五六七八九十]+\s*[）)]\s*'), 2),
    ('num1', re.compile(r'^\d+\s*[、．.]\s+?'), 3),
    ('num2', re.compile(r'^\d+(?:\.\d+)+\s*[、．.]?\s*'), 4),
    ('num3', re.compile(r'^[（(]\s*\d+\s*[）)]\s*'), 5),
    ('circ', re.compile(r'^[\u2460-\u2473]\s*'), 6),
]

CAPTION = re.compile(r'^\s*(图|表|Figure|Table|Fig\.)\s*[\d一二三四五六七八九十]+([-－.]\d+)*')


def txt(el):
    """All text of a paragraph, in document order, ignoring text boxes."""
    out = []
    for node in el.iter():
        tag = local(node)
        if tag == 't':
            out.append(node.text or '')
        elif tag == 'tab':
            out.append('\t')
        elif tag in ('br', 'cr'):
            out.append('\n')
        elif tag == 'noBreakHyphen':
            out.append('-')
    return ''.join(out)


def squeeze(s):
    return re.sub(r'[ \t\u3000]+', ' ', s.replace('\n', ' ')).strip()


def char_count(s):
    return sum(1 for ch in s if not ch.isspace())


def split_prefix(text):
    """把标题里手打的编号拆出来：'1.2 建设目标' -> ('1.2', '建设目标')。"""
    for _, rx, _ in HEAD_NUM:
        m = rx.match(text)
        if m:
            rest = text[m.end():].strip()
            if rest:
                return m.group(0).strip(), rest
            return m.group(0).strip(), text
    return '', text


class Package(object):
    def __init__(self, path):
        self.path = Path(path)
        self.zf = zipfile.ZipFile(str(path))
        self.names = set(self.zf.namelist())
        self.rels = self._rels('word/_rels/document.xml.rels')
        self.styles = self._styles()
        self.numbering = self._numbering()
        self.footnotes = self._notes('word/footnotes.xml', 'footnote')
        self.endnotes = self._notes('word/endnotes.xml', 'endnote')
        self.comments = self._comments()
        self.core = self._core()
        self.headers = self._headers()

    def xml(self, name):
        if name not in self.names:
            return None
        return etree.fromstring(self.zf.read(name))

    def _rels(self, name):
        root = self.xml(name)
        if root is None:
            return {}
        out = {}
        for rel in root.findall(q(PKGREL, 'Relationship')):
            out[rel.get('Id')] = rel.get('Target')
        return out

    def _styles(self):
        root = self.xml('word/styles.xml')
        styles = {}
        if root is None:
            return styles
        for st in root.findall(q(W, 'style')):
            sid = attr(st, 'styleId')
            name_el = st.find(q(W, 'name'))
            based = st.find(q(W, 'basedOn'))
            ppr = st.find(q(W, 'pPr'))
            outline = ppr.find(q(W, 'outlineLvl')) if ppr is not None else None
            styles[sid] = {
                'name': attr(name_el, 'val') or sid,
                'basedOn': attr(based, 'val'),
                'outline': int(attr(outline, 'val')) + 1 if outline is not None
                and attr(outline, 'val', W) is not None else None,
                'type': attr(st, 'type'),
            }
        return styles

    def style_outline(self, sid):
        """Resolve outline level through basedOn chain (styles only go one deep)."""
        seen = set()
        while sid and sid in self.styles and sid not in seen:
            seen.add(sid)
            st = self.styles[sid]
            if st['outline']:
                return st['outline']
            sid = st['basedOn']
        return None

    def style_name(self, sid):
        return self.styles.get(sid, {}).get('name', sid or '')

    def _numbering(self):
        root = self.xml('word/numbering.xml')
        nums = {}
        if root is None:
            return nums
        absmap = {}
        for an in root.findall(q(W, 'abstractNum')):
            aid = attr(an, 'abstractNumId')
            lvls = {}
            for lv in an.findall(q(W, 'lvl')):
                ilvl = int(attr(lv, 'ilvl') or 0)
                fmt = lv.find(q(W, 'numFmt'))
                text = lv.find(q(W, 'lvlText'))
                start = lv.find(q(W, 'start'))
                lvls[ilvl] = {
                    'fmt': attr(fmt, 'val'),
                    'text': attr(text, 'val') or '',
                    'start': int(attr(start, 'val') or 1),
                }
            absmap[aid] = lvls
        for num in root.findall(q(W, 'num')):
            nid = attr(num, 'numId')
            aid_el = num.find(q(W, 'abstractNumId'))
            if aid_el is not None:
                nums[nid] = absmap.get(attr(aid_el, 'val'), {})
        return nums

    def _notes(self, name, tag):
        root = self.xml(name)
        out = {}
        if root is None:
            return out
        for note in root.findall(q(W, tag)):
            nid = attr(note, 'id')
            if nid in ('-1', '0', '1'):
                continue
            out[nid] = squeeze(' '.join(txt(p) for p in note.findall(q(W, 'p'))))
        return out

    def _comments(self):
        root = self.xml('word/comments.xml')
        out = {}
        if root is None:
            return out
        for cm in root.findall(q(W, 'comment')):
            out[attr(cm, 'id')] = {
                'author': attr(cm, 'author') or '',
                'date': attr(cm, 'date') or '',
                'text': squeeze(' '.join(txt(p) for p in cm.findall(q(W, 'p')))),
            }
        return out

    def _core(self):
        root = self.xml('docProps/core.xml')
        out = {}
        if root is None:
            return out
        for key, tag, ns in (('title', 'title', DC), ('author', 'creator', DC),
                             ('subject', 'subject', DC), ('keywords', 'keywords', DC),
                             ('created', 'created', DCTERMS)):
            el = root.find(q(ns, tag))
            if el is not None and (el.text or '').strip():
                out[key] = el.text.strip()
        return out

    def _headers(self):
        texts = []
        for name in sorted(n for n in self.names if re.match(r'word/header\d+\.xml$', n)):
            root = self.xml(name)
            if root is None:
                continue
            s = squeeze(' '.join(txt(p) for p in root.findall('.//' + q(W, 'p'))))
            if s and s not in texts:
                texts.append(s)
        return texts

    def media(self, rid):
        target = self.rels.get(rid)
        if not target:
            return None
        name = target.lstrip('/')
        if not name.startswith('word/'):
            name = 'word/' + name
        return name if name in self.names else None


class Reader(object):
    def __init__(self, path, media_dir=None):
        self.pkg = Package(path)
        self.path = Path(path)
        self.media_dir = Path(media_dir) if media_dir else None
        self.blocks = []
        self._media_by_hash = {}
        self.counters = {}
        self._saw_title = False

    # ---------- numbering ----------
    def marker(self, num_id, ilvl):
        lvls = self.pkg.numbering.get(num_id) or {}
        lv = lvls.get(ilvl) or {}
        counts = self.counters.setdefault(num_id, {})
        counts[ilvl] = counts.get(ilvl, (lv.get('start') or 1) - 1) + 1
        for deeper in [k for k in counts if k > ilvl]:
            counts.pop(deeper, None)
        fmt = lv.get('fmt') or 'bullet'
        if fmt == 'bullet' or not lv.get('text'):
            return '•'
        text = lv.get('text') or ''
        for k in range(1, 10):
            text = text.replace('%%%d' % k, str(counts.get(k - 1, 1)))
        return text.strip() or '•'

    # ---------- blocks ----------
    def parse_para(self, p):
        ppr = p.find(q(W, 'pPr'))
        sid = attr(ppr.find(q(W, 'pStyle')), 'val') if ppr is not None else None
        raw = txt(p).strip('\n')
        text = squeeze(raw)
        if not text:
            # 图片/图表常常独占一段，不能因为没文字就丢掉
            for im in self.images_in(p):
                self.blocks.append(im)
            return None

        outline = None
        if ppr is not None:
            ol = ppr.find(q(W, 'outlineLvl'))
            if ol is not None:
                outline = int(attr(ol, 'val')) + 1
        if outline is None:
            outline = self.pkg.style_outline(sid)
        sname = self.pkg.style_name(sid)
        low = sname.lower()
        if low in ('title', '题目', '文档标题'):
            # 一份文档只认第一个 Title 为文名；后面再用 Title 的按章节标题处理，
            # 长得像正文的（模板误套样式）直接降回段落。
            if char_count(text) <= 30 and not text.rstrip().endswith('：'):
                first = not self._saw_title
                self._saw_title = True
                return {'id': None, 'type': 'title' if first else 'heading',
                        'level': None if first else 1, 'num': '',
                        'text': text, 'style': sid, 'style_name': sname,
                        'chars': char_count(text), 'bold': True, 'confidence': 0.8}
            # 长文本或「xx：」套 Title 样式，是模板误用，按正文处理
            low = 'para'
            outline = None
        if low == 'subtitle':
            return {'id': None, 'type': 'subtitle', 'text': text, 'style': sid,
                    'style_name': sname, 'chars': char_count(text), 'bold': False}
        if outline is None:
            m = re.match(r'(?:heading|标题)\s*(\d)', low)
            if m:
                outline = int(m.group(1))

        numpr = ppr.find(q(W, 'numPr')) if ppr is not None else None
        num_id = ilvl = None
        if numpr is not None:
            nid_el = numpr.find(q(W, 'numId'))
            il_el = numpr.find(q(W, 'ilvl'))
            num_id = attr(nid_el, 'val') if nid_el is not None else None
            ilvl = int(attr(il_el, 'val') or 0) if il_el is not None else 0
        numbered = num_id not in (None, '0')

        marker = self.marker(num_id, ilvl) if numbered else ''

        # 中文编号 / 加粗兜底：只有样式或大纲级别缺失时才猜
        heading_level = outline
        prefix = None
        for key, rx, rank in HEAD_NUM:
            m = rx.match(text)
            if m:
                prefix = (key, rank, m)
                break

        runs = p.findall('.//' + q(W, 'r'))
        bold_all = bool(runs) and all(
            (r.find(q(W, 'rPr')) is not None and
             r.find(q(W, 'rPr')).find(q(W, 'b')) is not None) for r in runs)

        tail = text.rstrip()
        short = char_count(text) <= 42 and not tail.endswith(('。', '；', '！', '？'))
        guess = None
        confidence = 1.0
        if heading_level is None and prefix and short:
            guess = {'kind': prefix[0], 'rank': prefix[1], 'bold': bold_all,
                     'strip': prefix[2].end()}
            confidence = 0.8 if bold_all else 0.6
        if heading_level is None and guess is None and bold_all and char_count(text) <= 30 \
                and not tail.endswith(('。', '；')):
            guess = {'kind': 'bold', 'rank': 9, 'bold': True, 'strip': 0}
            confidence = 0.4

        foot_ids = [attr(el, 'id') for el in p.findall('.//' + q(W, 'footnoteReference'))]
        end_ids = [attr(el, 'id') for el in p.findall('.//' + q(W, 'endnoteReference'))]
        notes = [self.pkg.footnotes[i] for i in foot_ids if i in self.pkg.footnotes]
        notes += [self.pkg.endnotes[i] for i in end_ids if i in self.pkg.endnotes]

        cids = [attr(el, 'id') for el in p.findall('.//' + q(W, 'commentReference'))]
        comments = [dict(id=i, **self.pkg.comments[i]) for i in cids if i in self.pkg.comments]

        imgs = self.images_in(p)

        if imgs:
            for im in imgs:
                im['notes'] = notes
                self.blocks.append(im)
            notes = []

        base = {
            'id': None,
            'text': text,
            'style': sid,
            'style_name': sname,
            'chars': char_count(text),
            'bold': bold_all,
        }
        if notes:
            base['footnotes'] = notes
        if comments:
            base['comments'] = comments

        if heading_level:
            base['type'] = 'heading'
            base['level'] = heading_level
            base['confidence'] = 1.0
            num, body = marker, text
            if marker and text.startswith(marker):
                body = text[len(marker):].strip()
            elif not marker:
                num, body = split_prefix(text)
            base['num'] = num
            base['text'] = body or text
            return base
        if guess:
            base['type'] = 'heading'
            base['level'] = None            # 先挂起，由全文规则决定
            base['guess'] = guess['kind']
            base['guess_rank'] = guess['rank']
            base['guess_bold'] = guess['bold']
            base['confidence'] = confidence
            base['raw_marker'] = marker
            base['raw_ilvl'] = ilvl or 0
            base['text'] = text[guess['strip']:].strip() or text
            return base
        if numbered:
            base['type'] = 'list'
            base['ordered'] = marker not in ('•',)
            base['marker'] = marker
            base['level'] = ilvl
            return base
        if re.match(r'^[\u2460-\u2473]', text) and char_count(text) <= 80:
            base['type'] = 'list'
            base['ordered'] = True
            base['marker'] = text[0]
            base['text'] = text[1:].strip()
            base['level'] = 0
            return base
        if CAPTION.match(text):
            base['type'] = 'caption'
            return base
        if low in ('quote', '引用', 'intense quote'):
            base['type'] = 'quote'
            return base
        base['type'] = 'para'
        return base

    def images_in(self, p):
        out = []
        for dr in p.findall('.//' + q(W, 'drawing')):
            for blip in dr.findall('.//' + q(A, 'blip')):
                out.extend(self._image_block(blip.get(q(R, 'embed')), dr))
            for chart in dr.findall('.//' + q(C, 'chart')):
                out.append(self._chart_block(chart.get(q(R, 'id'))))
            for rel in dr.findall('.//' + q(DGM, 'relIds')):
                out.extend(self._diagram_blocks(rel.get(q(R, 'dm'))))
        for img in p.findall('.//' + q(V, 'imagedata')):
            out.extend(self._image_block(img.get(q(R, 'id')), img))
        return out

    def _diagram_blocks(self, rid):
        target = self.rels.get(rid) if rid else None
        if not target:
            return []
        name = target if target.startswith('word/') else 'word/' + target.lstrip('/')
        root = self.pkg.xml(name)
        if root is None:
            return []
        texts = []
        for t in root.findall('.//' + q(DGM, 't')):
            s = ''.join(x.text or '' for x in t.findall('.//' + q(A, 't'))).strip()
            if s:
                texts.append(s)
        if not texts:
            return []
        return [{'type': 'list', 'ordered': False, 'marker': '•', 'level': 0,
                 'text': s, 'chars': char_count(s), 'diagram': True} for s in texts]

    def _chart_block(self, rid):
        target = self.rels.get(rid) if rid else None
        base = {'type': 'chart', 'text': '[图表]', 'chars': 0}
        if not target:
            return base
        name = target if target.startswith('word/') else 'word/' + target.lstrip('/')
        root = self.pkg.xml(name)
        if root is None:
            return base
        sers = root.findall('.//' + q(C, 'ser'))
        cats, series = [], []
        for si, ser in enumerate(sers, 1):
            name_el = ser.find('.//' + q(C, 'tx') + '//' + q(C, 'v'))
            sname = (name_el.text if name_el is not None else '') or '系列%d' % si
            cat = ser.find('.//' + q(C, 'cat') + '//' + q(C, 'strCache'))
            if cat is not None and not cats:
                cats = [(p.find(q(C, 'v')).text if p.find(q(C, 'v')) is not None else '')
                        for p in cat.findall(q(C, 'pt'))]
            if not cats:
                cat = ser.find('.//' + q(C, 'cat') + '//' + q(C, 'numCache'))
                if cat is not None:
                    cats = [(p.find(q(C, 'v')).text if p.find(q(C, 'v')) is not None else '')
                            for p in cat.findall(q(C, 'pt'))]
            val = ser.find('.//' + q(C, 'val') + '//' + q(C, 'numCache'))
            vals = []
            if val is not None:
                for p in val.findall(q(C, 'pt')):
                    v = p.find(q(C, 'v'))
                    vals.append(v.text if v is not None else None)
            series.append({'name': sname, 'values': vals})
        first = None
        plot_area = root.find('.//' + q(C, 'plotArea'))
        if plot_area is not None:
            for ch in plot_area:
                tag = local(ch)
                if tag.endswith('Chart'):
                    first = tag
                    break
        if cats:
            base['text'] = '[图表] ' + '；'.join(
                '%s=%s' % (s['name'], ','.join('' if v is None else str(v) for v in s['values']))
                for s in series)
            base['chart'] = {'type': first or 'chart', 'categories': cats, 'series': series}
            base['chars'] = char_count(base['text'])
        return base

    def _image_block(self, rid, holder):
        src = self.pkg.media(rid) if rid else None
        if not src:
            return []
        blob = self.pkg.zf.read(src)
        sha = hashlib.sha1(blob).hexdigest()
        size = None
        ext = holder.find('.//' + q(WP, 'extent'))
        if ext is not None:
            try:
                size = (round(int(ext.get('cx')) / 9525.0), round(int(ext.get('cy')) / 9525.0))
            except (TypeError, ValueError):
                size = None
        alt = ''
        docpr = holder.find('.//' + q(WP, 'docPr'))
        if docpr is not None:
            alt = docpr.get('descr') or docpr.get('title') or ''
        if sha in self._media_by_hash:
            rel = self._media_by_hash[sha]
        else:
            suffix = os.path.splitext(src)[1].lower() or '.bin'
            rel = 'media/img%03d%s' % (len(self._media_by_hash) + 1, suffix)
            self._media_by_hash[sha] = rel
            if self.media_dir is not None:
                self.media_dir.mkdir(parents=True, exist_ok=True)
                (self.media_dir / Path(rel).name).write_bytes(blob)
        return [{'type': 'image', 'path': rel, 'sha1': sha, 'size': size,
                 'alt': alt, 'text': '[图片]', 'chars': 0}]

    def parse_table(self, tbl):
        rows = []
        header = False
        for tr in tbl.findall(q(W, 'tr')):
            trpr = tr.find(q(W, 'trPr'))
            if trpr is not None and trpr.find(q(W, 'tblHeader')) is not None:
                header = True
            cells = []
            for tc in tr.findall(q(W, 'tc')):
                parts = [squeeze(txt(p)) for p in tc.findall(q(W, 'p'))]
                cells.append(' / '.join(x for x in parts if x))
            rows.append(cells)
        if not rows:
            return None
        caption = ''
        # 合并单元格的表格常把标题单独放在首行（只有一格），当题注用
        if len(rows) > 1 and len(rows[0]) == 1 and max(len(r) for r in rows[1:]) > 1:
            caption = squeeze(rows[0][0])
            rows = rows[1:]
        if not header and rows and rows[0]:
            bolds = 0
            first = tbl.findall(q(W, 'tr'))
            if first:
                for tc in first[0].findall(q(W, 'tc')):
                    rs = tc.findall('.//' + q(W, 'r'))
                    if rs and all((r.find(q(W, 'rPr')) is not None and
                                   r.find(q(W, 'rPr')).find(q(W, 'b')) is not None) for r in rs):
                        bolds += 1
                header = bolds == len(rows[0])
        # 没加粗但明显是表头（全是短标签、无数字，下面全是带数字的数据）
        if not header and rows and not any(re.search(r'\d', c) for c in rows[0]):
            body_nums = sum(1 for r in rows[1:] for c in r if re.search(r'\d', c))
            if body_nums >= max(2, len(rows) - 1):
                header = True
        ncols = max(len(r) for r in rows)
        out = {'type': 'table', 'rows': rows, 'header': header, 'ncols': ncols,
               'nrows': len(rows), 'chars': sum(char_count(c) for r in rows for c in r),
               'text': ' / '.join(rows[0])[:60]}
        if caption:
            out['caption'] = caption
        return out

    def read(self):
        root = self.pkg.xml('word/document.xml')
        if root is None:
            raise SystemExit('not a Word document: missing word/document.xml')
        body = root.find(q(W, 'body'))
        self.walk(body)
        self.attach_captions()
        self.normalize_guesses()
        self.normalize_levels()
        self.mark_toc()
        self.salvage_headings()
        self.number_blocks()
        return self.model()

    def walk(self, parent):
        for el in parent:
            tag = local(el)
            if tag == 'p':
                b = self.parse_para(el)
                if b:
                    self.blocks.append(b)
            elif tag == 'tbl':
                t = self.parse_table(el)
                if t:
                    self.blocks.append(t)
            elif tag == 'sdt':
                content = el.find(q(W, 'sdtContent'))
                if content is not None:
                    self.walk(content)

    def mark_toc(self):
        """Word 里手打的目录（「多维筛选 2」这种行）当编辑信息，不进分页。"""
        line = re.compile(r'^\S.{1,28}\s+\d{1,3}$')
        run = []

        def flush():
            if len(run) >= 3:
                for b in run:
                    b['type'] = 'toc'
            run[:] = []

        for b in self.blocks:
            if b['type'] in ('para', 'heading') and (
                    b['text'].strip() == '目录'
                    or (b.get('style_name') or '').lower().startswith('toc')
                    or line.match(b['text'].strip())):
                run.append(b)
            else:
                flush()
        flush()

    def attach_captions(self):
        for i, b in enumerate(self.blocks):
            if b['type'] != 'caption':
                continue
            for j in (i - 1, i + 1):
                if 0 <= j < len(self.blocks) and self.blocks[j]['type'] in ('image', 'table', 'chart'):
                    self.blocks[j].setdefault('caption', b['text'])
                    b['type'] = 'caption_used'
                    break

    def normalize_guesses(self):
        """没走样式/大纲级别的候选标题，在这里决定是标题还是正文/列表。

        规则：
        - 全文已有样式标题时，只认加粗候选和「章 / 一、/（一）」这类强编号；
          半吊子编号（1. / （1）/ ①）更可能是有序列表，降回列表。
        - 全文完全没有样式标题时（.md 转出来的 docx 常见），才按出现顺序压缩层级。
        - 单独一个加粗短句不算标题，至少两个才当层级线索。
        """
        styled = any(b['type'] == 'heading' and b.get('level') for b in self.blocks)
        cands = [b for b in self.blocks if b['type'] == 'heading' and b.get('level') is None]
        if not cands:
            return
        bold_c = [b for b in cands if b['guess'] == 'bold']
        use_bold = (not styled) and len(bold_c) >= 2

        keep = []
        for b in cands:
            if b['guess'] == 'bold':
                if use_bold:
                    keep.append(b)
            elif styled and not b['guess_bold'] and b['guess_rank'] >= 3:
                continue
            else:
                keep.append(b)

        keep_ids = {id(b) for b in keep}
        ranks = sorted({b['guess_rank'] for b in keep})
        level_of = {r: i + 1 for i, r in enumerate(ranks)}

        prev_styled = 0
        for b in self.blocks:
            if b['type'] == 'heading' and b.get('level'):
                prev_styled = max(prev_styled, b['level'])
                continue
            if b['type'] == 'heading' and b.get('level') is None:
                if id(b) in keep_ids:
                    # 混排时接在最近一个样式标题下面一层
                    b['level'] = min(prev_styled + 1, 4) if styled else level_of[b['guess_rank']]
                else:
                    marker = b.get('raw_marker') or ''
                    if marker:
                        b['type'] = 'list'
                        b['ordered'] = marker != '•'
                        b['marker'] = marker
                        b['level'] = b.get('raw_ilvl', 0)
                    else:
                        b['type'] = 'para'
                for k in ('guess', 'guess_rank', 'guess_bold', 'raw_marker', 'raw_ilvl', 'confidence'):
                    b.pop(k, None)
        for b in keep:
            b.pop('confidence', None)

    def normalize_levels(self):
        heads = [b for b in self.blocks if b['type'] == 'heading']
        if not heads:
            return
        used = sorted({b['level'] for b in heads})
        if used and used[0] > 1:
            shift = used[0] - 1
            for b in heads:
                b['level'] -= shift
        # 样式层级跳跃（1 → 3）压平到 1 → 2
        mapping = {}
        highest = 0
        for lv in sorted({b['level'] for b in heads}):
            highest = highest + 1 if lv > highest else highest
            mapping[lv] = min(lv, highest)
        for b in heads:
            b['level'] = mapping[b['level']]

    def salvage_headings(self):
        """没有任何标题层级的稿子（宣传册、导出型文档）按短行补一层结构。

        只在「标题 ≤ 2 个」时启用，且只收像小标题的短行：3–16 字、不以标点收尾、
        不含冒号（那是「字段：值」）、不是规格行、不是项目符号。补出来的标题带
        salvaged 标记，分页时会提示人工过一遍。
        """
        heads = [b for b in self.blocks if b['type'] == 'heading']
        total = sum(b['chars'] for b in self.blocks)
        if total < 600:
            return
        # 一套像样的提纲，平均每 1200 字至少有一个标题
        if heads and total / len(heads) <= 1200:
            return
        level = 1
        marked = 0
        for i, b in enumerate(self.blocks):
            if b['type'] != 'para':
                continue
            t, n = b['text'], b['chars']
            if not (3 <= n <= 16):
                continue
            if t.endswith(('。', '；', '：', '！', '？', '，', '、')):
                continue
            if '：' in t or ':' in t or '≥' in t or '%' in t:
                continue
            if t.startswith(('♦', '•', '·', '▪', '●', '■', '-', '—')):
                continue
            if re.match(r'^\d+\s*[、.．]', t) or re.search(r'\d\s*(mm|kg|g|m|W|线)\b', t):
                continue
            nxt = self.blocks[i + 1] if i + 1 < len(self.blocks) else None
            if nxt is None or nxt['type'] not in ('para', 'image', 'table', 'list'):
                continue
            b['type'] = 'heading'
            b['level'] = level
            b['num'] = ''
            b['salvaged'] = True
            b['confidence'] = 0.5
            marked += 1
            if marked >= 40:
                break

    def number_blocks(self):
        for i, b in enumerate(self.blocks, 1):
            b['id'] = 'b%03d' % i

    def outline(self):
        root = []
        stack = []
        for b in self.blocks:
            if b['type'] != 'heading':
                continue
            node = {'text': b['text'], 'level': b['level'], 'block': b['id'],
                    'num': b.get('num') or '', 'children': []}
            while stack and stack[-1]['level'] >= node['level']:
                stack.pop()
            (stack[-1]['children'] if stack else root).append(node)
            stack.append(node)
        return root

    def model(self):
        heads = [b for b in self.blocks if b['type'] == 'heading']
        tables = [b for b in self.blocks if b['type'] == 'table']
        images = [b for b in self.blocks if b['type'] == 'image']
        charts = [b for b in self.blocks if b['type'] == 'chart']
        chars = sum(b['chars'] for b in self.blocks)
        return {
            'schema': 'content-model/1',
            'source': {
                'file': self.path.name,
                'title': self.pkg.core.get('title') or '',
                'author': self.pkg.core.get('author') or '',
                'created': self.pkg.core.get('created') or '',
                'subject': self.pkg.core.get('subject') or '',
                'headers': self.pkg.headers,
            },
            'stats': {
                'blocks': len(self.blocks),
                'chars': chars,
                'headings': len(heads),
                'tables': len(tables),
                'images': len(images),
                'charts': len(charts),
                'footnotes': sum(len(b.get('footnotes') or []) for b in self.blocks),
                'comments': sum(len(b.get('comments') or []) for b in self.blocks),
                'salvaged_headings': sum(1 for b in self.blocks if b.get('salvaged')),
                'reading_min': int(round(chars / 400.0 + 0.499)) or 1,
            },
            'outline': self.outline(),
            'blocks': self.blocks,
        }


def to_markdown(model):
    lines = []
    src = model['source']
    lines.append('<!-- generated by doc_ingest.py; do not edit -->')
    lines.append('')
    lines.append('# %s' % (src.get('title') or src['file']))
    if src.get('author') or src.get('created'):
        lines.append('_%s %s_' % (src.get('author', ''), (src.get('created') or '')[:10]))
    lines.append('')
    for b in model['blocks']:
        t = b['type']
        text = b['text']
        if t == 'title':
            if text != (src.get('title') or ''):
                lines.append(text)
        elif t == 'heading':
            lines.append('%s %s%s' % ('#' * min(b['level'] + 1, 6),
                                      (b.get('num') + ' ') if b.get('num') else '', text))
        elif t == 'list':
            lines.append('%s %s' % (b.get('marker') or '-', text))
        elif t == 'table':
            rows = b['rows']
            lines.append('| ' + ' | '.join(rows[0]) + ' |')
            lines.append('|' + '---|' * len(rows[0]))
            for r in rows[1:]:
                lines.append('| ' + ' | '.join(r) + ' |')
            if b.get('caption'):
                lines.append('_%s_' % b['caption'])
        elif t == 'image':
            cap = (' — ' + b['caption']) if b.get('caption') else ''
            lines.append('![%s](%s)%s' % (b.get('alt') or 'image', b['path'], cap))
        elif t == 'chart':
            lines.append('[图表] %s' % (b.get('caption') or ''))
        elif t in ('caption', 'caption_used'):
            continue
        else:
            lines.append(text)
        if b.get('footnotes'):
            lines.append('> 脚注：' + '；'.join(b['footnotes']))
        if b.get('comments'):
            lines.append('> 批注：' + '；'.join(c['text'] for c in b['comments']))
        lines.append('')
    return '\n'.join(lines).rstrip() + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description='docx -> content.json + content.md')
    ap.add_argument('docx')
    ap.add_argument('--out', required=True, help='输出目录（放 content.json / content.md / media/）')
    ap.add_argument('--no-media', action='store_true', help='不导出图片，只记录路径与尺寸')
    args = ap.parse_args(argv)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    reader = Reader(args.docx, media_dir=None if args.no_media else out / 'media')
    model = reader.read()
    (out / 'content.json').write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding='utf-8')
    (out / 'content.md').write_text(to_markdown(model), encoding='utf-8')
    st = model['stats']
    print('saved %s' % (out / 'content.json'))
    print('  %d blocks · %d chars · %d headings · %d tables · %d images · %d footnotes · %d comments'
          % (st['blocks'], st['chars'], st['headings'], st['tables'], st['images'],
             st['footnotes'], st['comments']))
    if not st['headings']:
        print('  ! 没有识别到任何标题层级，分页会退化成按字数切块（plan_deck 会提示）', file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
