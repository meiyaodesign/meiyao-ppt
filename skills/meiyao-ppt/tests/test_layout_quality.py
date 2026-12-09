#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Catch evidence thumbnails, empty lower layouts and over-wide tables."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))
from lint_pages import table_issues


class LayoutQualityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def page(self, name, image_size, box, fit='contain'):
        image = self.root / (name + '.png')
        Image.new('RGB', image_size, '#336699').save(image)
        x, y, w, h = box
        html = self.root / (name + '.html')
        html.write_text('''<!doctype html><html><head><title>x</title>
<style>.stage{position:relative;width:1600px;height:900px;background:#fff}
.title{position:absolute;left:96px;top:120px;font-size:52px;color:#111}
.copy{position:absolute;left:96px;top:210px;width:900px;font-size:22px;color:#333}
.artbox{position:absolute;left:%dpx;top:%dpx;width:%dpx;height:%dpx}
.artbox img{width:100%%;height:100%%;object-fit:%s}</style></head>
<body><div class="stage"><div class="title">标准化实施</div>
<div class="copy">保留全部内容，但版面必须重新组织。</div>
<div class="artbox"><img src="%s" alt="证据"></div></div></body></html>'''
                     % (x, y, w, h, fit, image.name), encoding='utf-8')
        return html

    def qa(self, html):
        out = self.root / (html.stem + '-qa')
        result = subprocess.run([sys.executable, str(SCRIPTS / 'visual_qa.py'), str(html),
                                 '--out', str(out), '--json', str(out / 'visual.json'),
                                 '--fail-on', 'error'],
                                capture_output=True, text=True, timeout=60)
        report = json.loads((out / 'visual.json').read_text(encoding='utf-8'))
        return result, report[0]

    def test_portrait_evidence_in_wide_small_box_is_rejected(self):
        html = self.page('small', (600, 900), (700, 300, 660, 345))
        result, report = self.qa(html)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('evidence-small', {issue['type'] for issue in report['issues']})
        self.assertLess(report['metrics']['evidence_area_ratio'], 0.08)

    def test_empty_lower_layout_is_rejected(self):
        html = self.page('empty', (600, 900), (700, 250, 660, 200))
        result, report = self.qa(html)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('underfilled-layout', {issue['type'] for issue in report['issues']})

    def test_large_landscape_evidence_passes_scale_checks(self):
        html = self.page('large', (1600, 900), (500, 260, 1000, 563))
        result, report = self.qa(html)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse({'evidence-small', 'underfilled-layout'} &
                         {issue['type'] for issue in report['issues']})

    def test_twenty_column_table_is_rejected(self):
        rows = [['列%d' % i for i in range(20)], ['值'] * 20]
        html = '<script id="__native" type="application/json">%s</script>' % json.dumps({
            'objects': [{'kind': 'table', 'rows': rows, 'header': True,
                         'rect': [96, 360, 1408, 160],
                         'col_widths': [70] * 20}]})
        issues = table_issues(html)
        self.assertIn('table-too-many-columns', {issue['type'] for issue in issues})

    def test_nine_tight_columns_warn(self):
        rows = [['列%d' % i for i in range(9)], ['值'] * 9]
        html = '<script id="__native" type="application/json">%s</script>' % json.dumps({
            'objects': [{'kind': 'table', 'rows': rows, 'header': True,
                         'rect': [96, 360, 900, 160],
                         'col_widths': [100] * 9}]})
        issues = table_issues(html)
        self.assertIn('table-columns-tight', {issue['type'] for issue in issues})


if __name__ == '__main__':
    unittest.main()
