#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Record user decisions that gate outline and visual production."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
from workflow_state import (load, save, digest, snapshot, prepare_ids, page_ids,
                            require_outline, ensure_policy_current, invalidate_downstream,
                            representative_issues, require_design_entry, file_sha256,
                            reference_signature, planning_signature,
                            outline_visual_page_ids)

DEPTH = ['概览易懂', '标准说明', '细化到测算规则', '深度解读全流程']


def today():
    return datetime.date.today().isoformat()


def write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def parse_pages(value, page_count=0):
    value = (value or '').strip()
    if value.lower() in ('all', '全部'):
        return ['all']
    if value.lower() in ('none', '无', '不插图'):
        return []
    pages = []
    for part in value.replace('，', ',').split(','):
        part = part.strip()
        if not part:
            continue
        if '-' in part:
            start, end = part.split('-', 1)
            pages.extend(range(int(start), int(end) + 1))
        else:
            pages.append(int(part))
    pages = sorted(set(pages))
    if any(page < 1 for page in pages):
        raise SystemExit('页码必须从 1 开始')
    if page_count and any(page > page_count for page in pages):
        raise SystemExit('页码超出大纲范围：1-%d' % page_count)
    return pages


def record_capacity(deck, status, decision, note):
    require_design_entry(deck)
    root = Path(deck)
    units = root / 'plan' / 'expression-units.md'
    plan_path = root / 'plan' / 'plan.json'
    if not units.exists():
        raise SystemExit('缺少 plan/expression-units.md；先摄取核对并划分表达单元')
    if not plan_path.exists():
        raise SystemExit('缺少 plan/plan.json；先按表达单元完成初步分页')
    if status not in ('clear', 'conflict'):
        raise SystemExit('容量状态只能是 clear 或 conflict')
    if status == 'conflict' and decision not in ('add-pages', 'appendix', 'authorize-trim', 'revise-units'):
        raise SystemExit('容量冲突时必须记录用户取舍：add-pages / appendix / authorize-trim / revise-units')
    if status == 'clear' and decision not in ('', 'none'):
        raise SystemExit('容量无冲突时不需要额外取舍')
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    payload = {
        'schema_version': 1,
        'stage': 'capacity-check',
        'confirmed_at': today(),
        'status': status,
        'decision': decision or 'none',
        'page_count': len(plan.get('pages') or []),
        'user_note': note.strip(),
        'expression_units_sha1': hashlib.sha1(units.read_bytes()).hexdigest(),
        'plan_signature': planning_signature(plan),
        'plan_sha1': hashlib.sha1(plan_path.read_bytes()).hexdigest(),
        'note': '先划分表达单元并初步分页，再判断容量；最难页试排只验证能否放下，不代替代表页设计。',
    }
    target = root / 'capacity-check.json'
    write_json(target, payload)
    print('容量检查：%s；取舍：%s' % (status, decision or 'none'))
    print(target)


def record_intake(deck, focus, audience, purpose, depth, notes, page_target="content-led", rewrite="preserve"):
    require_design_entry(deck)
    selected_focus = list(dict.fromkeys(item.strip() for item in focus if item.strip()))
    if not selected_focus:
        raise SystemExit('至少选择一个重点内容')
    if not audience.strip() or not purpose.strip() or not depth.strip():
        raise SystemExit('受众、用途和讲解深度不能为空')
    import re
    if page_target != 'content-led' and not re.fullmatch(r'[1-9]\d*(?:-[1-9]\d*)?', page_target):
        raise SystemExit('页数目标必须为 content-led、正整数或范围（如 12-16）')
    if page_target != 'content-led' and '-' in page_target and int(page_target.split('-')[0]) > int(page_target.split('-')[1]):
        raise SystemExit('页数范围起点不能大于终点')
    if rewrite not in ('preserve', 'polish', 'restructure'):
        raise SystemExit('改写权限只能是 preserve / polish / restructure')
    payload = {
        'schema_version': 2,
        'stage': 'after-ingest',
        'confirmed_at': today(),
        'focus': selected_focus,
        'audience': audience,
        'purpose': purpose,
        'depth': depth,
        'page_target': page_target,
        'rewrite_permission': rewrite,
        'notes': notes.strip(),
        'note': '只记录用户选择；摄取中的事实、数字与缺口仍以 content-ledger.md 为准。',
    }
    target = Path(deck) / 'intake-choices.json'
    write_json(target, payload)
    print('已记录摄取后选择：%s · %s · %s · %s' % (
        '、'.join(selected_focus), audience, purpose, depth))
    print(target)


VISUALS_AUTHORITY = ('user-choice', 'inherited', 'delegated')


def approve_outline(deck, visuals, pages, note, visuals_authority='user-choice', visuals_evidence=''):
    """Record the outline approval together with the user's answer about images.

    插图范围是用户决策：选「不插图」同样要留下用户原话，不能让代理从「大纲里没有
    需要配图的内容」反推。`visuals_authority` 区分本轮实际选择、继承与明确委托。
    """
    require_design_entry(deck)
    root = Path(deck)
    plan_path = root / 'plan' / 'plan.json'
    if not plan_path.exists():
        raise SystemExit('缺少 plan/plan.json；先整理逐页大纲')
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    try:
        prepare_ids(plan)
        content = snapshot(plan)
    except ValueError as exc:
        raise SystemExit(str(exc))
    page_count = len(plan.get('pages') or [])
    if not page_count:
        raise SystemExit('plan.json 没有 pages；先完成逐页大纲')
    include_visuals = visuals == 'yes'
    visual_pages = parse_pages(pages, page_count) if include_visuals else []
    if include_visuals and not visual_pages:
        raise SystemExit('选择插图时必须写明页码，整套可写 all')
    if not note.strip():
        raise SystemExit('记录大纲确认需提供用户实际确认说明 --note')
    if visuals_authority not in VISUALS_AUTHORITY:
        raise SystemExit('--visuals-authority 只能是 user-choice / inherited / delegated')
    if not visuals_evidence.strip():
        raise SystemExit('记录大纲确认需提供用户对是否插图的原话 --visuals-evidence；'
                         '「不插图」同样是决策，不得由代理从内容反推')
    previous_path = root / 'outline-approval.json'
    previous = load(previous_path) if previous_path.exists() else {}
    content_hash = digest(content)
    visual_page_ids = page_ids(plan, visual_pages)
    content_changed = bool(previous and previous.get('content_sha256') != content_hash)
    scope_changed = bool(previous and (
        bool(previous.get('include_visuals')) != include_visuals
        or outline_visual_page_ids(previous, plan) != visual_page_ids))
    if content_changed or scope_changed:
        reason = ('大纲版本更新；按页面 ID 核对图片范围、映射与代表页' if content_changed
                  else '大纲插图范围更新；重新核对图片策略、样张与代表页')
        invalidate_downstream(root, reason, capacity=content_changed, references=content_changed)
    save(plan_path, plan)
    payload = {
        'schema_version': 3,
        'content_sha256': content_hash,
        'content_snapshot': content,
        'page_ids': [p['page_id'] for p in plan['pages']],
        'visual_page_ids': visual_page_ids,
        'stage': 'outline-approval',
        'status': 'approved',
        'confirmed_at': today(),
        'page_count': page_count,
        'include_visuals': include_visuals,
        'visual_pages': visual_pages,
        'visuals_authority': visuals_authority,
        'visuals_evidence': visuals_evidence.strip(),
        'user_note': note.strip(),
        'plan_sha1': hashlib.sha1(plan_path.read_bytes()).hexdigest(),
        'note': '沿用第一步已选视觉；大纲确认只批准内容与页序，图片生成范围和策略在此后落实。',
    }
    target = root / 'outline-approval.json'
    write_json(target, payload)
    print('已确认 %d 页大纲；%s。' % (
        page_count, '插图页码：' + ','.join(map(str, visual_pages)) if visual_pages == ['all']
        else ('插图页码：' + ','.join(map(str, visual_pages)) if visual_pages else '不插图')))
    print(target)


def record_reference_review(deck, review, map_path='', note=''):
    root = Path(deck)
    require_outline(root)
    entry = require_design_entry(root)
    if entry.get('reference_policy', 'auto') in ('template', 'none'):
        raise SystemExit('当前入口不需要额外内置参考审阅；模板模式以所选模板为主参考')
    mapping_path = Path(map_path) if map_path else root / 'reference-map.json'
    review_path = Path(review)
    if not review_path.is_file():
        raise SystemExit('缺少待记录的参考审阅 JSON：' + str(review_path))
    decisions = load(review_path)
    # Fast-path: single contact-sheet wall global style-anchor review (no per-page map or 30% quota required)
    if isinstance(decisions, dict) and decisions.get('mode') == 'style-anchor':
        if decisions.get('sheet_reviewed') is not True:
            raise SystemExit('风格锚点审阅需确认已查看选型墙大图（sheet_reviewed: true）')
        anchors = decisions.get('anchors')
        if not isinstance(anchors, list) or not anchors:
            raise SystemExit('风格锚点审阅至少需选定 1 个全局风格锚点（anchors）')
        tokens = decisions.get('design_tokens')
        summary = str(decisions.get('style_summary') or '').strip()
        if not tokens and not summary:
            raise SystemExit('风格锚点审阅需提供锁定后的 design_tokens 或 style_summary')
        payload = {
            'schema_version': 2,
            'mode': 'style-anchor',
            'status': 'reviewed',
            'sheet_reviewed': True,
            'sheet_path': str(decisions.get('sheet_path') or '').strip(),
            'anchors': anchors,
            'design_tokens': tokens if isinstance(tokens, dict) else {},
            'style_summary': summary,
            'confirmed_at': today(),
            'user_note': note.strip(),
            'note': '通过单张选型墙大图锁定全局风格锚点与 Design Tokens；单页结构按 layout-recipes.md 配方决策。',
        }
        target = root / 'reference-review.json'
        write_json(target, payload)
        print('风格锚点审阅完成：锚点 %d 个（已跳过逐页散图配额）。' % len(anchors))
        print(target)
        return payload
    if not mapping_path.is_file():
        raise SystemExit('缺少 reference-map.json 或待记录的参考审阅 JSON')
    mapping = load(mapping_path)
    plan = load(root / 'plan/plan.json')
    signature = reference_signature(plan)
    if (mapping.get('schema_version') != 2 or mapping.get('builtin_index') is not True
            or mapping.get('reference_signature') != signature):
        raise SystemExit('参考短名单不是当前计划的内置库自动检索结果；重新运行 reference_map.py')
    rows = mapping.get('pages') or []
    by_page = {row.get('page_id'): row for row in rows}
    pages = decisions.get('pages') if isinstance(decisions, dict) else None
    if not isinstance(pages, list):
        raise SystemExit('参考审阅 JSON 必须包含 pages 数组')
    recorded = {}
    references = {}
    for decision in pages:
        if not isinstance(decision, dict) or not decision.get('page_id'):
            raise SystemExit('每个参考审阅记录都必须有 page_id')
        page_id = decision['page_id']
        if page_id in recorded or page_id not in by_page:
            raise SystemExit('参考审阅页面重复或不在短名单中：' + page_id)
        status = decision.get('status')
        if status == 'used':
            source = decision.get('source') or ''
            candidate = next((ref for ref in by_page[page_id].get('refs') or []
                              if source in (ref.get('source_path'), ref.get('path'))), None)
            if candidate is None:
                raise SystemExit('参考来源不在该页短名单中：' + page_id)
            if decision.get('opened') is not True:
                raise SystemExit('必须实际打开参考原图后才能标记 used：' + page_id)
            for field in ('borrow', 'adapt', 'implementation'):
                if not str(decision.get(field) or '').strip():
                    raise SystemExit('参考迁移缺少 %s：%s' % (field, page_id))
            path = Path(candidate.get('source_path') or candidate.get('path') or '')
            if not path.is_file() or file_sha256(path) != candidate.get('sha256'):
                raise SystemExit('参考原图缺失或已改变：' + str(path))
            references[str(path)] = candidate['sha256']
        elif status == 'gap':
            for field in ('reason', 'original_approach'):
                if not str(decision.get(field) or '').strip():
                    raise SystemExit('无合适参考时必须记录 %s：%s' % (field, page_id))
        else:
            raise SystemExit('参考审阅状态只能是 used 或 gap：' + page_id)
        recorded[page_id] = decision
    expected = [page['page_id'] for page in plan.get('pages') or []]
    if set(recorded) != set(expected):
        raise SystemExit('参考审阅尚未覆盖全部页面；缺少：%s' %
                         ','.join(page_id for page_id in expected if page_id not in recorded))
    # Anti-lazy-gap guard 1: reject bulk copy-pasted boilerplate gap reasons (>=4 identical pages)
    gap_items = [recorded[pid] for pid in expected if recorded[pid].get('status') == 'gap']
    reason_counts = {}
    for g in gap_items:
        r_txt = str(g.get('reason') or '').strip()
        reason_counts[r_txt] = reason_counts.get(r_txt, 0) + 1
    for r_txt, cnt in reason_counts.items():
        if cnt >= 4:
            raise SystemExit(
                '参考审阅被拒绝：检测到 %d 页重复复制完全相同的 gap 理由（“%s...”）。'
                '严禁批量敷衍填 gap，请按各页实际页型打开参考候选图或写出针对该页的具体原因。'
                % (cnt, r_txt[:28]))
    # Anti-lazy-gap guard 2: on decks >= 6 pages with candidates available, require >= 30% used
    used_count = sum(1 for pid in expected if recorded[pid].get('status') == 'used')
    pages_with_refs = sum(1 for pid in expected if by_page[pid].get('refs'))
    if len(expected) >= 6 and pages_with_refs >= 4:
        min_used = max(3, int(len(expected) * 0.3))
        if used_count < min_used:
            raise SystemExit(
                '参考审阅被拒绝：%d 页中仅 %d 页使用了参考库（低于最低要求 %d 页 / 30%%，其余全填 gap）。'
                '请优先为封面、目录、对比、架构、总结等页型打开候选原图并借鉴其版式骨架。'
                % (len(expected), used_count, min_used))
    payload = {
        'schema_version': 1,
        'status': 'reviewed',
        'reference_signature': signature,
        'map_sha256': file_sha256(mapping_path),
        'page_ids': expected,
        'library_used': any(item.get('status') == 'used' for item in recorded.values()),
        'references': [{'path': path, 'sha256': sha} for path, sha in sorted(references.items())],
        'pages': [recorded[page_id] for page_id in expected],
        'confirmed_at': today(),
        'user_note': note.strip(),
        'note': '短名单不等于看过；used 必须基于打开原图后的结构迁移，gap 必须说明原创组织。',
    }
    target = root / 'reference-review.json'
    write_json(target, payload)
    print('参考审阅完成：%d 页；使用参考 %d 页；无匹配 %d 页。' % (
        len(expected), sum(item.get('status') == 'used' for item in recorded.values()),
        sum(item.get('status') == 'gap' for item in recorded.values())))
    print(target)
    return payload


def image_policy_markdown(payload):
    pages = payload.get('image_pages') or []
    page_text = 'all' if pages == ['all'] else (','.join(map(str, pages)) if pages else '不生成')
    sample_labels = {'pending': '待生成', 'candidate': '已生成，待确认',
                     'approved': '已确认', 'rejected': '已否定，需重做', 'not-required': '不需要'}
    return '\n'.join([
        '# 图片策略与交付提醒', '',
        '- 是否生成新图片：**%s**' % ('是' if payload.get('generate_images') else '否'),
        '- 页码范围：%s' % page_text,
        '- 模板图片策略：`%s`' % payload.get('template_image_policy'),
        '- 工具 / 视觉方向：%s' % (payload.get('tool') or '未指定'),
        '- 图片样张：**%s**' % sample_labels.get(payload.get('sample_status'), '未知'),
        '- 批量生成：**%s**' % ('允许' if payload.get('batch_generation_allowed') else '禁止，需先确认样张'),
        '', '## 交付备注', '', payload.get('delivery_note') or '', '',
    ])


def record_design_entry(deck, mode, target, authority, evidence, workflow='one-version',
                        reference_policy=None, task_type='generate'):
    """Record an actual user choice/delegation, never infer one from outline approval."""
    root = Path(deck)
    root.mkdir(parents=True, exist_ok=True)
    if mode not in ('template', 'reference', 'custom'):
        raise SystemExit('设计入口只能是 template / reference / custom')
    if reference_policy is None:
        if mode == 'template':
            reference_policy = 'template'
        else:
            wf_path = root / 'plan' / 'workflow-profile.json'
            is_lite = False
            if wf_path.is_file():
                try:
                    is_lite = str(load(wf_path).get('lane') or '').strip().lower() == 'lite'
                except Exception:  # noqa: BLE001
                    is_lite = False
            reference_policy = 'none' if is_lite else 'auto'
    if reference_policy not in ('auto', 'none', 'template'):
        raise SystemExit('参考策略只能是 auto（额外检索内置库）、none（用户明确完全原创）或 template（所选模板即主参考）')
    if task_type not in ('beautify', 'generate'):
        raise SystemExit('任务类型只能是 beautify（美化已有 PPT）或 generate（从资料生成）')
    if mode == 'template' and reference_policy == 'none':
        raise SystemExit('套用模板本身就是主参考，不能同时记录为不查参考')
    if mode != 'template' and reference_policy == 'template':
        raise SystemExit('只有套用模板入口可以使用 template 参考策略')
    if authority not in ('user-choice', 'inherited', 'delegated') or not evidence.strip():
        raise SystemExit('需记录用户实际选择、已有授权或明确委托的原话依据')
    if not target.strip() or workflow not in ('one-version', 'three-directions'):
        raise SystemExit('需写明模板/参考/方向以及一版或三版安排')
    if mode == 'template' and workflow != 'one-version':
        raise SystemExit('套用模板按一版执行，不再比较三版方向')
    selection_path = root / 'template-selection.json'
    selection = load(selection_path) if selection_path.exists() else {}
    if mode == 'template':
        if selection.get('mode') != 'template':
            raise SystemExit('先选择具体内置或外部模板，再记录套用模板入口')
        from template_selector import validate_selection, load_catalog
        validate_selection(selection, {} if selection.get('source_kind') == 'external' else load_catalog())
    elif selection.get('mode') == 'template':
        raise SystemExit('仍有套用模板选择；请按实际用户决定先切换 custom 或移除旧模板选择')
    payload = {'schema_version': 1, 'status': 'selected', 'mode': mode,
               'target': target.strip(), 'workflow': workflow, 'authority': authority,
               'reference_policy': reference_policy, 'task_type': task_type,
               'evidence': evidence.strip(), 'selected_at': today(),
               'template_selection_sha256': digest(selection) if mode == 'template' else None}
    path = root / 'design-entry.json'
    old = load(path) if path.exists() else {}
    keys = ('mode', 'target', 'workflow', 'reference_policy', 'task_type',
            'template_selection_sha256')
    if old and (old.get('status') != 'selected' or any(old.get(k) != payload[k] for k in keys)):
        reference_changed = any(old.get(k) != payload[k] for k in
                                ('mode', 'reference_policy', 'template_selection_sha256'))
        invalidate_downstream(root, '用户更换设计入口或具体方向；重新核对素材策略与代表页',
                              capacity=False, references=reference_changed)
    write_json(path, payload)
    print('已记录设计入口：%s · %s（%s）' % (mode, target, authority))
    return payload


def record_image_policy(deck, generate, pages, tool, note):
    root = Path(deck)
    generate = generate is True or generate == 'yes'
    outline_path = root / 'outline-approval.json'
    if not outline_path.exists():
        raise SystemExit('缺少 outline-approval.json；先确认逐页大纲与是否插图')
    outline = require_outline(root)
    require_design_entry(root)
    plan = load(root / 'plan/plan.json')
    selection_path = root / 'template-selection.json'
    selection = json.loads(selection_path.read_text(encoding='utf-8')) if selection_path.exists() else {}
    template = selection.get('template') or {}
    page_count = int(outline.get('page_count') or 0)
    # 大纲里的插图范围和生图策略是两个独立记录，必须一致；否则会出现
    # 「大纲写了不插图，却又按生图排页数」这种自相矛盾。
    outline_visuals = outline.get('include_visuals')
    if outline_visuals is not None and bool(outline_visuals) != bool(generate):
        raise SystemExit('大纲记录为%s，与生图策略（%s）冲突；先回大纲确认插图范围再记录图片策略'
                         % ('插图' if outline_visuals else '不插图', '生成' if generate else '不生成'))
    image_pages = parse_pages(pages, page_count) if generate else []
    if generate and not image_pages:
        raise SystemExit('生成图片时必须写明页码，整套可写 all')
    image_page_ids = page_ids(plan, image_pages) if generate else []
    if outline_visuals:
        expected_ids = outline_visual_page_ids(outline, plan)
        if image_page_ids != expected_ids:
            raise SystemExit('大纲插图范围与生图策略的页码不一致；先回大纲确认插图范围再记录图片策略')
    if generate:
        policy = 'regenerate-template-images' if template else 'generate-new-images'
        delivery_note = ('本稿图片按已确认内容重新生成或替换；图片仅作背景、主视觉或插图，'
                         '标题、正文、数据、logo 与按钮保持原生可编辑。')
    elif template:
        policy = 'reuse-template-images'
        delivery_note = ('本稿沿用所选模板的图片与视觉素材，未按本项目内容重新生成；'
                         '正式对外使用前请检查图片版权、品牌适配与是否需替换为自有素材。')
    else:
        policy = 'existing-assets-or-native-shapes'
        delivery_note = ('本稿未生成新图片，优先使用现有授权素材或原生可编辑图形；'
                         '缺少合适素材处没有用占位图填充。')
    payload = {
        'schema_version': 1,
        'stage': 'design-entry',
        'status': 'current',
        'outline_sha256': outline.get('content_sha256'),
        'image_page_ids': image_page_ids if outline.get('content_sha256') else [],
        'confirmed_at': today(),
        'generate_images': generate,
        'image_pages': image_pages,
        'tool': tool.strip(),
        'template_id': template.get('id'),
        'template_name': template.get('name'),
        'template_image_policy': policy,
        'sample_status': 'pending' if generate else 'not-required',
        'sample_pages': [],
        'sample_paths': [],
        'batch_generation_allowed': not generate,
        'outline_include_visuals': outline.get('include_visuals'),
        'outline_visual_pages': outline.get('visual_pages') or [],
        'user_note': note.strip(),
        'delivery_note': delivery_note,
    }
    target = root / 'image-policy.json'
    write_json(target, payload)
    note_target = root / 'image-policy.md'
    note_target.write_text(image_policy_markdown(payload), encoding='utf-8')
    print('图片策略：%s；%s' % (policy, delivery_note))
    print(target)
    print(note_target)
    return payload


def record_image_samples(deck, status, pages, paths, layout_checked, note):
    root = Path(deck)
    policy_path = root / 'image-policy.json'
    if not policy_path.exists():
        raise SystemExit('缺少 image-policy.json；先确认图片策略')
    outline, policy = ensure_policy_current(root)
    plan = load(root / 'plan/plan.json')
    if not policy.get('generate_images'):
        raise SystemExit('当前策略为不生成图片，不需要图片样张')
    if status not in ('candidate', 'approved', 'rejected'):
        raise SystemExit('样张状态只能是 candidate / approved / rejected')
    sample_pages = parse_pages(pages, len(plan['pages']))
    sample_ids = page_ids(plan, sample_pages) if outline.get('content_sha256') else []
    allowed = set(policy.get('image_page_ids') or [])
    if allowed and not set(sample_ids).issubset(allowed):
        raise SystemExit('样张页超出用户授权的生成范围')
    resolved = []
    for value in paths:
        path = Path(value)
        if not path.is_absolute():
            path = root / path
        if not path.exists():
            raise SystemExit('图片样张不存在：' + str(path))
        resolved.append(str(path.resolve()))
    if status in ('candidate', 'approved') and not resolved:
        raise SystemExit('生成或确认样张时必须提供至少一个图片文件')
    if status == 'candidate' and len(sample_pages) > 1:
        prev_samples = load(root / 'image-samples.json') if (root / 'image-samples.json').exists() else {}
        if prev_samples.get('status') != 'approved':
            print('⚠️ 首批图片样张包含 %d 页（%s）；代表页确认前应先只生成 1 张最高风险页样张，'
                  '获批后再同一轮并发批量生成其余页面，避免提前串行耗费时间。'
                  % (len(sample_pages), ','.join(map(str, sample_pages))))
    if status == 'approved' and not layout_checked:
        raise SystemExit('确认样张前必须验证裁切、主体位置和留白：--layout-checked')
    payload = {
        'schema_version': 1,
        'stage': 'image-samples',
        'outline_sha256': outline.get('content_sha256'),
        'sample_page_ids': sample_ids,
        'status': status,
        'confirmed_at': today(),
        'sample_pages': sample_pages,
        'sample_paths': resolved,
        'sample_sha256': {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in resolved},
        'layout_checked': bool(layout_checked),
        'user_note': note.strip(),
        'batch_generation_allowed': False,
    }
    write_json(root / 'image-samples.json', payload)
    policy['sample_status'] = status
    policy['sample_pages'] = sample_pages
    policy['sample_page_ids'] = sample_ids
    policy['sample_paths'] = resolved
    rep_path = root / 'representative-approval.json'
    rep = load(rep_path) if rep_path.exists() else {}
    validation_path = root / 'build/representative-validation.json'
    validation = load(validation_path) if validation_path.exists() else {}
    policy['batch_generation_allowed'] = (status == 'approved' and rep.get('status') == 'approved'
        and rep.get('outline_sha256') == outline.get('content_sha256')
        and validation.get('status') == 'passed' and not representative_issues(validation)
        and rep.get('validation_sha1') == hashlib.sha1(validation_path.read_bytes()).hexdigest())
    write_json(policy_path, policy)
    (root / 'image-policy.md').write_text(image_policy_markdown(policy), encoding='utf-8')
    print('图片样张：%s；批量生成：%s' % (status, '允许' if policy['batch_generation_allowed'] else '禁止'))
    print(root / 'image-samples.json')
    return payload


def approve_representative(deck, decision, note, sample_decision='not-needed',
                           sample_pages='', sample_paths=None, layout_checked=False):
    root = Path(deck)
    if not note.strip():
        raise SystemExit('记录代表页确认需提供用户实际确认说明 --note')
    outline = require_outline(root)
    require_design_entry(root)
    if decision not in ('approve', 'revise'):
        raise SystemExit('代表页决定只能是 approve 或 revise')
    validation_path = root / 'build' / 'representative-validation.json'
    if decision == 'approve':
        if not validation_path.exists():
            raise SystemExit('缺少 build/representative-validation.json；先验证代表页 PPTX')
        validation = json.loads(validation_path.read_text(encoding='utf-8'))
        if validation.get('status') != 'passed':
            raise SystemExit('代表页技术与可编辑性验证未通过，不能批准')
        if representative_issues(validation):
            raise SystemExit('；'.join(representative_issues(validation)))
    if decision == 'approve' and sample_decision == 'rejected':
        raise SystemExit('图片样张被否定时不能批准代表页；先重做样张再确认')
    if sample_decision in ('approved', 'rejected'):
        record_image_samples(root, sample_decision, sample_pages, sample_paths or [],
                             layout_checked, note)
    policy_path = root / 'image-policy.json'
    policy = json.loads(policy_path.read_text(encoding='utf-8')) if policy_path.exists() else {}
    if policy.get('generate_images') and sample_decision == 'not-needed':
        raise SystemExit('当前策略需要生成图片，代表页确认时必须同时确认或否定图片样张')
    payload = {
        'schema_version': 1,
        'stage': 'representative-approval',
        'outline_sha256': outline.get('content_sha256'),
        'status': 'approved' if decision == 'approve' else 'revise-requested',
        'confirmed_at': today(),
        'user_note': note.strip(),
        'validation_sha1': hashlib.sha1(validation_path.read_bytes()).hexdigest() if validation_path.exists() else None,
        'image_sample_decision': sample_decision,
        'note': '一次确认可同时覆盖代表页画面、原生可编辑性和图片样张；内部文件由代理维护。',
    }
    write_json(root / 'representative-approval.json', payload)
    if policy_path.exists():
        policy = load(policy_path)
        policy['batch_generation_allowed'] = (decision == 'approve' and
            (not policy.get('generate_images') or policy.get('sample_status') == 'approved'))
        write_json(policy_path, policy)
        (root / 'image-policy.md').write_text(image_policy_markdown(policy), encoding='utf-8')
    print('代表页：%s；图片样张：%s' % (payload['status'], sample_decision))
    print(root / 'representative-approval.json')
    return payload


def main(argv=None):
    ap = argparse.ArgumentParser(description='record intake, outline, and image decisions')
    sub = ap.add_subparsers(dest='command', required=True)
    entry = sub.add_parser('design-entry', help='记录用户选择的设计入口或已有明确授权')
    entry.add_argument('--deck', required=True)
    entry.add_argument('--mode', choices=['template', 'reference', 'custom'], required=True)
    entry.add_argument('--target', required=True, help='具体模板/参考/自定义视觉方向')
    entry.add_argument('--authority', choices=['user-choice', 'inherited', 'delegated'], required=True)
    entry.add_argument('--evidence', required=True, help='用户实际选择或委托的原话依据')
    entry.add_argument('--workflow', choices=['one-version', 'three-directions'], default='one-version')
    entry.add_argument('--reference-policy', choices=['auto', 'none', 'template'], default=None,
                       help='默认：模板=template，其他=auto；auto=额外检索内置库，none=完全原创')
    entry.add_argument('--task-type', choices=['beautify', 'generate'], default='generate',
                       help='beautify=美化已有 PPT；generate=从资料生成 PPT')
    reference = sub.add_parser('reference-review', help='record inspected references and per-page transfers')
    reference.add_argument('--deck', required=True)
    reference.add_argument('--review', required=True, help='agent-authored review JSON')
    reference.add_argument('--map', default='', help='default <deck>/reference-map.json')
    reference.add_argument('--note', default='')
    capacity = sub.add_parser('capacity', help='record capacity check after expression-unit pagination')
    capacity.add_argument('--deck', required=True)
    capacity.add_argument('--status', choices=['clear', 'conflict'], required=True)
    capacity.add_argument('--decision', choices=['none', 'add-pages', 'appendix', 'authorize-trim', 'revise-units'], default='none')
    capacity.add_argument('--note', default='')
    intake = sub.add_parser('intake', help='record choices made after source ingestion')
    intake.add_argument('--deck', required=True)
    intake.add_argument('--focus', action='append', default=[])
    intake.add_argument('--audience', required=True)
    intake.add_argument('--purpose', required=True)
    intake.add_argument('--depth', required=True)
    intake.add_argument('--notes', default='')
    intake.add_argument('--page-target', default='content-led', help='content-led、12 或 12-16')
    intake.add_argument('--rewrite', choices=['preserve', 'polish', 'restructure'], default='preserve')
    outline = sub.add_parser('outline', help='approve the page outline and visual scope')
    outline.add_argument('--deck', required=True)
    outline.add_argument('--visuals', choices=['yes', 'no'], required=True)
    outline.add_argument('--pages', default='')
    outline.add_argument('--visuals-authority', choices=['user-choice', 'inherited', 'delegated'],
                        default='user-choice', help='用户对插图的依据类型')
    outline.add_argument('--visuals-evidence', required=True,
                        help='用户对是否插图的原话；选 no 也要给')
    outline.add_argument('--note', default='')
    image = sub.add_parser('image-policy', help='record the post-template image decision')
    image.add_argument('--deck', required=True)
    image.add_argument('--generate', choices=['yes', 'no'], required=True)
    image.add_argument('--pages', default='')
    image.add_argument('--tool', default='')
    image.add_argument('--note', default='')
    samples = sub.add_parser('image-samples', help='record generated image samples before batch generation')
    samples.add_argument('--deck', required=True)
    samples.add_argument('--status', choices=['candidate', 'approved', 'rejected'], required=True)
    samples.add_argument('--pages', default='all')
    samples.add_argument('--path', action='append', default=[])
    samples.add_argument('--layout-checked', action='store_true')
    samples.add_argument('--note', default='')
    representative = sub.add_parser('representative', help='approve or revise representative pages and image samples together')
    representative.add_argument('--deck', required=True)
    representative.add_argument('--decision', choices=['approve', 'revise'], required=True)
    representative.add_argument('--note', default='')
    representative.add_argument('--sample-decision', choices=['not-needed', 'approved', 'rejected'], default='not-needed')
    representative.add_argument('--sample-pages', default='all')
    representative.add_argument('--sample-path', action='append', default=[])
    representative.add_argument('--layout-checked', action='store_true')
    args = ap.parse_args(argv)
    if args.command == 'design-entry':
        record_design_entry(args.deck, args.mode, args.target, args.authority, args.evidence,
                            args.workflow, args.reference_policy, args.task_type)
    elif args.command == 'reference-review':
        record_reference_review(args.deck, args.review, args.map, args.note)
    elif args.command == 'capacity':
        record_capacity(args.deck, args.status, args.decision, args.note)
    elif args.command == 'intake':
        record_intake(args.deck, args.focus, args.audience, args.purpose, args.depth, args.notes, args.page_target, args.rewrite)
    elif args.command == 'outline':
        approve_outline(args.deck, args.visuals, args.pages, args.note,
                        args.visuals_authority, args.visuals_evidence)
    elif args.command == 'image-policy':
        record_image_policy(args.deck, args.generate, args.pages, args.tool, args.note)
    elif args.command == 'image-samples':
        record_image_samples(args.deck, args.status, args.pages, args.path,
                             args.layout_checked, args.note)
    else:
        approve_representative(args.deck, args.decision, args.note,
                               args.sample_decision, args.sample_pages,
                               args.sample_path, args.layout_checked)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
