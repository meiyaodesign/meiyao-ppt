#!/usr/bin/env python3
"""Initialize a quick project without inventing authorizations or capacity checks."""
import argparse
import re
from pathlib import Path
from project_decisions import record_design_entry, record_intake
from workflow_profiles import set_profile
from workflow_state import require_design_entry


def check_evidence(ap, raw, flag):
    clean = re.sub(r'[\W_]+', '', (raw or '').casefold())
    invalid = {'用户确认快速模式与视觉方向', '用户确认', '用户已确认', '已确认', '用户同意',
               'userconfirmed', 'confirmed', 'ok', '确认', '同意', 'todo', 'tbd',
               '待补充', '用户原话', '请填写用户原话', '用户确认视觉方向', '已获得用户授权'}
    if len(clean) < 4 or clean in invalid:
        ap.error(flag + ' 需提供用户真实原话（至少 4 个有效字符），不可用占位语')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--deck', required=True, type=Path)
    ap.add_argument('--target')
    ap.add_argument('--mode', choices=('custom', 'reference', 'template'))
    ap.add_argument('--authority', choices=('user-choice', 'delegated', 'inherited'))
    ap.add_argument('--evidence', help='用户原话；不可用自动生成的默认句代替')
    ap.add_argument('--task-type', choices=('generate', 'beautify'))
    ap.add_argument('--focus', required=True)
    ap.add_argument('--audience', required=True)
    ap.add_argument('--purpose', required=True)
    ap.add_argument('--depth', default='标准说明')
    ap.add_argument('--page-target', default='content-led')
    ap.add_argument('--rewrite', choices=('preserve', 'polish', 'restructure'), default='preserve')
    ap.add_argument('--rewrite-evidence', help='允许润色或重组的用户原话')
    a = ap.parse_args(argv)
    if (a.deck / 'intake-choices.json').exists():
        ap.error('项目已初始化；请通过 project_decisions.py 按实际授权更新，不能覆盖原记录')
    if a.rewrite != 'preserve':
        check_evidence(ap, a.rewrite_evidence, '--rewrite-evidence')
    entry = None
    if (a.deck / 'design-entry.json').exists():
        entry = require_design_entry(a.deck)
        if entry.get('evidence', '').strip() == '用户确认快速模式与视觉方向':
            ap.error('旧入口含自动生成的确认词，请先重新确认入口')
        for key in ('mode', 'target', 'task_type', 'authority', 'evidence'):
            supplied = getattr(a, key)
            if supplied is not None and supplied != entry.get(key):
                ap.error('参数与已有设计入口冲突：' + key)
        if entry.get('workflow') != 'one-version':
            ap.error('已有多方向安排，不能改为 quick')
    elif not all((v or '').strip() for v in (a.mode, a.target, a.evidence)):
        ap.error('新项目需要 --mode、--target 和 --evidence；已有入口可直接继承')
    task = entry.get('task_type', 'generate') if entry else (a.task_type or 'generate')
    if task == 'beautify' and a.rewrite != 'preserve':
        ap.error('美化已有 PPT 必须保留原文')
    if not entry:
        check_evidence(ap, a.evidence, '--evidence')
        record_design_entry(a.deck, a.mode, a.target, a.authority or 'user-choice',
                            a.evidence, task_type=task)
    record_intake(a.deck, [a.focus], a.audience, a.purpose, a.depth,
                  a.rewrite_evidence or '', a.page_target, a.rewrite)
    set_profile(a.deck, 'quick', '轻量介绍型任务')
    print('已初始化，未确认容量。划分表达单元并分页后，按实际结果单独执行 project_decisions.py capacity。')


if __name__ == '__main__':
    main()
