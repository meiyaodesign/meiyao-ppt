#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for fail-closed workflow and audit boundaries."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))
from project_decisions import (approve_outline, record_capacity, record_design_entry,
                               record_intake, record_reference_review)
from redesign_audit import initialize, validate
from workflow_state import load, save, reference_review_issues, redesign_audit_issues
import reference_map


class WorkflowEdgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def cli(self, script, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                              capture_output=True, text=True, timeout=60)

    def test_stale_capacity_blocks_stage_gate_after_outline_reapproval(self):
        deck = self.root / 'capacity'
        plan = deck / 'plan/plan.json'
        save(plan, {'pages': [{'no': 1, 'title': '标题', 'items': [{'text': '内容'}]}]})
        (deck / 'ingest').mkdir(parents=True)
        (deck / 'ingest/content.md').write_text('内容', encoding='utf-8')
        (deck / 'plan/expression-units.md').write_text('单元', encoding='utf-8')
        (deck / 'plan/script.md').write_text('提纲', encoding='utf-8')
        (deck / 'brief.md').write_text('简报', encoding='utf-8')
        (deck / 'content-ledger.md').write_text('账本', encoding='utf-8')
        with redirect_stdout(io.StringIO()):
            record_design_entry(deck, 'custom', '方向', 'user-choice', '明确原创',
                                reference_policy='none')
            record_intake(deck, ['重点'], '受众', '用途', '标准说明', '')
            record_capacity(deck, 'clear', '', '可读')
            approve_outline(deck, 'no', '', '确认', visuals_evidence='用户确认不配图')
        current = load(plan)
        current['pages'][0]['items'][0]['text'] = '新增内容' * 30
        save(plan, current)
        with redirect_stdout(io.StringIO()):
            approve_outline(deck, 'no', '', '重新确认', visuals_evidence='用户重新确认仍不配图')
        result = self.cli('gate.py', deck, '--stage', '3-plan')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('capacity-check.json', result.stdout + result.stderr)

    def test_empty_page_is_error_in_both_visual_tools(self):
        html = self.root / 'empty.html'
        html.write_text('<!doctype html><html><head><style>.stage{width:1600px;'
                        'height:900px;background:#fff}</style></head><body>'
                        '<div class="stage"></div></body></html>', encoding='utf-8')
        for script in ('visual_qa.py', 'lint_pages.py'):
            result = self.cli(script, html, '--out', self.root / script)
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('empty-page', result.stdout + result.stderr)

    def test_media_hash_change_stales_redesign_audit(self):
        deck = self.root / 'redesign'
        inventory = deck / 'ingest/pptx/inventory.json'
        media = inventory.parent / 'evidence.png'
        media.parent.mkdir(parents=True)
        media.write_bytes(b'original')
        import hashlib
        save(inventory, {'source_sha256': 'source-hash', 'slides': [{
            'no': 1, 'layout': 'Title', 'text': ['标题'], 'tables': [], 'charts': [],
            'images': [{'name': '证据', 'path': 'evidence.png', 'left_px': 1,
                        'top_px': 2, 'width_px': 3, 'height_px': 4,
                        'sha256': hashlib.sha256(b'original').hexdigest()}],
        }]})
        audit = deck / 'plan/redesign-audit.json'
        initialize(inventory, audit)
        payload = load(audit)
        row = payload['slides'][0]
        row.update(current_type='cover', visual_checked=True, current_issues=['图小'],
                   preserve=['标题'], change=['放大'])
        row['image_actions'][0].update(role='evidence', target_rect_px=[10, 20, 300, 400],
                                       reason='放大证据')
        save(audit, payload)
        validate(inventory, audit)
        media.write_bytes(b'changed!')
        with self.assertRaises(SystemExit):
            validate(inventory, audit)
        self.assertTrue(any('媒体' in issue for issue in redesign_audit_issues(deck)))

    def test_empty_reference_decisions_fail_closed(self):
        deck = self.root / 'reference'
        plan = deck / 'plan/plan.json'
        save(plan, {'pages': [{'no': 1, 'title': '封面', 'layout': 'cover',
                               'relation': 'frame', 'items': []}]})
        with redirect_stdout(io.StringIO()):
            record_design_entry(deck, 'custom', '方向', 'user-choice',
                                '不套模板、不指定参考')
            approve_outline(deck, 'no', '', '确认', visuals_evidence='用户确认不配图')
        with redirect_stdout(io.StringIO()):
            reference_map.main([str(plan), '--out', str(deck / 'reference-map.md')])
        mapping = load(deck / 'reference-map.json')
        ref = mapping['pages'][0]['refs'][0]
        review = deck / 'review-input.json'
        save(review, {'pages': [{
            'page_id': mapping['pages'][0]['page_id'], 'status': 'used',
            'source': ref['source_path'], 'opened': True, 'borrow': '分区',
            'adapt': '留白', 'implementation': '代表页',
        }]})
        with redirect_stdout(io.StringIO()):
            record_reference_review(deck, review)
        payload = load(deck / 'reference-review.json')
        payload['pages'] = []
        save(deck / 'reference-review.json', payload)
        self.assertTrue(reference_review_issues(deck))


if __name__ == '__main__':
    unittest.main()
