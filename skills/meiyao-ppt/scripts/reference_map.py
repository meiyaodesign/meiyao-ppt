# -*- coding: utf-8 -*-
"""Map every plan page to a composition pattern and, when available, real refs.

The built-in pattern library answers "what does this page type usually look
like". The optional reference index answers "which file in my library actually
shows that". Both go into reference-map.md before style is locked.

Usage:
    python3 reference_map.py plan/plan.json --out reference-map.md
    python3 reference_map.py plan/plan.json --index _refs/references.json \\
        --tone light --out reference-map.md --require-user
"""
import argparse
import json
import re
from pathlib import Path

from workflow_state import file_sha256, reference_signature

import os
HERE = Path(__file__).resolve().parent
from platform_compat import find_assets_dir

SKILL = HERE.parent
ASSETS = find_assets_dir(SKILL)
PATTERNS = ASSETS / 'reference-patterns.json'

CONTENT_LAYOUTS = {'cover', 'closing', 'agenda', 'section'}


def text_of(page):
    bits = [page.get('title') or '', page.get('lead') or '',
            page.get('kicker') or '']
    bits += [i.get('text') or '' for i in page.get('items') or []]
    return ' '.join(bits)


def page_layout(page):
    """Map arbitrary semantic page types onto the 13 canonical layout tags in references.json."""
    raw = (page.get('layout') or page.get('type') or 'bullets').lower()
    canonical = {
        'bullets', 'cards', 'steps', 'image-text', 'section',
        'architecture', 'agenda', 'cover', 'images', 'timeline',
        'deck', 'chart', 'table',
    }
    if raw in canonical:
        return raw
    for kw, target in (
        ('cover', 'cover'),
        ('agenda', 'agenda'),
        ('toc', 'agenda'),
        ('closing', 'section'),
        ('ending', 'section'),
        ('section', 'section'),
        ('timeline', 'timeline'),
        ('roadmap', 'timeline'),
        ('process', 'steps'),
        ('step', 'steps'),
        ('workflow', 'steps'),
        ('arch', 'architecture'),
        ('diagram', 'architecture'),
        ('chart', 'chart'),
        ('table', 'table'),
        ('scene', 'image-text'),
        ('epilogue', 'image-text'),
        ('climax', 'image-text'),
        ('spotlight', 'image-text'),
        ('image', 'images'),
        ('photo', 'images'),
        ('kpi', 'cards'),
        ('metric', 'cards'),
        ('compar', 'cards'),
        ('grid', 'cards'),
        ('matrix', 'cards'),
        ('split', 'cards'),
        ('card', 'cards'),
    ):
        if kw in raw:
            return target
    return 'bullets'


def pattern_score(pat, page):
    layout = page_layout(page)
    score = 0
    if layout in pat.get('layouts', []):
        score += 6
    elif 'any' in pat.get('layouts', []):
        score += 1
    if page.get('relation') in pat.get('relations', []):
        score += 3
    text = text_of(page).lower()
    hits = 0
    for kw in pat.get('keywords') or []:
        if kw.lower() in text:
            hits += 1
    score += min(3, hits)
    return score


def pick_pattern(patterns, page):
    scored = sorted(((pattern_score(p, page), p) for p in patterns),
                    key=lambda x: x[0], reverse=True)
    if not scored:
        return None, 0
    return scored[0][1], scored[0][0]


def ref_score(ref, page, pattern, tone=''):
    score = 0
    if page_layout(page) in ref.get('layout', []):
        score += 4
    elif 'any' not in ref.get('layout', []):
        score -= 2
    if page.get('relation') in ref.get('relation', []):
        score += 3
    text = text_of(page).lower()
    hits = 0
    for kw in ref.get('keywords') or []:
        if kw and kw.lower() in text:
            hits += 1
    score += min(3, hits)
    # Color/tone is metadata, never evidence of structural relevance; tone preference is applied as a tie-breaker in build().
    if pattern:
        pid = (pattern.get('id') or '').lower()
        blob = ' '.join([ref.get('relative') or '', ref.get('note') or '']
                        + (ref.get('keywords') or [])).lower()
        if pid and pid in blob:
            score += 2
    return score


def confidence(score, refs):
    if score >= 9 and refs:
        return '高'
    if score >= 7:
        return '中'
    return '低'


def where(ref):
    if ref.get('study_id'):
        return ref['study_id'] + '；分析：' + ref['analysis_path']
    if ref.get('kind') == 'pptx' and ref.get('slides'):
        return '打开原 PPT，按页型找 1–2 页'
    if ref.get('kind') == 'pdf' and ref.get('pages'):
        return '打开 PDF，按页型找 1–2 页'
    return '看原图'


def build(plan, patterns, refs, tone='', top=2):
    refs = [ref for ref in refs if 'deck' not in ref.get('layout', [])]
    rows = []
    used_counts = {}
    for page in plan.get('pages') or []:
        pat, score = pick_pattern(patterns, page)
        chosen = []
        if refs:
            scored = [(ref_score(r, page, pat, tone), r) for r in refs]
            def _tone_tie(r):
                if not tone:
                    return 0
                rt = (r.get('tone') or '').strip().lower()
                if rt == tone:
                    return 1
                return -1 if rt in ('light', 'dark') else 0
            ranked = sorted(
                scored,
                key=lambda x: (
                    x[0] - 2 * used_counts.get(x[1].get('relative', ''), 0),
                    _tone_tie(x[1]),
                    x[0],
                ),
                reverse=True,
            )
            chosen = [(s, r) for s, r in ranked if s >= 3][:top]
            if not chosen:
                chosen = [(s, r) for s, r in ranked if s >= 1][:top]
            for _, r in chosen:
                rel = r.get('relative', '')
                used_counts[rel] = used_counts.get(rel, 0) + 1
        rows.append({'page': page, 'pattern': pat, 'score': score,
                     'refs': [{'score': s, 'ref': r} for s, r in chosen]})
    return rows


def markdown(plan, rows, source=''):
    total = len(rows)
    lines = ['# 逐页设计参考', '',
             '计划：`%s` · %d 页' % (source or '—', total), '',
             '以下仅为检索短名单，不是构图决定。必须看原图并按 content-composition.md 写 reference_transfers；色调不参与检索打分。', '',
             '| 页 | 页型 | 关系 | 图案骨架 | 用户参考 | 可借用 | 避免 | 置信度 |',
             '| --- | --- | --- | --- | --- | --- | --- | --- |']
    for row in rows:
        page = row['page']
        pat = row['pattern'] or {}
        refs = row['refs']
        ref_txt = '<br>'.join('`%s`（%s，%s）' % (
            x['ref']['relative'], where(x['ref']), x['score']) for x in refs) or '—'
        studied = [x['ref'] for x in refs if x['ref'].get('study_id')]
        borrow = '<br>'.join(r['borrow'] for r in studied) if studied else pat.get('borrow') or '—'
        avoid = '<br>'.join(r['avoid'] for r in studied) if studied else pat.get('avoid') or '—'
        lines.append('| %02d | %s | %s | %s | %s | %s | %s | %s |' % (
            page.get('no') or 0, page_layout(page), page.get('relation') or '—',
            pat.get('name') or '—', ref_txt,
            borrow, avoid,
            confidence(row['score'], refs)))
    lines += ['', '## 参考使用检查', '',
              '- [ ] 打开参考原图/原页，不只是看文件名；',
              '- [ ] 能说出借的是**结构、层级、节点关系、留白**中的哪一项；',
              '- [ ] 参考的色调/字体不直接搬，统一到当前 `style.md`；',
              '- [ ] 数据、节点、关系没有被参考带偏；',
              '- [ ] 同一页型不超过 2 个参考，避免拼贴。']
    return '\n'.join(lines) + '\n'


def studied_references(indexes=None, skill=None):
    """Discover authored slides by default; explicit indexes replace discovery."""
    from reference_studies import load, as_reference
    root = skill if skill is not None else SKILL
    selected = list(indexes) if indexes is not None else sorted(
        (root / "references/studies").glob("*/index.json"))
    return selected, [as_reference(r) for r in load(selected)
                      if r.get("analysis_scope", "slide") == "slide"]


def main(argv=None):
    ap = argparse.ArgumentParser(description='per-page reference map')
    ap.add_argument('plan')
    ap.add_argument('--out', required=True)
    ap.add_argument('--no-benchmarks', action='store_true', help='跳过已认可整套案例，不影响普通参考库')
    ap.add_argument('--index', default='', help='additional _refs/references.json')
    ap.add_argument('--no-builtin', action='store_true',
                    help='low-level opt-out; managed auto-reference projects reject this map')
    study_args = ap.add_mutually_exclusive_group()
    study_args.add_argument('--studies', action='append', type=Path,
                            help='explicit study indexes replacing auto-discovery; repeatable')
    study_args.add_argument('--no-studies', action='store_true',
                            help='disable default authored studies; use only --index references')
    ap.add_argument('--patterns', default=str(PATTERNS))
    ap.add_argument('--tone', choices=['light', 'dark'], default='')
    ap.add_argument('--top', type=int, default=2)
    ap.add_argument('--full', action='store_true', help='print the complete per-page table')
    ap.add_argument('--strict', action='store_true', help='fail when a page has no pattern')
    ap.add_argument('--require-user', action='store_true',
                    help='content pages must have a real user reference')
    args = ap.parse_args(argv)

    plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
    patterns = json.loads(Path(args.patterns).read_text(encoding='utf-8'))
    refs = []
    indexes = []
    builtin = ASSETS / 'reference-library/_refs/references.json'
    if not args.no_builtin and builtin.is_file():
        indexes.append(builtin)
    if args.index:
        external = Path(args.index)
        if not external.is_file():
            raise SystemExit('参考索引不存在：' + str(external))
        indexes.append(external)
    seen = set()
    for index in indexes:
        data = json.loads(index.read_text(encoding='utf-8'))
        items = data.get('assets') or []
        if data.get('path_base') == 'skill':
            items = [dict(row, path=str(SKILL / row['path']), relative=str(SKILL / row['path']))
                     for row in items]
        for row in items:
            key = str(Path(row.get('path') or row.get('relative') or '').resolve())
            if key in seen:
                continue
            seen.add(key)
            row = dict(row)
            try:
                row['sha256'] = file_sha256(row.get('path') or row.get('relative'))
            except OSError:
                row['sha256'] = ''
            refs.append(row)
    study_indexes, studied = studied_references([] if args.no_studies else args.studies)
    for row in studied:
        try:
            row['sha256'] = file_sha256(row['path'])
        except OSError:
            row['sha256'] = ''
        refs.append(row)
    eff_tone = (args.tone or plan.get('tone') or '').strip().lower()
    rows = build(plan, patterns, refs, eff_tone, args.top)
    if not (args.no_benchmarks or args.no_builtin or args.no_studies or args.studies or args.index):
        from benchmarks import augment
        augment(rows, ASSETS, args.plan, args.top)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(markdown(plan, rows, args.plan), encoding='utf-8')
    (out.with_suffix('.json')).write_text(json.dumps({
        'schema_version': 2,
        'plan': args.plan,
        'index': str(indexes[0]) if indexes else '',
        'indexes': [str(path) for path in indexes],
        'builtin_index': (not args.no_builtin and builtin in indexes),
        'reference_signature': reference_signature(plan),
        'study_indexes': [str(p) for p in study_indexes], 'pages': [
            {'no': r['page'].get('no'), 'page_id': r['page'].get('page_id'),
             'layout': page_layout(r['page']), 'relation': r['page'].get('relation'),
             'pattern': (r['pattern'] or {}).get('id'),
             'refs': [{'path': x['ref']['relative'],
                       'source_path': x['ref'].get('path') or x['ref']['relative'],
                       'score': x['score'], 'sha256': x['ref'].get('sha256', ''),
                       'study_id': x['ref'].get('study_id'),
                       'analysis_path': x['ref'].get('analysis_path'),
                       **({k:x['ref'][k] for k in ('benchmark_id','approval_scope','structure','borrow','avoid')}
                          if x['ref'].get('benchmark_id') else {})}
                      for x in r['refs']]}
            for r in rows]}, ensure_ascii=False, indent=1), encoding='utf-8')

    bad = [r for r in rows if not r['pattern']]
    no_user = [r for r in rows
               if args.require_user and page_layout(r['page']) not in CONTENT_LAYOUTS
               and not r['refs']]
    if args.full:
        print(out.read_text(encoding='utf-8'))
    else:
        matched = sum(bool(row['refs']) for row in rows)
        print('参考短名单：%d 页；有候选 %d 页；无候选 %d 页。' % (
            len(rows), matched, len(rows) - matched))
        print('逐页表与 JSON 已保存；加 --full 可回显完整表格。')
    print('saved %s' % out)
    if bad:
        print('没有图案骨架的页：%s' % ', '.join(str(r['page'].get('no')) for r in bad))
    if no_user:
        print('没有真实用户参考的内容页：%s'
              % ', '.join(str(r['page'].get('no')) for r in no_user))
    if args.strict and bad:
        return 1
    if args.require_user and no_user:
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
