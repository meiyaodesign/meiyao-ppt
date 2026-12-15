#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Re-file every reference and material into the four-layer model.

Layers
  1 content relation   what the page argues (frame/evidence/process/...)
  2 layout skeleton    which registry pattern it demonstrates
  3 visual element     icon / 3D / diagram / decoration / image treatment
  4 style skin         palette / tone / material preset

Files stay where they are; this writes catalogs that point at them, so one
reference can serve several layers without being duplicated or moved.

Usage
    python3 organize_library.py --out assets/reference-library/_catalog
    python3 organize_library.py --out ~/Documents/PPT素材/_index/four-layer \\
        --user-library ~/Documents/PPT素材 --include-builtin
"""
import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
from platform_compat import find_assets_dir

SKILL = HERE.parent
ASSETS = find_assets_dir(SKILL)
REF_ROOT = ASSETS / 'reference-library'
ELEMENTS = ASSETS / 'elements' / 'index.json'
KITS = ASSETS / 'elements' / 'kits.json'
REGISTRY = ASSETS / 'layouts' / 'registry.json'
STYLES = ASSETS / 'styles'

LAYOUT_PATTERNS = {
    'cover': ['cover-hero'],
    'agenda': ['navigation-agenda'],
    'section': ['navigation-section'],
    'closing': ['closing-cta'],
    'bullets': ['cards-grid', 'feature-split'],
    'cards': ['cards-grid'],
    'steps': ['process-horizontal', 'process-vertical'],
    'compare': ['comparison-split'],
    'table': ['comparison-table'],
    'table-2up': ['comparison-table'],
    'chart': ['data-chart', 'data-screenshot'],
    'image-text': ['feature-split', 'evidence-annotated'],
    'image-full': ['feature-full', 'data-screenshot'],
    'images': ['evidence-grid'],
    'timeline': ['timeline-horizontal'],
    'roadmap': ['timeline-horizontal'],
    'matrix': ['comparison-split', 'hierarchy-hub'],
    'funnel': ['data-funnel'],
    'architecture': ['hierarchy-layered', 'hierarchy-hub', 'process-horizontal'],
    'quote': ['statement-big-number'],
    'any': ['feature-split'],
}

LEGACY_PATTERNS = {
    'arch-hub-spoke': 'hierarchy-hub',
    'arch-capability-atlas': 'comparison-split',
    'arch-swimlane': 'process-horizontal',
    'arch-funnel-dashboard': 'data-funnel',
    'arch-2-5d-stack': 'hierarchy-layered',
    'arch-agent-platform': 'hierarchy-layered',
    'arch-network-graph': 'hierarchy-hub',
    'arch-timeline': 'timeline-horizontal',
    'arch-pyramid': 'hierarchy-layered',
    'pyramid-levels': 'hierarchy-layered',
    'arch-matrix': 'comparison-split',
    'section-giant-outline-number': 'navigation-section',
    'photo-window-grid': 'evidence-grid',
    'academic-ab-compare': 'comparison-split',
    'cover-3d-object': 'cover-hero',
    'kpi-ring-row': 'data-kpi',
    'swot-diamond': 'comparison-split',
    'pitch-tile-grid': 'cards-grid',
    'arch-org-tree': 'hierarchy-layered',
}

REL_BY_LAYOUT = {
    'cover': 'frame', 'closing': 'frame', 'agenda': 'frame', 'section': 'frame',
    'architecture': 'hierarchy', 'matrix': 'hierarchy',
    'steps': 'process', 'funnel': 'process',
    'compare': 'comparison',
    'table': 'data', 'table-2up': 'data', 'chart': 'data',
    'timeline': 'time', 'roadmap': 'time',
    'cards': 'cards',
    'image-text': 'evidence', 'image-full': 'evidence', 'images': 'evidence',
    'bullets': 'support', 'quote': 'support', 'any': 'support',
}

CATEGORY_LAYOUTS = {
    '架构图': ['architecture'],
    '版式参考': ['any'],
    '模板总览': ['any'],
    '封面参考': ['cover'],
}

LIB_SKIN = {
    'green-energy': 'l5',
    'company-profile': 'l4',
    'blue-tech': 'l6',
}

UI_WORDS = ('界面', '截图', '驾驶舱', '后台', 'dashboard', 'ui', 'app', '页面')
ELEMENT_WORDS = {
    'funnel': ('漏斗', 'funnel'),
    'layered-platform': ('分层', '层级', 'layer', '平台架构', '技术架构'),
    'hub-spoke': ('中心辐射', '环形', 'hub', 'spoke', '生态环', '组织架构'),
    'timeline': ('时间线', '历程', 'timeline', 'roadmap', '里程碑'),
    'quadrant': ('象限', 'quadrant', '四宫格', '矩阵'),
    'pyramid': ('金字塔', 'pyramid'),
    'network': ('网络', 'network', '图谱', '关系图'),
}


def read_json(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding='utf-8'))
    except Exception:  # noqa: BLE001
        return default


def norm_tone(tone):
    return {'深底': 'dark', '浅底': 'light', '中性': 'neutral',
            'dark': 'dark', 'light': 'light'}.get(tone, tone or '')


def sidecar(path):
    md = Path(path).with_suffix('.md')
    if not md.exists():
        return {}
    text = md.read_text(encoding='utf-8')
    out = {'_text': text}
    for key, field in (('页型', 'page_type'), ('关系', 'relations'),
                       ('图案', 'patterns'), ('皮肤', 'skin'),
                       ('页数', 'pages'), ('元素', 'elements'),
                       ('借', 'borrow'), ('避免', 'avoid')):
        m = re.search(r'^%s[：:]\s*(.+)$' % key, text, re.M)
        if m:
            out[field] = m.group(1).strip()
    return out


def infer_patterns(layouts, text, legacy=''):
    ps = []
    if legacy in LEGACY_PATTERNS:
        ps.append(LEGACY_PATTERNS[legacy])
    for layout in layouts:
        ps += LAYOUT_PATTERNS.get(layout, [])
    t = text.lower()
    if any(k in t for k in ('漏斗', 'funnel')):
        ps.insert(0, 'data-funnel')
    if any(k in t for k in ('中心辐射', '环形', '生态环', 'hub', 'spoke')):
        ps.insert(0, 'hierarchy-hub')
    if any(k in t for k in ('象限', '四象限', 'quadrant', '四宫格')):
        ps.insert(0, 'comparison-split')
    if any(k in t for k in ('时间线', '发展历程', '历程', 'roadmap', 'milestone')):
        ps.insert(0, 'timeline-horizontal')
    if any(k in t for k in ('分层', '层级', 'layer', '平台架构', '技术架构')):
        ps.insert(0, 'hierarchy-layered')
    if any(k in t for k in ('流程', '步骤', 'swimlane', 'process')):
        ps.insert(0, 'process-horizontal')
    seen, out = set(), []
    for p in ps:
        if p and p not in seen:
            seen.add(p)
            out.append(p)
    return out[:5]


def infer_relation(layouts, explicit, text):
    for layout in layouts:
        rel = REL_BY_LAYOUT.get(layout)
        if rel and rel not in ('support', 'evidence'):
            return rel
    if any(k in text.lower() for k in UI_WORDS) and any(
            x in layouts for x in ('image-text', 'image-full', 'images')):
        return 'evidence'
    for rel in explicit or []:
        if rel not in ('composition', 'support'):
            return rel
    for layout in layouts:
        if layout in ('image-text', 'image-full', 'images'):
            return 'evidence'
    return 'support'


def color_family(colors):
    for c in colors or []:
        h = str(c.get('hex') or '').lstrip('#')
        if len(h) != 6:
            continue
        try:
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        except ValueError:
            continue
        mx, mn = max(r, g, b), min(r, g, b)
        if mx > 235 and mn > 225:
            continue
        if mx - mn < 18 or mx < 40:
            continue
        if mx == r and g >= b:
            hue = 60 * (g - b) / float(mx - mn)
        elif mx == g:
            hue = 60 * (2 + (b - r) / float(mx - mn))
        elif mx == b:
            hue = 60 * (4 + (r - g) / float(mx - mn))
        else:
            hue = 0
        if hue < 20 or hue >= 340:
            return 'red'
        if hue < 45:
            return 'orange'
        if hue < 165:
            return 'green'
        if hue < 200:
            return 'cyan'
        if hue < 265:
            return 'blue'
        if hue < 320:
            return 'purple'
        return 'pink'
    return ''


def infer_skin(text, tone, library='', colors=None):
    t = text.lower()
    fam = color_family(colors)
    if fam == 'red':
        return 'd4' if tone == 'dark' else 'l4'
    if fam == 'green':
        return 'd1' if tone == 'dark' else 'l5'
    if fam == 'cyan':
        return 'd1' if tone == 'dark' else 'l1'
    if fam == 'blue':
        if tone == 'dark':
            return 'd3' if re.search(r'深空|deep space|navy|深蓝', t) else 'd1'
        return 'l6' if re.search(r'深蓝|navy|企业介绍|公司介绍', t) else 'l1'
    if fam in ('purple', 'pink'):
        return 'd1' if tone == 'dark' else 'l1'
    if re.search(r'd4|红黑|red.?black', t) and (tone == 'dark' or 'dark' in t):
        return 'd4'
    if re.search(r'红白|红黑|red|company profile|企业画册', t) and tone != 'dark':
        return 'l4'
    if re.search(r'green|绿|clean energy|sustainab|forest|风电|光伏|储能', t):
        return 'l5' if tone != 'dark' else 'd1'
    if re.search(r'paper|纸感|editorial|极简|minimal|画册', t):
        return 'l2'
    if re.search(r'数据|data|dashboard|报表|图表|report', t) and tone != 'dark':
        return 'l3'
    if re.search(r'深空|deep space|navy', t) and tone == 'dark':
        return 'd3'
    if re.search(r'石墨|graphite|钢灰|steel', t):
        return 'd2'
    if tone == 'dark':
        return 'd1'
    if re.search(r'blue|蓝|tech|科技|数字', t):
        return 'l6' if re.search(r'深蓝|navy|企业介绍|公司介绍', t) else 'l1'
    return library and LIB_SKIN.get(library) or ('l1' if tone != 'dark' else 'd1')


def infer_element(layouts, text, category=''):
    t = text.lower()
    if category in ('3D主视觉', '模板插图'):
        kind = 'illustration-3d' if category == '3D主视觉' else 'image-treatment'
        if '电网' in t or '电塔' in t or '无人机' in t or '机巢' in t:
            fam = 'power-inspection'
        elif '地球' in t or 'earth' in t:
            fam = 'earth'
        elif 'ai' in t or '光球' in t or '智' in t:
            fam = 'ai-orb'
        elif '芯片' in t or 'chip' in t:
            fam = 'chip'
        elif '手机' in t or '设备' in t or 'device' in t:
            fam = 'device'
        elif '立方' in t or 'cube' in t:
            fam = 'cube-stack'
        else:
            fam = 'hero-render' if kind == 'illustration-3d' else 'photo-illustration'
        return {'kind': kind, 'family': fam, 'source': 'candidate'}
    if category == '架构图' or 'architecture' in layouts or 'diagram' in t:
        fam = 'diagram'
        for key, words in ELEMENT_WORDS.items():
            if any(w in t for w in words):
                fam = key
                break
        return {'kind': 'diagram', 'family': fam, 'source': 'candidate'}
    if '3d' in t or '3D' in text:
        return {'kind': 'illustration-3d', 'family': 'hero-render', 'source': 'candidate'}
    return None


def parse_pages(note, name, side):
    if side.get('pages'):
        m = re.search(r'\d+', side['pages'])
        if m:
            return int(m.group(0))
    m = re.search(r'(\d+)\s*页', note or '')
    if m:
        return int(m.group(1))
    m = re.search(r'-(\d+)p(?:\b|-)', name or '', re.I)
    return int(m.group(1)) if m else None


def legacy_of(note):
    m = re.search(r'图案：([a-z0-9\-]+)', note or '')
    return m.group(1) if m else ''


def builtin_items():
    items = []
    consolidated = REF_ROOT / '_refs/references.json'
    indexes = [consolidated] if consolidated.is_file() else sorted(REF_ROOT.glob('*/_refs/references.json'))
    for idx in indexes:
        data = read_json(idx, {}) or {}
        for a in data.get('assets') or []:
            lib = Path(a['relative']).parts[0] if idx == consolidated else idx.parent.parent.name
            path = SKILL / a['path'] if not Path(a['path']).is_absolute() else Path(a['path'])
            note = a.get('note') or ''
            text = ' '.join([a.get('name') or '', a.get('relative') or '',
                             note, ' '.join(a.get('keywords') or [])])
            layouts = a.get('layout') or []
            patterns = infer_patterns(layouts, text, legacy_of(note))
            try:
                portable = str(path.relative_to(SKILL))
            except ValueError:
                portable = a.get('path') or str(path)
            rel = str(Path(*Path(a['relative']).parts[1:])) if idx == consolidated else a['relative']
            item = {
                'id': '%s/%s' % (lib, rel),
                'source': 'builtin',
                'library': lib,
                'path': portable,
                'abs_path': str(path),
                'rel': rel,
                'name': a.get('name') or Path(a.get('relative') or '').stem,
                'kind': a.get('kind') or 'image',
                'width': a.get('width'), 'height': a.get('height'),
                'aspect': a.get('aspect'),
                'tone': norm_tone(a.get('tone')),
                'keywords': a.get('keywords') or [],
                'note': note,
                'layouts': layouts,
                'relations': a.get('relation') or [],
                'pages': parse_pages(note, a.get('name') or '', {}),
                'legacy_pattern': legacy_of(note),
            }
            item['relation'] = infer_relation(layouts, item['relations'], text)
            item['patterns'] = patterns
            item['element'] = infer_element(layouts, text)
            item['skin'] = infer_skin(text, item['tone'], lib)
            item['layers'] = ['layout'] + (['elements'] if item['element'] else []) + ['skin']
            items.append(item)
    return items


def user_items(root):
    root = Path(root)
    idx = read_json(root / '_index' / 'index.json', []) or []
    items = []
    for a in idx:
        path = Path(a['file'])
        try:
            rel = str(path.relative_to(root))
        except ValueError:
            rel = a.get('rel') or path.name
        name = path.stem
        side = sidecar(path)
        category = a.get('category') or ''
        layouts = list(CATEGORY_LAYOUTS.get(category, []))
        text = ' '.join([name, rel, ' '.join(a.get('tags') or []),
                         side.get('_text') or ''])
        if side.get('patterns'):
            patterns = [p.strip() for p in re.split(r'[,，/ ]+', side['patterns']) if p.strip()]
        else:
            if category == '版式参考':
                if any(w in name for w in ('封面', '封面技巧')):
                    layouts = ['cover']
                elif any(w in name for w in ('对比', 'VS', 'vs')):
                    layouts = ['compare']
                elif any(w in name for w in ('数据', '表', '仪表')):
                    layouts = ['chart']
                elif any(w in name for w in ('卡', '宫格', '段', '辐射')):
                    layouts = ['architecture', 'cards']
            patterns = infer_patterns(layouts, text)
        explicit = []
        if side.get('relations'):
            explicit = [r.strip() for r in re.split(r'[,，/ ]+', side['relations']) if r.strip()]
        relation = infer_relation(layouts, explicit, text)
        if side.get('relations') and explicit:
            relation = explicit[0]
        element = infer_element(layouts, text, category)
        if side.get('elements'):
            first = side['elements'].split(',')[0].strip()
            if '/' in first:
                kind, fam = first.split('/', 1)
            else:
                kind, fam = first, ''
            kind = {'photo': 'image-treatment', '3d': 'illustration-3d'}.get(kind, kind)
            element = {'kind': kind, 'family': fam.strip(),
                       'source': 'candidate'}
        skin = side.get('skin') or infer_skin(
            text, norm_tone(a.get('tone')), 'user', a.get('colors'))
        item = {
            'id': 'user/%s' % rel,
            'source': 'user',
            'library': 'user',
            'path': rel,
            'abs_path': str(path),
            'rel': rel,
            'name': name,
            'kind': 'image',
            'width': a.get('w'), 'height': a.get('h'),
            'aspect': a.get('aspect'),
            'tone': norm_tone(a.get('tone')),
            'keywords': a.get('tags') or [],
            'note': side.get('page_type') or '',
            'borrow': side.get('borrow') or '',
            'avoid': side.get('avoid') or '',
            'layouts': layouts,
            'relations': explicit,
            'pages': parse_pages('', name, side),
            'legacy_pattern': '',
            'colors': a.get('colors') or [],
        }
        item['relation'] = relation
        item['patterns'] = patterns
        item['element'] = element
        item['skin'] = skin
        item['layers'] = (['layout'] if category not in ('3D主视觉', '模板插图') else [])
        if element:
            item['layers'].append('elements')
        if skin:
            item['layers'].append('skin')
        items.append(item)
    return items


def element_items():
    data = read_json(ELEMENTS, {}) or {}
    out = []
    for e in data.get('elements') or []:
        if e.get('status') != 'approved':
            continue
        out.append({
            'id': e.get('id'),
            'kind': e.get('kind'),
            'family': e.get('family'),
            'style': e.get('style'),
            'palette': e.get('palette'),
            'status': e.get('status') or 'pilot',
            'path': e.get('path'),
            'usage': e.get('usage'),
            'avoid': e.get('avoid'),
            'source': e.get('source'),
        })
    return out


def exemplar_score(item):
    lib_score = {'paid-2026-10': 6, 'green-energy': 5, 'company-profile': 5,
                 'blue-tech': 4, 'user': 5}.get(item['library'], 2)
    area = (item.get('width') or 0) * (item.get('height') or 0)
    area_score = min(3.0, area / 2000000.0)
    pages = item.get('pages') or 0
    page_score = 1.0 if 0 < pages <= 3 else (-min(3.0, pages / 5.0) if pages > 6 else 0)
    aspect = item.get('aspect') or (
        (item.get('width') or 0) / float(item.get('height') or 1))
    shape_score = -2.0 if aspect and (aspect < 0.45 or aspect > 3.2) else 0
    return lib_score + area_score + page_score + shape_score


def build(refs, elements):
    patterns = read_json(REGISTRY, {}).get('patterns') or []
    by_pattern = defaultdict(list)
    seen_reviews = set()
    for item in refs:
        rid = item.get('review_id')
        if any(d in seen_reviews for d in item.get('duplicates', [])):
            continue
        if rid:
            seen_reviews.add(rid)
        for i, pid in enumerate(item.get('patterns') or []):
            by_pattern[pid].append((5 - i + exemplar_score(item), item))
    exemplars = {}
    for pat in patterns:
        ranked = sorted(by_pattern.get(pat['id'], []), key=lambda x: -x[0])
        exemplars[pat['id']] = [x[1] for x in ranked[:5]]
    return patterns, exemplars


def md_link(item, base):
    raw = item.get('abs_path') or item['path']
    try:
        rel = Path(raw).resolve().relative_to(Path(base).resolve())
    except Exception:  # noqa: BLE001
        rel = raw
    return '[%s](%s)' % (item['name'], rel)


def write_content(rows, out):
    groups = defaultdict(list)
    for r in rows:
        groups[r['relation']].append(r)
    lines = ['# 第一层 · 内容关系', '',
             '按“这页要证明什么关系”归档，而不是按颜色或行业。每张参考可同时服务多个关系，'
             '这里记录主关系和它最能说明的 pattern。', '',
             '| 关系 | 数量 | 主要 pattern | 代表参考 |', '| --- | --- | --- | --- |']
    for rel, items in sorted(groups.items(), key=lambda x: -len(x[1])):
        pats = Counter(p for r in items for p in r.get('patterns', [])[:2]).most_common(3)
        ex = '；'.join(md_link(r, out) for r in items[:3])
        lines.append('| %s | %d | %s | %s |' % (
            rel, len(items), ' / '.join('%s×%d' % (p, n) for p, n in pats), ex))
    lines += ['', '## 关系判定规则', '',
              '- **frame**：封面、目录、章节、收尾，先定叙事位置。',
              '- **evidence**：真实界面截图、现场照片、前后对比，负责“拿证据说话”。',
              '- **process**：流程、步骤、接力、闭环，负责“怎么发生”。',
              '- **comparison**：对比、矩阵、前后、优劣，负责“差异在哪”。',
              '- **hierarchy**：架构、分层、平台、组织，负责“由什么组成”。',
              '- **time**：历程、路线图、里程碑，负责“何时发生”。',
              '- **data**：指标、趋势、报表、漏斗，负责“量是多少”。',
              '- **cards**：并列能力/模块，负责“有哪些”。',
              '- **support**：不承担主论证的辅助页。', '']
    (out / '01-content-relations.md').write_text('\n'.join(lines), encoding='utf-8')


def write_layouts(patterns, exemplars, out):
    fams = read_json(REGISTRY, {}).get('families') or {}
    if isinstance(fams, dict):
        fam_names = {k: (v.get('name') if isinstance(v, dict) else v) or k
                     for k, v in fams.items()}
    else:
        fam_names = {f['id']: f.get('name') or f['id'] for f in fams}
    lines = ['# 第二层 · 版式骨架', '',
             '按 12 个 family / 24 个 pattern 归档。每个 pattern 下面列 3 个真实参考；'
             '文件不搬家，路径直接指回原图或原 deck。', '',
             '| family | pattern | 中文 | 参考数 |', '| --- | --- | --- | --- |']
    for pat in patterns:
        ex = exemplars.get(pat['id']) or []
        lines.append('| %s | %s | %s | %d |' % (
            fam_names.get(pat['family'], pat['family']), pat['id'],
            pat.get('name') or '', len(ex)))
    lines += ['', '## 逐 pattern 参考', '']
    for pat in patterns:
        ex = exemplars.get(pat['id']) or []
        lines.append('### %s · %s' % (pat['id'], pat.get('name') or ''))
        lines.append('')
        lines.append('- family：`%s` · 关系：%s · 证据：%s' % (
            pat['family'], ' / '.join(pat.get('relations') or []),
            ' / '.join(pat.get('evidence') or [])))
        lines.append('- 借：%s' % (pat.get('borrow') or ''))
        if ex:
            for item in ex[:3]:
                lines.append('- 参考：[%s](%s) · %s · %s' % (
                    item['id'], item.get('abs_path') or item['path'],
                    item['library'], item.get('tone') or ''))
        else:
            lines.append('- 参考：暂无，需要补图或补 deck。')
        lines.append('')
    (out / '02-layout-skeletons.md').write_text('\n'.join(lines), encoding='utf-8')
    payload = {pid: [{'id': x['id'], 'path': x['path'],
                      'abs_path': x.get('abs_path'), 'library': x['library'],
                      'tone': x.get('tone'), 'patterns': x.get('patterns')}
                     for x in xs] for pid, xs in exemplars.items()}
    (out / 'pattern-exemplars.json').write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')


def write_elements(refs, elements, out):
    extracted = [e for e in elements if e.get('status') != 'candidate']
    candidates = [r for r in refs if (r.get('element') or {}).get('availability') == 'candidate']
    kinds = Counter(e['kind'] for e in extracted)
    fams = Counter('%s/%s' % (e['kind'], e['family']) for e in extracted)
    lines = ['# 第三层 · 视觉元素', '',
             '仅 **approved** 且主体独立的元素可直接绑定；'
             'reference-only 只借结构；rejected/deprecated 不进入本表。', '',
             '## 已抽取元素', '',
             '| 元素 | kind | family | style | palette | 状态 |', '| --- | --- | --- | --- | --- | --- |']
    for e in extracted:
        lines.append('| %s | %s | %s | %s | %s | %s |' % (
            e['id'], e['kind'], e['family'], e.get('style'), e.get('palette'),
            e.get('status')))
    lines += ['', '已抽取覆盖：%s' % ('，'.join('%s %d' % (k, v) for k, v in kinds.items()) or '无'), '',
              '## 待提取候选（不含整页参考板）', '',
              '| 类型 | family | 来源 | 参考 |', '| --- | --- | --- | --- |']
    seen = set()
    for r in sorted(candidates, key=lambda x: -exemplar_score(x)):
        e = r['element']
        key = (e['kind'], e['family'])
        if key in seen:
            continue
        seen.add(key)
        lines.append('| %s | %s | %s | [%s](%s) |' % (
            e['kind'], e['family'], r['library'], r['id'],
            r.get('abs_path') or r['path']))
    lines += ['', '## Kit 绑定', '']
    kits = read_json(KITS, {}).get('kits') or {}
    for kid, k in kits.items():
        lines.append('- **%s** %s：icon %s · 3D %s · diagram %s · decoration %s · allow_3d=%s' % (
            kid, k.get('name'), k.get('icon'), k.get('3d'), k.get('diagram'),
            k.get('decoration'), k.get('allow_3d')))
    lines += ['', '## 规则', '',
              '- 一套 deck 只用一个 kit；图标、3D、图示同族。',
              '- 一页最多一个 3D 主视觉；证据页优先真实截图。',
              '- 参考里的元素先进 candidate，确认可用后再 `extract_elements.py` 抽取并转 approved。', '']
    (out / '03-visual-elements.md').write_text('\n'.join(lines), encoding='utf-8')


def write_skins(refs, out):
    presets = {}
    for css in sorted(STYLES.glob('*.css')):
        text = css.read_text(encoding='utf-8')
        name = re.search(r'/\*\s*([^\n—]+)', text)
        accent = re.search(r'--accent:\s*([^;]+)', text)
        presets[css.stem] = {
            'name': (name.group(1).strip() if name else css.stem),
            'tone': 'dark' if css.stem.startswith('d') else 'light',
            'accent': (accent.group(1).strip() if accent else ''),
        }
    groups = defaultdict(list)
    for r in refs:
        if r.get('skin'):
            groups[r['skin']].append(r)
    lines = ['# 第四层 · 风格皮肤', '',
             '皮肤只记录色/字/材质，不参与版式选择。每条参考只归一个最接近的 preset；'
             '没有完全匹配时就近归类，并在写 `style.md` 时决定是否派生新 preset。', '',
             '| preset | 名称 | 明暗 | 强调色 | 参考数 | 代表参考 |', '| --- | --- | --- | --- | --- | --- |']
    for pid, info in presets.items():
        ex = groups.get(pid) or []
        lines.append('| %s | %s | %s | %s | %d | %s |' % (
            pid, info['name'], info['tone'], info['accent'], len(ex),
            '；'.join('[%s](%s)' % (r['name'], r.get('abs_path') or r['path'])
                      for r in ex[:2]) or '—'))
    lines += ['', '## 未归类', '',
              '| 参考 | 推断色调 | 关键词 |', '| --- | --- | --- |']
    extra = [r for r in refs if r.get('skin') not in presets]
    for r in extra[:40]:
        lines.append('| [%s](%s) | %s | %s |' % (
            r['name'], r.get('abs_path') or r['path'], r.get('tone') or '',
            '、'.join(r.get('keywords') or [])[:40]))
    if not extra:
        lines.append('| — | — | — |')
    lines += ['', '## 规则', '',
              '- 版式定稿后才套皮肤；换色不改变 pattern。',
              '- 一个 deck 只用一个 preset；深色/浅色不混用。',
              '- 参考里的品牌色只作为 token 参考，不直接搬 logo / 水印。', '']
    (out / '04-style-skins.md').write_text('\n'.join(lines), encoding='utf-8')


def write_summary(refs, elements, patterns, exemplars, out):
    libs = Counter(r['library'] for r in refs)
    rels = Counter(r['relation'] for r in refs)
    skins = Counter(r.get('skin') for r in refs)
    covered = [p['id'] for p in patterns if exemplars.get(p['id'])]
    gaps = [p['id'] for p in patterns if not exemplars.get(p['id'])]
    lines = ['# 素材四层编目', '',
             '生成日期：%s · 参考 %d 份 · 已抽取元素 %d 个 · pattern 覆盖 %d/%d' % (
                 date.today().isoformat(), len(refs), len(elements),
                 len(covered), len(patterns)), '',
             '## 各库数量', '']
    for k, v in libs.most_common():
        lines.append('- %s：%d' % (k, v))
    lines += ['', '## 四层入口', '',
              '- [第一层 · 内容关系](01-content-relations.md)：%s' % '，'.join(
                  '%s %d' % (k, v) for k, v in rels.most_common()),
              '- [第二层 · 版式骨架](02-layout-skeletons.md)：12 family / %d pattern，'
              '`pattern-exemplars.json` 可直接被下游读取。' % len(patterns),
              '- [第三层 · 视觉元素](03-visual-elements.md)：%d 个已抽取，另有候选。' % len(elements),
              '- [第四层 · 风格皮肤](04-style-skins.md)：%s' % '，'.join(
                  '%s×%d' % (k, v) for k, v in skins.most_common()), '',
              '## 使用顺序', '',
              '```bash', 'python3 scripts/compose.py plan/plan.json --out composition --skin l4',
              'python3 scripts/visual_kit.py composition/plan.composed.json --out composition --kit tech-clean',
              'python3 scripts/render_plan.py composition/plan.kitted.json --out slides --style l4',
              '```', '',
              '## 缺口', '']
    if gaps:
        lines += ['- pattern 无参考：%s' % '、'.join(gaps)]
    weak = [(k, v) for k, v in rels.items() if v < 3]
    if weak:
        lines += ['- 关系样本偏少：%s' % '、'.join('%s %d' % (k, v) for k, v in weak)]
    lines += ['- 装饰类元素仍靠 CSS 生成，元素库未抽 decoration。',
              '- 候选元素需要人工看 contact sheet 后再 `extract_elements.py`。', '']
    (out / 'four-layer.md').write_text('\n'.join(lines), encoding='utf-8')


def main(argv=None):
    ap = argparse.ArgumentParser(description='organize references into four layers')
    ap.add_argument('--out', required=True)
    ap.add_argument('--user-library', default='')
    ap.add_argument('--include-builtin', action='store_true')
    args = ap.parse_args(argv)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    refs = []
    if args.include_builtin or not args.user_library:
        refs += builtin_items()
    if args.user_library:
        refs += user_items(args.user_library)
    elements = element_items()
    patterns, exemplars = build(refs, elements)

    write_content(refs, out)
    write_layouts(patterns, exemplars, out)
    write_elements(refs, elements, out)
    write_skins(refs, out)
    write_summary(refs, elements, patterns, exemplars, out)
    catalog = {'generated': date.today().isoformat(),
               'roots': {'builtin': str(REF_ROOT),
                         'user': str(Path(args.user_library).resolve()) if args.user_library else ''},
               'counts': {'references': len(refs), 'elements': len(elements),
                          'patterns': len(patterns),
                          'patterns_with_examples': sum(1 for p in patterns if exemplars.get(p['id']))},
               'references': refs, 'elements': elements,
               'pattern_exemplars': {k: [x['id'] for x in v] for k, v in exemplars.items()}}
    (out / 'catalog.json').write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2), encoding='utf-8')
    print('references %d · elements %d · patterns %d/%d · out %s' % (
        len(refs), len(elements),
        catalog['counts']['patterns_with_examples'], len(patterns), out))
    gaps = [p['id'] for p in patterns if not exemplars.get(p['id'])]
    if gaps:
        print('no example: %s' % ', '.join(gaps))


_unreviewed_builtin_items = builtin_items
_unreviewed_user_items = user_items
def builtin_items():
    from review_metadata import enrich_catalog
    return enrich_catalog(_unreviewed_builtin_items())
def user_items(root):
    from review_metadata import enrich_catalog
    return enrich_catalog(_unreviewed_user_items(root))

if __name__ == '__main__':
    raise SystemExit(main())
