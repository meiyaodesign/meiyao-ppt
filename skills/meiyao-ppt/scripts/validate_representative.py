#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validate a representative PPTX before full-deck production."""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import ChartData
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_FILL
from pptx.enum.shapes import MSO_SHAPE_TYPE

from inspect_deck import inspect

SCRIPTS = Path(__file__).resolve().parent


def expected_natives(src):
    pages = []
    for html in sorted(Path(src).glob('*.html')):
        text = html.read_text(encoding='utf-8')
        match = re.search(r'<script[^>]*id="__native"[^>]*>(.*?)</script>', text, re.S)
        objects = []
        if match:
            try:
                objects = json.loads(match.group(1)).get('objects', [])
            except ValueError:
                pass
        pages.append({
            'source': html.name,
            'tables': sum(1 for item in objects if item.get('kind') == 'table'),
            'charts': sum(1 for item in objects if item.get('kind') == 'chart'),
        })
    return pages


def raster_count(report):
    if not report or not Path(report).exists():
        return None
    total = 0
    for line in Path(report).read_text(encoding='utf-8').splitlines():
        if not line.startswith('|') or '转图' in line or '---' in line:
            continue
        cells = [cell.strip() for cell in line.strip('|').split('|')]
        if len(cells) >= 5 and cells[4].isdigit():
            total += int(cells[4])
    return total


def raster_authorizations(audit, policy):
    authorized, unauthorized = [], []
    for page in audit.get('pages') or []:
        issues = page.get('issues') or []
        for item in page.get('raster_items') or []:
            rid = item.get('rid')
            issue = next((candidate for candidate in issues
                          if str(candidate.get('rid')) == str(rid)), None)
            if issue is None:
                unauthorized.append({'page': page.get('page'), 'rid': rid,
                                     'reason': 'missing-source-issue'})
                continue
            key = next((candidate for candidate in (str(rid), issue.get('sel'),
                                                     issue.get('type'), '*')
                        if candidate in policy), None)
            if key is not None and policy[key] == 'raster':
                authorized.append(key)
            else:
                unauthorized.append({'page': page.get('page'), 'rid': rid,
                                     'policy_key': key, 'decision': policy.get(key)})
    return authorized, unauthorized


def edit_roundtrip(path):
    checks = {}
    with tempfile.TemporaryDirectory(prefix='meiyao-rep-edit-') as td:
        copy = Path(td) / 'roundtrip.pptx'
        shutil.copy2(path, copy)
        prs = Presentation(str(copy))
        text_shape = next(((si, sh) for si, slide in enumerate(prs.slides) for sh in slide.shapes
                           if getattr(sh, 'has_text_frame', False) and sh.text_frame.text.strip()), None)
        shape = next(((si, sh) for si, slide in enumerate(prs.slides) for sh in slide.shapes
                      if sh.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE), None)
        table = next(((si, sh) for si, slide in enumerate(prs.slides) for sh in slide.shapes if sh.has_table), None)
        chart = next(((si, sh) for si, slide in enumerate(prs.slides) for sh in slide.shapes if sh.has_chart), None)
        if text_shape is not None:
            text_shape[1].text_frame.text = text_shape[1].text_frame.text + 'x'
        if shape is not None:
            shape[1].fill.solid()
            shape[1].fill.fore_color.rgb = RGBColor(0x12, 0x34, 0x56)
        if table is not None:
            table[1].table.cell(0, 0).text += 'x'
        if chart is not None:
            old = chart[1].chart
            data = ChartData()
            data.categories = [str(item) for item in old.plots[0].categories]
            for series in old.series:
                data.add_series(series.name + '-edit', [float(value) + 1 for value in series.values])
            old.replace_data(data)
        prs.save(str(copy))
        reopened = Presentation(str(copy))
        if text_shape is not None:
            candidate = next(sh for sh in reopened.slides[text_shape[0]].shapes if sh.shape_id == text_shape[1].shape_id)
            checks['text_editable'] = candidate.text_frame.text.endswith('x')
        if shape is not None:
            candidate = next(sh for sh in reopened.slides[shape[0]].shapes if sh.shape_id == shape[1].shape_id)
            checks['shape_fill_editable'] = candidate.fill.type == MSO_FILL.SOLID
        if table is not None:
            candidate = next(sh for sh in reopened.slides[table[0]].shapes if sh.shape_id == table[1].shape_id)
            checks['table_cell_editable'] = candidate.table.cell(0, 0).text.endswith('x')
        if chart is not None:
            candidate = next(sh for sh in reopened.slides[chart[0]].shapes if sh.shape_id == chart[1].shape_id)
            checks['chart_data_editable'] = candidate.chart.series[0].name.endswith('-edit')
    return checks


def render_check(path, render_dir, manual_note):
    if manual_note:
        return {'status': 'manual-confirmed', 'evidence': manual_note,
                'note': '人工渲染确认记录；脚本未代替 PowerPoint/Keynote 实机检查。'}
    out = Path(render_dir)
    out.mkdir(parents=True, exist_ok=True)
    expected_pages = len(Presentation(str(path)).slides)
    result = subprocess.run([sys.executable, str(SCRIPTS / 'real_render.py'), str(path),
                             '--out', str(out)], capture_output=True, text=True, timeout=120)
    pages = list((out / 'pages').glob('*.png')) if (out / 'pages').exists() else []
    if result.returncode == 0 and len(pages) == expected_pages:
        return {'status': 'libreoffice-rendered', 'pages': len(pages),
                'expected_pages': expected_pages,
                'report': str(out / 'real-render.md')}
    return {'status': 'missing', 'returncode': result.returncode,
            'pages': len(pages), 'expected_pages': expected_pages,
            'detail': (result.stdout + result.stderr).strip()[-1200:]}


def validate(path, src='', render_dir='', manual_render_note='', fallback_policy='',
             editable_report='', editable_json=''):
    path = Path(path)
    from workflow_state import (require_design_entry, require_outline,
                                require_reference_review)
    project = Path(src).resolve().parent if src else path.resolve().parent
    require_design_entry(project, optional=True)
    # Visual selection is intentionally possible before content exists;
    # representative validation still requires a current approved outline.
    for candidate in (project, *project.parents):
        if any((candidate / name).exists() for name in
               ('design-entry.json', 'intake-choices.json', 'outline-approval.json')):
            require_outline(candidate)
            require_reference_review(candidate)
            break
    if not path.exists():
        raise SystemExit('代表页 PPTX 不存在：' + str(path))
    report = inspect(path)
    expected = expected_natives(src) if src else []
    issues = []
    if not report['pages']:
        issues.append('PPTX 没有页面')
    if expected and len(expected) != len(report['pages']):
        issues.append('代表页 HTML 与 PPTX 页数不一致')
    for index, page in enumerate(report['pages']):
        if page['out_of_bounds']:
            issues.append('第 %d 页存在越界对象' % page['no'])
        if expected and index < len(expected):
            if page['tables'] < expected[index]['tables'] or page['charts'] < expected[index]['charts']:
                issues.append('第 %d 页原生表格/图表数量少于 HTML 契约' % page['no'])
        for chart in page['chart_details']:
            if not chart['data_editable']:
                issues.append('第 %d 页图表 %s 缺少可编辑数据工作簿' % (page['no'], chart['name']))
    summary = report['summary']
    if not (summary['native_shapes'] or summary['tables'] or summary['charts']):
        issues.append('代表页没有检测到原生形状、表格或图表')
    rasters = raster_count(editable_report)
    audit = None
    if editable_json and Path(editable_json).exists():
        audit = json.loads(Path(editable_json).read_text(encoding='utf-8'))
        audit_rasters = sum(len(page.get('raster_items') or []) for page in audit.get('pages') or [])
        if rasters is not None and rasters != audit_rasters:
            issues.append('可编辑报告与 JSON 的转图块数量不一致：%d/%d' % (rasters, audit_rasters))
        rasters = audit_rasters
    authorized, unauthorized = [], []
    policy = {}
    if fallback_policy and Path(fallback_policy).exists():
        policy = json.loads(Path(fallback_policy).read_text(encoding='utf-8'))
        if not isinstance(policy, dict):
            raise SystemExit('fallback-policy 必须是 JSON 对象')
    if rasters:
        if audit is None:
            issues.append('存在转图块，但缺少 editable-json，无法逐项核对 raster 授权')
        elif not fallback_policy or not Path(fallback_policy).exists():
            issues.append('存在转图块，但没有提供已授权的 raster fallback-policy')
        else:
            authorized, unauthorized = raster_authorizations(audit, policy)
            if unauthorized:
                issues.append('存在未获 raster 授权的转图块：%s' % json.dumps(
                    unauthorized, ensure_ascii=False))
    edits = edit_roundtrip(path)
    for name, ok in edits.items():
        if not ok:
            issues.append('编辑回写验证失败：' + name)
    render = render_check(path, render_dir or path.parent / 'representative-real', manual_render_note)
    if render['status'] == 'missing':
        if render.get('pages') is not None and render['pages'] != render.get('expected_pages'):
            issues.append('代表页真实渲染页数与 PPTX 不一致：%d/%d' % (
                render['pages'], render['expected_pages']))
        else:
            issues.append('代表页没有真实渲染证据；请运行 real_render.py 或记录人工渲染确认')
    from workflow_state import source_digest
    import hashlib
    return {
        'schema_version': 2,
        'status': 'passed' if not issues else 'failed',
        'file': str(path.resolve()),
        'pptx_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'source_directory': str(Path(src).resolve()) if src else '',
        'source_sha256': source_digest(src) if src else '',
        'summary': summary,
        'expected_natives': expected,
        'edit_roundtrip': edits,
        'render': render,
        'raster_count': rasters,
        'authorized_raster_exceptions': authorized,
        'unauthorized_raster_exceptions': unauthorized,
        'issues': issues,
        'note': '结构与回写验证通过不等于审美通过；用户仍需确认代表页画面与图片样张。',
    }


def markdown(report):
    lines = ['# 代表页 PPTX 验证', '',
             '状态：**%s**' % report['status'],
             '文件：`%s`' % report['file'], '',
             '- 页数：%d' % report['summary']['pages'],
             '- 原生形状：%d' % report['summary']['native_shapes'],
             '- 原生表格：%d' % report['summary']['tables'],
             '- 原生图表：%d（数据可编辑 %d）' % (
                 report['summary']['charts'], report['summary']['charts_data_editable']),
             '- 编辑回写：%s' % ('通过' if all(report['edit_roundtrip'].values()) else '未通过'),
             '- 真实渲染：%s' % report['render']['status'],
             '- 授权栅格化例外：%d' % len(report['authorized_raster_exceptions']), '']
    if report['issues']:
        lines += ['## 未通过', '']
        lines += ['- ' + item for item in report['issues']]
    else:
        lines += ['## 结果', '', '技术与可编辑性检查通过；继续等待用户确认代表页和图片样张。']
    lines += ['', '> 图表必须在 PowerPoint 中能编辑数据；仅由形状拼出的图不算通过。', '']
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description='validate representative PPTX editability and render')
    ap.add_argument('pptx')
    ap.add_argument('--src', default='', help='representative HTML directory')
    ap.add_argument('--render-dir', default='')
    ap.add_argument('--manual-render-note', default='')
    ap.add_argument('--fallback-policy', default='')
    ap.add_argument('--editable-report', default='')
    ap.add_argument('--editable-json', default='')
    ap.add_argument('--out-json', default='build/representative-validation.json')
    ap.add_argument('--out-md', default='build/representative-validation.md')
    args = ap.parse_args(argv)
    report = validate(args.pptx, args.src, args.render_dir, args.manual_render_note,
                      args.fallback_policy, args.editable_report, args.editable_json)
    for target, payload in ((args.out_json, json.dumps(report, ensure_ascii=False, indent=2) + '\n'),
                            (args.out_md, markdown(report))):
        path = Path(target)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload, encoding='utf-8')
        print('saved %s' % path)
    print(markdown(report))
    return 0 if report['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
