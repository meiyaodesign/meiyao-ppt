"""Design methods from user-approved decks. Local-only; references are not new approvals."""
import hashlib
import json
from pathlib import Path
import sys


def _verified(base, relative, expected):
    path = (base / relative).resolve()
    if not path.is_relative_to(base.resolve()) or not path.is_file():
        raise ValueError('正例文件无效：' + str(relative))
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError('正例校验失败：' + str(relative))
    return path


def load_cases(quality, strict=False):
    registry = quality / 'positive-examples.json'
    if not registry.exists():
        return []
    cases = []
    for record in json.loads(registry.read_text(encoding='utf-8')).get('benchmarks', []):
        try:
            if record.get('scope') != 'deck' or not record.get('evidence'):
                raise ValueError('金标缺少整套认可记录')
            index = _verified(quality, record['path'], record['sha256'])
            case = json.loads(index.read_text(encoding='utf-8'))
            if case['id'] != record['id'] or case.get('scope') != 'deck' or case['evidence'] != record['evidence']:
                raise ValueError('金标索引与登记不一致')
            case['index'] = str(index)
            if strict:
                _verified(index.parent, case['source'], case['source_sha256'])
            for row in case['pages']:
                row['source_path'] = str(_verified(index.parent, row['image'], row['sha256']))
            cases.append(case)
        except (OSError, KeyError, TypeError, ValueError) as error:
            if strict:
                raise
            print('跳过不可用金标：' + str(error), file=sys.stderr)
    return cases


def rank(cases, query, layout='', limit=3):
    """Explicit design cues, not template color or industry name, control retrieval."""
    text = str(query).casefold()
    matches = []
    for case in cases:
        for row in case['pages']:
            direct = text.strip() == row['id'].casefold()
            hits = [w for w in row['keywords'] if w.casefold() in text]
            if not direct and not hits:
                continue
            score = 100 if direct else max(map(len, hits)) + len(hits) + 2 * (layout == row['layout'])
            matches.append(dict(row, benchmark_id=case['id'], approval_scope='deck',
                                analysis_path=case['index'], matched=hits, score=score))
    return sorted(matches, key=lambda x: -x['score'])[:limit]


def augment(rows, assets, plan_path, limit):
    root = Path(plan_path).resolve().parent
    if root.name == 'plan':
        root = root.parent
    entry = root / 'design-entry.json'
    # Never turn a standalone map or a template into consent to use the private library.
    if not entry.is_file():
        return
    decision = json.loads(entry.read_text(encoding='utf-8'))
    if decision.get('reference_policy') != 'auto' or decision.get('mode') not in ('custom','reference'):
        return
    cases = load_cases(assets / 'quality')
    for row in rows:
        page = row['page']
        query = ' '.join(str(page.get(k) or '') for k in ('title','lead','kicker','layout','type','relation'))
        best = rank(cases, query, page.get('layout'), 1)
        if not best or limit < 1:
            continue
        item = best[0]
        ref = dict(item, study_id=item['id'], path=item['source_path'], relative=item['source_path'])
        row['refs'] = ([{'score': item['score'], 'ref': ref}] + row['refs'])[:limit]
