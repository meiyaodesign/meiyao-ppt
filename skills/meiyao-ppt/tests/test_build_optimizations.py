#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build-time text slack, embedded-font stripping, and safe media optimization."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

from PIL import Image
from pptx import Presentation
from pptx.util import Inches

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build_deck


class BuildOptimizationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_textbox_padding_scales_and_wrapped_text_gets_slack(self):
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        item = {'x': 100, 'y': 100, 'w': 120, 'h': 30, 's': 24, 'lh': 30,
                'wr': False, 'al': 'left', 'sp': 0, 'runs': [{'t': '短标签', 'br': False,
                'f': 'sans-serif', 's': 24, 'b': False, 'c': {'rgb': [0, 0, 0], 'a': 1}}]}
        box = build_deck.add_text(slide, item, 120, 1600)
        self.assertGreater(box.width, Inches((120 + 48) / 120.0) - Inches(0.01))
        item['wr'] = True
        wrapped = build_deck.add_text(slide, item, 120, 1600)
        self.assertGreater(wrapped.width, Inches((120 + 10) / 120.0) - Inches(0.01))

    def test_media_optimization_never_changes_original(self):
        source = self.root / 'photo.png'
        Image.new('RGB', (1200, 800), '#234567').save(source)
        before = source.read_bytes()
        build_deck.MEDIA_STATS = {'count': 0, 'before': 0, 'after': 0}
        output = build_deck.optimize_media(str(source), 300, 200, str(self.root / 'cache'))
        self.assertEqual(source.read_bytes(), before)
        with Image.open(output) as image:
            self.assertLessEqual(max(image.size), 600)
        self.assertEqual(build_deck.MEDIA_STATS['count'], 1)

    def test_embedded_fonts_are_removed_without_touching_other_parts(self):
        path = self.root / 'deck.pptx'
        with zipfile.ZipFile(path, 'w') as target:
            target.writestr('ppt/presentation.xml', '<p:presentation><p:embeddedFontLst><p:embeddedFont/></p:embeddedFontLst></p:presentation>')
            target.writestr('ppt/_rels/presentation.xml.rels', '<Relationships><Relationship Target="fonts/font1.fntdata"/></Relationships>')
            target.writestr('ppt/fonts/font1.fntdata', b'font-data')
            target.writestr('ppt/slides/slide1.xml', '<slide/>')
        parts, removed = build_deck.strip_embedded_fonts(path)
        self.assertEqual((parts, removed), (1, len(b'font-data')))
        with zipfile.ZipFile(path) as source:
            self.assertNotIn('ppt/fonts/font1.fntdata', source.namelist())
            self.assertIn('ppt/slides/slide1.xml', source.namelist())
            self.assertNotIn('embeddedFontLst', source.read('ppt/presentation.xml').decode())


if __name__ == '__main__':
    unittest.main()
