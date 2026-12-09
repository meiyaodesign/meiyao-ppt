#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Inherited decoration fidelity and honest handling of unsupported fills."""
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'
TEMPLATE = ROOT / 'assets/templates/decks/公司介绍企业宣传PPT.pptx'
sys.path.insert(0, str(SCRIPTS))

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Emu

import check_template
import decor_plate
from pptx_template import read_theme


def run(*args, expect=0):
    result = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True)
    assert result.returncode == expect, (result.returncode, result.stdout, result.stderr)
    return result


def title_layout(prs):
    return next(layout for layout in prs.slide_layouts if layout.name == '标题幻灯片')


def test_extraction_keeps_alpha_path_and_preset_adjustment():
    prs = Presentation(str(TEMPLATE))
    colors = read_theme(TEMPLATE)['colors']
    rows = check_template.decor_signature(title_layout(prs), colors,
                                          width=prs.slide_width, height=prs.slide_height)
    panels = [row for row in rows if (row.get('fill') or {}).get('scheme') == 'accent1']
    assert {row['fill']['alpha'] for row in panels} == {0.2, 0.8}, panels
    assert {row['fill']['color'] for row in panels} == {'#CE1817'}
    assert all(row['geometry'] == 'custGeom' and len(row['path']['points']) >= 4
               for row in panels)
    wedge = next(row for row in rows if row['geometry'] == 'parallelogram')
    assert 0.8 < wedge['adj'] < 0.95 and wedge['fill']['color'] == '#FFFFFF', wedge


def test_plate_rebuild_is_inherited_data_driven_and_hash_bound():
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / 'plate'
        run(SCRIPTS / 'decor_plate.py', TEMPLATE, '--slide', 1, '--out', out)
        svg = (out / 'decor.svg').read_text(encoding='utf-8')
        data = json.loads((out / 'decor.json').read_text(encoding='utf-8'))
        assert data['status'] == 'complete' and data['complete'] is True, data['unsupported']
        assert data['layout'] == '标题幻灯片'
        assert data['source']['sha256'] == decor_plate.hashlib.sha256(TEMPLATE.read_bytes()).hexdigest()
        assert '#CE1817' in svg
        assert 'fill-opacity="0.8000"' in svg and 'fill-opacity="0.2000"' in svg
        panels = [row for row in data['shapes']
                  if (row.get('fill') or {}).get('scheme') == 'accent1']
        assert len(panels) == 2 and all(row['layer'] == 'layout' for row in panels)
        layers = [row['layer'] for row in data['shapes']]
        assert layers == sorted(layers, key={'master': 0, 'layout': 1, 'slide': 2}.get)
        assert any(row['type'].startswith('PICTURE') for row in data['shapes'])


def test_gradient_rebuild_is_incomplete_and_exits_nonzero():
    with tempfile.TemporaryDirectory() as td:
        source = Path(td) / 'gradient.pptx'
        out = Path(td) / 'plate'
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(1000), Emu(1000),
                                       Emu(5000), Emu(3000))
        shape.fill.gradient()
        shape.fill.gradient_stops[0].color.rgb = RGBColor(10, 20, 30)
        shape.fill.gradient_stops[1].color.rgb = RGBColor(40, 50, 60)
        prs.save(str(source))
        result = run(SCRIPTS / 'decor_plate.py', source, '--slide', 1, '--out', out, expect=1)
        data = json.loads((out / 'decor.json').read_text(encoding='utf-8'))
        assert data['status'] == 'incomplete' and data['complete'] is False
        assert any(item.get('fill_kind') == 'gradient' for item in data['unsupported'])
        assert '未伪造成功' in result.stderr
        assert 'linearGradient' not in (out / 'decor.svg').read_text(encoding='utf-8')


def test_picture_fill_and_unknown_geometry_are_recorded_not_guessed():
    deck = {'size_emu': [1000, 1000], 'background': None, 'shapes': [
        {'layer': 'layout', 'name': 'picture-fill', 'type': 'AUTO_SHAPE (1)',
         'rect_emu': [0, 0, 100, 100], 'geometry': 'rect', 'rotation': 0,
         'fill': {'kind': 'picture', 'sha1': 'a' * 40}},
        {'layer': 'layout', 'name': 'wave', 'type': 'FREEFORM (5)',
         'rect_emu': [0, 0, 100, 100], 'geometry': 'arc', 'rotation': 0,
         'fill': {'kind': 'solid', 'color': '#123456', 'alpha': 1.0}},
    ]}
    svg, skipped = decor_plate.build_svg(deck)
    assert {item['name'] for item in skipped} == {'picture-fill', 'wave'}
    assert '#123456' not in svg


def test_alpha_drift_is_detected_on_the_named_layout():
    source = Presentation(str(TEMPLATE))
    colors = {'accent1': '#CE1817', 'lt1': '#FFFFFF', 'dk1': '#000000'}
    before = check_template.decor_signature(title_layout(source), colors,
                                            width=source.slide_width, height=source.slide_height)
    with tempfile.TemporaryDirectory() as td:
        copied = Path(td) / 'drift.pptx'
        shutil.copy(TEMPLATE, copied)
        with zipfile.ZipFile(copied) as archive:
            parts = {name: archive.read(name) for name in archive.namelist()}
        layout_xml = 'ppt/slideLayouts/slideLayout1.xml'
        parts[layout_xml] = parts[layout_xml].replace(b'val="80000"', b'val="100000"')
        with zipfile.ZipFile(copied, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name, blob in parts.items():
                archive.writestr(name, blob)
        drifted = Presentation(str(copied))
        after = check_template.decor_signature(title_layout(drifted), colors,
                                               width=drifted.slide_width, height=drifted.slide_height)
        assert after != before
        delta = check_template.decor_delta(before, after)
        assert 'fill' in delta and 'alpha' in delta, delta


def test_baked_plate_check_uses_actual_slide_layout():
    pristine = Presentation(str(TEMPLATE))
    assert check_template.baked_plate_issues(pristine) == []
    with tempfile.TemporaryDirectory() as td:
        from PIL import Image
        photo = Path(td) / 'photo.png'
        Image.new('RGB', (1600, 900), (90, 20, 20)).save(photo)
        slide = list(pristine.slides)[0]
        slide.shapes.add_picture(str(photo), 0, 0,
                                 width=pristine.slide_width, height=pristine.slide_height)
        issues = check_template.baked_plate_issues(pristine)
        assert issues and '实际版式「标题幻灯片」' in issues[0], issues
        assert check_template.baked_plate_issues(pristine, allow=True) == []


def main():
    test_extraction_keeps_alpha_path_and_preset_adjustment()
    test_plate_rebuild_is_inherited_data_driven_and_hash_bound()
    test_gradient_rebuild_is_incomplete_and_exits_nonzero()
    test_picture_fill_and_unknown_geometry_are_recorded_not_guessed()
    test_alpha_drift_is_detected_on_the_named_layout()
    test_baked_plate_check_uses_actual_slide_layout()
    print('PASS: inherited decor, alpha/path fidelity, actual-layout occlusion, honest limitations.')


if __name__ == '__main__':
    main()
