# -*- coding: utf-8 -*-
"""One-page project report: plan, render, lint, inspect, visual, a11y, fonts.

Usage:
    python3 deck_report.py decks/<slug>
"""
import argparse
import json
import re
from pathlib import Path


def read_json(path, default=None):
    p = Path(path)
    if not p.exists():
        return default
    try:
        return json.loads(p.read_text(encoding='utf-8'))
    except Exception:  # noqa: BLE001
        return default


def selection_template_mode(deck):
    selection = read_json(Path(deck) / 'template-selection.json', {})
    return selection.get('mode') == 'template'


def count_issues(report):
    if not isinstance(report, list):
        return None
    errors = warns = infos = 0
    for page in report:
        for i in page.get('issues') or []:
            sev = i.get('sev', 'warn')
            if sev == 'error':
                errors += 1
            elif sev == 'warn':
                warns += 1
            else:
                infos += 1
    return errors, warns, infos


def main(argv=None):
    ap = argparse.ArgumentParser(description='deck project report')
    ap.add_argument('deck')
    ap.add_argument('--out', default='')
    args = ap.parse_args(argv)
    d = Path(args.deck)
    out = Path(args.out) if args.out else d / 'deck-report.md'

    state = read_json(d / 'state.json', {})
    plan = read_json(d / 'plan' / 'plan.json', {})
    pages = plan.get('pages') or []
    summary = plan.get('summary') or {}
    style = (d / 'style.md')
    tone = (d / 'tone.txt')
    lint = read_json(d / 'build/lint.json') or read_json(d / 'build/lint/lint.json')
    visual = read_json(d / 'build/visual.json')
    inspect = read_json(d / 'build/inspect.json')
    fonts_md = (d / 'build/fonts/font-report.md')
    a11y_md = (d / 'build/a11y/a11y.md')
    numbers_md = (d / 'build/numbers.md')
    story_md = (d / 'build/story-report.md')
    direction = (d / 'direction-approved.md')
    template = (d / 'template' / 'template.json')
    image_policy = read_json(d / 'image-policy.json', {})
    intake = read_json(d / 'intake-choices.json', {})
    outline = read_json(d / 'outline-approval.json', {})
    capacity = read_json(d / 'capacity-check.json', {})
    representative = read_json(d / 'build' / 'representative-validation.json', {})
    representative_approval = read_json(d / 'representative-approval.json', {})
    template_adherence = read_json(d / 'build' / 'template-adherence.json', {})
    final_template_adherence = read_json(d / 'build' / 'final-template-adherence.json', {})
    template_page_map = read_json(d / 'template' / 'page-map.json', {})
    samples = read_json(d / 'image-samples.json', {})
    refmap = (d / 'reference-map.md')
    text_reports = sorted(d.glob('*.text-verify.md'))
    text_verify = text_reports[0] if text_reports else None

    direction_label = '—'
    if direction.exists():
        m = re.search(r'选定：\*\*(.+?)\*\*', direction.read_text(encoding='utf-8'))
        direction_label = m.group(1) if m else '已确认'
    elif template.exists():
        direction_label = '模板 / 母版继承'

    lines = ['# 项目报告 · %s' % (state.get('title') or d.name), '',
             '- 目录：`%s`' % d,
             '- 状态：%s' % (state.get('updated') or '—'),
             '- 页数：%s' % (summary.get('pages') or len(pages)),
             '- 方向：%s' % direction_label,
             '- 图片策略：%s' % (image_policy.get('template_image_policy') or '—'),
             '- 容量检查：%s' % (capacity.get('status') or '—'),
             '- 代表页验证：%s' % (representative.get('status') or '—'),
             '- 代表页模板遵循度：%s' % (template_adherence.get('status') or '—'),
             '- 最终全套模板遵循度：%s' % (final_template_adherence.get('status') or '—'),
             '- 模板逐页映射：%s' % (template_page_map.get('status') or '—'),
             '- 图片样张：%s' % (samples.get('status') or image_policy.get('sample_status') or '—'),
             '- 风格：%s' % (tone.read_text(encoding='utf-8').strip() if tone.exists() else '—'),
             '- 规范：%s' % ('已锁' if style.exists() else '未锁'), '']

    lines += ['## 计划', '']
    if pages:
        layouts = summary.get('layouts') or {}
        relations = summary.get('relations') or {}
        lines.append('- 版式：%s' % '、'.join('%s×%s' % (k, v) for k, v in sorted(layouts.items())))
        lines.append('- 关系：%s' % '、'.join('%s×%s' % (k, v) for k, v in sorted(relations.items())))
        warns = plan.get('warnings') or []
        lines.append('- 待确认：%d 条' % len(warns))
        for w in warns[:8]:
            lines.append('  - %s' % w)
    else:
        lines.append('- 还没有 `plan/plan.json`')
    lines.append('')

    lines += ['## 检查', '', '| 项 | 结果 |', '| --- | --- |']
    if lint is not None:
        e, w, i = count_issues(lint)
        lines.append('| lint | %d error / %d warn / %d info |' % (e, w, i))
    else:
        lines.append('| lint | 未运行 |')
    if visual is not None:
        e, w, i = count_issues(visual)
        lines.append('| visual QA | %d error / %d warn / %d info |' % (e, w, i))
    else:
        lines.append('| visual QA | 未运行 |')
    if inspect:
        s = inspect.get('summary') or {}
        lines.append('| inspect | %s 页 · 越界 %s · 无备注 %s |'
                     % (s.get('pages'), s.get('out_of_bounds'), s.get('pages_without_notes')))
        lines.append('| 原生对象 | 表 %s · 图 %s（数据可编辑 %s）· 形状 %s · 文本框 %s |'
                     % (s.get('tables'), s.get('charts'), s.get('charts_data_editable'),
                        s.get('native_shapes'), s.get('text_boxes')))
    else:
        lines.append('| inspect | 未运行 |')
    if fonts_md.exists():
        txt = fonts_md.read_text(encoding='utf-8')
        missing = re.findall(r'^\| [^|]+ \| MISSING \|', txt, re.M)
        lines.append('| fonts | %d 个缺失 |' % len(missing))
    else:
        lines.append('| fonts | 未检查 |')
    if a11y_md.exists():
        txt = a11y_md.read_text(encoding='utf-8')
        m = re.search(r'图片 \d+ · 缺 alt (\d+) · 表格缺表头 (\d+) · <12pt (\d+) · 无备注 (\d+)', txt)
        lines.append('| a11y | %s |' % (m.group(0) if m else '已运行'))
    else:
        lines.append('| a11y | 未运行 |')
    for label, p in (('数字一致性', numbers_md), ('叙事检查', story_md),
                     ('参考映射', refmap)):
        lines.append('| %s | %s |' % (label, '已运行' if p.exists() else '未运行'))
    if text_verify:
        txt = text_verify.read_text(encoding='utf-8')
        m = re.search(r'(\d+) 处缺失', txt)
        lines.append('| 丢字校验 | %s |' % ('%s 处缺失' % m.group(1) if m else '已运行'))
    else:
        lines.append('| 丢字校验 | 未运行 |')
    lines.append('')

    media = list((d / 'slides' / 'media').glob('*')) if (d / 'slides' / 'media').exists() else []
    template_media = list((d / 'template-assets' / 'media').glob('*')) if (d / 'template-assets' / 'media').exists() else []
    used = sum(len(p.get('images') or []) for p in pages)
    lines += ['## 素材', '', '- 计划引用图片：%d' % used,
              '- slides/media 文件：%d' % len(media),
              '- 模板可复用图片目录：%d' % len(template_media), '']
    if image_policy.get('delivery_note'):
        lines += ['## 图片交付提醒', '', image_policy['delivery_note'], '']

    lines += ['## 验收提示', '']
    checks = [
        ('摄取选择已记录', bool(intake)),
        ('表达单元与容量已检查', bool(capacity)),
        ('逐页大纲已确认', bool(outline) and outline.get('status') == 'approved'),
        ('计划存在', bool(pages)),
        ('方向/模板已定', direction.exists() or template.exists()),
        ('图片策略已记录', bool(image_policy)),
        ('代表页技术验证通过', representative.get('status') == 'passed'),
        ('代表页模板遵循度通过', not selection_template_mode(d) or template_adherence.get('status') == 'passed'),
        ('最终全套模板遵循度通过', not selection_template_mode(d) or final_template_adherence.get('status') == 'passed'),
        ('模板页面库逐页映射', not selection_template_mode(d) or template_page_map.get('status') == 'mapped'),
        ('代表页用户确认', representative_approval.get('status') == 'approved'),
        ('图片样张已确认', not image_policy.get('generate_images') or image_policy.get('batch_generation_allowed') is True),
        ('参考映射已建', refmap.exists()),
        ('设计规范已锁', style.exists()),
        ('lint 零 error', lint is not None and count_issues(lint)[0] == 0),
        ('visual QA 零 error', visual is not None and count_issues(visual)[0] == 0),
        ('inspect 无越界', bool(inspect) and (inspect.get('summary') or {}).get('out_of_bounds') == 0),
        ('丢字校验零缺失', bool(text_verify) and '0 处缺失' in text_verify.read_text(encoding='utf-8')),
        ('字体齐全', fonts_md.exists() and 'MISSING' not in fonts_md.read_text(encoding='utf-8')),
        ('真实渲染已记录', (d / 'change-notes.md').exists()),
    ]
    for name, ok in checks:
        lines.append('- [%s] %s' % ('x' if ok else ' ', name))
    lines += ['', '注意：报告只汇总可自动检查的项；内容保真和真实 PowerPoint 打开仍需人工确认。']

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))
    print('saved %s' % out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
