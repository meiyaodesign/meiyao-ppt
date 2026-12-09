#!/usr/bin/env python3
"""Exercise semantic reapproval, retry limits and scoped revision behavior."""
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from project_decisions import (approve_outline, record_image_policy, record_image_samples,
                               approve_representative, record_intake, record_design_entry)
from workflow_state import (load, save, require_outline, binding_issues, source_digest,
                            planning_signature, ensure_policy_current)
from workflow_control import check_budget, record_attempt, run_bounded, feedback
from task_preflight import check_task
from template_selector import validate_selection


class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.deck = Path(self.tmp.name)
        self.plan_path = self.deck / 'plan/plan.json'
        save(self.plan_path, {'source': {'file': 'fixture.md'}, 'pages': [dict(no=1, title='一', items=[{'text': '内容一'}]),
                                      dict(no=2, title='二', items=[{'text': '内容二'}])]})
        with redirect_stdout(io.StringIO()):
            record_design_entry(self.deck, 'custom', '商务风', 'user-choice',
                                '测试明确完全原创、不查参考库', reference_policy='none')
            approve_outline(self.deck, 'yes', '1', '用户确认', visuals_evidence='要生成第一页配图')
            record_image_policy(self.deck, 'yes', '1', '指定工具', '用户授权第一页')

    def mutate(self, fn):
        plan = load(self.plan_path)
        fn(plan)
        save(self.plan_path, plan)

    def test_layout_and_module_count_do_not_revoke_content_approval(self):
        original_signature = planning_signature(load(self.plan_path))
        self.mutate(lambda plan: plan['pages'][0].update(
            layout='cards', template_slide=3, template_modules={'columns': 5},
            color='#fff', style='minimal', font='TestFont', x=10, y=20,
            notes={'speaker_tips': '仅演讲提示，不属于页面正文'}))
        self.assertEqual(planning_signature(load(self.plan_path)), original_signature)
        self.assertEqual(require_outline(self.deck)['status'], 'approved')
        self.assertEqual(binding_issues(self.deck), [])

    def test_unregistered_body_fields_invalidate_content_and_capacity_signatures(self):
        values = {
            'subtitle': '新增副标题',
            'tiles': [{'title': '新增卡片', 'text': '正文'}],
            'formula': 'ROI = 收益 / 投入',
            'chart': {'series': [1, 2, 3]},
            'gallery': ['assets/example.png'],
            'visual_brief': '新增视觉说明',
        }
        for field, value in values.items():
            with self.subTest(field=field):
                original = self.plan_path.read_text()
                before = planning_signature(load(self.plan_path))
                self.mutate(lambda plan: plan['pages'][0].update({field: value}))
                self.assertNotEqual(planning_signature(load(self.plan_path)), before)
                with self.assertRaises(SystemExit):
                    require_outline(self.deck)
                self.plan_path.write_text(original)
                with redirect_stdout(io.StringIO()):
                    approve_outline(self.deck, 'yes', '1', '用户确认新修订',
                                    visuals_evidence='第一页仍要配图')

    def test_speaker_script_is_content_but_other_notes_are_metadata(self):
        original = self.plan_path.read_text()
        self.mutate(lambda plan: plan['pages'][0].update(notes={'script': '新增讲稿正文'}))
        with self.assertRaises(SystemExit):
            require_outline(self.deck)
        self.plan_path.write_text(original)
        with redirect_stdout(io.StringIO()):
            approve_outline(self.deck, 'yes', '1', '用户确认恢复',
                            visuals_evidence='第一页仍要配图')

    def test_outline_requires_visual_authority_and_evidence(self):
        before = (self.deck / 'outline-approval.json').read_bytes()
        with self.assertRaises(SystemExit) as exc:
            approve_outline(self.deck, 'yes', '1', '用户确认', visuals_evidence='  ')
        self.assertIn('visuals-evidence', str(exc.exception))
        with self.assertRaises(SystemExit) as exc:
            approve_outline(self.deck, 'yes', '1', '用户确认',
                            visuals_authority='agent-inferred', visuals_evidence='第一页配图')
        self.assertIn('visuals-authority', str(exc.exception))
        self.assertEqual((self.deck / 'outline-approval.json').read_bytes(), before)
        approval_path = self.deck / 'outline-approval.json'
        approval = load(approval_path)
        approval.pop('visuals_evidence')
        save(approval_path, approval)
        with self.assertRaises(SystemExit) as exc:
            require_outline(self.deck)
        self.assertIn('visuals_evidence', str(exc.exception))

    def test_reorder_invalidates_and_ids_preserve_image_identity(self):
        original = load(self.plan_path)
        first_id = original['pages'][0]['page_id']
        self.mutate(lambda plan: plan['pages'].reverse())
        with self.assertRaises(SystemExit):
            require_outline(self.deck)
        self.assertEqual(load(self.deck / 'image-policy.json')['status'], 'stale')
        self.assertFalse(load(self.deck / 'image-policy.json')['batch_generation_allowed'])
        with redirect_stdout(io.StringIO()):
            approve_outline(self.deck, 'yes', '2', '用户确认调整页序', visuals_evidence='要生成第二页配图')
        self.assertEqual(load(self.deck/'outline-approval.json')['visual_page_ids'], [first_id])
        self.assertTrue(binding_issues(self.deck))
        with redirect_stdout(io.StringIO()):
            record_image_policy(self.deck, 'yes', '2', '指定工具', '按原页面授权重新对齐')
        self.assertEqual(load(self.deck/'image-policy.json')['image_page_ids'], [first_id])

    def test_visual_scope_change_with_same_content_invalidates_image_policy(self):
        with redirect_stdout(io.StringIO()):
            approve_outline(self.deck, 'yes', '2', '用户调整插图范围',
                            visuals_evidence='改为第二页配图')
        self.assertEqual(load(self.deck / 'image-policy.json')['status'], 'stale')
        with self.assertRaises(SystemExit):
            ensure_policy_current(self.deck)
        self.assertTrue(any('插图范围' in issue for issue in binding_issues(self.deck)))
        with redirect_stdout(io.StringIO()):
            record_image_policy(self.deck, 'yes', '2', '指定工具', '按新范围重新授权')
        ensure_policy_current(self.deck)
        with redirect_stdout(io.StringIO()):
            approve_outline(self.deck, 'no', '', '用户取消插图',
                            visuals_evidence='这版不配图')
        self.assertEqual(load(self.deck / 'image-policy.json')['status'], 'stale')
        with self.assertRaises(SystemExit):
            ensure_policy_current(self.deck)
        with redirect_stdout(io.StringIO()):
            record_image_policy(self.deck, 'no', '', '', '确认不生成')
        ensure_policy_current(self.deck)

    def test_add_remove_and_edit_require_reapproval(self):
        for kind in ('add', 'remove', 'content'):
            with self.subTest(kind=kind):
                original = self.plan_path.read_text()
                if kind == 'add':
                    self.mutate(lambda plan: plan['pages'].append({'no': 3, 'title': '新页'}))
                elif kind == 'remove':
                    self.mutate(lambda plan: plan['pages'].pop())
                else:
                    self.mutate(lambda plan: plan['pages'][0]['items'][0].update(text='实质修改'))
                with self.assertRaises(SystemExit):
                    require_outline(self.deck)
                self.plan_path.write_text(original)
                with redirect_stdout(io.StringIO()):
                    approve_outline(self.deck, 'yes', '1', '用户确认新修订', visuals_evidence='第一页要配图')

    def test_sample_approval_alone_never_allows_batch(self):
        sample = self.deck / 'sample.png'
        sample.write_bytes(b'fixture')
        with redirect_stdout(io.StringIO()):
            record_image_samples(self.deck, 'approved', '1', [str(sample)], True, '样张确认')
        self.assertFalse(load(self.deck/'image-policy.json')['batch_generation_allowed'])
        save(self.deck/'build/representative-validation.json', {'status': 'passed'})
        with redirect_stdout(io.StringIO()):
            approve_representative(self.deck, 'approve', '用户确认', 'approved', '1', [str(sample)], True)
        self.assertTrue(load(self.deck/'image-policy.json')['batch_generation_allowed'])
        with self.assertRaises(SystemExit):
            record_image_samples(self.deck, 'approved', '2', [str(sample)], True, '范围外')
        with redirect_stdout(io.StringIO()):
            approve_representative(self.deck, 'revise', '用户要求改动', 'rejected', '1', [], False)
        self.assertFalse(load(self.deck/'image-policy.json')['batch_generation_allowed'])

    def test_representative_approval_requires_note(self):
        save(self.deck/'build/representative-validation.json', {'status': 'passed'})
        with self.assertRaises(SystemExit):
            approve_representative(self.deck, 'approve', '  ')

    def test_modified_source_invalidates_representative_evidence(self):
        source = self.deck/'representative'
        source.mkdir()
        html = source/'01.html'
        html.write_text('original')
        pptx = self.deck/'representative.pptx'
        pptx.write_bytes(b'fixture')
        report = dict(status='passed', file=str(pptx), pptx_sha256=hashlib.sha256(pptx.read_bytes()).hexdigest(),
                      source_directory=str(source), source_sha256=source_digest(source))
        save(self.deck/'build/representative-validation.json', report)
        html.write_text('changed')
        with self.assertRaises(SystemExit):
            approve_representative(self.deck, 'approve', '用户确认')

    def test_retry_strategy_limit_total_limit_and_human_revision(self):
        for _ in range(2):
            record_attempt(self.deck, 'mapping', '问题', '同一策略', 'unchanged', '没有改善')
        with self.assertRaises(SystemExit):
            check_budget(self.deck, 'mapping', '问题', '同一策略')
        check_budget(self.deck, 'mapping', '问题', '新策略')
        record_attempt(self.deck, 'mapping', '问题', '新策略', 'improved', '部分改善')
        with self.assertRaises(SystemExit):
            check_budget(self.deck, 'mapping', '问题', '第三种策略')
        record_attempt(self.deck, 'mapping', '问题', '用户新意见', 'user-revision', '用户指定新模板')
        check_budget(self.deck, 'mapping', '问题', '第三种策略')

    def test_timeout_terminates_command(self):
        code = run_bounded([sys.executable, '-c', 'import time; time.sleep(5)'], .05)
        self.assertEqual(code, 124)

    def test_feedback_routes_without_revoking_unaffected_outline(self):
        record = feedback(self.deck, 'local', [1], '修改第一张图片')
        self.assertEqual(record['page_ids'], [load(self.plan_path)['pages'][0]['page_id']])
        require_outline(self.deck)
        feedback(self.deck, 'direction', ['all'], '换视觉方向')
        require_outline(self.deck)
        feedback(self.deck, 'outline', ['all'], '加一页')
        with self.assertRaises(SystemExit):
            require_outline(self.deck)

    def test_external_template_hash_is_checked(self):
        path = self.deck/'brand.pptx'
        path.write_bytes(b'fixture')
        payload = dict(mode='template', source_kind='external', workflow='one-version', skip_direction_comparison=True,
                       template={'path':str(path), 'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
        validate_selection(payload, {})
        path.write_bytes(b'changed')
        with self.assertRaises(SystemExit):
            validate_selection(payload, {})

    def test_external_template_enters_mapping_and_requires_preflight_for_build(self):
        from pptx import Presentation
        from pptx.util import Inches, Pt
        scripts = Path(__file__).resolve().parents[1] / 'scripts'
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        for i, text in enumerate(('模板标题', '模板正文')):
            shape = slide.shapes.add_textbox(Inches(1), Inches(1+i), Inches(6), Inches(.8))
            shape.text = text
            shape.text_frame.paragraphs[0].runs[0].font.size = Pt(30 if i == 0 else 16)
        template = self.deck/'external.pptx'
        prs.save(template)
        # Existing content needs three slots per page: one title and one item.
        for script, args in [
            ('template_selector.py', ['external', str(template), '--deck', str(self.deck), '--note', '用户提供外部模板']),
            ('map_template_pages.py', [str(self.plan_path), '--template', str(self.deck/'template/template.json')]),
            ('render_plan.py', [str(self.plan_path), '--out', str(self.deck/'representative'),
                                '--template', str(self.deck/'template/template.json')])]:
            result = subprocess.run([sys.executable, str(scripts/script), *args], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(load(self.deck/'template/page-map.json')['status'], 'mapped')
        result = subprocess.run([sys.executable, str(scripts/'build_deck.py'), '--src', str(self.deck/'representative'),
                                 '--out', str(self.deck/'output.pptx')], capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('预检未就绪', result.stderr)

    def test_actual_font_substitution_blocks_ready(self):
        with patch('task_preflight.resolve_fonts', return_value={'TestFont': ['/font.ttf']}), \
             patch('task_preflight.probe_fonts', return_value={'status': 'font-substitution'}), \
             patch('platform_compat.find_chrome', return_value=sys.executable), \
             patch('platform_compat.chrome_version', return_value='test'), \
             patch('real_render.find_soffice', return_value=None):
            report = check_task(self.deck, extra_fonts=['TestFont'], probe=True, force=True)
            self.assertEqual(report['status'], 'needs-action')
            report = check_task(self.deck, extra_fonts=['TestFont'], probe=True,
                                manual_note='用户已用 PowerPoint 核对字体正常', force=True)
            self.assertEqual(report['status'], 'ready')

    def test_intake_records_page_target_and_rewrite(self):
        with redirect_stdout(io.StringIO()):
            record_intake(self.deck, ['产品能力'], '客户', '产品演示', '标准说明', '', '8-12', 'polish')
        value = load(self.deck/'intake-choices.json')
        self.assertEqual(value['page_target'], '8-12')
        self.assertEqual(value['rewrite_permission'], 'polish')
        with self.assertRaises(SystemExit):
            record_intake(self.deck, ['内容'], '受众', '用途', '标准说明', '', '12-8')


if __name__ == '__main__':
    unittest.main()
