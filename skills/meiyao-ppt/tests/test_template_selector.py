# -*- coding: utf-8 -*-
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'
TEMPLATES = ROOT / 'assets' / 'templates'


def run(*args, expect=0):
    result = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True)
    assert result.returncode == expect, (result.returncode, result.stdout, result.stderr)
    return result


def main():
    catalog = json.loads((TEMPLATES / 'catalog.json').read_text(encoding='utf-8'))
    assert catalog['count'] == 36 == len(catalog['templates'])
    assert len(list((TEMPLATES / 'decks').glob('*.pptx'))) == 36
    for item in catalog['templates']:
        assert (TEMPLATES / item['path']).is_file()
        with Image.open(TEMPLATES / item['cover']) as image:
            assert image.size == (1200, 675), (item['id'], image.size)
    run(SCRIPTS / 'build_template_selector.py', '--check')
    run(SCRIPTS / 'template_selector.py', 'check')

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        deck = root / 'deck'
        (deck / 'ingest').mkdir(parents=True)
        (deck / 'ingest' / 'content.md').write_text('内容', encoding='utf-8')
        (deck / 'brief.md').write_text('边界', encoding='utf-8')
        (deck / 'content-ledger.md').write_text('台账', encoding='utf-8')
        (deck / 'plan').mkdir()
        (deck / 'plan' / 'script.md').write_text('脚本', encoding='utf-8')
        (deck / 'plan' / 'expression-units.md').write_text('表达单元', encoding='utf-8')
        (deck / 'plan' / 'plan.json').write_text('{"pages":[{},{}]}', encoding='utf-8')
        item = catalog['templates'][0]
        payload = {
            'mode': 'template',
            'workflow': 'one-version',
            'skip_direction_comparison': True,
            'image_generation': 'ask',
            'template': {
                'id': item['id'],
                'name': item['name'],
                'category': item['category'],
                'path': 'assets/templates/' + item['path'],
                'recommended_layout': item['recommended_layout'],
                'slide_count': item['slide_count'],
                'aspect_ratio': item['aspect_ratio'],
            },
            'note': '模板已锁定，直接一版到底；图片生成范围仍需向用户确认。',
        }
        selection = root / 'template-selection.json'
        selection.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
        run(SCRIPTS / 'template_selector.py', 'record', selection, '--deck', deck)
        assert json.loads((deck / selection.name).read_text(encoding='utf-8')) == payload

        run(SCRIPTS / 'design_directions.py', '--template-selection', deck / selection.name,
            '--note', '用户先选定视觉模板')
        assert (deck / 'design-entry.json').is_file()
        assert not (deck / 'outline-approval.json').exists()
        assert not (deck / 'image-policy.json').exists()
        run(SCRIPTS / 'project_decisions.py', 'capacity', '--deck', deck,
            '--status', 'clear', '--note', '容量检查')
        run(SCRIPTS / 'project_decisions.py', 'intake', '--deck', deck,
            '--focus', '度量规范框架', '--audience', '项目管理人员',
            '--purpose', '规范宣贯培训', '--depth', '标准说明')
        run(SCRIPTS / 'project_decisions.py', 'outline', '--deck', deck,
            '--visuals', 'no', '--visuals-authority', 'user-choice',
            '--visuals-evidence', '用户确认不插图', '--note', '确认大纲')

        run(SCRIPTS / 'design_directions.py', '--template-selection', deck / selection.name,
            '--note', '用户选定模板', '--image-choice', 'no-generate')
        approved = (deck / 'direction-approved.md').read_text(encoding='utf-8')
        assert item['name'] in approved and '一版到底' in approved and '不生成' in approved
        policy = json.loads((deck / 'image-policy.json').read_text(encoding='utf-8'))
        assert policy['template_image_policy'] == 'reuse-template-images'
        assert '版权' in (deck / 'image-policy.md').read_text(encoding='utf-8')
        run(SCRIPTS / 'gate.py', deck, '--stage', '4-direction')

        chosen = root / 'chosen'
        (chosen / 'plan').mkdir(parents=True)
        (chosen / 'plan/plan.json').write_bytes((deck / 'plan/plan.json').read_bytes())
        (chosen / 'outline-approval.json').write_bytes((deck / 'outline-approval.json').read_bytes())
        run(SCRIPTS / 'template_selector.py', 'choose', item['id'], '--deck', chosen)
        assert json.loads((chosen / 'template-selection.json').read_text(encoding='utf-8'))['template']['id'] == item['id']
        assert json.loads((chosen / 'design-entry.json').read_text(encoding='utf-8'))['mode'] == 'template'
        run(SCRIPTS / 'template_selector.py', 'choose', 'custom', '--deck', chosen)
        assert json.loads((chosen / 'template-selection.json').read_text(encoding='utf-8'))['mode'] == 'custom'

        canvas_dir = root / 'canvas'
        run(SCRIPTS / 'template_selector.py', 'canvas', '--out', canvas_dir, '--deck', 'decks/demo')
        canvas = (canvas_dir / 'meiyao-template-picker.canvas.tsx').read_text(encoding='utf-8')
        assert canvas.count('data:image/webp;base64,') == 36 + sum(t['slide_count'] for t in catalog['templates'])
        assert len(canvas.encode('utf-8')) <= 14 * 1024 * 1024, 'Canvas exceeds safe host budget'
        assert 'SendToChatButton' in canvas and 'fetch(' not in canvas

        run(SCRIPTS / 'template_assets.py', TEMPLATES / item['path'], '--out', deck / 'template-assets')
        assets = json.loads((deck / 'template-assets' / 'manifest.json').read_text(encoding='utf-8'))
        assert assets['asset_count'] >= 1
        assert all((deck / 'template-assets' / asset['path']).is_file() for asset in assets['assets'])

        (deck / 'direction-approved.md').unlink()
        run(SCRIPTS / 'gate.py', deck, '--stage', '4-direction', expect=1)
        run(SCRIPTS / 'design_directions.py', '--template-selection', deck / selection.name,
            '--note', '用户选定模板', expect=1)

        bad = dict(payload)
        bad['workflow'] = 'three-or-one'
        selection.write_text(json.dumps(bad, ensure_ascii=False), encoding='utf-8')
        run(SCRIPTS / 'template_selector.py', 'record', selection, '--deck', root / 'bad', expect=1)

    print('PASS: 36 covers and decks; selector validation, recording, template approval, and one-version gate.')


if __name__ == '__main__':
    main()
