#!/usr/bin/env python3
"""Reflow explicitly identified template modules without changing their styles."""
import copy
import hashlib
import json
import math
import unicodedata


class ModuleFitError(ValueError):
    pass


def union(rects):
    x = min(r[0] for r in rects)
    y = min(r[1] for r in rects)
    return [x, y, max(r[0] + r[2] for r in rects) - x,
            max(r[1] + r[3] for r in rects) - y]


def overlaps(a, b):
    return (min(a[0] + a[2], b[0] + b[2]) > max(a[0], b[0]) + .1
            and min(a[1] + a[3], b[1] + b[3]) > max(a[1], b[1]) + .1)


def item_values(item, index):
    if not isinstance(item, dict):
        return {'heading': '', 'body': str(item), 'number': str(index + 1)}
    heading = str(item.get('name') or item.get('title') or '')
    body = str(item.get('desc') or item.get('text') or '')
    if body == heading:
        body = ''
    return {'heading': heading, 'body': body, 'number': str(index + 1)}


def fits(text, rect, px):
    if not text:
        return True
    lines = 0
    for line in str(text).split('\n'):
        width = sum(1 if unicodedata.east_asian_width(c) in 'WF' else .6 for c in line)
        lines += max(1, math.ceil(width * px / max(1, rect[2])))
    return rect[2] >= px and lines * px * 1.2 <= rect[3] + .5


def font_px(slot, px_per_pt):
    size = slot.get('font_size_pt')
    return float(size) * px_per_pt if size else (44 if slot.get('role') == 'title' else 20)


def adapt_modules(page, slide, px_per_pt=2.0):
    """Return a copied slide plus audit. The original template stays immutable.

    template_modules.groups identifies ALL repeated source groups using existing
    slot IDs and decor indexes. No arbitrary style overrides are accepted.
    """
    spec = page.get('template_modules')
    if not spec:
        return slide, None
    if set(spec) - {'groups', 'columns', 'region', 'gap'}:
        raise ModuleFitError('模块适配只允许 groups、columns、region、gap；不能覆盖模板样式')
    if page.get('template_exact'):
        raise ModuleFitError('用户要求原样复刻，该页不允许模块重排')
    if page.get('layout') not in ('cards', 'bullets', 'steps', 'feature'):
        raise ModuleFitError('模块适配仅用于并列要点/卡片/步骤；表格、图表和比较关系须另行设计')
    if page.get('stats') or page.get('images') or page.get('table'):
        raise ModuleFitError('模块适配暂不处理新增图片、指标或表格；请手工设计以保留全部内容')
    items = page.get('items') or []
    groups = spec.get('groups') or []
    if not items or not groups:
        raise ModuleFitError('模块适配缺少内容或源模块分组')
    slots = {s['slot_id']: s for s in slide.get('text_slots') or []}
    decor = slide.get('decor') or []
    used_slots, used_decor, prototypes = set(), set(), []
    for group in groups:
        if set(group) - {'text_slots', 'decor'}:
            raise ModuleFitError('源模块只能引用 text_slots 与 decor')
        fields = group.get('text_slots') or {}
        if not fields or set(fields) - {'heading', 'body', 'number'}:
            raise ModuleFitError('模块文字绑定必须为 heading、body 或 number')
        ids = list(fields.values())
        indices = group.get('decor') or []
        if len(set(ids)) != len(ids) or used_slots.intersection(ids) or any(s not in slots for s in ids):
            raise ModuleFitError('源模块文字槽重复或不存在')
        if (len(set(indices)) != len(indices) or used_decor.intersection(indices)
                or any(not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(decor) for i in indices)):
            raise ModuleFitError('源模块装饰索引重复或不存在')
        rect = union([slots[s]['rect'] for s in ids] + [decor[i]['rect'] for i in indices])
        if rect[2] <= 0 or rect[3] <= 0:
            raise ModuleFitError('源模块区域无效')
        prototypes.append((fields, indices, rect))
        used_slots.update(ids)
        used_decor.update(indices)
    region = spec.get('region') or union([p[2] for p in prototypes])
    if (len(region) != 4 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in region)
            or region[0] < 0 or region[1] < 0 or region[2] <= 0 or region[3] <= 0
            or region[0] + region[2] > 1600 or region[1] + region[3] > 900):
        raise ModuleFitError('模块区域必须位于 1600×900 画布内')
    fixed = [s for sid, s in slots.items() if sid not in used_slots]
    if any(overlaps(region, s['rect']) for s in fixed + (slide.get('native_slots') or [])):
        raise ModuleFitError('模块区域覆盖标题、说明或原生对象')
    gap = spec.get('gap')
    if gap is None:
        gaps = []
        for _, _, a in prototypes:
            for _, _, b in prototypes:
                if abs(a[1] - b[1]) < 3 and b[0] >= a[0] + a[2]:
                    gaps.append(b[0] - a[0] - a[2])
                if abs(a[0] - b[0]) < 3 and b[1] >= a[1] + a[3]:
                    gaps.append(b[1] - a[1] - a[3])
        gap = min(gaps) if gaps else 24
    if not isinstance(gap, (int, float)) or not math.isfinite(gap) or gap < 0:
        raise ModuleFitError('模块间距必须为非负数')
    columns = spec.get('columns')
    if columns is not None and (not isinstance(columns, int) or isinstance(columns, bool) or not 1 <= columns <= len(items)):
        raise ModuleFitError('columns 必须在 1 与内容块数之间')
    candidates = [columns] if columns is not None else range(1, len(items) + 1)
    choices = []
    for cols in candidates:
        rows = math.ceil(len(items) / cols)
        cw = (region[2] - gap * (cols - 1)) / cols
        ch = (region[3] - gap * (rows - 1)) / rows
        if cw <= 0 or ch <= 0:
            continue
        generated_slots, generated_decor = [], []
        valid = True
        for i, item in enumerate(items):
            fields, indices, origin = prototypes[i % len(prototypes)]
            values = item_values(item, i)
            if any(values[key] and key not in fields for key in ('heading', 'body')):
                valid = False
                break
            count_in_row = min(cols, len(items) - (i // cols) * cols)
            x = region[0] + (cols - count_in_row) * (cw + gap) / 2 + (i % cols) * (cw + gap)
            y = region[1] + (i // cols) * (ch + gap)

            def move(obj):
                clone = copy.deepcopy(obj)
                r = obj['rect']
                clone['rect'] = [round(x + (r[0] - origin[0]) * cw / origin[2], 2),
                                 round(y + (r[1] - origin[1]) * ch / origin[3], 2),
                                 round(r[2] * cw / origin[2], 2), round(r[3] * ch / origin[3], 2)]
                return clone

            for field, sid in fields.items():
                clone = move(slots[sid])
                clone['slot_id'] = '%s__module_%d' % (sid, i + 1)
                clone['bound_text'] = values[field]
                clone['source_slot_id'] = sid
                px = font_px(clone, px_per_pt)
                if not fits(values[field], clone['rect'], px):
                    valid = False
                generated_slots.append(clone)
            generated_decor.extend(move(decor[d]) for d in indices)
        if valid:
            aspect = prototypes[0][2][2] / prototypes[0][2][3]
            choices.append((abs(math.log((cw / ch) / aspect)), cols, generated_slots, generated_decor))
    if not choices:
        raise ModuleFitError('模块重排后内容放不下；保留字号与全部内容，请扩大可用区域、重新排版或拆页')
    _, columns, generated_slots, generated_decor = min(choices, key=lambda choice: choice[0])
    header_values = [(role, str(page[role])) for role in ('title', 'lead') if page.get(role)]
    fixed = sorted(copy.deepcopy(fixed), key=lambda s: (
        {'title': 0, 'lead': 1}.get(s.get('role'), 2), s['rect'][1], s['rect'][0]))
    bound = {}
    for role, value in header_values:
        candidates = [s for s in fixed if s.get('role') == role and id(s) not in bound]
        if not candidates:
            candidates = [s for s in fixed if s.get('role') is None and id(s) not in bound]
        if not candidates:
            raise ModuleFitError('%s 槽位不足；不能把页脚或其他固定文本当作标题/导语' % role)
        bound[id(candidates[0])] = value
    for slot in fixed:
        if id(slot) in bound:
            slot['bound_text'] = bound[id(slot)]
            px = font_px(slot, px_per_pt)
            if not fits(slot['bound_text'], slot['rect'], px):
                raise ModuleFitError('标题或导语放不下，不能通过模块适配缩字')
        else:
            slot['bound_text'] = str(slot.get('bound_text', slot.get('text') or ''))
    output = copy.deepcopy(slide)
    output['text_slots'] = fixed + generated_slots
    output['text_shapes'] = len(output['text_slots'])
    output['decor'] = [copy.deepcopy(d) for i, d in enumerate(decor) if i not in used_decor] + generated_decor
    audit = {'kind': 'repeat-modules', 'source_modules': len(groups), 'target_modules': len(items),
             'columns': columns, 'region': region, 'gap': gap}
    payload = {'spec': spec, 'items': items, 'title': page.get('title'), 'lead': page.get('lead'),
               'slide': slide, 'px_per_pt': px_per_pt}
    audit['sha256'] = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    output['module_adaptation'] = audit
    return output, audit


def template_px_per_pt(profile):
    width = (profile.get('slide_size') or {}).get('emu', [None])[0]
    return 1600.0 / (float(width) / 914400.0 * 72.0) if width else 2.0
