#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for small workflow and diagnostics optimizations."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import platform_compat
import real_render
import reference_map
from workflow_control import check_budget, record_attempt, status_report
from workflow_state import invalidate_downstream, load, require_preflight, save
from task_preflight import check_task


class OptimizationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def cli(self, script, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                              capture_output=True, text=True, timeout=120)

    def test_soffice_lookup_is_shared(self):
        self.assertIs(real_render.find_soffice, platform_compat.find_soffice)

    def test_retry_status_reports_remaining_and_blocker(self):
        deck = self.root / 'deck'
        record_attempt(deck, 'mapping', '问题', '策略A', 'unchanged', '无改善')
        record_attempt(deck, 'mapping', '问题', '策略A', 'unchanged', '仍无改善')
        row = status_report(deck)[0]
        self.assertEqual(row['remaining'], 1)
        self.assertEqual(row['blocked'], 'repeated-strategy')
        result = self.cli('workflow_control.py', 'status', '--deck', deck)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('剩余 1', result.stdout)
        self.assertIn('repeated-strategy', result.stdout)

    def test_timeout_is_separate_from_unchanged_and_keeps_stage_timing(self):
        deck = self.root / 'deck'
        result = self.cli('workflow_control.py', 'run', '--deck', deck,
                          '--stage', 'validation', '--issue', '代表页导出',
                          '--strategy', '延长等待', '--timeout', '0.05', '--',
                          sys.executable, '-c', 'import time; time.sleep(5)')
        self.assertEqual(result.returncode, 124, result.stdout + result.stderr)
        attempt_data = load(deck / 'workflow-attempts.json')
        self.assertEqual(attempt_data['entries'][-1]['result'], 'timeout')
        self.assertIn('超时', attempt_data['entries'][-1]['note'])
        timing = load(deck / 'build/workflow-timings.json')['entries'][-1]
        self.assertEqual(timing['exit_code'], 124)
        self.assertGreaterEqual(timing['duration_seconds'], 0.05)
        record_attempt(deck, 'validation', '代表页导出', '延长等待', 'timeout', '再次超时')
        check_budget(deck, 'validation', '代表页导出', '延长等待')
        row = next(row for row in status_report(deck) if row['issue'] == '代表页导出')
        self.assertEqual(row['last_result'], 'timeout')
        self.assertEqual(row['blocked'], '')
        record_attempt(deck, 'validation', '另一个问题', '策略A', 'unchanged', '首次无改善')
        record_attempt(deck, 'validation', '另一个问题', '策略A', 'timeout', '环境超时')
        check_budget(deck, 'validation', '另一个问题', '策略A')

    def test_preflight_cache_ignores_directory_mtime_but_tracks_font_file(self):
        deck = self.root / 'deck'
        font_dir = self.root / 'fonts'
        font_dir.mkdir()
        font = font_dir / 'TestFont.ttf'
        font.write_bytes(b'font fixture')
        deck.mkdir()
        (deck / 'style.md').write_text('font-family: TestFont;\n', encoding='utf-8')
        cache = deck / 'build/preflight.json'
        with patch('task_preflight.resolve_fonts', return_value={'TestFont': [str(font)]}), \
             patch('platform_compat.find_chrome', return_value=sys.executable), \
             patch('platform_compat.chrome_version', return_value='test'), \
             patch('real_render.find_soffice', return_value=None):
            first = check_task(deck, manual_note='已用 PowerPoint 核对', force=True)
            self.assertEqual(first['status'], 'ready')
            self.assertEqual(first['signature']['font_check_version'], 3)
            self.assertNotIn('font_directories', first['signature'])
            before = cache.read_bytes()
            stamp = font_dir.stat().st_mtime_ns
            os.utime(font_dir, ns=(stamp + 1_000_000, stamp + 1_000_000))
            cached = check_task(deck, manual_note='已用 PowerPoint 核对')
            self.assertEqual(cached['input_sha256'], first['input_sha256'])
            self.assertEqual(cache.read_bytes(), before)
            require_preflight(deck)
            stamp = font.stat().st_mtime_ns
            os.utime(font, ns=(stamp + 1_000_000, stamp + 1_000_000))
            with self.assertRaises(SystemExit) as exc:
                require_preflight(deck)
            self.assertIn('字体文件', str(exc.exception))
            changed = check_task(deck, manual_note='已用 PowerPoint 核对')
            self.assertNotEqual(changed['input_sha256'], first['input_sha256'])
            require_preflight(deck)
            legacy = load(cache)
            legacy['signature'].pop('font_files')
            legacy['signature']['font_directories'] = [[str(font_dir), stamp]]
            save(cache, legacy)
            with self.assertRaises(SystemExit) as exc:
                require_preflight(deck)
            self.assertIn('旧格式', str(exc.exception))

    def test_portable_setup_dry_run_and_check_are_read_only(self):
        root = self.root / 'skill'
        scripts = root / 'scripts'
        scripts.mkdir(parents=True)
        script = scripts / 'portable_setup.py'
        shutil.copy2(SCRIPTS / 'portable_setup.py', script)
        target = root / 'assets.md'
        target.write_text('/Users/old/.codex/skills/meiyao-ppt/assets/x.png\n', encoding='utf-8')
        before = target.read_bytes()
        dry = self.cli(script, '--dry-run')
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn('Matches: 1', dry.stdout)
        self.assertEqual(target.read_bytes(), before)
        check = self.cli(script, '--check')
        self.assertEqual(check.returncode, 1)
        self.assertEqual(target.read_bytes(), before)
        applied = self.cli(script)
        self.assertEqual(applied.returncode, 0, applied.stderr)
        clean = self.cli(script, '--check')
        self.assertEqual(clean.returncode, 0, clean.stderr)

    def test_stale_trace_preserves_first_reason(self):
        deck = self.root / 'deck'
        path = deck / 'image-policy.json'
        save(path, {'status': 'current'})
        invalidate_downstream(deck, '第一次原因')
        invalidate_downstream(deck, '第二次原因')
        value = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(value['first_stale_reason'], '第一次原因')
        self.assertEqual(value['stale_reason'], '第二次原因')
        self.assertTrue(value['first_stale_at'])
        self.assertTrue(value['stale_at'])

    def test_reference_map_summary_and_full_output(self):
        plan = self.root / 'plan.json'
        save(plan, {'pages': [{'no': 1, 'title': '封面', 'layout': 'cover',
                               'relation': 'frame', 'items': []}]})
        out = self.root / 'reference-map.md'
        summary = io.StringIO()
        with redirect_stdout(summary):
            reference_map.main([str(plan), '--out', str(out)])
        self.assertIn('参考短名单', summary.getvalue())
        self.assertNotIn('| 页 | 页型 |', summary.getvalue())
        full = io.StringIO()
        with redirect_stdout(full):
            reference_map.main([str(plan), '--out', str(out), '--full'])
        self.assertIn('| 页 | 页型 |', full.getvalue())

    def test_visual_qa_parallel_jobs_matches_serial(self):
        html = self.root / 'page.html'
        html.write_text('<!doctype html><html><head><style>.stage{position:relative;'
                        'width:1600px;height:900px;background:#fff}.title{position:absolute;'
                        'left:96px;top:120px;font-size:48px;color:#111}</style></head>'
                        '<body><div class="stage"><div class="title">标题</div></div>'
                        '</body></html>', encoding='utf-8')
        reports = []
        for jobs in (1, 2):
            out = self.root / ('qa%d' % jobs)
            result = self.cli('visual_qa.py', html, '--out', out, '--jobs', jobs,
                              '--json', out / 'report.json')
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            reports.append(json.loads((out / 'report.json').read_text(encoding='utf-8')))
        self.assertEqual(reports[0], reports[1])


if __name__ == '__main__':
    unittest.main()
