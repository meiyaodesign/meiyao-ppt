#!/usr/bin/env python3
"""Run relevant skill tests with streamed output and per-test deadlines."""
import argparse
from pathlib import Path
import sys
import time
from workflow_control import run_bounded

ROOT = Path(__file__).resolve().parents[1]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--level', choices=['quick', 'template', 'export', 'all'], default='quick')
    ap.add_argument('--test', action='append', default=[])
    ap.add_argument('--timeout', type=float, default=120)
    args = ap.parse_args(argv)
    if args.timeout <= 0:
        ap.error('timeout 必须大于 0')
    files = ['tests/test_release_integrity.py', 'tests/test_design_entry.py', 'tests/test_reference_workflow.py',
             'tests/test_layout_quality.py', 'tests/test_workflow_edges.py',
             'tests/test_optimizations.py', 'tests/test_workflow_profiles.py',
             'tests/test_quality_loop.py', 'tests/test_template_diff.py',
             'tests/test_decor_plate.py', 'tests/test_build_optimizations.py',
             'tests/test_workflow_revision.py',
             'tests/test_template_modules.py',
             'tests/test_beautify_v21.py',
             'tests/test_beautify_v22.py']
    if args.level in ('template', 'export'):
        files += ['tests/test_project_decisions.py', 'tests/test_template_selector.py']
    if args.level == 'export':
        files += ['tests/test_template_adherence.py']
    if args.level == 'all':
        files = [str(p.relative_to(ROOT)) for p in sorted((ROOT / 'tests').glob('test_*.py'))]
    if not files:
        ap.error('无可用测试')
    files = args.test or files
    failed = []
    for name in files:
        path = (ROOT / name).resolve()
        if not path.is_relative_to(ROOT.resolve()) or not path.is_file():
            ap.error('测试文件须位于技能目录内：' + name)
        started = time.monotonic()
        print('开始 [%s] %s' % (args.level, name), flush=True)
        code = run_bounded([sys.executable, '-u', str(path)], args.timeout)
        print('结束 %s：退出码 %d，耗时 %.1f 秒' % (name, code, time.monotonic() - started), flush=True)
        if code:
            failed.append(name)
    print('测试 %d 项，失败 %d 项' % (len(files), len(failed)), flush=True)
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
