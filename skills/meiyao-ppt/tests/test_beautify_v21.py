#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Distributable regression & negative-case test suite for meiyao-ppt v2.1.

Uses only relative paths inside the skill directory and anonymous synthetic
fixtures (no hardcoded local paths, no user source decks).
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from PIL import Image
from pptx import Presentation
from pptx.util import Inches

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))

import beautify_runner  # noqa: E402
import check_numbers  # noqa: E402
import contact_sheet  # noqa: E402
import ds_run  # noqa: E402
import pptx_ingest  # noqa: E402
import real_render  # noqa: E402
import shell_compose  # noqa: E402
import stage_metrics  # noqa: E402


def _write_json(path: Path, data: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    return path


def _make_minimal_pptx_zip(path: Path, num_slides: int, salt: str = 'v1') -> Path:
    sld_ids = ''.join(f'<p:sldId id="{256 + i}" r:id="rId{i + 1}"/>' for i in range(num_slides))
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<p:sldIdLst>{sld_ids}</p:sldIdLst><!-- {salt} --></p:presentation>'
    )
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('ppt/presentation.xml', xml)
    return path


def _make_real_pdf(path: Path, num_pages: int) -> Path:
    colors = [(220, 40, 40), (40, 160, 60), (40, 90, 220), (200, 140, 20), (140, 60, 190)]
    imgs = [Image.new('RGB', (320, 180), colors[i % len(colors)]) for i in range(num_pages)]
    imgs[0].save(path, 'PDF', save_all=True, append_images=imgs[1:])
    return path


def _make_single_slide_pptx(
    path: Path,
    body_text: str = 'Approved budget 138',
    extra_text: str = 'Value 15 and repeat 15',
    cell_a: str = '15',
    cell_b: str = '27',
    img_path: Path | None = None,
) -> Path:
    prs = Presentation()
    prs.slide_width = Inches(13.333333)
    prs.slide_height = Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    tb = sl.shapes.add_textbox(Inches(0.5), Inches(0.4), Inches(10), Inches(1.2))
    tb.text_frame.text = body_text
    p2 = tb.text_frame.add_paragraph()
    p2.text = extra_text
    tbl = sl.shapes.add_table(2, 2, Inches(0.5), Inches(2.0), Inches(5.0), Inches(1.5)).table
    tbl.cell(0, 0).text = 'ColA'
    tbl.cell(0, 1).text = 'ColB'
    tbl.cell(1, 0).text = cell_a
    tbl.cell(1, 1).text = cell_b
    if img_path is not None:
        sl.shapes.add_picture(str(img_path), Inches(6.5), Inches(2.0), width=Inches(2.5))
    prs.save(str(path))
    return path


class TestP01DataStructuresAndIntake(unittest.TestCase):
    def test_real_inspect_int_tables_and_table_plus_image_hint(self):
        """P0-1 & P1: Real template_clone_fill.py inspect emits integer `tables: 1`, not list."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            img = root / 'evidence.png'
            Image.new('RGB', (200, 120), (20, 100, 200)).save(img, 'PNG')
            src_pptx = _make_single_slide_pptx(root / 'source.pptx', img_path=img)
            tpl_pptx = _make_single_slide_pptx(root / 'template.pptx', img_path=None)
            deck = root / 'deck'

            rc = ds_run.main([
                '--mode', 'beautify', '--deck', str(deck), '--stage', 'intake',
                '--source', str(src_pptx), '--template', str(tpl_pptx), '--lane', 'lite',
            ])
            self.assertEqual(rc, 2)  # WAIT_CONFIRM_1 (no TypeError on int tables!)
            summary = json.loads((deck / 'build' / 'beautify-intake-summary.json').read_text(encoding='utf-8'))
            self.assertEqual(summary['max_template_tables'], 1)
            self.assertIn('table_plus_image_review', summary['pages'][0]['risks'])

    def test_check_numbers_handles_list_lead(self):
        """P0-1: Historical t03 plan.json has list-valued `lead`; check_numbers must not TypeError."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plan = _write_json(root / 'plan.json', {
                'pages': [
                    {'no': 1, 'title': '概览', 'lead': ['预算 138 万元', '完成率 95%'], 'items': [{'text': '数据 138'}]},
                ]
            })
            out = root / 'numbers.md'
            rc = check_numbers.main([str(plan), '--out', str(out)])
            self.assertEqual(rc, 0)
            self.assertTrue(out.is_file())


class TestP02StrictShellCompatibility(unittest.TestCase):
    def test_shell_compose_emits_strict_css_meta_and_slots(self):
        with tempfile.TemporaryDirectory() as td:
            deck = Path(td) / 'strict-deck'
            tpl_sha = 'a' * 64
            _write_json(deck / 'template-selection.json', {'mode': 'template', 'template': {'id': 't31', 'name': 'T31'}})
            _write_json(deck / 'template' / 'template-lock.json', {'source_sha256': tpl_sha, 'recommended_layout': 'Blank'})
            (deck / 'template' / 'template.css').write_text(':root { --accent: #0052D9; }\n', encoding='utf-8')
            _write_json(deck / 'template' / 'template.json', {
                'source_sha256': tpl_sha,
                'slide_size': {'design_space': {'width_px': 1600, 'height_px': 900, 'px_per_pt': 1600.0 / 960.0}},
                'slides': [
                    {'no': 1, 'text_slots': [{'slot_id': 't1', 'rect': [80, 60, 800, 90], 'font_size_pt': 32}]},
                ],
            })
            _write_json(deck / 'template' / 'page-map.json', {
                'status': 'mapped',
                'template_sha256': tpl_sha,
                'pages': [
                    {'page_no': 1, 'status': 'mapped', 'template_slide': 1},
                    {'page_no': 2, 'status': 'template-custom', 'template_custom_reason': '双表缺槽'},
                ],
            })
            _write_json(deck / 'plan' / 'plan.json', {
                'pages': [
                    {'no': 1, 'page_id': 'p01', 'title': '封面'},
                    {'no': 2, 'page_id': 'p02', 'title': '数据纳管', 'template_custom': True, 'template_custom_reason': '双表缺槽'},
                ]
            })

            shell_compose.init_shells(deck, lane='full')
            comp = shell_compose.compose_shells(deck)
            self.assertEqual(comp['status'], 'ok')

            style_css = (deck / 'slides' / 'style.css').read_text(encoding='utf-8')
            self.assertIn('template-profile: strict', style_css)
            self.assertIn('--accent: #0052D9', style_css)

            h1 = (deck / 'slides' / '01.html').read_text(encoding='utf-8')
            self.assertIn('name="template-profile"', h1)
            self.assertIn(tpl_sha, h1)
            self.assertIn('data-plan-no="1"', h1)
            self.assertIn('data-template-slide="1"', h1)
            self.assertIn('class="tpl-text tpl-slot" data-template-slot="t1"', h1)
            self.assertNotIn('slide_1_body', h1)

            h2 = (deck / 'slides' / '02.html').read_text(encoding='utf-8')
            self.assertIn('data-plan-no="2"', h2)
            self.assertIn('data-template-custom="true"', h2)

            # P0-4: Editing fragment without re-composing MUST fail verify_shells!
            (deck / 'content' / 'p02.fragment.html').write_text('<p>updated without compose</p>', encoding='utf-8')
            ver = shell_compose.verify_shells(deck)
            self.assertEqual(ver['status'], 'failed')
            self.assertTrue(any('尚未重新合成' in i for i in ver['issues']))


class TestP03StrictFinalCheckNegativeCases(unittest.TestCase):
    def test_five_negative_cases_and_good_pass(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            deck = root / 'check-deck'
            img_a = root / 'img_a.png'
            img_b = root / 'img_b.png'
            Image.new('RGB', (160, 100), (200, 40, 40)).save(img_a, 'PNG')
            Image.new('RGB', (160, 100), (40, 200, 80)).save(img_b, 'PNG')

            src_pptx = _make_single_slide_pptx(root / 'raw.pptx', img_path=img_a)
            # Ingest with real pptx_ingest.py!
            pptx_ingest.main([str(src_pptx), '--out', str(deck / 'ingest' / 'pptx')])
            _write_json(deck / 'plan' / 'plan.json', {
                'pages': [{'no': 1, 'page_id': 'p01', 'title': 'Approved budget 138'}]
            })

            # 0. Good deck passes!
            good = _make_single_slide_pptx(root / 'good.pptx', img_path=img_a)
            self.assertEqual(ds_run.main(['--mode', 'beautify', '--deck', str(deck), '--stage', 'check', '--pptx', str(good)]), 0)

            # 1. Negative: non-table text/number changed (Approved budget 138 -> Incorrect budget 999)
            bad_text = _make_single_slide_pptx(root / 'bad_text.pptx', body_text='Incorrect budget 999', img_path=img_a)
            self.assertEqual(ds_run.main(['--mode', 'beautify', '--deck', str(deck), '--stage', 'check', '--pptx', str(bad_text)]), 1)

            # 2. Negative: table cells A & B swapped (15 <-> 27)
            bad_swap = _make_single_slide_pptx(root / 'bad_swap.pptx', cell_a='27', cell_b='15', img_path=img_a)
            self.assertEqual(ds_run.main(['--mode', 'beautify', '--deck', str(deck), '--stage', 'check', '--pptx', str(bad_swap)]), 1)

            # 3. Negative: dropped one duplicate value ("Value 15 and repeat 15" -> "Value 15 and repeat")
            bad_dup = _make_single_slide_pptx(root / 'bad_dup.pptx', extra_text='Value 15 and repeat', img_path=img_a)
            self.assertEqual(ds_run.main(['--mode', 'beautify', '--deck', str(deck), '--stage', 'check', '--pptx', str(bad_dup)]), 1)

            # 4. Negative: same image count, wrong image substituted (img_b instead of img_a)
            bad_img = _make_single_slide_pptx(root / 'bad_img.pptx', img_path=img_b)
            self.assertEqual(ds_run.main(['--mode', 'beautify', '--deck', str(deck), '--stage', 'check', '--pptx', str(bad_img)]), 1)

            # 5. Negative: missing source inventory.json MUST fail (never soft-pass!)
            (deck / 'ingest' / 'pptx' / 'inventory.json').unlink()
            self.assertEqual(ds_run.main(['--mode', 'beautify', '--deck', str(deck), '--stage', 'check', '--pptx', str(good)]), 1)


class TestP04AuthFieldsAndDeliverStates(unittest.TestCase):
    def test_real_image_page_ids_rejected_when_mismatched(self):
        with tempfile.TemporaryDirectory() as td:
            deck = Path(td) / 'auth-deck'
            _write_json(deck / 'ingest' / 'pptx' / 'inventory.json', {'slides': [{'no': 1, 'text': ['A'], 'tables': [], 'images': []}]})
            _write_json(deck / 'plan' / 'plan.json', {'pages': [{'no': 1, 'page_id': 'p01', 'title': 'A'}]})
            _write_json(deck / 'image-policy.json', {
                'status': 'confirmed',
                'generate_images': True,
                'image_page_ids': ['p99'],  # real production field name!
            })
            rc = ds_run.main(['--mode', 'beautify', '--deck', str(deck), '--stage', 'prep', '--lane', 'full', '--skip-doctor'])
            self.assertEqual(rc, 1)
            rep = json.loads((deck / 'build' / 'beautify-report.json').read_text(encoding='utf-8'))
            self.assertTrue(any('p99' in i['message'] for i in rep['issues']))

    def test_deliver_separates_wait_manual_packaged_and_delivered(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            deck = root / 'del-deck'
            stage_metrics.init_task(deck, host='dsh', lane='lite', task_type='beautify')
            stage_metrics.mark_milestone(deck, 'rep_ready')
            src_pptx = _make_single_slide_pptx(root / 'raw.pptx')
            pptx_ingest.main([str(src_pptx), '--out', str(deck / 'ingest' / 'pptx')])
            good = _make_single_slide_pptx(deck / 'final.pptx')

            real_sub = beautify_runner._run_subcmd

            # Missing LibreOffice -> WAIT_MANUAL_VERIFY (rc=2) & NO first_delivered milestone!
            def fake_no_lo(d, stage, cmd, allow_rc=(0,)):
                if len(cmd) > 1 and Path(cmd[1]).name == 'real_render.py':
                    return mock.Mock(returncode=2, stdout='no lo', stderr='')
                return real_sub(d, stage, cmd, allow_rc=allow_rc)

            with mock.patch.object(beautify_runner, '_run_subcmd', side_effect=fake_no_lo):
                rc = ds_run.main(['--mode', 'beautify', '--deck', str(deck), '--stage', 'deliver', '--pptx', str(good)])
                self.assertEqual(rc, 2)
                m = json.loads((deck / 'delivery' / 'delivery-manifest.json').read_text(encoding='utf-8'))
                self.assertEqual(m['delivery_status'], 'WAIT_MANUAL_VERIFY')
                self.assertNotIn('first_delivered', stage_metrics.summarize(deck)['milestones_iso'])


class TestBatch0Utilities(unittest.TestCase):
    def test_real_render_v3_cache_and_pdf_rebuild(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            deck = _make_minimal_pptx_zip(root / 'demo.pptx', 3)
            out = root / 'real'
            fake_soffice = root / 'fake_soffice'
            fake_soffice.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
            fake_soffice.chmod(0o755)
            calls = {'count': 0}

            def fake_run(cmd, **kwargs):
                calls['count'] += 1
                outdir = Path(cmd[cmd.index('--outdir') + 1])
                _make_real_pdf(outdir / 'demo.pdf', 3)
                return mock.Mock(returncode=0, stdout='', stderr='')

            with mock.patch.object(real_render, 'find_soffice', return_value=str(fake_soffice)), \
                 mock.patch.object(real_render.subprocess, 'run', side_effect=fake_run):
                self.assertEqual(real_render.main([str(deck), '--out', str(out)]), 0)
                self.assertEqual(calls['count'], 1)
                (out / 'pages' / 'p2.png').unlink()
                self.assertEqual(real_render.main([str(deck), '--out', str(out)]), 0)
                self.assertEqual(calls['count'], 1)  # rebuilt from cached PDF!
                self.assertTrue(real_render._is_valid_png(out / 'pages' / 'p2.png'))

    def test_contact_sheet_source_labels_outside_image(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            imgs = []
            for idx in (1, 2, 3):
                p = root / f'p{idx}.png'
                Image.new('RGB', (640, 360), (255, 0, 0)).save(p, 'PNG')
                imgs.append(str(p))
            out = root / 'sheets'
            contact_sheet.main([*imgs, '--page-numbers', '1,3,4', '--out', str(out)])
            m = json.loads((out / 'sheets-manifest.json').read_text(encoding='utf-8'))
            self.assertEqual([t['label'] for t in m['sheets'][0]['tiles']], ['P01', 'P03', 'P04'])
            img_box = m['sheets'][0]['tiles'][0]['slot']['image_box']
            self.assertEqual(Image.open(out / 'sheet_01.png').getpixel((img_box[0] + 10, img_box[1] + 10)), (255, 0, 0))


class TestRound2Fixes(unittest.TestCase):
    def test_group1_mixed_build_without_old_external_and_revtest_propagates(self):
        """Group 1: Build t03-style mixed deck with NO historical external PPTX, then edit P3 -> REVTEST reaches PPTX."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            deck = root / 't03-mix'
            tpl = _make_single_slide_pptx(root / 'tpl.pptx', body_text='模板页', extra_text='')
            _write_json(deck / 'plan' / 'plan.json', {
                'pages': [
                    {'no': 1, 'page_id': 'p01', 'title': '封面', 'mode': 'clone', 'template_slide': 1},
                    {'no': 2, 'page_id': 'p02', 'title': '三维建设情况', 'mode': 'custom_html',
                     'template_custom': True, 'template_custom_reason': '定制页'},
                ]
            })
            _write_json(deck / 'template' / 'fill-spec.json', {
                'slides': [
                    {'source_slide': 1},
                    {'external_slide': {'pptx': '../build/custom-pages-t03.pptx', 'slide': 1}},
                ]
            })

            shell_compose.init_shells(deck, lane='lite')
            frag2 = deck / 'content' / 'p02.fragment.html'
            frag2.write_text('<section><h1>三维建设情况</h1></section>\n', encoding='utf-8')

            # Intercept build_deck.py to emit a real PPTX containing the exact text from custom_html/*.html
            # (fast & headless-browser-free while exercising real template_clone_fill.py merge!)
            real_sub = beautify_runner._run_subcmd

            def fake_build_deck(d, stage, cmd, allow_rc=(0,)):
                if len(cmd) > 1 and Path(cmd[1]).name == 'build_deck.py':
                    src_dir = Path(cmd[cmd.index('--src') + 1])
                    out_p = Path(cmd[cmd.index('--out') + 1])
                    prs = Presentation()
                    prs.slide_width = Inches(13.333333)
                    prs.slide_height = Inches(7.5)
                    for hf in sorted(src_dir.glob('*.html')):
                        sl = prs.slides.add_slide(prs.slide_layouts[6])
                        tb = sl.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(10), Inches(1.5))
                        tb.text_frame.text = hf.read_text(encoding='utf-8')
                    prs.save(str(out_p))
                    return mock.Mock(returncode=0, stdout='built', stderr='')
                return real_sub(d, stage, cmd, allow_rc=allow_rc)

            out_pptx = deck / 'build' / 'merged.pptx'
            with mock.patch.object(beautify_runner, '_run_subcmd', side_effect=fake_build_deck):
                # 1. Build with NO pre-existing custom-pages-t03.pptx -> succeeds!
                self.assertFalse((deck / 'build' / 'custom-pages-t03.pptx').exists())
                rc1 = ds_run.main([
                    '--mode', 'beautify', '--deck', str(deck), '--stage', 'build',
                    '--lane', 'lite', '--template', str(tpl), '--out', str(out_pptx),
                ])
                self.assertEqual(rc1, 0)
                p2_text_1 = ' '.join(sh.text_frame.text for sh in Presentation(str(out_pptx)).slides[1].shapes if sh.has_text_frame)
                self.assertIn('三维建设情况', p2_text_1)
                self.assertNotIn('REVTEST', p2_text_1)

                # 2. Edit fragment to append REVTEST -> rebuild -> final PPTX MUST contain REVTEST!
                frag2.write_text('<section><h1>三维建设情况 REVTEST</h1></section>\n', encoding='utf-8')
                rc2 = ds_run.main([
                    '--mode', 'beautify', '--deck', str(deck), '--stage', 'build',
                    '--lane', 'lite', '--template', str(tpl), '--out', str(out_pptx),
                ])
                self.assertEqual(rc2, 0)
                p2_text_2 = ' '.join(sh.text_frame.text for sh in Presentation(str(out_pptx)).slides[1].shapes if sh.has_text_frame)
                self.assertIn('三维建设情况 REVTEST', p2_text_2)

    def test_group2_rep_isolation_after_full_compose_and_refresh_on_edit(self):
        """Group 2: Full 5-page compose then rep --rep-pages 1,3,4 yields 3 slides; editing P4 refreshes rep PPTX."""
        with tempfile.TemporaryDirectory() as td:
            deck = Path(td) / 't31-rep'
            _write_json(deck / 'plan' / 'plan.json', {
                'pages': [{'no': i, 'page_id': f'p{i:02d}', 'title': f'第{i}页'} for i in range(1, 6)]
            })
            shell_compose.init_shells(deck, lane='full')
            shell_compose.compose_shells(deck)  # All 5 slides now exist in slides/!
            self.assertEqual(len(list((deck / 'slides').glob('*.html'))), 5)

            real_sub = beautify_runner._run_subcmd

            def fake_sub(d, stage, cmd, allow_rc=(0,)):
                script = Path(cmd[1]).name if len(cmd) > 1 else ''
                if script == 'build_deck.py':
                    src_dir = Path(cmd[cmd.index('--src') + 1])
                    out_p = Path(cmd[cmd.index('--out') + 1])
                    prs = Presentation()
                    for hf in sorted(src_dir.glob('*.html')):
                        sl = prs.slides.add_slide(prs.slide_layouts[6])
                        tb = sl.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(8), Inches(1))
                        tb.text_frame.text = hf.read_text(encoding='utf-8')
                    prs.save(str(out_p))
                    return mock.Mock(returncode=0, stdout='ok', stderr='')
                if script == 'real_render.py':
                    pptx_in = Path(cmd[2])
                    out_dir = Path(cmd[cmd.index('--out') + 1])
                    pages_dir = out_dir / 'pages'
                    if pages_dir.exists():
                        import shutil as _sh
                        _sh.rmtree(pages_dir)
                    pages_dir.mkdir(parents=True, exist_ok=True)
                    n = len(Presentation(str(pptx_in)).slides)
                    _make_real_pdf(out_dir / f'{pptx_in.stem}.pdf', n)
                    for i in range(1, n + 1):
                        Image.new('RGB', (640, 360), (40 * i, 120, 180)).save(pages_dir / f'p{i}.png', 'PNG')
                    return mock.Mock(returncode=0, stdout='ok', stderr='')
                return real_sub(d, stage, cmd, allow_rc=allow_rc)

            with mock.patch.object(beautify_runner, '_run_subcmd', side_effect=fake_sub):
                rc1 = ds_run.main(['--mode', 'beautify', '--deck', str(deck), '--stage', 'rep', '--lane', 'full', '--rep-pages', '1,3,4'])
                self.assertEqual(rc1, 2)
                rep_pptx = deck / 'build' / 'representative.pptx'
                self.assertEqual(len(Presentation(str(rep_pptx)).slides), 3)  # Exactly 3 slides, NOT 5!
                sha1 = hashlib.sha256(rep_pptx.read_bytes()).hexdigest()

                # Edit P4 fragment -> re-run rep -> representative.pptx MUST rebuild with new sha & content!
                (deck / 'content' / 'p04.fragment.html').write_text('<section><h1>P4 UPDATED</h1></section>\n', encoding='utf-8')
                rc2 = ds_run.main(['--mode', 'beautify', '--deck', str(deck), '--stage', 'rep', '--lane', 'full', '--rep-pages', '1,3,4'])
                self.assertEqual(rc2, 2)
                sha2 = hashlib.sha256(rep_pptx.read_bytes()).hexdigest()
                self.assertNotEqual(sha1, sha2)
                p3_text = ' '.join(sh.text_frame.text for sh in Presentation(str(rep_pptx)).slides[2].shapes if sh.has_text_frame)
                self.assertIn('P4 UPDATED', p3_text)

    def test_group3_dense_native_table_compact_margins(self):
        """Group 3: Dense 20-row native table uses compact margins so bottom total row isn't clipped."""
        import build_deck
        prs = Presentation()
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        rows = [['序号', '单位', '数值']] + [[str(i), f'省{i}', str(i * 10)] for i in range(1, 19)] + [['合计', '-', '1710']]
        build_deck.add_native_table(sl, {
            'rect': [40, 120, 700, 680],
            'rows': rows,
            'header': True,
            'col_widths': [50, 350, 300],
            'font_px': 16,
        }, px_per_in=120.0)
        tbl = next(sh.table for sh in sl.shapes if sh.has_table)
        self.assertLessEqual(tbl.cell(1, 0).margin_top, Inches(0.01))
        self.assertLessEqual(tbl.cell(1, 0).margin_left, Inches(0.03))
        self.assertEqual(tbl.cell(len(rows) - 1, 0).text, '合计')

    def test_group4_false_positives_and_new_false_negatives(self):
        """Group 4: Audit decoration, off-canvas text, extra table pass; entity-swap & added 999% fail."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            deck = root / 'g4-deck'
            # 1. Entity-number swap ('甲公司 15 万元，乙公司 27 万元' -> '甲公司 27 万元，乙公司 15 万元') MUST FAIL!
            src1 = _make_single_slide_pptx(root / 's1.pptx', body_text='甲公司 15 万元，乙公司 27 万元', extra_text='毛利率 15%')
            pptx_ingest.main([str(src1), '--out', str(deck / 'ingest' / 'pptx')])
            bad_swap = _make_single_slide_pptx(root / 'swap.pptx', body_text='甲公司 27 万元，乙公司 15 万元', extra_text='毛利率 15%')
            self.assertEqual(ds_run.main(['--mode', 'beautify', '--deck', str(deck), '--stage', 'check', '--pptx', str(bad_swap)]), 1)

            # 2. Unauthorized added business fact ('毛利率 15%' -> '毛利率 15% 同比增长 999%') MUST FAIL!
            bad_add = _make_single_slide_pptx(root / 'add.pptx', body_text='甲公司 15 万元，乙公司 27 万元', extra_text='毛利率 15% 同比增长 999%')
            self.assertEqual(ds_run.main(['--mode', 'beautify', '--deck', str(deck), '--stage', 'check', '--pptx', str(bad_add)]), 1)

            # 3. False-positive fixes: off-canvas text + decorative image + extra table before original table MUST PASS!
            inv_path = deck / 'ingest' / 'pptx' / 'inventory.json'
            inv = json.loads(inv_path.read_text(encoding='utf-8'))
            # Add off-canvas '配色方案' shape (left=-236.6, width=209.6 -> right=-27 <= 0)
            inv['slides'][0]['shapes'].append({
                'name': 'OffCanvasNote', 'left_px': -236.6, 'top_px': 50.0, 'width_px': 209.6, 'height_px': 40.0, 'text': '配色方案'
            })
            inv['slides'][0]['text'].append('配色方案')
            # Add decorative image in inventory + mark role='decoration' in redesign-audit.json
            inv['slides'][0]['images'].append({'name': 'DecorBg', 'path': 'media/decor.png', 'sha256': 'deadbeef' * 8})
            _write_json(inv_path, inv)
            _write_json(deck / 'plan' / 'redesign-audit.json', {
                'slides': [{'source_slide_no': 1, 'visual_checked': True, 'current_type': 'table',
                            'image_actions': [{'source_name': 'DecorBg', 'role': 'decoration'}]}]
            })
            # Build PPTX with an EXTRA 3x3 table placed BEFORE the original 2x2 table
            prs = Presentation()
            sl = prs.slides.add_slide(prs.slide_layouts[6])
            tb = sl.shapes.add_textbox(Inches(0.5), Inches(0.4), Inches(10), Inches(1.2))
            tb.text_frame.text = '甲公司 15 万元，乙公司 27 万元'
            tb.text_frame.add_paragraph().text = '毛利率 15%'
            t_extra = sl.shapes.add_table(3, 3, Inches(0.5), Inches(1.8), Inches(4), Inches(1.5)).table
            t_extra.cell(0, 0).text = '重建表'
            t_orig = sl.shapes.add_table(2, 2, Inches(5.0), Inches(1.8), Inches(4), Inches(1.5)).table
            t_orig.cell(0, 0).text, t_orig.cell(0, 1).text = 'ColA', 'ColB'
            t_orig.cell(1, 0).text, t_orig.cell(1, 1).text = '15', '27'
            fp_ok = root / 'fp_ok.pptx'
            prs.save(str(fp_ok))
            self.assertEqual(ds_run.main(['--mode', 'beautify', '--deck', str(deck), '--stage', 'check', '--pptx', str(fp_ok)]), 0)

    def test_round3_real_build_deck_10in_locked_mixed_custom(self):
        """Round 3 (#1 & #2): Real non-mocked build_deck.py --mixed-custom-for matches 10x5.625in EMU with template-selection.json."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            deck = root / 'mix10'
            tpl_10 = deck / 'template' / 'tpl10.pptx'
            tpl_10.parent.mkdir(parents=True, exist_ok=True)
            prs_t = Presentation()
            prs_t.slide_width = Inches(10.0)
            prs_t.slide_height = Inches(5.625)
            prs_t.slides.add_slide(prs_t.slide_layouts[6])
            prs_t.save(str(tpl_10))

            _write_json(deck / 'template-selection.json', {'mode': 'template', 'template': {'id': 't03', 'path': str(tpl_10)}})
            _write_json(deck / 'plan' / 'plan.json', {
                'pages': [
                    {'no': 1, 'page_id': 'p01', 'title': '封面', 'mode': 'clone', 'template_slide': 1},
                    {'no': 2, 'page_id': 'p02', 'title': '定制页', 'mode': 'custom_html',
                     'template_custom': True, 'template_custom_reason': '10英寸混编测试'},
                ]
            })
            _write_json(deck / 'template' / 'fill-spec.json', {
                'slides': [
                    {'source_slide': 1},
                    {'external_slide': {'pptx': '../build/custom-pages.pptx', 'slide': 1}},
                ]
            })
            shell_compose.init_shells(deck, lane='lite')
            (deck / 'content' / 'p02.fragment.html').write_text('<section><h1>10IN_REAL_BUILD</h1></section>\n', encoding='utf-8')
            out_p = deck / 'build' / 'merged10.pptx'
            rc = ds_run.main([
                '--mode', 'beautify', '--deck', str(deck), '--stage', 'build',
                '--lane', 'lite', '--template', str(tpl_10), '--out', str(out_p),
            ])
            self.assertEqual(rc, 0)
            ext_prs = Presentation(str(deck / 'build' / 'custom-pages.pptx'))
            fin_prs = Presentation(str(out_p))
            self.assertEqual((ext_prs.slide_width, ext_prs.slide_height), (9144000, 5143500))
            self.assertEqual((fin_prs.slide_width, fin_prs.slide_height), (9144000, 5143500))
            p2_txt = ' '.join(sh.text_frame.text for sh in fin_prs.slides[1].shapes if sh.has_text_frame)
            self.assertIn('10IN_REAL_BUILD', p2_txt)

    def test_round3_deliver_renders_before_check_and_blocks_clipped_table(self):
        """Round 3 (#4): check without PDF -> STRUCTURAL_OK; first deliver renders PDF & blocks clipped table."""
        from pptx.util import Pt
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            deck = root / 'clip'
            bad = deck / 'clipped.pptx'
            bad.parent.mkdir(parents=True, exist_ok=True)
            prs = Presentation()
            prs.slide_width = Inches(13.333333)
            prs.slide_height = Inches(7.5)
            sl = prs.slides.add_slide(prs.slide_layouts[6])
            sl.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(8), Inches(0.5)).text_frame.text = '汇总'
            tbl = sl.shapes.add_table(22, 2, Inches(0.5), Inches(1.2), Inches(8), Inches(9.5)).table
            for r in range(22):
                tbl.rows[r].height = Inches(0.45)
                vals = ['序号', '数值'] if r == 0 else (['合计', '25392'] if r == 21 else [str(r), str(r * 10)])
                for c, v in enumerate(vals):
                    tbl.cell(r, c).text = v
                    for p in tbl.cell(r, c).text_frame.paragraphs:
                        for run in p.runs:
                            run.font.size = Pt(16)
            prs.save(str(bad))
            pptx_ingest.main([str(bad), '--out', str(deck / 'ingest' / 'pptx')])

            rc1 = ds_run.main(['--mode', 'beautify', '--deck', str(deck), '--stage', 'check', '--pptx', str(bad)])
            self.assertEqual(rc1, 0)
            chk1 = json.loads((deck / 'build' / 'final-check-summary.json').read_text(encoding='utf-8'))
            self.assertFalse(chk1['check_scope']['render_verified'])

            stage_metrics.init_task(deck, host='dsh', lane='lite', task_type='beautify')
            stage_metrics.mark_milestone(deck, 'rep_ready')
            rc2 = ds_run.main(['--mode', 'beautify', '--deck', str(deck), '--stage', 'deliver', '--pptx', str(bad)])
            self.assertEqual(rc2, 1)
            self.assertFalse((deck / 'delivery' / 'delivery-manifest.json').exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
