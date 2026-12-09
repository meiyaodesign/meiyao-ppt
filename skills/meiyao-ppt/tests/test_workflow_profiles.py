#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Workflow profiles, stage timings, and page-level incremental snapshots."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))
from incremental_cache import dirty_pages, source_key, write_snapshot
from workflow_profiles import get_profile, recommend, set_profile
from workflow_control import record_timing
from workflow_state import load, save


class WorkflowProfileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.deck = Path(self.tmp.name)

    def test_recommend_quick_standard_deep(self):
        save(self.deck / 'plan/plan.json', {'pages': [
            {'no': 1, 'title': '简短主题', 'items': [{'text': '一句话'}]},
        ]})
        self.assertEqual(recommend(self.deck)[0], 'quick')
        save(self.deck / 'plan/plan.json', {'pages': [
            {'no': i, 'title': '内容页', 'items': [{'text': '说明'}]} for i in range(1, 11)
        ]})
        self.assertEqual(recommend(self.deck)[0], 'standard')
        save(self.deck / 'plan/plan.json', {'pages': [
            {'no': i, 'title': '复杂页', 'table': {'rows': [['指标', '数值']]}} for i in range(1, 7)
        ]})
        self.assertEqual(recommend(self.deck)[0], 'deep')

    def test_set_and_show_profile(self):
        payload = set_profile(self.deck, 'standard', '常规汇报，保留代表页验证')
        self.assertEqual(payload['profile'], 'standard')
        self.assertEqual(get_profile(self.deck)['rules']['quality_threshold'], 75)
        result = subprocess.run([sys.executable, str(SCRIPTS / 'workflow_profiles.py'),
                                 'show', '--deck', str(self.deck)],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('standard', result.stdout)

    def test_gate_uses_profile_default_mode(self):
        save(self.deck / 'plan/plan.json', {'pages': [{'no': 1, 'title': '封面', 'items': []}]})
        with contextlib.redirect_stdout(io.StringIO()):
            from project_decisions import record_design_entry
            record_design_entry(self.deck, 'custom', '简洁方向', 'user-choice',
                                '用户选择自定义一版', reference_policy='none')
        set_profile(self.deck, 'quick', '短篇幅简单主题')
        result = subprocess.run([sys.executable, str(SCRIPTS / 'gate.py'), str(self.deck),
                                 '--stage', '0-visual'], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('quick', (self.deck / 'gate.md').read_text(encoding='utf-8'))

    def test_profile_enables_quality_score_gate(self):
        from gate import quality_score_issues
        set_profile(self.deck, 'standard', '常规汇报')
        profile = get_profile(self.deck)
        self.assertTrue(quality_score_issues(self.deck, profile))
        save(self.deck / 'build/quality-score.json', {
            'profile': 'standard', 'status': 'ready-for-review',
        })
        self.assertEqual(quality_score_issues(self.deck, profile), [])
        save(self.deck / 'build/quality-score.json', {
            'profile': 'standard', 'status': 'needs-revision',
        })
        self.assertTrue(quality_score_issues(self.deck, profile))


class IncrementalCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.deck = self.root / 'deck'
        self.slides = self.root / 'slides'
        self.slides.mkdir()
        (self.slides / 'style.css').write_text('.stage{color:#111}', encoding='utf-8')
        self.page = self.slides / '01.html'
        self.page.write_text('<html><head><link rel="stylesheet" href="style.css"></head>'
                             '<body><div class="stage">页面一</div></body></html>', encoding='utf-8')
        self.out = self.root / 'shots'
        self.out.mkdir()
        self.png = self.out / '01.png'
        self.png.write_bytes(b'png')

    def test_source_key_tracks_html_css_and_assets(self):
        first = source_key(self.page)
        (self.slides / 'style.css').write_text('.stage{color:#222}', encoding='utf-8')
        self.assertNotEqual(source_key(self.page), first)
        (self.slides / 'style.css').write_text('.stage{color:#111}', encoding='utf-8')
        (self.slides / 'pic.png').write_bytes(b'pic')
        self.page.write_text(self.page.read_text(encoding='utf-8').replace(
            '<body>', '<body><img src="pic.png">'), encoding='utf-8')
        key = source_key(self.page)
        (self.slides / 'pic.png').write_bytes(b'changed')
        self.assertNotEqual(source_key(self.page), key)

    def test_dirty_detects_only_changed_pages_and_missing_outputs(self):
        files = [str(self.page)]
        outputs = {'01': str(self.png)}
        write_snapshot(self.deck, 'render-pages', files, outputs)
        self.assertEqual(dirty_pages(self.deck, 'render-pages', files, outputs), [])
        second = self.slides / '02.html'
        second.write_text('<div class="stage">页面二</div>', encoding='utf-8')
        outputs['02'] = str(self.out / '02.png')
        dirty = dirty_pages(self.deck, 'render-pages', [str(self.page), str(second)], outputs)
        self.assertEqual(dirty, [str(second.resolve())])
        self.png.unlink()
        dirty = dirty_pages(self.deck, 'render-pages', [str(self.page)], {'01': str(self.png)})
        self.assertEqual(dirty, [str(self.page.resolve())])

    def test_stage_timing_is_persisted(self):
        row = record_timing(self.deck, 'validation', '代表页导出', '修正源文件', 0, 1.25)
        self.assertEqual(row['duration_seconds'], 1.25)
        data = load(self.deck / 'build/workflow-timings.json')
        self.assertEqual(data['entries'][0]['stage'], 'validation')


if __name__ == '__main__':
    unittest.main()
