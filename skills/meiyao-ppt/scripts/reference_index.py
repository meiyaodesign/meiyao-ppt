# -*- coding: utf-8 -*-
"""Index layout references (images / pptx / pdf) by page type and relation.

This is not an image-content matcher. It answers: "for a table page, which
reference images or decks in my library actually show a table?" It uses the
filename, an optional sidecar (.md / .txt), and the first slides/pages of a
deck. Open the real file before designing; the index is a shortlist.

Usage:
    python3 reference_index.py "$HOME/Documents/PPT素材" --out _refs
    python3 reference_index.py _refs/references.json --query --layout table
    python3 reference_index.py "$HOME/Documents/PPT素材" --query --relation time
"""
import argparse
import json
import os
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

LAYOUT_KEYWORDS = {
    'cover': ['封面', 'cover', 'title slide', '首页', '公司介绍', '企业介绍',
              'company profile', 'company introduction', '企业画册',
              '绿色能源', '清洁能源', '新能源', '数字科技', '科技企业'],
    'agenda': ['目录', '议程', 'agenda', 'contents'],
    'section': ['章节', '篇章', 'section', 'chapter', 'divider', 'part 0'],
    'bullets': ['要点', '清单', '结论', 'bullet', 'list', 'ledger',
                'overview', 'highlights', '概览'],
    'cards': ['卡片', '模块', '网格', 'card', 'grid', 'feature', '六项', '四项',
              'pillars', 'modules', 'capabilities', 'benefits', 'benefit',
              'atlas', 'montage',
              '组织架构', '业务板块', '价值观', '团队介绍', '产品地图',
              '可持续', 'ESG', '产品矩阵', '全球布局', '业务布局'],
    'steps': ['步骤', '流程', '路径', 'step', 'process', 'workflow',
              'pipeline', 'swimlane', 'phases', 'phase',
              '六步', '阶段', '员工赋能', '培训', '企业历程', '迭代', '升级'],
    'compare': ['对比', '差异', '左右', 'compare', 'versus', 'vs', 'before after'],
    'table': ['表格', '指标', '数据表', 'table', 'metric', 'kpi'],
    'chart': ['图表', '趋势', '增长', 'chart', 'trend', 'graph', 'data',
              'dashboard', 'metrics', 'kpi', 'data-viz', 'visualization',
              '柱状图', '折线图', '饼图', '数据可视化', '财务分析', '营收', '估值'],
    'image-text': ['图文', '左文右图', '产品', '场景', 'image text', 'image-text', 'feature',
                   'medical', '医疗',
                   '公司简介', '关于我们', '业务介绍'],
    'image-full': ['满图', '全屏图', '照片', 'full bleed', 'photo', 'background',
                   '主视觉', '建筑', '世界地图', '全球网络', '风场', '风电', '光伏',
                   '芯片', '地球', '科技球'],
    'images': ['多图', '图墙', '案例', 'gallery', 'images', 'wall',
               '团队', '荣誉', '证书', '奖杯', '合作伙伴', '合作客户', 'logo 环'],
    'quote': ['引语', '观点', 'quote', 'testimonial'],
    'closing': ['结尾', '谢谢', '联系', 'closing', 'thanks', 'contact',
                'thank you'],
    'timeline': ['时间轴', '里程碑', '时间线', 'timeline', 'milestone'],
    'roadmap': ['路线图', '规划', '阶段', 'roadmap', 'phase'],
    'architecture': ['架构', '分层', '平台', 'architecture', 'platform', 'layer',
                     'network', 'graph', 'topology', 'stack', 'ecosystem', 'hub',
                     'spoke', 'capability',
                     '组织架构', 'org chart', 'organization', '大数据', '区块链', '云计算',
                     '数字信任', '分层', '平台'],
    'matrix': ['矩阵', '象限', 'matrix', 'quadrant', '用户分层', 'swot'],
    'funnel': ['漏斗', '转化', 'funnel', 'conversion'],
}

RELATION_OF = {
    'cover': ['frame'], 'agenda': ['frame'], 'section': ['frame'],
    'closing': ['frame'], 'bullets': ['support', 'composition'],
    'cards': ['hierarchy', 'support'], 'steps': ['process'],
    'compare': ['comparison'], 'table': ['comparison', 'composition', 'time'],
    'chart': ['composition', 'time', 'comparison'],
    'image-text': ['support', 'composition'],
    'image-full': ['support', 'frame'], 'images': ['support', 'composition'],
    'quote': ['support'], 'timeline': ['time', 'process'],
    'roadmap': ['time', 'process'],
    'architecture': ['hierarchy', 'composition'],
    'matrix': ['comparison', 'hierarchy'],
    'funnel': ['process', 'composition'],
}

CATEGORY_LAYOUTS = {
    '封面': ('cover',),
    '目录页': ('agenda',),
    '过渡页': ('section',),
    '内容简介': ('bullets', 'image-text'),
    '二段内容': ('cards', 'bullets'),
    '三段内容': ('cards', 'bullets'),
    '四段内容': ('cards', 'bullets'),
    '五段内容': ('cards', 'bullets'),
    '六段内容': ('cards', 'bullets'),
    '多段内容': ('cards', 'bullets'),
    '人物介绍': ('images', 'image-text'),
    '荣誉展示': ('images',),
    '图片排版': ('images', 'image-text'),
    '数据图表': ('chart',),
    '表格排版': ('table',),
    '时间流程': ('timeline', 'steps'),
    '逻辑图示': ('architecture', 'steps'),
    '全套ppt': ('deck',),
}

EXT_IMG = {'.jpg', '.jpeg', '.png', '.webp', '.bmp'}
EXT_PPT = {'.pptx'}
EXT_PDF = {'.pdf'}


def load_font(size):
    from platform_compat import pil_font_candidates
    for path in pil_font_candidates():
        try:
            return ImageFont.truetype(str(path), size)
        except OSError:
            continue
    return ImageFont.load_default()


def sidecar(path):
    for ext in ('.md', '.txt'):
        p = path.with_suffix(ext)
        if p.exists():
            try:
                return p.read_text(encoding='utf-8', errors='ignore')[:1200]
            except OSError:
                return ''
    return ''


def classify(text):
    low = (text or '').lower()
    layouts, keywords = [], []
    for layout, words in LAYOUT_KEYWORDS.items():
        for word in words:
            if word.lower() in low:
                layouts.append(layout)
                keywords.append(word)
                break
    relations = []
    for layout in layouts:
        for rel in RELATION_OF.get(layout, []):
            if rel not in relations:
                relations.append(rel)
    return layouts, relations, keywords


def image_info(path):
    try:
        im = Image.open(path)
        w, h = im.size
        small = im.convert('RGB').resize((64, 64))
        px = list(small.getdata())
        lum = [0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b in px]
        dark_ratio = sum(1 for v in lum if v < 90) / max(1, len(lum))
        mean = sum(lum) / max(1, len(lum))
        return {'width': w, 'height': h, 'aspect': round(w / h, 3) if h else 0,
                'tone': 'dark' if (dark_ratio > 0.27 or mean < 110) else 'light'}
    except Exception:  # noqa: BLE001
        return {}


def pptx_info(path):
    try:
        from pptx import Presentation
        prs = Presentation(str(path))
        text = []
        for slide in list(prs.slides)[:3]:
            for shape in slide.shapes:
                if getattr(shape, 'has_text_frame', False) and shape.text_frame.text.strip():
                    text.append(shape.text_frame.text.strip())
        return {'slides': len(prs.slides), 'text': ' '.join(text)[:1200]}
    except Exception:  # noqa: BLE001
        return {}


def pdf_info(path):
    try:
        import pdfplumber
        with pdfplumber.open(str(path)) as pdf:
            text = ' '.join((p.extract_text() or '') for p in pdf.pages[:3])
            return {'pages': len(pdf.pages), 'text': text[:1200]}
    except Exception:  # noqa: BLE001
        return {}


def analyse(path, root):
    ext = path.suffix.lower()
    kind = ('image' if ext in EXT_IMG else 'pptx' if ext in EXT_PPT
            else 'pdf' if ext in EXT_PDF else '')
    if not kind:
        return None
    rel = str(path.relative_to(root))
    note = sidecar(path)
    info = image_info(path) if kind == 'image' else pptx_info(path) if kind == 'pptx' else pdf_info(path)
    text = ' '.join([path.stem, rel, note, info.get('text', '')])
    layouts, relations, keywords = classify(text)
    category = next((part for part in reversed(path.relative_to(root).parts[:-1])
                     if part in CATEGORY_LAYOUTS), path.parent.name)
    if category in CATEGORY_LAYOUTS:
        layouts = list(CATEGORY_LAYOUTS[category])
        relations = list(dict.fromkeys(rel for layout in layouts for rel in RELATION_OF.get(layout, ())))
        keywords = [category]
    if not layouts:
        layouts = ['any']
    tone = info.get('tone', 'any')
    low = text.lower()
    if any(k in low for k in ('绿色能源', '绿能', '薄荷', '风能', '新能源',
                              '电光蓝', '蓝色科技', '蓝色列车', '数字时代')):
        tone = 'light'
    elif any(k in low for k in ('dark', '深色', '黑底', '红黑', 'black')):
        tone = 'dark'
    elif any(k in low for k in ('白底', '浅底', 'light')):
        tone = 'light'
    return {
        'path': str(path), 'relative': rel, 'kind': kind, 'name': path.stem,
        'layout': layouts, 'relation': relations, 'keywords': keywords,
        'tone': tone, 'width': info.get('width'),
        'height': info.get('height'), 'aspect': info.get('aspect'),
        'slides': info.get('slides'), 'pages': info.get('pages'),
        'note': note.strip().replace('\n', ' ')[:240],
        'size': path.stat().st_size,
    }


def scan(root, max_files=800):
    root = Path(root)
    items = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in sorted(dirnames) if not d.startswith('.')
                       and d not in ('_refs', '_index', 'node_modules')]
        for name in sorted(filenames):
            if len(items) >= max_files:
                return items
            p = Path(dirpath) / name
            if p.suffix.lower() not in EXT_IMG | EXT_PPT | EXT_PDF:
                continue
            row = analyse(p, root)
            if row:
                items.append(row)
    return items


def contact_sheet(items, out, cols=4, thumb=360):
    imgs = [it for it in items if it['kind'] == 'image']
    if not imgs:
        return None
    tw, th = thumb, round(thumb * 9 / 16)
    pad, head = 14, 34
    rows = (len(imgs) + cols - 1) // cols
    sheet = Image.new('RGB', (pad + cols * (tw + pad), head + rows * (th + pad) + pad), '#0E1624')
    draw = ImageDraw.Draw(sheet)
    font = load_font(14)
    for i, it in enumerate(imgs):
        x = pad + (i % cols) * (tw + pad)
        y = head + (i // cols) * (th + pad)
        try:
            im = Image.open(it['path']).convert('RGB')
            # tall montages become unreadable stamps; show their opening pages
            if im.height > im.width * 1.4:
                im = im.crop((0, 0, im.width, int(im.width * 1.4)))
            im.thumbnail((tw, th), Image.LANCZOS)
            sheet.paste(im, (x + (tw - im.width) // 2, y + (th - im.height) // 2))
        except Exception:  # noqa: BLE001
            draw.rectangle([x, y, x + tw, y + th], fill='#1A2A3F')
        draw.text((x, y - 20), it['relative'][-52:], fill='#C7D8F2', font=font)
    sheet.save(out)
    return out


def markdown(items, root):
    lines = ['# PPT 参考索引', '', '库：`%s` · %d 个文件' % (root, len(items)), '',
             '先看联系表/缩略图，再打开原文件确认；索引只负责缩小范围。', '',
             '| 文件 | 类型 | 页型 | 关系 | 色调 | 尺寸/页数 | 备注 |',
             '| --- | --- | --- | --- | --- | --- | --- |']
    for it in items:
        size = ('%dx%d' % (it['width'], it['height'])) if it['kind'] == 'image' else \
               ('%d 页' % it['slides']) if it['slides'] else \
               ('%d 页' % it['pages']) if it['pages'] else '—'
        lines.append('| `%s` | %s | %s | %s | %s | %s | %s |' % (
            it['relative'], it['kind'], ', '.join(it['layout']),
            ', '.join(it['relation']), it['tone'], size,
            it['note'].replace('|', '/')[:60] or '—'))
    return '\n'.join(lines) + '\n'


def query(items, layout='', relation='', keyword='', tone='', top=20):
    out = []
    for it in items:
        if layout and layout not in it['layout']:
            continue
        if relation and relation not in it['relation']:
            continue
        if tone and it['tone'] not in (tone, 'any'):
            continue
        if keyword:
            blob = ' '.join([it['name'], it['relative'], it['note']] + it['keywords']).lower()
            if keyword.lower() not in blob:
                continue
        out.append(it)
    return out[:top]


def main(argv=None):
    ap = argparse.ArgumentParser(description='index PPT layout references')
    ap.add_argument('target', help='library folder, or references.json with --query')
    ap.add_argument('--out', default='', help='output folder (default <library>/_refs)')
    ap.add_argument('--query', action='store_true', help='query an existing index')
    ap.add_argument('--layout', default='')
    ap.add_argument('--relation', default='')
    ap.add_argument('--keyword', default='')
    ap.add_argument('--tone', choices=['light', 'dark'], default='')
    ap.add_argument('--top', type=int, default=20)
    ap.add_argument('--max', type=int, default=800)
    ap.add_argument('--no-contact', action='store_true')
    ap.add_argument('--json', action='store_true', help='print JSON')
    args = ap.parse_args(argv)

    target = Path(args.target)
    if args.query or target.suffix == '.json':
        data = json.loads(target.read_text(encoding='utf-8')) if target.suffix == '.json' else None
        if data is None:
            raise SystemExit('--query needs a references.json path')
        items = data.get('assets') or []
        rows = query(items, args.layout, args.relation, args.keyword, args.tone, args.top)
        if args.json:
            print(json.dumps(rows, ensure_ascii=False, indent=1))
        else:
            for it in rows:
                print('%-48s  %-18s %s' % (it['relative'][:48], ','.join(it['layout']),
                                           ','.join(it['relation'])))
            print('\n%d match(es)' % len(rows))
        return 0

    out = Path(args.out) if args.out else target / '_refs'
    out.mkdir(parents=True, exist_ok=True)
    items = scan(target, args.max)
    payload = {'library': str(target), 'count': len(items), 'assets': items}
    (out / 'references.json').write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                                         encoding='utf-8')
    (out / 'references.md').write_text(markdown(items, target), encoding='utf-8')
    if not args.no_contact and contact_sheet(items, out / 'contact.png'):
        print('contact -> %s' % (out / 'contact.png'))
    print('indexed %d files -> %s' % (len(items), out / 'references.md'))
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    return 0


_unreviewed_analyse = analyse
def analyse(path, root):
    from review_metadata import enrich_reference
    row = _unreviewed_analyse(path, root)
    return enrich_reference(row, path) if row else row

if __name__ == '__main__':
    raise SystemExit(main())
