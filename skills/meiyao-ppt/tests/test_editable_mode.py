#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Strict editable mode: ask -> choose PNG or degrade.

    python3 tests/test_editable_mode.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image
from pptx import Presentation

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
PY = sys.executable

passed, failed = 0, 0


def check(name, fn):
    global passed, failed
    try:
        fn()
        print('PASS  %s' % name)
        passed += 1
    except Exception as e:  # noqa: BLE001
        print('FAIL  %s\n      %s' % (name, e))
        failed += 1


def run(args, expect=0):
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True)
    if r.returncode != expect:
        raise AssertionError('%s\nexit=%s\n%s' % (
            ' '.join(map(str, args)), r.returncode, (r.stderr or r.stdout)[-1200:]))
    return r


def make_pages(td):
    pages = Path(td) / 'slides'
    pages.mkdir()
    Image.new('RGB', (600, 400), '#E81D2C').save(pages / 'photo.png')
    (pages / '01.html').write_text('''<!doctype html><html><head><meta charset="utf-8">
<style>html,body{margin:0}
.stage{position:relative;width:1600px;height:900px;overflow:hidden;
  background:linear-gradient(135deg,#F7F2EB,#EFE6D9)}
.card{position:absolute;left:96px;top:260px;width:640px;height:260px;
  background:#fff;border:1px solid #ddd;border-radius:18px}
h1{position:absolute;left:96px;top:110px;font-size:52px;color:#222}
.t{position:absolute;left:120px;top:420px;font-size:22px;color:#333}
img{position:absolute;left:96px;top:600px;width:300px;height:150px;
  object-fit:cover;border-radius:14px}
</style></head><body><div class="stage">
<h1>可编辑测试</h1><div class="card"></div><div class="t">卡片文字必须可编辑。</div>
<img src="photo.png" alt="样例">
</div></body></html>''', encoding='utf-8')
    return pages


def test_ask_then_degrade():
    with tempfile.TemporaryDirectory() as td:
        pages = make_pages(td)
        deck = Path(td) / 'd.pptx'
        rep = Path(td) / 'fallback.md'
        r = run([PY, SCRIPTS / 'build_deck.py', '--src', pages, '--out', deck,
                 '--no-cache', '--fallback-report', rep], expect=2)
        assert '需要用户选择' in r.stdout, r.stdout
        assert rep.exists() and Path(td, 'fallback.json').exists()
        run([PY, SCRIPTS / 'build_deck.py', '--src', pages, '--out', deck,
             '--no-cache', '--on-unsupported', 'degrade'])
        prs = Presentation(str(deck))
        slide = prs.slides[0]
        shapes = [sh for sh in slide.shapes if sh.shape_type == 1]
        assert shapes, 'card did not become a native shape'
        texts = [sh.text_frame.text for sh in slide.shapes
                 if getattr(sh, 'has_text_frame', False)]
        assert any('卡片文字必须可编辑' in t for t in texts), texts
        pics = [sh for sh in slide.shapes if sh.shape_type == 13]
        assert len(pics) == 2, len(pics)  # background plate + photo


def test_raster_choice():
    with tempfile.TemporaryDirectory() as td:
        pages = make_pages(td)
        deck = Path(td) / 'd.pptx'
        rep = Path(td) / 'fallback.md'
        run([PY, SCRIPTS / 'build_deck.py', '--src', pages, '--out', deck,
             '--no-cache', '--fallback-report', rep], expect=2)
        tmpl = json.loads(Path(td, 'fallback.json').read_text(encoding='utf-8'))
        rid = next(k for k, v in tmpl.items() if v == '')
        policy = Path(td) / 'policy.json'
        policy.write_text(json.dumps({rid: 'raster'}), encoding='utf-8')
        run([PY, SCRIPTS / 'build_deck.py', '--src', pages, '--out', deck,
             '--no-cache', '--fallback-policy', policy])
        prs = Presentation(str(deck))
        pics = [sh for sh in prs.slides[0].shapes if sh.shape_type == 13]
        assert len(pics) == 2, len(pics)  # plate + rasterized image
        texts = [sh.text_frame.text for sh in prs.slides[0].shapes
                 if getattr(sh, 'has_text_frame', False)]
        assert any('卡片文字必须可编辑' in t for t in texts), texts


if __name__ == '__main__':
    check('ask gate -> degrade', test_ask_then_degrade)
    check('ask gate -> raster', test_raster_choice)
    print('\n%d passed, %d failed' % (passed, failed))
    sys.exit(1 if failed else 0)
