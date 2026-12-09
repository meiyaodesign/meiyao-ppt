#!/usr/bin/env python3
"""Bounded stage attempts, streaming subprocesses, and scoped feedback routing."""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import signal
import subprocess
import time

from workflow_state import load, save, require_outline, invalidate_downstream

STAGES = ('capacity', 'mapping', 'validation')


def attempts(deck):
    path = Path(deck) / 'workflow-attempts.json'
    return load(path) if path.exists() else {'schema_version': 1, 'entries': []}


def issue_entries(deck, stage, issue):
    entries = [e for e in attempts(deck)['entries'] if e['stage'] == stage and e['issue'] == issue]
    start = max((i + 1 for i, e in enumerate(entries) if e['result'] in ('resolved', 'user-revision')), default=0)
    return entries[start:]


def check_budget(deck, stage, issue, strategy=''):
    entries = issue_entries(deck, stage, issue)
    if len(entries) >= 3:
        raise SystemExit('同一问题已自动调整三轮；保留成果，报告阻塞及具体选项，等待用户取舍')
    if len(entries) >= 2 and all(e['result'] == 'unchanged' and e['strategy'] == strategy for e in entries[-2:]):
        raise SystemExit('同一路径连续两轮没有改善；请更换策略，不能继续重复尝试')


def record_attempt(deck, stage, issue, strategy, result, note):
    if not issue.strip() or not strategy.strip() or not note.strip():
        raise SystemExit('必须记录具体问题、策略及本轮结果证据')
    if result == 'resolved':
        check_budget(deck, stage, issue, strategy)
    elif result != 'user-revision':
        check_budget(deck, stage, issue, strategy)
    data = attempts(deck)
    data['entries'].append(dict(stage=stage, issue=issue, strategy=strategy, result=result,
                                note=note, at=datetime.now(timezone.utc).isoformat()))
    save(Path(deck) / 'workflow-attempts.json', data)
    return data['entries'][-1]


def run_bounded_with_timing(command, timeout):
    """Inherit output for live progress and terminate the whole child process group."""
    if not command:
        raise SystemExit('缺少要执行的命令')
    print('执行：' + ' '.join(command), flush=True)
    kwargs = {'start_new_session': True} if os.name != 'nt' else {}
    started = time.monotonic()
    env = dict(os.environ, PYTHONUNBUFFERED='1')
    process = subprocess.Popen(command, env=env, **kwargs)
    try:
        code = process.wait(timeout=timeout)
        elapsed = time.monotonic() - started
        print('命令结束：退出码 %d，耗时 %.1f 秒' % (code, elapsed), flush=True)
        return code, elapsed
    except subprocess.TimeoutExpired:
        if os.name != 'nt':
            os.killpg(process.pid, signal.SIGTERM)
        else:
            subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], timeout=10)
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            if os.name != 'nt':
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
            process.wait()
        elapsed = time.monotonic() - started
        print('超时：本轮进程已终止；超时是环境/预算问题，不计入「同策略连续无改善」。', flush=True)
        return 124, elapsed


def run_bounded(command, timeout):
    return run_bounded_with_timing(command, timeout)[0]


def record_timing(deck, stage, issue, strategy, exit_code, duration):
    path = Path(deck) / 'build' / 'workflow-timings.json'
    data = load(path) if path.exists() else {'schema_version': 1, 'entries': []}
    data['entries'].append({
        'stage': stage, 'issue': issue, 'strategy': strategy,
        'exit_code': exit_code, 'duration_seconds': round(duration, 3),
        'at': datetime.now(timezone.utc).isoformat(),
    })
    save(path, data)
    return data['entries'][-1]


def feedback(deck, kind, pages, note):
    if not note.strip():
        raise SystemExit('需记录用户实际修改意见')
    root = Path(deck)
    plan = load(root / 'plan/plan.json')
    if any(not p.get('page_id') for p in plan['pages']):
        raise SystemExit('旧格式项目尚无稳定页面 ID；先展示当前大纲并完成一次新格式确认')
    selected = [p['page_id'] for p in plan['pages']] if pages == ['all'] else [plan['pages'][n-1]['page_id'] for n in pages]
    target = {'local': '受影响页面源文件与导出', 'outline': '逐页大纲确认', 'direction': '设计方向与代表页评审'}[kind]
    record = dict(kind=kind, page_ids=selected, note=note, return_to=target,
                  at=datetime.now(timezone.utc).isoformat())
    path = root / 'feedback.json'
    data = load(path) if path.exists() else {'entries': []}
    data['entries'].append(record)
    save(path, data)
    if kind == 'outline':
        approval = load(root / 'outline-approval.json')
        approval['status'] = 'revise-requested'
        save(root / 'outline-approval.json', approval)
        invalidate_downstream(root, '用户要求修改大纲')
    elif kind == 'direction':
        entry_path = root / 'design-entry.json'
        if entry_path.exists():
            entry = load(entry_path)
            entry['status'] = 'stale'
            entry['stale_reason'] = note
            save(entry_path, entry)
        invalidate_downstream(root, '用户要求更换视觉方向；内容大纲继续有效', capacity=False)
    # Reset only the specific issues addressed by this feedback, through an
    # explicit attempt --result user-revision. Unrelated budgets stay intact.
    return record


def status_report(deck):
    groups = {}
    for entry in attempts(deck)['entries']:
        key = (entry['stage'], entry['issue'])
        groups.setdefault(key, []).append(entry)
    rows = []
    for (stage, issue), entries in sorted(groups.items()):
        start = max((i + 1 for i, e in enumerate(entries)
                     if e['result'] in ('resolved', 'user-revision')), default=0)
        active = entries[start:]
        if not active:
            continue
        repeated = (len(active) >= 2 and active[-1]['result'] == 'unchanged'
                    and active[-2]['result'] == 'unchanged'
                    and active[-1]['strategy'] == active[-2]['strategy'])
        blocked = 'three-attempts' if len(active) >= 3 else ('repeated-strategy' if repeated else '')
        rows.append({'stage': stage, 'issue': issue, 'attempts': len(active),
                     'remaining': max(0, 3 - len(active)), 'blocked': blocked,
                     'last_result': active[-1]['result'], 'last_at': active[-1]['at'],
                     'last_strategy': active[-1]['strategy']})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest='command', required=True)
    status = sub.add_parser('status', help='show active retry budgets and blockers')
    status.add_argument('--deck', required=True)
    for name in ('attempt', 'check', 'run'):
        p = sub.add_parser(name)
        p.add_argument('--deck', required=True)
        p.add_argument('--stage', choices=STAGES, required=True)
        p.add_argument('--issue', required=True)
        p.add_argument('--strategy', required=True)
        if name == 'attempt':
            p.add_argument('--result',
                   choices=['improved', 'unchanged', 'resolved', 'user-revision', 'timeout'],
                   required=True)
            p.add_argument('--note', required=True)
        if name == 'run':
            p.add_argument('--timeout', type=float, default=120)
            p.add_argument('args', nargs=argparse.REMAINDER)
    p = sub.add_parser('feedback')
    p.add_argument('--deck', required=True)
    p.add_argument('--kind', choices=['local', 'outline', 'direction'], required=True)
    p.add_argument('--pages', default='all')
    p.add_argument('--note', required=True)
    args = ap.parse_args(argv)
    if args.command == 'status':
        rows = status_report(args.deck)
        if not rows:
            print('没有活跃的重试预算。')
        for row in rows:
            state = '阻塞：' + row['blocked'] if row['blocked'] else '可继续'
            print('[%s] %s · 已用 %d/3 · 剩余 %d · %s · 最近 %s' % (
                row['stage'], row['issue'], row['attempts'], row['remaining'],
                state, row['last_result']))
        return 0
    if args.command == 'feedback':
        from project_decisions import parse_pages
        require_outline(args.deck, optional=False)
        plan = load(Path(args.deck) / 'plan/plan.json')
        print(feedback(args.deck, args.kind, parse_pages(args.pages, len(plan['pages'])), args.note))
        return 0
    if not (args.command == 'attempt' and args.result == 'user-revision'):
        check_budget(args.deck, args.stage, args.issue, args.strategy)
    if args.command == 'attempt':
        print(record_attempt(args.deck, args.stage, args.issue, args.strategy, args.result, args.note))
    if args.command == 'run':
        if args.timeout <= 0:
            ap.error('--timeout 必须大于 0')
        command = args.args[1:] if args.args[:1] == ['--'] else args.args
        code, elapsed = run_bounded_with_timing(command, args.timeout)
        record_timing(args.deck, args.stage, args.issue, args.strategy, code, elapsed)
        if code == 0:
            result, note = 'resolved', '退出码 0；见本轮实时输出'
        elif code == 124:
            # 超时不是「策略无效」，记成独立结果，避免两次超时就触发换策略；
            # 预算判定只统计真正的 unchanged。
            result, note = 'timeout', '超时 %s 秒；先提高 --timeout 或改后台任务' % args.timeout
        else:
            result, note = 'unchanged', '退出码 %s；见本轮实时输出' % code
        record_attempt(args.deck, args.stage, args.issue, args.strategy, result, note)
        return code
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
