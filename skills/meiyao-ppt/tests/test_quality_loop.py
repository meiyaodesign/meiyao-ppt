#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Composition contracts, visual scoring, icon planning, and positive examples."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import quality_loop
from workflow_state import load, save


class QualityLoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.deck = self.root / 'deck'
        save(self.deck / 'plan/plan.json', {'pages': [
            {'no': 1, 'page_id': 'p01', 'title': '数据趋势与安全风险',
             'items': [{'text': '用数据说明趋势，并识别安全风险'}],
             'composition_intent': {'takeaway': '先看趋势，再处理风险',
                                    'evidence_reason': '趋势数据与风险清单'}},
        ]})
        self.page = self.root / '01.html'
        self.page.write_text('<html><body><div class="stage">数据趋势与安全风险</div></body></html>',
                             encoding='utf-8')
        self.report = self.root / 'visual.json'
        save(self.report, [{'name': '01', 'issues': [], 'metrics': {
            'fill_ratio': 0.68, 'content_bottom': 720, 'h': 900,
            'max_font': 48, 'min_font': 22, 'evidence_count': 0,
            'evidence_area_ratio': 0, 'icon_sizes': [64],
        }}])

    def complete_contract(self, with_icons=True):
        quality_loop.init_contract(self.deck)
        payload = load(quality_loop.contract_path(self.deck))
        row = payload['pages'][0]
        row.update({
            'takeaway': '先看趋势，再处理风险',
            'primary_evidence': '趋势数据与风险清单',
            'reading_order': '标题 → 趋势 → 风险',
            'focal_ratio': 0.42,
            'density_budget': 'medium',
            'whitespace_role': '在趋势与风险之间建立阅读分隔',
            'icon_plan': ([{'icon': 'chart', 'zone': 'bottom-band', 'reason': '强化数据语义'}]
                          if with_icons else []),
            'positive_examples': [],
            'acceptance': ['主角明确', '证据可读', '无大面积失衡空白'],
            'status': 'ready',
        })
        save(quality_loop.contract_path(self.deck), payload)

    def test_init_and_check_contract(self):
        quality_loop.init_contract(self.deck)
        self.assertTrue(quality_loop.check_contracts(self.deck))
        self.complete_contract()
        self.assertEqual(quality_loop.check_contracts(self.deck), [])

    def test_good_page_scores_ready_for_review(self):
        self.complete_contract()
        payload = quality_loop.score(self.deck, [str(self.page)], str(self.report),
                                     self.root / 'score.json', self.root / 'score.md')
        self.assertEqual(payload['status'], 'ready-for-review')
        self.assertGreaterEqual(payload['overall_score'], 75)

    def test_underfilled_error_blocks_machine_score(self):
        self.complete_contract(with_icons=False)
        report = load(self.report)
        report[0]['issues'] = [{'type': 'underfilled-layout', 'sev': 'error', 'text': '下部空白'}]
        report[0]['metrics']['fill_ratio'] = 0.38
        report[0]['metrics']['content_bottom'] = 420
        report[0]['metrics']['icon_sizes'] = []
        save(self.report, report)
        payload = quality_loop.score(self.deck, [str(self.page)], str(self.report),
                                     self.root / 'score.json', self.root / 'score.md')
        self.assertEqual(payload['status'], 'needs-revision')

    def test_icon_plan_matches_semantics_and_whitespace(self):
        report = load(self.report)
        report[0]['issues'] = [{'type': 'underfilled-layout', 'sev': 'error', 'text': '下部空白'}]
        report[0]['metrics']['fill_ratio'] = 0.42
        report[0]['metrics']['content_bottom'] = 500
        save(self.report, report)
        payload = quality_loop.icon_plan(self.deck, self.page, self.report, self.root / 'icons.json')
        ids = {row['icon'] for row in payload['icons']}
        self.assertIn('chart', ids)
        self.assertIn('shield', ids)
        self.assertTrue(all(28 <= row['size_px'] <= 48 for row in payload['icons']))
        for style in ('template', 'editorial'):
            suggestion = quality_loop.icon_plan(self.deck, self.page, self.report, self.root / 'icons.json', style)
            self.assertEqual(suggestion['icons'], [])
        self.assertTrue(all(row['zone'] == 'bottom-band' for row in payload['icons']))

    def test_positive_example_requires_explicit_approval_and_is_portable(self):
        quality_dir = self.root / 'quality'
        registry = quality_dir / 'positive-examples.json'
        with patch.object(quality_loop, 'QUALITY_DIR', quality_dir), \
             patch.object(quality_loop, 'REGISTRY', registry):
            with self.assertRaises(SystemExit):
                quality_loop.positive_add(self.page, '01', '结构清晰', '数据,风险', '')
            row = quality_loop.positive_add(self.page, '01', '结构清晰', '数据,风险',
                                            '用户明确说这一页可以用')
            self.assertTrue(row['path'].startswith('examples/positive-'))
            self.assertNotIn(str(self.root), row['path'])
            self.assertEqual(quality_loop.positive_list()[0]['id'], row['id'])

    def test_cli_positive_add_rejects_missing_approval_flag(self):
        result = subprocess.run([sys.executable, str(SCRIPTS / 'quality_loop.py'),
                                 'positive-add', '--path', str(self.page), '--page', '01',
                                 '--reason', '结构清晰', '--evidence', '用户认可'],
                                capture_output=True, text=True, timeout=20)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('用户明确认可', result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
