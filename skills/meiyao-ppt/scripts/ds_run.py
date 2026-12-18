#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unified deterministic runner for lite/structured lane (1 command per stage).

Exit codes:
  0 = stage passed
  1 = objective hard error (check build/run-report.md for NEXT: command)
  2 = waiting for user confirmation (representative slide ready)
  3 = missing required input (outline / approvals)

Usage:
    python3 ds_run.py --deck decks/demo --stage init --title "产品介绍" --skin l2
    python3 ds_run.py --deck decks/demo --stage rep [--rep-pages 1,2]
    python3 ds_run.py --deck decks/demo --stage full [--animate executive] [--safe-font]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
from platform_compat import find_assets_dir

SKILL = HERE.parent
ASSETS = find_assets_dir(SKILL)
DEFAULT_TASTE = ASSETS / 'taste' / 'default.json'


def _run(cmd: list[str], allow_rc: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode not in allow_rc:
        tail = (r.stdout + '\n' + r.stderr).strip()[-1200:]
        raise RuntimeError(f"命令失败 (rc={r.returncode}): {' '.join(cmd)}\n{tail}")
    return r


def _write_report(deck: Path, stage: str, status: str, hard_errors: list[str], notes: list[str], next_cmd: str) -> Path:
    rep = deck / 'build' / 'run-report.md'
    rep.parent.mkdir(parents=True, exist_ok=True)
    lines = [f'# 执行摘要（ds_run · {stage} · {status}）', '']
    if hard_errors:
        lines += ['## 硬错误（必须修复）', ''] + [f'- {e}' for e in hard_errors] + ['']
    if notes:
        lines += ['## 状态摘要', ''] + [f'- {n}' for n in notes] + ['']
    lines.append(f'NEXT: {next_cmd}')
    rep.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))
    return rep


def _preserve_hero_slides(deck: Path, plan: dict, slides_dir: Path) -> list[int]:
    """Copy hand-crafted hero HTML files from hero/ (if any) over rendered slides for mode=='hero' pages."""
    hero_dir = deck / 'hero'
    copied = []
    if not hero_dir.is_dir():
        return copied
    from font_paths import rewrite_file
    for pg in plan.get('pages') or []:
        if (pg.get('mode') or '').lower() != 'hero':
            continue
        no = pg['no']
        for cand in (hero_dir / f'{no:02d}.html', hero_dir / f'{no:02d}-hero.html'):
            if cand.is_file():
                dst = slides_dir / f'{no:02d}.html'
                shutil.copy2(cand, dst)
                rewrite_file(dst)
                copied.append(no)
                break
    return copied


def _plan_lite_cmd(deck: Path, theme: str = '', stage_mode: str = '') -> list[str]:
    cmd = [sys.executable, str(HERE / 'plan_lite.py'), '--deck', str(deck)]
    if theme:
        cmd += ['--theme', theme]
    if stage_mode:
        cmd += ['--stage-mode', stage_mode]
    return cmd


def stage_init(deck: Path, title: str, skin: str, profile: str, theme: str = '', stage_mode: str = '') -> int:
    deck.mkdir(parents=True, exist_ok=True)
    (deck / 'plan').mkdir(parents=True, exist_ok=True)
    (deck / 'hero').mkdir(parents=True, exist_ok=True)
    _run([
        sys.executable, str(HERE / 'workflow_profiles.py'), 'set',
        '--deck', str(deck), '--profile', profile, '--lane', 'lite',
        '--reason', 'ds_run 统一执行入口初始化（结构化大纲 + 确定性渲染 + Hero 自由区）',
    ])
    outline = deck / 'plan' / 'outline.md'
    existing = next((c for c in (deck / 'plan' / 'outline.json', deck / 'plan' / 'outline.md',
                                 deck / 'outline.json', deck / 'outline.md') if c.is_file()), None)
    if existing is None:
        outline.write_text(
            f'# {title or "演示文稿标题"}\n'
            f'skin: {skin or "l2"}\n\n'
            f'## 1. {title or "演示文稿标题"}\n'
            f'layout: cover\n'
            f'mode: hero\n'
            f'lead: 一句话副标题或汇报主题\n\n'
            f'## 2. 核心痛点与机会\n'
            f'relation: parallel-points\n'
            f'lead: 三条核心业务判断\n'
            f'- 痛点一：具体业务问题描述\n'
            f'- 痛点二：具体业务问题描述\n'
            f'- 痛点三：具体业务问题描述\n',
            encoding='utf-8',
        )
        existing = outline
    else:
        _run(_plan_lite_cmd(deck, theme, stage_mode))
    _write_report(
        deck, 'init', 'OK', [],
        [f'大纲文件：{existing}', f'Hero 自由 HTML 可放入：{deck / "hero"}/<两位页码>.html'],
        f'确认大纲与生图策略后，运行: python3 {HERE / "ds_run.py"} --deck {deck} --stage rep',
    )
    return 0


def _pick_rep_pages(plan: dict, explicit: str) -> str:
    if explicit.strip():
        return explicit.strip()
    pages = plan.get('pages') or []
    # Pick highest-risk content page (chart/table/image/cards) + cover if only 1 page
    for pg in pages:
        if pg.get('chart') or pg.get('table') or pg.get('images'):
            return str(pg['no'])
    return str(pages[min(1, len(pages) - 1)]['no']) if pages else '1'


def stage_rep(deck: Path, rep_pages: str, taste_path: Path, jobs: int, theme: str = '', stage_mode: str = '') -> int:
    try:
        _run(_plan_lite_cmd(deck, theme, stage_mode))
    except RuntimeError as exc:
        _write_report(deck, 'rep', 'MISSING_INPUT', [str(exc)], [], f'先补齐 {deck}/plan/outline.md')
        return 3

    plan = json.loads((deck / 'plan' / 'plan.json').read_text(encoding='utf-8'))
    sel = _pick_rep_pages(plan, rep_pages)
    rep_dir = deck / 'representative'
    rep_dir.mkdir(parents=True, exist_ok=True)
    hard_errors = []
    notes = [f'代表页页码：{sel}']

    try:
        rcmd = [
            sys.executable, str(HERE / 'render_plan.py'),
            str(deck / 'plan' / 'plan.json'), '--out', str(rep_dir),
            '--only', sel, '--taste', str(taste_path),
        ]
        _run(rcmd)
        hero_used = _preserve_hero_slides(deck, plan, rep_dir)
        if hero_used:
            notes.append(f'已保留 Hero 自由 HTML 页：{hero_used}')

        htmls = sorted(str(p) for p in rep_dir.glob('*.html'))
        _run([sys.executable, str(HERE / 'lint_pages.py'), *htmls,
              '--out', str(deck / 'build' / 'lint-rep'), '--jobs', str(jobs)])
        _run([
            sys.executable, str(HERE / 'visual_qa.py'), *htmls,
            '--out', str(deck / 'build' / 'visual-rep'),
            '--json', str(deck / 'build' / 'visual-rep' / 'report.json'),
            '--fail-on', 'hard', '--taste', str(taste_path), '--jobs', str(jobs),
        ])
        rep_pptx = deck / 'build' / 'representative.pptx'
        _run([
            sys.executable, str(HERE / 'build_deck.py'),
            '--src', str(rep_dir), '--out', str(rep_pptx),
            '--verify-text', '--jobs', str(jobs),
        ])
        _run([
            sys.executable, str(HERE / 'real_render.py'),
            str(rep_pptx), '--out', str(deck / 'build' / 'rep-real'),
        ])
        _run([
            sys.executable, str(HERE / 'validate_representative.py'),
            str(rep_pptx), '--src', str(rep_dir),
            '--render-dir', str(deck / 'build' / 'rep-real'),
            '--out-json', str(deck / 'build' / 'representative-validation.json'),
            '--out-md', str(deck / 'build' / 'representative-validation.md'),
        ])
        notes.append(f'代表页真实渲染图：{deck / "build" / "rep-real" / "pages"}')
    except RuntimeError as exc:
        hard_errors.append(str(exc))
        _write_report(deck, 'rep', 'FAIL', hard_errors, notes,
                      f'按上方硬错误修正 {deck}/plan/outline.md 后重跑 --stage rep')
        return 1

    _write_report(
        deck, 'rep', 'WAIT_APPROVAL', [], notes,
        f'请向用户展示 {deck / "build" / "rep-real" / "pages"} 中的代表页截图，获批并记录 representative-approval.json 后运行 --stage full',
    )
    return 2


def stage_full(deck: Path, out_pptx: str, taste_path: Path, animate: str, safe_font: bool, jobs: int, skip_gate: bool,
               theme: str = '', stage_mode: str = '', manual_render_note: str = '') -> int:
    try:
        _run(_plan_lite_cmd(deck, theme, stage_mode))
    except RuntimeError as exc:
        _write_report(deck, 'full', 'MISSING_INPUT', [str(exc)], [], f'先补齐 {deck}/plan/outline.md')
        return 3

    plan = json.loads((deck / 'plan' / 'plan.json').read_text(encoding='utf-8'))
    slides_dir = deck / 'slides'
    slides_dir.mkdir(parents=True, exist_ok=True)
    final_pptx = Path(out_pptx).resolve() if out_pptx else (deck / f'{deck.name}.pptx')
    notes = []

    try:
        _run([
            sys.executable, str(HERE / 'render_plan.py'),
            str(deck / 'plan' / 'plan.json'), '--out', str(slides_dir),
            '--taste', str(taste_path),
        ])
        hero_used = _preserve_hero_slides(deck, plan, slides_dir)
        if hero_used:
            notes.append(f'已保留 Hero 自由 HTML 页：{hero_used}')

        htmls = sorted(str(p) for p in slides_dir.glob('*.html'))
        _run([sys.executable, str(HERE / 'lint_pages.py'), *htmls,
              '--out', str(deck / 'build' / 'lint'), '--jobs', str(jobs)])
        _run([
            sys.executable, str(HERE / 'visual_qa.py'), *htmls,
            '--out', str(deck / 'build' / 'visual'),
            '--json', str(deck / 'build' / 'visual' / 'report.json'),
            '--fail-on', 'hard', '--taste', str(taste_path), '--jobs', str(jobs),
        ])
        preflight_json = deck / 'build' / 'preflight.json'
        if not preflight_json.is_file() or safe_font or manual_render_note:
            dcmd = [
                sys.executable, str(HERE / 'doctor.py'),
                '--deck', str(deck), '--probe', '--strict',
            ]
            if safe_font:
                dcmd.append('--safe-font')
            if manual_render_note:
                dcmd += ['--manual-render-note', manual_render_note]
            try:
                _run(dcmd)
            except RuntimeError as exc:
                if sys.platform == 'win32' and not safe_font and not manual_render_note and 'font-substitution' in str(exc):
                    raise RuntimeError(
                        str(exc) + '\n[Windows 提示] Windows GDI 按字重拆分 OTF 族名会导致 LibreOffice 替换随包字体；'
                        '可追加 --safe-font（全套以系统原生 Microsoft YaHei 构建并预检）或人工核对后传 --manual-render-note "..."。'
                    ) from exc
                raise
        bcmd = [
            sys.executable, str(HERE / 'build_deck.py'),
            '--src', str(slides_dir), '--out', str(final_pptx),
            '--verify-text', '--jobs', str(jobs),
        ]
        if animate and animate != 'none':
            bcmd += ['--animate', animate]
        if safe_font:
            bcmd.append('--safe-font')
        _run(bcmd)
        _run([
            sys.executable, str(HERE / 'plan_lite.py'),
            '--deck', str(deck), '--verify-pptx', str(final_pptx),
        ])
        _run([
            sys.executable, str(HERE / 'real_render.py'),
            str(final_pptx), '--out', str(deck / 'build' / 'real'),
        ])
        pngs = sorted(str(p) for p in (deck / 'build' / 'real' / 'pages').glob('*.png'))
        if pngs:
            _run([
                sys.executable, str(HERE / 'contact_sheet.py'),
                *pngs, '--out', str(deck / 'build' / 'sheets'), '--cols', '3', '--rows', '3',
            ])
            notes.append(f'3×3 抽检拼图墙：{deck / "build" / "sheets"}')
        if not skip_gate:
            _run([sys.executable, str(HERE / 'gate.py'), str(deck), '--lane', 'lite'])
        notes.append(f'交付成品：{final_pptx}')
    except RuntimeError as exc:
        _write_report(deck, 'full', 'FAIL', [str(exc)], notes,
                      f'修复上述硬错误后重跑 --stage full（局部页微调可用 hotfix_slide.py --pages）')
        return 1

    _write_report(deck, 'full', 'PASS', [], notes, f'抽检 {deck / "build" / "sheets"} 确认视觉无误后交付 {final_pptx}')
    return 0


def main(argv=None):
    # Thin routing: if `--mode beautify` is requested, delegate cleanly to beautify_runner.py
    # without altering the existing `lite` generation path.
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if '--mode' in raw_argv:
        idx = raw_argv.index('--mode')
        if idx + 1 < len(raw_argv) and raw_argv[idx + 1] == 'beautify':
            forwarded = raw_argv[:idx] + raw_argv[idx + 2:]
            sys.path.insert(0, str(HERE))
            import beautify_runner
            return beautify_runner.main(forwarded)

    ap = argparse.ArgumentParser(description='Unified deterministic runner for meiyao-ppt lite lane')
    ap.add_argument('--mode', choices=('generate', 'beautify'), default='generate',
                    help='Task mode: generate (default lite lane) or beautify (locked-text template beautify)')
    ap.add_argument('--deck', required=True)
    ap.add_argument('--stage', choices=('init', 'rep', 'full'), required=True)
    ap.add_argument('--title', default='')
    ap.add_argument('--skin', default='l2')
    ap.add_argument('--theme', default='', choices=('', 'energy-blue', 'gov-red', 'eco-green', 'tech-slate'),
                    help='Optional verified GB component industry theme')
    ap.add_argument('--stage-mode', default='', choices=('', 'dark', 'light'),
                    help='Optional verified GB component stage mode')
    ap.add_argument('--profile', choices=('quick', 'standard', 'deep'), default='standard')
    ap.add_argument('--rep-pages', default='', help='1-based representative page numbers, e.g. 1,2')
    ap.add_argument('--out', default='', help='Final PPTX output path for --stage full')
    ap.add_argument('--taste', default='', help='Optional custom taste.json path')
    ap.add_argument('--animate', choices=('none', 'executive', 'storytelling', 'minimal', 'morph'), default='executive')
    ap.add_argument('--safe-font', action='store_true')
    ap.add_argument('--manual-render-note', default='', help='Optional manual font render verification note forwarded to doctor.py')
    ap.add_argument('--jobs', type=int, default=4)
    ap.add_argument('--skip-gate', action='store_true', help='For fixture/benchmark dry-runs without interactive approvals')
    args = ap.parse_args(argv)

    deck = Path(args.deck).resolve()
    taste_path = Path(args.taste).resolve() if args.taste else (
        deck / 'taste.json' if (deck / 'taste.json').is_file() else DEFAULT_TASTE
    )
    if args.stage == 'init':
        return stage_init(deck, args.title, args.skin, args.profile, args.theme, args.stage_mode)
    if args.stage == 'rep':
        return stage_rep(deck, args.rep_pages, taste_path, max(1, args.jobs), args.theme, args.stage_mode)
    return stage_full(deck, args.out, taste_path, args.animate, args.safe_font, max(1, args.jobs), args.skip_gate,
                      args.theme, args.stage_mode, args.manual_render_note)


if __name__ == '__main__':
    raise SystemExit(main())
