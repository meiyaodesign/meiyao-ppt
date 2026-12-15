#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for the new intake / QA tools.

    python3 tests/test_intake_tools.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
from platform_compat import file_url, find_chrome  # noqa: E402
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
        raise AssertionError('%s\nexit=%s\n%s' % (' '.join(map(str, args)), r.returncode,
                                                  (r.stderr or r.stdout)[-1200:]))
    return r


def make_pptx(path):
    from pptx import Presentation
    from pptx.util import Inches
    from PIL import Image

    img = path.parent / 'red.png'
    Image.new('RGB', (240, 120), '#1E62FF').save(img)

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    slide.shapes.title.text = '测试标题'
    box = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(4), Inches(1))
    box.text_frame.text = '正文要点一'
    table = slide.shapes.add_table(3, 2, Inches(1), Inches(3.2), Inches(5), Inches(1.4)).table
    table.cell(0, 0).text = '项目'
    table.cell(0, 1).text = '数值'
    table.cell(1, 0).text = '接入'
    table.cell(1, 1).text = '1240'
    table.cell(2, 0).text = '覆盖'
    table.cell(2, 1).text = '86'
    slide.shapes.add_picture(str(img), Inches(6), Inches(2), Inches(2))
    slide.notes_slide.notes_text_frame.text = '这是演讲备注'
    prs.save(str(path))


def test_pptx_ingest():
    with tempfile.TemporaryDirectory() as td:
        pptx = Path(td) / 'old.pptx'
        make_pptx(pptx)
        out = Path(td) / 'out'
        run([PY, SCRIPTS / 'pptx_ingest.py', pptx, '--out', out])
        rep = json.loads((out / 'inventory.json').read_text(encoding='utf-8'))
        assert rep['summary']['slides'] == 1, rep['summary']
        assert rep['summary']['tables'] == 1, rep['summary']
        assert rep['summary']['images'] == 1, rep['summary']
        assert rep['slides'][0]['notes'] == '这是演讲备注', rep['slides'][0]['notes']
        md = (out / 'inventory.md').read_text(encoding='utf-8')
        assert '测试标题' in md and '表格 3×2' in md and '演讲备注' in md, md[:500]
        assert list((out / 'media').glob('*.png')), list((out / 'media').iterdir())


def test_inspect_deck():
    with tempfile.TemporaryDirectory() as td:
        pptx = Path(td) / 'old.pptx'
        make_pptx(pptx)
        out = Path(td) / 'inspect.json'
        run([PY, SCRIPTS / 'inspect_deck.py', pptx, '--json', out])
        rep = json.loads(out.read_text(encoding='utf-8'))
        assert rep['summary']['pages'] == 1, rep['summary']
        assert rep['summary']['tables'] == 1, rep['summary']
        assert rep['summary']['pictures'] == 1, rep['summary']
        assert rep['summary']['pages_without_notes'] == 0, rep['summary']
        assert rep['summary']['out_of_bounds'] == 0, rep['summary']
        fonts = rep['summary']['fonts']
        assert fonts, rep['summary']


def make_pdf(path):
    html = path.with_suffix('.html')
    html.write_text(
        '<!doctype html><html><body><h1>测试 PDF 标题</h1><p>第一页正文</p>'
        '<p style="page-break-before:always">第二页正文 1240</p></body></html>',
        encoding='utf-8')
    chrome = find_chrome()
    run([chrome, '--headless=new', '--disable-gpu', '--no-pdf-header-footer',
         '--print-to-pdf=' + str(path), file_url(html)])


def test_pdf_ingest():
    with tempfile.TemporaryDirectory() as td:
        pdf = Path(td) / 'doc.pdf'
        make_pdf(pdf)
        out = Path(td) / 'out'
        run([PY, SCRIPTS / 'pdf_ingest.py', pdf, '--out', out])
        rep = json.loads((out / 'inventory.json').read_text(encoding='utf-8'))
        assert rep['pages'] == 2, rep
        assert rep['has_text_layer'] is True, rep
        assert '测试 PDF 标题' in (out / 'content.md').read_text(encoding='utf-8')
        assert len(list((out / 'pages').glob('*.png'))) == 2


def test_pptx_template():
    with tempfile.TemporaryDirectory() as td:
        pptx = Path(td) / 'old.pptx'
        make_pptx(pptx)
        out = Path(td) / 'template'
        run([PY, SCRIPTS / 'pptx_template.py', pptx, '--out', out])
        rep = json.loads((out / 'template.json').read_text(encoding='utf-8'))
        accent = rep['tokens']['light']['accent']
        assert accent and accent.startswith('#'), rep['tokens']
        assert rep['layouts'], rep['layouts']
        assert rep.get('layout_details') and rep.get('recommended_layout'), rep.keys()
        assert '版式明细' in (out / 'style.md').read_text(encoding='utf-8')
        assert '--accent' in (out / 'style.md').read_text(encoding='utf-8')


def test_apply_style():
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / 'l2'
        run([PY, SCRIPTS / 'apply_style.py', out, '--style', 'l2', '--with-complex'])
        css = (out / 'style.css').read_text(encoding='utf-8')
        assert 'preset l2' in css and '--accent:#0E5A50' in css, css[-500:]
        assert (out / 'complex.html').exists()
        assert (out / 'cover.html').exists() and (out / 'content.html').exists()


def test_script_to_plan_batch():
    with tempfile.TemporaryDirectory() as td:
        md = Path(td) / 'script.md'
        md.write_text('''# 批量测试

## 01 cover
title: 一页一句话
lead: 非 Word 路径也能按页型批量
stat: 1,240 | 在线设备
stat: 98.6 | % 可用率

## 02 cards
title: 三个能力
relation: hierarchy
source: b012
- 统一接入：多协议设备接入。
- 实时感知：秒级采集与告警。
- 协同处置：工单闭环。

## 03 chart
title: 关键指标
| 指标 | 2024 | 2025 |
| --- | --- | --- |
| 在线率 | 96 | 98.6 |
| 覆盖率 | 72 | 86 |

## 04 closing
title: 下一步
- 先试点
- 再推广
''', encoding='utf-8')
        out = Path(td) / 'plan'
        run([PY, SCRIPTS / 'script_to_plan.py', md, '--out', out])
        plan = json.loads((out / 'plan.json').read_text(encoding='utf-8'))
        assert [p['relation'] for p in plan['pages']] == ['frame', 'hierarchy', 'composition', 'frame']
        assert plan['pages'][1]['notes']['trace'] == ['b012'], plan['pages'][1]['notes']
        assert plan['warnings'], plan['warnings']
        slides = Path(td) / 'slides'
        run([PY, SCRIPTS / 'render_plan.py', out / 'plan.json', '--out', slides, '--charts', 'auto'])
        assert len(list(slides.glob('*.html'))) == 4
        assert 'data-layout="chart"' in (slides / '03.html').read_text(encoding='utf-8')
        r = run([PY, SCRIPTS / 'lint_pages.py', str(slides / '*.html'),
                 '--out', Path(td) / 'lint'])
        assert '0 error' in r.stdout.strip().splitlines()[-1], r.stdout


def test_library_manifest():
    with tempfile.TemporaryDirectory() as td:
        lib = Path(td) / 'lib'
        lib.mkdir()
        make_pptx(lib / 'brand.pptx')
        (lib / 'chart.svg').write_text('<svg/>', encoding='utf-8')
        (lib / 'photo.png').write_bytes((lib / 'red.png').read_bytes())
        out = Path(td) / 'out'
        run([PY, SCRIPTS / 'library_manifest.py', lib, '--out', out])
        md = (out / 'ASSETS.md').read_text(encoding='utf-8')
        assert 'PPT 模板/成品' in md and 'chart.svg' in md, md[:400]
        assert 'photo.png' not in md, md[:400]


def test_complex_starter_lint():
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / 'd2'
        run([PY, SCRIPTS / 'apply_style.py', out, '--style', 'd2', '--with-complex'])
        r = run([PY, SCRIPTS / 'lint_pages.py', str(out / '*.html'),
                 '--out', Path(td) / 'lint'])
        assert '0 error' in r.stdout.strip().splitlines()[-1], r.stdout


def test_real_render_fallback():
    import shutil
    if shutil.which('soffice') \
            or Path('/Applications/LibreOffice.app/Contents/MacOS/soffice').exists() \
            or (Path.home() / 'Applications/LibreOffice.app/Contents/MacOS/soffice').exists():
        return  # real renderer available; nothing to assert here
    r = run([PY, SCRIPTS / 'real_render.py', '/tmp/nope.pptx',
             '--out', '/tmp/real-render-test'], expect=2)
    assert 'PowerPoint / Keynote' in (r.stdout + r.stderr), r.stdout + r.stderr


def test_real_render_when_available():
    import shutil
    soffice = (Path.home() / 'Applications/LibreOffice.app/Contents/MacOS/soffice')
    if not (shutil.which('soffice') or soffice.exists()
            or Path('/Applications/LibreOffice.app/Contents/MacOS/soffice').exists()):
        return
    with tempfile.TemporaryDirectory() as td:
        pages = Path(td) / 'pages'
        run([PY, SCRIPTS / 'apply_style.py', pages, '--style', 'l2', '--with-complex'])
        deck = Path(td) / 'deck.pptx'
        run([PY, SCRIPTS / 'build_deck.py', '--on-unsupported', 'degrade', '--src', pages, '--out', deck, '--no-cache'])
        out = Path(td) / 'real'
        run([PY, SCRIPTS / 'real_render.py', deck, '--out', out])
        assert len(list((out / 'pages').glob('*.png'))) == 3


def test_keep_structure_and_relation():
    # covered in test_doc_pipeline; this is a smoke check that the flag exists
    r = run([PY, SCRIPTS / 'plan_deck.py', '--help'])
    assert '--keep-structure' in r.stdout


def main():
    check('pptx_ingest: 文字/表格/图片/备注', test_pptx_ingest)
    check('pdf_ingest: 文字层 + 页面图', test_pdf_ingest)
    check('inspect_deck: 结构统计', test_inspect_deck)
    check('pptx_template: 主题色/字体/版式', test_pptx_template)
    check('apply_style: starter + preset + 复杂页', test_apply_style)
    check('script_to_plan: Markdown 批量出页', test_script_to_plan_batch)
    check('library_manifest: 非图片资产清单', test_library_manifest)
    check('complex starter: lint 零 error', test_complex_starter_lint)
    check('real_render: 真实渲染（已装 LibreOffice）', test_real_render_when_available)
    check('real_render: 无渲染器时的降级提示', test_real_render_fallback)
    check('plan_deck: --keep-structure 存在', test_keep_structure_and_relation)
    print('\n%d passed, %d failed' % (passed, failed))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
