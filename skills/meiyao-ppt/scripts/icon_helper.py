#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Search and theme-recolor icons from the shared meiyao-ppt SVG icon library.

Includes:
  - 247 general UI icons (Ant Design Outlined)
  - 2,063 domain-specific Energy & Power icons (12 categories, 4 variants: 20 / 48 / 20-bold / 48-bold)

Usage:
    python3 icon_helper.py search "变电站"
    python3 icon_helper.py search "光伏" --category generation --limit 10
    python3 icon_helper.py color solar-panel --color "#C2410C" --variant 48-bold --out out.svg
    python3 icon_helper.py categories
"""
import argparse
import json
import os
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
ASSETS = Path(os.environ.get('MEIYAO_PPT_ASSETS_DIR') or (SKILL / 'assets'))
ICONS_DIR = ASSETS / 'icons'
INDEX_PATH = ICONS_DIR / 'index.json'
ENERGY_DIR = ICONS_DIR / 'energy-icons'
ENERGY_INDEX_PATH = ENERGY_DIR / 'icons.json'

ZH_SYNONYMS = {
    # General UI & Business
    '警报': ['alert', 'warning', 'bell', 'exclamation', 'alarm'],
    '警告': ['warning', 'alert', 'exclamation', 'hazard'],
    '安全': ['safety', 'shield', 'lock', 'security', 'protect'],
    '数据': ['bar', 'line', 'pie', 'fund', 'database', 'area', 'dot', 'radar', 'data', 'chart', 'analytics'],
    '图表': ['chart', 'bar', 'line', 'pie', 'fund', 'dot', 'radar', 'stock', 'graph'],
    '时间': ['clock', 'history', 'hourglass', 'calendar', 'schedule', 'fieldtime', 'time'],
    '排期': ['calendar', 'schedule', 'clock', 'carryout'],
    '团队': ['team', 'user', 'group', 'contacts', 'idcard', 'people'],
    '用户': ['user', 'team', 'solution', 'contacts', 'person'],
    '文档': ['file', 'book', 'read', 'profile', 'container', 'audit', 'reconciliation', 'document'],
    '报告': ['file', 'audit', 'profile', 'fund', 'reconciliation', 'report'],
    '目标': ['aim', 'flag', 'trophy', 'rocket', 'compass', 'crown', 'target'],
    '成果': ['trophy', 'crown', 'rise', 'fund', 'check', 'star', 'award'],
    '流程': ['apartment', 'branches', 'node', 'partition', 'deployment', 'cluster', 'fork', 'flow', 'workflow'],
    '架构': ['apartment', 'cluster', 'deployment', 'partition', 'api', 'cloud', 'network', 'server'],
    '代码': ['code', 'api', 'bug', 'console', 'laptop', 'desktop', 'terminal'],
    '语音': ['audio', 'sound', 'phone', 'notification', 'message', 'microphone'],
    '视频': ['video', 'play', 'camera', 'picture'],
    '图片': ['picture', 'camera', 'fileimage', 'eye', 'image'],
    '搜索': ['search', 'eye', 'compass', 'radar'],
    '设置': ['setting', 'tool', 'control', 'sliders', 'wrench', 'gear'],
    '财务': ['accountbook', 'bank', 'dollar', 'money', 'pay', 'wallet', 'transaction', 'finance'],
    '云': ['cloud'],
    '火箭': ['rocket'],
    '咖啡': ['coffee'],
    '星': ['star'],
    '心': ['heart', 'smile', 'like'],
    '完成': ['check', 'carryout', 'safetycertificate'],
    # Power, Grid & Energy Domain
    '电力': ['power', 'electric', 'electricity', 'grid', 'bolt', 'lightning', 'thunderbolt', 'voltage'],
    '电网': ['grid', 'transmission', 'distribution', 'substation', 'pylon', 'microgrid', 'power-line'],
    '变电站': ['substation', 'transformer', 'switchgear', 'grid'],
    '变压器': ['transformer', 'substation', 'voltage'],
    '输电': ['transmission', 'pylon', 'tower', 'power-line', 'cable', 'grid'],
    '配电': ['distribution', 'substation', 'grid', 'breaker', 'switchgear'],
    '铁塔': ['pylon', 'tower', 'transmission'],
    '电缆': ['cable', 'wire', 'power-line', 'underground'],
    '开关': ['switch', 'breaker', 'switchgear', 'relay'],
    '断路器': ['breaker', 'switchgear', 'fuse'],
    '电表': ['meter', 'smart-meter', 'gauge', 'kwh'],
    '发电': ['generation', 'generator', 'power-plant', 'turbine', 'plant'],
    '光伏': ['solar', 'pv', 'photovoltaic', 'agrivoltaics', 'sun'],
    '太阳能': ['solar', 'pv', 'photovoltaic', 'sun'],
    '风电': ['wind', 'turbine', 'offshore-wind'],
    '风机': ['wind-turbine', 'wind', 'turbine'],
    '水电': ['hydro', 'hydropower', 'dam', 'water-turbine'],
    '核电': ['nuclear', 'reactor', 'atom'],
    '火电': ['coal', 'thermal', 'power-plant', 'boiler', 'gas-turbine'],
    '储能': ['storage', 'battery', 'bess', 'pumped-hydro', 'flywheel'],
    '电池': ['battery', 'storage', 'bess', 'cell'],
    '微电网': ['microgrid', 'grid', 'distributed'],
    '虚拟电厂': ['vpp', 'virtual-power-plant', 'grid', 'demand-response'],
    '充电': ['charging', 'charger', 'ev', 'plug', 'station'],
    '充电桩': ['charger', 'charging', 'ev-charger', 'station'],
    '新能源车': ['ev', 'electric-vehicle', 'car', 'charging'],
    '新能源': ['renewable', 'solar', 'wind', 'clean-energy', 'green'],
    '双碳': ['carbon', 'co2', 'emission', 'net-zero', 'climate', 'leaf'],
    '碳中和': ['carbon', 'co2', 'net-zero', 'offset', 'climate'],
    '碳': ['carbon', 'co2', 'emission'],
    '氢能': ['hydrogen', 'h2', 'electrolyzer', 'fuel-cell'],
    '供热': ['heat', 'heating', 'heat-pump', 'boiler', 'district-heating', 'thermal'],
    '热泵': ['heat-pump', 'heating', 'thermal'],
    '调度': ['dispatch', 'control', 'scada', 'grid', 'load', 'balance'],
    '负荷': ['load', 'demand', 'peak', 'meter', 'consumption'],
    '运维': ['maintenance', 'wrench', 'tool', 'repair', 'inspection', 'worker'],
    '巡检': ['inspection', 'drone', 'camera', 'sensor', 'monitor'],
    '无人机': ['drone', 'uav', 'inspection'],
    '传感器': ['sensor', 'iot', 'meter', 'monitor', 'telemetry'],
    '工厂': ['factory', 'industry', 'industrial', 'plant', 'manufacturing'],
    '建筑': ['building', 'house', 'home', 'office', 'city', 'commercial'],
    '数据中心': ['data-center', 'server', 'rack', 'cloud', 'computing'],
    '闪电': ['bolt', 'lightning', 'thunderbolt', 'electric'],
}


def load_all_icons(variant='48'):
    items = []
    # 1. General Ant Design icons
    if INDEX_PATH.exists():
        for it in json.loads(INDEX_PATH.read_text(encoding='utf-8')).get('icons', []):
            items.append({
                'pack': 'antd',
                'slug': it['name'],
                'name': it['name'],
                'category': 'general',
                'categoryLabel': 'General UI',
                'keywords': [],
                'path': ICONS_DIR / it['file'],
                'svg_map': None,
            })
    # 2. Energy Icons library (2,063 icons)
    if ENERGY_INDEX_PATH.exists():
        edata = json.loads(ENERGY_INDEX_PATH.read_text(encoding='utf-8'))
        for it in edata.get('icons', []):
            svg_map = it.get('svg') or {}
            rel = svg_map.get(variant) or svg_map.get('48') or next(iter(svg_map.values()), '')
            if not rel:
                continue
            items.append({
                'pack': 'energy',
                'slug': it.get('slug') or it.get('name', ''),
                'name': it.get('name') or it.get('slug', ''),
                'category': it.get('category') or 'energy',
                'categoryLabel': it.get('categoryLabel') or '',
                'keywords': it.get('keywords') or [],
                'path': ENERGY_DIR / rel,
                'svg_map': svg_map,
            })
    return items


def search_icons(query, limit=12, category='', pack='all', variant='48'):
    icons = load_all_icons(variant=variant)
    q = query.strip().lower()
    cat_q = (category or '').strip().lower()
    pack_q = (pack or 'all').strip().lower()

    terms = [q]
    for zh, en_list in ZH_SYNONYMS.items():
        if zh in q or q in zh:
            terms.extend(en_list)
    # Deduplicate while preserving order
    seen = set()
    uniq_terms = []
    for t in terms:
        if t and t not in seen:
            seen.add(t)
            uniq_terms.append(t)

    scored = []
    for it in icons:
        if pack_q != 'all' and it['pack'] != pack_q:
            continue
        if cat_q and cat_q not in it['category'].lower() and cat_q not in it['categoryLabel'].lower():
            continue
        slug = it['slug'].lower()
        name = it['name'].lower()
        cat = f"{it['category']} {it['categoryLabel']}".lower()
        kws = [k.lower() for k in it['keywords']]
        score = 0
        if slug == q or name == q:
            score += 120
        for t in uniq_terms:
            if slug == t or name == t:
                score += 60
            elif slug.startswith(t) or name.startswith(t):
                score += 20
            elif t in slug or t in name:
                score += 12
            if any(k == t for k in kws):
                score += 18
            elif any(t in k for k in kws):
                score += 8
            if t in cat:
                score += 4
        if score > 0:
            scored.append((score, it))
    scored.sort(key=lambda x: (-x[0], 0 if x[1]['pack'] == 'energy' else 1, x[1]['slug']))
    return [it for _, it in scored[:limit]]


def recolor_svg(svg_text, color):
    color = color.strip()
    if not color.startswith('#') and re.fullmatch(r'[0-9a-fA-F]{6}', color):
        color = '#' + color
    updated = re.sub(r'fill="currentColor"', f'fill="{color}"', svg_text, flags=re.I)
    updated = re.sub(r'stroke="currentColor"', f'stroke="{color}"', updated, flags=re.I)
    updated = re.sub(r'fill="#000000"|fill="#000"', f'fill="{color}"', updated, flags=re.I)
    updated = re.sub(r'stroke="#000000"|stroke="#000"', f'stroke="{color}"', updated, flags=re.I)
    if re.search(r'<svg\b[^>]*\bfill=', updated, flags=re.I):
        updated = re.sub(r'(<svg\b[^>]*\bfill=)"[^"]*"', rf'\1"{color}"', updated, count=1, flags=re.I)
    else:
        updated = re.sub(r'<svg\b', f'<svg fill="{color}"', updated, count=1, flags=re.I)
    return updated


def main():
    ap = argparse.ArgumentParser(description='Search and recolor meiyao-ppt shared SVG icons (AntD + Energy Icons)')
    sub = ap.add_subparsers(dest='cmd', required=True)

    sp = sub.add_parser('search', help='Search icons by Chinese or English keyword')
    sp.add_argument('query')
    sp.add_argument('--limit', type=int, default=12)
    sp.add_argument('--category', default='', help='Filter by category (e.g. generation, grid-storage, climate)')
    sp.add_argument('--pack', default='all', choices=['all', 'energy', 'antd'], help='Icon pack filter')
    sp.add_argument('--variant', default='48', choices=['48', '48-bold', '20', '20-bold'], help='Energy icon size/weight')

    cp = sub.add_parser('color', help='Export a theme-colored copy of an icon SVG')
    cp.add_argument('name', help='Icon slug or name (e.g. substation, solar-panel, AlertOutlined)')
    cp.add_argument('--color', required=True, help='Target hex color, e.g. #38BDF8')
    cp.add_argument('--out', required=True, help='Output SVG path')
    cp.add_argument('--variant', default='48', choices=['48', '48-bold', '20', '20-bold'], help='Energy icon size/weight')

    sub.add_parser('categories', help='List available icon packs and categories')

    args = ap.parse_args()
    if args.cmd == 'categories':
        icons = load_all_icons()
        counts = {}
        labels = {}
        for it in icons:
            key = f"{it['pack']}:{it['category']}"
            counts[key] = counts.get(key, 0) + 1
            labels[key] = it['categoryLabel']
        print(f"Total icons: {len(icons)}")
        for k in sorted(counts):
            print(f"  {k:28s} ({labels[k]:18s})  {counts[k]:4d} icons")
    elif args.cmd == 'search':
        hits = search_icons(args.query, limit=args.limit, category=args.category, pack=args.pack, variant=args.variant)
        if not hits:
            print(f'No icons matched "{args.query}"')
            return
        for it in hits:
            tag = f"[{it['pack']}/{it['category']}]"
            print(f"{it['slug']:34s} {tag:24s} {it['path']}")
    elif args.cmd == 'color':
        icons = load_all_icons(variant=args.variant)
        q = args.name.strip().lower()
        hit = next((it for it in icons if it['slug'].lower() == q or it['name'].lower() == q), None)
        if not hit:
            hit = next((it for it in icons if q in it['slug'].lower() or q in it['name'].lower()), None)
        if not hit:
            raise SystemExit(f'Icon not found: {args.name}')
        src = hit['path']
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(recolor_svg(src.read_text(encoding='utf-8'), args.color), encoding='utf-8')
        print(f"colored {hit['slug']} ({args.color}, {args.variant}) -> {out}")


if __name__ == '__main__':
    main()
