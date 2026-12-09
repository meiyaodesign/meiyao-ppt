#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for the P1 layout mapper (render_plan.py).

    python3 tests/test_render_plan.py

Rules that must not regress:
  * a layout that cannot hold its content degrades instead of overlapping
    (image-* without images → bullets, cards with 7 items → bullets,
     steps with 2 items → cards → bullets)
  * same-page duplicate bullets and lead repeats are merged, never rendered twice
  * generated pages pass lint_pages with zero errors
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
FIX = ROOT / 'tests' / 'fixtures'
PY = sys.executable

sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(FIX))
import build_docx  # noqa: E402
import render_plan  # noqa: E402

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


def run(args):
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError('%s\n%s' % (' '.join(map(str, args)), (r.stderr or r.stdout)[-800:]))
    return r


def pipeline(td, charts='off'):
    docx = build_docx.build(Path(td) / 'fx.docx')
    run([PY, SCRIPTS / 'doc_ingest.py', docx, '--out', Path(td) / 'ingest'])
    run([PY, SCRIPTS / 'plan_deck.py', Path(td) / 'ingest' / 'content.json',
         '--out', Path(td) / 'plan'])
    run([PY, SCRIPTS / 'render_plan.py', Path(td) / 'plan' / 'plan.json',
         '--out', Path(td) / 'slides', '--brand', '测试品牌', '--charts', charts])
    return Path(td) / 'slides', Path(td) / 'plan' / 'plan.json'


def test_render_fixture():
    with tempfile.TemporaryDirectory() as td:
        slides, plan_path = pipeline(td)
        plan = json.loads(plan_path.read_text(encoding='utf-8'))
        files = sorted(slides.glob('*.html'))
        assert len(files) == len(plan['pages']), (len(files), len(plan['pages']))
        assert (slides / 'style.css').exists()
        for f in files:
            h = f.read_text(encoding='utf-8')
            assert '<div class="stage"' in h, f.name
            assert '<meta name="notes"' in h, f.name
        h1 = files[0].read_text(encoding='utf-8')
        assert 'data-layout="cover"' in h1 and 'p-title' in h1
        by_layout = {}
        for f in files:
            h = f.read_text(encoding='utf-8')
            by_layout[f.name] = h
        assert any('data-layout="table"' in h for h in by_layout.values())
        assert any('tblhead' in h for h in by_layout.values())
        assert any('stepnum' in h for h in by_layout.values())
        assert any('bigclose' in h for h in by_layout.values())


def test_notes_and_dedup():
    with tempfile.TemporaryDirectory() as td:
        slides, plan_path = pipeline(td)
        plan = json.loads(plan_path.read_text(encoding='utf-8'))
        # 内容页的备注要能追到原文块
        p2 = next(p for p in plan['pages'] if p['layout'] == 'bullets')
        h = (slides / ('%02d.html' % p2['no'])).read_text(encoding='utf-8')
        assert '原文：b' in h, h[:400]
        # 第 6 页原文全是重复段落：渲染后不能出现「导语 + 同样内容」
        p6 = plan['pages'][5]
        h6 = (slides / '06.html').read_text(encoding='utf-8')
        lead = (p6.get('lead') or '').strip()
        if lead:
            assert lead not in h6 or h6.count(render_plan.norm(lead)) <= 1


def test_downgrade_chain():
    base = {'source': {'file': 'x.docx'}, 'summary': {'pages': 1, 'sections': 1},
            'pages': []}
    mk = lambda **kw: dict({'no': 1, 'title': '测试页', 'layout': 'bullets', 'kicker': '',
                            'lead': '', 'items': [], 'table': None, 'images': [],
                            'notes': {'script': '', 'trace': [], 'dropped': [],
                                      'dropped_blocks': []}}, **kw)
    numeric = {'header': True, 'ncols': 2, 'caption': '',
               'rows': [['项', '值'], ['A', '10'], ['B', '20'], ['C', '30']]}
    cases = [
        (mk(layout='image-text', items=[{'text': '一条要点'}] * 3), 'bullets'),
        (mk(layout='cards', items=[{'text': '第%d条' % i} for i in range(7)]), 'bullets'),
        (mk(layout='steps', items=[{'text': '第一步'}, {'text': '第二步'}]), 'bullets'),
        (mk(layout='closing', items=[{'text': '先试点'}, {'text': '再推广'}]), 'bullets'),
        (mk(layout='chart', table={'header': True, 'ncols': 2, 'caption': '',
                                   'rows': [['项', '值'], ['A', '一'], ['B', '二']]}), 'table'),
        (mk(layout='table', table=numeric, chart_candidate=True), 'chart'),
        # 被拆页的长表续页不能再升级成图表，否则同一张表被画成两张图
        (mk(layout='table', chart_candidate=True,
            table=dict(numeric, caption='表 1（续）')), 'table'),
    ]
    with tempfile.TemporaryDirectory() as td:
        for page, want in cases:
            plan = dict(base, pages=[page])
            r = render_plan.Renderer(plan, brand='测试', charts='auto')
            r.slides_dir = Path(td)
            r.out = Path(td)
            doc = r.render_page(page)
            got = r.rows[-1]['layout']
            assert got == want, (page['layout'], got, want)
            assert 'data-layout="%s"' % want in doc
            if page['layout'] != want:
                # 降级要有原因；升级（table -> chart）记在 upgrades 里
                assert r.rows[-1]['reasons'] or r.upgrades, page['layout']


def test_render_report():
    with tempfile.TemporaryDirectory() as td:
        slides, _ = pipeline(td)
        report = (slides / 'render_report.md').read_text(encoding='utf-8')
        assert '| # | 最终版式 | 计划版式 | 标题 |' in report
        assert '渲染只做映射' in report


def test_lint_clean():
    with tempfile.TemporaryDirectory() as td:
        slides, _ = pipeline(td)
        r = run([PY, SCRIPTS / 'lint_pages.py', str(slides / '*.html'),
                 '--out', Path(td) / 'lint'])
        tail = r.stdout.strip().splitlines()[-1]
        assert '0 error' in tail, tail



def test_chart_upgrade():
    with tempfile.TemporaryDirectory() as td:
        slides, plan_path = pipeline(td, charts='auto')
        plan = json.loads(plan_path.read_text(encoding='utf-8'))
        chart_pages = [p for p in plan['pages'] if p.get('chart_candidate')]
        assert chart_pages, 'fixture 应该有一张数值表'
        page = chart_pages[0]
        h = (slides / ('%02d.html' % page['no'])).read_text(encoding='utf-8')
        assert 'data-layout="chart"' in h, h[:300]
        assert 'data-native="chart"' in h
        spec = json.loads(h.split('id="__native">')[1].split('</script>')[0])
        chart = spec['objects'][0]
        assert chart['kind'] == 'chart' and chart['type'] == 'bar'
        assert len(chart['categories']) == 3 and len(chart['series']) == 2
        assert chart['series'][0]['values'] == [1240.0, 412.0, 96.0], chart['series'][0]
        report = (slides / 'render_report.md').read_text(encoding='utf-8')
        assert '原生对象' in report and '↑' in report
        r = run([PY, SCRIPTS / 'lint_pages.py', str(slides / ('%02d.html' % page['no'])),
                 '--out', Path(td) / 'lint'])
        assert '0 error' in r.stdout.strip().splitlines()[-1]


def test_native_shapes():
    """build_deck 要把 __native 落成真表格 / 真图表，而不是文本框。"""
    from pptx import Presentation
    with tempfile.TemporaryDirectory() as td:
        auto, plan_path = pipeline(td, charts='auto')
        off = Path(td) / 'slides_off'
        run([PY, SCRIPTS / 'render_plan.py', plan_path, '--out', off,
             '--brand', '测试品牌', '--charts', 'off'])
        plan = json.loads(plan_path.read_text(encoding='utf-8'))
        tpage = next(p for p in plan['pages'] if p['layout'] == 'table')
        cpage = next(p for p in plan['pages'] if 'data-layout="chart"' in
                     (auto / ('%02d.html' % p['no'])).read_text(encoding='utf-8'))

        native = Path(td) / 'native'
        native.mkdir()
        shutil.copyfile(str(auto / 'style.css'), str(native / 'style.css'))
        shutil.copyfile(str(auto / ('%02d.html' % cpage['no'])), str(native / '01.html'))
        shutil.copyfile(str(off / ('%02d.html' % tpage['no'])), str(native / '02.html'))
        run([PY, SCRIPTS / 'build_deck.py', '--on-unsupported', 'degrade', '--src', native, '--out',
             Path(td) / 'native.pptx', '--no-cache'])

        prs = Presentation(str(Path(td) / 'native.pptx'))
        s1, s2 = prs.slides[0], prs.slides[1]
        charts = [sh for sh in s1.shapes if sh.has_chart]
        tables = [sh for sh in s2.shapes if sh.has_table]
        assert len(charts) == 1, [sh.shape_type for sh in s1.shapes]
        assert len(tables) == 1, [sh.shape_type for sh in s2.shapes]
        t = tables[0].table
        assert (len(t.rows), len(t.columns)) == (4, 3)
        assert t.cell(1, 0).text == '接入设备' and t.cell(1, 1).text == '1,240'
        # 单元格文字只存在于表格里，不能再被拆成独立文本框
        stray = [sh.text_frame.text for sh in s2.shapes
                 if sh.has_text_frame and '接入设备' in sh.text_frame.text]
        assert not stray, stray
        ch = charts[0].chart
        assert len(list(ch.plots[0].categories)) == 3
        assert len(ch.series) == 2



def _trend_plan(td):
    def page(no, layout, title, **kw):
        d = {'no': no, 'layout': layout, 'title': title, 'kicker': '', 'lead': '',
             'items': [], 'table': None, 'images': [],
             'notes': {'script': '', 'trace': [], 'dropped': [], 'dropped_blocks': []}}
        d.update(kw)
        return d
    year = {'header': True, 'ncols': 3, 'caption': '表 1 近四年经营指标',
            'rows': [['年份', '营收', '利润'], ['2022', '120', '18'], ['2023', '156', '25'],
                     ['2024', '198', '34'], ['2025', '246', '48']]}
    cats = {'header': True, 'ncols': 3, 'caption': '表 2 三类业务规模',
            'rows': [['业务', '在线设备', '覆盖园区'], ['巡检', '1240', '86'],
                     ['安防', '860', '54'], ['环境', '420', '31']]}
    plan = {'schema': 'deck-plan/1',
            'source': {'file': '经营分析.docx', 'title': '经营趋势与结构', 'author': '经营分析部'},
            'stats': {'chars': 600}, 'params': {}, 'warnings': [],
            'summary': {'pages': 3, 'chapters': 1, 'sections': 2},
            'pages': [page(1, 'cover', '经营趋势与结构', lead='2022–2025 复盘'),
                      page(2, 'table', '营收与利润', table=year, chart_candidate=True),
                      page(3, 'table', '业务规模', table=cats, chart_candidate=True)]}
    path = Path(td) / 'trend-plan.json'
    path.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
    return path


def test_chart_type_selection():
    with tempfile.TemporaryDirectory() as td:
        plan_path = _trend_plan(td)
        auto = Path(td) / 'auto'
        run([PY, SCRIPTS / 'render_plan.py', plan_path, '--out', auto, '--brand', '测试'])
        h2 = (auto / '02.html').read_text(encoding='utf-8')
        h3 = (auto / '03.html').read_text(encoding='utf-8')
        assert '"type": "line"' in h2, h2[:400]
        assert 'data-layout="chart"' in h2 and '<svg' in h2
        assert '"type": "bar"' in h3, h3[:400]
        spec = json.loads(h2.split('id="__native">')[1].split('</script>')[0])
        assert spec['objects'][0]['axis_max'] == 300, spec['objects'][0].get('axis_max')

        stack = Path(td) / 'stack'
        run([PY, SCRIPTS / 'render_plan.py', plan_path, '--out', stack, '--brand', '测试',
             '--chart-type', 'stacked'])
        assert '"type": "stacked"' in (stack / '03.html').read_text(encoding='utf-8')
        r = run([PY, SCRIPTS / 'lint_pages.py', str(auto / '02.html'),
                 '--out', Path(td) / 'lint'])
        assert '0 error' in r.stdout.strip().splitlines()[-1]


def test_native_line_and_stacked():
    from pptx import Presentation
    with tempfile.TemporaryDirectory() as td:
        plan_path = _trend_plan(td)
        auto = Path(td) / 'auto'
        stack = Path(td) / 'stack'
        run([PY, SCRIPTS / 'render_plan.py', plan_path, '--out', auto, '--brand', '测试'])
        run([PY, SCRIPTS / 'render_plan.py', plan_path, '--out', stack, '--brand', '测试',
             '--chart-type', 'stacked'])

        combo = Path(td) / 'combo'
        combo.mkdir()
        shutil.copyfile(str(auto / 'style.css'), str(combo / 'style.css'))
        shutil.copyfile(str(auto / '02.html'), str(combo / '01.html'))   # line
        shutil.copyfile(str(stack / '03.html'), str(combo / '02.html'))  # stacked
        run([PY, SCRIPTS / 'build_deck.py', '--on-unsupported', 'degrade', '--src', combo, '--out',
             Path(td) / 'combo.pptx', '--no-cache'])

        prs = Presentation(str(Path(td) / 'combo.pptx'))
        line = next(sh.chart for sh in prs.slides[0].shapes if sh.has_chart)
        stacked = next(sh.chart for sh in prs.slides[1].shapes if sh.has_chart)
        assert 'LINE' in str(line.chart_type), line.chart_type
        assert 'STACKED' in str(stacked.chart_type), stacked.chart_type
        assert len(list(line.plots[0].categories)) == 4
        assert len(line.series) == 2
        assert float(line.value_axis.maximum_scale) == 300.0
        assert len(list(stacked.plots[0].categories)) == 3


def test_render_only():
    """代表页 / 构图 Demo：--only 只渲选中页，--renumber 重编号为 1..n。"""
    with tempfile.TemporaryDirectory() as td:
        _, plan_path = pipeline(td)
        plan = json.loads(plan_path.read_text(encoding='utf-8'))
        pgs = plan['pages']
        nos = [pgs[0]['no'], pgs[1]['no'], pgs[-1]['no']]
        out = Path(td) / 'only'
        run([PY, SCRIPTS / 'render_plan.py', plan_path, '--out', out,
             '--brand', '测试品牌', '--only', ','.join(map(str, nos)),
             '--renumber', '--charts', 'off'])
        files = sorted(out.glob('*.html'))
        assert [f.name for f in files] == ['01.html', '02.html', '03.html'], \
            [f.name for f in files]
        first = files[0].read_text(encoding='utf-8')
        assert 'data-layout="cover"' in first
        assert '/ 3</i>' in first, first[:300]



def test_table_2up():
    """12 行表在 compact 下应并成一页双表，而不是拆两页。"""
    with tempfile.TemporaryDirectory() as td:
        docx = build_docx.build_bigtable(Path(td) / 'big.docx', rows=12)
        run([PY, SCRIPTS / 'doc_ingest.py', docx, '--out', Path(td) / 'ingest'])
        run([PY, SCRIPTS / 'plan_deck.py', Path(td) / 'ingest' / 'content.json',
             '--out', Path(td) / 'plan', '--compact'])
        run([PY, SCRIPTS / 'render_plan.py', Path(td) / 'plan' / 'plan.json',
             '--out', Path(td) / 'slides', '--brand', '测试品牌'])
        hits = [f for f in sorted((Path(td) / 'slides').glob('*.html'))
                if 'data-layout="table-2up"' in f.read_text(encoding='utf-8')]
        assert len(hits) == 1, [f.name for f in hits]
        h = hits[0].read_text(encoding='utf-8')
        spec = json.loads(h.split('id="__native">')[1].split('</script>')[0])
        tables = [o for o in spec['objects'] if o['kind'] == 'table']
        assert len(tables) == 2, len(tables)
        assert tables[0]['rect'][0] < tables[1]['rect'][0]
        r = run([PY, SCRIPTS / 'lint_pages.py', str(hits[0]), '--out', Path(td) / 'lint'])
        assert '0 error' in r.stdout.strip().splitlines()[-1]


def test_pie_chart():
    from pptx import Presentation
    with tempfile.TemporaryDirectory() as td:
        plan_path = _trend_plan(td)
        out = Path(td) / 'pie'
        run([PY, SCRIPTS / 'render_plan.py', plan_path, '--out', out,
             '--brand', '测试', '--chart-type', 'pie'])
        h = (out / '03.html').read_text(encoding='utf-8')
        assert 'data-layout="chart"' in h and 'conic-gradient' in h, h[:400]
        spec = json.loads(h.split('id="__native">')[1].split('</script>')[0])
        assert spec['objects'][0]['type'] == 'pie'
        run([PY, SCRIPTS / 'build_deck.py', '--on-unsupported', 'degrade', '--src', out, '--out',
             Path(td) / 'pie.pptx', '--no-cache'])
        prs = Presentation(str(Path(td) / 'pie.pptx'))
        charts = [sh.chart for sh in prs.slides[2].shapes if sh.has_chart]
        assert charts and 'PIE' in str(charts[0].chart_type), charts


def test_template_profile_rendering():
    """新 profile 的透明度、渐变、图片填充、路径和锁版文字都要真正进入 HTML。"""
    from PIL import Image
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        assets = root / 'template' / 'assets' / 'media'
        assets.mkdir(parents=True)
        out = root / 'slides'
        out.mkdir()
        Image.new('RGB', (8, 8), '#336699').save(assets / 'fill.png')
        Image.new('RGB', (8, 8), '#112233').save(assets / 'bg.png')
        slide = dict(
            no=1, page_kind='cover', layout='Cover', has_table=False, has_chart=False,
            background=dict(kind='gradient', gradient=dict(
                kind='linear', angle=90, stops=[[0, '#102030'], [100, '#405060']])),
            text_slots=[
                dict(slot_id='deco', role='title', semantic='decorative', text='SIMPLE',
                     font='Template Sans', font_size_pt=60, color='#FFFFFF', rect=[0, 20, 500, 100]),
                dict(slot_id='kick', role='body', semantic='kicker', text='OLD KICKER',
                     font_size_pt=14, rect=[0, 110, 300, 30]),
                dict(slot_id='title', role='title', semantic='title', text='旧标题',
                     font_size_pt=32, rect=[0, 150, 600, 80]),
                dict(slot_id='body', role='body', semantic='body', text='旧正文',
                     font_size_pt=18, rect=[0, 500, 600, 80]),
                dict(slot_id='footer', role='body', semantic='footer', text='www.example.com',
                     font_size_pt=10, color='#FFFFFF', rect=[0, 870, 400, 20]),
            ],
            native_slots=[], decor=[
                dict(kind='shape', geometry='rect', fill='#123456',
                     fill_detail=dict(kind='solid', color='#123456', shade=0.5, alpha=0.4),
                     line=None, rect=[10, 10, 200, 100], rotation=0),
                dict(kind='shape', geometry='rect', fill=None, line=None,
                     gradient=dict(kind='linear', angle=45,
                                   stops=[[0, '#FF0000'], [100, '#0000FF']],
                                   stop_modifiers=[dict(tint=0.5, alpha=0.5), {}]),
                     rect=[220, 10, 200, 100], rotation=0),
                dict(kind='shape', geometry='rect', fill=None, line=None,
                     fill_image='media/fill.png', rect=[430, 10, 200, 100], rotation=0),
                dict(kind='shape', geometry='custGeom', fill='#445566', line=None,
                     path=dict(closed=True, points=[[0, 0], [1, 0], [0.5, 1]]), adj=None,
                     rect=[640, 10, 200, 100], rotation=0),
                dict(kind='shape', geometry='roundRect', fill='#445566', line=None,
                     adj=0.25, rect=[850, 10, 200, 100], rotation=0),
            ])
        profile = dict(source='fixture.pptx', source_sha256='f' * 64,
                       slide_size=dict(emu=[12192000, 6858000],
                                       design_space=dict(width=1600, height=900, px_per_pt=1.75)),
                       slides=[slide])
        page = dict(no=1, layout='cover', title='中文主标题', kicker='新栏目',
                    items=[dict(text='正文内容')])
        page_map = dict(pages=[dict(page_no=1, template_slide=1)])
        renderer = render_plan.Renderer(dict(source=dict(file='fixture.md'), pages=[page]),
                                        template_profile=profile, template_page_map=page_map,
                                        template_assets_dir=root / 'template' / 'assets')
        renderer.out = out
        renderer.slides_dir = out
        self_px = renderer.template_px_per_pt
        assert self_px == 1.75
        doc = renderer.render_page(page)
        assert 'data-bg' in doc and 'linear-gradient(90.0deg' in doc
        assert 'rgba(9,26,43,0.4000)' in doc
        assert 'rgba(255,128,128,0.5000)' in doc
        assert 'url(../template/assets/media/fill.png) center/cover no-repeat' in doc
        assert 'clip-path:polygon(0.00% 0.00%, 100.00% 0.00%, 50.00% 100.00%)' in doc
        assert 'data-template-custom-path="1"' in doc
        assert 'data-template-adj="0.25"' in doc and 'border-radius:25.0px' in doc
        assert '中文主标题' in doc and '新栏目' in doc and '正文内容' in doc
        assert 'SIMPLE' in doc and 'www.example.com' in doc
        assert doc.count('data-template-furniture="1"') == 2
        assert 'Template Sans' in doc and '旧标题' not in doc and '旧正文' not in doc
        assert 'data-bg' in renderer.template_background_html(
            dict(background=dict(kind='picture', path='media/bg.png')))


def test_template_legacy_profile_fallback():
    """没有 semantic 的旧 profile 仍按 Qoder 原有 role 顺序填充。"""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        slide = dict(no=1, layout='Cover', text_slots=[
            dict(slot_id='t1', role='title', text='旧标题', rect=[0, 100, 500, 80]),
            dict(slot_id='t2', role='lead', text='旧导语', rect=[0, 200, 500, 60]),
            dict(slot_id='t3', role='body', text='旧正文', rect=[0, 300, 500, 60]),
            dict(slot_id='t4', role='body', text='保留的空槽', rect=[0, 400, 500, 60]),
        ], decor=[], native_slots=[])
        profile = dict(source='old.pptx', source_sha256='o' * 64, slides=[slide])
        page = dict(no=1, layout='cover', title='新标题', lead='新导语', items=[dict(text='新正文')])
        renderer = render_plan.Renderer(dict(source=dict(file='fixture.md'), pages=[page]),
                                        template_profile=profile,
                                        template_assets_dir=root)
        renderer.out = root
        doc = renderer.render_page(page)
        assert '新标题' in doc and '新导语' in doc and '新正文' in doc
        assert '旧标题' not in doc and '旧导语' not in doc and '旧正文' not in doc
        assert 'data-template-slot="t4"' in doc and '保留的空槽' not in doc


def test_template_native_slots_follow_resolved_layout():
    """表格升级图表后，应消费模板原生图表位，而不是仍按计划原页型找槽位。"""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        slide = dict(no=1, layout='Chart', text_slots=[], decor=[],
                     native_slots=[dict(kind='chart', rect=[100, 200, 800, 400])])
        profile = dict(source='fixture.pptx', source_sha256='f' * 64, slides=[slide])
        page = dict(no=1, layout='table', title='数值表', chart_candidate=True,
                    table=dict(header=True, ncols=2, rows=[['项', '值'], ['甲', '10'], ['乙', '20']]))
        renderer = render_plan.Renderer(dict(source=dict(file='fixture.md'), pages=[page]),
                                        template_profile=profile,
                                        template_page_map=dict(pages=[dict(page_no=1, template_slide=1)]),
                                        template_assets_dir=root, charts='auto')
        renderer.out = root
        doc = renderer.render_page(page)
        assert 'data-layout="chart"' in doc and 'data-native="chart"' in doc
        spec = json.loads(doc.split('id="__native">')[1].split('</script>')[0])
        assert spec['objects'][0]['kind'] == 'chart'
        assert spec['objects'][0]['rect'] == [100, 200, 800, 400]


def main():
    check('render: 页数 / 版式 / notes / 版式标记', test_render_fixture)
    check('render: 备注溯源与同页重复合并', test_notes_and_dedup)
    check('render: 降级链', test_downgrade_chain)
    check('render: 渲染报告', test_render_report)
    check('render: lint 零 error', test_lint_clean)
    check('render: 数值表升级为图表', test_chart_upgrade)
    check('render: 原生表格 / 图表落盘', test_native_shapes)
    check('render: 折线 / 堆叠类型选择', test_chart_type_selection)
    check('render: 折线 / 堆叠原生落盘', test_native_line_and_stacked)
    check('render: 长表并成一页双表', test_table_2up)
    check('render: 代表页 --only / --renumber', test_render_only)
    check('render: 饼图 HTML + 原生 PIE', test_pie_chart)
    check('render: 新模板 profile 装饰/背景/锁版文字', test_template_profile_rendering)
    check('render: 旧模板 profile 语义回退', test_template_legacy_profile_fallback)
    check('render: 模板原生槽位跟随最终版式', test_template_native_slots_follow_resolved_layout)
    print('\n%d passed, %d failed' % (passed, failed))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
