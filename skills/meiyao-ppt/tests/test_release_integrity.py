#!/usr/bin/env python3
"""Exercise real clone/roundtrip, bad inputs, user decisions and one-way sync."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import template_clone_fill as clone
import gate
import quick_init
import sync_hosts as sync


class Integrity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name).resolve()
        self.src = self.d/'source.pptx'
        self.spec = self.d/'fill-spec.json'
        self.out = self.d/'deck.pptx'
        self.report = self.d/'build/final-template-adherence.json'
        self.quick = ['--deck', str(self.d), '--audience', '客户', '--focus', '合同', '--purpose', '展示']
        self.choice = ['--mode','reference','--target','蓝色画册','--evidence','请借鉴蓝色画册']

    def fixture(self):
        p = Presentation()
        slide = p.slides.add_slide(p.slide_layouts[6])
        for i, text in enumerate(['标准标题', '标准副标题']):
            slide.shapes.add_textbox(0, Inches(i), Inches(3), Inches(1)).text = text
        slide.shapes.add_table(1, 2, 0, Inches(2), Inches(3), Inches(1))
        for color in ('red', 'blue'):
            Image.new('RGB', (20, 20), color).save(self.d/(color+'.png'))
        slide.shapes.add_picture(str(self.d/'red.png'), 0, Inches(3))
        p.save(self.src)
        (self.d/'template-selection.json').write_text('{"mode":"template"}')

    def build(self, **kwargs):
        self.spec.write_text(json.dumps({'slides':[dict(source_slide=1, **kwargs)]}))
        clone.build_from_template(self.src, self.spec, self.out, deck_dir=self.d)

    def test_native_roundtrip_and_stale_spec(self):
        self.fixture()
        self.build(texts={'0':'公司\n介绍', '1':''}, tables={'0':[['年份', 2026]]},
                   images={'0':'blue.png'}, notes='备注')
        report = json.loads(self.report.read_text())
        self.assertTrue(report['fill_verified'])
        self.assertEqual(report['verified_items'], 6)
        self.assertEqual(gate.final_template_adherence_issues(self.d), [])
        self.spec.write_text('{}')
        self.assertTrue(gate.final_template_adherence_issues(self.d))
        self.assertFalse(gate._valid_ooxml_clone(self.d))

    def test_reject_unmatched_duplicate_or_out_of_bounds_and_keep_last_file(self):
        self.fixture()
        self.build(texts={'0':'已审核'})
        previous = self.out.read_bytes()
        for req in [dict(texts={'0':'新文案','9999':'漏项'}), dict(texts={'没有的字':'x'}),
                    dict(texts={'标准':'x'}),dict(texts={'0':'x','标准标题':'y'}),
                    dict(tables={'1':[['x']]}),dict(tables={'0':[['x'],['y']]}),
                    dict(tables={'0':[['x','y','z']]}),dict(tables={'0':['bad']}),
                    dict(images={'1':'blue.png'}),dict(images={'0':'notfound.png'}),
                    dict(background_image='blue.png')]:
            with self.subTest(req=req), self.assertRaises((SystemExit, FileNotFoundError)):
                self.build(**req)
            self.assertEqual(self.out.read_bytes(), previous)
            self.assertEqual(json.loads(self.report.read_text())['status'],'failed')
            self.assertTrue(gate.final_template_adherence_issues(self.d))

    def test_t01_regression(self):
        self.src = ROOT/'assets/templates/decks/企业画册公司介绍PPT.pptx'
        with self.assertRaisesRegex(SystemExit, '9999'):
            self.build(texts={'0':'VALID','9999':'INVALID'})
        self.assertFalse(self.out.exists())
        self.assertEqual(json.loads(self.report.read_text())['status'], 'failed')
        self.build(texts={'0':'实测回填'})
        self.assertIn('实测回填', [s.text for s in clone._sorted_text_shapes(Presentation(self.out).slides[0])])

    def test_placeholder_and_saved_data_loss_block_release(self):
        self.fixture()
        for req in (dict(texts={'0':'单击此处添加标题'}),dict(tables={'0':[['在此输入正文']]})):
            with self.assertRaisesRegex(SystemExit,'占位文案'):
                self.build(**req)
        with patch.object(clone, '_replace_text_preserve_style', return_value=None):
            with self.assertRaisesRegex(SystemExit, '回读'):
                self.build(texts={'0':'必须写入'})
        self.assertFalse(self.out.exists())

    def test_quick_rejects_fake_approval(self):
        for args in [[],self.choice[:-2],self.choice[:-1]+['用户确认快速模式与视觉方向'],
                     self.choice[:-1]+[' 已确认。 '],self.choice+['--rewrite','polish'],
                     self.choice+['--rewrite','restructure','--rewrite-evidence','TODO'],
                     self.choice+['--task-type','beautify','--rewrite','polish','--rewrite-evidence','允许润色正文']]:
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                quick_init.main(self.quick + args)
            self.assertFalse((self.d/'design-entry.json').exists())

    def test_quick_preserves_and_leaves_capacity_pending(self):
        quick_init.main(self.quick+self.choice)
        self.assertEqual(json.loads((self.d/'intake-choices.json').read_text())['rewrite_permission'],'preserve')
        self.assertEqual(json.loads((self.d/'design-entry.json').read_text())['mode'],'reference')
        self.assertFalse((self.d/'capacity-check.json').exists())

    def test_existing_decision_unchanged(self):
        quick_init.record_design_entry(self.d,'reference','深蓝','user-choice','沿用上次深蓝参考')
        before=(self.d/'design-entry.json').read_bytes()
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            quick_init.main(self.quick+['--mode','custom'])
        quick_init.main(self.quick+['--rewrite','polish','--rewrite-evidence','允许润色正文'])
        self.assertEqual((self.d/'design-entry.json').read_bytes(),before)
        self.assertEqual(json.loads((self.d/'intake-choices.json').read_text())['notes'],'允许润色正文')

    def test_conflict_preview_backup_and_no_reverse_sync(self):
        source, dst, shared = self.d/'source', self.d/'host', self.d/'assets'
        for sub in ['scripts','references','tests','bin']:
            (source/sub).mkdir(parents=True)
            (source/sub/'example.txt').write_text('fixture')
        dst.mkdir(); (dst/'SKILL.md').write_text('old'); (dst/'local.md').write_text('unique')
        (source/'SKILL.md').write_text('source'); (source/'SKILL_VERSION').write_text('1')
        (source/'tests/test_a.py').write_text('# copied')
        (shared/'templates').mkdir(parents=True); (shared/'templates/catalog.json').write_text('{}')
        hosts={'temp':dst}
        with contextlib.redirect_stdout(io.StringIO()):
            key=sync.release(source,hosts)
            with self.assertRaises(SystemExit):
                sync.release(source,hosts,apply=True,approve='stale',assets=shared)
            self.assertEqual((dst/'SKILL.md').read_text(),'old')
            with patch.object(sync.subprocess,'run') as run:
                sync.release(source,hosts,apply=True,approve=key,assets=shared)
                run.assert_called_once()
        self.assertEqual((dst/'tests/test_a.py').read_text(),'# copied')
        self.assertEqual((dst/'local.md').read_text(),'unique')
        self.assertEqual(next((dst/'.meiyao-backups').glob('*/SKILL.md')).read_text(),'old')
        (dst/'SKILL.md').write_text('local edit')
        self.assertEqual(sync.inspect_host(dst,sync.manifest(source))[1], ['SKILL.md'])
        self.assertEqual((source/'SKILL.md').read_text(),'source')


if __name__=='__main__':
    unittest.main()
