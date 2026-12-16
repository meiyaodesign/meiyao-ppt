#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unified deterministic runner for locked-text template beautify tasks (v2.1).

Routes via `ds_run.py --mode beautify` or runs directly:
    python3 beautify_runner.py --deck decks/demo --stage intake --source raw.pptx --template tpl.pptx
    python3 beautify_runner.py --deck decks/demo --stage prep [--lane lite|full]
    python3 beautify_runner.py --deck decks/demo --stage compose
    python3 beautify_runner.py --deck decks/demo --stage build [--template tpl.pptx] [--out out.pptx]
    python3 beautify_runner.py --deck decks/demo --stage rep [--pptx rep.pptx] [--rep-pages 1,3,4]
    python3 beautify_runner.py --deck decks/demo --stage check --pptx final.pptx [--visual-note "..."]
    python3 beautify_runner.py --deck decks/demo --stage deliver --pptx final.pptx [--mark-delivered]
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import build_template_catalog  # noqa: E402
import shell_compose  # noqa: E402
import stage_metrics  # noqa: E402
import workflow_state  # noqa: E402


def _load_json(path: Path, default: Any = None) -> Any:
    if path.is_file():
        return json.loads(path.read_text(encoding='utf-8'))
    return default


def _save_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return path


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_subcmd(deck: Path, stage: str, cmd: list[str], allow_rc: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True)
    ms = int((time.time() - t0) * 1000)
    if (deck / stage_metrics.METRICS_REL).is_file():
        stage_metrics.record_call(
            deck, kind='internal_subcommand', stage=stage,
            cmd=' '.join(Path(cmd[1]).name if len(cmd) > 1 and i == 1 else str(x) for i, x in enumerate(cmd[:3])),
            rc=r.returncode, duration_ms=ms,
        )
    if r.returncode not in allow_rc:
        tail = (r.stdout + '\n' + r.stderr).strip()[-1200:]
        raise RuntimeError(f'命令失败 (rc={r.returncode}): {Path(cmd[1]).name if len(cmd) > 1 else cmd[0]}\n{tail}')
    return r


def _write_stage_report(
    deck: Path,
    stage: str,
    status: str,
    completed: list[str],
    decisions_needed: list[str],
    issues: list[dict[str, Any]],
    blocked_steps: list[str],
    next_step: str,
    artifacts: list[str],
) -> dict[str, Any]:
    payload = {
        'stage': stage,
        'status': status,
        'completed': completed,
        'decisions_needed': decisions_needed,
        'issues': issues,
        'blocked_steps': blocked_steps,
        'next_step': next_step,
        'artifacts': artifacts,
    }
    _save_json(deck / 'build' / 'beautify-report.json', payload)

    lines = [f'# 美化阶段摘要（{stage} · {status}）', '']
    if completed:
        lines += ['## 已完成', ''] + [f'- {x}' for x in completed] + ['']
    if decisions_needed:
        lines += ['## 需判断', ''] + [f'- {x}' for x in decisions_needed] + ['']
    if issues:
        lines += ['## 独立问题', '']
        for item in issues:
            cat = item.get('category', '未分类')
            pg = f' [P{item["page_no"]:02d}]' if item.get('page_no') else ''
            lines.append(f'- [{cat}]{pg} {item["message"]}')
        lines.append('')
    if blocked_steps:
        lines += ['## 受阻步骤', ''] + [f'- {x}' for x in blocked_steps] + ['']
    if artifacts:
        lines += ['## 产物位置', ''] + [f'- `{a}`' for a in artifacts] + ['']
    lines.append(f'NEXT: {next_step}')

    md = '\n'.join(lines) + '\n'
    (deck / 'build' / 'beautify-report.md').write_text(md, encoding='utf-8')
    print(md)
    return payload


def _slide_table_count(sl: dict[str, Any]) -> int:
    """Support BOTH production `template_clone_fill.py inspect` int counts and list formats."""
    raw = sl.get('tables')
    if isinstance(raw, int):
        tcount = raw
    elif isinstance(raw, list):
        tcount = len(raw)
    else:
        tcount = 0
    if tcount == 0:
        for sh in (sl.get('shapes') or sl.get('slots') or []):
            if isinstance(sh, dict) and str(sh.get('type') or sh.get('kind') or '').lower() in ('table', 'table_slot'):
                tcount += 1
    return tcount


def _analyze_template_table_capacity(slots_data: dict[str, Any] | None) -> int:
    if not isinstance(slots_data, dict):
        return 0
    max_tables = 0
    for sl in slots_data.get('slides') or []:
        if isinstance(sl, dict):
            max_tables = max(max_tables, _slide_table_count(sl))
    return max_tables


def _resolve_template_pptx(deck: Path, explicit: str = '') -> Path | None:
    if explicit:
        p = Path(explicit).resolve()
        return p if p.is_file() else None
    sel = _load_json(deck / 'template-selection.json', {})
    if isinstance(sel, dict):
        rel = (sel.get('template') or {}).get('path')
        if rel:
            cand = (SKILL_ROOT / rel).resolve()
            if cand.is_file():
                return cand
            cand2 = Path(rel).resolve()
            if cand2.is_file():
                return cand2
    return None


def _template_canvas_size_arg(tpl_path: Path | None) -> str:
    """Derive matching --size WxH for build_deck.py from template aspect ratio."""
    if not tpl_path or not tpl_path.is_file():
        return '1600x900'
    try:
        from pptx import Presentation
        prs = Presentation(str(tpl_path))
        ratio = float(prs.slide_width) / float(prs.slide_height or 1)
        if abs(ratio - (4.0 / 3.0)) < 0.05:
            return '1440x1080'
        h = 900
        w = int(round(h * ratio))
        return f'{w}x{h}'
    except Exception:
        return '1600x900'


def stage_intake(
    deck: Path,
    source_pptx: str,
    template_pptx: str,
    lane: str,
    host: str,
    skip_ingest: bool = False,
) -> int:
    deck.mkdir(parents=True, exist_ok=True)
    completed: list[str] = []
    decisions: list[str] = []
    issues: list[dict[str, Any]] = []
    artifacts: list[str] = []

    if not source_pptx and not (deck / 'ingest' / 'pptx' / 'inventory.json').is_file():
        issues.append({'category': '缺少用户输入', 'message': '请提供原始 PPTX 路径 (--source)'})
    if not template_pptx and not (deck / 'template' / 'slots.json').is_file():
        issues.append({'category': '缺少用户输入', 'message': '请提供指定模板 PPTX 路径 (--template)'})
    if issues:
        _write_stage_report(
            deck, 'intake', 'BLOCKED', completed, decisions, issues,
            ['原稿摄取', '模板槽位分析', '风险预判'],
            f'补齐缺失参数后运行: python3 {HERE / "beautify_runner.py"} --deck {deck} --stage intake --source <原稿.pptx> --template <模板.pptx>',
            artifacts,
        )
        return 3

    stage_metrics.init_task(deck, host=host, lane=lane, task_type='beautify')

    inv_path = deck / 'ingest' / 'pptx' / 'inventory.json'
    if not skip_ingest and source_pptx:
        src = Path(source_pptx).resolve()
        if not src.is_file():
            issues.append({'category': '缺少用户输入', 'message': f'原稿文件不存在：{src}'})
            _write_stage_report(deck, 'intake', 'FAIL', completed, decisions, issues, ['原稿摄取'], '请确认 --source 文件路径', artifacts)
            return 1
        _run_subcmd(deck, 'intake', [sys.executable, str(HERE / 'pptx_ingest.py'), str(src), '--out', str(deck / 'ingest' / 'pptx')])
        completed.append(f'已摄取原稿：{src.name}')

    inv = _load_json(inv_path, {})
    slides = inv.get('slides') or []
    if not slides:
        issues.append({'category': '缺少前置产物', 'message': f'未找到有效摄取清单：{inv_path}'})
        _write_stage_report(deck, 'intake', 'FAIL', completed, decisions, issues, ['风险预判'], '请检查原稿 PPTX 是否可读', artifacts)
        return 1
    artifacts.append(str(inv_path))

    audit_path = deck / 'plan' / 'redesign-audit.json'
    if not audit_path.is_file():
        _run_subcmd(deck, 'intake', [
            sys.executable, str(HERE / 'redesign_audit.py'), 'init',
            '--inventory', str(inv_path), '--out', str(audit_path),
        ])
        completed.append(f'已初始化现状盘点草稿（{len(slides)} 页）')
    else:
        completed.append('已保留现有现状盘点记录')
    artifacts.append(str(audit_path))

    slots_path = deck / 'template' / 'slots.json'
    if not skip_ingest and template_pptx:
        tpl = Path(template_pptx).resolve()
        if not tpl.is_file():
            issues.append({'category': '缺少用户输入', 'message': f'模板文件不存在：{tpl}'})
            _write_stage_report(deck, 'intake', 'FAIL', completed, decisions, issues, ['模板分析'], '请确认 --template 文件路径', artifacts)
            return 1
        slots_path.parent.mkdir(parents=True, exist_ok=True)
        _run_subcmd(deck, 'intake', [
            sys.executable, str(HERE / 'template_clone_fill.py'), 'inspect', str(tpl), '--out', str(slots_path),
        ])
        completed.append(f'已解析模板槽位：{tpl.name}')

    slots_data = _load_json(slots_path, {})
    if slots_path.is_file():
        artifacts.append(str(slots_path))
    max_tpl_tables = _analyze_template_table_capacity(slots_data)

    # Smart template capability matching (Top-2 recommended template slides per source slide)
    tpl_profile: dict[str, Any] = {}
    recommendations: list[dict[str, Any]] = []
    rec_by_page: dict[int, dict[str, Any]] = {}
    recommended_tpl_pages: list[int] = []
    tpl_resolved = Path(template_pptx).resolve() if template_pptx and Path(template_pptx).is_file() else None
    if tpl_resolved is not None:
        try:
            tpl_profile = build_template_catalog.load_or_analyze_template(tpl_resolved)
            recommendations = build_template_catalog.recommend_template_slides(slides, tpl_profile, top_k=2)
            for rec in recommendations:
                rec_by_page[int(rec['source_page_no'])] = rec
                for m in rec.get('top_matches') or []:
                    sno = int(m['template_slide_no'])
                    if sno not in recommended_tpl_pages:
                        recommended_tpl_pages.append(sno)
            recommended_tpl_pages.sort()
            completed.append(
                f'已完成模板能力匹配（中文字体：{tpl_profile.get("cjk_heavy_font", "")} / '
                f'{tpl_profile.get("cjk_body_font", "")}；推荐候选模板页：{recommended_tpl_pages}）'
            )
        except Exception as exc:
            decisions.append(f'模板能力匹配跳过（{exc}），可人工参照 slots.json 选择模板页')

    # Auto-build source contact sheet + recommended-template contact sheet (uses instant builtin previews!)
    source_sheet_dir = ''
    template_sheet_dir = ''
    if not skip_ingest:
        src_resolved = Path(source_pptx).resolve() if source_pptx and Path(source_pptx).is_file() else None
        if src_resolved is not None:
            try:
                src_real = deck / 'build' / 'source-real'
                r_src = _run_subcmd(
                    deck, 'intake',
                    [sys.executable, str(HERE / 'real_render.py'), str(src_resolved), '--out', str(src_real)],
                    allow_rc=(0, 2),
                )
                if r_src.returncode == 0:
                    src_pngs = sorted((src_real / 'pages').glob('*.png'))
                    if src_pngs:
                        s_dir = deck / 'build' / 'source-sheets'
                        _run_subcmd(deck, 'intake', [
                            sys.executable, str(HERE / 'contact_sheet.py'),
                            *[str(p) for p in src_pngs], '--out', str(s_dir), '--cols', '3', '--rows', '2',
                        ])
                        source_sheet_dir = str(s_dir)
                        artifacts.append(source_sheet_dir)
                        completed.append(f'已自动生成原稿拼图：{s_dir}')
            except Exception:
                pass

        if tpl_resolved is not None and recommended_tpl_pages:
            try:
                tid, builtin_previews = build_template_catalog.find_builtin_template_previews(tpl_resolved)
                sel_imgs: list[Path] = []
                sel_labels: list[str] = []
                sel_nums: list[int] = []
                if builtin_previews:
                    for sno in recommended_tpl_pages:
                        if sno in builtin_previews:
                            sel_imgs.append(builtin_previews[sno])
                            sel_nums.append(sno)
                            sel_labels.append(f'{tid or "T"}-P{sno:02d}')
                else:
                    # User-supplied template: render ONLY the recommended pages on demand
                    tpl_real = deck / 'build' / 'template-real'
                    pages_csv = ','.join(str(x) for x in recommended_tpl_pages)
                    r_tpl = _run_subcmd(
                        deck, 'intake',
                        [
                            sys.executable, str(HERE / 'real_render.py'), str(tpl_resolved),
                            '--out', str(tpl_real), '--pages', pages_csv,
                        ],
                        allow_rc=(0, 2),
                    )
                    if r_tpl.returncode == 0:
                        for sno in recommended_tpl_pages:
                            cand = tpl_real / 'pages' / f'p{sno}.png'
                            if not cand.is_file():
                                cand = tpl_real / 'pages' / f'p{sno:02d}.png'
                            if cand.is_file():
                                sel_imgs.append(cand)
                                sel_nums.append(sno)
                                sel_labels.append(f'TPL-P{sno:02d}')
                if sel_imgs:
                    t_dir = deck / 'build' / 'template-sheets'
                    _run_subcmd(deck, 'intake', [
                        sys.executable, str(HERE / 'contact_sheet.py'),
                        *[str(p) for p in sel_imgs],
                        '--out', str(t_dir),
                        '--cols', '3', '--rows', '3',
                        '--page-numbers', ','.join(str(x) for x in sel_nums),
                        '--labels', ','.join(sel_labels),
                    ])
                    template_sheet_dir = str(t_dir)
                    artifacts.append(template_sheet_dir)
                    completed.append(
                        f'已秒级生成推荐模板页精选拼图（仅 {len(sel_imgs)} 页，无需全量渲染模板）：{t_dir}'
                    )
            except Exception:
                pass

    risk_rows = []
    for sl in slides:
        no = int(sl.get('no', 0))
        tables = sl.get('tables') or []
        images = sl.get('images') or []
        row_risks = []
        if len(tables) >= 2 and max_tpl_tables < len(tables):
            decisions.append(
                f'第 {no} 页包含 {len(tables)} 张原生表格，模板单页最多提供 {max_tpl_tables} 个表格槽位；'
                '建议保留模板页眉与底纹，登记为定制页重排内容区'
            )
            row_risks.append('multi_table_slot_mismatch')
        elif len(tables) >= 1 and len(images) >= 1:
            decisions.append(
                f'第 {no} 页同时包含 {len(tables)} 张原生表格与 {len(images)} 张图片对象，'
                '请人工核对图片是否为表格截图/证据图以及拟映射模板页容量是否足够'
            )
            row_risks.append('table_plus_image_review')
        if len(images) >= 3:
            decisions.append(f'第 {no} 页包含 {len(images)} 张原始截图，需核对每张图与文字的对应关系及展示比例')
            row_risks.append('multi_image_mapping')
        rec_entry = rec_by_page.get(no) or {}
        top_matches = rec_entry.get('top_matches') or []
        risk_rows.append({
            'page_no': no,
            'table_count': len(tables),
            'image_count': len(images),
            'risks': row_risks,
            'recommended_mode': 'custom_html' if 'multi_table_slot_mismatch' in row_risks else ('clone' if lane == 'lite' else 'html'),
            'top_template_matches': top_matches,
        })

    intake_summary_path = deck / 'build' / 'beautify-intake-summary.json'
    _save_json(intake_summary_path, {
        'slide_count': len(slides),
        'lane': lane,
        'max_template_tables': max_tpl_tables,
        'template_cjk_heavy_font': tpl_profile.get('cjk_heavy_font', ''),
        'template_cjk_body_font': tpl_profile.get('cjk_body_font', ''),
        'recommended_template_pages': recommended_tpl_pages,
        'source_sheets_dir': source_sheet_dir,
        'template_sheets_dir': template_sheet_dir,
        'pages': risk_rows,
    })
    artifacts.append(str(intake_summary_path))
    completed.append(f'已完成 {len(slides)} 页结构与模板风险预判')

    _write_stage_report(
        deck, 'intake', 'WAIT_CONFIRM_1', completed, decisions, issues,
        ['正式模板映射与页面骨架等待第 1 次确认（大纲、页序、原文保护与图片策略）'],
        f'向用户提交 {len(slides)} 页结构、风险提示与图片策略完成第 1 次确认后，写入 plan/plan.json 并运行 --stage prep',
        artifacts,
    )
    return 2


def stage_prep(
    deck: Path,
    lane: str,
    skip_doctor: bool = False,
) -> int:
    completed: list[str] = []
    decisions: list[str] = []
    issues: list[dict[str, Any]] = []
    artifacts: list[str] = []

    inv_path = deck / 'ingest' / 'pptx' / 'inventory.json'
    inv = _load_json(inv_path)
    plan = _load_json(deck / 'plan' / 'plan.json')
    slots_data = _load_json(deck / 'template' / 'slots.json', {})
    audit = _load_json(deck / 'plan' / 'redesign-audit.json')
    policy = _load_json(deck / 'image-policy.json')
    approval = _load_json(deck / 'outline-approval.json')

    if not isinstance(inv, dict) or not inv.get('slides'):
        issues.append({'category': '缺少前置产物', 'message': '缺少原稿摄取清单 ingest/pptx/inventory.json，请先运行 --stage intake'})
    if not isinstance(plan, dict) or not plan.get('pages'):
        issues.append({'category': '缺少用户输入', 'message': '缺少已确认的 plan/plan.json（含每页 page_id、页序与锁定原文）'})

    if issues:
        _write_stage_report(
            deck, 'prep', 'BLOCKED', completed, decisions, issues,
            ['模板映射校验', '图片范围校验', 'HTML 骨架生成'],
            '补齐上述前置产物后重跑 --stage prep',
            artifacts,
        )
        return 3

    source_slides = inv['slides']
    plan_pages = plan['pages']
    max_tpl_tables = _analyze_template_table_capacity(slots_data)

    if len(plan_pages) != len(source_slides):
        issues.append({
            'category': '需要设计判断',
            'message': f'锁原文/锁页序美化页数不一致：原稿 {len(source_slides)} 页，plan.json 为 {len(plan_pages)} 页；若确需拆页请先重新确认大纲',
        })

    seen_ids: set[str] = set()
    plan_by_no: dict[int, dict[str, Any]] = {}
    for idx, pg in enumerate(plan_pages, start=1):
        pno = int(pg.get('no') or pg.get('page_no') or idx)
        pid = str(pg.get('page_id') or '').strip()
        if not pid:
            issues.append({'category': '缺少前置产物', 'page_no': pno, 'message': f'第 {pno} 页缺少稳定 page_id'})
        elif pid in seen_ids:
            issues.append({'category': '缺少前置产物', 'page_no': pno, 'message': f'page_id 重复：{pid}'})
        else:
            seen_ids.add(pid)
        plan_by_no[pno] = pg

        is_custom = bool(pg.get('template_custom'))
        reason = str(pg.get('template_custom_reason') or '').strip()
        if is_custom and not reason:
            issues.append({
                'category': '需要设计判断',
                'page_no': pno,
                'message': f'第 {pno} 页声明了 template_custom=true 但缺少 template_custom_reason（不能仅靠补标记绕过模板匹配）',
            })

    for sl in source_slides:
        no = int(sl.get('no', 0))
        tables = sl.get('tables') or []
        pg = plan_by_no.get(no)
        if pg and len(tables) >= 2 and max_tpl_tables < len(tables) and not pg.get('template_custom'):
            issues.append({
                'category': '需要设计判断',
                'page_no': no,
                'message': f'第 {no} 页有 {len(tables)} 张原生表格，模板单页最多 {max_tpl_tables} 个表格槽位；请先在 plan.json 中将该页登记为 template_custom=true 并写明理由',
            })

    # Audit binding & completeness check (catches ingest/audit sha256 mismatch in prep!)
    if isinstance(audit, dict) and audit.get('slides'):
        if audit.get('inventory_sha256') and audit['inventory_sha256'] != _file_sha256(inv_path):
            issues.append({'category': '缺少前置产物', 'message': 'plan/redesign-audit.json 与当前 ingest/pptx/inventory.json 哈希不一致，请重新盘点'})
        if inv.get('source_sha256') and audit.get('source_sha256') and audit['source_sha256'] != inv['source_sha256']:
            issues.append({'category': '缺少前置产物', 'message': 'plan/redesign-audit.json 与原稿 PPTX 哈希不一致，请重新盘点'})
        unchecked = [int(r.get('source_slide_no', 0)) for r in audit['slides'] if r.get('visual_checked') is not True]
        no_type = [int(r.get('source_slide_no', 0)) for r in audit['slides'] if not str(r.get('current_type') or '').strip()]
        if unchecked:
            issues.append({'category': '需要设计判断', 'message': f'现状盘点尚未完成看图确认的页码：{unchecked}'})
        if no_type:
            issues.append({'category': '需要设计判断', 'message': f'现状盘点缺少 current_type 的页码：{no_type}'})

    if isinstance(policy, dict):
        if policy.get('status') == 'stale':
            issues.append({'category': '缺少用户输入', 'message': 'image-policy.json 已过期 (stale)，请重新确认图片策略'})
        scoped_ids = (
            policy.get('image_page_ids')
            if policy.get('image_page_ids') is not None
            else (policy.get('allowed_page_ids') or policy.get('generate_page_ids') or [])
        )
        unknown_ids = [pid for pid in scoped_ids if pid not in seen_ids]
        if unknown_ids:
            issues.append({
                'category': '缺少用户输入',
                'message': f'image-policy.json 中的 page_id 与当前大纲错位：{unknown_ids}；请按实际范围重新确认',
            })
        if isinstance(approval, dict):
            if approval.get('content_sha256') and policy.get('outline_sha256') and policy.get('outline_sha256') != approval.get('content_sha256'):
                issues.append({'category': '缺少用户输入', 'message': 'image-policy.json 未绑定当前大纲哈希，需重新确认图片策略'})
            if 'generate_images' in policy and 'include_visuals' in approval:
                if bool(policy.get('generate_images')) != bool(approval.get('include_visuals')):
                    issues.append({'category': '缺少用户输入', 'message': 'image-policy.json 的 generate_images 与大纲确认 include_visuals 冲突，禁止擅自生图'})
            try:
                expected_visual_ids = workflow_state.outline_visual_page_ids(approval, plan)
                if policy.get('image_page_ids') is not None and policy.get('image_page_ids') != expected_visual_ids:
                    issues.append({
                        'category': '缺少用户输入',
                        'message': f'image-policy.json 的 image_page_ids ({policy.get("image_page_ids")}) 与大纲授权范围 ({expected_visual_ids}) 不一致',
                    })
            except Exception:
                pass
        for key in ('sample_image', 'cover_sample', 'approved_sample'):
            raw_p = policy.get(key)
            if raw_p:
                resolved = shell_compose.resolve_asset_path(deck, str(raw_p))
                if not resolved.is_file():
                    issues.append({
                        'category': '缺少前置产物',
                        'message': f'image-policy.json 的 {key} 指向不存在文件：{resolved}（原始值：{raw_p}）',
                    })

    if not skip_doctor and not (deck / 'build' / 'preflight.json').is_file():
        try:
            _run_subcmd(deck, 'prep', [sys.executable, str(HERE / 'doctor.py'), '--deck', str(deck), '--probe', '--strict'])
            completed.append('环境与字体预检通过')
        except RuntimeError as exc:
            issues.append({'category': '命令或环境错误', 'message': str(exc)})

    if issues:
        _write_stage_report(
            deck, 'prep', 'FAIL', completed, decisions, issues,
            ['HTML 外壳与内容片段初始化', '模板回填规格草稿生成'],
            '一次修复上方全部独立问题后重跑 --stage prep',
            artifacts,
        )
        return 1

    shell_res = shell_compose.init_shells(deck, lane=lane)
    completed.append(
        f'已生成 {shell_res["total_shells"]} 页 HTML 合法外壳'
        f'（新建片段 {len(shell_res["created_fragments"])}，保留已有片段 {len(shell_res["preserved_fragments"])}）'
    )
    artifacts.append(shell_res['manifest_path'])
    if shell_res['shell_changed_pages']:
        decisions.append(f'以下页面外壳结构变化，请复核视觉：{shell_res["shell_changed_pages"]}')

    if lane == 'lite':
        draft_spec = deck / 'build' / 'fill-spec.draft.json'
        slides_spec = []
        for idx, pg in enumerate(plan_pages, start=1):
            pno = int(pg.get('no') or pg.get('page_no') or idx)
            pid = str(pg.get('page_id') or f'p{pno:02d}')
            if shell_compose._needs_html_shell(pg, lane):
                slides_spec.append({
                    'page_id': pid,
                    'page_no': pno,
                    'mode': 'external_slide',
                    'custom_html': f'custom_html/{pno:02d}.html',
                    'fragment': f'content/{pid}.fragment.html',
                })
            else:
                slides_spec.append({
                    'page_id': pid,
                    'page_no': pno,
                    'mode': 'clone',
                    'template_slide': pg.get('template_slide'),
                })
        _save_json(draft_spec, {'schema_version': 1, 'lane': 'lite', 'slides': slides_spec})
        artifacts.append(str(draft_spec))
        completed.append('已生成混编回填规格草稿 build/fill-spec.draft.json')

    _write_stage_report(
        deck, 'prep', 'OK', completed, decisions, [], [],
        '仅编辑 content/<page_id>.fragment.html（或原生克隆 fill-spec.json），完成后运行 --stage build 或 --stage rep',
        artifacts,
    )
    return 0


def _stage_isolated_html_dir(deck: Path, manifest: dict[str, Any], only_pages: list[int], staging_dir: Path) -> Path:
    """Create a clean HTML staging dir containing ONLY the requested page numbers + style.css + media (Group 2 fix)."""
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)

    src_dir = deck / (manifest.get('out_dir_rel') or 'slides')
    style_css = src_dir / 'style.css'
    if style_css.is_file():
        shutil.copy2(style_css, staging_dir / 'style.css')
    # Link/copy sibling media or assets if present so relative image URLs resolve cleanly
    for sub_name in ('media', 'assets'):
        cand = src_dir / sub_name
        if cand.is_dir():
            (staging_dir / sub_name).symlink_to(cand.resolve())

    wanted_set = set(only_pages)
    copied = 0
    for entry in sorted(manifest.get('entries') or [], key=lambda e: int(e['page_no'])):
        pno = int(entry['page_no'])
        if pno in wanted_set:
            src_html = deck / entry['output_rel']
            if not src_html.is_file():
                raise RuntimeError(f'缺少已合成代表页 HTML：{src_html}')
            shutil.copy2(src_html, staging_dir / f'{pno:02d}.html')
            copied += 1
    if copied != len(wanted_set):
        raise RuntimeError(f'代表页 HTML 数量不足：请求 {sorted(wanted_set)}，实际找到 {copied} 页')
    return staging_dir


def _build_mixed_external_pptx(
    deck: Path,
    spec_path: Path,
    tpl_path: Path,
    manifest: dict[str, Any] | None,
) -> tuple[Path, list[str]]:
    """Rebuild external_slide custom PPTX from current composed custom_html fragments (Group 1 fix!)."""
    notes: list[str] = []
    spec = _load_json(spec_path, {})
    slides_list = spec.get('slides') or []
    ext_entries = [s for s in slides_list if isinstance(s, dict) and s.get('external_slide')]
    if not ext_entries:
        return spec_path, notes

    if not isinstance(manifest, dict) or not manifest.get('entries'):
        # No HTML shells managed by us -> verify external PPTX files exist
        for s in ext_entries:
            ext = s['external_slide']
            ref = ext if isinstance(ext, str) else (ext.get('pptx') or '')
            cand = (spec_path.parent / ref).resolve() if not Path(ref).is_absolute() else Path(ref)
            if not cand.is_file():
                raise RuntimeError(f'fill-spec 引用的外部定制页 PPTX 不存在：{cand}')
        return spec_path, notes

    # Collect target external PPTX paths referenced by fill-spec
    ext_targets: set[Path] = set()
    for s in ext_entries:
        ext = s['external_slide']
        ref = ext if isinstance(ext, str) else (ext.get('pptx') or '')
        if ref:
            cand = Path(ref) if Path(ref).is_absolute() else (spec_path.parent / ref).resolve()
            ext_targets.add(cand)

    custom_dir = deck / (manifest.get('out_dir_rel') or 'custom_html')
    if not custom_dir.is_dir() or not list(custom_dir.glob('*.html')):
        raise RuntimeError(f'混编定制页 HTML 目录为空：{custom_dir}')

    size_arg = _template_canvas_size_arg(tpl_path)
    primary_ext = next(iter(ext_targets)) if ext_targets else (deck / 'build' / 'custom-pages.pptx')
    primary_ext.parent.mkdir(parents=True, exist_ok=True)

    # Rebuild external custom PPTX freshly from current composed HTML fragments,
    # matching the exact physical EMU dimensions of tpl_path while enforcing project approvals!
    _run_subcmd(deck, 'build', [
        sys.executable, str(HERE / 'build_deck.py'),
        '--src', str(custom_dir), '--out', str(primary_ext),
        '--size', size_arg, '--mixed-custom-for', str(tpl_path),
    ])
    notes.append(f'已从当前定制页片段重建混编外部 PPTX：{primary_ext.name}（物理尺寸与模板一致，画布 {size_arg}）')

    # If multiple distinct relative paths were referenced, sync them too
    for extra in ext_targets:
        if extra != primary_ext:
            extra.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(primary_ext, extra)
    return spec_path, notes


def stage_build(
    deck: Path,
    lane: str,
    template_pptx: str = '',
    out_pptx: str = '',
    fill_spec: str = '',
    pages_filter: str = '',
    accept_shell_rebuild: bool = False,
) -> tuple[int, Path | None]:
    """Unified build entry: composes shells, rebuilds mixed external PPTX from current fragments, isolates rep subsets."""
    completed: list[str] = []
    issues: list[dict[str, Any]] = []
    artifacts: list[str] = []

    only = [int(x.strip()) for x in pages_filter.split(',') if x.strip().isdigit()] if pages_filter.strip() else None

    # 1. Always compose HTML shells first if manifest exists
    manifest_path = deck / shell_compose.MANIFEST_REL
    manifest = _load_json(manifest_path)
    if isinstance(manifest, dict) and manifest.get('entries'):
        comp = shell_compose.compose_shells(deck, only_pages=only, accept_shell_rebuild=accept_shell_rebuild)
        if comp['status'] != 'ok':
            for t in comp['tampered']:
                issues.append({
                    'category': '命令或环境错误',
                    'page_no': t['page_no'],
                    'message': f'合成文件 {t["output_rel"]} 被直接修改，已停止以免覆盖！请迁入 {t["fragment_rel"]}',
                })
            for fe in comp['fragment_errors']:
                issues.append({'category': '需要设计判断', 'message': fe})
            _write_stage_report(deck, 'build', 'FAIL', completed, [], issues, ['PPTX 构建'], '修复外壳/片段错误后重跑 --stage build', artifacts)
            return 1, None
        completed.append(f'已合成 {len(comp["composed"])} 页 HTML 与 style.css')
        manifest = _load_json(manifest_path)

    tpl_path = _resolve_template_pptx(deck, template_pptx)
    target_out = Path(out_pptx).resolve() if out_pptx else (deck / 'build' / f'{deck.name}.pptx')
    target_out.parent.mkdir(parents=True, exist_ok=True)

    spec_path = Path(fill_spec).resolve() if fill_spec else (deck / 'fill-spec.json')
    if not spec_path.is_file() and (deck / 'template' / 'fill-spec.json').is_file():
        spec_path = deck / 'template' / 'fill-spec.json'
    if not spec_path.is_file() and (deck / 'plan' / 'fill-spec.json').is_file():
        spec_path = deck / 'plan' / 'fill-spec.json'

    try:
        if lane == 'lite' and spec_path.is_file():
            if not tpl_path:
                raise RuntimeError('混编克隆构建缺少模板 PPTX；请传 --template 或配置 template-selection.json')
            # Group 1 fix: ALWAYS rebuild external_slide custom PPTX from current fragments before merging!
            spec_to_use, ext_notes = _build_mixed_external_pptx(deck, spec_path, tpl_path, manifest)
            completed.extend(ext_notes)
            # If pages_filter requested on lite fill-spec, filter slides into a runtime subset spec
            if only:
                spec_data = _load_json(spec_to_use, {})
                all_slides = spec_data.get('slides') or []
                subset_slides = [all_slides[p - 1] for p in only if 1 <= p <= len(all_slides)]
                sub_spec_path = deck / 'build' / 'rep-fill-spec.json'
                _save_json(sub_spec_path, {**spec_data, 'slides': subset_slides})
                spec_to_use = sub_spec_path
            cmd = [
                sys.executable, str(HERE / 'template_clone_fill.py'), 'build',
                str(tpl_path), '--spec', str(spec_to_use), '--out', str(target_out),
            ]
            _run_subcmd(deck, 'build', cmd)
            completed.append(f'已通过原生克隆/混编引擎构建：{target_out.name}')
        else:
            # Group 2 fix: When building a page subset (e.g. rep-pages 1,3,4), stage ONLY selected HTMLs!
            if only and isinstance(manifest, dict) and manifest.get('entries'):
                src_dir = _stage_isolated_html_dir(deck, manifest, only, deck / 'build' / 'rep-src')
            else:
                src_dir = deck / (manifest.get('out_dir_rel') if isinstance(manifest, dict) and manifest.get('out_dir_rel') else 'slides')
            if not src_dir.is_dir() or not list(src_dir.glob('*.html')):
                raise RuntimeError(f'未找到可构建的 HTML 目录：{src_dir}')
            cmd = [sys.executable, str(HERE / 'build_deck.py'), '--src', str(src_dir), '--out', str(target_out)]
            if tpl_path:
                cmd += ['--template', str(tpl_path)]
            _run_subcmd(deck, 'build', cmd)
            completed.append(f'已通过 build_deck.py 构建：{target_out.name}')
    except RuntimeError as exc:
        issues.append({'category': '命令或环境错误', 'message': str(exc)})
        _write_stage_report(deck, 'build', 'FAIL', completed, [], issues, ['PPTX 构建'], '修复上方构建错误后重跑 --stage build', artifacts)
        return 1, None

    artifacts.append(str(target_out))
    _write_stage_report(
        deck, 'build', 'OK', completed, [], [], [],
        f'已生成 {target_out}，请运行 --stage rep 或 --stage check --pptx {target_out}',
        artifacts,
    )
    return 0, target_out


# --- Group 4: Strict text, entity-number binding, smart table matching & audit-aware image check ---

_PUNCT_RE = re.compile(r'[\s,，。；;：:、!！?？|/·—–\-()（）【】\[\]{}“”"\'‘’<>《》]+')
_ENTITY_NUM_RE = re.compile(
    r'([\u4e00-\u9fffA-Za-z]{2,12})\s*[:：]?\s*(-?\d[\d,]*(?:\.\d+)?(?:\s*(?:%|万元|亿元|元|个|家|项|条|次|倍|km|GB|TB|MB))?)'
)
_NUM_TOKEN_RE = re.compile(r'(?<![A-Za-z0-9_])-?\d[\d,]*(?:\.\d+)?%?')


def _norm_strict(s: str) -> str:
    s = unicodedata.normalize('NFKC', s or '')
    return re.sub(r'\s+', '', s).strip().lower()


def _extract_tokens(s: str) -> list[str]:
    s = unicodedata.normalize('NFKC', s or '')
    s = re.sub(r'(?<=\d),(?=\d)', '', s)
    return [tok.lower() for tok in re.findall(r'[\u4e00-\u9fff]+|[a-z0-9]+(?:\.[0-9]+)?%?', s, re.IGNORECASE)]


def _extract_entity_num_pairs(s: str) -> list[tuple[str, str]]:
    s = unicodedata.normalize('NFKC', s or '')
    s = re.sub(r'(?<=\d),(?=\d)', '', s)
    pairs = []
    for ent, num in _ENTITY_NUM_RE.findall(s):
        ent_n = ent.strip().lower()
        num_n = re.sub(r'\s+', '', num).lower()
        pairs.append((ent_n, num_n))
    return pairs


def _extract_numbers(s: str) -> list[str]:
    s = unicodedata.normalize('NFKC', s or '')
    s = re.sub(r'(?<=\d),(?=\d)', '', s)
    return [m.lower() for m in _NUM_TOKEN_RE.findall(s)]


def _walk_shapes(shapes):
    for sh in shapes:
        if getattr(sh, 'shape_type', None) is not None and str(sh.shape_type).startswith('GROUP'):
            try:
                yield from _walk_shapes(sh.shapes)
            except Exception:
                pass
        else:
            yield sh


def _extract_pptx_slides_detail(pptx_path: Path) -> list[dict[str, Any]]:
    from pptx import Presentation
    prs = Presentation(str(pptx_path))
    rows = []
    for idx, slide in enumerate(prs.slides, start=1):
        texts = []
        tables = []
        pic_hashes = []
        for sh in _walk_shapes(slide.shapes):
            if getattr(sh, 'has_text_frame', False):
                for p in sh.text_frame.paragraphs:
                    if p.text.strip():
                        texts.append(p.text.strip())
            if getattr(sh, 'has_table', False):
                t_rows = []
                for r in sh.table.rows:
                    t_rows.append([c.text.strip() for c in r.cells])
                tables.append(t_rows)
            if str(getattr(sh, 'shape_type', '')).startswith('PICTURE'):
                try:
                    pic_hashes.append(hashlib.sha256(sh.image.blob).hexdigest())
                except Exception:
                    pic_hashes.append('')
        rows.append({
            'no': idx,
            'text': texts,
            'tables': tables,
            'picture_count': len(pic_hashes),
            'picture_sha256s': pic_hashes,
        })
    return rows


def _table_rows_of(tbl: Any) -> list[list[str]]:
    raw_rows = tbl.get('rows') if isinstance(tbl, dict) else tbl
    if not isinstance(raw_rows, list):
        return []
    return [[str(c or '').strip() for c in (row or [])] for row in raw_rows]


def _on_canvas_source_texts(src_sl: dict[str, Any], canvas_px: list[float] | None) -> list[str]:
    """Filter out off-canvas template instruction boxes (e.g. P5 '配色方案' at left=-236.6px, right=-27px)."""
    shapes = src_sl.get('shapes') or []
    if not shapes or not canvas_px or len(canvas_px) != 2:
        return [str(x).strip() for x in (src_sl.get('text') or []) if str(x).strip()]
    cw, ch = float(canvas_px[0]), float(canvas_px[1])
    kept = []
    for sh in shapes:
        txt = str(sh.get('text') or '').strip()
        if not txt:
            continue
        left, top, width, height = sh.get('left_px'), sh.get('top_px'), sh.get('width_px'), sh.get('height_px')
        if all(isinstance(v, (int, float)) for v in (left, top, width, height)):
            if left + width <= 0 or left >= cw or top + height <= 0 or top >= ch:
                continue  # Completely outside slide canvas!
        kept.append(txt)
    return kept


def _audit_skippable_image_names(audit: dict[str, Any] | None, pno: int) -> set[str]:
    """Return image names/paths marked as decorative or authorized for replacement in redesign-audit.json."""
    if not isinstance(audit, dict):
        return set()
    skippable: set[str] = set()
    for row in audit.get('slides') or []:
        if int(row.get('source_slide_no', 0)) != pno:
            continue
        for act in row.get('image_actions') or []:
            role = str(act.get('role') or '').strip().lower()
            fit = str(act.get('fit') or '').strip().lower()
            action = str(act.get('action') or '').strip().lower()
            unchanged = act.get('content_unchanged', True)
            if (
                role in ('decoration', 'decorative', 'template-decoration', 'background', 'bg', 'logo-replace')
                or action in ('replace', 'replaced', 'remove', 'drop')
                or fit in ('replace', 'remove')
                or unchanged is False
            ):
                for key in ('source_name', 'source_path'):
                    val = str(act.get(key) or '').strip()
                    if val:
                        skippable.add(val)
    return skippable


def _match_best_table(s_rows: list[list[str]], act_tables: list[list[list[str]]], used: set[int]) -> int | None:
    """Match a source table to the best unused actual table by dimensions and cell overlap (Group 4 fix)."""
    s_nrows = len(s_rows)
    s_ncols = len(s_rows[0]) if s_rows else 0
    s_cells = {_norm_strict(c) for r in s_rows for c in r if _norm_strict(c)}
    best_idx = None
    best_score = (-1, -1.0)
    for idx, a_rows in enumerate(act_tables):
        if idx in used:
            continue
        a_nrows = len(a_rows)
        a_ncols = len(a_rows[0]) if a_rows else 0
        dim_exact = 1 if (a_nrows == s_nrows and a_ncols == s_ncols) else 0
        a_cells = {_norm_strict(c) for r in a_rows for c in r if _norm_strict(c)}
        overlap = len(s_cells & a_cells) / max(1, len(s_cells))
        score = (dim_exact, overlap)
        if score > best_score:
            best_score = score
            best_idx = idx
    return best_idx


def _check_slide_fidelity(
    pno: int,
    src_sl: dict[str, Any],
    act_sl: dict[str, Any],
    canvas_px: list[float] | None = None,
    audit: dict[str, Any] | None = None,
    deck_nav_nums: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    issues: list[dict[str, Any]] = []
    decisions: list[str] = []

    # 1. On-canvas non-table visible text check (filters off-canvas template notes like P5 '配色方案'!)
    src_text_lines = _on_canvas_source_texts(src_sl, canvas_px)
    src_joined = ' '.join(src_text_lines)
    act_joined = ' '.join(act_sl['text'])

    src_tokens = collections.Counter(_extract_tokens(src_joined))
    act_tokens = collections.Counter(_extract_tokens(act_joined))
    missing_tokens = [f'{tok} (缺 {needed - act_tokens[tok]} 处)' for tok, needed in src_tokens.items() if act_tokens[tok] < needed]
    if missing_tokens:
        issues.append({
            'category': '需要设计判断',
            'page_no': pno,
            'message': f'第 {pno} 页非表格正文与原稿不一致，缺失或变更项：{"、".join(missing_tokens[:8])}',
        })

    # 1b. Entity-number binding check (catches '甲公司 15 万元，乙公司 27 万元' -> '甲公司 27 万元，乙公司 15 万元'!)
    src_pairs = collections.Counter(_extract_entity_num_pairs(src_joined))
    act_pairs = collections.Counter(_extract_entity_num_pairs(act_joined))
    mismatched_pairs = [
        f'{ent}={num}' for (ent, num), needed in src_pairs.items() if act_pairs[(ent, num)] < needed
    ]
    if mismatched_pairs and not missing_tokens:
        issues.append({
            'category': '需要设计判断',
            'page_no': pno,
            'message': f'第 {pno} 页正文存在主体与数值绑定错位：{"、".join(mismatched_pairs[:6])}',
        })

    # 1c. Unauthorized added numeric facts check (catches '毛利率 15%' -> '毛利率 15% 同比增长 999%'!)
    # Allows harmless 2-digit section badges (01..09), page numbers, and year/nav numbers from cover/TOC.
    src_nums = collections.Counter(_extract_numbers(src_joined))
    act_nums = collections.Counter(_extract_numbers(act_joined))
    page_num_allow = {str(pno), f'{pno:02d}'}
    nav_allow = deck_nav_nums or set()
    extra_nums = []
    for num, count in act_nums.items():
        if re.fullmatch(r'0[1-9]', num):
            continue  # Structural section/card numbering badge (01..09)
        if num in nav_allow:
            continue  # Year / navigation chrome already present in deck cover or TOC
        allowed = src_nums[num] + (1 if num in page_num_allow else 0)
        if count > allowed:
            extra_nums.append(f'{num} (+{count - allowed})')
    if extra_nums:
        issues.append({
            'category': '需要设计判断',
            'page_no': pno,
            'message': f'第 {pno} 页检测到原稿中不存在的新增数值/业务事实（请核对或删除）：{"、".join(extra_nums[:6])}',
        })

    # 2. Smart native table matching + coordinate fidelity check (handles extra reconstructed table cleanly!)
    src_tables = [_table_rows_of(t) for t in (src_sl.get('tables') or [])]
    act_tables = act_sl.get('tables') or []
    extra_reconstructed_tables = max(0, len(act_tables) - len(src_tables))
    if src_tables:
        if len(act_tables) < len(src_tables):
            issues.append({
                'category': '需要设计判断',
                'page_no': pno,
                'message': f'第 {pno} 页原稿有 {len(src_tables)} 张原生表格，终稿仅检测到 {len(act_tables)} 张原生表格对象（疑似被扁平化或丢失）',
            })
        else:
            used_act: set[int] = set()
            for ti, s_rows in enumerate(src_tables):
                match_idx = _match_best_table(s_rows, act_tables, used_act)
                if match_idx is None:
                    continue
                used_act.add(match_idx)
                a_rows = act_tables[match_idx]
                if len(a_rows) != len(s_rows):
                    issues.append({
                        'category': '需要设计判断',
                        'page_no': pno,
                        'message': f'第 {pno} 页原表 {ti + 1} 行数不一致：原稿 {len(s_rows)} 行，匹配终稿表 {len(a_rows)} 行',
                    })
                    continue
                coord_diffs = []
                for ri, (sr, ar) in enumerate(zip(s_rows, a_rows), start=1):
                    if len(ar) != len(sr):
                        coord_diffs.append(f'第{ri}行列数不符({len(sr)}→{len(ar)})')
                        continue
                    for ci, (sc, ac) in enumerate(zip(sr, ar), start=1):
                        if _norm_strict(sc) != _norm_strict(ac):
                            coord_diffs.append(f'R{ri}C{ci}("{sc}"→"{ac}")')
                if coord_diffs:
                    issues.append({
                        'category': '需要设计判断',
                        'page_no': pno,
                        'message': f'第 {pno} 页表格 {ti + 1} 单元格坐标内容不一致：{"、".join(coord_diffs[:6])}',
                    })

    # 3. Audit-aware evidence image identity check (skips decorative/authorized-replace images, strictly checks evidence screenshots!)
    src_imgs = src_sl.get('images') or []
    skippable_names = _audit_skippable_image_names(audit, pno)
    evidence_imgs = [
        img for img in src_imgs
        if isinstance(img, dict)
        and str(img.get('name') or '') not in skippable_names
        and str(img.get('path') or '') not in skippable_names
    ]
    if evidence_imgs:
        expected_hashes = [str(img.get('sha256') or '').strip() for img in evidence_imgs if img.get('sha256')]
        actual_hash_counts = collections.Counter(h for h in act_sl['picture_sha256s'] if h)
        needed_hash_counts = collections.Counter(expected_hashes)
        missing_imgs = [h[:10] for h, cnt in needed_hash_counts.items() if actual_hash_counts[h] < cnt]
        # If an image was converted into an additional native table (e.g. screenshot-table -> native table),
        # surface as explicit human-verification decision rather than false "missing evidence image" hard fail.
        if missing_imgs and extra_reconstructed_tables >= len(missing_imgs):
            decisions.append(
                f'第 {pno} 页检测到新增 {extra_reconstructed_tables} 张原生表格，对应原图 {missing_imgs} 未以图片形式保留；'
                '请独立核验重建表格数据与原图一致'
            )
        else:
            if act_sl['picture_count'] < len(evidence_imgs):
                issues.append({
                    'category': '需要设计判断',
                    'page_no': pno,
                    'message': f'第 {pno} 页原稿有 {len(evidence_imgs)} 张需保留原图，终稿仅检测到 {act_sl["picture_count"]} 张图片对象',
                })
            if missing_imgs:
                issues.append({
                    'category': '需要设计判断',
                    'page_no': pno,
                    'message': f'第 {pno} 页原始证据图片哈希不匹配（疑似同数量错图替换）：缺少 {", ".join(missing_imgs)}',
                })
    return issues, decisions


def _check_rendered_table_tail_visibility(pdf_path: Path, actual_slides: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group 3 visibility guard: verify last-row key tokens of native tables appear in rendered PDF text."""
    if not pdf_path.is_file():
        return []
    try:
        import fitz
        doc = fitz.open(str(pdf_path))
    except Exception:
        return []
    issues: list[dict[str, Any]] = []
    try:
        for sl in actual_slides:
            pno = int(sl['no'])
            if pno < 1 or pno > doc.page_count or not sl.get('tables'):
                continue
            page_text_norm = _norm_strict(doc[pno - 1].get_text('text') or '')
            if not page_text_norm:
                continue
            for ti, tbl in enumerate(sl['tables'], start=1):
                if len(tbl) < 4:
                    continue
                last_row = [c for c in tbl[-1] if _norm_strict(c)]
                if not last_row:
                    continue
                # Check key tokens from last row (e.g. '合计' or numeric totals)
                missing = [c for c in last_row[:4] if _norm_strict(c) not in page_text_norm]
                if len(missing) >= max(1, len(last_row[:4]) // 2 + 1):
                    issues.append({
                        'category': '需要设计判断',
                        'page_no': pno,
                        'message': f'第 {pno} 页表格 {ti} 末行在真实渲染 PDF 中不可见（疑似底部裁切）：{missing[:3]}',
                    })
    finally:
        doc.close()
    return issues


def _verified_rendered_pdf(deck: Path, target: Path, pptx_sha: str) -> Path | None:
    """Return build/real/<stem>.pdf ONLY if render-signature.json proves it matches current pptx_sha and is complete."""
    real_dir = deck / 'build' / 'real'
    sig_path = real_dir / 'render-signature.json'
    cand_pdf = real_dir / f'{target.stem}.pdf'
    if not sig_path.is_file() or not cand_pdf.is_file():
        return None
    try:
        meta = json.loads(sig_path.read_text(encoding='utf-8'))
        sig_src = (meta.get('signature') or {}).get('source') if isinstance(meta.get('signature'), dict) else meta.get('source')
        is_complete = meta.get('complete', False) if meta.get('version', 2) >= 3 else True
        if sig_src == pptx_sha and is_complete:
            return cand_pdf
    except Exception:
        return None
    return None


def _is_strict_html_template_project(deck: Path) -> bool:
    sel = _load_json(deck / 'template-selection.json', {})
    return (
        isinstance(sel, dict)
        and sel.get('mode') == 'template'
        and (deck / 'template' / 'template-lock.json').is_file()
        and (deck / 'slides').is_dir()
        and bool(list((deck / 'slides').glob('*.html')))
    )


def stage_check(
    deck: Path,
    pptx_path: str,
    src_dir: str = '',
    run_template_check: bool = False,
    no_template_check: bool = False,
    visual_note: str = '',
    hand_authored_reason: str = '',
) -> int:
    completed: list[str] = []
    decisions: list[str] = []
    issues: list[dict[str, Any]] = []
    artifacts: list[str] = []

    target = Path(pptx_path).resolve()
    if not target.is_file():
        issues.append({'category': '缺少前置产物', 'message': f'待检 PPTX 不存在：{target}'})
        _write_stage_report(deck, 'check', 'FAIL', completed, decisions, issues, ['终稿核验'], '请传入有效的 --pptx 路径', artifacts)
        return 1

    pptx_sha = _file_sha256(target)
    inv_path = deck / 'ingest' / 'pptx' / 'inventory.json'
    inv = _load_json(inv_path)
    audit = _load_json(deck / 'plan' / 'redesign-audit.json')
    actual_slides = _extract_pptx_slides_detail(target)

    if not isinstance(inv, dict) or not inv.get('slides'):
        issues.append({
            'category': '缺少前置产物',
            'message': f'锁原文美化终检缺少真实原稿摄取清单 {inv_path}；禁止在无原稿对照时放行通过',
        })
        inv_sha = ''
    else:
        inv_sha = _file_sha256(inv_path)
        canvas_px = (inv.get('slide_size') or {}).get('px')
        src_slides = inv['slides']
        if len(actual_slides) != len(src_slides):
            issues.append({
                'category': '需要设计判断',
                'message': f'终稿页数 ({len(actual_slides)}) 与原稿 ({len(src_slides)}) 不一致',
            })
        deck_nav_nums: set[str] = set()
        for nav_sl in src_slides[:2]:
            for n in _extract_numbers(' '.join(_on_canvas_source_texts(nav_sl, canvas_px))):
                deck_nav_nums.add(n)
                if len(n) == 2 and n.isdigit():
                    deck_nav_nums.add('20' + n)
        for src_sl, act_sl in zip(src_slides, actual_slides):
            pno = int(src_sl.get('no', act_sl['no']))
            sl_issues, sl_decisions = _check_slide_fidelity(
                pno, src_sl, act_sl, canvas_px=canvas_px, audit=audit, deck_nav_nums=deck_nav_nums,
            )
            issues.extend(sl_issues)
            decisions.extend(sl_decisions)
        completed.append(f'已完成 {len(actual_slides)} 页正文绑定、表格坐标与原图哈希严格核验')

    # Fix #4: Only trust build/real/<stem>.pdf if render-signature.json matches current pptx_sha & complete!
    verified_pdf = _verified_rendered_pdf(deck, target, pptx_sha)
    if verified_pdf is not None:
        vis_issues = _check_rendered_table_tail_visibility(verified_pdf, actual_slides)
        issues.extend(vis_issues)
        completed.append('已完成同版本真实渲染 PDF 表尾可见性核验')
    else:
        decisions.append('尚无与当前终稿匹配的真实渲染 PDF，本次仅完成结构核验（交付前须先渲染再复核表尾可见性）')

    if (deck / shell_compose.MANIFEST_REL).is_file():
        sver = shell_compose.verify_shells(deck)
        if sver['status'] == 'ok':
            completed.append('HTML 外壳、片段新鲜度与合成产物完整性核验通过')
        else:
            for msg in sver['issues']:
                issues.append({'category': '缺少前置产物', 'message': f'外壳核验失败：{msg}'})

    plan_path = deck / 'plan' / 'plan.json'
    if plan_path.is_file():
        num_out = deck / 'build' / 'numbers.md'
        try:
            _run_subcmd(deck, 'check', [sys.executable, str(HERE / 'check_numbers.py'), str(plan_path), '--out', str(num_out)])
            completed.append('数字一致性检查完成')
            artifacts.append(str(num_out))
        except RuntimeError as exc:
            issues.append({'category': '命令或环境错误', 'message': f'数字一致性检查失败：{exc}'})

    font_out = deck / 'build' / 'fonts'
    try:
        r = _run_subcmd(deck, 'check', [sys.executable, str(HERE / 'check_fonts.py'), str(target), '--out', str(font_out)], allow_rc=(0, 1))
        if r.returncode == 0:
            completed.append('字体检查通过')
        else:
            decisions.append('字体检查存在告警，请查看 build/fonts 报告并确认是否需 --safe-font')
        artifacts.append(str(font_out))
    except RuntimeError as exc:
        issues.append({'category': '命令或环境错误', 'message': f'字体检查异常：{exc}'})

    # Fix #3: Strict HTML template projects auto-enable check_template.py unless explicitly opted out
    effective_template_check = (not no_template_check) and (run_template_check or _is_strict_html_template_project(deck))
    effective_src = src_dir or (str(deck / 'slides') if _is_strict_html_template_project(deck) else '')
    if effective_template_check and effective_src:
        try:
            tcmd = [
                sys.executable, str(HERE / 'check_template.py'),
                '--deck', str(deck), '--src', str(Path(effective_src).resolve()), '--pptx', str(target), '--final',
            ]
            if visual_note.strip():
                tcmd += ['--visual-note', visual_note.strip()]
            if hand_authored_reason.strip():
                tcmd += ['--hand-authored-reason', hand_authored_reason.strip()]
            _run_subcmd(deck, 'check', tcmd)
            completed.append('严格模板遵循度终检通过')
        except RuntimeError as exc:
            issues.append({'category': '需要设计判断', 'message': f'模板遵循度终检未通过：{exc}'})

    summary_path = deck / 'build' / 'final-check-summary.json'
    _save_json(summary_path, {
        'pptx': str(target),
        'pptx_sha256': pptx_sha,
        'inventory_sha256': inv_sha,
        'check_scope': {
            'template_checked': bool(effective_template_check and effective_src),
            'render_verified': bool(verified_pdf is not None),
            'src_dir': str(Path(effective_src).resolve()) if effective_src else '',
        },
        'status': 'passed' if not issues else 'failed',
        'completed': completed,
        'decisions_needed': decisions,
        'issues': issues,
    })
    artifacts.append(str(summary_path))

    if issues:
        status = 'FAIL'
    elif verified_pdf is None:
        status = 'STRUCTURAL_OK'
    else:
        status = 'OK'
    next_step = (
        f'终检通过，请运行 --stage deliver --pptx {target}'
        if not issues
        else '一次修复上方独立问题并重新生成终稿后，重跑 --stage check'
    )
    _write_stage_report(deck, 'check', status, completed, decisions, issues, [], next_step, artifacts)
    return 0 if not issues else 1


def _compute_rep_dependency_sig(
    deck: Path,
    lane: str,
    rep_pages: str,
    template_pptx: str,
    fill_spec: str,
) -> dict[str, Any]:
    """Compute exact dependency signature for representative PPTX so any fragment/page-set change triggers rebuild (Group 2 fix)."""
    sig: dict[str, Any] = {'lane': lane, 'rep_pages': rep_pages.strip(), 'files': {}}
    manifest = _load_json(deck / shell_compose.MANIFEST_REL, {})
    only = {int(x.strip()) for x in rep_pages.split(',') if x.strip().isdigit()} if rep_pages.strip() else set()
    for entry in (manifest.get('entries') or []) if isinstance(manifest, dict) else []:
        if only and int(entry.get('page_no', 0)) not in only:
            continue
        for rel_key in ('shell_rel', 'fragment_rel'):
            p = deck / entry[rel_key]
            if p.is_file():
                sig['files'][entry[rel_key]] = _file_sha256(p)
    tpl = _resolve_template_pptx(deck, template_pptx)
    if tpl and tpl.is_file():
        sig['files']['template'] = _file_sha256(tpl)
    if fill_spec and Path(fill_spec).is_file():
        sig['files']['fill_spec'] = _file_sha256(Path(fill_spec))
    else:
        for cand in (deck / 'fill-spec.json', deck / 'template' / 'fill-spec.json', deck / 'plan' / 'fill-spec.json'):
            if cand.is_file():
                sig['files'][str(cand.relative_to(deck))] = _file_sha256(cand)
                break
    return sig


def stage_rep(
    deck: Path,
    lane: str,
    pptx_path: str = '',
    rep_pages: str = '',
    template_pptx: str = '',
    fill_spec: str = '',
    force_rebuild: bool = False,
) -> int:
    """Build (whenever missing OR any dependency/fragment/rep_pages changed!) + render to build/rep-real + source-numbered contact sheet."""
    completed: list[str] = []
    decisions: list[str] = []
    issues: list[dict[str, Any]] = []
    artifacts: list[str] = []

    target = Path(pptx_path).resolve() if pptx_path else (deck / 'build' / 'representative.pptx')
    sig_path = deck / 'build' / 'rep-build-signature.json'
    cur_sig = _compute_rep_dependency_sig(deck, lane, rep_pages, template_pptx, fill_spec)
    prev_sig = _load_json(sig_path, {})

    # Group 2 fix: rebuild whenever target missing, force requested, OR fragments/shells/rep_pages changed!
    has_buildable_sources = (deck / shell_compose.MANIFEST_REL).is_file() or bool(fill_spec) or any(
        (deck / p).is_file() for p in ('fill-spec.json', 'template/fill-spec.json', 'plan/fill-spec.json')
    )
    need_rebuild = (not target.is_file()) or force_rebuild or (has_buildable_sources and cur_sig != prev_sig)
    if need_rebuild:
        rc_b, built = stage_build(
            deck, lane=lane, template_pptx=template_pptx, out_pptx=str(target),
            fill_spec=fill_spec, pages_filter=rep_pages,
        )
        if rc_b != 0 or not built or not built.is_file():
            return 1
        target = built
        _save_json(sig_path, cur_sig)
        completed.append(f'已按当前片段与页集重建代表页 PPTX：{target.name}')
    else:
        completed.append(f'依赖未变，复用代表页 PPTX：{target.name}')

    rep_real = deck / 'build' / 'rep-real'
    r = _run_subcmd(deck, 'rep', [sys.executable, str(HERE / 'real_render.py'), str(target), '--out', str(rep_real)], allow_rc=(0, 2))
    if r.returncode == 2:
        decisions.append('本机未检测到 LibreOffice，请用 PowerPoint / Keynote 实机核对代表页并记录说明')
    else:
        completed.append(f'代表页真实渲染完成（共享目录 {rep_real}）')
        artifacts.append(str(rep_real / 'pages'))
        pngs = sorted((rep_real / 'pages').glob('*.png'))
        if pngs:
            sheet_dir = deck / 'build' / 'rep-sheets'
            cmd = [sys.executable, str(HERE / 'contact_sheet.py'), *[str(p) for p in pngs], '--out', str(sheet_dir), '--cols', '3', '--rows', '3']
            if rep_pages.strip():
                cmd += ['--page-numbers', rep_pages.strip()]
            _run_subcmd(deck, 'rep', cmd)
            completed.append(f'已生成带真实页码外置标号的代表页拼图：{sheet_dir}')
            artifacts.append(str(sheet_dir))

    if (deck / stage_metrics.METRICS_REL).is_file():
        stage_metrics.mark_milestone(deck, 'rep_ready')

    _write_stage_report(
        deck, 'rep', 'WAIT_CONFIRM_2', completed, decisions, issues,
        ['批量生图与剩余页交付等待第 2 次确认（代表页真实渲染画面与生图样张）'],
        f'向用户展示 {rep_real / "pages"} 与高风险单页实机图完成第 2 次确认后，补齐剩余页并运行 --stage check / --stage deliver',
        artifacts,
    )
    return 2


def stage_deliver(
    deck: Path,
    pptx_path: str,
    out_dir: str = '',
    src_dir: str = '',
    run_template_check: bool = False,
    no_template_check: bool = False,
    visual_note: str = '',
    hand_authored_reason: str = '',
    mark_delivered: bool = False,
    skip_rep_gate: bool = False,
) -> int:
    """Fix #4: ALWAYS render FIRST -> THEN verify (including rendered PDF table tail + strict template) -> THEN package!"""
    completed: list[str] = []
    decisions: list[str] = []
    issues: list[dict[str, Any]] = []
    artifacts: list[str] = []

    target = Path(pptx_path).resolve()
    if not target.is_file():
        issues.append({'category': '缺少前置产物', 'message': f'待交付终稿 PPTX 不存在：{target}'})
        _write_stage_report(deck, 'deliver', 'FAIL', completed, decisions, issues, ['真实渲染', '终检核验', '打包交付'], '请传入有效的 --pptx 路径', artifacts)
        return 1

    # Hard quality gate: forbid delivering without completing representative slide visual check (--stage rep)
    if not skip_rep_gate:
        has_rep_milestone = False
        if (deck / stage_metrics.METRICS_REL).is_file():
            try:
                has_rep_milestone = bool((stage_metrics.summarize(deck).get('milestones_iso') or {}).get('rep_ready'))
            except Exception:
                has_rep_milestone = False
        rep_sheets = list((deck / 'build' / 'rep-sheets').glob('*.png')) if (deck / 'build' / 'rep-sheets').is_dir() else []
        if not has_rep_milestone and not rep_sheets:
            issues.append({
                'category': '缺少前置产物',
                'message': '尚未完成代表页实机渲染验收（缺少 rep_ready 里程碑与代表页拼图）。禁止跳过 --stage rep 直接交付！',
            })
            _write_stage_report(
                deck, 'deliver', 'BLOCKED', completed, decisions, issues,
                ['代表页视觉复核', '打包交付'],
                f'请先运行 --stage rep --pptx {target} --rep-pages 1,2,3 生成代表页真实渲染拼图并肉眼核查后再交付',
                artifacts,
            )
            return 3

    current_sha = _file_sha256(target)
    inv_path = deck / 'ingest' / 'pptx' / 'inventory.json'
    current_inv_sha = _file_sha256(inv_path) if inv_path.is_file() else ''
    summary_path = deck / 'build' / 'final-check-summary.json'

    # Step 1: Ensure real render FIRST (hits v3 cache in 0s if already rendered for this exact pptx_sha!)
    real_dir = deck / 'build' / 'real'
    r = _run_subcmd(deck, 'deliver', [sys.executable, str(HERE / 'real_render.py'), str(target), '--out', str(real_dir)], allow_rc=(0, 2))
    has_real_render = (r.returncode == 0)

    # Step 2: Check whether cached final-check-summary is valid, render-verified (when render exists), and strict-enough!
    cached_check = _load_json(summary_path, {})
    cached_scope = cached_check.get('check_scope') if isinstance(cached_check, dict) else {}
    want_strict = (not no_template_check) and (run_template_check or _is_strict_html_template_project(deck))
    scope_sufficient = (not want_strict) or bool((cached_scope or {}).get('template_checked'))
    render_verified_ok = (not has_real_render) or bool((cached_scope or {}).get('render_verified'))

    cache_valid = (
        isinstance(cached_check, dict)
        and cached_check.get('status') == 'passed'
        and cached_check.get('pptx_sha256') == current_sha
        and bool(current_inv_sha)
        and cached_check.get('inventory_sha256') == current_inv_sha
        and scope_sufficient
        and render_verified_ok
    )

    if not cache_valid:
        if isinstance(cached_check, dict) and cached_check.get('pptx_sha256') == current_sha and not render_verified_ok:
            completed.append('真实渲染刚完成，执行包含渲染 PDF 表尾可见性的完整终检')
        elif isinstance(cached_check, dict) and cached_check.get('pptx_sha256') and cached_check.get('pptx_sha256') != current_sha:
            completed.append('检测到终稿 PPTX 已更新，旧终检报告自动作废并重新执行终检')
        elif not scope_sufficient:
            completed.append('旧终检报告未覆盖严格模板检查，重新执行完整终检')
        rc_chk = stage_check(
            deck, str(target), src_dir=src_dir, run_template_check=run_template_check,
            no_template_check=no_template_check, visual_note=visual_note,
            hand_authored_reason=hand_authored_reason,
        )
        if rc_chk != 0:
            return rc_chk  # Abort BEFORE packaging! Never output PACKAGED on failed check!
        completed.append('最新终稿（含真实渲染可见性）统一终检通过')
    else:
        completed.append('已复用同版本同范围且已渲染核验的终检记录')

    # Step 3: Package only after verification passes!
    delivery_dir = Path(out_dir).resolve() if out_dir else (deck / 'delivery')
    delivery_dir.mkdir(parents=True, exist_ok=True)
    delivered_pptx = delivery_dir / target.name
    if target != delivered_pptx:
        shutil.copy2(target, delivered_pptx)
    artifacts.append(str(delivered_pptx))
    completed.append(f'已输出交付 PPTX：{delivered_pptx.name}')

    delivered_pdf = ''
    sheet_dir = deck / 'build' / 'sheets'
    if has_real_render:
        src_pdf = real_dir / f'{target.stem}.pdf'
        if src_pdf.is_file():
            dst_pdf = delivery_dir / f'{target.stem}_逐页预览.pdf'
            shutil.copy2(src_pdf, dst_pdf)
            delivered_pdf = str(dst_pdf)
            artifacts.append(delivered_pdf)
            completed.append(f'已从共享真实渲染缓存生成预览 PDF：{dst_pdf.name}')
        pngs = sorted((real_dir / 'pages').glob('*.png'))
        if pngs:
            _run_subcmd(deck, 'deliver', [
                sys.executable, str(HERE / 'contact_sheet.py'),
                *[str(p) for p in pngs], '--out', str(sheet_dir), '--cols', '3', '--rows', '3',
            ])
            artifacts.append(str(sheet_dir))
            completed.append(f'已生成全套总览拼图：{sheet_dir}')
    else:
        decisions.append('本机未检测到 LibreOffice，缺少真实渲染证据；请人工用 PowerPoint/Keynote 核对后再实际交付（未记录 first_delivered）')

    if not has_real_render:
        final_status = 'WAIT_MANUAL_VERIFY'
        rc_out = 2
    elif mark_delivered:
        final_status = 'DELIVERED'
        rc_out = 0
        if (deck / stage_metrics.METRICS_REL).is_file():
            stage_metrics.mark_milestone(deck, 'first_delivered')
    else:
        final_status = 'PACKAGED'
        rc_out = 0

    metrics_summary = stage_metrics.summarize(deck) if (deck / stage_metrics.METRICS_REL).is_file() else {}
    manifest_path = delivery_dir / 'delivery-manifest.json'
    _save_json(manifest_path, {
        'delivery_status': final_status,
        'pptx': str(delivered_pptx),
        'pptx_sha256': current_sha,
        'pdf': delivered_pdf,
        'real_render_dir': str(real_dir),
        'contact_sheets_dir': str(sheet_dir) if sheet_dir.is_dir() else '',
        'final_check_report': str(summary_path),
        'stage_metrics': metrics_summary,
    })
    artifacts.append(str(manifest_path))

    next_hint = (
        f'请人工实机核对 {delivered_pptx} 后再交付用户'
        if final_status == 'WAIT_MANUAL_VERIFY'
        else f'交付包已就绪：{delivery_dir}（展示成品给用户后可带 --mark-delivered 记录实际首交付）'
    )
    _write_stage_report(deck, 'deliver', final_status, completed, decisions, issues, [], next_hint, artifacts)
    return rc_out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='Unified runner for locked-text template beautify tasks')
    ap.add_argument('--deck', required=True)
    ap.add_argument('--stage', choices=('intake', 'prep', 'compose', 'build', 'rep', 'check', 'deliver'), required=True)
    ap.add_argument('--lane', choices=('lite', 'full'), default='lite')
    ap.add_argument('--host', default='unknown')
    ap.add_argument('--source', default='', help='Source PPTX path for --stage intake')
    ap.add_argument('--template', default='', help='Template PPTX path for --stage intake/build/rep')
    ap.add_argument('--fill-spec', default='', help='Optional fill-spec.json path for mixed clone build')
    ap.add_argument('--pptx', default='', help='Target PPTX path for --stage rep/check/deliver')
    ap.add_argument('--out', default='', help='Output PPTX path for --stage build')
    ap.add_argument('--src', default='', help='Source HTML dir for strict template check')
    ap.add_argument('--out-dir', default='', help='Delivery output directory for --stage deliver')
    ap.add_argument('--pages', default='', help='Optional comma-separated page numbers for --stage compose/build')
    ap.add_argument('--rep-pages', default='', help='Source page numbers represented by rep PPTX (e.g. 1,3,4)')
    ap.add_argument('--visual-note', default='', help='Human visual comparison note forwarded to check_template.py')
    ap.add_argument('--hand-authored-reason', default='', help='Forwarded to check_template.py when applicable')
    ap.add_argument('--accept-shell-rebuild', action='store_true')
    ap.add_argument('--force', action='store_true', help='Force rebuild even if dependency signature unchanged')
    ap.add_argument('--skip-ingest', action='store_true')
    ap.add_argument('--skip-doctor', action='store_true')
    ap.add_argument('--template-check', action='store_true')
    ap.add_argument('--no-template-check', action='store_true', help='Explicitly skip strict template check for non-strict diagnostics')
    ap.add_argument('--mark-delivered', action='store_true', help='Record first_delivered milestone after actual delivery')
    ap.add_argument('--skip-rep-gate', action='store_true', help='Bypass rep_ready gate (for automated unit tests only)')
    args = ap.parse_args(argv)

    deck = Path(args.deck).resolve()
    t0 = time.time()

    if args.stage == 'intake':
        rc = stage_intake(deck, args.source, args.template, args.lane, args.host, skip_ingest=args.skip_ingest)
    elif args.stage == 'prep':
        rc = stage_prep(deck, args.lane, skip_doctor=args.skip_doctor)
    elif args.stage == 'compose':
        only = [int(x.strip()) for x in args.pages.split(',') if x.strip().isdigit()] if args.pages.strip() else None
        res = shell_compose.compose_shells(deck, only_pages=only, accept_shell_rebuild=args.accept_shell_rebuild)
        if res['status'] == 'ok':
            _write_stage_report(
                deck, 'compose', 'OK', [f'已合成 {len(res["composed"])} 页 HTML 与 style.css'], [], [], [],
                '运行 --stage build 或 --stage rep 构建并渲染', res['composed'],
            )
            rc = 0
        else:
            issues = []
            for t in res['tampered']:
                issues.append({
                    'category': '命令或环境错误',
                    'page_no': t['page_no'],
                    'message': f'检测到合成文件 {t["output_rel"]} 被直接修改，已停止合成以免覆盖！请将内容改动迁入 {t["fragment_rel"]}（差异：\n{t["diff_preview"]}\n）',
                })
            for fe in res['fragment_errors']:
                issues.append({'category': '需要设计判断', 'message': fe})
            _write_stage_report(
                deck, 'compose', 'FAIL', [], [], issues, ['HTML 合成'],
                '按提示修正片段或迁移误改内容后重跑 --stage compose', [],
            )
            rc = 1
    elif args.stage == 'build':
        rc, _ = stage_build(
            deck, lane=args.lane, template_pptx=args.template, out_pptx=args.out,
            fill_spec=args.fill_spec, pages_filter=args.pages,
            accept_shell_rebuild=args.accept_shell_rebuild,
        )
    elif args.stage == 'rep':
        rc = stage_rep(
            deck, lane=args.lane, pptx_path=args.pptx, rep_pages=args.rep_pages,
            template_pptx=args.template, fill_spec=args.fill_spec, force_rebuild=args.force,
        )
    elif args.stage == 'check':
        rc = stage_check(
            deck, args.pptx, src_dir=args.src, run_template_check=args.template_check,
            no_template_check=args.no_template_check, visual_note=args.visual_note,
            hand_authored_reason=args.hand_authored_reason,
        )
    else:
        rc = stage_deliver(
            deck, args.pptx, out_dir=args.out_dir, src_dir=args.src,
            run_template_check=args.template_check, no_template_check=args.no_template_check,
            visual_note=args.visual_note, hand_authored_reason=args.hand_authored_reason,
            mark_delivered=args.mark_delivered, skip_rep_gate=args.skip_rep_gate,
        )

    if (deck / stage_metrics.METRICS_REL).is_file():
        stage_metrics.record_call(
            deck, kind='main_entry', stage=f'beautify:{args.stage}',
            cmd=f'beautify_runner.py --stage {args.stage}', rc=rc,
            duration_ms=int((time.time() - t0) * 1000),
        )
    return rc


if __name__ == '__main__':
    raise SystemExit(main())
