#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-command initializer for lightweight `quick` mode decks.

Combines design-entry, intake, capacity, and workflow-profile into a single call
while writing standard JSON files compatible with all downstream gates.
"""
import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser(description='Lightweight one-shot initializer for quick mode decks')
    ap.add_argument('--deck', required=True)
    ap.add_argument('--target', required=True, help='Visual direction summary')
    ap.add_argument('--focus', required=True)
    ap.add_argument('--audience', required=True)
    ap.add_argument('--purpose', required=True)
    ap.add_argument('--depth', default='标准说明')
    ap.add_argument('--page-target', default='content-led')
    ap.add_argument('--rewrite', default='restructure', choices=('preserve', 'polish', 'restructure'))
    ap.add_argument('--task-type', default='generate', choices=('generate', 'beautify'))
    ap.add_argument('--evidence', default='用户确认快速模式与视觉方向')
    args = ap.parse_args()

    py = sys.executable
    cmds = [
        [py, str(HERE / 'project_decisions.py'), 'design-entry', '--deck', args.deck,
         '--mode', 'custom', '--target', args.target, '--workflow', 'one-version',
         '--task-type', args.task_type, '--reference-policy', 'auto',
         '--authority', 'user-choice', '--evidence', args.evidence],
        [py, str(HERE / 'project_decisions.py'), 'intake', '--deck', args.deck,
         '--focus', args.focus, '--audience', args.audience, '--purpose', args.purpose,
         '--depth', args.depth, '--page-target', args.page_target, '--rewrite', args.rewrite],
        [py, str(HERE / 'project_decisions.py'), 'capacity', '--deck', args.deck,
         '--status', 'clear', '--note', 'quick-init 轻量化初始化'],
        [py, str(HERE / 'workflow_profiles.py'), 'set', '--deck', args.deck,
         '--profile', 'quick', '--reason', '轻量介绍型任务，使用 quick-init 一键初始化'],
    ]
    for cmd in cmds:
        rc = subprocess.call(cmd)
        if rc != 0:
            raise SystemExit(rc)
    print(f'quick-init complete -> {args.deck}')


if __name__ == '__main__':
    main()
