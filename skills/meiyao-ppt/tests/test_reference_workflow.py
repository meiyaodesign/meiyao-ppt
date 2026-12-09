#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Automatic built-in references are the default for non-template projects."""
from contextlib import redirect_stdout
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
from project_decisions import (approve_outline, record_design_entry,
                               record_reference_review)
from workflow_state import (load, save, require_reference_review,
                            reference_review_issues)


class ReferenceWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.deck = Path(self.tmp.name) / 'deck'
        self.plan_path = self.deck / 'plan/plan.json'
        save(self.plan_path, {'source': {'file': 'fixture.md'}, 'pages': [
            {'no': 1, 'title': '项目封面', 'layout': 'cover', 'relation': 'frame',
             'items': [{'text': '副标题'}]},
            {'no': 2, 'title': '季度指标', 'layout': 'table', 'relation': 'comparison',
             'items': [{'text': '同口径对比'}], 'table': {'rows': [['指标', '数值']]}},
        ]})
        with redirect_stdout(io.StringIO()):
            record_design_entry(self.deck, 'custom', '商务方向', 'user-choice',
                                '用户选择不套模板、不指定参考')
            approve_outline(self.deck, 'no', '', '用户确认大纲', visuals_evidence='用户确认这套不配图')

    def cli(self, script, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                              capture_output=True, text=True, timeout=60)

    def make_map(self, extra=()):
        result = self.cli('reference_map.py', self.plan_path, '--out',
                          self.deck / 'reference-map.md', *extra)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return load(self.deck / 'reference-map.json')

    def make_review(self, opened=True):
        mapping = self.make_map()
        pages = []
        for row in mapping['pages']:
            refs = row.get('refs') or []
            if not refs:
                pages.append({'page_id': row['page_id'], 'status': 'gap',
                              'reason': '该页没有结构相近的候选',
                              'original_approach': '按内容关系原创组织'})
                continue
            ref = refs[0]
            pages.append({'page_id': row['page_id'], 'status': 'used',
                          'source': ref['source_path'], 'opened': opened,
                          'borrow': '借用主次分区与对齐关系',
                          'adapt': '按当前字量调整栏宽',
                          'implementation': '代表页主体分区与证据列'})
        path = self.deck / 'reference-review-input.json'
        save(path, {'pages': pages})
        with redirect_stdout(io.StringIO()):
            record_reference_review(self.deck, path)
        return mapping

    def use_original(self):
        with redirect_stdout(io.StringIO()):
            record_design_entry(self.deck, 'custom', '完全原创方向', 'user-choice',
                                '用户明确说完全原创、不查参考库', reference_policy='none')

    def test_custom_defaults_to_auto_and_blocks_render_before_review(self):
        self.assertEqual(load(self.deck / 'design-entry.json')['reference_policy'], 'auto')
        out = self.deck / 'representative'
        result = self.cli('render_plan.py', self.plan_path, '--out', out, '--style', 'l2')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('参考', result.stdout + result.stderr)
        self.assertFalse(out.exists())

    def test_template_is_primary_reference_and_skips_auto_map(self):
        from template_selector import choose, load_catalog
        item = load_catalog()['templates'][0]
        with redirect_stdout(io.StringIO()):
            choose(item['id'], self.deck)
        self.assertEqual(load(self.deck / 'design-entry.json')['reference_policy'], 'template')
        self.assertEqual(reference_review_issues(self.deck), [])

    def test_template_supplemental_reference_requires_explicit_auto_policy(self):
        from template_selector import choose, load_catalog
        item = load_catalog()['templates'][0]
        with redirect_stdout(io.StringIO()):
            choose(item['id'], self.deck)
            record_design_entry(self.deck, 'template', item['name'], 'user-choice',
                                '用户要求模板之外再补充参考', reference_policy='auto')
        self.assertTrue(any('参考' in issue for issue in reference_review_issues(self.deck)))

    def test_reviewed_builtin_references_allow_render(self):
        self.make_review()
        self.assertEqual(require_reference_review(self.deck)['status'], 'reviewed')
        out = self.deck / 'representative'
        result = self.cli('render_plan.py', self.plan_path, '--out', out, '--style', 'l2')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((out / '01.html').is_file())

    def test_explicit_original_opt_out_allows_render_without_map(self):
        self.use_original()
        self.assertEqual(require_reference_review(self.deck)['status'], 'not-required')
        out = self.deck / 'representative'
        result = self.cli('render_plan.py', self.plan_path, '--out', out, '--style', 'l2')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_direction_approval_preserves_structural_reference_review(self):
        self.make_review()
        with redirect_stdout(io.StringIO()):
            record_design_entry(self.deck, 'custom', '已选红白编辑方向', 'user-choice',
                                '用户确认 A 方向')
        self.assertEqual(require_reference_review(self.deck)['status'], 'reviewed')

    def test_layout_change_stales_reference_review(self):
        self.make_review()
        plan = load(self.plan_path)
        plan['pages'][0]['layout'] = 'bullets'
        save(self.plan_path, plan)
        self.assertTrue(reference_review_issues(self.deck))
        self.assertEqual(load(self.deck / 'reference-review.json')['status'], 'stale')

    def test_used_reference_requires_actual_open_record(self):
        self.make_map()
        mapping = load(self.deck / 'reference-map.json')
        ref = mapping['pages'][0]['refs'][0]
        review = self.deck / 'unopened.json'
        save(review, {'pages': [
            {'page_id': mapping['pages'][0]['page_id'], 'status': 'used',
             'source': ref['source_path'], 'opened': False,
             'borrow': '分区', 'adapt': '留白', 'implementation': '代表页'},
            {'page_id': mapping['pages'][1]['page_id'], 'status': 'gap',
             'reason': '无匹配', 'original_approach': '原创'},
        ]})
        with self.assertRaises(SystemExit):
            record_reference_review(self.deck, review)

    def test_no_builtin_map_cannot_satisfy_auto_policy(self):
        self.make_map(['--no-builtin'])
        mapping = load(self.deck / 'reference-map.json')
        self.assertFalse(mapping['builtin_index'])
        review = self.deck / 'review.json'
        save(review, {'pages': [
            {'page_id': row['page_id'], 'status': 'gap',
             'reason': '测试跳过内置库', 'original_approach': '原创'}
            for row in mapping['pages']]})
        with self.assertRaises(SystemExit):
            record_reference_review(self.deck, review)

    def test_existing_pptx_requires_visual_redesign_audit_even_when_original(self):
        inventory = self.deck / 'ingest/pptx/inventory.json'
        save(inventory, {'slides': [{'no': 1, 'layout': 'Title Slide',
                                    'text': ['旧封面'], 'tables': [], 'charts': [],
                                    'images': [{'name': '证据图', 'path': 'media/evidence.png',
                                                'left_px': 100, 'top_px': 200,
                                                'width_px': 120, 'height_px': 90}]}]})
        self.use_original()
        self.assertTrue(any('redesign-audit' in issue for issue in reference_review_issues(self.deck)))
        audit = self.deck / 'plan/redesign-audit.json'
        result = self.cli('redesign_audit.py', 'init', '--inventory', inventory,
                          '--out', audit)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = self.cli('redesign_audit.py', 'check', '--inventory', inventory,
                          '--audit', audit)
        self.assertNotEqual(result.returncode, 0)
        payload = load(audit)
        payload['slides'][0].update(current_type='cover', visual_checked=True,
                                    current_issues=['标题层级不清'],
                                    preserve=['原有结论'], change=['重排标题与留白'])
        save(audit, payload)
        result = self.cli('redesign_audit.py', 'check', '--inventory', inventory,
                          '--audit', audit)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('目标尺寸', result.stdout + result.stderr)
        payload['slides'][0]['image_actions'][0].update(
            role='evidence', target_rect_px=[900, 180, 520, 620],
            reason='原图仅 120px 宽，放大为可读证据并移到右侧主视觉区')
        save(audit, payload)
        result = self.cli('redesign_audit.py', 'check', '--inventory', inventory,
                          '--audit', audit)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(require_reference_review(self.deck)['status'], 'not-required')

    def test_quick_gate_does_not_skip_reference_assets(self):
        self.make_review()
        (self.deck / 'ingest').mkdir(exist_ok=True)
        (self.deck / 'ingest/content.md').write_text('内容', encoding='utf-8')
        (self.deck / 'brief.md').write_text('简报', encoding='utf-8')
        (self.deck / 'content-ledger.md').write_text('账本', encoding='utf-8')
        (self.deck / 'plan/expression-units.md').write_text('表达单元', encoding='utf-8')
        (self.deck / 'plan/script.md').write_text('提纲', encoding='utf-8')
        (self.deck / 'asset-map.md').write_text('素材', encoding='utf-8')
        (self.deck / 'direction-approved.md').write_text('已选方向', encoding='utf-8')
        (self.deck / 'style.md').write_text('风格', encoding='utf-8')
        (self.deck / 'tone.txt').write_text('light', encoding='utf-8')
        for script, args in [
            ('project_decisions.py', ['intake', '--deck', self.deck, '--focus', '重点',
                                      '--audience', '客户', '--purpose', '汇报',
                                      '--depth', '标准说明']),
            ('project_decisions.py', ['capacity', '--deck', self.deck,
                                      '--status', 'clear', '--note', '容量可读']),
            ('project_decisions.py', ['image-policy', '--deck', self.deck,
                                      '--generate', 'no', '--note', '不生成图片']),
        ]:
            result = self.cli(script, *args)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = self.cli('gate.py', self.deck, '--stage', '5-assets', '--mode', 'quick',
                          '--variants', '1')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        (self.deck / 'reference-review.json').unlink()
        result = self.cli('gate.py', self.deck, '--stage', '5-assets', '--mode', 'quick',
                          '--variants', '1')
        self.assertNotEqual(result.returncode, 0)


if __name__ == '__main__':
    unittest.main()
