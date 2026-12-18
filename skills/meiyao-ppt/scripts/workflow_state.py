"""Semantic outline revisions and stable page references for deck decisions."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import uuid

# 页面里只有这些键是排版/身份信息，不参与「内容是否变化」的判定；其余一律算内容。
# 用黑名单而不是白名单：新增一个正文键（subtitle、tiles、formula……）时，
# 白名单会静默漏掉它，批准仍然有效；黑名单则让任何未登记的正文变化都触发重新确认。
LAYOUT_KEYS = frozenset({
    # 结构与身份
    'layout', 'template_slide', 'template_modules', 'template_custom',
    'template_custom_reason', 'template_shell_slide', 'no', 'page_id', 'notes',
    # 纯排版/样式：改颜色、换版式、挪位置都不该让内容批准失效
    'color', 'style', 'font', 'align', 'size', 'tone', 'accent', 'bg',
    'x', 'y', 'w', 'h', 'z', 'rotation', 'data-bg',
})

# 旧版白名单，仅用于兼容历史批准记录的迁移提示。
LEGACY_CONTENT_KEYS = ('title', 'kicker', 'lead', 'items', 'table', 'tables', 'stats',
                       'quote', 'quote_by', 'relation', 'evidence', 'source_blocks', 'content')
REFERENCE_PLAN_KEYS = LEGACY_CONTENT_KEYS + ('page_id', 'no', 'layout')


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def mark_stale(value, reason):
    now = datetime.now(timezone.utc).isoformat()
    value.setdefault('first_stale_reason', reason)
    value.setdefault('first_stale_at', now)
    value['status'] = 'stale'
    value['stale_reason'] = reason
    value['stale_at'] = now
    return value


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':')).encode()).hexdigest()


def file_sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def source_fingerprint(src):
    root = Path(src)
    h = hashlib.sha256()
    for path in sorted(p for p in root.rglob('*')
                       if p.is_file() and not {'_build', '_cache'}.intersection(p.parts)):
        h.update(path.relative_to(root).as_posix().encode('utf-8'))
        h.update(b'\0')
        h.update(file_sha256(path).encode('ascii'))
    return h.hexdigest()


def snapshot(plan):
    pages = []
    ids = set()
    numbers = set()
    for index, page in enumerate(plan.get('pages') or [], 1):
        pid = page.get('page_id')
        if not isinstance(pid, str) or not pid or pid in ids:
            raise ValueError('页面 ID 缺失或重复；保留已有 page_id，为新增页分配新 ID 后重新确认大纲')
        no = page.get('no', index)
        if no != index or no in numbers:
            raise ValueError('页码必须与当前页序一致，从 1 连续编号；page_id 不随页码改变')
        ids.add(pid)
        numbers.add(no)
        content = {key: value for key, value in page.items() if key not in LAYOUT_KEYS}
        raw_notes = page.get('notes')
        if isinstance(raw_notes, dict) and raw_notes.get('script'):
            content['script'] = raw_notes['script']
        elif isinstance(raw_notes, str) and raw_notes.strip():
            content['script'] = raw_notes.strip()
        pages.append({'page_id': pid, 'content': content})
    return {'pages': pages}


def prepare_ids(plan):
    seen = set()
    for index, page in enumerate(plan.get('pages') or [], 1):
        pid = page.get('page_id')
        if not pid:
            pid = 'p-' + uuid.uuid4().hex[:12]
            page['page_id'] = pid
        if pid in seen:
            raise ValueError('page_id 重复；复制页面时为新页分配新 ID')
        seen.add(pid)
        page['no'] = index
    return plan


def page_ids(plan, pages):
    if pages == ['all']:
        return [p['page_id'] for p in plan.get('pages') or []]
    return [plan['pages'][no - 1]['page_id'] for no in pages]


def outline_visual_page_ids(approval, plan):
    if not approval.get('include_visuals'):
        return []
    ids = approval.get('visual_page_ids')
    if ids is None:
        ids = page_ids(plan, approval.get('visual_pages') or [])
    return ids


def invalidate_downstream(deck, reason, capacity=True, references=True):
    root = Path(deck)
    for rel in ('capacity-check.json', 'reference-review.json', 'image-policy.json',
                'image-samples.json', 'representative-approval.json',
                'build/representative-validation.json', 'build/template-adherence.json',
                'build/template-diff-representative.json', 'build/template-diff.json',
                'build/final-template-adherence.json', 'template/page-map.json'):
        if rel == 'capacity-check.json' and not capacity:
            continue
        if rel == 'reference-review.json' and not references:
            continue
        path = root / rel
        if path.exists():
            value = mark_stale(load(path), reason)
            if rel in ('image-policy.json', 'image-samples.json'):
                value['batch_generation_allowed'] = False
                value['sample_status'] = 'pending-reconfirmation'
            save(path, value)


VISUALS_AUTHORITY = ('user-choice', 'inherited', 'delegated')


def visuals_issues(approval):
    """插图范围是用户决策，不是代理推断；缺依据就不算有效批准。"""
    if approval.get('include_visuals') is None:
        return ['大纲批准未记录是否插图；先向用户确认插图范围']
    authority = approval.get('visuals_authority')
    if authority not in VISUALS_AUTHORITY:
        return ['插图范围缺少用户依据类型（visuals_authority）；不能用代理推断代替']
    if not str(approval.get('visuals_evidence') or '').strip():
        return ['插图范围缺少用户原话依据（visuals_evidence）；「不插图」同样是决策，也要记录']
    return []


def outline_issues(deck, invalidate=True):
    root = Path(deck)
    approval_path = root / 'outline-approval.json'
    plan_path = root / 'plan/plan.json'
    if not approval_path.exists() or not plan_path.exists():
        return ['缺少已确认大纲或 plan/plan.json']
    approval = load(approval_path)
    plan = load(plan_path)
    try:
        current = digest(snapshot(plan))
        valid = (approval.get('status') == 'approved'
                 and current == approval.get('content_sha256'))
    except ValueError:
        valid = False
    if valid:
        return visuals_issues(approval)
    # Compatibility: old approvals bind the exact plan bytes. A layout change
    # requires one migration approval; never silently approve changed content.
    if (not approval.get('content_sha256') and approval.get('status') == 'approved'
            and approval.get('plan_sha1') == hashlib.sha1(plan_path.read_bytes()).hexdigest()):
        return visuals_issues(approval)
    reason = '页数、页序或大纲内容已变化（或旧批准无法验证）；请展示差异并重新确认大纲'
    if invalidate:
        mark_stale(approval, reason)
        save(approval_path, approval)
        invalidate_downstream(root, reason)
    return [reason]


def require_outline(deck, optional=False):
    root = Path(deck)
    if optional and not any((root / p).exists() for p in ('outline-approval.json', 'intake-choices.json', 'design-entry.json')):
        return None  # Standalone low-level conversion, not a managed project.
    issues = outline_issues(root)
    if issues:
        raise SystemExit('；'.join(issues))
    return load(root / 'outline-approval.json')


def design_entry_issues(deck):
    """A selected route is separate from outline or final aesthetic approval."""
    root = Path(deck)
    path = root / 'design-entry.json'
    if not path.exists():
        return ['尚未选择设计入口：先核对自由设计或套用模板及文件用途，按实际需求记录；仅在有歧义时询问']
    entry = load(path)
    if entry.get('status') != 'selected':
        return ['设计入口已失效或待选择；不能直接进入代表页制作']
    if entry.get('mode') not in ('template', 'reference', 'custom'):
        return ['设计入口类型无效']
    if entry.get('authority') not in ('user-choice', 'inherited', 'delegated') or not str(entry.get('evidence') or '').strip():
        return ['设计入口缺少用户选择或明确委托的依据；不能用代理假设代替']
    if not str(entry.get('target') or '').strip():
        return ['设计入口缺少所选模板、参考或自定义方向']
    if entry.get('workflow') not in ('one-version', 'three-directions'):
        return ['设计入口缺少一版/三版的明确安排']
    policy = entry.get('reference_policy', 'auto')
    if policy not in ('auto', 'none', 'template'):
        return ['设计入口的参考策略无效']
    if entry['mode'] == 'template' and policy == 'none':
        return ['套用模板本身就是主参考，不能同时记录为不查参考']
    if entry['mode'] != 'template' and policy == 'template':
        return ['只有套用模板入口可以使用 template 参考策略']
    if entry.get('task_type', 'generate') not in ('beautify', 'generate'):
        return ['设计入口的任务类型无效']
    selection_path = root / 'template-selection.json'
    selection = load(selection_path) if selection_path.exists() else {}
    if entry['mode'] == 'template':
        if selection.get('mode') != 'template' or not selection.get('template'):
            return ['套用模板入口尚未选定具体 PPTX 模板']
        if entry.get('template_selection_sha256') != digest(selection):
            return ['模板选择与设计入口记录不一致；按用户实际选择重新记录入口']
    elif selection.get('mode') == 'template':
        return ['当前套用模板记录与参考/自定义入口冲突；先明确本次采用的入口']
    return []


def require_design_entry(deck, optional=False):
    root = Path(deck)
    markers = ('outline-approval.json', 'intake-choices.json', 'design-entry.json')
    # Authored representative/slides directories may be nested under build/.
    for candidate in (root, *root.parents):
        if any((candidate / name).exists() for name in markers):
            root = candidate
            break
    if optional and not any((root / p).exists() for p in
            markers):
        return None  # Standalone conversion only; no managed project decisions.
    issues = design_entry_issues(root)
    if issues:
        raise SystemExit('；'.join(issues))
    return load(root / 'design-entry.json')


def managed_root(deck):
    root = Path(deck)
    markers = ('outline-approval.json', 'intake-choices.json', 'design-entry.json')
    for candidate in (root, *root.parents):
        if any((candidate / name).exists() for name in markers):
            return candidate
    return root


def planning_signature(plan):
    pages = []
    for index, page in enumerate(plan.get('pages') or [], 1):
        pages.append({key: value for key, value in page.items() if key not in LAYOUT_KEYS}
                     | {'no': page.get('no', index)})
    return digest({'pages': pages})


def reference_signature(plan):
    pages = []
    for index, page in enumerate(plan.get('pages') or [], 1):
        pages.append({key: page[key] for key in REFERENCE_PLAN_KEYS if key in page}
                     | {'no': page.get('no', index)})
    return digest({'pages': pages})


def redesign_audit_issues(deck, invalidate=True):
    root = managed_root(deck)
    inventory_path = root / 'ingest/pptx/inventory.json'
    if not inventory_path.exists():
        return []
    audit_path = root / 'plan/redesign-audit.json'
    if not audit_path.exists():
        return ['已有 PPT 美化缺少 plan/redesign-audit.json；先盘点现状页型与问题']
    try:
        audit = load(audit_path)
        inventory = load(inventory_path)
        current = file_sha256(inventory_path)
    except (OSError, ValueError):
        return ['已有 PPT 摄取清单或现状盘点无法读取']
    issues = []
    valid = (audit.get('status') == 'reviewed'
             and audit.get('inventory_sha256') == current
             and audit.get('slide_count') == len(inventory.get('slides') or []))
    if valid and inventory.get('source_sha256'):
        valid = audit.get('source_sha256') == inventory['source_sha256']
    if valid:
        for slide in inventory.get('slides') or []:
            for image in slide.get('images') or []:
                expected = image.get('sha256')
                if not expected:
                    continue
                path = inventory_path.parent / (image.get('path') or '')
                if not path.is_file() or file_sha256(path) != expected:
                    valid = False
                    issues.append('原图媒体在盘点后缺失或改变：' + str(path))
    if valid:
        return []
    reason = '已有 PPT 现状盘点未完成或已被原文件更新；重新看页面并记录保留/调整项'
    if invalidate:
        mark_stale(audit, reason)
        save(audit_path, audit)
        invalidate_downstream(root, reason, capacity=False)
    return issues + [reason]


def reference_review_issues(deck, invalidate=True):
    root = managed_root(deck)
    issues = redesign_audit_issues(root, invalidate=invalidate)
    entry_path = root / 'design-entry.json'
    if not entry_path.exists():
        return issues
    entry = load(entry_path)
    if entry.get('reference_policy', 'auto') in ('template', 'none'):
        return issues
    map_path = root / 'reference-map.json'
    review_path = root / 'reference-review.json'
    if review_path.exists():
        try:
            review_peek = load(review_path)
        except (OSError, ValueError):
            review_peek = {}
        if review_peek.get('mode') == 'style-anchor':
            if review_peek.get('status') != 'reviewed':
                issues.append('风格锚点审阅状态无效（需 status=reviewed）')
            if review_peek.get('sheet_reviewed') is not True:
                issues.append('风格锚点审阅需确认已查看选型墙大图（sheet_reviewed=true）')
            anchors = review_peek.get('anchors')
            if not isinstance(anchors, list) or not anchors:
                issues.append('风格锚点审阅至少需选定 1 个全局风格锚点（anchors）')
            if not (review_peek.get('design_tokens') or review_peek.get('style_summary')):
                issues.append('风格锚点审阅需记录锁定后的全局 design_tokens 或 style_summary')
            return issues
    if not map_path.exists() or not review_path.exists():
        issues.append('缺少自动参考短名单或参考迁移记录；先运行 reference_map.py 并完成 reference-review')
        return issues
    try:
        mapping = load(map_path)
        review = load(review_path)
        plan = load(root / 'plan/plan.json')
        current = reference_signature(plan)
        map_hash = file_sha256(map_path)
    except (OSError, ValueError):
        issues.append('参考短名单、迁移记录或 plan.json 无法读取')
        return issues
    valid = (mapping.get('schema_version') == 2
             and mapping.get('builtin_index') is True
             and mapping.get('reference_signature') == current
             and review.get('status') == 'reviewed'
             and review.get('reference_signature') == current
             and review.get('map_sha256') == map_hash)
    if valid:
        page_ids = [page.get('page_id') for page in plan.get('pages') or []]
        valid = review.get('page_ids') == page_ids
    if valid:
        content_issues = reference_review_content_issues(mapping, review, plan)
        if content_issues:
            valid = False
            issues.extend(content_issues)
    if valid:
        for ref in review.get('references') or []:
            path = Path(ref.get('path') or '')
            if not path.is_file() or file_sha256(path) != ref.get('sha256'):
                valid = False
                issues.append('参考原图在审阅后缺失或改变：' + str(path))
                break
    if valid:
        return issues
    reason = '参考短名单或迁移记录已过期；重新检索、打开原图并记录借用与调整'
    if invalidate:
        mark_stale(review, reason)
        save(review_path, review)
        invalidate_downstream(root, reason, capacity=False)
    if not any('参考' in issue for issue in issues):
        issues.append(reason)
    return issues


def reference_review_content_issues(mapping, review, plan):
    issues = []
    expected = [page.get('page_id') for page in plan.get('pages') or []]
    pages = review.get('pages')
    if not isinstance(pages, list):
        return ['参考审阅缺少逐页 pages 记录']
    by_page = {row.get('page_id'): row for row in mapping.get('pages') or []}
    seen = []
    for decision in pages:
        if not isinstance(decision, dict) or not decision.get('page_id'):
            issues.append('参考审阅存在缺少 page_id 的记录')
            continue
        page_id = decision['page_id']
        seen.append(page_id)
        if page_id not in by_page:
            issues.append('参考审阅页面不在短名单中：' + page_id)
            continue
        status = decision.get('status')
        if status == 'used':
            source = decision.get('source') or ''
            candidates = by_page[page_id].get('refs') or []
            if not any(source in (ref.get('source_path'), ref.get('path')) for ref in candidates):
                issues.append('参考来源不在该页短名单中：' + page_id)
            if decision.get('opened') is not True:
                issues.append('参考未记录实际打开：' + page_id)
            for field in ('borrow', 'adapt', 'implementation'):
                if not str(decision.get(field) or '').strip():
                    issues.append('参考迁移缺少 %s：%s' % (field, page_id))
        elif status == 'gap':
            for field in ('reason', 'original_approach'):
                if not str(decision.get(field) or '').strip():
                    issues.append('无匹配参考缺少 %s：%s' % (field, page_id))
        else:
            issues.append('参考审阅状态无效：' + page_id)
    if seen != expected:
        issues.append('参考审阅未按当前页序覆盖全部页面')
    return issues


def require_reference_review(deck, optional=False):
    root = managed_root(deck)
    wf_path = root / 'plan' / 'workflow-profile.json'
    if wf_path.is_file():
        try:
            wf = json.loads(wf_path.read_text(encoding='utf-8'))
            if str(wf.get('lane') or '').strip().lower() == 'lite':
                return {'status': 'not-required-in-lite'}
        except Exception:  # noqa: BLE001
            pass
    if optional and not any((root / name).exists() for name in
                            ('design-entry.json', 'intake-choices.json', 'outline-approval.json')):
        return None
    require_design_entry(root)
    issues = reference_review_issues(root)
    if issues:
        raise SystemExit('；'.join(issues))
    review_path = root / 'reference-review.json'
    return load(review_path) if review_path.exists() else {'status': 'not-required'}


def ensure_policy_current(deck):
    approval = require_outline(deck)
    require_design_entry(deck)
    policy = load(Path(deck) / 'image-policy.json')
    plan = load(Path(deck) / 'plan/plan.json')
    scope_mismatch = (bool(policy.get('generate_images')) != bool(approval.get('include_visuals'))
                      or policy.get('image_page_ids') != outline_visual_page_ids(approval, plan))
    if policy.get('status') == 'stale' or (approval.get('content_sha256') and
            policy.get('outline_sha256') != approval['content_sha256']) or scope_mismatch:
        raise SystemExit('图片范围与当前大纲未对齐；按页面 ID 核对范围后重新记录图片策略')
    return approval, policy


def require_preflight(deck):
    root = Path(deck)
    path = root / 'build/preflight.json'
    if not path.exists() or load(path).get('status') != 'ready':
        raise SystemExit('任务字体与实际渲染预检未就绪；运行 doctor.py --deck <项目> --probe --strict，或记录已完成的人工渲染确认')
    report = load(path)
    from task_preflight import used_fonts
    signature = report.get('signature') or {}
    engine = signature.get('soffice')
    if not set(used_fonts(root)).issubset(set(signature.get('fonts') or [])):
        raise SystemExit('本次用到的字体不在预检记录里；重新运行任务预检')
    font_files = signature.get('font_files')
    if not isinstance(font_files, dict):
        raise SystemExit('预检记录是旧格式（按字体目录判断）；重新运行任务预检')
    # 只比对实际字体的文件时间：目录 mtime 天天在变，按目录判断会让缓存恒失效。
    for name, entries in font_files.items():
        for entry in entries:
            try:
                file, stamp = entry
            except (TypeError, ValueError):
                raise SystemExit('预检记录的字体文件格式无法识别；重新运行任务预检')
            probe = Path(str(file))
            if not probe.exists() or probe.stat().st_mtime_ns != stamp:
                raise SystemExit('字体文件 %s 已变化；重新运行任务预检' % probe.name)
    if engine and (not Path(engine).exists()
                   or Path(engine).stat().st_mtime_ns != signature.get('soffice_mtime')):
        raise SystemExit('渲染引擎已变化；重新运行任务预检')


def source_digest(folder):
    root = Path(folder)
    if not root.is_dir():
        return ''
    return digest({str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in root.rglob('*') if p.is_file()
                   and not any(part in ('_build', '_cache') for part in p.relative_to(root).parts)})


def representative_issues(validation):
    issues = []
    path = Path(validation.get('file') or '')
    if validation.get('pptx_sha256') and (not path.is_file() or
            hashlib.sha256(path.read_bytes()).hexdigest() != validation['pptx_sha256']):
        issues.append('代表页 PPTX 在验证后改变，须重新验证')
    if validation.get('source_directory') and source_digest(validation['source_directory']) != validation.get('source_sha256'):
        issues.append('代表页源文件或素材在验证后改变，须重新导出验证')
    return issues


def binding_issues(deck):
    root = Path(deck)
    issues = outline_issues(root)
    if issues:
        return issues
    approval = load(root / 'outline-approval.json')
    plan = load(root / 'plan/plan.json')
    capacity_path = root / 'capacity-check.json'
    if capacity_path.exists():
        capacity = load(capacity_path)
        if capacity.get('status') == 'stale':
            issues.append('capacity-check.json 已过期；重新检查容量')
        elif (capacity.get('plan_signature')
              and capacity.get('plan_signature') != planning_signature(plan)):
            issues.append('capacity-check.json 未绑定当前计划；重新检查容量')
    for rel in ('image-policy.json', 'representative-approval.json'):
        path = root / rel
        if path.exists():
            value = load(path)
            if value.get('status') == 'stale' or (approval.get('content_sha256') and
                    value.get('outline_sha256') != approval['content_sha256']):
                issues.append(rel + ' 未绑定当前大纲，需复核受影响内容')
            if rel == 'image-policy.json':
                scope_mismatch = (bool(value.get('generate_images')) != bool(approval.get('include_visuals'))
                                  or value.get('image_page_ids') != outline_visual_page_ids(approval, plan))
                if scope_mismatch:
                    issues.append('image-policy.json 插图范围与当前大纲冲突；重新确认图片策略')
    rep = root / 'representative-approval.json'
    validation = root / 'build/representative-validation.json'
    if rep.exists() and validation.exists():
        issues.extend(representative_issues(load(validation)))
        expected = load(rep).get('validation_sha1')
        if expected and expected != hashlib.sha1(validation.read_bytes()).hexdigest():
            issues.append('代表页验证已更新，原代表页确认失效')
    sample_path = root / 'image-samples.json'
    if sample_path.exists():
        sample = load(sample_path)
        for path, sha in (sample.get('sample_sha256') or {}).items():
            p = Path(path)
            if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != sha:
                issues.append('图片样张在批准后改变，须重新检查代表页与样张')
    return issues
