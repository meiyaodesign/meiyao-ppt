# -*- coding: utf-8 -*-
"""Gate a deck by stage: refuse to continue when previous artifacts are missing.

Usage:
    python3 gate.py decks/x --stage 6-demos
    python3 gate.py decks/x --all --mode standard
    python3 gate.py decks/x --all --mode deep
"""
import argparse
import json
from pathlib import Path
from workflow_state import (binding_issues, design_entry_issues, file_sha256,
                            source_fingerprint, reference_review_issues)
from workflow_profiles import get_profile

STAGES = {
    '0-visual': [('design-entry.json',)],
    '0-ingest': [('ingest', ['content.md|content.json|pptx/content.md'])],
    '1-brief': [('brief.md',), ('intake-choices.json',)],
    '2-ledger': [('content-ledger.md',), ('plan', ['script.md|plan.md', 'expression-units.md'])],
    '3-plan': [('plan', ['plan.json']), ('capacity-check.json',), ('outline-approval.json',)],
    '4-direction': [('directions', ['a', 'b', 'c']), ('direction-approved.md',), ('image-policy.json',)],
    '4-style': [('style.md',), ('tone.txt',)],
    '5-assets': [('asset-map.md',)],
    '6-demos': [('samples', ['a', 'b', 'c'])],
    '7-spec': [('design-spec.md',), ('build', ['representative.pptx', 'representative-validation.json']), ('representative-approval.json',)],
    '8-build': [('slides', ['*.html'])],
    '9-accept': [('build', ['inspect.json', 'fonts/font-report.md', 'a11y/a11y.md', 'preview/contact.png'])],
    '10-deliver': [('', ['*.pptx', 'change-notes.md', 'deck-report.md'])],
}
ORDER = list(STAGES)


def exists(root, name, parts):
    p = root / name if name else root
    if not p.exists():
        return False
    for part in parts:
        if '|' in part:
            if not any((p / q).exists() for q in part.split('|')):
                return False
        elif any(ch in part for ch in '*?[]'):
            if not list(p.glob(part)):
                return False
        elif not (p / part).exists():
            return False
    return True


def _verified_inputs(report):
    if report.get('fill_verified') is not True:
        return False
    for key in ('spec', 'template'):
        try:
            path = Path(report.get(key) or '')
            if not path.is_file() or file_sha256(path) != report.get(key + '_sha256'):
                return False
        except (OSError, TypeError, ValueError):
            return False
    return True


def final_template_adherence_issues(root):
    root = Path(root)
    selection_path = root / 'template-selection.json'
    if not selection_path.exists():
        return []
    try:
        selection = json.loads(selection_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return ['template-selection.json 无法读取；无法确认最终模板检查状态']
    if selection.get('mode') != 'template':
        return []

    report_path = root / 'build' / 'final-template-adherence.json'
    if not report_path.exists():
        return ['缺少最终全套模板遵循度检查：build/final-template-adherence.json']
    try:
        report = json.loads(report_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return ['最终模板遵循度报告无法读取；请重新运行 check_template.py --final']

    issues = []
    if report.get('status') != 'passed':
        issues.append('最终全套模板遵循度检查未通过')
    if report.get('scope') != 'final':
        issues.append('最终模板遵循度报告不是 --final scope')

    if report.get('mode') == 'ooxml-clone' and not _verified_inputs(report):
        issues.append('模板克隆未回读或清单/模板已变更，请重新构建')
    if report.get('mode') != 'ooxml-clone':
        expected_src = (root / 'slides').resolve()
        try:
            src = Path(report.get('src') or '').resolve()
        except OSError:
            src = None
        if src != expected_src:
            issues.append('最终模板遵循度报告没有绑定当前 slides 目录')
        elif report.get('src_sha256') != source_fingerprint(expected_src):
            issues.append('最终 slides 已变化；重新运行 check_template.py --final')

    try:
        pptx = Path(report.get('pptx') or '')
        if not pptx.is_absolute():
            pptx = (root / pptx).resolve()
        pptx = pptx.resolve()
    except OSError:
        pptx = None
    if pptx is None or not pptx.is_file() or not pptx.is_relative_to(root.resolve()):
        issues.append('最终模板遵循度报告绑定的交付 PPTX 不存在或不在项目目录内')
    else:
        try:
            current_pptx_sha256 = file_sha256(pptx)
        except OSError:
            current_pptx_sha256 = None
        if report.get('pptx_sha256') != current_pptx_sha256:
            issues.append('交付 PPTX 已变化；重新运行 check_template.py --final')
    return issues


def quality_score_issues(root, profile):
    if not profile:
        return []
    path = root / 'build' / 'quality-score.json'
    if not path.exists():
        return ['缺少视觉质量评分：build/quality-score.json；先运行 quality_loop.py score']
    try:
        report = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return ['视觉质量评分无法读取；重新运行 quality_loop.py score']
    issues = []
    if report.get('profile') != profile.get('profile'):
        issues.append('视觉质量评分与当前 workflow profile 不一致')
    if report.get('status') != 'ready-for-review':
        issues.append('视觉质量评分未达到 review-ready；按页面问题修订后重评')
    return issues


def _valid_ooxml_clone(root, report_name='final-template-adherence.json'):
    root = Path(root)
    report_path = root / 'build' / report_name
    if not report_path.exists():
        return False
    try:
        report = json.loads(report_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    if report.get('status') != 'passed' or report.get('mode') != 'ooxml-clone' or not _verified_inputs(report):
        return False
    try:
        pptx = Path(report.get('pptx') or '')
        if not pptx.is_absolute():
            pptx = (root / pptx).resolve()
        pptx = pptx.resolve()
        if not pptx.is_file() or not pptx.is_relative_to(root.resolve()):
            return False
        return report.get('pptx_sha256') == file_sha256(pptx)
    except OSError:
        return False


def template_diff_issues(root, src, reference='', report_name='template-diff.json'):
    selection_path = root / 'template-selection.json'
    if not selection_path.exists():
        return []
    try:
        selection = json.loads(selection_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return ['template-selection.json 无法读取；无法复核模板差异']
    if selection.get('mode') != 'template':
        return []
    clone_report = ('template-adherence.json'
                    if report_name == 'template-diff-representative.json'
                    else 'final-template-adherence.json')
    if _valid_ooxml_clone(root, clone_report):
        return []
    report_path = root / 'build' / report_name
    if not report_path.exists():
        return ['缺少模板结构相似度报告：build/template-diff.json；先运行 template_diff.py']
    try:
        report = json.loads(report_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return ['模板结构相似度报告无法读取；重新运行 template_diff.py']
    issues = []
    if report.get('status') not in ('passed', 'accepted'):
        issues.append('模板结构相似度未通过；按低分页面修订或记录明确放行理由')
    if report.get('status') == 'accepted' and not str(report.get('accept_reason') or '').strip():
        issues.append('模板差异低分放行缺少理由')
    try:
        from template_diff import binding_issues
        issues.extend(binding_issues(report, root, src, Path(reference) if reference else root / 'template/render/pages'))
    except (OSError, ValueError, SystemExit) as exc:
        issues.append('无法复核模板差异绑定：%s' % exc)
    return issues


def main(argv=None):
    ap = argparse.ArgumentParser(description='stage gate for a deck project')
    ap.add_argument('deck')
    ap.add_argument('--stage', choices=ORDER, default='')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--mode', choices=['quick', 'standard', 'deep'], default=None,
                    help='默认读取 plan/workflow-profile.json；没有记录时用 standard')
    ap.add_argument('--variants', type=int, choices=[1, 3], default=None,
                    help='默认 deep=3，其他=1；可用已有 profile 或显式参数覆盖')
    ap.add_argument('--has-template', action='store_true',
                    help='brand/template is fixed; skip A/B/C but still require direction approval')
    ap.add_argument('--lane', choices=['auto', 'full', 'lite'], default='auto',
                    help='full=完整13阶段门禁；lite=精简执行道（保留真实用户授权、代表页与硬错验收）')
    ap.add_argument('--out', default='')
    args = ap.parse_args(argv)

    root = Path(args.deck)
    profile = get_profile(root)
    mode = args.mode or profile.get('profile') or 'standard'
    lane = profile.get('lane', 'full') if args.lane == 'auto' else args.lane
    if lane == 'lite':
        return _run_lite_gate(root, mode, args.out)
    variants = args.variants if args.variants is not None else (3 if mode == 'deep' else 1)
    selection_path = root / 'template-selection.json'
    template_fixed = args.has_template
    strict_template_fixed = False
    if selection_path.exists():
        selection = json.loads(selection_path.read_text(encoding='utf-8'))
        strict_template_fixed = selection.get('mode') == 'template'
        template_fixed = template_fixed or strict_template_fixed
    upto = ORDER[-1] if args.all else (args.stage or '10-deliver')
    missing = []
    checked = []
    if ORDER.index(upto) >= ORDER.index('3-plan'):
        for issue in binding_issues(root):
            missing.append(('3-plan', (issue, [])))
    if ORDER.index(upto) >= ORDER.index('0-visual'):
        for issue in design_entry_issues(root):
            missing.append(('0-visual', (issue, [])))
    if ORDER.index(upto) >= ORDER.index('9-accept'):
        for issue in final_template_adherence_issues(root):
            missing.append(('9-accept', (issue, [])))
    if ORDER.index(upto) >= ORDER.index('7-spec'):
        for issue in quality_score_issues(root, profile):
            missing.append(('7-spec', (issue, [])))
    if strict_template_fixed and ORDER.index(upto) >= ORDER.index('7-spec'):
        for issue in template_diff_issues(root, root / 'representative', report_name='template-diff-representative.json'):
            missing.append(('7-spec', (issue, [])))
    if strict_template_fixed and ORDER.index(upto) >= ORDER.index('9-accept'):
        for issue in template_diff_issues(root, root / 'slides'):
            missing.append(('9-accept', (issue, [])))
    if ORDER.index(upto) >= ORDER.index('5-assets'):
        for issue in reference_review_issues(root):
            missing.append(('5-assets', (issue, [])))
    elif ORDER.index(upto) >= ORDER.index('4-direction'):
        for issue in reference_review_issues(root):
            missing.append(('4-direction', (issue, [])))
    for stage in ORDER[:ORDER.index(upto) + 1]:
        skip = mode == 'quick' and stage == '6-demos'
        if stage == '5-assets':
            if not (root / 'asset-map.md').exists():
                missing.append((stage, ('asset-map.md', [])))
            entry_path = root / 'design-entry.json'
            entry = json.loads(entry_path.read_text(encoding='utf-8')) if entry_path.exists() else {}
            auto_reference = entry.get('reference_policy', 'auto') == 'auto'
            checked.append((stage, 'checked (automatic built-in references)' if auto_reference
                            else 'checked (selected template or explicit original is primary reference)'))
            if auto_reference:
                rev_path = root / 'reference-review.json'
                style_anchor_ok = False
                if rev_path.exists():
                    try:
                        style_anchor_ok = json.loads(rev_path.read_text(encoding='utf-8')).get('mode') == 'style-anchor'
                    except Exception:  # noqa: BLE001
                        style_anchor_ok = False
                req_rels = ('reference-review.json',) if style_anchor_ok else ('reference-map.md', 'reference-map.json', 'reference-review.json')
                for rel in req_rels:
                    if not (root / rel).exists():
                        missing.append((stage, (rel, [])))
            continue
        if stage == '4-direction' and not skip:
            checked.append((stage, 'checked (template locked)' if template_fixed else 'checked'))
            if not (root / 'direction-approved.md').exists():
                missing.append((stage, ('direction-approved.md', [])))
            if not (root / 'image-policy.json').exists():
                missing.append((stage, ('image-policy.json', [])))
            if variants == 3 and not template_fixed:
                d = root / 'directions'
                if not (d / 'a').exists() or not (d / 'b').exists() or not (d / 'c').exists():
                    missing.append((stage, ('directions', ['a', 'b', 'c'])))
            continue
        if stage == '6-demos' and (variants == 1 or template_fixed):
            checked.append((stage, 'skipped (one version)'))
            continue
        if skip:
            checked.append((stage, 'skipped'))
            continue
        if stage == '7-spec':
            approval_outline = root / 'outline-approval.json'
            if approval_outline.exists() and json.loads(approval_outline.read_text()).get('content_sha256'):
                preflight = root / 'build/preflight.json'
                if not preflight.exists() or json.loads(preflight.read_text()).get('status') != 'ready':
                    missing.append((stage, ('build/preflight.json', ['status=ready'])))
            validation_path = root / 'build' / 'representative-validation.json'
            if validation_path.exists():
                validation = json.loads(validation_path.read_text(encoding='utf-8'))
                if validation.get('status') != 'passed':
                    missing.append((stage, ('build/representative-validation.json', ['status=passed'])))
            approval_path = root / 'representative-approval.json'
            if approval_path.exists():
                approval = json.loads(approval_path.read_text(encoding='utf-8'))
                if approval.get('status') != 'approved':
                    missing.append((stage, ('representative-approval.json', ['status=approved'])))
            if strict_template_fixed:
                adherence_path = root / 'build' / 'template-adherence.json'
                if not adherence_path.exists():
                    missing.append((stage, ('build/template-adherence.json', [])))
                else:
                    adherence = json.loads(adherence_path.read_text(encoding='utf-8'))
                    if (adherence.get('status') != 'passed' or
                            (adherence.get('mode') == 'ooxml-clone' and not _valid_ooxml_clone(root, 'template-adherence.json'))):
                        missing.append((stage, ('build/template-adherence.json', ['status=passed'])))
        if stage == '4-style' and strict_template_fixed and not _valid_ooxml_clone(root, 'template-adherence.json'):
            map_file = root / 'template/page-map.json'
            if map_file.exists() and json.loads(map_file.read_text()).get('status') != 'mapped':
                missing.append((stage, ('template/page-map.json', ['status=mapped'])))
            for rel in ('template/template-lock.json', 'template/template.css', 'template/page-map.json'):
                if not (root / rel).exists():
                    missing.append((stage, (rel, [])))
        if stage == '8-build' and strict_template_fixed and _valid_ooxml_clone(root, 'final-template-adherence.json'):
            checked.append((stage, 'skipped (ooxml-clone)'))
            continue
        for item in STAGES[stage]:
            name = item[0]
            parts = item[1] if len(item) > 1 else []
            ok = exists(root, name, parts)
            checked.append((stage, ('OK' if ok else 'MISSING') + ' ' + name + ':'
                            + ','.join(parts)))
            if not ok:
                missing.append((stage, (name, parts)))

    lines = ['# 阶段门禁 · %s（%s）' % (root, mode), '',
             '| 阶段 | 结果 |', '| --- | --- |']
    for stage, result in checked:
        lines.append('| %s | %s |' % (stage, result))
    if missing:
        lines += ['', '## 缺少', '']
        for stage, item in missing:
            lines.append('- %s：`%s%s`' % (stage, (item[0] + '/') if item[0] else '',
                                           ', '.join(item[1])))
    out = Path(args.out) if args.out else root / 'gate.md'
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))
    print('saved %s' % out)
    return 1 if missing else 0


def _run_lite_gate(root, mode, out_arg=''):
    """Lite lane gate: enforces real user approvals, representative validation, and objective deliverable checks."""
    checks = [
        ('plan', 'plan/plan.json', (root / 'plan' / 'plan.json').is_file()),
        ('outline-approval', 'outline-approval.json', (root / 'outline-approval.json').is_file()),
        ('image-policy', 'image-policy.json', (root / 'image-policy.json').is_file()),
        ('representative-pptx', 'build/representative.pptx', (root / 'build' / 'representative.pptx').is_file()),
        ('representative-approval', 'representative-approval.json', (root / 'representative-approval.json').is_file()),
        ('slides', 'slides/*.html', bool(list((root / 'slides').glob('*.html'))) if (root / 'slides').is_dir() else False),
        ('final-pptx', '*.pptx', bool([p for p in root.glob('*.pptx') if 'representative' not in p.name])),
        ('real-render', 'build/real/pages/*.png', bool(list((root / 'build' / 'real' / 'pages').glob('*.png'))) if (root / 'build' / 'real' / 'pages').is_dir() else False),
    ]
    missing = []
    lines = ['# 阶段门禁 · %s（%s / lane=lite）' % (root, mode), '',
             '| 检查项 | 产物 | 结果 |', '| --- | --- | --- |']
    for label, rel, ok in checks:
        lines.append('| %s | `%s` | %s |' % (label, rel, 'OK' if ok else 'MISSING'))
        if not ok:
            missing.append((label, rel))
    # Verify real user approval status inside approval JSONs
    for fname, field in (('outline-approval.json', 'status'), ('representative-approval.json', 'status')):
        fp = root / fname
        if fp.is_file():
            try:
                data = json.loads(fp.read_text(encoding='utf-8'))
                if data.get(field) not in ('approved', 'confirmed', 'passed'):
                    missing.append((fname, f'{field}!=approved'))
                    lines.append('| %s | `%s` | INVALID(%s) |' % (fname, field, data.get(field)))
            except Exception:
                missing.append((fname, 'invalid-json'))
    if missing:
        lines += ['', '## 缺少或未通过', '']
        for label, rel in missing:
            lines.append('- %s：`%s`' % (label, rel))
    out = Path(out_arg) if out_arg else root / 'gate.md'
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))
    print('saved %s' % out)
    return 1 if missing else 0


if __name__ == '__main__':
    raise SystemExit(main())
