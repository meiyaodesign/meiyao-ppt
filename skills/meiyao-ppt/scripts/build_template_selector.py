# -*- coding: utf-8 -*-
"""Import PPTX templates, render covers, and build the local selector."""
import argparse
import concurrent.futures
import datetime
import json
import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageOps
from pptx import Presentation

from platform_compat import find_assets_dir

SKILL = Path(__file__).resolve().parents[1]
TEMPLATES = find_assets_dir(SKILL) / 'templates'
DECKS = TEMPLATES / 'decks'
COVERS = TEMPLATES / 'covers'
CATALOG = TEMPLATES / 'catalog.json'
CONFIG = TEMPLATES / 'config.json'
INDEX = TEMPLATES / 'index.html'

CATEGORIES = ['商务汇报', '品牌展示', '项目提案', '研究分享', '教学培训', '创意活动']

CURATED = [
    ('企业画册公司介绍PPT.pptx', '都市红 · 企业画册', '品牌展示', ['红白', '城市', '企业介绍'], '红色几何与城市影像，适合公司介绍和品牌画册。'),
    ('克莱因蓝清爽季度工作总结汇报.pptx', '克莱因蓝 · 季度答卷', '商务汇报', ['克莱因蓝', '清爽', '季度总结'], '高明度蓝色与留白，适合季度复盘和工作汇报。'),
    ('克莱因蓝简约风年中总结汇报工作计划模板.pptx', '克莱因蓝 · 年中计划', '商务汇报', ['克莱因蓝', '简约', '年中计划'], '简洁蓝色系统，兼顾半年总结与下一阶段计划。'),
    ('公司介绍企业宣传PPT.pptx', '印象蓝 · 企业名片', '品牌展示', ['蓝色', '企业宣传', '公司介绍'], '稳重蓝色视觉，适合企业宣传与公司介绍。'),
    ('商务风红色营销活动策划.pptx', '赤红 · 营销提案', '项目提案', ['红色', '营销', '活动策划'], '红色商务语言，适合营销活动与策划提案。'),
    ('大海商务梦想企业宣传PPT.pptx', '海蓝 · 企业梦想', '品牌展示', ['大海', '商务', '企业宣传'], '海洋意象与商务排版，适合愿景和企业宣传。'),
    ('弥散光简约风工作计划总结汇报.pptx', '弥散光 · 工作计划', '商务汇报', ['弥散光', '简约', '工作计划'], '柔和弥散光与清晰栅格，适合计划与总结。'),
    ('旅游行业产品介绍推广策划宣传.pptx', '远行 · 旅游推广', '项目提案', ['旅游', '推广', '产品介绍'], '旅行场景与产品叙事，适合旅游推广策划。'),
    ('日式浮世绘风格工作汇报PPT模板.pptx', '浮世绘 · 工作手帐', '研究分享', ['日式', '浮世绘', '工作汇报'], '日式版画气质，适合文化主题分享与汇报。'),
    ('梵高喜爱的颜色墨绿色中国风模板.pptx', '墨绿 · 东方叙事', '品牌展示', ['墨绿', '中国风', '艺术'], '墨绿与东方艺术纹理，适合文化品牌与故事叙述。'),
    ('植物自然元素通用演示模板.pptx', '植境 · 自然演示', '教学培训', ['植物', '自然', '通用演示'], '植物元素与自然色调，适合课程和主题演示。'),
    ('橙黄扁平风年终总结模板.pptx', '橙黄 · 年终复盘', '商务汇报', ['橙黄', '扁平', '年终总结'], '明快扁平配色，适合年终复盘与成果展示。'),
    ('毛玻璃风工作总结汇报PPT模板.pptx', '毛玻璃 · 工作总结', '商务汇报', ['毛玻璃', '工作总结', '现代'], '半透明层次与现代卡片，适合工作总结汇报。'),
    ('深色海洋自然元素通用演示模板.pptx', '深海 · 自然演示', '教学培训', ['深色', '海洋', '自然元素'], '深海色彩与自然元素，适合沉浸式主题演示。'),
    ('深色自然元素通用演示模板.pptx', '夜林 · 自然演示', '教学培训', ['深色', '自然', '通用演示'], '深色自然氛围，适合讲座、课程和主题分享。'),
    ('电力电网工作汇报PPT.pptx', '电网 · 工程汇报', '商务汇报', ['电力', '电网', '工程汇报'], '电力行业视觉与工程信息组织，适合专业汇报。'),
    ('简约大气市场营销产品分析用户调研报告.pptx', '洞察 · 市场研究', '研究分享', ['市场研究', '用户调研', '产品分析'], '理性简约版式，适合市场、用户与产品研究。'),
    ('简约部门年终工作总结汇报模板.pptx', '白简 · 部门总结', '商务汇报', ['白色', '简约', '部门总结'], '克制白色版式，适合部门年终工作总结。'),
    ('红色商务教育行业年中工作总结汇报PPT模板.pptx', '绛红 · 教育半年报', '商务汇报', ['红色', '教育', '半年总结'], '红色商务基调，适合教育机构半年工作汇报。'),
    ('红色商务风工作总结汇报通用PPT模板.pptx', '红简 · 工作汇报', '商务汇报', ['红色', '商务', '工作汇报'], '通用红色商务系统，适合正式工作总结。'),
    ('红色大气公司宣传介绍PPT.pptx', '红章 · 公司介绍', '品牌展示', ['红色', '大气', '公司介绍'], '红色品牌画面，适合公司宣传与形象介绍。'),
    ('绿色扁平风生态农业ppt模板.pptx', '青野 · 生态农业', '项目提案', ['绿色', '生态农业', '扁平'], '清新绿色与农业意象，适合生态农业项目提案。'),
    ('能源行业商务风工作计划PPT模板.pptx', '新能 · 能源计划', '商务汇报', ['能源', '商务', '工作计划'], '能源行业商务视觉，适合工作计划与汇报。'),
    ('蓝色商务风产品发布会PPT模板.pptx', '深蓝 · 产品发布', '创意活动', ['蓝色', '产品发布会', '商务'], '深蓝舞台感，适合产品发布与品牌活动。'),
    ('蓝色商务风企业文化宣传手册PPT模板.pptx', '蓝册 · 文化手册', '品牌展示', ['蓝色', '企业文化', '宣传手册'], '蓝色画册语言，适合企业文化与宣传手册。'),
    ('蓝色商务风工作总结计划PPT.pptx', '商务蓝 · 工作总结', '商务汇报', ['蓝色', '商务', '工作总结'], '稳健商务蓝，适合工作总结与计划汇报。'),
    ('蓝色科技风产品发布会通用PPT模板.pptx', '科技蓝 · 发布现场', '创意活动', ['科技', '蓝色', '产品发布'], '科技蓝与发布氛围，适合新品发布和路演。'),
    ('蓝色科技风商业计划书PPT模板.pptx', '科技蓝 · 商业计划', '项目提案', ['科技', '商业计划书', '蓝色'], '科技蓝商业叙事，适合融资与商业计划。'),
    ('蓝色简约毛玻璃ios风年中总结汇报PPT.pptx', '雾蓝 · 半年总结', '商务汇报', ['雾蓝', '毛玻璃', '半年总结'], '轻盈雾蓝与毛玻璃层次，适合年中总结。'),
    ('蓝色简约风企业市场营销培训PPT模板.pptx', '蓝简 · 营销培训', '教学培训', ['蓝色', '简约', '营销培训'], '清爽蓝色培训版式，适合企业营销课程。'),
    ('蓝色简约风通用企业融资招标书PPT模板.pptx', '蓝简 · 融资招标', '项目提案', ['蓝色', '融资', '招标'], '简洁蓝色商务系统，适合融资与招标文件。'),
    ('青黄色简约风年终总结汇报PPT模板.pptx', '青黄 · 年终总结', '商务汇报', ['青黄色', '简约', '年终总结'], '青黄双色与简约构图，适合年终总结汇报。'),
    ('高端商务风商业计划书PPT模板.pptx', '黑金 · 商业计划', '项目提案', ['黑色', '金色', '商业计划书'], '黑金高端商务语言，适合融资与战略提案。'),
    ('黑色简约风通用营销策划演示模板.pptx', '墨黑 · 营销策划', '项目提案', ['黑色', '简约', '营销策划'], '克制黑色视觉，适合营销策划与方案演示。'),
    ('黑色自然元素通用演示模板.pptx', '黑自然 · 通用演示', '教学培训', ['黑色', '自然元素', '通用'], '深色自然纹理，适合通用演示与主题讲座。'),
    ('龟背竹自然元素通用演示模板.pptx', '龟背竹 · 自然讲义', '教学培训', ['龟背竹', '自然', '讲义'], '热带植物与自然色彩，适合课程和主题讲义。'),
]


def aspect_ratio(width, height):
    ratio = float(width) / float(height)
    for label, target in [('16:9', 16 / 9), ('4:3', 4 / 3), ('3:2', 3 / 2)]:
        if abs(ratio - target) < 0.01:
            return label
    divisor = math.gcd(int(width), int(height))
    return '%d:%d' % (width // divisor, height // divisor)


def inspect_deck(path):
    prs = Presentation(str(path))
    layouts = list(prs.slide_layouts)
    def visual_score(layout):
        visual = sum(1 for shape in layout.shapes if not getattr(shape, 'is_placeholder', False))
        pictures = sum(1 for shape in layout.shapes if 'PICTURE' in str(shape.shape_type))
        return visual + pictures * 2
    def blockers(layout):
        count = 0
        for shape in layout.shapes:
            try:
                if (shape.left <= prs.slide_width * 0.02 and shape.top <= prs.slide_height * 0.02
                        and shape.width >= prs.slide_width * 0.96 and shape.height >= prs.slide_height * 0.96):
                    count += 1
            except Exception:
                pass
        return count
    recommended = max(layouts, key=lambda layout: (
        visual_score(layout), -len(layout.placeholders), -blockers(layout)))
    return {
        'slide_count': len(prs.slides),
        'aspect_ratio': aspect_ratio(prs.slide_width, prs.slide_height),
        'recommended_layout': recommended.name,
        'size_bytes': path.stat().st_size,
    }


def quicklook_cover(path, out):
    with tempfile.TemporaryDirectory(prefix='meiyao-cover-') as td:
        subprocess.run(['qlmanage', '-t', '-s', '1600', '-o', td, str(path)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=True, timeout=180)
        pngs = list(Path(td).glob('*.png'))
        if not pngs:
            raise RuntimeError('Quick Look 未生成封面：%s' % path.name)
        with Image.open(pngs[0]) as image:
            image = image.convert('RGB')
            fitted = ImageOps.fit(image, (1200, 675), method=Image.Resampling.LANCZOS)
            fitted.save(out, 'WEBP', quality=88, method=6)


def libreoffice_cover(path, out):
    from real_render import find_soffice
    from font_support import libreoffice_env
    office = find_soffice()
    if not office:
        raise RuntimeError('没有 qlmanage 或 LibreOffice，无法生成封面：%s' % path.name)
    import fitz
    with tempfile.TemporaryDirectory(prefix='meiyao-cover-') as td:
        subprocess.run([office, '-env:UserInstallation=' + (Path(td) / 'profile').as_uri(),
                        '--headless', '--convert-to',
                        'pdf:impress_pdf_Export:{"ExportHiddenSlides":{"type":"boolean","value":"true"}}',
                        '--outdir', td, str(path)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=True, timeout=90, env=libreoffice_env())
        pdfs = list(Path(td).glob('*.pdf'))
        if not pdfs:
            raise RuntimeError('LibreOffice 未生成 PDF：%s' % path.name)
        doc = fitz.open(pdfs[0])
        pix = doc[0].get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
        with Image.frombytes('RGB', (pix.width, pix.height), pix.samples) as image:
            fitted = ImageOps.fit(image, (1200, 675), method=Image.Resampling.LANCZOS)
            fitted.save(out, 'WEBP', quality=88, method=6)


def make_cover(path, out, refresh=False):
    if out.exists() and out.stat().st_mtime >= path.stat().st_mtime and not refresh:
        return
    if shutil.which('qlmanage'):
        quicklook_cover(path, out)
    else:
        libreoffice_cover(path, out)


def build_catalog(jobs=1, refresh=False):
    existing = json.loads(CATALOG.read_text()) if CATALOG.exists() else {}
    previews = {row['id']: row.get('preview') for row in existing.get('templates', [])}
    DECKS.mkdir(parents=True, exist_ok=True)
    COVERS.mkdir(parents=True, exist_ok=True)
    missing = [name for name, *_ in CURATED if not (DECKS / name).exists()]
    if missing:
        raise SystemExit('缺少模板：' + '、'.join(missing))

    def one(item):
        index, (filename, name, category, tags, description) = item
        template_id = 't%02d' % (index + 1)
        deck = DECKS / filename
        cover = COVERS / (template_id + '.webp')
        make_cover(deck, cover, refresh)
        meta = inspect_deck(deck)
        result = {
            'id': template_id,
            'name': name,
            'original_name': filename,
            'category': category,
            'tags': tags,
            'description': description,
            'path': 'decks/' + filename,
            'cover': 'covers/' + cover.name,
            'slide_count': meta['slide_count'],
            'aspect_ratio': meta['aspect_ratio'],
            'recommended_layout': meta['recommended_layout'],
            'size_bytes': meta['size_bytes'],
            'editable': True,
        }
        preview = previews.get(template_id)
        if preview:
            import hashlib
            if preview.get('source_sha256') == hashlib.sha256(deck.read_bytes()).hexdigest():
                result['preview'] = preview
        return result

    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        templates = list(pool.map(one, enumerate(CURATED)))
    catalog = {
        'version': 1,
        'generated_at': datetime.date.today().isoformat(),
        'title': '美曜 PPT 模板库',
        'count': len(templates),
        'categories': CATEGORIES,
        'templates': templates,
    }
    CATALOG.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return catalog


def inject_catalog(catalog):
    if not INDEX.exists():
        raise SystemExit('缺少选择器页面：%s' % INDEX)
    html = INDEX.read_text(encoding='utf-8')
    payload = json.dumps(catalog, ensure_ascii=False).replace('</', '<\\/')
    pattern = r'(<script id="catalog-data" type="application/json">)(.*?)(</script>)'
    updated, count = re.subn(pattern, lambda m: m.group(1) + payload + m.group(3),
                             html, count=1, flags=re.S)
    if count != 1:
        raise SystemExit('index.html 缺少 catalog-data 脚本块')
    INDEX.write_text(updated, encoding='utf-8')


def check():
    catalog = json.loads(CATALOG.read_text(encoding='utf-8'))
    config = json.loads(CONFIG.read_text(encoding='utf-8'))
    assert config['template_count'] == catalog['count'] == 36 == len(catalog['templates'])
    assert config['entry_mode'] == 'optional'
    assert config['platform_label'].strip()
    assert len({t['id'] for t in catalog['templates']}) == 36
    assert len({t['name'] for t in catalog['templates']}) == 36
    for item in catalog['templates']:
        assert (TEMPLATES / item['path']).is_file(), item['path']
        assert (TEMPLATES / item['cover']).is_file(), item['cover']
        assert item['category'] in CATEGORIES
        assert item['editable'] is True
        if item.get('preview'):
            import hashlib
            preview = item['preview']
            assert preview['source_sha256'] == hashlib.sha256((TEMPLATES/item['path']).read_bytes()).hexdigest(), '模板已变更，请重新生成整套预览：' + item['id']
            assert len(preview['pages']) == item['slide_count'], item['id']
            for index, page in enumerate(preview['pages'], 1):
                assert page['no'] == index and (TEMPLATES/page['src']).is_file(), page
    html = INDEX.read_text(encoding='utf-8')
    assert '__CATALOG__' not in html
    assert '美曜 PPT 模板库' in html
    print('PASS: 36 templates, 36 covers, unique names, valid catalog and selector')


def main(argv=None):
    ap = argparse.ArgumentParser(description='build the bundled PPT template selector')
    ap.add_argument('--refresh-covers', action='store_true')
    ap.add_argument('--jobs', type=int, default=3)
    ap.add_argument('--check', action='store_true')
    args = ap.parse_args(argv)
    if args.check:
        check()
        return 0
    catalog = build_catalog(args.jobs, args.refresh_covers)
    inject_catalog(catalog)
    check()
    print('selector -> %s' % INDEX)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
