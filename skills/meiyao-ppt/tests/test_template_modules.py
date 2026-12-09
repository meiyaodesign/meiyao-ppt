#!/usr/bin/env python3
"""Behavior checks for keeping source styles while changing module counts."""
import copy
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

from pptx.oxml.xmlchemy import OxmlElement

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from map_template_pages import map_pages, markdown as map_markdown
from pptx_template import (assign_slot_semantics, background_of, custom_path,
                           fill_detail, iter_shapes, picture_fill_sha1,
                           preset_adj, read_theme, template_slides)
from render_plan import Renderer
from template_modules import adapt_modules, ModuleFitError


def fixture(count=5):
    slots = [dict(slot_id='title', rect=[100, 60, 1370, 80], role='title',
                  text='示例标题', font_size_pt=24, color='#123456')]
    decor, groups = [], []
    for i in range(4):
        x = 100 + i * 350
        heading, body, number = 'h%d' % i, 'b%d' % i, 'n%d' % i
        slots.extend([
            dict(slot_id=heading, rect=[x+20, 300, 280, 60], role='body', text='旧标题', font_size_pt=16, bold=True, color='#123456'),
            dict(slot_id=body, rect=[x+20, 380, 280, 140], role='body', text='旧正文', font_size_pt=12, color='#345678'),
            dict(slot_id=number, rect=[x+20, 250, 60, 45], role='body', text=str(i+1), font_size_pt=14, color='#123456'),
        ])
        decor.append(dict(kind='shape', geometry='roundRect', rect=[x, 230, 320, 350],
                          fill='#E0E9F0', line='#123456', rotation=0))
        groups.append(dict(text_slots={'heading': heading, 'body': body, 'number': number}, decor=[i]))
    slide = dict(no=2, layout='Blank', text_slots=slots, decor=decor, native_slots=[])
    page = dict(no=1, layout='cards', title='五项能力', template_slide=2,
                template_modules=dict(groups=groups),
                items=[dict(name='能力%d' % (i+1), text='第%d项的完整说明' % (i+1)) for i in range(count)])
    profile = dict(source='fixture.pptx', source_sha256='f'*64, slides=[slide])
    return page, slide, profile


class TemplateModuleTests(unittest.TestCase):
    def test_grow_and_shrink_keep_style_and_all_content(self):
        for count in (3, 5):
            page, source, _ = fixture(count)
            original = copy.deepcopy(source)
            output, audit = adapt_modules(page, source)
            self.assertEqual(source, original)
            self.assertEqual(audit['target_modules'], count)
            self.assertEqual(len(output['decor']), count)
            texts = [s['bound_text'] for s in output['text_slots']]
            for i in range(count):
                self.assertIn('能力%d' % (i+1), texts)
                self.assertIn('第%d项的完整说明' % (i+1), texts)
                self.assertIn(str(i+1), texts)
            for slot in output['text_slots'][1:]:
                source_slot = next(s for s in source['text_slots'] if s['slot_id'] == slot['source_slot_id'])
                for key in ('font_size_pt', 'color', 'bold'):
                    self.assertEqual(slot.get(key), source_slot.get(key))
            self.assertTrue(all(d['fill'] == '#E0E9F0' and d['geometry'] == 'roundRect' for d in output['decor']))

    def test_fixed_footer_text_is_preserved(self):
        page, source, _ = fixture(5)
        source['text_slots'].append(dict(slot_id='footer', rect=[100, 850, 600, 30],
                                         role='footer', text='公司名称 · 第 1 页', font_size_pt=10))
        output, _ = adapt_modules(page, source)
        footer = next(slot for slot in output['text_slots'] if slot['slot_id'] == 'footer')
        self.assertEqual(footer['bound_text'], '公司名称 · 第 1 页')

    def test_unfittable_content_is_blocked_without_trimming(self):
        page, source, profile = fixture()
        page['items'][4]['text'] = '完整内容' * 500
        with self.assertRaises(ModuleFitError):
            adapt_modules(page, source)
        report = map_pages({'pages': [page]}, profile)
        self.assertEqual(report['status'], 'needs-custom')
        self.assertIn('完整内容' * 500, page['items'][4]['text'])

    def test_exact_replica_and_header_overlap_are_blocked(self):
        page, source, _ = fixture()
        page['template_exact'] = True
        with self.assertRaises(ModuleFitError):
            adapt_modules(page, source)
        page.pop('template_exact')
        page['template_modules']['region'] = [100, 60, 1370, 600]
        with self.assertRaises(ModuleFitError):
            adapt_modules(page, source)

    def test_cannot_drop_item_heading_or_override_style(self):
        page, source, _ = fixture()
        for group in page['template_modules']['groups']:
            group['text_slots'].pop('heading')
        with self.assertRaises(ModuleFitError):
            adapt_modules(page, source)
        page, source, _ = fixture()
        page['template_modules']['font_size'] = 8
        with self.assertRaises(ModuleFitError):
            adapt_modules(page, source)

    def test_renderer_keeps_all_modules_and_rejects_stale_map(self):
        page, source, profile = fixture()
        plan = {'source': {'file': 'fixture.md'}, 'pages': [page]}
        report = map_pages(plan, profile)
        self.assertEqual(report['status'], 'mapped')
        r = Renderer(plan, template_profile=profile, template_page_map=report)
        with tempfile.TemporaryDirectory() as td:
            r.out = r.slides_dir = Path(td)
            r.template_assets_dir = Path(td)
            doc = r.render_page(page)
            self.assertTrue('data-template-adaptation=' in doc)
            self.assertEqual(doc.count('class="tpl-shape"'), 5)
            for i in range(5):
                self.assertIn('能力%d' % (i+1), doc)
                self.assertIn('第%d项的完整说明' % (i+1), doc)
            self.assertNotIn('旧标题', doc)
            page['items'][0]['text'] = '内容已经改变'
            with self.assertRaises(SystemExit):
                r.render_page(page)


class TemplatePageMappingTests(unittest.TestCase):
    def test_page_kind_buckets_are_filtered_before_capacity(self):
        def slide(no, kind, count=1, **extra):
            row = dict(no=no, page_kind=kind, layout=kind,
                       text_slots=[dict(slot_id='t%d' % i, role='body', rect=[0, i * 20, 100, 20])
                                   for i in range(count)],
                       decor=[], native_slots=[])
            row.update(extra)
            return row

        profile = dict(source='fixture.pptx', source_sha256='f' * 64, slides=[
            slide(1, 'cover'),
            slide(2, 'table', has_table=True),
            slide(3, 'chart', has_chart=True),
            slide(4, 'image', decor=[dict(kind='picture', rect=[0, 0, 100, 100])]),
        ])
        plan = dict(pages=[
            dict(no=1, layout='cover', title='封面'),
            dict(no=2, layout='table', title='表格'),
            dict(no=3, layout='chart', title='图表'),
            dict(no=4, layout='image-full', title='图片'),
        ])
        report = map_pages(plan, profile)
        self.assertEqual(report['status'], 'mapped')
        self.assertEqual([row['template_slide'] for row in report['pages']], [1, 2, 3, 4])
        self.assertTrue(all(row['kind_match'] and row['confidence'] == 'strong' for row in report['pages']))
        self.assertEqual(report['weak_pages'], [])

    def test_fallback_reports_kind_mismatch_and_weak_page(self):
        profile = dict(source='fixture.pptx', source_sha256='f' * 64, slides=[dict(
            no=1, page_kind='section', layout='Blank',
            text_slots=[dict(slot_id='t%d' % i, role='body', rect=[0, i * 20, 100, 20])
                        for i in range(4)], decor=[], native_slots=[])])
        report = map_pages(dict(pages=[dict(no=1, layout='bullets', title='内容',
                                           items=[dict(text='甲'), dict(text='乙')])]), profile)
        row = report['pages'][0]
        self.assertEqual(report['status'], 'mapped')
        self.assertFalse(row['kind_match'])
        self.assertEqual(row['confidence'], 'weak')
        self.assertEqual(report['weak_pages'], [1])
        self.assertIn('弱匹配页', map_markdown(report))

    def test_explicit_wrong_kind_is_not_hidden_by_capacity(self):
        profile = dict(source='fixture.pptx', source_sha256='f' * 64, slides=[dict(
            no=1, page_kind='cover', layout='Cover',
            text_slots=[dict(slot_id='t1', role='title', rect=[0, 0, 100, 20])],
            decor=[], native_slots=[])])
        report = map_pages(dict(pages=[dict(no=1, layout='table', title='表格',
                                           template_slide=1)]), profile)
        row = report['pages'][0]
        self.assertEqual(report['status'], 'needs-custom')
        self.assertFalse(row['kind_match'])
        self.assertEqual(row['confidence'], 'n/a')
        self.assertIn('原生表格位', row['issues'][0])


class TemplateProfileTests(unittest.TestCase):
    @staticmethod
    def replace_fill(shape, fill):
        from pptx.oxml.ns import qn as oxml_qn
        sp_pr = shape._element.spPr
        for tag in ('a:noFill', 'a:solidFill', 'a:gradFill', 'a:blipFill'):
            old = sp_pr.find(oxml_qn(tag))
            if old is not None:
                sp_pr.remove(old)
        line = sp_pr.find(oxml_qn('a:ln'))
        if line is not None:
            line.addprevious(fill)
        else:
            sp_pr.append(fill)

    def test_theme_fill_table_and_fill_modifiers(self):
        from pptx import Presentation
        from pptx.oxml.ns import qn as oxml_qn
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'theme.pptx'
            prs = Presentation()
            prs.save(path)
            theme = read_theme(path)
            self.assertGreaterEqual(len(theme['fills']), 3)
            self.assertTrue(any((fill.get('gradient') or {}).get('stops') for fill in theme['fills']))

            shape = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_shape(1, 0, 0, 100, 100)
            solid = OxmlElement('a:solidFill')
            scheme = OxmlElement('a:schemeClr')
            scheme.set('val', 'accent1')
            for tag, value in (('tint', '40000'), ('shade', '10000'), ('alpha', '50000')):
                node = OxmlElement('a:' + tag)
                node.set('val', value)
                scheme.append(node)
            solid.append(scheme)
            self.replace_fill(shape, solid)
            detail = fill_detail(shape, theme['colors'], theme['fills'])
            self.assertEqual(detail['scheme'], 'accent1')
            self.assertEqual(detail['color'], theme['colors']['accent1'])
            self.assertEqual((detail['tint'], detail['shade'], detail['alpha']), (0.4, 0.1, 0.5))
            self.assertIsNotNone(shape._element.find('.//' + oxml_qn('a:alpha')))

            styled = prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_shape(1, 0, 0, 100, 100)
            for tag in ('a:noFill', 'a:solidFill', 'a:gradFill', 'a:blipFill'):
                old = styled._element.spPr.find(oxml_qn(tag))
                if old is not None:
                    styled._element.spPr.remove(old)
            style = styled._element.find(oxml_qn('p:style'))
            fill_ref = style.find(oxml_qn('a:fillRef'))
            fill_ref.set('idx', '2')
            for child in list(fill_ref):
                fill_ref.remove(child)
            ref_color = OxmlElement('a:schemeClr')
            ref_color.set('val', 'accent1')
            fill_ref.append(ref_color)
            resolved = fill_detail(styled, theme['colors'], theme['fills'])
            self.assertEqual(resolved['kind'], 'gradient')
            self.assertTrue(all(color for _, color in resolved['gradient']['stops']))

    def test_gradient_picture_fill_custom_geometry_and_adj(self):
        from PIL import Image
        from pptx import Presentation
        from pptx.oxml.ns import qn as oxml_qn
        with tempfile.TemporaryDirectory() as td:
            image_path = Path(td) / 'fill.png'
            Image.new('RGB', (4, 4), '#336699').save(image_path)
            prs = Presentation()
            slide = prs.slides.add_slide(prs.slide_layouts[6])
            picture = slide.shapes.add_picture(str(image_path), 0, 0)
            shape = slide.shapes.add_shape(1, 0, 0, 200, 100)
            picture_fill = OxmlElement('a:blipFill')
            for child in picture._element.blipFill:
                picture_fill.append(copy.deepcopy(child))
            self.replace_fill(shape, picture_fill)
            self.assertEqual(picture_fill_sha1(shape), hashlib.sha1(image_path.read_bytes()).hexdigest())
            self.assertEqual(fill_detail(shape)['kind'], 'picture')

            gradient = OxmlElement('a:gradFill')
            stops = OxmlElement('a:gsLst')
            for pos, color in (('0', 'FF0000'), ('100000', '0000FF')):
                stop = OxmlElement('a:gs')
                stop.set('pos', pos)
                rgb = OxmlElement('a:srgbClr')
                rgb.set('val', color)
                alpha = OxmlElement('a:alpha')
                alpha.set('val', '50000')
                rgb.append(alpha)
                stop.append(rgb)
                stops.append(stop)
            gradient.append(stops)
            self.replace_fill(shape, gradient)
            parsed = fill_detail(shape)['gradient']
            self.assertEqual(parsed['stops'], [[0.0, '#FF0000'], [100.0, '#0000FF']])
            self.assertEqual(parsed['stop_modifiers'], [{'alpha': 0.5}, {'alpha': 0.5}])

            geom = shape._element.spPr.find(oxml_qn('a:prstGeom'))
            custom = OxmlElement('a:custGeom')
            for tag in ('avLst', 'gdLst', 'ahLst'):
                custom.append(OxmlElement('a:' + tag))
            custom.append(OxmlElement('a:rect'))
            path = OxmlElement('a:path')
            path.set('w', '1000')
            path.set('h', '1000')
            for tag, x, y in (('moveTo', 0, 0), ('lnTo', 1000, 0), ('lnTo', 500, 1000)):
                node = OxmlElement('a:' + tag)
                point = OxmlElement('a:pt')
                point.set('x', str(x))
                point.set('y', str(y))
                node.append(point)
                path.append(node)
            path.append(OxmlElement('a:close'))
            custom.append(path)
            geom.getparent().replace(geom, custom)
            self.assertEqual(custom_path(shape), {'closed': True,
                                                  'points': [[0.0, 0.0], [1.0, 0.0], [0.5, 1.0]]})

            rounded = slide.shapes.add_shape(1, 0, 0, 100, 100)
            preset = rounded._element.spPr.find(oxml_qn('a:prstGeom'))
            old_av = preset.find(oxml_qn('a:avLst'))
            if old_av is not None:
                preset.remove(old_av)
            av = OxmlElement('a:avLst')
            gd = OxmlElement('a:gd')
            gd.set('name', 'adj')
            gd.set('fmla', 'val 25000')
            av.append(gd)
            preset.append(av)
            self.assertEqual(preset_adj(rounded), 0.25)

    def test_master_background_group_offsets_and_chinese_semantics(self):
        from pptx import Presentation
        from pptx.enum.shapes import MSO_SHAPE_TYPE
        from pptx.oxml.ns import qn as oxml_qn
        from pptx.util import Pt
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'background.pptx'
            prs = Presentation()
            slide = prs.slides.add_slide(prs.slide_layouts[6])
            layout = slide.slide_layout
            c_sld = layout._element.cSld
            old = c_sld.find(oxml_qn('p:bg'))
            if old is not None:
                c_sld.remove(old)
            bg = OxmlElement('p:bg')
            bg_pr = OxmlElement('p:bgPr')
            solid = OxmlElement('a:solidFill')
            scheme = OxmlElement('a:schemeClr')
            scheme.set('val', 'accent2')
            solid.append(scheme)
            bg_pr.append(solid)
            bg.append(bg_pr)
            c_sld.insert(0, bg)
            logo = slide.shapes.add_textbox(100000, 100000, 800000, 200000)
            logo.text_frame.text = 'LOGO'
            logo.text_frame.paragraphs[0].runs[0].font.size = Pt(10)
            title = slide.shapes.add_textbox(100000, 1000000, 4000000, 800000)
            title.text_frame.text = '中文标题'
            title.text_frame.paragraphs[0].runs[0].font.size = Pt(32)
            prs.save(path)
            colors = read_theme(path)['colors']
            self.assertEqual(background_of(slide, colors),
                             {'kind': 'solid', 'color': colors['accent2'].upper()})
            extracted = template_slides(prs, read_theme(path)['fonts'], colors)
            self.assertEqual(next(slot['semantic'] for slot in extracted[0]['text_slots']
                                  if slot['text'] == 'LOGO'), 'logo')

        class Node:
            def __init__(self, kind, left=0, top=0, shapes=None):
                self.shape_type = kind
                self.left, self.top, self.shapes = left, top, shapes or []

        child = Node(MSO_SHAPE_TYPE.AUTO_SHAPE, 900, 300)
        group = Node(MSO_SHAPE_TYPE.GROUP, 700, 200, [child])
        self.assertEqual(list(iter_shapes([group], 111, 222)), [(child, 0, 0)])

        slots = [
            dict(role='title', text='SIMPLE', font_size_pt=60, rect=[0, 0, 500, 100]),
            dict(role='title', text='中文主标题', font_size_pt=32, rect=[0, 150, 500, 80]),
            dict(role='body', text='栏目', font_size_pt=14, rect=[0, 100, 200, 30]),
            dict(role='body', text='ACME logo', font_size_pt=12, rect=[0, 20, 200, 30]),
            dict(role='body', text='www.example.com', font_size_pt=10, rect=[0, 870, 300, 20]),
            dict(role='body', text='正文', font_size_pt=18, rect=[0, 500, 400, 60]),
        ]
        assign_slot_semantics(slots)
        self.assertEqual([slot['semantic'] for slot in slots],
                         ['decorative', 'title', 'kicker', 'logo', 'footer', 'body'])


if __name__ == '__main__':
    unittest.main()
