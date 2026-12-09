#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Template scoring, stale-evidence rejection, and lightweight thumbnail checks."""
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))

from PIL import Image, ImageDraw

import build_thumbnails
import template_diff


def canvas():
    return Image.new('RGB', (640, 360), '#FFFFFF')


def draw_template(draw):
    draw.rectangle([30, 90, 300, 150], fill='#111111')
    draw.rectangle([380, 240, 620, 320], fill='#7A8A99')
    draw.rectangle([0, 320, 640, 360], fill='#02716D')


def draw_rewrite(draw):
    draw.rectangle([60, 60, 520, 130], fill='#111111')
    draw.rectangle([300, 150, 640, 360], fill='#123F3B')


class TemplateDiffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def save(self, name, painter):
        image = canvas()
        painter(ImageDraw.Draw(image))
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path)
        return path

    def test_identical_pages_score_high(self):
        first = self.save('a.png', draw_template)
        second = self.save('b.png', draw_template)
        score, structure, tone, _ = template_diff.similarity(first, second)
        self.assertGreater(score, 0.95)
        self.assertGreater(structure, 0.9)
        self.assertGreater(tone, 0.95)
        self.assertGreater(template_diff.similarity_details(first, second)[3], 0.95)

    def test_rewritten_page_scores_low(self):
        reference = self.save('ref.png', draw_template)
        rewrite = self.save('out.png', draw_rewrite)
        score, structure, _, _ = template_diff.similarity(rewrite, reference)
        self.assertLess(score, 0.55)
        self.assertLess(structure, 0.75)

    def test_blank_page_against_template_is_low(self):
        reference = self.save('ref2.png', draw_template)
        blank = self.save('blank.png', lambda draw: None)
        score, _, _, ink, _ = template_diff.similarity_details(blank, reference)
        self.assertLess(score, 0.55)
        self.assertLess(ink, 0.5)

    def fixture(self):
        deck = self.root / 'deck'
        (deck / 'template').mkdir(parents=True)
        (deck / 'representative').mkdir()
        (deck / 'reference').mkdir()
        catalog = json.loads((ROOT / 'assets/templates/catalog.json').read_text(encoding='utf-8'))
        item = catalog['templates'][0]
        source = ROOT / 'assets/templates' / item['path']
        digest = template_diff.file_sha256(source)
        selection = {'mode': 'template', 'template': {
            'id': item['id'], 'name': item['name'], 'path': 'assets/templates/' + item['path'],
            'recommended_layout': item['recommended_layout']}}
        profile = {'source': str(source), 'source_sha256': digest}
        lock = {'source_sha256': digest, 'recommended_layout': item['recommended_layout']}
        for name, data in (('template-selection.json', selection),
                           ('template/template.json', profile),
                           ('template/template-lock.json', lock)):
            (deck / name).write_text(json.dumps(data), encoding='utf-8')
        html = deck / 'representative/01.html'
        html.write_text('<div data-template-slide="1">page</div>', encoding='utf-8')
        shot = self.save('deck/representative/01.png', draw_template)
        ref = self.save('deck/reference/p1.png', draw_template)
        return deck, html, shot, ref

    def test_gate_accepts_bound_report_and_rejects_stale_report(self):
        from gate import template_diff_issues
        deck, html, shot, ref = self.fixture()
        report = template_diff.build(deck, deck / 'representative', deck / 'reference',
                                     0.5, '', '')
        (deck / 'build').mkdir(exist_ok=True)
        report_path = deck / 'build/template-diff-representative.json'
        report_path.write_text(json.dumps(report), encoding='utf-8')
        self.assertEqual(template_diff_issues(
            deck, deck / 'representative', reference=deck / 'reference',
            report_name='template-diff-representative.json'), [])
        shot.write_bytes(shot.read_bytes() + b'changed')
        self.assertTrue(template_diff_issues(
            deck, deck / 'representative', reference=deck / 'reference',
            report_name='template-diff-representative.json'))

    def test_report_binds_every_input_and_rejects_stale_evidence(self):
        deck, html, shot, ref = self.fixture()
        report = template_diff.build(deck, deck / 'representative', deck / 'reference',
                                     0.5, '', '')
        self.assertEqual(report['status'], 'passed')
        self.assertEqual(template_diff.binding_issues(
            report, deck, deck / 'representative', deck / 'reference'), [])
        row = report['pages'][0]
        self.assertEqual(row['source_page']['sha256'], template_diff.file_sha256(html))
        self.assertEqual(row['screenshot']['sha256'], template_diff.file_sha256(shot))
        self.assertEqual(row['template_reference']['sha256'], template_diff.file_sha256(ref))

        old = copy.deepcopy(report)
        old['schema_version'] = 1
        old.pop('binding')
        self.assertTrue(template_diff.binding_issues(
            old, deck, deck / 'representative', deck / 'reference'))

        for path, needle in ((html, '源页'), (shot, '截图'), (ref, '参考图')):
            original = path.read_bytes()
            path.write_bytes(original + b'x')
            issues = template_diff.binding_issues(
                report, deck, deck / 'representative', deck / 'reference')
            self.assertTrue(any(needle in issue for issue in issues), issues)
            path.write_bytes(original)

        profile = deck / 'template/template.json'
        original = profile.read_bytes()
        data = json.loads(original)
        data['source_sha256'] = '0' * 64
        profile.write_text(json.dumps(data), encoding='utf-8')
        self.assertTrue(template_diff.binding_issues(
            report, deck, deck / 'representative', deck / 'reference'))
        profile.write_bytes(original)

    def test_missing_evidence_and_unexplained_low_scores_do_not_pass(self):
        deck, _, shot, ref = self.fixture()
        Image.new('RGB', (640, 360), 'white').save(shot)
        low = template_diff.build(deck, deck / 'representative', deck / 'reference',
                                  0.99, '', '')
        self.assertEqual(low['status'], 'failed')
        accepted = template_diff.build(deck, deck / 'representative', deck / 'reference',
                                       0.99, '用户确认保留内容差异', '')
        self.assertEqual(accepted['status'], 'accepted')
        ref.unlink()
        missing = template_diff.build(deck, deck / 'representative', deck / 'reference',
                                      0.5, '理由不能绕过缺图', '')
        self.assertEqual(missing['status'], 'incomplete')


class ThumbnailTests(unittest.TestCase):
    def test_build_downscales_caches_and_never_changes_originals(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'covers').mkdir()
            (root / 'previews/t01').mkdir(parents=True)
            cover = root / 'covers/t01.png'
            page = root / 'previews/t01/01.png'
            Image.new('RGB', (1200, 675), '#123456').save(cover)
            Image.new('RGB', (800, 450), '#abcdef').save(page)
            originals = (cover.read_bytes(), page.read_bytes())
            self.assertEqual(build_thumbnails.build(root, 560, 200, 75, False), 0)
            cover_thumb = root / 'covers/thumb/t01.webp'
            page_thumb = root / 'previews/t01/thumb-01.webp'
            with Image.open(cover_thumb) as image:
                self.assertEqual(image.size, (560, 315))
            with Image.open(page_thumb) as image:
                self.assertEqual(image.size, (200, 112))
            self.assertEqual((cover.read_bytes(), page.read_bytes()), originals)
            self.assertEqual(build_thumbnails.build(root, 560, 200, 75, False), 0)
            cover_thumb.write_bytes(b'broken')
            self.assertEqual(build_thumbnails.build(root, 560, 200, 75, False), 0)
            with Image.open(cover_thumb) as image:
                self.assertEqual(image.size, (560, 315))
            small = root / 'covers/small.png'
            Image.new('RGB', (100, 50), 'white').save(small)
            self.assertEqual(build_thumbnails.target_size(100, 50, 560), (100, 50))

    def test_corrupt_source_is_reported_as_failure(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'covers').mkdir()
            (root / 'previews').mkdir()
            broken = root / 'covers/broken.png'
            broken.write_bytes(b'not an image')
            self.assertEqual(build_thumbnails.build(root, 560, 200, 75, False), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
