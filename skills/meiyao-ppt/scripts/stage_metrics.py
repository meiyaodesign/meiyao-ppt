#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage-level telemetry & timing recorder for meiyao-ppt (v2.1 Batch 0).

Counting rules (aligned with v2.1 handoff):
- Every project keeps one stable task_id; re-runs append to `attempts` instead
  of creating a new project record.
- Distinguishes main entry calls (`normal` vs `retry`) from `internal_subcommand`
  calls.
- `host_model_turns` is strictly sourced from host logs (defaults to "unknown");
  script call counts NEVER substitute for host model turns.
- Tracks explicit milestones: `received`, `confirm_1_returned`, `rep_ready`,
  `confirm_2_returned`, `first_delivered`, `task_ended`.
- Merges overlapping wait intervals before computing net wall time so overlapping
  user/permission/image-gen waits are never double-subtracted; missing wait
  intervals are reported as "unknown" rather than guessed.

Usage:
    python3 stage_metrics.py init --deck decks/demo --host antigravity --lane full --task-type beautify
    python3 stage_metrics.py mark --deck decks/demo --milestone confirm_1_returned
    python3 stage_metrics.py record-call --deck decks/demo --kind main_entry --stage rep --rc 0 --duration-ms 4200
    python3 stage_metrics.py summary --deck decks/demo
"""
from __future__ import annotations

import argparse
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

METRICS_REL = Path('build') / 'stage-metrics.json'
MILESTONES = (
    'received',
    'confirm_1_returned',
    'rep_ready',
    'confirm_2_returned',
    'first_delivered',
    'task_ended',
)


def _now_ts() -> float:
    return round(time.time(), 3)


def _iso(ts: float | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().isoformat(timespec='milliseconds')


def merge_intervals(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Merge overlapping [start, end] intervals (in epoch seconds) to prevent double deduction."""
    cleaned = sorted((min(a, b), max(a, b)) for a, b in intervals if a is not None and b is not None and b > a)
    if not cleaned:
        return []
    merged = [cleaned[0]]
    for start, end in cleaned[1:]:
        prev_s, prev_e = merged[-1]
        if start <= prev_e:
            merged[-1] = (prev_s, max(prev_e, end))
        else:
            merged.append((start, end))
    return merged


def _overlap_duration(window: tuple[float, float], intervals: list[tuple[float, float]]) -> float:
    ws, we = window
    if we <= ws:
        return 0.0
    clipped = []
    for s, e in intervals:
        cs, ce = max(ws, s), min(we, e)
        if ce > cs:
            clipped.append((cs, ce))
    return round(sum(e - s for s, e in merge_intervals(clipped)), 3)


def _metrics_path(deck: Path) -> Path:
    return deck / METRICS_REL


def load_metrics(deck: Path) -> dict[str, Any]:
    path = _metrics_path(deck)
    if path.is_file():
        return json.loads(path.read_text(encoding='utf-8'))
    return {}


def save_metrics(deck: Path, data: dict[str, Any]) -> Path:
    path = _metrics_path(deck)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    return path


def init_task(
    deck: Path,
    host: str = 'unknown',
    lane: str = 'unknown',
    task_type: str = 'beautify',
    page_count: int | None = None,
    page_types: list[str] | None = None,
    new_attempt: bool = False,
) -> dict[str, Any]:
    data = load_metrics(deck)
    now = _now_ts()
    if not data:
        data = {
            'schema_version': 1,
            'task_id': uuid.uuid4().hex[:12],
            'host': host,
            'lane': lane,
            'task_type': task_type,
            'page_count': page_count,
            'page_types': page_types or [],
            'attempts': [],
        }
    else:
        if host != 'unknown':
            data['host'] = host
        if lane != 'unknown':
            data['lane'] = lane
        if task_type:
            data['task_type'] = task_type
        if page_count is not None:
            data['page_count'] = page_count
        if page_types is not None:
            data['page_types'] = page_types

    if not data['attempts'] or new_attempt:
        attempt_no = len(data['attempts']) + 1
        data['attempts'].append({
            'attempt': attempt_no,
            'started_at': now,
            'started_iso': _iso(now),
            'milestones': {'received': now},
            'milestones_iso': {'received': _iso(now)},
            'calls': [],
            'waits': [],
            'host_model_turns': 'unknown',
        })
    save_metrics(deck, data)
    return data


def _current_attempt(data: dict[str, Any]) -> dict[str, Any]:
    if not data or not data.get('attempts'):
        raise SystemExit('stage-metrics.json 未初始化，请先调用 init')
    return data['attempts'][-1]


def mark_milestone(deck: Path, milestone: str, ts: float | None = None) -> dict[str, Any]:
    if milestone not in MILESTONES:
        raise SystemExit(f'未知里程碑 {milestone}，允许值：{", ".join(MILESTONES)}')
    data = load_metrics(deck)
    if not data:
        data = init_task(deck)
    att = _current_attempt(data)
    t = _now_ts() if ts is None else round(float(ts), 3)
    att['milestones'][milestone] = t
    att['milestones_iso'][milestone] = _iso(t)
    save_metrics(deck, data)
    return data


def record_call(
    deck: Path,
    kind: str,
    stage: str,
    cmd: str = '',
    rc: int = 0,
    duration_ms: int = 0,
    is_retry: bool = False,
) -> dict[str, Any]:
    if kind not in ('main_entry', 'internal_subcommand'):
        raise SystemExit('kind 必须为 main_entry 或 internal_subcommand')
    data = load_metrics(deck)
    if not data:
        data = init_task(deck)
    att = _current_attempt(data)
    now = _now_ts()
    att['calls'].append({
        'ts': now,
        'iso': _iso(now),
        'kind': kind,
        'stage': stage,
        'is_retry': bool(is_retry),
        'cmd': cmd,
        'rc': int(rc),
        'duration_ms': int(duration_ms),
    })
    save_metrics(deck, data)
    return data


def record_wait(deck: Path, wait_type: str, start_ts: float, end_ts: float, note: str = '') -> dict[str, Any]:
    if wait_type not in ('user_confirm', 'permission', 'external_image_gen', 'other'):
        raise SystemExit('wait_type 必须为 user_confirm / permission / external_image_gen / other')
    data = load_metrics(deck)
    if not data:
        data = init_task(deck)
    att = _current_attempt(data)
    att['waits'].append({
        'type': wait_type,
        'start': round(float(start_ts), 3),
        'end': round(float(end_ts), 3),
        'note': note,
    })
    save_metrics(deck, data)
    return data


def set_host_turns(deck: Path, turns: int | str) -> dict[str, Any]:
    data = load_metrics(deck)
    if not data:
        data = init_task(deck)
    att = _current_attempt(data)
    att['host_model_turns'] = int(turns) if str(turns).isdigit() else 'unknown'
    save_metrics(deck, data)
    return data


def summarize(deck: Path) -> dict[str, Any]:
    data = load_metrics(deck)
    att = _current_attempt(data)
    ms = att.get('milestones', {})
    calls = att.get('calls', [])
    waits = att.get('waits', [])

    main_normal = sum(1 for c in calls if c['kind'] == 'main_entry' and not c['is_retry'])
    main_retry = sum(1 for c in calls if c['kind'] == 'main_entry' and c['is_retry'])
    sub_cmds = sum(1 for c in calls if c['kind'] == 'internal_subcommand')
    nonzero = sum(1 for c in calls if c.get('rc', 0) != 0)

    start = ms.get('received')
    end = ms.get('first_delivered') or ms.get('task_ended')
    confirm1 = ms.get('confirm_1_returned')

    wall_total = round(end - start, 3) if (start is not None and end is not None and end >= start) else 'unknown'
    confirm1_to_deliver = (
        round(end - confirm1, 3) if (confirm1 is not None and end is not None and end >= confirm1) else 'unknown'
    )

    user_waits = [(w['start'], w['end']) for w in waits if w['type'] in ('user_confirm', 'permission')]
    ext_waits = [(w['start'], w['end']) for w in waits if w['type'] == 'external_image_gen']
    all_waits = user_waits + ext_waits

    if isinstance(wall_total, (int, float)):
        dedup_wait = _overlap_duration((start, end), all_waits)
        net_excl_recorded_waits = round(max(0.0, wall_total - dedup_wait), 3)
        ext_wait_s = _overlap_duration((start, end), ext_waits)
    else:
        dedup_wait = 'unknown'
        net_excl_recorded_waits = 'unknown'
        ext_wait_s = 'unknown'

    return {
        'task_id': data.get('task_id'),
        'attempt': att.get('attempt'),
        'total_attempts': len(data.get('attempts', [])),
        'host': data.get('host', 'unknown'),
        'lane': data.get('lane', 'unknown'),
        'task_type': data.get('task_type', 'unknown'),
        'page_count': data.get('page_count'),
        'main_entry_calls': main_normal,
        'main_entry_retries': main_retry,
        'internal_subcommands': sub_cmds,
        'nonzero_exits': nonzero,
        'host_model_turns': att.get('host_model_turns', 'unknown'),
        'wall_total_s': wall_total,
        'confirm1_to_first_delivered_s': confirm1_to_deliver,
        'recorded_wait_dedup_s': dedup_wait,
        'external_image_gen_wait_s': ext_wait_s,
        'net_excl_recorded_waits_s': net_excl_recorded_waits,
        'milestones_iso': att.get('milestones_iso', {}),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='Stage-level metrics recorder for meiyao-ppt')
    sub = ap.add_subparsers(dest='action', required=True)

    p_init = sub.add_parser('init')
    p_init.add_argument('--deck', required=True)
    p_init.add_argument('--host', default='unknown')
    p_init.add_argument('--lane', default='unknown')
    p_init.add_argument('--task-type', default='beautify')
    p_init.add_argument('--page-count', type=int, default=None)
    p_init.add_argument('--new-attempt', action='store_true')

    p_mark = sub.add_parser('mark')
    p_mark.add_argument('--deck', required=True)
    p_mark.add_argument('--milestone', required=True, choices=MILESTONES)
    p_mark.add_argument('--ts', type=float, default=None)

    p_call = sub.add_parser('record-call')
    p_call.add_argument('--deck', required=True)
    p_call.add_argument('--kind', required=True, choices=('main_entry', 'internal_subcommand'))
    p_call.add_argument('--stage', required=True)
    p_call.add_argument('--cmd', default='')
    p_call.add_argument('--rc', type=int, default=0)
    p_call.add_argument('--duration-ms', type=int, default=0)
    p_call.add_argument('--retry', action='store_true')

    p_wait = sub.add_parser('record-wait')
    p_wait.add_argument('--deck', required=True)
    p_wait.add_argument('--type', required=True, choices=('user_confirm', 'permission', 'external_image_gen', 'other'))
    p_wait.add_argument('--start', type=float, required=True)
    p_wait.add_argument('--end', type=float, required=True)
    p_wait.add_argument('--note', default='')

    p_turns = sub.add_parser('set-host-turns')
    p_turns.add_argument('--deck', required=True)
    p_turns.add_argument('--turns', required=True)

    p_sum = sub.add_parser('summary')
    p_sum.add_argument('--deck', required=True)

    args = ap.parse_args(argv)
    deck = Path(args.deck).resolve()

    if args.action == 'init':
        res = init_task(deck, args.host, args.lane, args.task_type, args.page_count, new_attempt=args.new_attempt)
        print(json.dumps({'task_id': res['task_id'], 'attempt': res['attempts'][-1]['attempt']}, ensure_ascii=False))
    elif args.action == 'mark':
        mark_milestone(deck, args.milestone, args.ts)
        print(f'marked {args.milestone}')
    elif args.action == 'record-call':
        record_call(deck, args.kind, args.stage, args.cmd, args.rc, args.duration_ms, args.retry)
        print(f'recorded {args.kind}:{args.stage} rc={args.rc}')
    elif args.action == 'record-wait':
        record_wait(deck, args.type, args.start, args.end, args.note)
        print(f'recorded wait {args.type}')
    elif args.action == 'set-host-turns':
        set_host_turns(deck, args.turns)
        print(f'set host_model_turns={args.turns}')
    elif args.action == 'summary':
        print(json.dumps(summarize(deck), ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
