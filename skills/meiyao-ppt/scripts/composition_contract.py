# -*- coding: utf-8 -*-
"""Check authored design decisions; structural checks do not certify visual quality."""
import hashlib
from pathlib import Path

DIMENSIONS = ('topology', 'reading_order', 'emphasis', 'grouping')
RELATIONS = {'evidence', 'process', 'comparison', 'hierarchy', 'time', 'data',
             'cards', 'support', 'frame', 'composition'}


def validate_page(page, patterns):
    errors = []
    intent = page.get('composition_intent') or {}
    for key in ('takeaway', 'audience_action', 'relation_reason', 'evidence_reason'):
        if not isinstance(intent.get(key), str) or not intent[key].strip():
            errors.append('composition_intent.%s required' % key)
    if page.get('relation') not in RELATIONS:
        errors.append('explicit supported relation required')
    if page.get('evidence') not in {'none', 'photo', 'screenshot', 'diagram'}:
        errors.append('explicit evidence required')
    if page.get('images') and page.get('evidence') == 'none':
        errors.append('images require an explicit evidence type')
    # IDs identify the actual source content, rather than just an equal item count.
    nodes = (page.get('items') or []) + (page.get('images') or [])
    ids = [n.get('id') for n in nodes]
    if any(not isinstance(x, str) or not x for x in ids) or len(set(ids)) != len(ids):
        errors.append('items/images need unique nonempty string ids')
    required = set(x for x in ids if isinstance(x, str) and x)
    priority = intent.get('priority')
    if not isinstance(priority, list) or len(priority) != len(required) or not all(isinstance(x, str) for x in priority) or set(priority) != required:
        errors.append('priority must order every item/image id exactly once')
    choice = intent.get('choice') or {}
    options = [choice] + (intent.get('alternatives') or [])
    for i, option in enumerate(options):
        label = 'choice' if i == 0 else 'alternative %d' % i
        pat = next((p for p in patterns if p['id'] == option.get('pattern')), None)
        if pat is None:
            errors.append('%s: unknown pattern; use the documented manual HTML route for custom designs' % label)
        elif page.get('relation') not in pat.get('relations', []) and 'any' not in pat.get('relations', []):
            errors.append('%s: pattern does not express explicit relation' % label)
        for key in DIMENSIONS + ('rationale',):
            if not isinstance(option.get(key), str) or not option[key].strip():
                errors.append('%s.%s required' % (label, key))
        content_ids = option.get('content_ids')
        if not isinstance(content_ids, list) or len(content_ids) != len(required) or not all(isinstance(x, str) for x in content_ids) or set(content_ids) != required:
            errors.append('%s: content_ids must preserve every item/image' % label)
        if pat and option.get('variant') and option['variant'] not in pat.get('variants', []):
            errors.append('%s: unknown variant' % label)
    if intent.get('demo'):
        if len(options) < 3:
            errors.append('demo requires choice plus two alternatives')
        for i, a in enumerate(options):
            for b in options[i + 1:]:
                if sum(a.get(k) != b.get(k) for k in DIMENSIONS) < 2:
                    errors.append('demo alternatives must differ in at least two structural dimensions')
    refs = intent.get('reference_transfers') or []
    if not refs and not intent.get('reference_gap'):
        errors.append('reference_transfers or an explained reference_gap required')
    for ref in refs:
        source = Path(ref.get('source') or '')
        if not source.is_absolute() or not source.is_file():
            errors.append('reference source must be an existing absolute file')
        elif hashlib.sha256(source.read_bytes()).hexdigest() != ref.get('sha256'):
            errors.append('reference hash missing/stale: %s' % source)
        for key in ('region', 'observation', 'topology', 'proportions', 'reading_order',
                    'whitespace', 'use_when', 'avoid_when', 'borrow', 'adapt', 'content_reason'):
            if not isinstance(ref.get(key), str) or not ref[key].strip():
                errors.append('reference.%s required' % key)
    return errors
