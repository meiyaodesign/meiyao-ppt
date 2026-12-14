#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for meiyao-ppt v2 upgrades:
  1. Sharp MSO_SHAPE.RECTANGLE when border-radius is 0
  2. --verify-text skips [data-native="chart"] preview text
  3. data-arrow="end|both" generates OOXML triangle arrowheads
  4. data-anim="auto|1|2" + --animate executive generates <p:transition> & <p:timing>
  5. --safe-font maps all text runs to Microsoft YaHei
  6. Native table aligns & merges
  7. icon_helper.py search & recolor on cleaned shared icon filenames
"""
import subprocess
import sys
import tempfile
from pathlib import Path
from lxml import etree
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'
P_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'
A_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'

HTML_FIXTURE = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8">
<meta name="notes" content="测试演讲备注内容">
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  html,body{width:1600px;height:900px;overflow:hidden;background:#F4F6FA;font-family:'MiSans',sans-serif}
  .stage{position:relative;width:1600px;height:900px;background:#F4F6FA}
  .sharp-box{position:absolute;left:80px;top:80px;width:300px;height:120px;background:#FFFFFF;border:2px solid #1558B0}
  .title{position:absolute;left:100px;top:110px;color:#0F172A;font-size:28px;font-weight:700}
  .arrow-line{position:absolute;left:400px;top:140px;width:160px;height:2px;background:#1558B0}
  .chart-box{position:absolute;left:80px;top:240px;width:600px;height:300px;background:#FFFFFF}
  .tbl-box{position:absolute;left:740px;top:240px;width:760px;height:300px;background:#FFFFFF}
</style></head><body>
<div class="stage">
  <div class="sharp-box" data-anim="auto"></div>
  <div class="title" data-anim="auto">升级回归测试页</div>
  <div class="arrow-line" data-arrow="end" data-anim="1"></div>
  <div class="chart-box" data-native="chart" data-anim="1">图表预览占位文字不应触发丢字</div>
  <div class="tbl-box" data-native="table" data-anim="2">项目 数值</div>
</div>
<script id="__native" type="application/json">
{
  "objects": [
    {
      "kind": "chart",
      "type": "column",
      "rect": [80, 240, 600, 300],
      "categories": ["A", "B", "C"],
      "series": [{"name": "值", "values": [10, 30, 20]}],
      "colors": ["1D6FE2"],
      "point_colors": ["1D6FE2", "E11D48", "1D6FE2"]
    },
    {
      "kind": "table",
      "rect": [740, 240, 760, 300],
      "header": true,
      "rows": [["项目", "数值"], ["合计", "100"], ["", "200"]],
      "aligns": ["left", "right"],
      "merges": [[1, 0, 2, 0]]
    }
  ]
}
</script></body></html>
"""


def test_build_upgrades():
    with tempfile.TemporaryDirectory(prefix='meiyao-v2-test-') as tmp:
        tmp = Path(tmp)
        slides = tmp / 'slides'
        slides.mkdir()
        (slides / '01-test.html').write_text(HTML_FIXTURE, encoding='utf-8')
        out = tmp / 'out.pptx'

        res = subprocess.run(
            [sys.executable, str(SCRIPTS / 'build_deck.py'),
             '--src', str(slides), '--out', str(out),
             '--verify-text', '--animate', 'executive', '--safe-font'],
            capture_output=True, text=True,
        )
        assert res.returncode == 0, f'build_deck failed:\n{res.stdout}\n{res.stderr}'

        prs = Presentation(str(out))
        slide = prs.slides[0]

        # 1. Sharp rectangle exists (radius=0 -> MSO_SHAPE.RECTANGLE)
        auto_types = [sh.auto_shape_type for sh in slide.shapes if sh.shape_type == 1]
        assert MSO_SHAPE.RECTANGLE in auto_types, f'Expected RECTANGLE in {auto_types}'
        print('PASS  sharp RECTANGLE for radius=0')

        # 2. Arrowhead tailEnd exists on connector
        tail_ends = slide._element.findall(f'.//{{{A_NS}}}tailEnd[@type="triangle"]')
        assert len(tail_ends) >= 1, 'Expected triangle tailEnd arrowhead from data-arrow="end"'
        print('PASS  data-arrow generates native triangle arrowhead')

        # 3. Native transition + timing exist
        assert slide._element.find(f'{{{P_NS}}}transition') is not None, 'Missing <p:transition>'
        assert slide._element.find(f'{{{P_NS}}}timing') is not None, 'Missing <p:timing>'
        print('PASS  --animate executive + data-anim generates transition & timing')

        # 4. --safe-font maps runs to Microsoft YaHei
        fonts = {r.font.name for sh in slide.shapes if sh.has_text_frame for p in sh.text_frame.paragraphs for r in p.runs if r.text.strip()}
        assert fonts == {'Microsoft YaHei'}, f'Expected Microsoft YaHei only, got {fonts}'
        print('PASS  --safe-font maps all runs to Microsoft YaHei')

        # 5. Native table alignment & merge
        tbls = [sh.table for sh in slide.shapes if sh.has_table]
        assert len(tbls) == 1, 'Expected 1 native table'
        t = tbls[0]
        assert t.cell(0, 1).text_frame.paragraphs[0].alignment == PP_ALIGN.RIGHT, 'Expected RIGHT alignment on col 1'
        assert t.cell(1, 0).is_merge_origin, 'Expected merged cell at (1, 0)'
        print('PASS  native table aligns & merges')

        # 6. Native chart exists and --verify-text passed (returncode 0 already confirmed)
        charts = [sh for sh in slide.shapes if sh.has_chart]
        assert len(charts) == 1, 'Expected 1 native chart'
        print('PASS  --verify-text skips [data-native="chart"] preview text')


def test_icon_helper():
    with tempfile.TemporaryDirectory(prefix='meiyao-icon-test-') as tmp:
        out_svg = Path(tmp) / 'alert.svg'
        res = subprocess.run(
            [sys.executable, str(SCRIPTS / 'icon_helper.py'), 'color', 'AlertOutlined', '--color', '#E11D48', '--out', str(out_svg)],
            capture_output=True, text=True,
        )
        assert res.returncode == 0, f'icon_helper failed: {res.stdout} {res.stderr}'
        txt = out_svg.read_text(encoding='utf-8')
        assert '#E11D48' in txt, 'Expected recolored hex in output SVG'
        res2 = subprocess.run(
            [sys.executable, str(SCRIPTS / 'icon_helper.py'), 'search', '变电站', '--limit', '5'],
            capture_output=True, text=True,
        )
        assert res2.returncode == 0 and 'energy/' in res2.stdout, f'energy search failed: {res2.stdout}'
        out_energy = Path(tmp) / 'agrivoltaics.svg'
        res3 = subprocess.run(
            [sys.executable, str(SCRIPTS / 'icon_helper.py'), 'color', 'agrivoltaics',
             '--color', '#C2410C', '--variant', '48-bold', '--out', str(out_energy)],
            capture_output=True, text=True,
        )
        assert res3.returncode == 0 and out_energy.is_file()
        assert '#C2410C' in out_energy.read_text(encoding='utf-8')
        print('PASS  icon_helper search & theme recolor (AntD + 2,063 Energy Icons)')


def test_template_clone_fill():
    tpl = Path.home() / '.meiyao-ppt-assets/templates/decks/企业画册公司介绍PPT.pptx'
    if not tpl.is_file():
        print('SKIP  template_clone_fill (builtin t01 deck not found)')
        return
    with tempfile.TemporaryDirectory(prefix='meiyao-clone-test-') as tmp:
        tmp = Path(tmp)
        slots_json = tmp / 'slots.json'
        res = subprocess.run(
            [sys.executable, str(SCRIPTS / 'template_clone_fill.py'), 'inspect', str(tpl), '--out', str(slots_json)],
            capture_output=True, text=True,
        )
        assert res.returncode == 0, f'inspect failed: {res.stdout} {res.stderr}'
        spec = {
            'slides': [
                {'source_slide': 1, 'texts': {'0': '高保真克隆测试封面'}, 'notes': '封面备注'},
                {'source_slide': 2, 'texts': {'0': '高保真克隆目录'}, 'notes': '目录备注'},
            ]
        }
        spec_file = tmp / 'spec.json'
        spec_file.write_text(__import__('json').dumps(spec, ensure_ascii=False), encoding='utf-8')
        out_pptx = tmp / 'cloned.pptx'
        res2 = subprocess.run(
            [sys.executable, str(SCRIPTS / 'template_clone_fill.py'), 'build', str(tpl),
             '--spec', str(spec_file), '--out', str(out_pptx), '--animate', 'executive', '--safe-font'],
            capture_output=True, text=True,
        )
        assert res2.returncode == 0, f'clone build failed: {res2.stdout} {res2.stderr}'
        prs = Presentation(str(out_pptx))
        assert len(prs.slides) == 2, f'Expected 2 cloned slides, got {len(prs.slides)}'
        all_text = '\n'.join(sh.text_frame.text for sl in prs.slides for sh in sl.shapes if sh.has_text_frame)
        assert '高保真克隆测试封面' in all_text, 'Replaced cover text not found'
        assert prs.slides[0].notes_slide.notes_text_frame.text == '封面备注'
        print('PASS  template_clone_fill lossless OOXML clone & in-place fill')


def test_charts_arch_and_hotfix():
    with tempfile.TemporaryDirectory(prefix='meiyao-v3-test-') as tmp:
        tmp = Path(tmp)
        slides = tmp / 'slides'
        slides.mkdir()
        (slides / '01-charts.html').write_text('''<!DOCTYPE html>
<html><head><meta charset="UTF-8"><style>
* { margin:0; padding:0; box-sizing:border-box; }
html,body,.stage { width:1600px; height:900px; position:relative; background:#FAF7F2; font-family:'MiSans',sans-serif; }
.t { position:absolute; left:72px; top:48px; font-size:32px; font-weight:700; color:#1C1917; }
</style></head><body><div class="stage">
  <div class="t">堆积柱状图与双轴组合图回归测试</div>
  <div style="position:absolute;left:72px;top:150px;width:680px;height:520px;" data-native="chart"></div>
  <div style="position:absolute;left:820px;top:150px;width:680px;height:520px;" data-native="chart"></div>
</div>
<script id="__native" type="application/json">{
  "objects": [
    {
      "kind": "chart", "type": "stacked_column", "rect": [72, 150, 680, 520],
      "categories": ["Q1", "Q2", "Q3", "Q4"],
      "series": [{"name": "华东", "values": [40, 48, 55, 62]}, {"name": "华南", "values": [28, 32, 36, 44]}],
      "colors": ["1D4ED8", "93C5FD"], "bg": "FAF7F2", "ink": "1C1917"
    },
    {
      "kind": "chart", "type": "combo", "rect": [820, 150, 680, 520],
      "categories": ["Q1", "Q2", "Q3", "Q4"],
      "series": [
        {"name": "营收(万)", "values": [120, 150, 185, 230], "as": "bar"},
        {"name": "同比增速", "values": [12, 18, 24, 31], "as": "line"}
      ],
      "unit": "万", "secondary_unit": "%", "colors": ["B8B2A6", "C2410C"], "bg": "FAF7F2", "ink": "1C1917"
    }
  ]
}</script></body></html>''', encoding='utf-8')
        (slides / '02-arch.html').write_text('''<!DOCTYPE html>
<html><head><meta charset="UTF-8"><style>
* { margin:0; padding:0; box-sizing:border-box; }
html,body,.stage { width:1600px; height:900px; position:relative; background:#0E1116; font-family:'MiSans',sans-serif; color:#F8FAFC; }
.dom { position:absolute; left:80px; top:140px; width:400px; height:260px; border:1.5px dashed #38BDF8; border-radius:12px; }
.lbl { position:absolute; left:120px; top:200px; font-size:20px; font-weight:700; }
</style></head><body><div class="stage">
  <svg data-bg="diagram" viewBox="0 0 1600 900" width="1600" height="900" style="position:absolute;left:0;top:0;">
    <path d="M 480 270 C 600 220, 720 220, 840 270" fill="none" stroke="#38BDF8" stroke-width="2"/>
  </svg>
  <div class="dom"></div>
  <div class="lbl">核心接入域</div>
</div>
<script id="__native" type="application/json">{
  "objects": [
    {"kind": "connector", "from": [480, 270], "to": [860, 420], "style": "elbow", "dash": "dash", "arrow": "end", "label": "gRPC / 异步"}
  ]
}</script></body></html>''', encoding='utf-8')
        out_pptx = tmp / 'v3.pptx'
        real_dir = tmp / 'real'
        res = subprocess.run(
            [sys.executable, str(SCRIPTS / 'hotfix_slide.py'),
             '--src', str(slides), '--out', str(out_pptx), '--pages', '2',
             '--real-out', str(real_dir), '--skip-lint'],
            capture_output=True, text=True,
        )
        assert res.returncode == 0, f'hotfix_slide failed: {res.stdout} {res.stderr}'
        prs = Presentation(str(out_pptx))
        # Slide 1: stacked_column + dual-axis combo chart
        charts = [sh.chart for sh in prs.slides[0].shapes if sh.has_chart]
        assert len(charts) == 2, f'Expected 2 charts, got {len(charts)}'
        combo_xml = charts[1]._chartSpace.xml
        assert 'barChart' in combo_xml and 'lineChart' in combo_xml, 'combo chart missing barChart/lineChart'
        assert combo_xml.count('valAx>') >= 2, 'combo chart missing secondary valAx'
        print('PASS  stacked_column & dual-axis combo native charts')
        # Slide 2: dashed border + connector + pill label + <svg data-bg="diagram">
        s2_text = '\n'.join(sh.text_frame.text for sh in prs.slides[1].shapes if sh.has_text_frame)
        assert 'gRPC / 异步' in s2_text, 'connector pill label missing'
        assert any('prstDash val="dash"' in sh._element.xml for sh in prs.slides[1].shapes), 'dashed line/border missing'
        print('PASS  dashed domain, elbow connector pill & <svg data-bg="diagram">')
        # Partial render check: only p2.png rendered, p1.png skipped
        assert (real_dir / 'pages' / 'p2.png').is_file(), 'hotfix_slide did not render p2.png'
        assert not (real_dir / 'pages' / 'p1.png').exists(), 'hotfix_slide should not render untouched p1.png'
        print('PASS  hotfix_slide.py partial render & cache reuse')


def test_interactive_media_and_morph():
    with tempfile.TemporaryDirectory(prefix='meiyao-media-test-') as tmp:
        tmp = Path(tmp)
        slides = tmp / 'slides'
        assets = slides / 'assets'
        assets.mkdir(parents=True)
        # Minimal valid dummy .mp4 and .glb binary fixtures for OOXML packaging verification
        (assets / 'demo.mp4').write_bytes(b'\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom')
        (assets / 'demo.glb').write_bytes(b'glTF\x02\x00\x00\x00\x1c\x00\x00\x00JSON{}')
        (slides / '01-cover.html').write_text('''<!DOCTYPE html>
<html><head><meta charset="UTF-8"><style>
* { margin:0; padding:0; box-sizing:border-box; }
html,body,.stage { width:1600px; height:900px; position:relative; background:#0F172A; font-family:'MiSans',sans-serif; color:#FFFFFF; }
.t { position:absolute; left:80px; top:120px; font-size:44px; font-weight:700; }
.btn { position:absolute; left:80px; top:260px; width:220px; height:48px; background:#C2410C; border-radius:8px; text-align:center; line-height:48px; font-size:18px; font-weight:700; }
</style></head><body><div class="stage">
  <div class="t">动态视频封面与交互跳转测试</div>
  <div class="btn" data-jump="2">查看 3D 模型页 →</div>
</div>
<script id="__native" type="application/json">{
  "objects": [
    {"kind": "video_bg", "src": "assets/demo.mp4", "rect": [0, 0, 1600, 900], "loop": true, "mute": true}
  ]
}</script></body></html>''', encoding='utf-8')
        (slides / '02-3d.html').write_text('''<!DOCTYPE html>
<html><head><meta charset="UTF-8"><style>
* { margin:0; padding:0; box-sizing:border-box; }
html,body,.stage { width:1600px; height:900px; position:relative; background:#FAF7F2; font-family:'MiSans',sans-serif; color:#1C1917; }
.t { position:absolute; left:80px; top:60px; font-size:36px; font-weight:700; }
.back { position:absolute; right:80px; top:60px; width:160px; height:40px; background:#1C1917; color:#FAF7F2; border-radius:6px; text-align:center; line-height:40px; font-size:15px; }
</style></head><body><div class="stage">
  <div class="t">3D 模型嵌入与 Morph 切换测试</div>
  <div class="back" data-jump="1">← 返回封面</div>
</div>
<script id="__native" type="application/json">{
  "objects": [
    {"kind": "model_3d", "src": "assets/demo.glb", "rect": [80, 160, 640, 560], "alt": "测试3D模型"}
  ]
}</script></body></html>''', encoding='utf-8')
        out_pptx = tmp / 'media_morph.pptx'
        res = subprocess.run(
            [sys.executable, str(SCRIPTS / 'build_deck.py'),
             '--src', str(slides), '--out', str(out_pptx), '--verify-text', '--animate', 'morph'],
            capture_output=True, text=True,
        )
        assert res.returncode == 0, f'media_morph build failed: {res.stdout} {res.stderr}'
        import zipfile
        with zipfile.ZipFile(out_pptx, 'r') as zf:
            names = zf.namelist()
            assert any(n.endswith('.mp4') for n in names), f'MP4 not embedded: {names}'
            assert any(n.endswith('.glb') for n in names), f'GLB not embedded: {names}'
            s1_xml = zf.read('ppt/slides/slide1.xml').decode('utf-8')
            s2_xml = zf.read('ppt/slides/slide2.xml').decode('utf-8')
            assert 'hlinksldjump' in s1_xml and 'hlinksldjump' in s2_xml, 'data-jump hyperlink missing'
            assert 'repeatCount="indefinite"' in s1_xml and 'mute="1"' in s1_xml, 'video_bg autoplay/loop/mute missing'
            assert 'am3d:model3d' in s2_xml and 'Fallback' in s2_xml, 'model_3d AlternateContent missing'
            assert 'p159:morph' in s1_xml and 'p159:morph' in s2_xml, 'morph transition missing'
        print('PASS  video_bg, model_3d (.glb + poster fallback), data-jump & --animate morph')


def test_template_reskin_and_chrome_shim():
    import json
    import zipfile
    from PIL import Image
    sys.path.insert(0, str(SCRIPTS))
    import platform_compat
    import gate

    # 1. Bundled sandbox Chrome shim is auto-selected on macOS/Linux
    if not platform_compat.is_windows():
        ch = platform_compat.find_chrome(required=False)
        assert ch.endswith('/bin/chrome-headless'), f'Expected bundled chrome-headless shim, got {ch}'
        print('PASS  platform_compat auto-selects bundled bin/chrome-headless shim')

    # 2. Template reskin (theme_colors + color_map + background_image + --animate morph + gate compatibility)
    tpl = Path.home() / '.meiyao-ppt-assets/templates/decks/植物自然元素通用演示模板.pptx'
    if not tpl.is_file():
        print('SKIP  template_reskin (builtin t11 deck not found)')
        return
    with tempfile.TemporaryDirectory(prefix='meiyao-reskin-test-') as tmp:
        tmp = Path(tmp)
        deck = tmp / 'deck'
        deck.mkdir()
        (deck / 'template-selection.json').write_text(json.dumps({
            'mode': 'template', 'template': {'id': 't11', 'name': '植境 · 自然演示'},
        }, ensure_ascii=False), encoding='utf-8')
        ins_path = tmp / 'slots.json'
        res = subprocess.run(
            [sys.executable, str(SCRIPTS / 'template_clone_fill.py'), 'inspect', str(tpl), '--out', str(ins_path)],
            capture_output=True, text=True,
        )
        assert res.returncode == 0, f'inspect failed: {res.stdout} {res.stderr}'
        rep = json.loads(ins_path.read_text(encoding='utf-8'))
        assert rep['theme_colors'].get('accent1') == '#6DD800'
        assert len(rep.get('background_images') or []) >= 1

        bg_img = tmp / 'fire_bg.jpg'
        Image.new('RGB', (1600, 900), (42, 18, 10)).save(bg_img)
        # Build a custom template-shell slide with a native editable chart to merge via external_slide
        custom_html_dir = tmp / 'custom_html'
        custom_html_dir.mkdir()
        native_json = json.dumps({
            'objects': [{
                'kind': 'chart', 'type': 'column', 'rect': [80, 180, 680, 400],
                'categories': ['人工', '无人机'],
                'series': [{'name': '效率', 'values': [0.75, 5.5]}],
                'colors': ['FF6A1A'],
            }]
        }, ensure_ascii=False)
        (custom_html_dir / '01-custom.html').write_text(
            '<!doctype html><html><head><meta charset="utf-8"><meta name="notes" content="混编定制页备注">'
            '<style>*{margin:0;padding:0;box-sizing:border-box}html,body,.stage{width:1600px;height:900px;position:relative;background:#1A120D;color:#fff;font-family:MiSans,sans-serif}'
            '.t{position:absolute;left:80px;top:60px;font-size:38px;font-weight:700}.c{position:absolute;left:80px;top:180px;width:680px;height:400px}</style></head>'
            f'<body><div class="stage"><div class="t">模板壳自绘混编页</div><div class="c" data-native="chart"></div></div>'
            f'<script id="__native" type="application/json">{native_json}</script></body></html>',
            encoding='utf-8',
        )
        custom_pptx = tmp / 'custom_pages.pptx'
        res_c = subprocess.run(
            [sys.executable, str(SCRIPTS / 'build_deck.py'), '--src', str(custom_html_dir), '--out', str(custom_pptx)],
            capture_output=True, text=True,
        )
        assert res_c.returncode == 0, f'custom build failed: {res_c.stdout} {res_c.stderr}'

        spec_path = tmp / 'fill-spec.json'
        spec_path.write_text(json.dumps({
            'theme_colors': {'accent1': '#FF6A1A', 'accent2': '#C8341C'},
            'color_map': {'#1ABE67': '#FF6A1A'},
            'background_image': str(bg_img),
            'slides': [
                {'source_slide': 1, 'texts': {'Natural.': '林火防线', '8': '林区巡护与预警'}},
                {'external_slide': {'pptx': str(custom_pptx), 'slide': 1}, 'reason': '模板缺自定义图表页型'},
                {'source_slide': 5, 'texts': {'此处添加标题': '林区治理难题',
                 '3': '巡护、识别、告警与联动', **{str(i): '巡护环节 ' + str(i) for i in range(8, 20)}}},
            ],
        }, ensure_ascii=False), encoding='utf-8')
        out_pptx = deck / 'reskinned.pptx'
        res2 = subprocess.run(
            [sys.executable, str(SCRIPTS / 'template_clone_fill.py'), 'build', str(tpl),
             '--spec', str(spec_path), '--out', str(out_pptx),
             '--deck', str(deck), '--animate', 'morph'],
            capture_output=True, text=True,
        )
        assert res2.returncode == 0, f'reskin build failed: {res2.stdout} {res2.stderr}'
        prs_out = Presentation(str(out_pptx))
        assert len(prs_out.slides) == 3, f'Expected 3 hybrid slides, got {len(prs_out.slides)}'
        assert any(sh.has_chart for sh in prs_out.slides[1].shapes), 'Merged external native chart missing'
        assert prs_out.slides[1].notes_slide.notes_text_frame.text == '混编定制页备注'
        with zipfile.ZipFile(out_pptx) as zf:
            t1 = zf.read('ppt/theme/theme1.xml').decode('utf-8')
            s1 = zf.read('ppt/slides/slide1.xml').decode('utf-8')
            assert 'FF6A1A' in t1 and 'C8341C' in t1 and '6DD800' not in t1
            assert 'p159:morph' in s1
            assert '6DD800' not in s1 and '1ABE67' not in s1
            assert any(n.endswith('.xlsx') for n in zf.namelist()), 'Embedded chart xlsx missing after hybrid merge'
        adh = json.loads((deck / 'build' / 'final-template-adherence.json').read_text(encoding='utf-8'))
        assert adh['cloned_slides'] == 2 and adh['external_slides'] == 1
        assert gate.final_template_adherence_issues(deck) == []
        assert gate.template_diff_issues(deck, deck / 'slides') == []
        print('PASS  template_clone_fill reskin + external_slide hybrid merge (native chart + morph + gate)')


if __name__ == '__main__':
    test_build_upgrades()
    test_icon_helper()
    test_template_clone_fill()
    test_charts_arch_and_hotfix()
    test_interactive_media_and_morph()
    test_template_reskin_and_chrome_shim()
    print('\n14 passed, 0 failed')
