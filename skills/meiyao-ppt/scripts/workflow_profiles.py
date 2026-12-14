#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Choose a quick, standard, or deep workflow without weakening quality gates."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

PROFILES = {
    'quick': {
        'label': '快速',
        'directions': 1,
        'representative_pages': '1 个最高风险代表页',
        'reference_review': '按页型复用已看过的参考',
        'incremental': True,
        'quality_threshold': 70,
        'rule': '简单主题、短篇幅、无复杂表格/图表/多图；仍保留大纲、代表页和真实 PPTX 验证。',
    },
    'standard': {
        'label': '标准',
        'directions': '按未解决的设计问题决定，不机械做三版',
        'representative_pages': '2–3 个覆盖典型与高风险对象',
        'reference_review': '按页型复用参考，复杂页单独审阅',
        'incremental': True,
        'quality_threshold': 75,
        'rule': '默认流程；确认大纲后先验证代表页，再批量生产，修改时只重建受影响页面。',
    },
    'deep': {
        'label': '深度',
        'directions': 3,
        'representative_pages': '4–6 个覆盖结构、证据与高风险对象',
        'reference_review': '逐页审阅参考并记录迁移',
        'incremental': True,
        'quality_threshold': 80,
        'rule': '长篇幅、复杂证据、强品牌要求或用户明确要求深度打磨；不跳过任何质量门禁。',
    },
}


def load_json(path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding='utf-8'))


def save_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def profile_path(deck):
    return Path(deck) / 'plan' / 'workflow-profile.json'


def get_profile(deck):
    return load_json(profile_path(deck), {})


def recommend(deck):
    plan = load_json(Path(deck) / 'plan' / 'plan.json', {'pages': []})
    pages = plan.get('pages') or []
    high_risk = 0
    for page in pages:
        if page.get('table') or page.get('chart') or page.get('gallery'):
            high_risk += 1
        elif len(page.get('images') or []) > 1 or len(page.get('items') or []) > 6:
            high_risk += 1
    if len(pages) > 20 or high_risk >= 5:
        return 'deep', '页数或高风险对象较多，需要逐页参考与更多代表页。'
    if len(pages) <= 6 and high_risk == 0:
        return 'quick', '篇幅短且无复杂对象，可用一个最高风险代表页完成验证。'
    return 'standard', '存在内容或证据复杂度，但不需要机械展开三版方向。'


def set_profile(deck, profile, reason, lane='full'):
    if profile not in PROFILES:
        raise SystemExit('profile 只能是 quick / standard / deep')
    if lane not in ('full', 'lite'):
        raise SystemExit('lane 只能是 full / lite')
    if not reason.strip():
        raise SystemExit('需记录选择该分层的原因')
    payload = {
        'schema_version': 1,
        'profile': profile,
        'lane': lane,
        'reason': reason.strip(),
        'rules': PROFILES[profile],
        'selected_at': datetime.now(timezone.utc).isoformat(),
    }
    save_json(profile_path(deck), payload)
    return payload


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest='command', required=True)
    show = sub.add_parser('show')
    show.add_argument('--deck', required=True)
    rec = sub.add_parser('recommend')
    rec.add_argument('--deck', required=True)
    choose = sub.add_parser('set')
    choose.add_argument('--deck', required=True)
    choose.add_argument('--profile', choices=sorted(PROFILES), required=True)
    choose.add_argument('--lane', choices=('full', 'lite'), default='full')
    choose.add_argument('--reason', required=True)
    args = ap.parse_args(argv)
    if args.command == 'show':
        payload = get_profile(args.deck)
        if not payload:
            print('尚未选择 workflow profile；默认 standard。')
            return 0
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if args.command == 'recommend':
        profile, reason = recommend(args.deck)
        print('%s：%s' % (profile, reason))
        return 0
    payload = set_profile(args.deck, args.profile, args.reason, lane=args.lane)
    print('已选择 %s 流程（lane=%s）：%s' % (payload['profile'], payload['lane'], payload['reason']))
    print(profile_path(args.deck))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
