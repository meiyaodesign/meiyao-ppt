# -*- coding: utf-8 -*-
"""Compose a deck: choose a layout family/pattern/variant per page.

The composer answers "what relationship does this page carry, and which
composition expresses it?" It does NOT score color. Skin is passed through
separately; a red/white deck and a blue deck use the same composition logic.

Usage:
    python3 compose.py plan/plan.json --out composition --skin l4
    python3 render_plan.py composition/plan.composed.json --out slides

Outputs:
    composition.md            human-readable decisions + reasons
    composition.json          full ranked decisions
    plan.composed.json        plan + pattern/variant/relation/evidence
"""
import argparse
import json
import re
from collections import Counter
from pathlib import Path
from composition_contract import validate_page
from platform_compat import find_assets_dir

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
ASSETS = find_assets_dir(SKILL)
REGISTRY = ASSETS / 'layouts' / 'registry.json'
STATS = ASSETS / 'layouts' / 'stats.json'

FRAME_LAYOUTS = {'cover', 'agenda', 'section', 'closing'}
LAYOUT_HINT = {
    'cover': 'cover-hero',
    'agenda': 'navigation-agenda',
    'section': 'navigation-section',
    'closing': 'closing-cta',
    'table-2up': 'comparison-table',
    'table': 'comparison-table',
    'chart': 'data-chart',
    'steps': 'process-horizontal',
    'compare': 'comparison-split',
    'cards': 'cards-grid',
}
UI_WORDS = ('界面', '功能', '截图', '搜索', '搜', '巡检', '筛选', '播放', '校准', '算法',
            '对接', '识别', '监测', '操作', '驾驶舱', '影像')
PROCESS_WORDS = ('流程', '步骤', '接力', '路径', '闭环', '实施', '阶段', '工序')
COMPARE_WORDS = ('对比', '前后', '差异', '优势', '劣势', 'vs', 'before', 'after')
DATA_WORDS = ('统计', '数据', '指标', '趋势', '报表', '分析', '图表', '转化', '漏斗')
CARD_WORDS = ('能力', '模块', '矩阵', '体系', '板块', '功能清单')
HIER_WORDS = ('架构', '平台', '组织', '中心', '体系', '分层', '网络', '图谱', '一网', '统飞')
TIME_WORDS = ('历程', '时间', '规划', '路线', '里程碑', '发展', '历史', '年度')


def text_of(page):
    bits = [page.get('title') or '', page.get('lead') or '']
    bits += [it.get('text') or '' for it in page.get('items') or []]
    return ' '.join(bits)


def images_of(page):
    return page.get('images') or []


def items_of(page):
    return page.get('items') or []


def has_table(page):
    return bool(page.get('table') or page.get('tables'))


def has_chart(page):
    return bool(page.get('chart_candidate'))


def relation_of(page):
    if page.get('relation'):
        return page['relation']
    layout = page.get('layout') or 'bullets'
    if layout in FRAME_LAYOUTS:
        return 'frame'
    t = text_of(page).lower()
    if any(w.lower() in t for w in COMPARE_WORDS):
        return 'comparison'
    if any(w.lower() in t for w in PROCESS_WORDS):
        return 'process'
    if any(w.lower() in t for w in CARD_WORDS):
        return 'cards'
    if any(w.lower() in t for w in UI_WORDS) and images_of(page):
        return 'evidence'
    if any(w.lower() in t for w in DATA_WORDS):
        return 'data'
    if any(w.lower() in t for w in HIER_WORDS):
        return 'hierarchy'
    if any(w.lower() in t for w in TIME_WORDS):
        return 'time'
    return 'support'


def evidence_of(page):
    if page.get('evidence'):
        return page['evidence']
    imgs = images_of(page)
    if not imgs:
        return 'none'
    t = text_of(page).lower()
    if any(w.lower() in t for w in ('架构', '图谱', '平台', '网络', '分层')):
        return 'diagram'
    if any(w.lower() in t for w in UI_WORDS):
        return 'screenshot'
    if any(w.lower() in t for w in ('照片', '实景', '现场', '人物', '团队')):
        return 'photo'
    return 'photo'


def content_shape(page):
    imgs = len(images_of(page))
    items = len(items_of(page))
    text_len = len(re.sub(r'\s', '', text_of(page)))
    density = 'high' if items >= 4 or text_len > 180 else ('low' if items <= 1 and text_len < 60 else 'medium')
    return {'images': imgs, 'items': items, 'text_len': text_len,
            'density': density, 'table': has_table(page), 'chart': has_chart(page)}


def fit(page, pat):
    f = pat.get('content_fit') or {}
    shape = content_shape(page)
    if shape['images'] < f.get('images_min', 0) or shape['images'] > f.get('images_max', 99):
        return False
    if shape['items'] < f.get('items_min', 0) or shape['items'] > f.get('items_max', 99):
        return False
    if shape['text_len'] > f.get('text_max', 9999):
        return False
    if f.get('requires_table') and not shape['table']:
        return False
    if f.get('requires_chart') and not shape['chart']:
        return False
    return True


def variant_for(page, pat):
    intent = page.get('composition_intent') or {}
    chosen = intent.get('choice') or {}
    vid = chosen.get('variant') if chosen.get('pattern') == pat['id'] else None
    if vid in (pat.get('variants') or []):
        return vid
    variants = pat.get('variants') or []
    shape = content_shape(page)
    pid = pat['id']
    if pid == 'feature-split':
        vid = 'left'  # Intent may override; page parity carries no meaning.
    elif pid == 'evidence-grid':
        vid = '2x2' if shape['images'] >= 4 else '2-up'
    elif pid == 'cards-grid':
        vid = '2x3' if shape['items'] == 6 else '2x2'
    elif pid == 'statement-big-number':
        vid = 'number' if re.search(r'\d', text_of(page)) else 'quote'
    elif pid == 'hierarchy-layered':
        vid = '2-5d' if shape['images'] else 'layered'
    if vid not in variants:
        vid = variants[0] if variants else ''
    return vid


def stats_for(pid):
    try:
        data = json.loads(STATS.read_text(encoding='utf-8'))
    except Exception:  # noqa: BLE001
        return 0.0
    s = (data.get(pid) or {})
    uses = s.get('uses') or 0
    wins = s.get('wins') or 0
    fails = s.get('issues') or 0
    if not uses:
        return 0.0
    return 1.5 * (wins / uses) - 1.0 * (fails / uses)


def score(page, pat, relation, evidence, used_families, used_patterns, total):
    if not fit(page, pat):
        return None
    s = 0.0
    if relation in pat.get('relations', []):
        s += 6
    elif 'any' in pat.get('relations', []):
        s += 1
    else:
        s -= 8
    if evidence in pat.get('evidence', []):
        s += 4
    elif 'none' in pat.get('evidence', []) and evidence == 'none':
        s += 4
    f = pat.get('content_fit') or {}
    if f.get('images_min', 0) <= len(images_of(page)) <= f.get('images_max', 99):
        s += 2
    if f.get('items_min', 0) <= len(items_of(page)) <= f.get('items_max', 99):
        s += 1
    if pat.get('examples'):
        s += 1
    fam = pat.get('diversity_group') or pat.get('family')
    if used_families and used_families[-1] == fam:
        s -= 0.4
    if total and (used_families.count(fam) + 1.0) / total > 0.35:
        s -= 0.3
    if used_patterns.get(pat['id'], 0) >= 2:
        s -= 0.8
    elif used_patterns.get(pat['id'], 0) == 1:
        s -= 0.2
    s += stats_for(pat['id'])
    return s


def forced_pattern(page, patterns):
    choice = (page.get('composition_intent') or {}).get('choice') or {}
    pid = choice.get('pattern')
    layout = page.get('layout') or ''
    if not pid and (layout in FRAME_LAYOUTS or page.get('layout_locked')):
        pid = LAYOUT_HINT.get(layout)
    return next((p for p in patterns if p['id'] == pid and fit(page, p)), None)


def rank_candidates(page, patterns, used_families, used_patterns, total):
    relation, evidence = relation_of(page), evidence_of(page)
    ranked = []
    for pat in patterns:
        # Explicit content relations are constraints. Heuristic drafts retain
        # compatibility but cannot pass --require-reasoning.
        if page.get('relation') and relation not in pat.get('relations', []) and 'any' not in pat.get('relations', []):
            continue
        sc = score(page, pat, relation, evidence, used_families, used_patterns, total)
        if sc is not None:
            ranked.append((sc, pat))
    return sorted(ranked, key=lambda x: -x[0])


def choose(page, patterns, used_families, used_patterns, total):
    relation, evidence = relation_of(page), evidence_of(page)
    ranked = rank_candidates(page, patterns, used_families, used_patterns, total)
    forced = forced_pattern(page, patterns)
    if forced and any(p['id'] == forced['id'] for _, p in ranked):
        rationale = ((page.get('composition_intent') or {}).get('choice') or {}).get('rationale')
        return forced, variant_for(page, forced), relation, evidence, 99, [rationale or 'explicit/frame layout: %s' % page.get('layout')]
    if (page.get('composition_intent') or {}).get('choice') or page.get('layout_locked'):
        raise ValueError('第 %s 页指定构图不适配内容；拆页或走自定义 HTML，不静默替换' % page.get('no'))
    if not ranked:
        raise ValueError('第 %s 页无适配构图；重新分组、拆页或走自定义 HTML' % page.get('no'))
    top = ranked[0][1]
    reasons = ['relation=%s' % relation, 'evidence=%s' % evidence,
               '%d图/%d条/%d字' % (content_shape(page)['images'], content_shape(page)['items'], content_shape(page)['text_len'])]
    if len(ranked) > 1:
        reasons.append('次选 %s' % ranked[1][1]['id'])
    return top, variant_for(page, top), relation, evidence, ranked[0][0], reasons


def main(argv=None):
    ap = argparse.ArgumentParser(description='compose a deck from content relations')
    ap.add_argument('plan')
    ap.add_argument('--out', required=True)
    ap.add_argument('--skin', default='', help='style skin/preset id, e.g. l4; color only')
    ap.add_argument('--max-share', type=float, default=0.4,
                    help='warn if one family exceeds this share')
    ap.add_argument('--require-reasoning', action='store_true', help='validate authored content intent and reference transfer before composing')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)

    plan_path = Path(args.plan)
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    reg = json.loads(REGISTRY.read_text(encoding='utf-8'))
    patterns = reg['patterns']
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    pages = plan.get('pages') or []
    total = len(pages)
    if args.require_reasoning:
        errors = []
        for page in pages:
            errors.extend('page %s: %s' % (page.get('no'), e) for e in validate_page(page, patterns))
            for option in [((page.get('composition_intent') or {}).get('choice') or {})] + ((page.get('composition_intent') or {}).get('alternatives') or []):
                pat = next((p for p in patterns if p['id'] == option.get('pattern')), None)
                if pat and not fit(page, pat):
                    errors.append('page %s: %s fails content fit' % (page.get('no'), pat['id']))
        if errors:
            print('Composition validation failed:\n' + '\n'.join(errors))
            return 2
    used_families, used_patterns = [], Counter()
    composed, rows = [], []

    for page in pages:
        ranked = rank_candidates(page, patterns, used_families, used_patterns, total)
        try:
            pat, variant, relation, evidence, sc, reasons = choose(
                page, patterns, used_families, used_patterns, total)
        except ValueError as exc:
            print(str(exc))
            return 2
        fam = pat.get('family')
        used_families.append(fam)
        used_patterns[pat['id']] += 1
        rec = dict(page)
        rec.update({'family': fam, 'pattern': pat['id'], 'variant': variant,
                    'relation': relation, 'evidence': evidence,
                    'content_shape': content_shape(page),
                    'composition_reason': reasons,
                    'composition_status': 'reasoning-validated' if args.require_reasoning else 'draft-unreviewed'})
        composed.append(rec)
        rows.append({'no': page.get('no'), 'title': page.get('title'),
                     'layout': page.get('layout'), 'family': fam,
                     'pattern': pat['id'], 'variant': variant,
                     'relation': relation, 'evidence': evidence,
                     'score': round(sc, 1) if sc != 99 else 'forced',
                     'reason': '；'.join(reasons),
                     'status': 'reasoning-validated' if args.require_reasoning else 'draft-unreviewed',
                     'intent': page.get('composition_intent'),
                     'candidates': [{'pattern': p['id'], 'score': round(s, 2),
                                     'relation_match': relation in p.get('relations', [])}
                                    for s, p in ranked]})

    counts = Counter(r['family'] for r in rows)
    warnings = [] if args.require_reasoning else ['启发式草稿，未通过内容推导与参考迁移检查；不得当作已评审构图。']
    for fam, n in counts.items():
        if total and n / float(total) > args.max_share:
            warnings.append('%s 占 %d/%d（>%.0f%%）' % (fam, n, total, args.max_share * 100))
    same_run = 0
    last = None
    for r in rows:
        if r['family'] == last:
            same_run += 1
        else:
            same_run, last = 1, r['family']
        if same_run == 3:
            warnings.append('第 %s 页附近连续 3 页同一 family：%s' % (r['no'], r['family']))
    seen_titles = {}
    for r in rows:
        t = (r['title'] or '').strip()
        if not t:
            continue
        if t in seen_titles:
            warnings.append('第 %s 页与第 %s 页标题相同：%s' % (r['no'], seen_titles[t], t))
        else:
            seen_titles[t] = r['no']

    composed_plan = dict(plan)
    if args.skin:
        composed_plan['skin'] = args.skin
    composed_plan['pages'] = composed
    composed_plan['composition'] = {'family_counts': dict(counts),
                                    'warnings': warnings, 'max_share': args.max_share,
                                    'reasoning_validated': args.require_reasoning}
    (out / 'plan.composed.json').write_text(
        json.dumps(composed_plan, ensure_ascii=False, indent=2), encoding='utf-8')
    (out / 'composition.json').write_text(
        json.dumps({'source': str(plan_path), 'skin': args.skin,
                    'family_counts': dict(counts), 'warnings': warnings,
                    'pages': rows}, ensure_ascii=False, indent=2), encoding='utf-8')

    lines = ['# 版式组合决策', '',
             '来源：`%s` · %d 页 · skin `%s`（颜色不参与版式打分）' % (
                 plan_path, total, args.skin or '—'), '',
             '| 页 | 标题 | family | pattern / variant | 关系 | 证据 | 分数 | 理由 |',
             '| --- | --- | --- | --- | --- | --- | --- | --- |']
    for r in rows:
        lines.append('| %02d | %s | %s | %s / %s | %s | %s | %s | %s |' % (
            r['no'] or 0, (r['title'] or '')[:18], r['family'],
            r['pattern'], r['variant'], r['relation'], r['evidence'],
            r['score'], r['reason']))
    lines += ['', '状态：%s；结构校验不能替代原图观察和渲染评审。' % ('推导记录已校验' if args.require_reasoning else '未评审草稿')]
    if warnings:
        lines += ['', '## 多样性警告', ''] + ['- ' + w for w in warnings]
    lines += ['', '下一步：`visual_kit.py composition/plan.composed.json --out composition`，'
              '再 `render_plan.py composition/plan.composed.json --out slides`。']
    (out / 'composition.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))
    print('saved %s' % (out / 'composition.md'))
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
