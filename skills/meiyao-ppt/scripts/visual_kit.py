# -*- coding: utf-8 -*-
"""Choose a consistent visual element kit and bind hero elements to pages.

Composition decides layout; this script decides which icon/3D/diagram family
supports it. Color is not scored here: the kit is separate from the skin.

Usage:
    python3 visual_kit.py composition/plan.composed.json --out composition --kit tech-clean
    python3 render_plan.py composition/plan.kitted.json --out slides
"""
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
from platform_compat import find_assets_dir

SKILL = HERE.parent
ASSETS = find_assets_dir(SKILL)
ELEMENTS = ASSETS / 'elements' / 'index.json'
KITS = ASSETS / 'elements' / 'kits.json'


def text_of(page):
    bits = [page.get('title') or '', page.get('lead') or '']
    bits += [it.get('text') or '' for it in page.get('items') or []]
    return ' '.join(bits)


def load_elements():
    if not ELEMENTS.exists():
        return []
    return json.loads(ELEMENTS.read_text(encoding='utf-8')).get('elements') or []


def cand_score(page, el, kit):
    text = text_of(page).lower()
    kind = el.get('kind')
    if kind == 'illustration-3d' and not kit.get('allow_3d'):
        return None
    s = 0.0
    for sem in el.get('semantics') or []:
        if sem.lower() in text:
            s += 3
    if kind == 'diagram' and el.get('family') in ('layered-platform', 'org-tree', 'network-sphere'):
        s += 2
    if kind == 'illustration-3d':
        s += 1
    if (kit.get('3d') or 'none') == (el.get('style') or ''):
        s += 2
    if (kit.get('diagram') or 'none') == (el.get('style') or ''):
        s += 2
    return s


def pick(page, elements, kit):
    elements = [e for e in elements if e.get('status') == 'approved' and e.get('isolated') and e.get('visual_review') == 'complete']
    fam = page.get('family')
    pattern = page.get('pattern')
    text = text_of(page)
    allow = []
    if fam == 'hierarchy':
        allow = [e for e in elements if e.get('family') in
                 ('layered-platform', 'network-sphere', 'isometric-platform', 'org-tree')]
    elif pattern == 'data-funnel':
        allow = [e for e in elements if e.get('family') == 'funnel']
    elif fam == 'statement':
        allow = [e for e in elements if e.get('family') == 'cube-stack']
    elif pattern == 'navigation-section':
        allow = [e for e in elements if e.get('family') in ('cube-stack', 'ai-orb', 'earth')]
    elif fam == 'cover' and any(w in text for w in ('AI', '智能', '未来', '科技')):
        allow = [e for e in elements if e.get('family') in ('ai-orb', 'earth')]
    if not allow:
        return None
    scored = []
    for el in allow:
        s = cand_score(page, el, kit)
        if s is not None:
            scored.append((s, el))
    scored.sort(key=lambda x: -x[0])
    if not scored:
        return None
    # hierarchy: prefer a wide diagram over a tall 3D object
    if fam == 'hierarchy':
        diagrams = [e for s, e in scored if e.get('kind') == 'diagram']
        if diagrams:
            return diagrams[0]
    return scored[0][1]


def main(argv=None):
    ap = argparse.ArgumentParser(description='bind visual elements to composed pages')
    ap.add_argument('plan')
    ap.add_argument('--out', required=True)
    ap.add_argument('--kit', default='tech-clean')
    ap.add_argument('--elements', default=str(ELEMENTS))
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)

    plan_path = Path(args.plan)
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    kits = json.loads(KITS.read_text(encoding='utf-8'))['kits']
    if args.kit not in kits:
        raise SystemExit('未知 kit %s；可选 %s' % (args.kit, ', '.join(sorted(kits))))
    kit = kits[args.kit]
    elements = json.loads(Path(args.elements).read_text(encoding='utf-8')).get('elements') or []

    pages, rows = [], []
    for page in plan.get('pages') or []:
        rec = dict(page)
        el = pick(page, elements, kit)
        if el:
            rec['hero_element'] = {
                'id': el['id'], 'kind': el.get('kind'), 'family': el.get('family'),
                'style': el.get('style'), 'palette': el.get('palette'),
                'src': 'assets/elements/' + el['file'],
                'usage': el.get('usage'), 'avoid': el.get('avoid'),
            }
            rows.append({'no': page.get('no'), 'title': page.get('title'),
                         'pattern': page.get('pattern'), 'element': el['id'],
                         'kind': el.get('kind'), 'family': el.get('family'),
                         'reason': 'family=%s; kit=%s' % (page.get('family'), args.kit)})
        pages.append(rec)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    kitted = dict(plan)
    kitted['pages'] = pages
    kitted['visual_kit'] = args.kit
    (out / 'plan.kitted.json').write_text(
        json.dumps(kitted, ensure_ascii=False, indent=2), encoding='utf-8')
    (out / 'visual-kit.json').write_text(
        json.dumps({'kit': args.kit, 'definition': kit, 'pages': rows},
                   ensure_ascii=False, indent=2), encoding='utf-8')

    lines = ['# 视觉元素绑定', '',
             'Kit：**%s**（%s）· 图标 %s · 3D %s · 图示 %s · 装饰 %s' % (
                 args.kit, kit.get('name'), kit.get('icon'), kit.get('3d'),
                 kit.get('diagram'), kit.get('decoration')), '',
             '| 页 | 标题 | pattern | 元素 | 类型 | 理由 |',
             '| --- | --- | --- | --- | --- | --- |']
    for r in rows:
        lines.append('| %02d | %s | %s | %s | %s | %s |' % (
            r['no'] or 0, (r['title'] or '')[:18], r['pattern'], r['element'],
            r['kind'], r['reason']))
    if not rows:
        lines += ['', '没有页面绑定主视觉元素：当前 kit 或元素库没有匹配项。']
    lines += ['', '原则：一页最多一个 3D 主视觉；证据/功能页优先真实截图，不硬塞 3D。']
    (out / 'visual-kit.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))
    print('saved %s' % (out / 'visual-kit.md'))
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
