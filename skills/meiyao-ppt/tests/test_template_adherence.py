#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'
TEMPLATES = ROOT / 'assets' / 'templates'
sys.path.insert(0, str(SCRIPTS))
from gate import final_template_adherence_issues


def run(*args, expect=0):
    result = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True)
    assert result.returncode == expect, (result.returncode, result.stdout, result.stderr)
    return result


def test_adapted_modules_are_not_blanket_skipped():
    from map_template_pages import map_pages
    from render_plan import Renderer
    from test_template_modules import fixture
    import check_template

    page, _slide, profile = fixture(3)
    plan = {'source': {'file': 'fixture.md'}, 'pages': [page]}
    page_map = map_pages(plan, profile)
    renderer = Renderer(plan, template_profile=profile, template_page_map=page_map)
    with tempfile.TemporaryDirectory() as td:
        renderer.out = renderer.slides_dir = Path(td)
        renderer.template_assets_dir = Path(td)
        html = Path(td) / '01.html'
        doc = renderer.render_page(page)
        html.write_text(doc, encoding='utf-8')
        rows = {row['page_no']: row for row in page_map['pages']}
        issues, _ = check_template.template_slot_issues([html], rows, profile, '', 16)
        assert issues == [], issues

        missing_module = re.sub(r'<div class="tpl-text" data-template-slot="[^"]+__module_3"[^>]*>.*?</div>',
                                '', doc)
        html.write_text(missing_module, encoding='utf-8')
        issues, _ = check_template.template_slot_issues([html], rows, profile, '', 16)
        assert any('适配模块不完整' in issue for issue in issues), issues

        enlarged, count = re.subn(r'(data-template-slot="h0__module_1"[^>]*font-size:)[\d.]+px',
                                  r'\g<1>999px', doc, count=1)
        assert count == 1
        html.write_text(enlarged, encoding='utf-8')
        issues, _ = check_template.template_slot_issues([html], rows, profile, '', 16)
        assert any('字号' in issue and '超过模板' in issue for issue in issues), issues


def test_template_custom_shell_pages_and_ratio_guard():
    catalog = json.loads((TEMPLATES / 'catalog.json').read_text(encoding='utf-8'))
    item = catalog['templates'][0]
    with tempfile.TemporaryDirectory() as td:
        deck = Path(td) / 'deck'
        (deck / 'plan').mkdir(parents=True)
        (deck / 'build').mkdir()
        template = TEMPLATES / item['path']
        run(SCRIPTS / 'pptx_template.py', template, '--out', deck / 'template')
        lock = json.loads((deck / 'template' / 'template-lock.json').read_text(encoding='utf-8'))
        selection = {
            'mode': 'template', 'workflow': 'one-version', 'skip_direction_comparison': True,
            'image_generation': 'ask',
            'template': {
                'id': item['id'], 'name': item['name'], 'category': item['category'],
                'path': 'assets/templates/' + item['path'],
                'recommended_layout': lock['recommended_layout'],
                'slide_count': item['slide_count'], 'aspect_ratio': item['aspect_ratio'],
            },
        }
        (deck / 'template-selection.json').write_text(json.dumps(selection, ensure_ascii=False), encoding='utf-8')
        # 5-page deck with 1 registered template_custom page (20% <= 40%)
        plan = {'source': {'file': 'fixture.md'}, 'pages': [
            {'no': 1, 'layout': 'cover', 'title': '封面', 'lead': '导语', 'items': []},
            {'no': 2, 'layout': 'bullets', 'title': '要点一', 'items': [{'text': '条1'}, {'text': '条2'}]},
            {'no': 3, 'layout': 'bullets', 'title': '要点二', 'items': [{'text': '条3'}, {'text': '条4'}]},
            {'no': 4, 'layout': 'bullets', 'title': '要点三', 'items': [{'text': '条5'}, {'text': '条6'}]},
            {'no': 5, 'layout': 'matrix', 'title': '八大能力矩阵', 'items': [{'name': f'项{i}', 'text': '说明'} for i in range(1, 9)],
             'template_custom': True, 'template_custom_reason': '模板无 8 格矩阵页型，保留模板壳自绘内容区'},
        ]}
        (deck / 'plan' / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        run(SCRIPTS / 'map_template_pages.py', deck / 'plan' / 'plan.json',
            '--template', deck / 'template' / 'template.json')
        page_map = json.loads((deck / 'template' / 'page-map.json').read_text(encoding='utf-8'))
        assert page_map['status'] == 'mapped'
        assert page_map['custom_pages'] == [5] and page_map['custom_ratio'] == 0.2

        # Render pages 1..4 normally and hand-author page 5 as a template-shell custom page
        src = deck / 'representative'
        run(SCRIPTS / 'render_plan.py', deck / 'plan' / 'plan.json', '--out', src,
            '--only', '1,2', '--template', deck / 'template' / 'template.json')
        custom_html = (
            '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            f'<meta name="template-profile" content="{lock["source_sha256"]}">'
            '<link rel="stylesheet" href="style.css"></head><body>'
            '<section class="stage" data-plan-no="5" data-template-custom="true">'
            '<div style="position:absolute;left:80px;top:60px;font-size:36px">八大能力矩阵</div>'
            '</section></body></html>'
        )
        (src / '05.html').write_text(custom_html, encoding='utf-8')
        pptx = deck / 'build' / 'rep-custom.pptx'
        run(SCRIPTS / 'build_deck.py', '--src', src, '--out', pptx,
            '--template', template, '--template-lock', deck / 'template' / 'template-lock.json',
            '--on-unsupported', 'degrade', '--jobs', '2')
        run(SCRIPTS / 'check_template.py', '--deck', deck, '--src', src, '--pptx', pptx,
            '--visual-note', '测试：模板壳自绘页已目检', '--out-json', deck / 'build' / 'custom-adh.json',
            '--out-md', deck / 'build' / 'custom-adh.md')
        adh = json.loads((deck / 'build' / 'custom-adh.json').read_text(encoding='utf-8'))
        assert adh['status'] == 'passed', adh['issues']
        assert len(adh.get('template_custom_pages') or []) == 1

        # Anti-abuse 1: unregistered page claiming data-template-custom="true" must be rejected
        (src / '05.html').write_text(custom_html.replace('data-plan-no="5"', 'data-plan-no="2"'), encoding='utf-8')
        run(SCRIPTS / 'build_deck.py', '--src', src, '--out', deck / 'build' / 'bad.pptx',
            '--template', template, '--template-lock', deck / 'template' / 'template-lock.json',
            '--on-unsupported', 'degrade', '--jobs', '1', expect=1)

        # Anti-abuse 2: >40% template_custom ratio (3/5 = 60%) must be rejected by map_template_pages
        for idx in (2, 3):
            plan['pages'][idx]['template_custom'] = True
            plan['pages'][idx]['template_custom_reason'] = '测试超比例'
        (deck / 'plan' / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        run(SCRIPTS / 'map_template_pages.py', deck / 'plan' / 'plan.json',
            '--template', deck / 'template' / 'template.json', expect=1)
        bad_map = json.loads((deck / 'template' / 'page-map.json').read_text(encoding='utf-8'))
        assert bad_map['status'] == 'needs-custom' and bad_map.get('ratio_issues')


def main():
    test_adapted_modules_are_not_blanket_skipped()
    test_template_custom_shell_pages_and_ratio_guard()
    catalog = json.loads((TEMPLATES / 'catalog.json').read_text(encoding='utf-8'))
    item = catalog['templates'][0]
    with tempfile.TemporaryDirectory() as td:
        deck = Path(td) / 'deck'
        (deck / 'plan').mkdir(parents=True)
        (deck / 'build').mkdir()
        plan = {'source': {'file': 'fixture.md'}, 'pages': [
            {'no': 1, 'layout': 'cover', 'title': '模板遵循测试', 'lead': '封面导语', 'items': []},
            {'no': 2, 'layout': 'bullets', 'title': '内容页', 'lead': '内容页导语',
             'items': [{'text': '第%d条' % index} for index in range(1, 6)]},
        ]}
        (deck / 'plan' / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        selection = {
            'mode': 'template', 'workflow': 'one-version', 'skip_direction_comparison': True,
            'image_generation': 'ask',
            'template': {
                'id': item['id'], 'name': item['name'], 'category': item['category'],
                'path': 'assets/templates/' + item['path'],
                'recommended_layout': item['recommended_layout'],
                'slide_count': item['slide_count'], 'aspect_ratio': item['aspect_ratio'],
            },
        }
        (deck / 'template-selection.json').write_text(json.dumps(selection, ensure_ascii=False), encoding='utf-8')
        template = TEMPLATES / item['path']
        run(SCRIPTS / 'pptx_template.py', template, '--out', deck / 'template')
        profile = json.loads((deck / 'template' / 'template.json').read_text(encoding='utf-8'))
        assert isinstance(profile['theme'].get('fills'), list) and profile['theme']['fills']
        assert profile['slide_size']['design_space']['width'] == 1600
        assert all(slide.get('page_kind') in ('cover', 'section', 'table', 'chart',
                                              'image', 'cards', 'bullets', 'closing')
                   for slide in profile['slides'])
        lock = json.loads((deck / 'template' / 'template-lock.json').read_text(encoding='utf-8'))
        selection['template']['recommended_layout'] = lock['recommended_layout']
        (deck / 'template-selection.json').write_text(json.dumps(selection, ensure_ascii=False), encoding='utf-8')
        run(SCRIPTS / 'map_template_pages.py', deck / 'plan' / 'plan.json',
            '--template', deck / 'template' / 'template.json')
        page_map = json.loads((deck / 'template' / 'page-map.json').read_text(encoding='utf-8'))
        assert page_map['status'] == 'mapped'
        assert isinstance(page_map.get('weak_pages'), list)
        assert all('kind_match' in row and row.get('confidence') in ('strong', 'weak', 'n/a')
                   for row in page_map['pages'])
        assert len({row['template_slide'] for row in page_map['pages']}) == 2

        src = deck / 'representative'
        run(SCRIPTS / 'render_plan.py', deck / 'plan' / 'plan.json', '--out', src,
            '--template', deck / 'template' / 'template.json')
        css = (src / 'style.css').read_text(encoding='utf-8')
        assert 'template-profile: strict' in css
        assert lock['source_sha256'] in (src / '01.html').read_text(encoding='utf-8')
        assert 'data-template-slide=' in (src / '01.html').read_text(encoding='utf-8')
        assert 'data-template-slot=' in (src / '01.html').read_text(encoding='utf-8')

        missing_template = deck / 'build' / 'missing-template.pptx'
        result = run(SCRIPTS / 'build_deck.py', '--src', src, '--out', missing_template,
                     '--on-unsupported', 'degrade', '--jobs', '1', expect=1)
        assert '--template' in result.stderr
        assert not missing_template.exists()

        pptx = deck / 'build' / 'representative.pptx'
        run(SCRIPTS / 'build_deck.py', '--src', src, '--out', pptx,
            '--template', template, '--template-lock', deck / 'template' / 'template-lock.json',
            '--on-unsupported', 'degrade', '--jobs', '1')
        run(SCRIPTS / 'check_template.py', '--deck', deck, '--src', src, '--pptx', pptx,
            '--visual-note', '测试：模板参考页与代表页已并排检查', '--out-json',
            deck / 'build' / 'template-adherence.json', '--out-md',
            deck / 'build' / 'template-adherence.md')
        report = json.loads((deck / 'build' / 'template-adherence.json').read_text(encoding='utf-8'))
        assert report['status'] == 'passed', report['issues']
        assert report['task_type'] == 'generate'
        check_names = {item['name'] for item in report['checks']}
        assert '模板槽位几何与字号' in check_names
        assert '实际锁定版式装饰形状/颜色/透明度保留' in check_names
        assert '实际版式装饰未被整幅图覆盖' in check_names
        assert report['decor_layout'] == lock['recommended_layout']

        first_page = src / '01.html'
        original_page = first_page.read_text(encoding='utf-8')
        first_page.write_text(original_page.replace('data-template-slot="t1"',
                                                    'data-template-slot="removed"', 1),
                              encoding='utf-8')
        result = run(SCRIPTS / 'check_template.py', '--deck', deck, '--src', src, '--pptx', pptx,
                     '--visual-note', '测试', '--hand-authored-reason', '理由不能绕过缺槽位',
                     '--out-json', deck / 'build' / 'missing-slot.json',
                     '--out-md', deck / 'build' / 'missing-slot.md', expect=1)
        missing_report = json.loads((deck / 'build' / 'missing-slot.json').read_text(encoding='utf-8'))
        assert any('缺少模板槽位 t1' in issue for issue in missing_report['issues'])
        assert '模板槽位几何与字号' in result.stdout

        first_page.write_text(original_page, encoding='utf-8')
        enlarged, count = re.subn(r'(data-template-slot="t1"[^>]*font-size:)[\d.]+px',
                                  r'\g<1>9999px', original_page, count=1)
        assert count == 1
        first_page.write_text(enlarged, encoding='utf-8')
        run(SCRIPTS / 'check_template.py', '--deck', deck, '--src', src, '--pptx', pptx,
            '--visual-note', '测试', '--out-json', deck / 'build' / 'large-font.json',
            '--out-md', deck / 'build' / 'large-font.md', expect=1)
        font_report = json.loads((deck / 'build' / 'large-font.json').read_text(encoding='utf-8'))
        assert any('字号' in issue and '超过模板' in issue for issue in font_report['issues'])

        first_page.write_text(original_page, encoding='utf-8')
        no_font, count = re.subn(r'(data-template-slot="t1"[^>]*)font-size:',
                                 r'\1font-unknown:', original_page, count=1)
        assert count == 1
        first_page.write_text(no_font, encoding='utf-8')
        run(SCRIPTS / 'check_template.py', '--deck', deck, '--src', src, '--pptx', pptx,
            '--visual-note', '测试', '--out-json', deck / 'build' / 'missing-font.json',
            '--out-md', deck / 'build' / 'missing-font.md', expect=1)
        font_report = json.loads((deck / 'build' / 'missing-font.json').read_text(encoding='utf-8'))
        assert any('缺少有效 font-size' in issue for issue in font_report['issues'])
        first_page.write_text(original_page, encoding='utf-8')

        assert any('缺少最终全套模板遵循度检查' in issue
                   for issue in final_template_adherence_issues(deck))
        slides = deck / 'slides'
        shutil.copytree(src, slides, ignore=shutil.ignore_patterns('_build', '_cache'))
        run(SCRIPTS / 'check_template.py', '--deck', deck, '--src', slides, '--pptx', pptx,
            '--final', '--visual-note', '测试：最终全套与模板参考页已并排检查')
        final_report = json.loads((deck / 'build' / 'final-template-adherence.json').read_text(encoding='utf-8'))
        assert final_report['status'] == 'passed' and final_report['scope'] == 'final'
        assert final_template_adherence_issues(deck) == []

        (src / 'style.css').write_text('.stage{background:#fff}', encoding='utf-8')
        run(SCRIPTS / 'check_template.py', '--deck', deck, '--src', src, '--pptx', pptx,
            '--visual-note', '测试', '--out-json', deck / 'build' / 'bad.json',
            '--out-md', deck / 'build' / 'bad.md', expect=1)

        plan['pages'].append({'no': 3, 'layout': 'table', 'title': '无对应表格位',
                              'items': [], 'table': {'rows': [['A', 'B'], ['1', '2']]}})
        (deck / 'plan' / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
        run(SCRIPTS / 'map_template_pages.py', deck / 'plan' / 'plan.json',
            '--template', deck / 'template' / 'template.json', expect=1)
        assert json.loads((deck / 'template' / 'page-map.json').read_text(encoding='utf-8'))['status'] == 'needs-custom'

        slides_css = slides / 'style.css'
        original_css = slides_css.read_text(encoding='utf-8')
        slides_css.write_text(original_css + '\n/* drift */', encoding='utf-8')
        assert any('slides 已变化' in issue for issue in final_template_adherence_issues(deck))
        slides_css.write_text(original_css, encoding='utf-8')
        assert final_template_adherence_issues(deck) == []

        with pptx.open('ab') as f:
            f.write(b'x')
        assert any('PPTX 已变化' in issue for issue in final_template_adherence_issues(deck))
    print('PASS: strict template profile, CSS, layout, master, slot/font blocking, adapted modules, and final gate.')


if __name__ == '__main__':
    main()
