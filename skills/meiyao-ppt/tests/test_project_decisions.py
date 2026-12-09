#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'


def run(*args, expect=0):
    result = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True)
    assert result.returncode == expect, (result.returncode, result.stdout, result.stderr)
    return result


def main():
    with tempfile.TemporaryDirectory() as td:
        deck = Path(td) / 'deck'
        run(SCRIPTS / 'project_decisions.py', 'design-entry', '--deck', deck,
            '--mode', 'custom', '--target', '商务风', '--authority', 'user-choice',
            '--evidence', '用户选择自定义商务风一版')

        run(SCRIPTS / 'project_decisions.py', 'intake', '--deck', deck,
            '--focus', '度量规范框架', '--focus', '应用流程与案例',
            '--audience', '项目管理人员', '--purpose', '规范宣贯培训',
            '--depth', '标准说明', '--notes', '保留关键流程图')
        intake = json.loads((deck / 'intake-choices.json').read_text(encoding='utf-8'))
        assert intake['focus'] == ['度量规范框架', '应用流程与案例']
        run(SCRIPTS / 'project_decisions.py', 'intake', '--deck', deck,
            '--focus', '度量规范框架', '--audience', '',
            '--purpose', '规范宣贯培训', '--depth', '标准说明', expect=1)

        run(SCRIPTS / 'project_decisions.py', 'outline', '--deck', deck,
            '--visuals', 'yes', '--pages', 'all',
            '--visuals-evidence', '需要配图', expect=1)
        (deck / 'plan').mkdir()
        (deck / 'plan' / 'expression-units.md').write_text('表达单元', encoding='utf-8')
        (deck / 'plan' / 'plan.json').write_text('{"pages":[{}, {}, {}]}', encoding='utf-8')
        run(SCRIPTS / 'project_decisions.py', 'capacity', '--deck', deck,
            '--status', 'clear', '--note', '容量检查')
        run(SCRIPTS / 'project_decisions.py', 'outline', '--deck', deck,
            '--visuals', 'yes', '--pages', '1,3', '--note', '大纲确认', expect=2)
        assert not (deck / 'outline-approval.json').exists()
        run(SCRIPTS / 'project_decisions.py', 'outline', '--deck', deck,
            '--visuals', 'yes', '--pages', '1,3',
            '--visuals-authority', 'inherited',
            '--visuals-evidence', '第一、三页要配图', '--note', '大纲确认')
        outline = json.loads((deck / 'outline-approval.json').read_text(encoding='utf-8'))
        assert outline['schema_version'] == 3
        assert outline['include_visuals'] is True and outline['visual_pages'] == [1, 3]
        assert outline['visuals_authority'] == 'inherited'
        assert outline['visuals_evidence'] == '第一、三页要配图'
        run(SCRIPTS / 'project_decisions.py', 'outline', '--deck', deck,
            '--visuals', 'yes', '--pages', '4',
            '--visuals-evidence', '第四页要配图', expect=1)

        run(SCRIPTS / 'project_decisions.py', 'image-policy', '--deck', deck,
            '--generate', 'yes', '--pages', 'all', '--tool', '测试图像工具',
            '--note', '按内容重做', expect=1)
        run(SCRIPTS / 'project_decisions.py', 'image-policy', '--deck', deck,
            '--generate', 'yes', '--pages', '1', '--tool', '测试图像工具',
            '--note', '按内容重做', expect=1)
        run(SCRIPTS / 'project_decisions.py', 'image-policy', '--deck', deck,
            '--generate', 'yes', '--pages', '1,3', '--tool', '测试图像工具',
            '--note', '按内容重做')
        policy = json.loads((deck / 'image-policy.json').read_text(encoding='utf-8'))
        assert policy['generate_images'] is True
        assert policy['template_image_policy'] == 'generate-new-images'
        assert policy['outline_visual_pages'] == [1, 3]
        assert policy['batch_generation_allowed'] is False

        sample = deck / 'sample.png'
        Image.new('RGB', (320, 180), '#336699').save(sample)
        run(SCRIPTS / 'project_decisions.py', 'image-samples', '--deck', deck,
            '--status', 'candidate', '--pages', '1', '--path', sample)
        run(SCRIPTS / 'project_decisions.py', 'image-samples', '--deck', deck,
            '--status', 'approved', '--pages', '1', '--path', sample, expect=1)
        run(SCRIPTS / 'project_decisions.py', 'image-samples', '--deck', deck,
            '--status', 'approved', '--pages', '1', '--path', sample, '--layout-checked')
        policy = json.loads((deck / 'image-policy.json').read_text(encoding='utf-8'))
        assert policy['batch_generation_allowed'] is False

        (deck / 'build').mkdir()
        (deck / 'build' / 'representative-validation.json').write_text(
            '{"status":"passed"}', encoding='utf-8')
        run(SCRIPTS / 'project_decisions.py', 'representative', '--deck', deck,
            '--decision', 'approve', '--note', '代表页确认', expect=1)
        run(SCRIPTS / 'project_decisions.py', 'representative', '--deck', deck,
            '--decision', 'approve', '--note', '代表页与样张确认',
            '--sample-decision', 'approved', '--sample-pages', '1',
            '--sample-path', sample, '--layout-checked')
        assert json.loads((deck / 'representative-approval.json').read_text(encoding='utf-8'))['status'] == 'approved'
        assert json.loads((deck / 'image-policy.json').read_text())['batch_generation_allowed'] is True

        catalog = json.loads((ROOT / 'assets/templates/catalog.json').read_text())
        from_template = catalog['templates'][0]
        selection = {
            'mode': 'template', 'workflow': 'one-version',
            'skip_direction_comparison': True, 'image_generation': 'ask',
            'template': {'id': from_template['id'], 'name': from_template['name'],
                         'path': 'assets/templates/' + from_template['path'],
                         'recommended_layout': from_template['recommended_layout']},
        }
        (deck / 'template-selection.json').write_text(json.dumps(selection), encoding='utf-8')
        run(SCRIPTS / 'project_decisions.py', 'design-entry', '--deck', deck,
            '--mode', 'template', '--target', from_template['name'], '--authority', 'user-choice',
            '--evidence', '用户改选此模板')
        # 改选模板后决定沿用模板图：插图范围变了，必须重新确认大纲再记策略。
        run(SCRIPTS / 'project_decisions.py', 'outline', '--deck', deck,
            '--visuals', 'no', '--visuals-evidence', '沿用模板图，不再单独生成',
            '--note', '用户改选模板并确认不生成新图')
        run(SCRIPTS / 'project_decisions.py', 'image-policy', '--deck', deck,
            '--generate', 'yes', '--pages', 'all', '--note', '尝试生成新图', expect=1)
        run(SCRIPTS / 'project_decisions.py', 'image-policy', '--deck', deck,
            '--generate', 'no', '--note', '沿用模板图')
        policy = json.loads((deck / 'image-policy.json').read_text(encoding='utf-8'))
        assert policy['template_image_policy'] == 'reuse-template-images'
        assert '版权' in policy['delivery_note']
        assert '版权' in (deck / 'image-policy.md').read_text(encoding='utf-8')
    print('PASS: intake choices, outline approval, visual scope, and image policy gates.')


if __name__ == '__main__':
    main()
