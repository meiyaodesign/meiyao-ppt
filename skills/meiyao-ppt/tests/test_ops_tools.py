#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for ops / delivery tools added in the last pass.

    python3 tests/test_ops_tools.py
"""
import json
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


def record_decisions(deck, visuals='no', pages=''):
    deck = Path(deck)
    run([PY, SCRIPTS / 'project_decisions.py', 'design-entry', '--deck', deck,
         '--mode', 'custom', '--target', '商务风', '--authority', 'user-choice',
         '--reference-policy', 'none', '--evidence', '测试明确完全原创、不查参考库'])
    (deck / 'plan').mkdir(parents=True, exist_ok=True)
    (deck / 'plan' / 'expression-units.md').write_text('表达单元', encoding='utf-8')
    (deck / 'plan' / 'plan.json').write_text('{"pages":[{},{}]}', encoding='utf-8')
    run([PY, SCRIPTS / 'project_decisions.py', 'capacity', '--deck', deck,
         '--status', 'clear', '--note', '测试容量'])
    run([PY, SCRIPTS / 'project_decisions.py', 'intake', '--deck', deck,
         '--focus', '度量规范框架', '--audience', '项目管理人员',
         '--purpose', '规范宣贯培训', '--depth', '标准说明'])
    evidence = '测试确认插图' if visuals == 'yes' else '测试确认不插图'
    run([PY, SCRIPTS / 'project_decisions.py', 'outline', '--deck', deck,
         '--visuals', visuals, '--pages', pages, '--visuals-authority', 'user-choice',
         '--visuals-evidence', evidence, '--note', '测试确认'])



def test_doctor():
    r = run([PY, SCRIPTS / 'doctor.py', '--strict', '--json', '/tmp/doctor-test.json'])
    assert 'chrome | OK' in r.stdout and 'libreoffice | OK' in r.stdout, r.stdout


def make_template(path):
    from pptx import Presentation
    from pptx.util import Inches
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.dml.color import RGBColor
    from pptx.oxml.ns import qn

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    layout = prs.slide_layouts[5]  # Title Only
    tmp = prs.slides.add_slide(layout)
    blocker = tmp.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0,
                                   prs.slide_width, prs.slide_height)
    blocker.name = 'Blocker'
    blocker.fill.solid()
    blocker.fill.fore_color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    blocker.line.fill.background()
    logo = tmp.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.35), Inches(0.3),
                                Inches(0.6), Inches(0.6))
    logo.name = 'Logo'
    logo.fill.solid()
    logo.fill.fore_color.rgb = RGBColor(0xE8, 0x1D, 0x2C)
    logo.line.fill.background()
    for i, shp in enumerate((blocker, logo)):
        shp._element.nvSpPr.cNvPr.set('id', str(900 + i))
        layout.shapes._spTree.append(shp._element)
    sld_ids = prs.slides._sldIdLst
    for sld_id in list(sld_ids):
        prs.part.drop_rel(sld_id.get(qn('r:id')))
        sld_ids.remove(sld_id)
    sample = prs.slides.add_slide(prs.slide_layouts[6])
    box = sample.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    box.text = 'REMOVE ME'
    prs.save(str(path))


def test_template_inheritance():
    from pptx import Presentation
    from pptx.oxml.ns import qn
    with tempfile.TemporaryDirectory() as td:
        template = Path(td) / 'brand.pptx'
        make_template(template)
        pages = style_pages(td)
        out = Path(td) / 'deck.pptx'
        texts = Path(td) / 'text-source.json'
        run([PY, SCRIPTS / 'build_deck.py', '--on-unsupported', 'degrade', '--src', pages, '--out', out,
             '--template', template, '--layout', 'Title Only',
             '--skip-class', 'brand', '--text-source', texts,
             '--no-cache', '--jobs', '1'])
        prs = Presentation(str(out))
        assert len(prs.slides) == 3, len(prs.slides)
        slide = prs.slides[0]
        assert slide.slide_layout.name == 'Title Only'
        assert not any(sh.is_placeholder for sh in slide.shapes)
        bg = slide._element.find(qn('p:cSld')).find(qn('p:bg'))
        assert bg is not None and bg.find('.//' + qn('a:blip')) is not None
        names = [sh.name for sh in slide.slide_layout.shapes]
        assert 'Logo' in names and 'Blocker' not in names, names
        all_text = ' '.join(sh.text_frame.text for sh in prs.slides[0].shapes
                            if getattr(sh, 'has_text_frame', False))
        assert 'REMOVE ME' not in all_text
        data = json.loads(texts.read_text(encoding='utf-8'))
        assert len(data['pages']) == 3 and data['pages'][0]['text'].strip()


def test_verify_text():
    from pptx import Presentation
    with tempfile.TemporaryDirectory() as td:
        deck = Path(td) / 'deck.pptx'
        source = Path(td) / 'source.json'
        run([PY, SCRIPTS / 'build_deck.py', '--on-unsupported', 'degrade',
             '--src', ROOT / 'tests/fixtures/deck', '--out', deck,
             '--text-source', source, '--verify-text', '--no-cache', '--jobs', '1'])
        assert (Path(td) / 'deck.text-verify.md').exists()
        run([PY, SCRIPTS / 'verify_text.py', deck, '--source', source, '--strict'])
        prs = Presentation(str(deck))
        for shape in prs.slides[0].shapes:
            if getattr(shape, 'has_text_frame', False) and shape.text_frame.text.strip():
                shape.text_frame.text = ''
                break
        prs.save(str(deck))
        run([PY, SCRIPTS / 'verify_text.py', deck, '--source', source, '--strict'], expect=1)


def test_elements_pilot():
    data = json.loads((ROOT / 'assets/elements/index.json').read_text(encoding='utf-8'))
    els = data['elements']
    assert els
    for e in els:
        assert e['status'] == 'approved' and e['isolated']
        assert e['visual_review'] == 'complete'
        p = ROOT / 'assets/elements' / e['file']
        assert p.exists() and p.with_suffix('.md').exists()
        from PIL import Image
        assert Image.open(p).getchannel('A').getextrema() == (0, 255)
    rejected = json.loads((ROOT / 'assets/elements/_audit/index.json').read_text())['elements']
    assert all(e['status'] in ('rejected', 'reference-only', 'deprecated') for e in rejected)
    assert not {e['id'] for e in rejected} & {e['id'] for e in els}

def test_render_plan_style():
    with tempfile.TemporaryDirectory() as td:
        plan = {'source': {'file': 'x.md', 'title': '测试'}, 'pages': [
            {'no': 1, 'layout': 'cover', 'relation': 'frame', 'title': '测试封面', 'items': []},
            {'no': 2, 'layout': 'bullets', 'relation': 'support', 'title': '要点',
             'items': [{'text': '第一条'}, {'text': '第二条'}]},
        ]}
        pp = Path(td) / 'plan.json'
        pp.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        out = Path(td) / 'slides'
        run([PY, SCRIPTS / 'render_plan.py', pp, '--out', out, '--style', 'l4'])
        css = (out / 'style.css').read_text(encoding='utf-8')
        assert 'style preset l4' in css, css[-500:]
        assert '--bg1:#F7F4F2' in css, css[:1500]
        assert '--accent:#C8102E' in css, css[:1500]
        report = (out / 'render_report.md').read_text(encoding='utf-8')
        assert 'preset l4' in report, report[:300]
        # no --style: read the approved direction next to the plan
        (Path(td) / 'direction-approved.md').write_text(
            '# 设计方向确认\n\n- 选定：**A · 红白画册**（l4）\n', encoding='utf-8')
        out2 = Path(td) / 'slides-auto'
        run([PY, SCRIPTS / 'render_plan.py', pp, '--out', out2])
        assert 'style preset l4' in (out2 / 'style.css').read_text(encoding='utf-8')


def test_build_deck_native_table_no_duplicate():
    from pptx import Presentation
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / 'slides'
        src.mkdir()
        native = {'objects': [{
            'kind': 'table', 'rect': [100, 200, 600, 100],
            'rows': [['A', 'B'], ['C', 'D']], 'header': True,
            'col_widths': [300, 300], 'row_heights': [50, 50],
            'header_fill': 'C8102E', 'header_color': 'FFFFFF',
            'body_color': '1A1A1A', 'body_fill': 'FFFFFF',
            'zebra_fill': 'FDF3F3', 'border_color': 'F0D6D8',
            'font_px': 14, 'header_font_px': 14}]}
        html = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0}.stage{position:relative;width:1600px;height:900px;background:#fff}
</style></head><body><div class="stage">
<div style="position:absolute;left:100px;top:100px;font-size:30px">标题</div>
<div data-native="table" style="position:absolute;left:100px;top:200px;width:600px;height:100px">A B C D</div>
<div style="position:absolute;left:100px;top:400px;writing-mode:vertical-rl;font-size:14px">VERT</div>
<script type="application/json" id="__native">%s</script>
</div></body></html>""" % json.dumps(native, ensure_ascii=False)
        (src / '01.html').write_text(html, encoding='utf-8')
        deck = Path(td) / 'deck.pptx'
        run([PY, SCRIPTS / 'build_deck.py', '--on-unsupported', 'degrade', '--src', src, '--out', deck,
             '--no-cache', '--jobs', '1'])
        prs = Presentation(str(deck))
        slide = prs.slides[0]
        boxes = [sh.text_frame.text for sh in slide.shapes
                 if getattr(sh, 'has_text_frame', False)]
        assert '标题' in boxes, boxes
        for t in ('A', 'B', 'C', 'D', 'VERT'):
            assert t not in boxes, boxes
        tables = [sh for sh in slide.shapes if getattr(sh, 'has_table', False)]
        assert len(tables) == 1, len(tables)
        tbl = tables[0].table
        assert [tbl.cell(0, 0).text, tbl.cell(0, 1).text] == ['A', 'B']
        assert [tbl.cell(1, 0).text, tbl.cell(1, 1).text] == ['C', 'D']


def test_font_paths_portable():
    import sys
    sys.path.insert(0, str(SCRIPTS))
    import font_paths
    found = font_paths._find_font('AlibabaPuHuiTi-3-55-Regular.otf')
    if found:
        out = font_paths.rewrite(
            "url('file:///Users/someone/Library/Fonts/AlibabaPuHuiTi-3-55-Regular.otf')")
        assert 'file://' + str(Path.home()) in out or found.as_posix() in out, out
        assert '/Users/someone' not in out, out
        assert font_paths.install_hint()
    else:
        raw = "url('file:///Users/someone/Library/Fonts/X.otf')"
        assert font_paths.rewrite(raw) == raw
        assert font_paths.missing_fonts(raw) == ['X.otf']


def test_platform_compat():
    import sys
    sys.path.insert(0, str(SCRIPTS))
    import platform_compat as pc
    assert pc.find_chrome(required=False), 'no Chrome/Edge found'
    assert pc.file_url('/tmp/a b/中文.html').startswith('file://')
    assert '%20' in pc.file_url('/tmp/a b/中文.html')
    # Windows drive letters and backslashes must produce a valid file URL
    class _P:
        def __init__(self, x): self.x = x
        def expanduser(self): return self
        def resolve(self): return self
        def as_posix(self): return self.x.replace('\\', '/')
    old = pc.Path
    pc.Path = _P
    try:
        win = pc.file_url(r'C:\Users\张三\a b.html')
        assert win.startswith('file:///C:/Users/'), win
        assert '%20' in win and '\\' not in win, win
    finally:
        pc.Path = old
    assert pc.font_dirs()
    assert pc.pil_font_candidates()
    # platform-specific fallbacks must never be empty
    for key in ('windows', 'mac', 'linux'):
        old = pc.platform_key
        pc.platform_key = lambda k=key: k
        assert pc.cjk_fonts() and pc.latin_fonts()
        pc.platform_key = old
    # font_paths should rewrite a known filename to an existing path
    import font_paths
    found = font_paths._find_font('AlibabaPuHuiTi-3-55-Regular.otf')
    if found:
        out = font_paths.rewrite('url(\'file:///Users/x/Library/Fonts/AlibabaPuHuiTi-3-55-Regular.otf\')')
        assert 'file://' in out and '/Users/x' not in out, out


def test_pdf_ingest_cross_platform():
    import subprocess
    from pathlib import Path
    chrome = None
    import sys
    sys.path.insert(0, str(SCRIPTS))
    import platform_compat as pc
    chrome = pc.find_chrome(required=False)
    if not chrome:
        return
    with tempfile.TemporaryDirectory() as td:
        html = Path(td) / 't.html'
        html.write_text('<html><body><h1>PDF 测试</h1><p>hello</p></body></html>',
                        encoding='utf-8')
        pdf = Path(td) / 't.pdf'
        subprocess.run([chrome, '--headless=new', '--disable-gpu', '--no-pdf-header-footer',
                        '--print-to-pdf=' + str(pdf), pc.file_url(html)],
                       check=True, capture_output=True)
        out = Path(td) / 'out'
        run([PY, SCRIPTS / 'pdf_ingest.py', pdf, '--out', out, '--backend', 'pypdfium2'])
        data = json.loads((out / 'inventory.json').read_text(encoding='utf-8'))
        assert data['pages'] == 1 and data['backend'] == 'pypdfium2', data
        assert 'PDF' in (out / 'content.md').read_text(encoding='utf-8')
        assert (out / 'pages/p1.png').exists()


def test_green_blue_styles():
    for style in ('l5', 'l6'):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / style
            run([PY, SCRIPTS / 'apply_style.py', out, '--style', style, '--with-complex'])
            css = (out / 'style.css').read_text(encoding='utf-8')
            assert 'preset %s' % style in css, css[-300:]


def test_reference_library():
    from PIL import Image
    with tempfile.TemporaryDirectory() as td:
        lib = Path(td) / 'lib'
        lib.mkdir()
        Image.new('RGB', (1600, 900), '#1E62FF').save(lib / 'cover-blue.png')
        Image.new('RGB', (1600, 900), '#F5F7FA').save(lib / 'table-metrics.png')
        (lib / 'table-metrics.md').write_text('季度指标表格，同口径对比', encoding='utf-8')
        refs = lib / '_refs'
        run([PY, SCRIPTS / 'reference_index.py', lib, '--out', refs, '--no-contact'])
        data = json.loads((refs / 'references.json').read_text(encoding='utf-8'))
        assert data['count'] == 2
        plan = {'source': {'file': 'demo.md'}, 'pages': [
            {'no': 1, 'layout': 'cover', 'relation': 'frame', 'title': '封面', 'items': []},
            {'no': 2, 'layout': 'table', 'relation': 'comparison', 'title': '指标',
             'items': [], 'table': {'rows': [['a', 'b']]}},
        ]}
        plan_path = Path(td) / 'plan.json'
        plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        out = Path(td) / 'reference-map.md'
        run([PY, SCRIPTS / 'reference_map.py', plan_path,
             '--index', refs / 'references.json', '--no-builtin', '--out', out,
             '--strict', '--require-user'])
        text = out.read_text(encoding='utf-8')
        assert '封面 · 主视觉压字' in text and '表格 · 指标矩阵' in text
        assert 'cover-blue.png' in text and 'table-metrics.png' in text
        assert (Path(td) / 'reference-map.json').exists()


def test_gate():
    with tempfile.TemporaryDirectory() as td:
        deck = Path(td) / 'deck'
        (deck / 'ingest').mkdir(parents=True)
        (deck / 'ingest' / 'content.md').write_text('x', encoding='utf-8')
        run([PY, SCRIPTS / 'gate.py', deck, '--stage', '1-brief'], expect=1)
        run([PY, SCRIPTS / 'project_decisions.py', 'design-entry', '--deck', deck,
             '--mode', 'custom', '--target', '商务风', '--authority', 'user-choice',
             '--evidence', '用户已选自定义商务风'])
        (deck / 'brief.md').write_text('x', encoding='utf-8')
        run([PY, SCRIPTS / 'gate.py', deck, '--stage', '1-brief'], expect=1)
        run([PY, SCRIPTS / 'project_decisions.py', 'intake', '--deck', deck,
             '--focus', '度量规范框架', '--audience', '项目管理人员',
             '--purpose', '规范宣贯培训', '--depth', '标准说明'])
        run([PY, SCRIPTS / 'gate.py', deck, '--stage', '1-brief'], expect=0)


def test_gate_direction():
    with tempfile.TemporaryDirectory() as td:
        deck = Path(td) / 'deck'
        (deck / 'ingest').mkdir(parents=True)
        (deck / 'ingest' / 'content.md').write_text('x', encoding='utf-8')
        (deck / 'brief.md').write_text('x', encoding='utf-8')
        (deck / 'content-ledger.md').write_text('x', encoding='utf-8')
        (deck / 'plan').mkdir()
        (deck / 'plan' / 'script.md').write_text('x', encoding='utf-8')
        (deck / 'plan' / 'plan.json').write_text('{"pages":[{},{}]}', encoding='utf-8')
        record_decisions(deck)
        (deck / 'directions' / 'a').mkdir(parents=True)
        (deck / 'directions' / 'b').mkdir()
        (deck / 'directions' / 'c').mkdir()
        run([PY, SCRIPTS / 'gate.py', deck, '--stage', '4-direction'], expect=1)
        (deck / 'direction-approved.md').write_text('A', encoding='utf-8')
        run([PY, SCRIPTS / 'gate.py', deck, '--stage', '4-direction'], expect=1)
        run([PY, SCRIPTS / 'project_decisions.py', 'image-policy', '--deck', deck,
             '--generate', 'no', '--note', '测试沿用现有素材'])
        run([PY, SCRIPTS / 'gate.py', deck, '--stage', '4-direction'], expect=0)
        run([PY, SCRIPTS / 'gate.py', deck, '--stage', '4-direction',
             '--has-template'], expect=0)


def test_gate_representative():
    with tempfile.TemporaryDirectory() as td:
        deck = Path(td) / 'deck'
        (deck / 'ingest').mkdir(parents=True)
        (deck / 'ingest' / 'content.md').write_text('x', encoding='utf-8')
        (deck / 'brief.md').write_text('x', encoding='utf-8')
        (deck / 'content-ledger.md').write_text('x', encoding='utf-8')
        (deck / 'plan').mkdir()
        (deck / 'plan' / 'script.md').write_text('x', encoding='utf-8')
        record_decisions(deck)
        (deck / 'direction-approved.md').write_text('approved', encoding='utf-8')
        run([PY, SCRIPTS / 'project_decisions.py', 'image-policy', '--deck', deck,
             '--generate', 'no', '--note', '测试沿用现有素材'])
        (deck / 'style.md').write_text('style', encoding='utf-8')
        (deck / 'tone.txt').write_text('light', encoding='utf-8')
        (deck / 'asset-map.md').write_text('assets', encoding='utf-8')
        (deck / 'reference-map.md').write_text('refs', encoding='utf-8')
        (deck / 'design-spec.md').write_text('spec', encoding='utf-8')
        (deck / 'build').mkdir()
        (deck / 'build' / 'representative.pptx').write_bytes(b'fixture')
        (deck / 'build' / 'preflight.json').write_text('{"status":"ready"}', encoding='utf-8')
        validation = deck / 'build' / 'representative-validation.json'
        validation.write_text('{"status":"passed"}', encoding='utf-8')
        approval = deck / 'representative-approval.json'
        approval.write_text(json.dumps({'status': 'approved', 'outline_sha256':
            json.loads((deck / 'outline-approval.json').read_text())['content_sha256']}), encoding='utf-8')
        run([PY, SCRIPTS / 'gate.py', deck, '--stage', '7-spec', '--variants', '1'])
        validation.write_text('{"status":"failed"}', encoding='utf-8')
        run([PY, SCRIPTS / 'gate.py', deck, '--stage', '7-spec', '--variants', '1'], expect=1)
        validation.write_text('{"status":"passed"}', encoding='utf-8')
        approval.write_text(json.dumps({'status': 'revise-requested', 'outline_sha256':
            json.loads((deck / 'outline-approval.json').read_text())['content_sha256']}), encoding='utf-8')
        run([PY, SCRIPTS / 'gate.py', deck, '--stage', '7-spec', '--variants', '1'], expect=1)


def test_verify_text_table_order():
    import importlib.util
    from pptx import Presentation
    from pptx.util import Inches
    with tempfile.TemporaryDirectory() as td:
        pptx = Path(td) / 'table.pptx'
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        table = slide.shapes.add_table(1, 3, Inches(1), Inches(1),
                                       Inches(6), Inches(0.8)).table
        for i, text in enumerate(('指标', '2024', '2025')):
            table.cell(0, i).text = text
        prs.save(str(pptx))
        spec = importlib.util.spec_from_file_location(
            'verify_text', SCRIPTS / 'verify_text.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        pages = [{'no': 1, 'source': '01.html', 'text': '指标  指标 2024 2025'}]
        rep = mod.compare(pptx, pages)
        assert rep['missing'] == 0, rep


def test_design_directions():
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / 'directions'
        run([PY, SCRIPTS / 'design_directions.py', '--draft', '--out', out,
             '--title', '测试主题', '--no-render'])
        for letter in 'abc':
            assert (out / letter / '01.html').exists()
            assert (out / letter / '02.html').exists()
            assert (out / letter / 'direction.md').exists()
            card = json.loads((out / letter / 'direction.json').read_text(encoding='utf-8'))
            assert card['tokens'].get('--accent') and len(card['pages']) == 2
        assert '三个设计方向' in (out / 'directions.md').read_text(encoding='utf-8')
        record_decisions(Path(td), visuals='yes', pages='all')
        rejected = run([PY, SCRIPTS / 'design_directions.py', '--out', out,
                        '--approve', 'b', '--note', '测试选择'], expect=1)
        assert not (out.parent / 'direction-approved.md').exists()
        card_path = out / 'b' / 'direction.json'
        card = json.loads(card_path.read_text(encoding='utf-8'))
        card['status'] = 'authored-reviewed'  # synthetic authored fixture, not real aesthetic approval
        card_path.write_text(json.dumps(card), encoding='utf-8')
        run([PY, SCRIPTS / 'design_directions.py', '--out', out,
            '--approve', 'b', '--note', '测试选择'], expect=1)
        assert not (out.parent / 'direction-approved.md').exists()
        run([PY, SCRIPTS / 'design_directions.py', '--out', out,
            '--approve', 'b', '--note', '测试选择', '--image-choice', 'generate'], expect=1)
        assert not (out.parent / 'direction-approved.md').exists()
        run([PY, SCRIPTS / 'design_directions.py', '--out', out,
             '--approve', 'b', '--note', '测试选择', '--image-choice', 'generate',
             '--image-pages', 'all', '--image-note', '深蓝科技；测试工具'])
        approved = (out.parent / 'direction-approved.md').read_text(encoding='utf-8')
        assert '设计入口图片选择：**生成**' in approved
        assert '整套 PPT（含封面、过渡页、内容页插图）' in approved
        assert '页码范围：all' in approved and '深蓝科技；测试工具' in approved
        run([PY, SCRIPTS / 'project_decisions.py', 'outline', '--deck', Path(td),
             '--visuals', 'no', '--visuals-authority', 'user-choice',
             '--visuals-evidence', '测试改为不插图', '--note', '测试重新确认大纲'])
        run([PY, SCRIPTS / 'design_directions.py', '--out', out,
             '--approve', 'b', '--note', '测试选择', '--image-choice', 'no-generate'])
        approved = (out.parent / 'direction-approved.md').read_text(encoding='utf-8')
        assert '设计入口图片选择：**不生成**' in approved


def test_font_fallback():
    from pptx import Presentation
    with tempfile.TemporaryDirectory() as td:
        pages = style_pages(td)
        out = Path(td) / 'fallback'
        run([PY, SCRIPTS / 'font_fallback.py', pages, '--out', out])
        css = (out / 'style.css').read_text(encoding='utf-8')
        assert "local('PingFang SC')" in css and (out / 'font-map.json').exists()
        run([PY, SCRIPTS / 'build_deck.py', '--on-unsupported', 'degrade', '--src', out, '--out',
             Path(td) / 'd.pptx', '--font-map', out / 'font-map.json', '--no-cache'])
        prs = Presentation(str(Path(td) / 'd.pptx'))
        fonts = set()
        for s in prs.slides:
            for sh in s.shapes:
                if getattr(sh, 'has_text_frame', False):
                    for p in sh.text_frame.paragraphs:
                        for r in p.runs:
                            if r.font.name:
                                fonts.add(r.font.name)
        assert 'PingFang SC' in fonts and 'Arial' in fonts, fonts


def test_powerpoint_fallback():
    if Path('/Applications/Keynote.app').exists() or Path('/Applications/Microsoft PowerPoint.app').exists():
        return
    r = run([PY, SCRIPTS / 'powerpoint_render.py', '/tmp/nope.pptx',
             '--out', '/tmp/pptrender-test'], expect=2)
    assert '导出 PDF' in (r.stdout + r.stderr), r.stdout


def test_xlsx():
    from openpyxl import Workbook
    with tempfile.TemporaryDirectory() as td:
        x = Path(td) / 'data.xlsx'
        wb = Workbook()
        ws = wb.active
        ws.append(['年份', '营收', '利润'])
        ws.append([2022, 120, 18])
        ws.append([2023, 156, 25])
        wb.save(x)
        out = Path(td) / 'out'
        run([PY, SCRIPTS / 'xlsx_ingest.py', x, '--out', out])
        data = json.loads((out / 'tables.json').read_text(encoding='utf-8'))
        assert data[0]['chart_candidate']['type'] == 'line', data


def test_visual_metrics():
    with tempfile.TemporaryDirectory() as td:
        pages = style_pages(td)
        js = Path(td) / 'visual.json'
        run([PY, SCRIPTS / 'visual_qa.py', str(pages / '*.html'),
             '--out', Path(td) / 'v', '--json', js, '--fail-on', 'none'])
        data = json.loads(js.read_text(encoding='utf-8'))
        assert data[0]['metrics']['max_font'] > 0, data[0]
        run([PY, SCRIPTS / 'layout_consistency.py', js,
             '--out', Path(td) / 'layout.md'])


def test_wps_render():
    import os
    wps = Path('/Applications/wpsoffice.app/Contents/MacOS/wpscli')
    if not wps.exists() or os.environ.get('MEIYAO_WPS_TEST') != '1':
        return  # WPS CLI may block on login/VIP; opt-in via MEIYAO_WPS_TEST=1
    with tempfile.TemporaryDirectory() as td:
        pages = style_pages(td)
        deck = Path(td) / 'd.pptx'
        run([PY, SCRIPTS / 'build_deck.py', '--on-unsupported', 'degrade', '--src', pages, '--out', deck, '--no-cache'])
        out = Path(td) / 'wps'
        run([PY, SCRIPTS / 'wps_render.py', deck, '--out', out, '--timeout', '60'])
        assert len(list((out / 'pages').glob('*.png'))) == 3


def test_story_depth():
    with tempfile.TemporaryDirectory() as td:
        plan = {'pages': [{'no': 1, 'layout': 'cover', 'title': 'A'},
                          {'no': 2, 'layout': 'closing', 'title': '下一步'}]}
        for i in range(3, 12):
            plan['pages'].append({'no': i, 'layout': 'bullets', 'title': '页%d' % i,
                                  'items': [{'text': '内容'}], 'notes': {'trace': ['b1']}})
        p = Path(td) / 'plan.json'
        p.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        r = run([PY, SCRIPTS / 'check_story.py', p, '--out', Path(td) / 's.md'])
        assert '摘要' in r.stdout, r.stdout


def test_asset_quality():
    from PIL import Image
    with tempfile.TemporaryDirectory() as td:
        img = Path(td) / 'a.png'
        Image.new('RGB', (200, 100), '#1E62FF').save(img)
        (Path(td) / 'a.png.license.txt').write_text('team asset', encoding='utf-8')
        run([PY, SCRIPTS / 'asset_quality.py', td, '--out', Path(td) / 'out',
             '--min-short', '100', '--blur-min', '0'])
        md = (Path(td) / 'out' / 'asset-quality.md').read_text(encoding='utf-8')
        assert 'team asset' in md, md


def test_clean_sensitive():
    with tempfile.TemporaryDirectory() as td:
        deck = Path(td) / 'deck'
        (deck / 'slides' / '_cache').mkdir(parents=True)
        (deck / 'brief.md').write_text('电话 13812345678', encoding='utf-8')
        r = run([PY, SCRIPTS / 'sensitive.py', deck, '--out', Path(td) / 's.md', '--strict'], expect=1)
        assert '手机号' in r.stdout
        run([PY, SCRIPTS / 'clean.py', deck, '--dry-run'])
        assert (deck / 'slides' / '_cache').exists()


def test_prepare_asset():
    from PIL import Image
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / 'a.jpg'
        Image.new('RGB', (800, 400), '#1E62FF').save(src)
        out = Path(td) / 'out.png'
        run([PY, SCRIPTS / 'prepare_asset.py', src, '--out', out,
             '--aspect', '16:9', '--width', '1600'])
        im = Image.open(out)
        assert im.width == 1600 and abs(im.height - 900) <= 2, im.size


def test_batch_variants():
    with tempfile.TemporaryDirectory() as td:
        plan = {'pages': [{'no': i, 'layout': 'bullets', 'title': 'p%d' % i}
                          for i in range(1, 6)]}
        p = Path(td) / 'plan.json'
        p.write_text(json.dumps(plan), encoding='utf-8')
        run([PY, SCRIPTS / 'batch_variants.py', p, '--out', Path(td) / 'v', '--pages', '3'])
        v = json.loads((Path(td) / 'v' / 'plan-3.json').read_text(encoding='utf-8'))
        assert len(v['pages']) == 3, v


def test_preview_4x3():
    from PIL import Image
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / 'slides'
        src.mkdir()
        (src / '01.html').write_text('''<!doctype html><html><head><title>x</title>
<style>.stage{position:relative;width:1440px;height:1080px;background:#fff}
h1{position:absolute;left:96px;top:100px;font-size:48px}</style></head>
<body><div class="stage"><h1>4:3</h1></div></body></html>''', encoding='utf-8')
        deck = Path(td) / 'd.pptx'
        run([PY, SCRIPTS / 'build_deck.py', '--on-unsupported', 'degrade', '--src', src, '--out', deck,
             '--size', '1440x1080', '--no-cache'])
        run([PY, SCRIPTS / 'preview_deck.py', deck, '--out', Path(td) / 'preview'])
        im = Image.open(Path(td) / 'preview' / 'p01.png')
        assert im.size[0] == 3200 and abs(im.size[1] - 2400) <= 4, im.size


def test_compose_four_layers():
    from PIL import Image
    with tempfile.TemporaryDirectory() as td:
        media = Path(td) / 'media'
        media.mkdir()
        Image.new('RGB', (1200, 800), '#1E62FF').save(media / 'a.png')
        Image.new('RGB', (1200, 800), '#E81D2C').save(media / 'b.png')
        plan = {'source': {'file': 'ref.docx', 'title': '四层测试'}, 'pages': [
            {'no': 1, 'layout': 'cover', 'title': '四层构图', 'stats': [['8', '页']]},
            {'no': 2, 'layout': 'bullets', 'title': '能力矩阵',
             'lead': '四个模块组成一套完整能力。',
             'items': [{'text': '感知'}, {'text': '分析'}, {'text': '处置'}, {'text': '复盘'}]},
            {'no': 3, 'layout': 'image-text', 'title': '巡检流程',
             'lead': '从发现到闭环的四步流程。',
             'items': [{'text': '发现'}, {'text': '派单'}, {'text': '处置'}, {'text': '验收'}],
             'images': [{'path': 'a.png'}, {'path': 'b.png'}]},
            {'no': 4, 'layout': 'image-full', 'title': '平台架构',
             'lead': '分层平台承载全部业务。',
             'images': [{'path': 'a.png'}]},
            {'no': 5, 'layout': 'table', 'title': '指标统计',
             'table': {'caption': '月度指标', 'header': ['月', '数量'],
                       'rows': [['1月', '12'], ['2月', '18']]},
             'chart_candidate': True},
            {'no': 6, 'layout': 'compare', 'title': '两期影像对比',
             'lead': '前后差异一目了然。',
             'items': [{'text': '范围扩大'}, {'text': '精度提升'}, {'text': '周期缩短'}],
             'images': [{'path': 'a.png'}, {'path': 'b.png'}]},
            {'no': 7, 'layout': 'bullets', 'title': '交付清单',
             'items': [{'text': '底稿'}, {'text': '样式'}, {'text': 'PPTX'}]},
            {'no': 8, 'layout': 'closing', 'title': '下一步',
             'items': [{'text': '确认范围'}, {'text': '锁定风格'}, {'text': '批量出页'}]},
        ]}
        src = Path(td) / 'plan.json'
        src.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        c1 = Path(td) / 'c-light'
        c2 = Path(td) / 'c-dark'
        run([PY, SCRIPTS / 'compose.py', src, '--out', c1, '--skin', 'l4'])
        run([PY, SCRIPTS / 'compose.py', src, '--out', c2, '--skin', 'd3'])
        p1 = json.loads((c1 / 'plan.composed.json').read_text(encoding='utf-8'))
        p2 = json.loads((c2 / 'plan.composed.json').read_text(encoding='utf-8'))
        pats = [(pg.get('family'), pg.get('pattern'), pg.get('variant')) for pg in p1['pages']]
        assert len(pats) == 8 and all(x[1] for x in pats), pats
        assert len({x[1] for x in pats}) >= 5, pats
        assert pats == [(pg.get('family'), pg.get('pattern'), pg.get('variant'))
                        for pg in p2['pages']], '皮肤不应改变版式'
        assert (c1 / 'composition.md').exists()

        run([PY, SCRIPTS / 'visual_kit.py', c1 / 'plan.composed.json',
             '--out', c1, '--kit', 'tech-clean'])
        kit = json.loads((c1 / 'visual-kit.json').read_text(encoding='utf-8'))
        assert kit['kit'] == 'tech-clean'
        kitted = json.loads((c1 / 'plan.kitted.json').read_text(encoding='utf-8'))
        assert len(kitted['pages']) == len(p1['pages']), kit
        approved = {e['id'] for e in json.loads((SCRIPTS.parent / 'assets/elements/index.json').read_text(encoding='utf-8'))['elements'] if e.get('status') == 'approved'}
        assert all(pg['hero_element']['id'] in approved for pg in kitted['pages'] if pg.get('hero_element')), kit

        slides = Path(td) / 'slides'
        run([PY, SCRIPTS / 'render_plan.py', c1 / 'plan.kitted.json',
             '--out', slides, '--media', media, '--style', 'l4'])
        report = (slides / 'render_report.md').read_text(encoding='utf-8')
        assert '组合版式' in report and '版式降级' not in report, report
        assert (slides / '02.html').read_text(encoding='utf-8').count('data-layout') == 1


def test_organize_library():
    from PIL import Image
    with tempfile.TemporaryDirectory() as td:
        user = Path(td) / 'userlib'
        (user / '02_版式参考/绿色').mkdir(parents=True)
        (user / '_index').mkdir()
        p1 = user / '02_版式参考/绿色/测试-deck-6页.png'
        p2 = user / '02_版式参考/绿色/测试-3d主视觉.png'
        Image.new('RGB', (1200, 800), '#1E7A45').save(p1)
        Image.new('RGB', (800, 1200), '#123A2A').save(p2)
        (p1.with_suffix('.md')).write_text(
            '页型：绿色能源 6 页\n关系：frame,data\n图案：cover-hero,data-kpi\n'
            '皮肤：l5\n页数：6\n元素：illustration-3d/wind-turbine\n'
            '借：风场大图\n避免：每页放风机\n', encoding='utf-8')
        idx = [{'file': str(p1), 'w': 1200, 'h': 800, 'aspect': 1.5,
                'tone': '浅底', 'category': '版式参考', 'tags': ['绿色', '版式'],
                'colors': [{'hex': '#1E7A45', 'share': 0.4}]},
               {'file': str(p2), 'w': 800, 'h': 1200, 'aspect': 0.67,
                'tone': '深底', 'category': '3D主视觉', 'tags': ['3d', '风电'],
                'colors': [{'hex': '#123A2A', 'share': 0.6}]}]
        (user / '_index/index.json').write_text(
            json.dumps(idx, ensure_ascii=False), encoding='utf-8')

        out = Path(td) / 'catalog'
        run([PY, SCRIPTS / 'organize_library.py', '--out', out,
             '--user-library', user])
        for name in ('four-layer.md', '01-content-relations.md',
                     '02-layout-skeletons.md', '03-visual-elements.md',
                     '04-style-skins.md', 'pattern-exemplars.json', 'catalog.json'):
            assert (out / name).exists(), name
        cat = json.loads((out / 'catalog.json').read_text(encoding='utf-8'))
        assert cat['counts']['references'] == 2, cat['counts']
        first = [r for r in cat['references'] if r['name'].startswith('测试-deck')][0]
        assert first['patterns'][:2] == ['cover-hero', 'data-kpi'], first
        assert first['skin'] == 'l5' and first['pages'] == 6, first
        assert first['element']['kind'] == 'illustration-3d', first
        ex = json.loads((out / 'pattern-exemplars.json').read_text(encoding='utf-8'))
        assert ex['cover-hero'] and ex['data-kpi'], ex


def main():
    check('compose: 四层构图 + 皮肤不参与', test_compose_four_layers)
    check('organize: 四层素材编目', test_organize_library)
    check('verify_text: 丢字校验', test_verify_text)
    check('verify_text: 表格单元格顺序', test_verify_text_table_order)
    check('design_directions: 三方向 + 确认', test_design_directions)
    check('reference: 索引 + 逐页映射', test_reference_library)
    check('elements: 视觉元素试点索引', test_elements_pilot)
    check('render_plan: --style 应用 preset', test_render_plan_style)
    check('build_deck: 原生表格/竖排不重复', test_build_deck_native_table_no_duplicate)
    check('platform: Chrome/字体/URL 跨平台', test_platform_compat)
    check('pdf_ingest: 跨平台后端', test_pdf_ingest_cross_platform)
    check('style: L5/L6', test_green_blue_styles)
    check('font_paths: 跨用户名可移植', test_font_paths_portable)
    check('doctor: 环境自检', test_doctor)
    check('gate: 阶段门禁', test_gate)
    check('gate: 方向门', test_gate_direction)
    check('gate: 代表页验证与用户确认', test_gate_representative)
    check('font_fallback: 本地字体 + font-map', test_font_fallback)
    check('powerpoint_render: 无应用时降级', test_powerpoint_fallback)
    check('wps_render: WPS 兼容性渲染', test_wps_render)
    check('xlsx_ingest: 表格 + 图表候选', test_xlsx)
    check('visual_qa: metrics + 跨页一致性', test_visual_metrics)
    check('check_story: 摘要/附录规则', test_story_depth)
    check('asset_quality: 授权/清晰度', test_asset_quality)
    check('clean/sensitive', test_clean_sensitive)
    check('prepare_asset: 裁切/调色', test_prepare_asset)
    check('batch_variants: 页数变体', test_batch_variants)
    check('preview_deck: 4:3', test_preview_4x3)
    print('\n%d passed, %d failed' % (passed, failed))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
