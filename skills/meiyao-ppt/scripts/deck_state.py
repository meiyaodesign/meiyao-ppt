# -*- coding: utf-8 -*-
"""Tiny state file for resuming a deck project.

Usage:
    python3 deck_state.py decks/x --init --title "项目名"
    python3 deck_state.py decks/x --stage 4-style --status done --note "L2 已选"
    python3 deck_state.py decks/x --show
"""
import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path

STAGES = [
    ('0-visual', '先选视觉入口与模板/参考/自定义方向'),
    ('0-ingest', '输入摄取'),
    ('1-brief', '任务边界 + 摄取后选择'),
    ('2-ledger', '内容台账 + 表达单元 + 逐页脚本'),
    ('3-plan', '初步分页 + 容量检查 + 大纲确认'),
    ('4-direction', '沿用已选视觉 + 图片策略与样张'),
    ('4-style', '风格闸门'),
    ('5-assets', '逐页参考 + 素材映射'),
    ('6-demos', '代表页构图验证'),
    ('7-spec', '代表页 PPTX 验证 + 用户确认 + 设计规范'),
    ('8-build', '全套生成'),
    ('9-accept', '三项验收'),
    ('10-deliver', '交付 + 复盘'),
]


def load(path):
    p = Path(path) / 'state.json'
    if p.exists():
        return json.loads(p.read_text(encoding='utf-8'))
    return {'title': '', 'created': '', 'updated': '', 'stages': []}


def save(path, data):
    data['updated'] = datetime.now().isoformat(timespec='seconds')
    (Path(path) / 'state.json').write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def show(path):
    data = load(path)
    lines = ['# 项目状态', '',
             '项目：%s' % (data.get('title') or '—'),
             '更新：%s' % (data.get('updated') or '—'), '',
             '| 阶段 | 状态 | 说明 | 时间 |', '| --- | --- | --- | --- |']
    done = {s['stage']: s for s in data.get('stages', [])}
    for key, label in STAGES:
        s = done.get(key, {})
        lines.append('| %s %s | %s | %s | %s |' % (
            key, label, s.get('status', '—'), s.get('note', ''), s.get('at', '')))
    return '\n'.join(lines) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description='deck project state')
    ap.add_argument('deck')
    ap.add_argument('--init', action='store_true')
    ap.add_argument('--title', default='')
    ap.add_argument('--stage', default='')
    ap.add_argument('--status', choices=['in_progress', 'done', 'blocked'], default='')
    ap.add_argument('--note', default='')
    ap.add_argument('--show', action='store_true')
    ap.add_argument('--snapshot', action='store_true')
    ap.add_argument('--label', default='')
    args = ap.parse_args(argv)

    deck = Path(args.deck)
    deck.mkdir(parents=True, exist_ok=True)
    data = load(deck)
    if args.init:
        data['title'] = args.title or data.get('title') or deck.name
        data['created'] = data.get('created') or datetime.now().isoformat(timespec='seconds')
        data['stages'] = []
        save(deck, data)
    if args.snapshot:
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        name = stamp + (('_' + args.label) if args.label else '')
        dst = deck / 'versions' / name
        dst.mkdir(parents=True, exist_ok=True)
        for rel in ('plan/plan.json', 'design-spec.md', 'change-notes.md'):
            src = deck / rel
            if src.exists():
                target = dst / Path(rel).name
                if src.is_dir():
                    shutil.copytree(src, target)
                else:
                    shutil.copy2(src, target)
        for pptx in deck.glob('*.pptx'):
            shutil.copy2(pptx, dst / pptx.name)
        for html_dir in (deck / 'slides',):
            if html_dir.exists():
                shutil.copytree(html_dir, dst / 'slides',
                                ignore=shutil.ignore_patterns('_build', '_cache', 'media'))
        print('snapshot -> %s' % dst)
    if args.stage:
        if args.stage not in dict(STAGES):
            raise SystemExit('未知阶段 %s；可选：%s' % (args.stage, ', '.join(dict(STAGES))))
        entry = {'stage': args.stage, 'status': args.status or 'done',
                 'note': args.note, 'at': datetime.now().isoformat(timespec='seconds')}
        data.setdefault('stages', [])
        data['stages'] = [s for s in data['stages'] if s['stage'] != args.stage] + [entry]
        save(deck, data)
    print(show(deck), end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
