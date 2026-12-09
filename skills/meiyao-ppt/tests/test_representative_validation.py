#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

from PIL import Image
from pptx import Presentation
from pptx.chart.data import ChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import validate_representative as representative_validation


def run(*args, expect=0):
    result = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True)
    assert result.returncode == expect, (result.returncode, result.stdout, result.stderr)
    return result


def test_render_page_count_mismatch_is_rejected():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        deck = root / 'representative.pptx'
        prs = Presentation()
        for _ in range(2):
            slide = prs.slides.add_slide(prs.slide_layouts[6])
            slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1), Inches(1), Inches(2), Inches(1))
        prs.save(str(deck))
        render = root / 'render'
        (render / 'pages').mkdir(parents=True)
        Image.new('RGB', (20, 20), 'white').save(render / 'pages' / '01.png')
        result = type('Result', (), {'returncode': 0, 'stdout': '', 'stderr': ''})()
        with patch.object(representative_validation.subprocess, 'run', return_value=result):
            report = representative_validation.validate(deck, render_dir=str(render))
        assert report['status'] == 'failed'
        assert report['render']['pages'] == 1 and report['render']['expected_pages'] == 2
        assert any('渲染页数与 PPTX 不一致' in issue for issue in report['issues'])


def test_unrelated_raster_authorization_is_rejected():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        deck = root / 'representative.pptx'
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1), Inches(1), Inches(2), Inches(1))
        prs.save(str(deck))
        audit = root / 'editable.json'
        audit.write_text(json.dumps({'pages': [{
            'page': '01.html',
            'issues': [{'rid': 1, 'type': 'inline-svg', 'sel': '#one'},
                       {'rid': 2, 'type': 'inline-svg', 'sel': '#two'}],
            'raster_items': [{'rid': 1}, {'rid': 2}],
        }]}), encoding='utf-8')
        policy = root / 'fallback.json'
        policy.write_text(json.dumps({'1': 'raster'}), encoding='utf-8')
        report = representative_validation.validate(
            deck, manual_render_note='人工确认', fallback_policy=str(policy), editable_json=str(audit))
        assert report['status'] == 'failed'
        assert report['authorized_raster_exceptions'] == ['1']
        assert [item['rid'] for item in report['unauthorized_raster_exceptions']] == [2]
        assert any('未获 raster 授权' in issue for issue in report['issues'])


def main():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        deck = root / 'representative.pptx'
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        text = slide.shapes.add_textbox(Inches(0.5), Inches(0.4), Inches(4), Inches(0.6))
        text.text = '代表页文字'
        shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
                                       Inches(0.5), Inches(1.2), Inches(3), Inches(1.2))
        table = slide.shapes.add_table(2, 2, Inches(4), Inches(1.2),
                                       Inches(3), Inches(1.2)).table
        table.cell(0, 0).text = '指标'
        table.cell(1, 0).text = '数值'
        data = ChartData()
        data.categories = ['A', 'B']
        data.add_series('系列', (1, 2))
        slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,
                               Inches(7.5), Inches(1.2), Inches(4.5), Inches(3), data)
        prs.save(str(deck))

        out_json = root / 'build' / 'representative-validation.json'
        run(SCRIPTS / 'validate_representative.py', deck,
            '--manual-render-note', '测试人工渲染记录', '--out-json', out_json,
            '--out-md', root / 'build' / 'representative-validation.md')
        report = json.loads(out_json.read_text(encoding='utf-8'))
        assert report['status'] == 'passed', report['issues']
        assert report['summary']['charts_data_editable'] == 1
        assert report['edit_roundtrip']['chart_data_editable'] is True
        assert report['edit_roundtrip']['table_cell_editable'] is True
        assert report['edit_roundtrip']['shape_fill_editable'] is True
        assert report['edit_roundtrip']['text_editable'] is True

        run(SCRIPTS / 'inspect_deck.py', deck, '--strict')
    test_render_page_count_mismatch_is_rejected()
    test_unrelated_raster_authorization_is_rejected()
    print('PASS: representative PPTX native object, chart data, edit roundtrip, and render evidence checks.')


if __name__ == '__main__':
    main()
