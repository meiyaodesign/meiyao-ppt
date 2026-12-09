"""Load human/agent visual review metadata only when bound source hash matches."""
import hashlib,json
from pathlib import Path

def load_review(path):
    p=Path(path);side=p.with_suffix('.review.json')
    if not p.is_file() or not side.is_file():return None
    try:
        r=json.loads(side.read_text(encoding='utf-8'))
        if r.get('sha256')!=hashlib.sha256(p.read_bytes()).hexdigest():return None
        return r
    except (ValueError,OSError):return None

def enrich_asset(row,path):
    r=load_review(path)
    if not r:return row
    row.update(visual_review=r['visual_review'],review_sha256=r['sha256'],review_id=r['review_id'],usage_status=r['usage_status'],observation=r['observation'],warnings=r['warnings'],patterns=r['patterns'],relations=r['relations'],layers=r['layers'],editable=False,duplicates=r.get('duplicates',[]))
    row['tone']={'light':'浅底','dark':'深底','mixed':'中性'}[r['tone']]
    row['category']='版式参考' if r['usage_status']=='reference-only' else ('背景纹理' if r['review_id'] in ('U085','U087','U109') else '主视觉' if int(r['review_id'][1:])>=91 else '主视觉' if r['review_id'] in ('U076','U079','U086') else '场景')
    if r.get('prepared_file'):
        row['prepared_file']=r['prepared_file']
    row['tags']=list(dict.fromkeys((row.get('tags') or [])+r['patterns']))
    return row

def enrich_reference(row,path):
    r=load_review(path)
    if not r:
        p=Path(path);side=p.with_suffix('.source-review.json')
        if side.exists():
            sr=json.loads(side.read_text(encoding='utf-8'))
            if sr.get('sha256')==hashlib.sha256(p.read_bytes()).hexdigest():
                row.update(path=sr['usable_path'],source_path=str(p),source_review='complete',repair=sr['repair'],usable_path=sr['usable_path'],slides=sr['slides'],note=sr['review'])
        return row
    row.update(visual_review=r['visual_review'],review_sha256=r['sha256'],review_id=r['review_id'],usage_status=r['usage_status'],observation=r['observation'],warnings=r['warnings'],patterns=r['patterns'],relation=r['relations'],layout=r['layout'],tone=r['tone'],note=r['observation'],layers=r['layers'],editable=False)
    return row

def enrich_catalog(rows):
    for row in rows:
        r=load_review(row['abs_path'])
        if not r:continue
        row.update(patterns=r['patterns'],relations=r['relations'],relation=r['relations'][0],layouts=r['layout'],skin=('d1' if r['tone']=='dark' else 'l5' if '绿色' in r['observation'] else 'l4' if '红' in r['observation'] else 'l1'),skin_metadata=r['skin'],tone=r['tone'],layers=r['layers'],element=r['element'],note=r['observation'],borrow=r['observation'],avoid='；'.join(r['warnings']),visual_review=r['visual_review'],review_sha256=r['sha256'],review_id=r['review_id'],usage_status=r['usage_status'],duplicates=r.get('duplicates',[]),editable=False)
    return rows
