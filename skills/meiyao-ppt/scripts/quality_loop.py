#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Composition contracts, machine visual scoring, icon planning, and approved examples."""
import argparse
from datetime import datetime, timezone
import glob
import hashlib
import json
from pathlib import Path
import re
import shutil

from lxml import html as lxml_html

from platform_compat import find_assets_dir

ROOT = Path(__file__).resolve().parents[1]
ASSETS = find_assets_dir(ROOT)
QUALITY_DIR = ASSETS / 'quality'
REGISTRY = QUALITY_DIR / 'positive-examples.json'
ICON_LIBRARY = ASSETS / 'elements' / 'icon-library.json'
REQUIRED_CONTRACT = (
    'takeaway', 'primary_evidence', 'reading_order', 'focal_ratio',
    'density_budget', 'whitespace_role', 'icon_plan', 'positive_examples', 'acceptance',
)


def load_json(path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding='utf-8'))


def save_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def page_text(page):
    bits = [page.get('title') or '', page.get('lead') or '']
    bits += [item.get('text') or '' for item in page.get('items') or []]
    return ' '.join(bits)


def html_text(path):
    try:
        doc = lxml_html.fromstring(Path(path).read_text(encoding='utf-8'))
        return ' '.join(doc.text_content().split())
    except Exception:
        return ''


def contract_path(deck):
    return Path(deck) / 'plan' / 'quality-contracts.json'


def init_contract(deck):
    plan = load_json(Path(deck) / 'plan' / 'plan.json')
    if not plan:
        raise SystemExit('缺少 plan/plan.json；先完成内容大纲')
    payload = load_json(contract_path(deck), {'schema_version': 1, 'pages': []})
    existing = {row.get('page_id'): row for row in payload.get('pages') or []}
    rows = []
    for index, page in enumerate(plan.get('pages') or [], 1):
        page_id = page.get('page_id') or 'page-%02d' % index
        intent = page.get('composition_intent') or {}
        row = existing.get(page_id, {
            'page_id': page_id,
            'no': page.get('no', index),
            'title': page.get('title') or '',
            'takeaway': intent.get('takeaway') or '',
            'primary_evidence': intent.get('evidence_reason') or '',
            'reading_order': (intent.get('choice') or {}).get('reading_order') or '',
            'focal_ratio': None,
            'density_budget': 'medium',
            'whitespace_role': '',
            'icon_plan': [],
            'positive_examples': [],
            'acceptance': [],
            'status': 'draft',
        })
        rows.append(row)
    payload['pages'] = rows
    payload['updated_at'] = datetime.now(timezone.utc).isoformat()
    save_json(contract_path(deck), payload)
    return payload


def contract_issues(row):
    issues = []
    for field in REQUIRED_CONTRACT:
        if field in ('icon_plan', 'positive_examples'):
            if field not in row:
                issues.append('%s 缺少 %s' % (row.get('page_id') or row.get('title') or '?', field))
            continue
        value = row.get(field)
        if value in (None, '', [], {}):
            issues.append('%s 缺少 %s' % (row.get('page_id') or row.get('title') or '?', field))
    if row.get('focal_ratio') is not None and not (0.05 <= float(row['focal_ratio']) <= 0.9):
        issues.append('%s focal_ratio 超出合理范围' % row.get('page_id', '?'))
    if row.get('density_budget') not in ('low', 'medium', 'high'):
        issues.append('%s density_budget 无效' % row.get('page_id', '?'))
    return issues


def check_contracts(deck):
    payload = load_json(contract_path(deck))
    if not payload:
        raise SystemExit('缺少 plan/quality-contracts.json；先运行 init-contract')
    issues = []
    for row in payload.get('pages') or []:
        issues.extend(contract_issues(row))
    return issues


def read_visual_report(path):
    if not path:
        return []
    data = load_json(path, [])
    if isinstance(data, dict):
        return data.get('pages') or []
    return data


def visual_for(report, page_file):
    name = Path(page_file).stem
    for row in report:
        if row.get('name') == name or Path(row.get('page') or '').stem == name:
            return row
    return {}


FILL_BANDS = {
    'cover': (0.14, 0.78),
    'cover-hero': (0.14, 0.78),
    'section': (0.12, 0.72),
    'navigation-section': (0.12, 0.72),
    'closing': (0.12, 0.75),
    'closing-cta': (0.12, 0.75),
    'quote': (0.10, 0.68),
    'statement': (0.15, 0.75),
    'statement-big-number': (0.15, 0.78),
    'agenda': (0.28, 0.85),
    'navigation-agenda': (0.28, 0.85),
    'table': (0.42, 0.92),
    'comparison-table': (0.42, 0.92),
    'chart': (0.40, 0.90),
    'data-chart': (0.40, 0.90),
}


def _match_plan_page(plan, path, index):
    """Match an HTML slide file to its exact plan page by leading slide number or page_id."""
    pages = plan.get('pages') or [] if isinstance(plan, dict) else (plan or [])
    stem = Path(path).stem
    m = re.match(r'^(?:p|page[-_]?)?(\d+)', stem, re.I)
    if m:
        no = int(m.group(1))
        for pg in pages:
            if isinstance(pg, dict) and pg.get('no') == no:
                return pg
    for pg in pages:
        if not isinstance(pg, dict):
            continue
        pid = str(pg.get('page_id') or '')
        if pid and pid in stem:
            return pg
    return pages[index] if index < len(pages) else {'title': stem}


def score_page(row, visual, examples, layout_hint=''):
    issues = contract_issues(row)
    contract_score = max(0, 100 - 12 * len(issues))
    page_issues = visual.get('issues') or []
    errors = sum(1 for item in page_issues if item.get('sev') == 'error')
    warns = sum(1 for item in page_issues if item.get('sev') == 'warn')
    infos = len(page_issues) - errors - warns
    technical = max(0, 100 - errors * 20 - warns * 8 - infos * 2)
    metrics = visual.get('metrics') or {}
    fill = float(metrics.get('fill_ratio') or 0)
    lo, hi = FILL_BANDS.get((layout_hint or '').strip().lower(), (0.38, 0.88))
    if fill < lo * 0.75:
        fill_score = 45
    elif fill < lo:
        fill_score = 72
    elif fill <= hi:
        fill_score = 100
    elif fill <= min(0.95, hi + 0.06):
        fill_score = 82
    else:
        fill_score = 55
    max_font = float(metrics.get('max_font') or 0)
    min_font = float(metrics.get('min_font') or 0)
    hierarchy = max_font / max(1, min_font)
    hierarchy_score = 100 if hierarchy >= 1.8 else (80 if hierarchy >= 1.5 else 55)
    evidence_count = int(metrics.get('evidence_count') or 0)
    evidence_ratio = float(metrics.get('evidence_area_ratio') or 0)
    evidence_score = 40 if evidence_count and evidence_ratio < 0.08 else 100
    icon_plan = row.get('icon_plan') or []
    semantic_icon_count = int(metrics.get('semantic_icon_count', len(metrics.get('icon_sizes') or [])) or 0)
    if fill < lo and lo >= 0.35:
        icon_score = 100 if icon_plan and semantic_icon_count else 60
    else:
        icon_score = 100
    layout = round((fill_score + hierarchy_score + evidence_score + icon_score) / 4)
    known = {item.get('id') for item in examples}
    positive = row.get('positive_examples') or []
    positive_score = 100 if not positive or all(item in known for item in positive) else 60
    overall = round(technical * 0.35 + contract_score * 0.35 + layout * 0.25 + positive_score * 0.05)
    return {
        'page_id': row.get('page_id'), 'title': row.get('title'),
        'layout': layout_hint,
        'score': overall, 'technical_score': technical,
        'contract_score': contract_score, 'layout_score': layout,
        'positive_score': positive_score, 'errors': errors, 'warns': warns,
        'issues': issues, 'status': 'ready-for-review',
    }


def score(deck, pages, visual_report, out_json, out_md, lane='full'):
    contracts = load_json(contract_path(deck), {'pages': []}).get('pages') or []
    by_id = {row.get('page_id'): row for row in contracts}
    plan = load_json(Path(deck) / 'plan' / 'plan.json', {'pages': []}).get('pages') or []
    report = read_visual_report(visual_report)
    examples = positive_list()
    if any(str(item).startswith('GB') for c in contracts for item in c.get('positive_examples') or []):
        from benchmarks import load_cases
        examples += [row for case in load_cases(QUALITY_DIR) for row in case['pages']]
    files = []
    for pattern in pages:
        files.extend(sorted(glob.glob(pattern)) or [pattern])
    rows = []
    for index, path in enumerate(files):
        page = _match_plan_page(plan, path, index)
        row = by_id.get(page.get('page_id')) or {
            'page_id': page.get('page_id'), 'title': page.get('title'),
            'icon_plan': [], 'positive_examples': [],
        }
        layout_hint = page.get('layout') or ''
        result = score_page(row, visual_for(report, path), examples, layout_hint=layout_hint)
        result['page'] = str(path)
        rows.append(result)
    if not rows:
        raise SystemExit('没有可评分页面')
    from workflow_profiles import get_profile, PROFILES
    prof_rec = get_profile(deck)
    profile = prof_rec.get('profile', 'standard')
    eff_lane = lane if lane != 'auto' else prof_rec.get('lane', 'full')
    threshold = PROFILES.get(profile, PROFILES['standard'])['quality_threshold']
    for row in rows:
        if eff_lane == 'lite':
            if row['errors']:
                row['status'] = 'needs-revision'
        elif row['errors'] or row['score'] < threshold or row['contract_score'] < 80:
            row['status'] = 'needs-revision'
    overall = round(sum(row['score'] for row in rows) / len(rows))
    payload = {
        'schema_version': 1,
        'profile': profile,
        'threshold': threshold,
        'overall_score': overall,
        'status': 'ready-for-review' if all(row['status'] == 'ready-for-review' for row in rows) else 'needs-revision',
        'note': '机器评分只用于发现问题与排序，不代表用户审美批准。',
        'pages': rows,
    }
    save_json(out_json, payload)
    lines = ['# 视觉质量评分', '', 'Profile：%s · 阈值：%d · 总分：%d · 状态：%s' % (
        profile, threshold, overall, payload['status']), '',
        '| 页 | 分数 | 技术 | 契约 | 版面 | 状态 |', '| --- | --- | --- | --- | --- | --- |']
    for row in rows:
        lines.append('| %s | %d | %d | %d | %d | %s |' % (
            row.get('title') or row.get('page_id') or Path(row['page']).stem,
            row['score'], row['technical_score'], row['contract_score'], row['layout_score'], row['status']))
    lines += ['', payload['note']]
    Path(out_md).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return payload


def icon_candidates(text, library):
    found = []
    for icon in library.get('icons') or []:
        if any(sem.lower() in text.lower() for sem in icon.get('semantics') or []):
            found.append(icon)
    return found[:3]


def icon_plan(deck, page_file, visual_report, out_json, style='auto'):
    plan = load_json(Path(deck) / 'plan' / 'plan.json', {'pages': []}).get('pages') or []
    name = Path(page_file).stem
    page = next((item for item in plan if str(item.get('no', '')).zfill(2) == name
                 or item.get('page_id') == name), {'title': name})
    visual = visual_for(read_visual_report(visual_report), page_file)
    metrics = visual.get('metrics') or {}
    fill = float(metrics.get('fill_ratio') or 0)
    underfilled = any(item.get('type') == 'underfilled-layout' for item in visual.get('issues') or [])
    library = load_json(ICON_LIBRARY, {'icons': []})
    candidates = icon_candidates(page_text(page) + ' ' + html_text(page_file), library)
    entry = load_json(Path(deck) / 'design-entry.json', {})
    if style == 'auto':
        if entry.get('mode') == 'template':
            style = 'template'
        elif any(term in str(entry.get('target', '')).lower() for term in ('claude', '编辑风', '极简', 'editorial', 'minimal')):
            style = 'editorial'
        else:
            style = 'standard'
    if style in ('template', 'editorial') or (not underfilled and fill >= 0.6):
        candidates = []
    bottom = float(metrics.get('content_bottom') or 0)
    height = float(metrics.get('h') or 900)
    zone = 'bottom-band' if bottom and bottom < height * 0.7 else 'card-headers'
    rows = []
    for icon in candidates:
        rows.append({
            'icon': icon['id'],
            'src': 'assets/elements/' + icon['file'],
            'zone': zone,
            'size_px': 36 if len(candidates) > 1 else 48,
            'reason': '补充合理空白并强化语义；不替代正文、证据或数据。',
        })
    payload = {
        'schema_version': 1, 'page': str(page_file), 'fill_ratio': fill,
        'underfilled': underfilled, 'icons': rows, 'style': style,
        'note': '没有语义匹配时保留留白，不为填满页面硬加图标。',
    }
    save_json(out_json, payload)
    return payload


def positive_add(path, page, reason, tags, evidence):
    if not evidence.strip():
        raise SystemExit('必须记录用户明确认可该页面的原话')
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise SystemExit('正例页面文件不存在')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    example_id = 'positive-' + digest[:12]
    target_dir = QUALITY_DIR / 'examples'
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / (example_id + source.suffix.lower())
    shutil.copy2(source, target)
    registry = load_json(REGISTRY, {'schema_version': 1, 'examples': []})
    registry['examples'] = [item for item in registry['examples'] if item.get('id') != example_id]
    registry['examples'].append({
        'id': example_id, 'path': str(target.relative_to(QUALITY_DIR)),
        'sha256': digest, 'page': page, 'reason': reason.strip(),
        'tags': [tag.strip() for tag in tags.split(',') if tag.strip()],
        'evidence': evidence.strip(), 'approved_at': datetime.now(timezone.utc).isoformat(),
    })
    save_json(REGISTRY, registry)
    return registry['examples'][-1]


def positive_list():
    registry = load_json(REGISTRY, {})
    return (registry.get('examples') or []) + (registry.get('benchmarks') or [])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest='command', required=True)
    init = sub.add_parser('init-contract')
    init.add_argument('--deck', required=True)
    check = sub.add_parser('check-contract')
    check.add_argument('--deck', required=True)
    sc = sub.add_parser('score')
    sc.add_argument('--deck', required=True)
    sc.add_argument('--pages', nargs='+', required=True)
    sc.add_argument('--visual-report', default='')
    sc.add_argument('--out-json', default='')
    sc.add_argument('--out-md', default='')
    sc.add_argument('--lane', choices=['auto', 'full', 'lite'], default='auto')
    ip = sub.add_parser('icon-plan')
    ip.add_argument('--deck', required=True)
    ip.add_argument('--page', required=True)
    ip.add_argument('--visual-report', default='')
    ip.add_argument('--out', default='')
    ip.add_argument('--style', choices=['auto','standard','editorial','template'], default='auto')
    pa = sub.add_parser('positive-add')
    pa.add_argument('--path', required=True)
    pa.add_argument('--page', required=True)
    pa.add_argument('--reason', required=True)
    pa.add_argument('--tags', default='')
    pa.add_argument('--evidence', required=True)
    pa.add_argument('--user-approved', action='store_true')
    sub.add_parser('positive-list')
    gold = sub.add_parser('benchmark', help='检索整套获认可案例的逐页方法，不代表单页单独获批')
    gold.add_argument('--query', default='', help='如 平台架构、产品参数 或 GB001-P10')
    gold.add_argument('--case', default='', help='如 GB001')
    gold.add_argument('--top', type=int, default=3)
    gold.add_argument('--verify', action='store_true')
    args = ap.parse_args(argv)
    if args.command == 'init-contract':
        payload = init_contract(args.deck)
        print('已生成 %d 页构图契约草稿；补齐后运行 check-contract。' % len(payload['pages']))
        print(contract_path(args.deck))
        return 0
    if args.command == 'check-contract':
        issues = check_contracts(args.deck)
        for issue in issues:
            print('- ' + issue)
        print('构图契约问题 %d 项' % len(issues))
        return 1 if issues else 0
    if args.command == 'score':
        out_json = args.out_json or str(Path(args.deck) / 'build' / 'quality-score.json')
        out_md = args.out_md or str(Path(args.deck) / 'build' / 'quality-score.md')
        payload = score(args.deck, args.pages, args.visual_report, out_json, out_md, lane=args.lane)
        print('总分 %d · %s' % (payload['overall_score'], payload['status']))
        print(out_json)
        return 0 if payload['status'] == 'ready-for-review' else 1
    if args.command == 'icon-plan':
        out = args.out or str(Path(args.deck) / 'build' / 'icon-plan.json')
        payload = icon_plan(args.deck, args.page, args.visual_report, out, args.style)
        print('图标建议 %d 个 · %s' % (len(payload['icons']), payload['note']))
        print(out)
        return 0
    if args.command == 'positive-add':
        if not args.user_approved:
            raise SystemExit('只有用户明确认可的页面才能加入正例库')
        row = positive_add(args.path, args.page, args.reason, args.tags, args.evidence)
        print(json.dumps(row, ensure_ascii=False, indent=2))
        return 0
    if args.command == 'benchmark':
        from benchmarks import load_cases, rank
        cases = load_cases(QUALITY_DIR, strict=args.verify)
        if args.case:
            cases = [c for c in cases if c['id'].casefold() == args.case.casefold()]
        if not cases and (args.case or args.verify):
            raise SystemExit('未找到已登记的金标案例')
        result = rank(cases, args.query, limit=max(1,args.top)) if args.query else cases
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    for row in positive_list():
        print('%s · %s · %s' % (row['id'], row.get('page') or '', row.get('reason') or ''))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
