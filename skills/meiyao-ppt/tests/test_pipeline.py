#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for the meiyao-ppt pipeline.

    python3 tests/test_pipeline.py

Covers the two failures that shipped before the suite existed:
  * flex row "icon + bare text" lost its label (封面三个胶囊没有标题)
  * a page could go out with an orphan line / collision nobody noticed
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from pptx import Presentation

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
FIX = ROOT / 'tests' / 'fixtures'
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


def run(cmd):
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True)


def build(out):
    r = run([PY, SCRIPTS / 'build_deck.py', '--on-unsupported', 'degrade', '--src', FIX / 'deck', '--out', out])
    assert r.returncode == 0, r.stdout + r.stderr
    return r


TMP = Path(tempfile.mkdtemp(prefix='meiyao-test-'))
DECK = TMP / 'fixture.pptx'


def t_build():
    build(DECK)
    assert DECK.exists(), 'no pptx produced'
    prs = Presentation(DECK)
    assert len(prs.slides) == 2, 'expected 2 slides, got %d' % len(prs.slides)


def t_text_boxes():
    prs = Presentation(DECK)
    texts = []
    for s in prs.slides:
        for sh in s.shapes:
            if sh.has_text_frame:
                t = sh.text_frame.text
                if t.strip():
                    texts.append(t)
    joined = '\n'.join(texts)
    assert len(texts) >= 20, 'too few text boxes: %d' % len(texts)


def t_flex_labels_survive():
    prs = Presentation(DECK)
    texts = [sh.text_frame.text.strip() for s in prs.slides for sh in s.shapes
             if sh.has_text_frame and sh.text_frame.text.strip()]
    for label in ('统一感知', '智能决策', '开放赋能'):
        assert label in texts, 'flex label dropped: %s' % label


def t_key_strings():
    prs = Presentation(DECK)
    joined = '\n'.join(sh.text_frame.text for s in prs.slides for sh in s.shapes
                       if sh.has_text_frame)
    for key in ('重点词', '把能力串成一条链路', '受理', '核实', '同一池塘管理'):
        assert key in joined, 'missing copy: %s' % key


def t_notes_and_single_line():
    prs = Presentation(DECK)
    for i, s in enumerate(prs.slides, 1):
        note = s.notes_slide.notes_text_frame.text if s.has_notes_slide else ''
        assert note.strip(), 'slide %d lost its notes' % i
    # the label boxes must not be allowed to wrap
    labels = [sh for s in prs.slides for sh in s.shapes
              if sh.has_text_frame and sh.text_frame.text.strip() in ('统一感知', '智能决策')]
    assert labels, 'labels not found'
    for sh in labels:
        assert sh.text_frame.word_wrap is False, 'single-line label left wrappable'


def t_cache():
    first = build(DECK)
    second = build(DECK)
    assert '(cached)' in second.stdout, 'second build did not reuse plates'
    prs = Presentation(DECK)
    assert len(prs.slides) == 2


def t_lint_clean():
    r = run([PY, SCRIPTS / 'lint_pages.py', str(FIX / 'deck' / '*.html'), '--out', TMP / 'lint'])
    assert r.returncode == 0, r.stdout + r.stderr
    assert 'error=0' in r.stdout


def t_lint_catches():
    r = run([PY, SCRIPTS / 'lint_pages.py', FIX / 'bad.html', '--out', TMP / 'lintbad'])
    assert r.returncode == 1, 'lint should fail on the broken fixture'
    for kind in ('out-of-canvas', 'collision', 'orphan'):
        assert kind in r.stdout, 'lint missed %s' % kind


if __name__ == '__main__':
    check('build fixtures', t_build)
    check('text boxes exist', t_text_boxes)
    check('flex labels survive', t_flex_labels_survive)
    check('key copy present', t_key_strings)
    check('notes + no-wrap', t_notes_and_single_line)
    check('plate cache', t_cache)
    check('lint clean on fixtures', t_lint_clean)
    check('lint catches broken page', t_lint_catches)
    print('\n%d passed, %d failed' % (passed, failed))
    sys.exit(1 if failed else 0)
