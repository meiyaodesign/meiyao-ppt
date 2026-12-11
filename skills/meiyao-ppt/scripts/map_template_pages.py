#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Map every plan page to a distinct layout skeleton from the selected template."""
import argparse
import json
from pathlib import Path
from template_modules import adapt_modules, ModuleFitError, template_px_per_pt


def item_count(page):
    return len(page.get('items') or [])


def picture_count(slide):
    return sum(1 for item in slide.get('decor') or []
               if item.get('kind') == 'picture' or item.get('fill_image_sha1') or item.get('fill_image'))


def required(page, slide):
    layout = page.get('layout') or ''
    count = item_count(page)
    slots = len(slide.get('text_slots') or [])
    issues = []
    if layout == 'table' and not slide.get('has_table'):
        issues.append('模板页没有原生表格位')
    if layout == 'chart' and not slide.get('has_chart'):
        issues.append('模板页没有原生图表位')
    if layout in ('image-text', 'image-full') and picture_count(slide) < 1:
        issues.append('模板页没有图片位')
    if layout == 'images' and picture_count(slide) < min(2, count or 2):
        issues.append('模板页图片位不足')
    needed = 1
    if slide.get('module_adaptation'):
        needed = sum(bool(s.get('bound_text')) for s in slide.get('text_slots') or [])
    elif layout == 'cover':
        needed = 2 if page.get('lead') else 1
    elif layout in ('cards', 'cards-grid', 'matrix'):
        needed = 1 + max(2 * count, 2)
    elif layout in ('bullets', 'steps', 'feature', 'toc', 'process', 'timeline', 'architecture'):
        needed = 1 + (1 if page.get('lead') else 0) + count
    elif layout in ('stats', 'kpi'):
        needed = 1 + max(2 * len(page.get('stats') or []), count, 2)
    elif layout == 'compare':
        needed = 1 + max(4, count)
    elif layout in ('quote', 'closing'):
        needed = 1 + max(1, count)
    if layout not in ('table', 'chart') and slots < needed:
        issues.append('文本位不足：需要 %d，实际 %d' % (needed, slots))
    return needed, issues


# 计划页型 → 可接受的模板页型（按优先级）。空列表表示不限。
PLAN_KINDS = {
    'cover': ('cover',),
    'toc': ('cards', 'bullets'),
    'section': ('section', 'image'),
    'closing': ('closing', 'section'),
    'table': ('table', 'cards'),
    'chart': ('chart', 'image'),
    'cards': ('cards',),
    'cards-grid': ('cards',),
    'matrix': ('cards', 'table'),
    'bullets': ('bullets', 'cards'),
    'steps': ('cards', 'bullets'),
    'process': ('cards', 'bullets'),
    'architecture': ('image', 'cards'),
    'stats': ('cards',),
    'kpi': ('cards',),
    'feature': ('cards', 'image'),
    'compare': ('table', 'cards'),
    'quote': ('section', 'image'),
    'image-text': ('image', 'cards'),
    'image-full': ('image',),
    'images': ('image',),
    'timeline': ('cards', 'bullets'),
}


def plan_kinds(layout):
    """计划页型接受的模板页型；未知页型返回空元组（不限制）。"""
    return PLAN_KINDS.get((layout or '').strip(), ())


def score(page, slide, reuse):
    layout = page.get('layout') or ''
    slots = len(slide.get('text_slots') or [])
    needed, _ = required(page, slide)
    value = 0
    if layout == 'table' and slide.get('has_table'):
        value += 120
    if layout == 'chart' and slide.get('has_chart'):
        value += 120
    if layout == 'cover' and slide.get('no') <= 3:
        value += 45
    if layout == 'closing' and slide.get('no') >= 3:
        value += 15
    value += min(30, len(slide.get('decor') or []) * 3)
    value += min(20, slots * 2)
    value -= abs(slots - needed) * 4
    value -= reuse * 18
    name = (slide.get('layout') or '').lower()
    if layout == 'table' and 'table' in name:
        value += 20
    if layout == 'chart' and 'chart' in name:
        value += 20
    if layout in ('image-text', 'image-full', 'images'):
        value += min(25, picture_count(slide) * 8)
    return value


def confidence(page, slide, needed, slots):
    """返回可核验的结构性匹配强度，而不是把启发式分数当置信度。"""
    layout = page.get('layout') or ''
    if layout == 'table' and slide.get('has_table'):
        return 'strong'
    if layout == 'chart' and slide.get('has_chart'):
        return 'strong'
    if layout in ('image-text', 'image-full', 'images') and picture_count(slide) > 0:
        return 'strong'
    if layout not in ('table', 'chart') and slots == needed:
        return 'strong'
    return 'weak'


def map_pages(plan, profile, max_custom_ratio=0.40):
    slides = profile.get('slides') or []
    if not slides:
        raise SystemExit('模板 profile 没有 slides；请重新运行 pptx_template.py')
    usage = {}
    rows = []
    by_no = {s.get('no'): s for s in slides}
    default_shell = next((s for s in slides if s.get('no', 0) > 1), slides[0])
    for page in plan.get('pages') or []:
        if page.get('template_custom'):
            reason = str(page.get('template_custom_reason') or '').strip()
            shell_no = page.get('template_shell_slide') or page.get('template_slide') or default_shell.get('no')
            shell_slide = by_no.get(int(shell_no)) if shell_no is not None else None
            c_issues = []
            if not reason:
                c_issues.append('标记 template_custom 必须提供 template_custom_reason 说明模板缺页型原因')
            if shell_slide is None:
                c_issues.append('template_shell_slide=%s 不存在' % shell_no)
            rows.append({
                'page_no': page.get('no'),
                'title': page.get('title') or '',
                'planned_layout': page.get('layout') or '',
                'template_slide': shell_slide.get('no') if shell_slide else None,
                'template_shell_slide': shell_slide.get('no') if shell_slide else None,
                'template_layout': (shell_slide or default_shell).get('layout') or '',
                'score': None,
                'required_text_slots': 0,
                'available_text_slots': len((shell_slide or {}).get('text_slots') or []),
                'available_pictures': picture_count(shell_slide) if shell_slide else 0,
                'issues': c_issues,
                'page_kind': 'custom-shell',
                'kind_match': False,
                'confidence': 'custom-shell' if not c_issues else 'n/a',
                'status': 'template-custom' if not c_issues else 'needs-custom',
                'template_custom': True,
                'template_custom_reason': reason,
                'module_adaptation': None,
            })
            continue

        wanted = page.get('template_slide')
        if page.get('template_modules') and not wanted:
            raise SystemExit('模块适配须指定 template_slide，并按该页实际槽位识别源模块')
        kinds = plan_kinds(page.get('layout'))
        if wanted:
            # 明确指定了模板页就以指定为准，页型只作为置信度信号。
            pool = [slide for slide in slides if slide['no'] == int(wanted)]
            kind_match = bool(pool) and pool[0].get('page_kind') in kinds
        else:
            # 先按页型分桶：同一页型里再比容量与得分，避免「能放下就放」把封面页当内页用。
            pool = [slide for slide in slides if slide.get('page_kind') in kinds] if kinds else []
            kind_match = bool(pool)
            if not pool:
                pool = slides
        candidates = []
        for slide in pool:
            if wanted and slide['no'] != int(wanted):
                continue
            adaptation_issue = None
            try:
                slide, _ = adapt_modules(page, slide, template_px_per_pt(profile))
            except ModuleFitError as exc:
                adaptation_issue = str(exc)
            needed, issues = required(page, slide)
            if adaptation_issue:
                issues.append(adaptation_issue)
            candidates.append((score(page, slide, usage.get(slide['no'], 0)), slide, needed, issues))
        if not candidates:
            raise SystemExit('plan 第 %s 页指定的 template_slide=%s 不存在' % (page.get('no'), wanted))
        candidates.sort(key=lambda item: item[0], reverse=True)
        valid = [item for item in candidates if not item[3]]
        unused = [item for item in valid if usage.get(item[1]['no'], 0) == 0]
        value, slide, needed, issues = (unused or valid or candidates)[0]
        usage[slide['no']] = usage.get(slide['no'], 0) + 1
        rows.append({
            'page_no': page.get('no'),
            'title': page.get('title') or '',
            'planned_layout': page.get('layout') or '',
            'template_slide': slide.get('no'),
            'template_layout': slide.get('layout') or '',
            'score': value,
            'required_text_slots': needed,
            'available_text_slots': len(slide.get('text_slots') or []),
            'available_pictures': picture_count(slide),
            'issues': issues,
            'page_kind': slide.get('page_kind'),
            'kind_match': kind_match,
            'confidence': 'n/a' if issues else (
                'strong' if kind_match else confidence(page, slide, needed, len(slide.get('text_slots') or []))),
            'status': 'mapped' if not issues else 'needs-custom',
            'template_custom': False,
            'module_adaptation': slide.get('module_adaptation'),
        })
    custom_pages = [row['page_no'] for row in rows if row['status'] == 'template-custom']
    custom_ratio = round(len(custom_pages) / float(max(1, len(rows))), 3)
    ratio_issues = []
    if len(rows) >= 4 and custom_ratio > max_custom_ratio and not plan.get('allow_high_custom_ratio'):
        ratio_issues.append(
            '模板壳自绘页（template_custom）占比 %.0f%%（%d/%d）超过上限 %.0f%%；'
            '请优先复用模板页型，或与用户确认更换更契合的模板/切换风格借鉴模式'
            % (custom_ratio * 100, len(custom_pages), len(rows), max_custom_ratio * 100)
        )
    unresolved = [row['page_no'] for row in rows if row['status'] not in ('mapped', 'template-custom')]
    poor_fit = [
        row['page_no'] for row in rows
        if row['status'] == 'mapped' and (
            row.get('confidence') == 'weak'
            or (isinstance(row.get('score'), (int, float)) and row['score'] < 0)
        )
    ]
    return {
        'schema_version': 1,
        'status': 'mapped' if (not unresolved and not ratio_issues) else 'needs-custom',
        'template_source': profile.get('source'),
        'template_sha256': profile.get('source_sha256'),
        'page_count': len(rows),
        'unique_template_slides': len(usage),
        'unresolved_pages': unresolved,
        'weak_pages': [row['page_no'] for row in rows if row.get('confidence') == 'weak'],
        'poor_fit_pages': poor_fit,
        'custom_pages': custom_pages,
        'custom_ratio': custom_ratio,
        'ratio_issues': ratio_issues,
        'pages': rows,
        'note': '逐页映射完整模板页面库；强匹配页严格套用模板，缺页型页可声明 template_custom 沿用模板视觉壳自绘内容区（受占比上限保护）。',
    }


def markdown(report):
    lines = ['# 模板页面逐页映射', '',
             '状态：**%s**' % report['status'],
             '模板：`%s`' % report['template_source'],
             '计划页 %d · 使用模板页 %d · 模板壳自绘 %d · 待定制 %d' % (
                 report['page_count'], report['unique_template_slides'],
                 len(report.get('custom_pages') or []), len(report['unresolved_pages'])), '',
             '| 计划页 | 计划页型 | 模板页 | 模板版式 | 文本位 | 页型匹配 | 置信度 | 状态 |',
             '| --- | --- | --- | --- | --- | --- | --- | --- |']
    for row in report['pages']:
        lines.append('| %s | %s | %s | %s | %d/%d | %s | %s | %s |' % (
            row['page_no'], row['planned_layout'], row['template_slide'], row['template_layout'],
            row['available_text_slots'], row['required_text_slots'],
            '是' if row.get('kind_match') else '否', row.get('confidence') or '—', row['status']))
    if report.get('custom_pages'):
        lines += ['', '## 模板壳自绘页（保模板底图/页眉/页脚/主题色/字体，放开内容区排版）', '']
        for row in report['pages']:
            if row.get('template_custom') and not row['issues']:
                lines.append('- 第 %s 页（参考壳：模板第 %s 页）：%s' % (
                    row['page_no'], row.get('template_shell_slide'), row.get('template_custom_reason')))
    if report.get('weak_pages') or report.get('poor_fit_pages'):
        flagged = sorted(set(report.get('weak_pages') or []) | set(report.get('poor_fit_pages') or []))
        lines += ['', '## 弱匹配页 / 拟合偏差页（切勿强行硬塞）', '',
                  '这些页与原模板页型或槽位差距较大：'
                  + '、'.join('第 %s 页' % no for no in flagged)
                  + '。先看渲染效果；若出现空框、缩字或图文比例失衡，在 plan.json 给该页标记 '
                  '`template_custom: true`（附 `template_custom_reason`）按模板视觉壳自绘，'
                  '或走 `template_clone_fill.py` 的 `external_slide` 混编。', '']
    if report['unresolved_pages'] or report.get('ratio_issues'):
        lines += ['', '## 需要定制或重新映射', '']
        for item in report.get('ratio_issues') or []:
            lines.append('- ' + item)
        for row in report['pages']:
            if row['issues']:
                lines.append('- 第 %s 页：%s' % (row['page_no'], '；'.join(row['issues'])))
    adapted = [row for row in report['pages'] if row.get('module_adaptation')]
    if adapted:
        lines += ['', '## 保持模板风格的模块适配', '']
        for row in adapted:
            a = row['module_adaptation']
            lines.append('- 第 %s 页：%s 块 → %s 块，%s 列；沿用源模块样式与字号，需实际画面复核。' % (
                row['page_no'], a['source_modules'], a['target_modules'], a['columns']))
    lines += ['', '> 严格模板模式不允许用无关通用版式替代；缺页型时优先走 `template_custom` 保模板壳自绘或 `external_slide` 混编，且默认不超过全套 40%。', '']
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description='map plan pages to selected template slide skeletons')
    ap.add_argument('plan')
    ap.add_argument('--template', required=True)
    ap.add_argument('--out-json', default='')
    ap.add_argument('--out-md', default='')
    args = ap.parse_args(argv)
    plan_path = Path(args.plan)
    profile_path = Path(args.template)
    from workflow_state import (require_outline, require_design_entry,
                                require_reference_review)
    require_outline(plan_path.parent.parent, optional=True)
    require_design_entry(plan_path.parent.parent, optional=True)
    require_reference_review(plan_path.parent.parent, optional=True)
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    profile = json.loads(profile_path.read_text(encoding='utf-8'))
    report = map_pages(plan, profile)
    root = plan_path.parent.parent
    out_json = Path(args.out_json) if args.out_json else root / 'template' / 'page-map.json'
    out_md = Path(args.out_md) if args.out_md else root / 'template' / 'page-map.md'
    for path, payload in ((out_json, json.dumps(report, ensure_ascii=False, indent=2) + '\n'),
                          (out_md, markdown(report))):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload, encoding='utf-8')
        print('saved %s' % path)
    print(markdown(report))
    if report.get('weak_pages'):
        print('提示：%d 页为弱匹配（%s），继续之前先看这些页的实际渲染。'
              % (len(report['weak_pages']), '、'.join(map(str, report['weak_pages']))))
    return 0 if report['status'] == 'mapped' else 1


if __name__ == '__main__':
    raise SystemExit(main())
