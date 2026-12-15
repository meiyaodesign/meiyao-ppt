#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate, inspect, or record a choice from the bundled template selector."""
import argparse
import json
import webbrowser
from pathlib import Path
import hashlib

from build_template_selector import CATALOG, INDEX, check

from platform_compat import find_assets_dir

SKILL = Path(__file__).resolve().parents[1]
TEMPLATES = find_assets_dir(SKILL) / 'templates'


def load_catalog():
    if not CATALOG.exists() or not INDEX.exists():
        raise SystemExit('模板库尚未构建；先运行 scripts/build_template_selector.py')
    return json.loads(CATALOG.read_text(encoding='utf-8'))


def validate_selection(payload, catalog):
    if payload.get('mode') == 'custom':
        if payload.get('workflow') != 'three-or-one':
            raise SystemExit('自定义方向必须回到 three-or-one 流程')
        return
    if payload.get('mode') != 'template':
        raise SystemExit('选择结果只能是 template 或 custom')
    if payload.get('workflow') != 'one-version' or payload.get('skip_direction_comparison') is not True:
        raise SystemExit('选定模板必须锁定 one-version，并跳过方向比较')
    item = payload.get('template') or {}
    if payload.get('source_kind') == 'external':
        path = Path(item.get('path') or '')
        if not path.is_absolute() or path.suffix.lower() != '.pptx' or not path.is_file():
            raise SystemExit('外部模板必须为存在的绝对 PPTX 路径')
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != item.get('sha256'):
            raise SystemExit('外部模板已变化；请重新选择并提取')
        return
    match = next((t for t in catalog['templates'] if t['id'] == item.get('id')), None)
    if match is None:
        raise SystemExit('模板 ID 不在内置目录中')
    expected_path = 'assets/templates/' + match['path']
    if item.get('path') != expected_path or item.get('recommended_layout') != match['recommended_layout']:
        raise SystemExit('模板路径或推荐版式与内置目录不一致')
    if not (SKILL / expected_path).is_file():
        raise SystemExit('模板文件不存在：' + expected_path)


def selection_payload(item=None):
    if item is None:
        return {
            'mode': 'custom',
            'workflow': 'three-or-one',
            'skip_direction_comparison': False,
            'image_generation': 'ask',
            'reference_policy': 'auto',
            'note': '不使用内置模板；默认自动检索内置参考库并完成逐页审阅，再进入三版 / 一版与图片生成选择。',
        }
    return {
        'mode': 'template',
        'workflow': 'one-version',
        'skip_direction_comparison': True,
        'image_generation': 'ask',
        'reference_policy': 'template',
        'template': {
            'id': item['id'],
            'name': item['name'],
            'category': item['category'],
            'path': 'assets/templates/' + item['path'],
            'recommended_layout': item['recommended_layout'],
            'slide_count': item['slide_count'],
            'aspect_ratio': item['aspect_ratio'],
        },
        'note': '模板已锁定并作为主参考，直接一版到底；只有缺页型或用户明确要求时才补充检索其他参考。图片策略与代表页样张仍需确认。',
    }


def save_payload(payload, deck, authority='user-choice', evidence='', task_type='generate'):
    validate_selection(payload, {} if payload.get('source_kind') == 'external' else load_catalog())
    root = Path(deck)
    root.mkdir(parents=True, exist_ok=True)
    target = root / 'template-selection.json'
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if payload['mode'] == 'template':
        from project_decisions import record_design_entry
        note = evidence.strip() or payload.get('note') or '用户选择套用此模板'
        record_design_entry(root, 'template', payload['template']['name'], authority, note,
                            task_type=task_type)
        print('已记录模板与设计入口：%s；后续按一版到底执行。' % payload['template']['name'])
    else:
        print('已记录不套用模板。任务明确后按实际需求记录自由设计入口和任务类型。')
    print(target)


def record(selection, deck, task_type='generate'):
    payload = json.loads(Path(selection).read_text(encoding='utf-8'))
    save_payload(payload, deck, task_type=task_type)


def choose(choice, deck, task_type='generate'):
    if choice == 'custom':
        save_payload(selection_payload(), deck, task_type=task_type)
        return
    catalog = load_catalog()
    item = next((item for item in catalog['templates'] if item['id'] == choice), None)
    if item is None:
        raise SystemExit('模板 ID 不在内置目录中：' + choice)
    save_payload(selection_payload(item), deck,
                 evidence='用户在模板选择器选择套用「%s」' % item['name'],
                 task_type=task_type)


def main(argv=None):
    ap = argparse.ArgumentParser(description='美曜 PPT 内置模板选择器')
    sub = ap.add_subparsers(dest='command')
    sub.add_parser('open', help='兼容回退：在浏览器打开模板选择器')
    sub.add_parser('check', help='校验模板库完整性')
    canvas = sub.add_parser('canvas', help='生成 Qoder 会话内 Canvas 模板选择器')
    canvas.add_argument('--out', required=True, help='get_canvas_directories 返回的 artifactDirectory')
    canvas.add_argument('--deck', default='decks/<slug>')
    pick = sub.add_parser('choose', help='记录 Canvas 或原生问答选择的模板 ID')
    pick.add_argument('choice', help='t01..t36 或 custom')
    pick.add_argument('--deck', required=True)
    pick.add_argument('--task-type', choices=['beautify', 'generate'], default='generate')
    ext = sub.add_parser('external', help='记录用户自带的 PPTX 模板，接入逐页槽位检查')
    ext.add_argument('template')
    ext.add_argument('--deck', required=True)
    ext.add_argument('--note', required=True, help='用户指定套用该模板的原话')
    ext.add_argument('--task-type', choices=['beautify', 'generate'], default='generate')
    rec = sub.add_parser('record', help='把浏览器下载的选择结果写入项目')
    rec.add_argument('selection')
    rec.add_argument('--deck', required=True)
    rec.add_argument('--task-type', choices=['beautify', 'generate'], default='generate')
    args = ap.parse_args(argv)
    command = args.command or 'open'
    if command == 'external':
        path = Path(args.template).expanduser().resolve()
        if path.suffix.lower() != '.pptx' or not path.is_file():
            raise SystemExit('外部模板不存在或不是 PPTX')
        if not args.note.strip():
            raise SystemExit('需记录用户指定模板的实际要求')
        from pptx_template import write_profile
        profile = write_profile(path, Path(args.deck) / 'template')
        payload = {'mode': 'template', 'source_kind': 'external', 'workflow': 'one-version',
                   'skip_direction_comparison': True, 'image_generation': 'ask',
                   'reference_policy': 'template', 'note': args.note,
                   'template': {'id': 'external-' + profile['source_sha256'][:12],
                       'name': path.stem, 'category': '用户模板', 'path': str(path),
                       'sha256': profile['source_sha256'],
                       'recommended_layout': profile['recommended_layout']['name']}}
        save_payload(payload, args.deck, authority='inherited', evidence=args.note,
                     task_type=args.task_type)
        return 0
    if command == 'check':
        load_catalog()
        check()
        return 0
    if command == 'record':
        record(args.selection, args.deck, args.task_type)
        return 0
    if command == 'choose':
        choose(args.choice, args.deck, args.task_type)
        return 0
    if command == 'canvas':
        from template_canvas import canvas_source
        load_catalog()
        check()
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        target = out / 'meiyao-template-picker.canvas.tsx'
        target.write_text(canvas_source(args.deck), encoding='utf-8')
        print(target)
        print('把该文件作为 Canvas 展示；用户选择后会回填聊天，再用 choose 记录模板与设计入口。')
        return 0
    load_catalog()
    check()
    url = INDEX.resolve().as_uri()
    print(url)
    webbrowser.open(url)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
