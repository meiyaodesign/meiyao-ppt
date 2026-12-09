#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for the Word -> deck front half (doc_ingest + plan_deck).

    python3 tests/test_doc_pipeline.py

The rules that broke while building it and must not break again:
  * image-only paragraphs (a picture with no text) were dropped by the reader
  *「标题：」套 Title 样式会翻转 page level，把整篇文档变成每行一节
  * 规格短句在不同产品下重复是正常的，不能被当成冗余段落删掉
  * 长表被截断而不是拆页，表头也不重复
"""
import json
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
        raise AssertionError('%s\n%s' % (' '.join(map(str, args)), r.stderr[-800:]))
    return r


def ingest(docx, out):
    run([PY, SCRIPTS / 'doc_ingest.py', docx, '--out', out])
    return json.loads((Path(out) / 'content.json').read_text(encoding='utf-8'))


def plan(content, out, *extra):
    run([PY, SCRIPTS / 'plan_deck.py', content, '--out', out] + list(extra))
    return json.loads((Path(out) / 'plan.json').read_text(encoding='utf-8'))


def page_text(page):
    parts = [page.get('lead') or '']
    parts += [it['text'] for it in page['items']]
    parts += [c for r in (page.get('table') or {}).get('rows', []) for c in r]
    parts += page['notes']['dropped']
    return '\n'.join(parts)


def test_ingest_structure():
    with tempfile.TemporaryDirectory() as td:
        docx = build_docx.build(Path(td) / 'fx.docx')
        m = ingest(docx, Path(td) / 'ing')
        blocks = m['blocks']
        title = [b for b in blocks if b['type'] == 'title']
        assert len(title) == 1 and title[0]['text'] == '全域感知平台建设方案', title
        heads = [b for b in blocks if b['type'] == 'heading']
        assert [h['level'] for h in heads] == [1, 2, 1, 2, 1], heads
        assert heads[0]['text'] == '建设背景' and heads[0]['num'] == '第1章', heads[0]
        assert heads[1]['num'] == '1.1', heads[1]
        # 手打编号的中文标题：编号拆出来，正文不留「三、」
        last = heads[-1]
        assert last['text'] == '总结与下一步' and last['num'] == '三、', last
        assert m['stats']['headings'] == 5 and m['stats']['tables'] == 1
        assert m['stats']['images'] == 1 and m['stats']['footnotes'] == 1
        assert m['stats']['comments'] == 1
        assert len(m['outline']) == 3, m['outline']


def test_ingest_lists_table_media():
    with tempfile.TemporaryDirectory() as td:
        docx = build_docx.build(Path(td) / 'fx.docx')
        m = ingest(docx, Path(td) / 'ing')
        lists = [b for b in m['blocks'] if b['type'] == 'list']
        assert len(lists) == 9, len(lists)          # 3 个项目符号 + 3 个步骤 + 结尾 3 条
        assert lists[0]['marker'] == '•' and lists[0]['ordered'] is False
        steps = [b for b in lists if b['ordered']]
        assert [s['marker'] for s in steps] == ['1.', '2.', '3.'], steps
        table = next(b for b in m['blocks'] if b['type'] == 'table')
        assert table['header'] is True and table['nrows'] == 4 and table['ncols'] == 3
        assert table.get('caption', '').startswith('表 1'), table
        img = next(b for b in m['blocks'] if b['type'] == 'image')
        assert img['path'].startswith('media/') and img['size'] == [320, 180], img
        assert img.get('caption', '').startswith('图 1'), img
        assert (Path(td) / 'ing' / img['path']).exists()
        fn_block = next(b for b in m['blocks'] if b.get('footnotes'))
        assert '运营月报' in fn_block['footnotes'][0]
        cm_block = next(b for b in m['blocks'] if b.get('comments'))
        assert '财务口径' in cm_block['comments'][0]['text']


def test_ingest_markdown():
    with tempfile.TemporaryDirectory() as td:
        docx = build_docx.build(Path(td) / 'fx.docx')
        ingest(docx, Path(td) / 'ing')
        md = (Path(td) / 'ing' / 'content.md').read_text(encoding='utf-8')
        assert '## 第1章 建设背景' in md
        assert '| 指标 | 现状 | 目标 |' in md
        assert '](media/img001.png)' in md
        assert '> 脚注：' in md and '> 批注：' in md


def test_ingest_flat_salvage():
    with tempfile.TemporaryDirectory() as td:
        docx = build_docx.build_flat(Path(td) / 'flat.docx')
        m = ingest(docx, Path(td) / 'ing')
        assert m['stats']['salvaged_headings'] >= 3, m['stats']
        assert all(b.get('salvaged') for b in m['blocks'] if b['type'] == 'heading')
        names = [b['text'] for b in m['blocks'] if b.get('salvaged')]
        assert '公司简介' in names and '领先优势' in names, names


def test_plan_fixture():
    with tempfile.TemporaryDirectory() as td:
        docx = build_docx.build(Path(td) / 'fx.docx')
        ingest(docx, Path(td) / 'ing')
        p = plan(Path(td) / 'ing' / 'content.json', Path(td) / 'plan', '--pages', '12')
        pages = p['pages']
        assert len(pages) >= 7, len(pages)
        assert pages[0]['layout'] == 'cover' and pages[0]['title'] == '全域感知平台建设方案'
        layouts = {x['layout'] for x in pages}
        assert {'cover', 'table', 'steps', 'closing'} <= layouts, layouts
        assert pages[-1]['layout'] == 'closing'
        for pg in pages:
            assert pg['title'].strip(), pg['no']
            assert pg['layout'] and 'notes' in pg
            assert len(pg['items']) <= 5, (pg['no'], len(pg['items']))
            if pg['layout'] not in ('cover', 'agenda', 'section'):
                assert pg['notes']['trace'], pg['no']
        assert p['summary']['untraced'] == [], p['summary']['untraced']
        assert 0 < p['summary']['slide_ratio'] <= 1.0
        assert p['summary']['chapters'] == 3
        assert any('比目标' in w for w in p['warnings']), p['warnings']
        md = (Path(td) / 'plan' / 'plan.md').read_text(encoding='utf-8')
        assert '## 待确认' in md and '| 01 | 封面 |' in md


def test_plan_dedup_short_specs_kept():
    """>= 40 字的长段落去重；短规格行重复出现是正常的，必须保留。"""
    with tempfile.TemporaryDirectory() as td:
        docx = build_docx.build(Path(td) / 'fx.docx')
        ingest(docx, Path(td) / 'ing')
        p = plan(Path(td) / 'ing' / 'content.json', Path(td) / 'plan')
        assert p['summary']['duplicates'] > 0 or p['summary']['skipped_sections'], p['summary']
        text = '\n'.join(page_text(pg) for pg in p['pages'])
        assert '设备台账两套' in text          # 短项目符号不得被误删


def test_plan_bigtable_split():
    with tempfile.TemporaryDirectory() as td:
        docx = build_docx.build_bigtable(Path(td) / 'big.docx', rows=12)
        ingest(docx, Path(td) / 'ing')
        p = plan(Path(td) / 'ing' / 'content.json', Path(td) / 'plan')
        tpages = [pg for pg in p['pages'] if pg.get('table')]
        assert len(tpages) >= 2, [pg['no'] for pg in p['pages']]
        seen = []
        for pg in tpages:
            rows = pg['table']['rows']
            assert rows[0] == ['指标', '基线', '目标'], rows[0]
            assert len(rows) <= 7, len(rows)
            seen += [r[0] for r in rows[1:]]
        assert seen == ['指标 %d' % i for i in range(1, 13)], seen


def test_plan_bilingual():
    with tempfile.TemporaryDirectory() as td:
        docx = build_docx.build_bilingual(Path(td) / 'bi.docx')
        ingest(docx, Path(td) / 'ing')
        p = plan(Path(td) / 'ing' / 'content.json', Path(td) / 'plan')
        assert p['summary']['lang'] == 'zh', p['summary']
        on_slide = '\n'.join(it['text'] for pg in p['pages'] for it in pg['items'])
        in_notes = '\n'.join(n for pg in p['pages'] for n in pg['notes']['dropped'])
        assert '数据链' in on_slide, on_slide[:200]
        assert 'traceable' in in_notes, in_notes[:200]
        assert 'traceable' not in on_slide


def test_plan_flat_outline():
    with tempfile.TemporaryDirectory() as td:
        docx = build_docx.build_flat(Path(td) / 'flat.docx')
        ingest(docx, Path(td) / 'ing')
        p = plan(Path(td) / 'ing' / 'content.json', Path(td) / 'plan')
        titles = [pg['title'] for pg in p['pages']]
        assert any('领先优势' in t for t in titles), titles
        assert any('补出' in w for w in p['warnings']), p['warnings']
        assert p['summary']['sections'] >= 3, p['summary']


def test_plan_keep_structure_and_relation():
    with tempfile.TemporaryDirectory() as td:
        docx = build_docx.build(Path(td) / 'fx.docx')
        ingest(docx, Path(td) / 'ing')
        p = plan(Path(td) / 'ing' / 'content.json', Path(td) / 'plan', '--keep-structure')
        assert p['params']['keep_structure'] is True, p['params']
        assert all(pg.get('relation') for pg in p['pages']), [pg.get('relation') for pg in p['pages']]
        assert not any('并入' in w for w in p['warnings']), p['warnings']
        md = (Path(td) / 'plan' / 'plan.md').read_text(encoding='utf-8')
        assert '| # | 版式 | 关系 | 标题 |' in md, md[:300]


def test_chart_block():
    from lxml import etree
    import doc_ingest
    xml = '''<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"
      xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><c:chart><c:plotArea>
      <c:barChart><c:ser>
      <c:tx><c:strRef><c:strCache><c:pt idx="0"><c:v>接入</c:v></c:pt></c:strCache></c:strRef></c:tx>
      <c:cat><c:strRef><c:strCache><c:pt idx="0"><c:v>A</c:v></c:pt>
      <c:pt idx="1"><c:v>B</c:v></c:pt></c:strCache></c:strRef></c:cat>
      <c:val><c:numRef><c:numCache><c:pt idx="0"><c:v>10</c:v></c:pt>
      <c:pt idx="1"><c:v>20</c:v></c:pt></c:numCache></c:numRef></c:val>
      </c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>'''.encode('utf-8')
    r = object.__new__(doc_ingest.Reader)
    r.rels = {'rId9': 'charts/chart1.xml'}
    r.pkg = type('P', (), {'xml': lambda self, name: etree.fromstring(xml)})()
    b = r._chart_block('rId9')
    assert b['chart']['categories'] == ['A', 'B'], b
    assert b['chart']['series'][0]['name'] == '接入', b['chart']
    assert b['chart']['series'][0]['values'] == ['10', '20'], b['chart']
    assert b['chart']['type'] == 'barChart'


def test_diagram_block():
    from lxml import etree
    import doc_ingest
    xml = '''<dgm:dataModel xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram"
      xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
      <dgm:ptLst><dgm:pt><dgm:t><a:p><a:r><a:t>感知层</a:t></a:r></a:p></dgm:t></dgm:pt>
      <dgm:pt><dgm:t><a:p><a:r><a:t>平台层</a:t></a:r></a:p></dgm:t></dgm:pt></dgm:ptLst>
      </dgm:dataModel>'''.encode('utf-8')
    r = object.__new__(doc_ingest.Reader)
    r.rels = {'rId8': 'diagrams/data1.xml'}
    r.pkg = type('P', (), {'xml': lambda self, name: etree.fromstring(xml)})()
    blocks = r._diagram_blocks('rId8')
    assert [b['text'] for b in blocks] == ['感知层', '平台层'], blocks


def main():
    check('ingest: 标题层级 / 中文编号 / 大纲树', test_ingest_structure)
    check('ingest: 列表 / 表格 / 图片 / 脚注 / 批注', test_ingest_lists_table_media)
    check('ingest: markdown 摘要', test_ingest_markdown)
    check('ingest: 无标题稿补结构', test_ingest_flat_salvage)
    check('ingest: 图表数据解析', test_chart_block)
    check('ingest: SmartArt 文本解析', test_diagram_block)
    check('plan: 版式 / 页数 / 备注 / 覆盖', test_plan_fixture)
    check('plan: 长段落去重但不误删短规格', test_plan_dedup_short_specs_kept)
    check('plan: 长表拆页且表头重复', test_plan_bigtable_split)
    check('plan: 中英对照只留主语言', test_plan_bilingual)
    check('plan: 无标题稿也能分页', test_plan_flat_outline)
    check('plan: 保留原结构 + 关系字段', test_plan_keep_structure_and_relation)
    print('\n%d passed, %d failed' % (passed, failed))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
