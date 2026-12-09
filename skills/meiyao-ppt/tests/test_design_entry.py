#!/usr/bin/env python3
"""Design route selection must precede managed rendering and image decisions."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from project_decisions import approve_outline, record_design_entry, record_image_policy, record_intake, record_capacity
from workflow_state import load, save, require_design_entry, design_entry_issues
from workflow_control import feedback


class DesignEntryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.deck = Path(self.temp.name)
        save(self.deck / 'plan/plan.json', {'source': {'file': 'fixture.md'}, 'pages': [
            {'no': 1, 'title': '产品能力', 'layout': 'bullets', 'items': [{'text': '完整说明'}]}]})
        with contextlib.redirect_stdout(io.StringIO()):
            record_design_entry(self.deck, 'custom', '商务方向', 'user-choice',
                                '测试明确完全原创、不查参考库', reference_policy='none')
            approve_outline(self.deck, 'no', '', '用户确认内容大纲', visuals_evidence='这套不用配图')

    def select(self, authority='user-choice', evidence='用户选择自定义方向，一版即可'):
        with contextlib.redirect_stdout(io.StringIO()):
            return record_design_entry(self.deck, 'custom', '商务方向', authority, evidence,
                                       reference_policy='none')

    def cli(self, script, *args):
        return subprocess.run([sys.executable, str(ROOT/'scripts'/script), *map(str, args)],
                              capture_output=True, text=True, timeout=20)

    def test_outline_and_old_direction_md_do_not_count_as_entry(self):
        (self.deck/'design-entry.json').unlink()
        (self.deck/'direction-approved.md').write_text('自定义商务风，代理自行决定')
        self.assertTrue(design_entry_issues(self.deck))
        with self.assertRaises(SystemExit):
            require_design_entry(self.deck)
        with self.assertRaises(SystemExit):
            record_image_policy(self.deck, 'no', '', '', '不生成图片')

    def test_missing_entry_blocks_render_and_build_before_creating_output(self):
        (self.deck/'design-entry.json').unlink()
        src = self.deck/'slides'
        src.mkdir()
        (src/'01.html').write_text('<div class="stage">test</div>')
        for script, args in [
            ('render_plan.py', [self.deck/'plan/plan.json', '--out', self.deck/'representative']),
            ('build_deck.py', ['--src', src, '--out', self.deck/'output.pptx'])]:
            result = self.cli(script, *args)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('尚未选择设计入口', result.stdout + result.stderr)
        self.assertFalse((self.deck/'representative').exists())
        self.assertFalse((self.deck/'output.pptx').exists())

    def test_selected_custom_renders_without_asking_for_another_choice(self):
        self.select('inherited', '此前用户已明确选定自定义商务风一版')
        result = self.cli('render_plan.py', self.deck/'plan/plan.json', '--out', self.deck/'representative')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.deck/'representative/01.html').is_file())

    def test_explicit_delegation_allowed_but_missing_evidence_rejected(self):
        self.select('delegated', '设计入口由你决定，直接做一版')
        self.assertEqual(require_design_entry(self.deck)['authority'], 'delegated')
        with self.assertRaises(SystemExit):
            self.select('delegated', ' ')

    def test_no_visuals_still_requires_evidence_and_records_authority(self):
        before = (self.deck / 'outline-approval.json').read_bytes()
        with self.assertRaises(SystemExit) as exc:
            approve_outline(self.deck, 'no', '', '用户确认内容', visuals_evidence='  ')
        self.assertIn('visuals-evidence', str(exc.exception))
        self.assertEqual((self.deck / 'outline-approval.json').read_bytes(), before)
        with contextlib.redirect_stdout(io.StringIO()):
            approve_outline(self.deck, 'no', '', '用户确认内容',
                            visuals_authority='delegated', visuals_evidence='由你决定，这版不用配图')
        approval = load(self.deck / 'outline-approval.json')
        self.assertEqual(approval['schema_version'], 3)
        self.assertEqual(approval['visuals_authority'], 'delegated')
        self.assertEqual(approval['visuals_evidence'], '由你决定，这版不用配图')

    def test_task_type_defaults_to_generate_and_accepts_beautify(self):
        self.assertEqual(require_design_entry(self.deck)['task_type'], 'generate')
        with contextlib.redirect_stdout(io.StringIO()):
            record_design_entry(self.deck, 'custom', '美化方向', 'user-choice',
                                '用户要求美化现有 PPT', reference_policy='none',
                                task_type='beautify')
        self.assertEqual(require_design_entry(self.deck)['task_type'], 'beautify')
        with self.assertRaises(SystemExit):
            record_design_entry(self.deck, 'custom', '方向', 'user-choice', '测试',
                                reference_policy='none', task_type='invalid')

    def test_template_choice_records_beautify_task_type(self):
        from template_selector import choose, load_catalog
        item = load_catalog()['templates'][0]
        with contextlib.redirect_stdout(io.StringIO()):
            choose(item['id'], self.deck, task_type='beautify')
        self.assertEqual(require_design_entry(self.deck)['task_type'], 'beautify')

    def test_template_choice_defaults_to_template_as_primary_reference(self):
        from template_selector import choose, load_catalog
        item = load_catalog()['templates'][0]
        with contextlib.redirect_stdout(io.StringIO()):
            choose(item['id'], self.deck)
        entry = require_design_entry(self.deck)
        self.assertEqual(entry['reference_policy'], 'template')
        self.assertEqual(load(self.deck / 'template-selection.json')['reference_policy'], 'template')

    def test_reference_mode_records_actual_reference(self):
        with contextlib.redirect_stdout(io.StringIO()):
            record_design_entry(self.deck, 'reference', '用户参考图：借配色与模块造型',
                                'inherited', '用户要求借鉴此图，不套用模板')
        self.assertEqual(require_design_entry(self.deck)['mode'], 'reference')

    def test_template_route_binds_the_specific_selection(self):
        from template_selector import selection_payload, load_catalog
        catalog = load_catalog()
        selection = selection_payload(catalog['templates'][0])
        save(self.deck/'template-selection.json', selection)
        self.assertTrue(design_entry_issues(self.deck))
        with contextlib.redirect_stdout(io.StringIO()):
            record_design_entry(self.deck, 'template', selection['template']['name'],
                                'user-choice', '用户选择此模板')
        self.assertEqual(require_design_entry(self.deck)['mode'], 'template')
        save(self.deck/'template-selection.json', selection_payload(catalog['templates'][1]))
        with self.assertRaises(SystemExit):
            require_design_entry(self.deck)

    def test_direction_feedback_revokes_entry_but_outline_revision_preserves_it(self):
        self.select()
        plan = load(self.deck/'plan/plan.json')
        plan['pages'].append({'title': '新增页', 'items': []})
        save(self.deck/'plan/plan.json', plan)
        with contextlib.redirect_stdout(io.StringIO()):
            approve_outline(self.deck, 'no', '', '用户确认新增页面；视觉方向不变', visuals_evidence='仍然不配图')
        self.assertEqual(require_design_entry(self.deck)['mode'], 'custom')
        feedback(self.deck, 'direction', ['all'], '更换整套视觉方向')
        with self.assertRaises(SystemExit):
            require_design_entry(self.deck)

    def test_nested_source_directory_cannot_bypass_entry(self):
        (self.deck/'design-entry.json').unlink()
        nested = self.deck/'build/representative'
        nested.mkdir(parents=True)
        with self.assertRaises(SystemExit):
            require_design_entry(nested, optional=True)

    def test_standalone_conversion_is_not_a_new_project_choice(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertIsNone(require_design_entry(temp, optional=True))

    def test_visual_can_be_selected_before_any_content_or_outline(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)/'new-project'
            with contextlib.redirect_stdout(io.StringIO()):
                record_design_entry(root, 'reference', '用户参考图的视觉语言',
                                    'inherited', '先按这张参考的风格来')
            self.assertEqual(require_design_entry(root)['mode'], 'reference')
            self.assertFalse((root/'plan').exists())
            self.assertFalse((root/'outline-approval.json').exists())
            with self.assertRaises(SystemExit):
                record_image_policy(root, 'no', '', '', '不生图')

    def test_content_decisions_require_visual_first(self):
        (self.deck/'design-entry.json').unlink()
        for fn in (
            lambda: record_intake(self.deck, ['能力'], '客户', '演示', '标准说明', ''),
            lambda: record_capacity(self.deck, 'clear', '', '可读'),
            lambda: approve_outline(self.deck, 'no', '', '用户确认内容', visuals_evidence='不配图')):
            with self.assertRaises(SystemExit) as exc:
                fn()
            self.assertIn('尚未选择设计入口', str(exc.exception))

    def test_visual_alone_does_not_allow_production(self):
        (self.deck/'outline-approval.json').unlink()
        self.assertEqual(require_design_entry(self.deck)['mode'], 'custom')
        result = self.cli('render_plan.py', self.deck/'plan/plan.json', '--out', self.deck/'unapproved')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('大纲', result.stdout+result.stderr)
        self.assertFalse((self.deck/'unapproved').exists())
        from validate_representative import validate
        with self.assertRaises(SystemExit) as exc:
            validate(self.deck/'representative.pptx')
        self.assertIn('大纲', str(exc.exception))

    def test_internal_template_choice_is_available_before_outline(self):
        from template_selector import choose, load_catalog
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)/'new-project'
            item = load_catalog()['templates'][0]
            with contextlib.redirect_stdout(io.StringIO()):
                choose(item['id'], root)
            self.assertEqual(require_design_entry(root)['mode'], 'template')
            self.assertEqual(require_design_entry(root)['target'], item['name'])
            self.assertFalse((root/'outline-approval.json').exists())
            result = self.cli('gate.py', root, '--stage', '0-visual')
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)

    def test_internal_reselection_updates_design_entry(self):
        from template_selector import choose, load_catalog
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)/'new-project'
            first, second = load_catalog()['templates'][:2]
            with contextlib.redirect_stdout(io.StringIO()):
                choose(first['id'], root)
                choose(second['id'], root)
            entry = require_design_entry(root)
            self.assertEqual(entry['mode'], 'template')
            self.assertEqual(entry['target'], second['name'])

    def test_external_template_is_available_before_reading_content(self):
        from pptx import Presentation
        from pptx.util import Inches, Pt
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            template = base/'brand.pptx'
            prs = Presentation()
            slide = prs.slides.add_slide(prs.slide_layouts[6])
            box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
            box.text = '模板标题'
            box.text_frame.paragraphs[0].runs[0].font.size = Pt(30)
            prs.save(template)
            root = base/'new-project'
            result = self.cli('template_selector.py', 'external', template, '--deck', root,
                              '--note', '用户先指定视觉模板')
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            self.assertEqual(require_design_entry(root)['mode'], 'template')
            self.assertTrue((root/'template/template.json').is_file())
            self.assertFalse((root/'plan').exists())
            self.assertFalse((root/'outline-approval.json').exists())


if __name__ == '__main__':
    unittest.main()
