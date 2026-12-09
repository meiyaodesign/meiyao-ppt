#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Initialize and validate a visual audit for beautifying an existing PPTX."""
import argparse
import datetime
import json
from pathlib import Path

from reference_index import classify
from workflow_state import file_sha256, load, save


def candidates(slide):
    text = ' '.join(slide.get('text') or [])
    layouts, _, _ = classify(text)
    if slide.get('charts'):
        layouts.insert(0, 'chart')
    if slide.get('tables'):
        layouts.insert(0, 'table')
    if len(slide.get('images') or []) > 1:
        layouts.insert(0, 'images')
    return list(dict.fromkeys(layouts)) or ['bullets']


def initialize(inventory, out, force=False):
    inventory = Path(inventory).resolve()
    out = Path(out)
    if out.exists() and not force:
        raise SystemExit('现状盘点已存在；直接补充 visual_checked 与问题记录，或显式 --force 重建')
    data = load(inventory)
    slides = data.get('slides') or []
    if not slides:
        raise SystemExit('摄取清单没有 slides；不能建立现状盘点')
    payload = {
        'schema_version': 1,
        'status': 'draft',
        'source_inventory': str(inventory),
        'source_sha256': data.get('source_sha256') or '',
        'inventory_sha256': file_sha256(inventory),
        'slide_count': len(slides),
        'slides': [{
            'source_slide_no': slide['no'],
            'title': (slide.get('text') or [''])[0],
            'layout_name': slide.get('layout') or '',
            'type_candidates': candidates(slide),
            'current_type': '',
            'visual_checked': False,
            'current_issues': [],
            'preserve': [],
            'change': [],
            'no_change': False,
            'image_actions': [{
                'source_name': image.get('name') or '',
                'source_path': image.get('path') or '',
                'original_rect_px': [image.get('left_px'), image.get('top_px'),
                                     image.get('width_px'), image.get('height_px')],
                'role': '',
                'target_rect_px': [],
                'fit': 'contain',
                'crop': 'none',
                'reason': '',
                'content_unchanged': True,
            } for image in slide.get('images') or []],
            'notes': '',
        } for slide in slides],
        'note': '候选页型只用于缩小范围；必须打开页面截图确认 current_type、问题、保留项与调整项。',
    }
    save(out, payload)
    print('已建立 %d 页现状盘点：%s' % (len(slides), out))
    return payload


def validate(inventory, audit):
    inventory = Path(inventory).resolve()
    audit = Path(audit)
    data = load(inventory)
    payload = load(audit)
    slides = data.get('slides') or []
    if payload.get('inventory_sha256') != file_sha256(inventory):
        raise SystemExit('原 PPT 摄取清单已变化；重新初始化现状盘点')
    if data.get('source_sha256') and payload.get('source_sha256') != data['source_sha256']:
        raise SystemExit('源 PPTX 哈希与现状盘点不一致；重新摄取并盘点')
    for slide in slides:
        for image in slide.get('images') or []:
            expected = image.get('sha256')
            if not expected:
                continue
            media = inventory.parent / (image.get('path') or '')
            if not media.is_file() or file_sha256(media) != expected:
                raise SystemExit('原图媒体缺失或已改变：' + str(media))
    records = payload.get('slides') or []
    if [row.get('source_slide_no') for row in records] != [row['no'] for row in slides]:
        raise SystemExit('现状盘点页序与原 PPT 不一致')
    for row in records:
        no = row.get('source_slide_no')
        if row.get('visual_checked') is not True:
            raise SystemExit('第 %s 页尚未实际看图' % no)
        if not str(row.get('current_type') or '').strip():
            raise SystemExit('第 %s 页缺少确认后的现状页型' % no)
        issues = row.get('current_issues')
        preserve = row.get('preserve')
        change = row.get('change')
        if not isinstance(issues, list) or not isinstance(preserve, list) or not isinstance(change, list):
            raise SystemExit('第 %s 页的问题、保留项与调整项必须是数组' % no)
        if row.get('no_change') is True:
            if not preserve:
                raise SystemExit('第 %s 页标记无需调整时必须记录保留项' % no)
        elif not issues or not change:
            raise SystemExit('第 %s 页必须记录现状问题与调整方向' % no)
        source_images = slides[no - 1].get('images') or []
        actions = row.get('image_actions')
        if not isinstance(actions, list):
            raise SystemExit('第 %s 页缺少 image_actions' % no)
        expected_names = [image.get('name') or '' for image in source_images]
        actual_names = [action.get('source_name') or '' for action in actions]
        if actual_names != expected_names:
            raise SystemExit('第 %s 页 image_actions 与原图清单不一致' % no)
        for action in actions:
            rect = action.get('target_rect_px')
            if (not isinstance(rect, list) or len(rect) != 4
                    or any(not isinstance(value, (int, float)) for value in rect)
                    or rect[2] <= 0 or rect[3] <= 0):
                raise SystemExit('第 %s 页原图缺少有效的目标尺寸：%s' % (no, action.get('source_name')))
            if action.get('role') not in ('evidence', 'context', 'decoration'):
                raise SystemExit('第 %s 页原图缺少角色：%s' % (no, action.get('source_name')))
            if action.get('fit') not in ('contain', 'cover'):
                raise SystemExit('第 %s 页原图 fit 只能是 contain 或 cover' % no)
            if action.get('crop') not in ('none', 'approved'):
                raise SystemExit('第 %s 页原图裁切必须是 none 或 approved' % no)
            if not str(action.get('reason') or '').strip():
                raise SystemExit('第 %s 页原图缺少移动/缩放/保留原因' % no)
            if action.get('content_unchanged') is not True:
                raise SystemExit('第 %s 页原图内容必须保持不变' % no)
    payload['status'] = 'reviewed'
    payload['slide_count'] = len(records)
    payload['reviewed_at'] = datetime.date.today().isoformat()
    save(audit, payload)
    print('现状盘点完成：%d 页；已确认保留项与调整方向。' % len(records))
    return payload


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest='command', required=True)
    init = sub.add_parser('init', help='create a draft from pptx_ingest inventory.json')
    init.add_argument('--inventory', required=True)
    init.add_argument('--out', required=True)
    init.add_argument('--force', action='store_true')
    check = sub.add_parser('check', help='validate an agent-completed visual audit')
    check.add_argument('--inventory', required=True)
    check.add_argument('--audit', required=True)
    args = ap.parse_args(argv)
    if args.command == 'init':
        initialize(args.inventory, args.out, args.force)
    else:
        validate(args.inventory, args.audit)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
