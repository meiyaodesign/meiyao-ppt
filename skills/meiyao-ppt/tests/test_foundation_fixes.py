#!/usr/bin/env python3
"""Targeted regression tests locking down v2026.12.18.1 foundation bug fixes (P0-1..P0-5, P1-1..P1-3)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL / 'scripts'
sys.path.insert(0, str(SCRIPTS))

import build_deck
import font_paths
import plan_lite
import project_decisions
import workflow_state


class TestFoundationBugFixes(unittest.TestCase):
    def test_p0_1_svg_to_png_renders_non_empty_icon(self):
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="#0E6B5E">'
            '<rect x="3" y="3" width="18" height="18" rx="4" fill="#0E6B5E"/>'
            '</svg>'
        )
        with tempfile.TemporaryDirectory() as td:
            svg_path = Path(td) / 'ic-test.svg'
            svg_path.write_text(svg, encoding='utf-8')
            png_path = Path(build_deck.svg_to_png(str(svg_path), str(Path(td) / 'cache')))
            self.assertTrue(png_path.is_file())
            from PIL import Image
            with Image.open(png_path) as im:
                self.assertGreaterEqual(min(im.size), 256)
                self.assertIsNotNone(im.getbbox(), 'svg_to_png produced a blank transparent PNG')

    def test_p0_2_no_backdrop_filter_in_starter_css_or_render_plan(self):
        for rel in (
            'assets/starters/light/style.css',
            'assets/starters/dark/style.css',
            'assets/layouts/style.css',
        ):
            txt = (SKILL / rel).read_text(encoding='utf-8')
            self.assertNotIn('backdrop-filter', txt, f'Unexpected backdrop-filter in {rel}')
        rp_txt = (SCRIPTS / 'render_plan.py').read_text(encoding='utf-8')
        self.assertNotIn('backdrop-filter:blur', rp_txt)

    def test_p0_3_lite_lane_exempt_from_reference_review_and_defaults_none(self):
        with tempfile.TemporaryDirectory() as td:
            deck = Path(td) / 'lite_deck'
            (deck / 'plan').mkdir(parents=True)
            (deck / 'plan' / 'workflow-profile.json').write_text(
                json.dumps({'profile': 'standard', 'lane': 'lite'}), encoding='utf-8'
            )
            entry = project_decisions.record_design_entry(
                deck=str(deck),
                mode='custom',
                target='eco green',
                authority='user-choice',
                evidence='user selected stable lite lane',
                workflow='one-version',
                reference_policy=None,
                task_type='generate',
            )
            self.assertEqual(entry['reference_policy'], 'none')
            # Even if design-entry had reference_policy='auto', lite lane must not block rendering
            entry['reference_policy'] = 'auto'
            (deck / 'design-entry.json').write_text(json.dumps(entry), encoding='utf-8')
            res = workflow_state.require_reference_review(deck, optional=True)
            self.assertEqual(res['status'], 'not-required-in-lite')

    def test_p0_4_webp_auto_converts_to_png_for_pptx(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as td:
            webp = Path(td) / 'sample.webp'
            Image.new('RGB', (120, 80), '#1E7A45').save(webp, 'WEBP')
            conv = Path(build_deck._ensure_pptx_raster(str(webp), str(Path(td) / 'cache')))
            self.assertEqual(conv.suffix.lower(), '.png')
            self.assertTrue(conv.is_file())
            with Image.open(conv) as im:
                self.assertEqual(im.size, (120, 80))

    def test_p0_5_starter_css_font_urls_are_portable_and_rewritable(self):
        for rel in (
            'assets/starters/light/style.css',
            'assets/starters/dark/style.css',
            'assets/layouts/style.css',
        ):
            txt = (SKILL / rel).read_text(encoding='utf-8')
            self.assertNotIn('fil/Users/', txt, f'Broken fil/Users/ URL in {rel}')
            self.assertNotIn('/Users/mac/', txt, f'Hardcoded /Users/mac/ in {rel}')
            rewritten = font_paths.rewrite(txt)
            self.assertNotIn('file:///fonts/', rewritten, f'font_paths.rewrite did not resolve fonts in {rel}')

    def test_p1_1_pill_stays_rounded_rect_while_circle_is_oval(self):
        from pptx import Presentation
        from pptx.enum.shapes import MSO_SHAPE
        with tempfile.TemporaryDirectory() as td:
            slides = Path(td) / 'slides'
            slides.mkdir()
            (slides / '01.html').write_text(
                '<!DOCTYPE html><html><head><meta charset="utf-8"><style>'
                'body{margin:0}.stage{position:relative;width:1600px;height:900px;background:#fff}'
                '.pill{position:absolute;left:100px;top:100px;width:180px;height:42px;border-radius:999px;background:#1E7A45}'
                '.dot{position:absolute;left:100px;top:200px;width:44px;height:44px;border-radius:999px;background:#1E7A45}'
                '</style></head><body><div class="stage">'
                '<div class="pill"></div><div class="dot"></div>'
                '</div></body></html>',
                encoding='utf-8',
            )
            out_pptx = Path(td) / 'out.pptx'
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS / 'build_deck.py'), '--src', str(slides), '--out', str(out_pptx), '--no-cache'],
                capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            prs = Presentation(str(out_pptx))
            auto_shapes = [sh for sh in prs.slides[0].shapes if sh.shape_type == 1]
            types_by_ratio = sorted(
                (round(sh.width / float(max(1, sh.height)), 2), sh.auto_shape_type)
                for sh in auto_shapes
            )
            # Square dot (~1.0 ratio) -> OVAL; wide pill (~4.29 ratio) -> ROUNDED_RECTANGLE
            self.assertTrue(any(r < 1.2 and t == MSO_SHAPE.OVAL for r, t in types_by_ratio), types_by_ratio)
            self.assertTrue(any(r > 3.0 and t == MSO_SHAPE.ROUNDED_RECTANGLE for r, t in types_by_ratio), types_by_ratio)

    def test_p1_2_only_without_renumber_preserves_original_total(self):
        with tempfile.TemporaryDirectory() as td:
            deck = Path(td) / 'deck'
            (deck / 'plan').mkdir(parents=True)
            plan = {
                'schema_version': 1, 'title': 'Demo', 'skin': 'l5', 'tone': 'light',
                'theme': 'eco-green', 'stage': 'light', 'source': {'file': 'outline.md'},
                'pages': [
                    {'no': i, 'title': f'第 {i} 页', 'layout': 'bullets', 'items': [{'text': f'要点 {i}'}]}
                    for i in range(1, 6)
                ],
            }
            p_json = deck / 'plan' / 'plan.json'
            p_json.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
            out_dir = deck / 'rep'
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS / 'render_plan.py'), str(p_json), '--out', str(out_dir), '--only', '1,3'],
                capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            html03 = (out_dir / '03.html').read_text(encoding='utf-8')
            self.assertIn('/ 5', html03)
            self.assertNotIn('/ 2', html03)

    def test_p1_3_skin_to_theme_alignment(self):
        self.assertEqual(plan_lite.SKIN_TO_THEME['l5'], 'eco-green')
        self.assertEqual(plan_lite.SKIN_TO_THEME['l1'], 'energy-blue')
        self.assertEqual(plan_lite.SKIN_TO_THEME['l6'], 'energy-blue')
        self.assertEqual(plan_lite.SKIN_TO_THEME['d1'], 'tech-slate')
        self.assertEqual(plan_lite.SKIN_TO_THEME['d3'], 'energy-blue')

    def test_style_anchor_review_passes_without_per_page_map(self):
        with tempfile.TemporaryDirectory() as td:
            deck = Path(td) / 'creative_deck'
            deck.mkdir(parents=True)
            project_decisions.record_design_entry(
                deck=str(deck),
                mode='custom',
                target='eco green editorial',
                authority='user-choice',
                evidence='user selected creative custom design',
                workflow='one-version',
                reference_policy='auto',
                task_type='generate',
            )
            # Incomplete style-anchor (missing anchors & tokens) must fail
            (deck / 'reference-review.json').write_text(
                json.dumps({'mode': 'style-anchor', 'status': 'reviewed', 'sheet_reviewed': True}),
                encoding='utf-8',
            )
            bad_issues = workflow_state.reference_review_issues(deck)
            self.assertTrue(len(bad_issues) >= 2, bad_issues)

            # Complete style-anchor via project_decisions.record_reference_review (end-to-end without reference-map.json)
            (deck / 'plan').mkdir(parents=True, exist_ok=True)
            (deck / 'plan' / 'plan.json').write_text(
                json.dumps({'pages': [{'no': 1, 'page_id': 'p-1', 'title': 'Cover', 'layout': 'cover'}]}),
                encoding='utf-8',
            )
            r_out = subprocess.run(
                [sys.executable, str(SCRIPTS / 'project_decisions.py'), 'outline',
                 '--deck', str(deck), '--visuals', 'no', '--visuals-evidence', 'test', '--note', 'ok'],
                capture_output=True, text=True,
            )
            self.assertEqual(r_out.returncode, 0, r_out.stdout + r_out.stderr)
            inp = deck / 'style-anchor-input.json'
            inp.write_text(
                json.dumps({
                    'mode': 'style-anchor',
                    'sheet_reviewed': True,
                    'sheet_path': 'build/style-wall.jpg',
                    'anchors': ['GB001-P09'],
                    'design_tokens': {'stage': 'light', 'primary': '#0E6B5E'},
                }, ensure_ascii=False),
                encoding='utf-8',
            )
            recorded = project_decisions.record_reference_review(str(deck), str(inp))
            self.assertEqual(recorded['mode'], 'style-anchor')
            ok_issues = workflow_state.reference_review_issues(deck)
            self.assertEqual(ok_issues, [])

    def test_notes_string_and_dict_do_not_crash(self):
        import render_plan
        plan = {
            'pages': [
                {'no': 1, 'page_id': 'p-1', 'title': 'A', 'notes': ''},
                {'no': 2, 'page_id': 'p-2', 'title': 'B', 'notes': '口播备注字符串'},
                {'no': 3, 'page_id': 'p-3', 'title': 'C', 'notes': {'script': '字典备注'}},
            ],
            'source': {'file': 'outline.md'},
        }
        payload = workflow_state.snapshot(plan)
        self.assertEqual(payload['pages'][1]['content']['script'], '口播备注字符串')
        self.assertEqual(payload['pages'][2]['content']['script'], '字典备注')
        with tempfile.TemporaryDirectory() as td:
            r = render_plan.Renderer(plan, Path(td))
            self.assertEqual(r.notes_text(plan['pages'][0]), '')
            self.assertIn('口播备注字符串', r.notes_text(plan['pages'][1]))
            self.assertIn('字典备注', r.notes_text(plan['pages'][2]))
            # Dedup branch in prepare() with string notes must not raise ValueError
            p_dup = r.prepare({
                'no': 2, 'title': 'B', 'lead': '重复要点', 'notes': '口播备注字符串',
                'items': [{'text': '重复要点'}, {'text': '保留要点'}],
            })
            self.assertEqual(p_dup['notes']['script'], '口播备注字符串')
            self.assertTrue(p_dup['notes']['dropped'])

    def test_divider_background_color_and_50pct_large_circle(self):
        from pptx import Presentation
        from pptx.enum.shapes import MSO_SHAPE
        with tempfile.TemporaryDirectory() as td:
            slides = Path(td) / 'slides'
            slides.mkdir()
            (slides / '01.html').write_text(
                '<!DOCTYPE html><html><head><meta charset="utf-8"><style>'
                'body{margin:0}.stage{position:relative;width:1600px;height:900px;background:#081426}'
                '.rule{position:absolute;left:96px;top:200px;width:400px;height:2px;background:#3FE0FF}'
                '.halo{position:absolute;left:900px;top:200px;width:240px;height:240px;border-radius:50%;background:#0E6B5E}'
                '</style></head><body><div class="stage">'
                '<div class="rule"></div><div class="halo"></div>'
                '</div></body></html>',
                encoding='utf-8',
            )
            out_pptx = Path(td) / 'out.pptx'
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS / 'build_deck.py'), '--src', str(slides), '--out', str(out_pptx), '--no-cache'],
                capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            prs = Presentation(str(out_pptx))
            conns = [sh for sh in prs.slides[0].shapes if sh.shape_type == 9]  # LINE / CONNECTOR
            self.assertTrue(conns, 'Expected connector line for 2px divider')
            self.assertEqual(str(conns[0].line.color.rgb), '3FE0FF')
            ovals = [sh for sh in prs.slides[0].shapes if sh.shape_type == 1 and sh.auto_shape_type == MSO_SHAPE.OVAL]
            self.assertTrue(ovals, 'Expected 240x240 border-radius:50% circle to map to MSO_SHAPE.OVAL')


if __name__ == '__main__':
    unittest.main(verbosity=2)
