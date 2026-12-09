#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build a small but realistic .docx fixture without python-docx.

    python3 tests/fixtures/build_docx.py /tmp/fixture.docx

Covers the things the ingest layer has to survive: styled outline numbering,
bullet + decimal lists, a header-row table, an inline image with caption,
a footnote, a comment, a manual Chinese heading, and a prose-heavy section
that must be split across pages.
"""
import re
import sys
import zipfile
from pathlib import Path

PNG = bytes.fromhex(
    '89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489'
    '0000000d49444154789c6360f8cfc0000003010100e5a2f7d70000000049454e44ae426082'
)

NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')

CONTENT_TYPES = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Default Extension="png" ContentType="image/png"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>
<Override PartName="/word/footnotes.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"/>
<Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>
<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>
<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
</Types>'''

ROOT_RELS = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
</Relationships>'''

DOC_RELS = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>
<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes" Target="footnotes.xml"/>
<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" Target="comments.xml"/>
<Relationship Id="rId5" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>
<Relationship Id="rId10" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image1.png"/>
</Relationships>'''

STYLES = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/>
  <w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>
  <w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/>
  <w:pPr><w:outlineLvl w:val="1"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:basedOn w:val="Normal"/>
  <w:pPr><w:outlineLvl w:val="2"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Caption"><w:name w:val="caption"/><w:basedOn w:val="Normal"/></w:style>
</w:styles>'''

NUMBERING = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:abstractNum w:abstractNumId="10"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="•"/></w:lvl></w:abstractNum>
<w:abstractNum w:abstractNumId="20"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl></w:abstractNum>
<w:abstractNum w:abstractNumId="30"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="chineseCounting"/><w:lvlText w:val="第%1章"/></w:lvl></w:abstractNum>
<w:abstractNum w:abstractNumId="40"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1.%2"/></w:lvl><w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1.%2"/></w:lvl></w:abstractNum>
<w:num w:numId="1"><w:abstractNumId w:val="10"/></w:num>
<w:num w:numId="2"><w:abstractNumId w:val="20"/></w:num>
<w:num w:numId="3"><w:abstractNumId w:val="30"/></w:num>
<w:num w:numId="4"><w:abstractNumId w:val="40"/></w:num>
</w:numbering>'''

FOOTNOTES = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:footnote w:id="-1" w:type="separator"><w:p/></w:footnote>
<w:footnote w:id="2"><w:p><w:r><w:t>数据来源：2026 年上半年运营月报，统计口径为已接入设备。</w:t></w:r></w:p></w:footnote>
</w:footnotes>'''

COMMENTS = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:comment w:id="0" w:author="李工" w:date="2026-09-12T10:00:00Z"><w:p><w:r><w:t>这组数字要跟财务口径对一下。</w:t></w:r></w:p></w:comment>
</w:comments>'''

HEADER = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:p><w:r><w:t>XX 集团 · 数字化转型方案（内部讨论稿）</w:t></w:r></w:p>
</w:hdr>'''

CORE = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
 xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/"
 xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<dc:title>全域感知平台建设方案</dc:title>
<dc:creator>产品与解决方案部</dc:creator>
<dc:subject>平台建设与能力规划</dc:subject>
<dcterms:created xsi:type="dcterms:W3CDTF">2026-09-10T09:00:00Z</dcterms:created>
</cp:coreProperties>'''


def p(text, style=None, num=None, ilvl=0, bold=False, extra=''):
    ppr = '<w:pPr>'
    if style:
        ppr += '<w:pStyle w:val="%s"/>' % style
    if num:
        ppr += '<w:numPr><w:ilvl w:val="%d"/><w:numId w:val="%d"/></w:numPr>' % (ilvl, num)
    ppr += '</w:pPr>'
    rpr = '<w:rPr><w:b/></w:rPr>' if bold else ''
    return '<w:p>%s%s<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>%s</w:p>' % (
        ppr, extra, rpr, text, '')


def table(rows):
    out = ['<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/></w:tblPr>']
    for i, row in enumerate(rows):
        trpr = '<w:trPr><w:tblHeader/></w:trPr>' if i == 0 else ''
        out.append('<w:tr>%s%s</w:tr>' % (trpr, ''.join(
            '<w:tc><w:tcPr><w:tcW w:w="2400" w:type="dxa"/></w:tcPr><w:p><w:r><w:t>%s</w:t></w:r></w:p></w:tc>'
            % c for c in row)))
    out.append('</w:tbl>')
    return ''.join(out)


def image_para(rid='rId10'):
    return ('<w:p><w:pPr/><w:r><w:drawing>'
            '<wp:inline distT="0" distB="0" distL="0" distR="0">'
            '<wp:extent cx="3048000" cy="1714500"/>'
            '<wp:docPr id="1" name="Picture 1" descr="平台总体架构" />'
            '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:pic><pic:nvPicPr><pic:cNvPr id="1" name="arch.png"/><pic:cNvPicPr/></pic:nvPicPr>'
            '<pic:blipFill><a:blip r:embed="%s"/></pic:blipFill>'
            '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="3048000" cy="1714500"/></a:xfrm>'
            '<a:prstGeom prst="rect"/></pic:spPr></pic:pic>'
            '</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>' % rid)


def document():
    long_para = ('目前集团在用的感知设备分布在 12 个业务系统里，设备台账、告警规则和地图图层各自维护，'
                 '一次跨部门的事件处置平均要打开 4 个系统、人工核对 6 张表格，处置过程无法回溯。')
    filler = ('巡检人员每天要重复填写纸质记录，照片和定位分散在个人手机里，事后无法形成可复核的证据链，'
              '管理层看到的报表通常滞后 3 到 5 天，无法支撑当日的调度决策。')
    body = [
        p('全域感知平台建设方案', style='Title'),
        p('建设背景', style='Heading1', num=3),
        p(long_para),
        p('现状与痛点', style='Heading2', num=4),
        p('设备接入与数据治理之间缺少统一口径，导致三类问题反复出现：'),
        p('设备台账两套，编号对不上', num=1),
        p('告警规则分散在各系统，重复上报', num=1),
        p('地图图层不统一，坐标偏移', num=1),
        table([['指标', '现状', '目标'],
               ['接入设备', '1,240', '3,000'],
               ['日均事件', '412', '800'],
               ['平均处置时长', '96 分钟', '45 分钟']]),
        p('表 1 现状与目标指标对比', style='Caption'),
        p(filler + '（脚注口径见文末）', extra='<w:r><w:footnoteReference w:id="2"/></w:r>'),
        image_para(),
        p('图 1 平台总体架构', style='Caption'),
        p('以上数据需要财务复核。', extra='<w:commentRangeStart w:id="0"/>'
                              '<w:commentRangeEnd w:id="0"/>'
                              '<w:r><w:commentReference w:id="0"/></w:r>'),
        p('能力架构', style='Heading1', num=3),
        p('平台按“接入—治理—服务”三段组织能力，向下兼容存量设备，向上支撑业务应用。'),
        p('统一接入存量摄像头与无人机', num=2),
        p('建立设备与事件的统一数据模型', num=2),
        p('按角色开放能力与数据权限', num=2),
        p('分层设计', style='Heading2', num=4),
    ]
    body += [p(filler) for _ in range(8)]
    body += [
        p('三、总结与下一步', style='Heading1'),
        p('先在两个园区试点，再向全集团推广', num=1),
        p('用三个月完成存量设备接入', num=1),
        p('以事件闭环率作为验收指标', num=1),
    ]
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document %s><w:body>%s<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr>'
            '</w:body></w:document>' % (NS, ''.join(body)))


def _pack(path, body, core=CORE, styles=STYLES):
    path = Path(path)
    inner = re.sub(r'^<\?xml[^>]*\?>\s*', '', ''.join(body))
    inner = re.sub(r'^<w:document[^>]*>', '', inner)
    inner = re.sub(r'</w:document>$', '', inner)
    inner = re.sub(r'<w:body>|</w:body>|<w:sectPr>.*?</w:sectPr>', '', inner, flags=re.S)
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document %s><w:body>%s<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr>'
           '</w:body></w:document>' % (NS, inner))
    with zipfile.ZipFile(str(path), 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', CONTENT_TYPES)
        z.writestr('_rels/.rels', ROOT_RELS)
        z.writestr('word/document.xml', doc)
        z.writestr('word/_rels/document.xml.rels', DOC_RELS)
        z.writestr('word/styles.xml', styles)
        z.writestr('word/numbering.xml', NUMBERING)
        z.writestr('word/footnotes.xml', FOOTNOTES)
        z.writestr('word/comments.xml', COMMENTS)
        z.writestr('word/header1.xml', HEADER)
        z.writestr('word/media/image1.png', PNG)
        z.writestr('docProps/core.xml', core)
    return path


CORE_EMPTY = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
 xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title></dc:title></cp:coreProperties>'''


def build(path):
    return _pack(path, document())


def build_bigtable(path, rows=12):
    """20 行以内的长表：分页层应拆成多页并每页重复表头。"""
    data = [['指标', '基线', '目标']] + [['指标 %d' % i, str(i * 10), str(i * 12)] for i in range(1, rows + 1)]
    body = [p('经营指标', style='Heading1'), p('下表为年度经营指标，共 %d 行。' % rows), table(data)]
    return _pack(path, body)


def build_bilingual(path):
    """中英对照：分页时只留全文主语言，另一种进备注。"""
    zh = '平台把设备、事件和地图放在同一条数据链上，处置过程全程留痕，事后可以逐条复核。'
    en = ('The platform keeps devices, events and maps on one data chain, '
          'so every step of an incident is traceable and auditable afterwards.')
    body = [
        p('双语方案说明', style='Title'),
        p('建设思路', style='Heading1'),
        p(zh), p(en), p(zh.replace('平台', '系统')), p(en.replace('platform', 'system')),
        p('阶段目标', style='Heading1'),
        p('第一阶段完成试点接入', num=1), p('第二阶段向全集团推广', num=1),
        p('First phase: pilot integration', num=1),
    ]
    return _pack(path, body, core=CORE_EMPTY)


def build_flat(path):
    """没有任何标题样式：靠短行补结构。"""
    para = ('巡检人员每天要重复填写纸质记录，照片和定位分散在个人手机里，事后无法形成可复核的证据链，'
            '管理层看到的报表通常滞后三到五天，无法支撑当日的调度决策。')
    body = [
        p(para), p(para.replace('巡检人员', '调度人员')), p(para.replace('管理层', '值班长')),
        p('公司简介'), p(para), p(para.replace('纸质记录', '电子记录')),
        p('领先优势'), p(para), p(para.replace('调度决策', '排班计划')),
        p('发展历程'), p(para), p(para.replace('个人手机', '作业终端')),
        p('产品中心'), p(para), p(para.replace('三到五天', '两天')),
        p(para.replace('巡检人员', '运维人员')),
    ]
    return _pack(path, body, core=CORE_EMPTY)


if __name__ == '__main__':
    out = build(sys.argv[1] if len(sys.argv) > 1 else '/tmp/doc_pipeline_fixture.docx')
    print(out)
