#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for quality / delivery tools.

    python3 tests/test_quality_tools.py
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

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
    if expect is not None and r.returncode != expect:
        raise AssertionError('%s\nexit=%s\n%s' % (
            ' '.join(map(str, args)), r.returncode, (r.stderr or r.stdout)[-1500:]))
    return r


def style_pages(td):
    out = Path(td) / 'pages'
    run([PY, SCRIPTS / 'apply_style.py', out, '--style', 'l2', '--with-complex'])
    return out


def test_fonts():
    with tempfile.TemporaryDirectory() as td:
        pages = style_pages(td)
        run([PY, SCRIPTS / 'check_fonts.py', pages, '--out', Path(td) / 'f', '--strict'])
        bad = Path(td) / 'bad'
        bad.mkdir()
        (bad / 'a.html').write_text(
            '<style>body{font-family:"NoSuchFont";}</style>', encoding='utf-8')
        r = run([PY, SCRIPTS / 'check_fonts.py', bad, '--out', Path(td) / 'f2',
                 '--strict'], expect=1)
        assert 'MISSING' in r.stdout, r.stdout


def test_render_pdf():
    with tempfile.TemporaryDirectory() as td:
        pages = style_pages(td)
        pdf = Path(td) / 'deck.pdf'
        run([PY, SCRIPTS / 'render_pdf.py', str(pages / '*.html'), '--out', pdf,
             '--work', Path(td) / 'pdfwork'])
        run([PY, SCRIPTS / 'pdf_ingest.py', pdf, '--out', Path(td) / 'ing',
             '--no-pages'])
        rep = json.loads((Path(td) / 'ing' / 'inventory.json').read_text(encoding='utf-8'))
        assert rep['pages'] == 3 and rep['has_text_layer'] is True, rep


def test_visual_qa():
    with tempfile.TemporaryDirectory() as td:
        pages = style_pages(td)
        run([PY, SCRIPTS / 'visual_qa.py', str(pages / '*.html'),
             '--out', Path(td) / 'v', '--fail-on', 'error'])
        bad = Path(td) / 'bad'
        bad.mkdir()
        (bad / '01.html').write_text('''<!doctype html><html><head><title>x</title>
<style>.stage{position:relative;width:1600px;height:900px;background:#fff}
p{position:absolute;left:100px;top:100px;font-size:16px;color:#999}</style></head>
<body><div class="stage"><p>低对比度正文，应该被抓出来。</p></div></body></html>''',
                                  encoding='utf-8')
        r = run([PY, SCRIPTS / 'visual_qa.py', bad / '01.html',
                 '--out', Path(td) / 'v2', '--fail-on', 'error'], expect=1)
        assert 'contrast' in r.stdout, r.stdout


def test_visual_regression():
    from PIL import Image
    with tempfile.TemporaryDirectory() as td:
        a, b = Path(td) / 'a', Path(td) / 'b'
        a.mkdir()
        b.mkdir()
        for d in (a, b):
            Image.new('RGB', (160, 90), '#1E62FF').save(d / 'p01.png')
        run([PY, SCRIPTS / 'visual_regression.py', a, b, '--out', Path(td) / 'r'])
        rep = json.loads((Path(td) / 'r' / 'regression.json').read_text(encoding='utf-8'))
        assert rep['pages'][0]['changed_ratio'] == 0, rep


def test_story_copy_numbers():
    with tempfile.TemporaryDirectory() as td:
        script = Path(td) / 'script.md'
        script.write_text('''# 测试
## 01 cover
title: 标题
source: 原文
## 02 cards
title: 三个能力
relation: hierarchy
source: b012
- 一：说明一。
- 二：说明二。
- 三：说明三。
## 03 chart
title: 指标
source: b020
| 指标 | 2024 | 2025 |
| --- | --- | --- |
| 在线率 | 96 | 98 |
## 04 closing
title: 下一步
- 先试点
''', encoding='utf-8')
        run([PY, SCRIPTS / 'script_to_plan.py', script, '--out', Path(td) / 'plan'])
        run([PY, SCRIPTS / 'check_story.py', Path(td) / 'plan' / 'plan.json',
             '--out', Path(td) / 'story.md', '--strict'])
        changed = Path(td) / 'script2.md'
        changed.write_text(script.read_text(encoding='utf-8').replace('三个能力', '四个能力'),
                           encoding='utf-8')
        r = run([PY, SCRIPTS / 'copy_diff.py', script, changed,
                 '--out', Path(td) / 'diff.md'])
        assert 'title:' in (Path(td) / 'diff.md').read_text(encoding='utf-8')
        nums = Path(td) / 'nums.md'
        nums.write_text('## 01\n在线设备 1,240 台\n## 02\n在线设备 1240 台\n',
                        encoding='utf-8')
        r = run([PY, SCRIPTS / 'check_numbers.py', nums, '--out', Path(td) / 'numbers.md'])
        assert '不同写法' in (Path(td) / 'numbers.md').read_text(encoding='utf-8')


def make_pptx(path):
    from pptx import Presentation
    from pptx.util import Inches
    from PIL import Image
    img = path.parent / 'x.png'
    Image.new('RGB', (80, 40), '#1E62FF').save(img)
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.shapes.add_picture(str(img), Inches(1), Inches(1), Inches(2))
    s.notes_slide.notes_text_frame.text = '备注'
    prs.save(str(path))


def test_a11y():
    with tempfile.TemporaryDirectory() as td:
        pptx = Path(td) / 'a.pptx'
        make_pptx(pptx)
        r = run([PY, SCRIPTS / 'a11y_deck.py', pptx, '--out', Path(td) / 'a11y',
                 '--strict'], expect=1)
        assert '缺 alt' in r.stdout, r.stdout


def test_match_assets():
    with tempfile.TemporaryDirectory() as td:
        plan = Path(td) / 'plan.json'
        plan.write_text(json.dumps({'pages': [
            {'no': 1, 'layout': 'cover', 'title': '无人机巡检', 'items': [], 'images': []},
            {'no': 2, 'layout': 'cards', 'title': '三个能力',
             'items': [{'text': '统一接入'}, {'text': '实时感知'}], 'images': []},
        ]}, ensure_ascii=False), encoding='utf-8')
        index = Path(td) / 'index.json'
        index.write_text(json.dumps([
            {'rel': '3d/无人机-蓝色.png', 'category': '3D主视觉', 'tone': '浅底',
             'aspect': 1.6, 'tags': ['无人机', '巡检'], 'colors': [{'hex': '#1E62FF'}]},
            {'rel': 'icons/icon.png', 'category': '图标', 'tone': '中性',
             'aspect': 1.0, 'tags': ['能力'], 'colors': []},
        ], ensure_ascii=False), encoding='utf-8')
        run([PY, SCRIPTS / 'match_assets.py', plan, '--index', index,
             '--tone', 'light', '--out', Path(td) / 'suggest.md'])
        text = (Path(td) / 'suggest.md').read_text(encoding='utf-8')
        assert '无人机-蓝色' in text and 'icon.png' in text, text


def test_state_diff_report():
    with tempfile.TemporaryDirectory() as td:
        deck = Path(td) / 'deck'
        (deck / 'plan').mkdir(parents=True)
        plan = {'pages': [{'no': 1, 'layout': 'cover', 'title': 'A', 'items': [],
                           'table': None, 'images': [], 'notes': {'trace': []}}],
                'summary': {'pages': 1, 'layouts': {'cover': 1}, 'relations': {'frame': 1}},
                'warnings': []}
        (deck / 'plan' / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False),
                                                 encoding='utf-8')
        run([PY, SCRIPTS / 'deck_state.py', deck, '--init', '--title', '测试'])
        run([PY, SCRIPTS / 'deck_state.py', deck, '--stage', '4-style',
             '--status', 'done', '--note', 'L2'])
        run([PY, SCRIPTS / 'deck_state.py', deck, '--snapshot', '--label', 'v1'])
        assert list((deck / 'versions').iterdir()), 'snapshot missing'
        assert (deck / 'state.json').exists()
        plan2 = dict(plan, pages=[dict(plan['pages'][0], title='B')])
        (deck / 'plan' / 'plan2.json').write_text(json.dumps(plan2, ensure_ascii=False),
                                                  encoding='utf-8')
        run([PY, SCRIPTS / 'diff_plan.py', deck / 'plan' / 'plan.json',
             deck / 'plan' / 'plan2.json', '--out', Path(td) / 'pd'])
        rep = json.loads((Path(td) / 'pd.json').read_text(encoding='utf-8'))
        assert rep['changed'] == [1], rep
        run([PY, SCRIPTS / 'deck_report.py', deck])
        assert (deck / 'deck-report.md').exists()


def test_font_pack():
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / 'pack'
        run([PY, SCRIPTS / 'font_pack.py', '--out', out])
        assert (out / 'README.md').exists()
        assert (out / 'install-fonts.command').exists()
        assert (out / 'install-fonts.ps1').exists()
        assert (out.with_suffix('.zip')).exists()
        assert 'fsType' in (out / 'README.md').read_text(encoding='utf-8')


def test_vision_index():
    from PIL import Image, ImageDraw, ImageFont
    with tempfile.TemporaryDirectory() as td:
        img = Path(td) / 'shot.png'
        im = Image.new('RGB', (600, 300), 'white')
        d = ImageDraw.Draw(im)
        try:
            f = ImageFont.truetype(str(Path.home() / 'Library/Fonts/AlibabaPuHuiTi-3-85-Bold.otf'), 48)
        except OSError:
            f = ImageFont.load_default()
        d.text((30, 60), '无人机巡检 数据大屏', font=f, fill='#1E62FF')
        im.save(img)
        out = Path(td) / 'vision.json'
        run([PY, SCRIPTS / 'vision_index.py', td, '--out', out, '--max', '1'])
        data = json.loads(out.read_text(encoding='utf-8'))
        assert data and 'labels' in data[0] and 'text' in data[0], data


def test_native_shapes():
    from pptx import Presentation
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / 'src'
        src.mkdir()
        shutil.copyfile(ROOT / 'assets/starters/light/style.css', src / 'style.css')
        (src / '01.html').write_text('''<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="style.css"><style>.card{left:96px;top:200px;width:500px;height:200px;padding:30px}</style>
</head><body><div class="stage"><div class="grid"></div>
<div class="card" data-native-shape="rect"><div class="cname">卡片</div><div class="cdesc">原生形状。</div></div>
</div></body></html>''', encoding='utf-8')
        out = Path(td) / 'd.pptx'
        run([PY, SCRIPTS / 'build_deck.py', '--on-unsupported', 'degrade', '--src', src, '--out', out,
             '--native-shapes', '--no-cache'])
        prs = Presentation(str(out))
        types = [sh.shape_type for sh in prs.slides[0].shapes]
        assert any('AUTO_SHAPE' in str(t) for t in types), types
        run([PY, SCRIPTS / 'check_fonts.py', out, '--out', Path(td) / 'fonts',
             '--strict'])


def test_layouts_lint():
    r = run([PY, SCRIPTS / 'lint_pages.py', str(ROOT / 'assets/layouts/*.html'),
             '--out', Path(tempfile.mkdtemp()) / 'lint'])
    assert '0 error' in r.stdout.strip().splitlines()[-1], r.stdout
    run([PY, SCRIPTS / 'visual_qa.py', str(ROOT / 'assets/layouts/*.html'),
         '--out', Path(tempfile.mkdtemp()) / 'visual', '--fail-on', 'error'])


def main():
    check('check_fonts: 可用/缺失', test_fonts)
    check('render_pdf: 可选文字 PDF', test_render_pdf)
    check('visual_qa: 对比度/网格/边距', test_visual_qa)
    check('visual_regression: 图像差异', test_visual_regression)
    check('story/copy/numbers', test_story_copy_numbers)
    check('match_assets: 逐页候选排序', test_match_assets)
    check('font_pack: 字体包 + 安装脚本', test_font_pack)
    check('vision_index: 标签 + OCR', test_vision_index)
    check('a11y_deck: 图片 alt', test_a11y)
    check('state/diff/report', test_state_diff_report)
    check('build_deck: data-native-shape', test_native_shapes)
    check('assets/layouts: lint 零 error', test_layouts_lint)
    print('\n%d passed, %d failed' % (passed, failed))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
