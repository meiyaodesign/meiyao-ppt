#!/usr/bin/env python3
"""Automated regression tests for meiyao-ppt v2.2 upgrades:
1. Template capability catalog & Top-2 recommendation + smart intake
2. Lossless deterministic template recoloring (vector + diffused-glow bitmap)
3. True-clone elasticity: CJK heavy font <a:ea> mapping, clone_shapes shadow preservation, cover image crop
4. build_deck.py CSS box-shadow -> native OOXML <a:outerShdw>
5. beautify_runner.py --stage deliver rep_ready hard gate
"""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / 'scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import beautify_runner  # noqa: E402
import build_deck  # noqa: E402
import build_template_catalog  # noqa: E402
import ds_run  # noqa: E402
import pptx_ingest  # noqa: E402
import recolor_template  # noqa: E402
import stage_metrics  # noqa: E402
import template_clone_fill  # noqa: E402


def _make_sample_template(path: Path) -> Path:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # Slide 1: Cover with Latin-only bold title (Montserrat ExtraBold) + orange diffused glow background
    s1 = prs.slides.add_slide(blank)
    glow = Image.new('RGB', (480, 270), (245, 245, 245))
    px = glow.load()
    for y in range(270):
        for x in range(480):
            dx = (x - 160) / 120.0
            dy = (y - 135) / 120.0
            d = min(1.0, (dx * dx + dy * dy) ** 0.5)
            w = max(0.0, 1.0 - d)
            r = int(245 * (1 - w) + 250 * w)
            g = int(245 * (1 - w) + 145 * w)
            b = int(245 * (1 - w) + 85 * w)
            px[x, y] = (r, g, b)
    buf = io.BytesIO()
    glow.save(buf, format='PNG')
    buf.seek(0)
    s1.shapes.add_picture(buf, Inches(0), Inches(0), Inches(13.333), Inches(7.5))

    tb = s1.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(1.5))
    p = tb.text_frame.paragraphs[0]
    run = p.add_run()
    run.text = 'Business Report'
    run.font.name = 'Montserrat ExtraBold'
    run.font.size = Pt(48)
    run.font.bold = True

    # Orange accent bar (chromatic) & black contrast bar (neutral)
    accent = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1), Inches(4), Inches(2), Inches(0.2))
    accent.fill.solid()
    accent.fill.fore_color.rgb = RGBColor(0xFA, 0x8C, 0x4B)
    accent.line.fill.background()

    black = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(1), Inches(7.5))
    black.fill.solid()
    black.fill.fore_color.rgb = RGBColor(0x00, 0x00, 0x00)
    black.line.fill.background()

    # Slide 2: Floating shadow card slide
    s2 = prs.slides.add_slide(blank)
    card = s2.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(1), Inches(1.5), Inches(5), Inches(2.5))
    card.name = 'ShadowCard1'
    card.fill.solid()
    card.fill.fore_color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    card.line.fill.background()
    # Inject native outerShdw
    eff = etree.SubElement(card._element.spPr, qn('a:effectLst'))
    shdw = etree.SubElement(eff, qn('a:outerShdw'))
    shdw.set('blurRad', '127000')
    shdw.set('dist', '38100')
    shdw.set('dir', '5400000')
    srgb = etree.SubElement(shdw, qn('a:srgbClr'))
    srgb.set('val', '000000')
    alp = etree.SubElement(srgb, qn('a:alpha'))
    alp.set('val', '14000')

    tb2 = s2.shapes.add_textbox(Inches(1.2), Inches(1.8), Inches(4.5), Inches(1.5))
    r2 = tb2.text_frame.paragraphs[0].add_run()
    r2.text = '工作内容回顾'
    r2.font.name = 'MiSans Heavy'
    r2.font.size = Pt(22)

    # Slide 3: Closing
    s3 = prs.slides.add_slide(blank)
    tb3 = s3.shapes.add_textbox(Inches(2), Inches(3), Inches(8), Inches(1.5))
    r3 = tb3.text_frame.paragraphs[0].add_run()
    r3.text = 'THANK YOU'
    r3.font.name = 'Montserrat ExtraBold'
    r3.font.size = Pt(54)

    prs.save(str(path))
    return path


class TestBeautifyV22(unittest.TestCase):
    def test_template_catalog_and_recommendations(self):
        with tempfile.TemporaryDirectory() as td:
            tpl = _make_sample_template(Path(td) / 'tpl.pptx')
            prof = build_template_catalog.analyze_template_pptx(tpl, tid='test_tpl')
            self.assertEqual(prof['slide_count'], 3)
            self.assertEqual(prof['slides'][0]['role'], 'cover')
            self.assertEqual(prof['slides'][2]['role'], 'closing')
            self.assertTrue(prof['slides'][1]['has_shadow_cards'])
            self.assertEqual(prof['cjk_heavy_font'], 'MiSans Heavy')

            src_slides = [
                {'no': 1, 'texts': ['年度汇报标题'], 'tables': [], 'images': []},
                {'no': 2, 'texts': ['感谢观看'], 'tables': [], 'images': []},
            ]
            recs = build_template_catalog.recommend_template_slides(src_slides, prof, top_k=2)
            self.assertEqual(recs[0]['top_matches'][0]['template_slide_no'], 1)
            self.assertEqual(recs[1]['top_matches'][0]['template_slide_no'], 3)

    def test_recolor_template_shifts_accent_and_glow_preserves_black(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tpl = _make_sample_template(root / 'tpl.pptx')
            out = root / 'recolored.pptx'
            report = recolor_template.recolor_template(tpl, out, '#036056')
            self.assertEqual(report['status'], 'ok')
            self.assertGreaterEqual(report['xml_colors_changed'], 1)
            self.assertGreaterEqual(len(report['media_recolored']), 1)

            # Verify black bar stayed pure black and orange bar shifted to green/teal
            prs = Presentation(str(out))
            colors = []
            for sh in prs.slides[0].shapes:
                try:
                    if sh.fill.type is not None and sh.fill.fore_color.rgb is not None:
                        colors.append(str(sh.fill.fore_color.rgb).upper())
                except Exception:
                    pass
            self.assertIn('000000', colors)
            self.assertNotIn('FA8C4B', colors)

    def test_true_clone_cjk_heavy_font_clone_shapes_and_cover_image(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tpl = _make_sample_template(root / 'tpl.pptx')
            photo = root / 'wide.jpg'
            Image.new('RGB', (800, 400), (40, 120, 180)).save(photo, format='JPEG')

            spec = {
                'slides': [
                    {'source_slide': 1, 'texts': {'0': '煜邦电力智能巡检方案'}},
                    {
                        'source_slide': 2,
                        'texts': {'0': '核心能力亮点'},
                        'clone_shapes': [
                            {'from_slide': 2, 'shape_name': 'ShadowCard1', 'left': 6.5, 'top': 1.5, 'width': 5.0, 'height': 2.5},
                        ],
                        'add_images': [
                            {'path': str(photo), 'left': 6.7, 'top': 1.7, 'width': 2.0, 'height': 2.0, 'fit': 'cover'},
                        ],
                    },
                ],
            }
            spec_path = root / 'fill-spec.json'
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding='utf-8')
            out = root / 'out.pptx'
            template_clone_fill.build_from_template(str(tpl), str(spec_path), str(out))

            prs = Presentation(str(out))
            # Check CJK Heavy <a:ea> on Slide 1 title (was Montserrat ExtraBold)
            s1_xml = prs.slides[0]._element.xml
            self.assertIn('MiSans Heavy', s1_xml)
            self.assertIn('煜邦电力智能巡检方案', s1_xml)
            # Check cloned shadow card on Slide 2 preserved <a:outerShdw> (now 2 shadow cards)
            s2_xml = prs.slides[1]._element.xml
            self.assertGreaterEqual(s2_xml.count('outerShdw'), 2)
            # Check added cover-cropped image is square (aspect ratio ~1.0)
            pics = [sh for sh in prs.slides[1].shapes if sh.shape_type == 13]
            self.assertEqual(len(pics), 1)
            with Image.open(io.BytesIO(pics[0].image.blob)) as im:
                self.assertAlmostEqual(im.size[0] / float(im.size[1]), 1.0, places=2)

    def test_build_deck_css_box_shadow_emits_native_outer_shdw(self):
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        item = {
            'x': 80, 'y': 80, 'w': 400, 'h': 200, 'kind': 'rect',
            'fill': {'rgb': [255, 255, 255], 'a': 1.0},
            'line': {'rgb': [0, 0, 0], 'a': 0.0},
            'bw': 0, 'radius': 16, 'opacity': 1.0,
            'shadow': 'rgba(0, 0, 0, 0.14) 0px 8px 24px 0px',
        }
        sh = build_deck.add_native_shape(slide, item, px_per_in=120.0)
        xml = sh._element.xml
        self.assertIn('outerShdw', xml)
        self.assertIn('14000', xml)

    def test_deliver_blocks_without_rep_ready_gate(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            deck = root / 'no-rep-deck'
            stage_metrics.init_task(deck, host='dsh', lane='lite', task_type='beautify')
            src = _make_sample_template(root / 'raw.pptx')
            pptx_ingest.main([str(src), '--out', str(deck / 'ingest' / 'pptx')])
            rc = ds_run.main(['--mode', 'beautify', '--deck', str(deck), '--stage', 'deliver', '--pptx', str(src)])
            self.assertEqual(rc, 3)
            report = json.loads((deck / 'build' / 'beautify-report.json').read_text(encoding='utf-8'))
            self.assertEqual(report['status'], 'BLOCKED')
            self.assertIn('rep_ready', report['issues'][0]['message'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
