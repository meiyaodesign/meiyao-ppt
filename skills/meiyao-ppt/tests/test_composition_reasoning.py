# -*- coding: utf-8 -*-
"""Behavior regressions for content-led composition and reference transfer."""
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / 'scripts'))
import compose
import reference_map
from composition_contract import validate_page


def page(relation='process'):
    return {'no': 1, 'title': '采集、识别、处置', 'layout': 'cards',
            'relation': relation, 'evidence': 'none',
            'items': [{'id': 'a', 'text': '采集'}, {'id': 'b', 'text': '识别'},
                      {'id': 'c', 'text': '处置'}]}


def intent(p, pattern='process-horizontal'):
    p['composition_intent'] = {
        'takeaway': '识别结果驱动处置', 'audience_action': '明确各环节责任',
        'relation_reason': '后一动作依赖前一动作产出', 'evidence_reason': '当前为业务描述',
        'priority': ['b', 'c', 'a'], 'reference_gap': '当前先核验路径可读性，待补真实参考',
        'choice': {'pattern': pattern, 'content_ids': ['a', 'b', 'c'],
                   'topology': '三步主链', 'reading_order': '左至右',
                   'emphasis': '识别结果', 'grouping': '动作和产出分组',
                   'rationale': '呈现依赖，避免将流程误作并列能力'}}
    return p


def main():
    patterns = json.loads(compose.REGISTRY.read_text())['patterns']
    checks = []
    for relation, allowed in [('process', {'process', 'timeline', 'data'}),
                              ('hierarchy', {'hierarchy'}), ('cards', {'cards'})]:
        p = page(relation)
        chosen = compose.choose(p, patterns, [], Counter(), 1)[0]
        assert chosen['family'] in allowed, (relation, chosen['id'])
    checks.append('同样三项内容，显式流程/层级/并列关系产生对应结构，旧 cards 提示不能覆盖')
    p = page(); del p['relation']
    assert compose.relation_of(p) == 'support'
    assert not compose.fit(page('support'), next(x for x in patterns if x['id'] == 'statement-big-number'))
    checks.append('三条文字不再自动推断为卡片关系；大观点页容量与实际渲染上限一致')
    p = page('evidence'); p['images'] = [{'id': 'i', 'path': 'screen.png'}]
    p['evidence'] = 'screenshot'
    pat = next(x for x in patterns if x['id'] == 'feature-split')
    p['no'] = 1; v1 = compose.variant_for(p, pat)
    p['no'] = 2; assert compose.variant_for(p, pat) == v1
    checks.append('页码奇偶不再改变左右构图')
    huge = page(); huge['items'] *= 20
    try:
        compose.choose(huge, patterns, [], Counter(), 1)
        raise AssertionError('overflow silently accepted')
    except ValueError:
        pass
    checks.append('没有容量适配候选时停止，不静默套卡片')
    p = intent(page())
    assert not validate_page(p, patterns)
    bad = copy.deepcopy(p); bad['composition_intent']['choice']['content_ids'].pop()
    assert any('preserve' in e for e in validate_page(bad, patterns))
    bad = copy.deepcopy(p); bad['composition_intent']['demo'] = True
    bad['composition_intent']['alternatives'] = [copy.deepcopy(bad['composition_intent']['choice']) for _ in range(2)]
    assert any('two structural' in e for e in validate_page(bad, patterns))
    checks.append('丢内容、三案结构相同会被校验拦截')
    with tempfile.TemporaryDirectory() as td:
        td = Path(td); src = td/'reference.png'; src.write_bytes(b'reference version 1')
        ref = {k: 'Authored observation' for k in ('region', 'observation', 'topology', 'proportions', 'reading_order', 'whitespace', 'use_when', 'avoid_when', 'borrow', 'adapt', 'content_reason')}
        ref.update(source=str(src), sha256=hashlib.sha256(src.read_bytes()).hexdigest())
        p['composition_intent']['reference_transfers'] = [ref]
        assert not validate_page(p, patterns)
        src.write_bytes(b'reference version 2')
        assert any('stale' in e for e in validate_page(p, patterns))
        del p['composition_intent']['reference_transfers']
        plan = td/'plan.json'; plan.write_text(json.dumps({'pages': [p]}, ensure_ascii=False))
        results = []
        for skin in ('l4', 'd3'):
            out = td/skin
            subprocess.run([sys.executable, str(SKILL/'scripts/compose.py'), str(plan), '--out', str(out), '--skin', skin, '--require-reasoning'], check=True, capture_output=True)
            result = json.loads((out/'composition.json').read_text())['pages'][0]
            assert result['status'] == 'reasoning-validated'
            assert len(result['candidates']) >= 2
            results.append((result['pattern'], result['variant'], result['candidates']))
        assert results[0] == results[1]
        raw = {'pages': [page()]}; plan.write_text(json.dumps(raw))
        proc = subprocess.run([sys.executable, str(SKILL/'scripts/compose.py'), str(plan), '--out', str(td/'invalid'), '--require-reasoning'], capture_output=True)
        assert proc.returncode == 2
        assert not (td/'invalid/plan.composed.json').exists()
    checks.append('来源变化触发失效；严格模式拒绝未推导页面；保留完整候选；换色不改变构图及分数')
    ref = {'layout': ['cards'], 'relation': ['cards'], 'tone': 'light'}
    assert reference_map.ref_score(ref, page('cards'), None, 'light') == reference_map.ref_score(ref, page('cards'), None, 'dark')
    checks.append('参考检索不因色调匹配加分')
    print('\n'.join('PASS: ' + c for c in checks))


if __name__ == '__main__':
    main()
