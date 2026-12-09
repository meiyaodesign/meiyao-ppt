#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Content-addressed page snapshots for incremental render, QA, and revision."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
from datetime import datetime, timezone

ASSET_RE = re.compile(r'''(?:src|href)=["']([^"']+)["']|url\(["']?([^"')]+)["']?\)''', re.I)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def source_key(path):
    path = Path(path).resolve()
    h = hashlib.sha256()
    h.update(path.read_bytes())
    text = path.read_text(encoding='utf-8', errors='replace')
    assets = set()
    for match in ASSET_RE.finditer(text):
        ref = (match.group(1) or match.group(2) or '').strip()
        if not ref or ref.startswith(('http:', 'https:', 'data:', 'file:')):
            continue
        candidate = (path.parent / ref.split('#', 1)[0].split('?', 1)[0]).resolve()
        if candidate.is_file():
            assets.add(candidate)
    for asset in sorted(assets):
        h.update(str(asset).encode())
        h.update(sha256_file(asset).encode())
    return h.hexdigest()


def snapshot_path(deck, stage):
    return Path(deck) / 'build' / 'cache' / (stage + '.json')


def read_snapshot(deck, stage):
    path = snapshot_path(deck, stage)
    if not path.exists():
        return {'schema_version': 1, 'stage': stage, 'pages': {}}
    return json.loads(path.read_text(encoding='utf-8'))


def page_name(path):
    return Path(path).stem


def dirty_pages(deck, stage, files, outputs=None):
    previous = read_snapshot(deck, stage).get('pages') or {}
    outputs = outputs or {}
    dirty = []
    for path in files:
        name = page_name(path)
        output = outputs.get(name)
        fresh = previous.get(name) == source_key(path)
        if output and not Path(output).is_file():
            fresh = False
        if not fresh:
            dirty.append(str(Path(path).resolve()))
    return dirty


def write_snapshot(deck, stage, files, outputs=None, extra=None):
    outputs = outputs or {}
    payload = {
        'schema_version': 1,
        'stage': stage,
        'updated_at': datetime.now(timezone.utc).isoformat(),
        'pages': {page_name(path): source_key(path) for path in files},
        'outputs': {page_name(path): str(outputs[page_name(path)]) for path in files if page_name(path) in outputs},
    }
    if extra:
        payload.update(extra)
    path = snapshot_path(deck, stage)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return payload


def expand_files(patterns):
    import glob
    files = []
    for pattern in patterns:
        files.extend(sorted(glob.glob(pattern)) or [pattern])
    return [str(Path(path).resolve()) for path in files]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest='command', required=True)
    for name in ('status', 'dirty', 'mark'):
        parser = sub.add_parser(name)
        parser.add_argument('--deck', required=True)
        parser.add_argument('--stage', required=True)
        parser.add_argument('--out', default='')
        parser.add_argument('pages', nargs='+')
    args = ap.parse_args(argv)
    files = expand_files(args.pages)
    outputs = {}
    if args.out:
        for path in files:
            outputs[page_name(path)] = str(Path(args.out) / (page_name(path) + '.png'))
    if args.command == 'dirty':
        dirty = dirty_pages(args.deck, args.stage, files, outputs)
        print(json.dumps({'dirty': dirty, 'count': len(dirty)}, ensure_ascii=False, indent=2))
        return 0
    if args.command == 'status':
        dirty = dirty_pages(args.deck, args.stage, files, outputs)
        print(json.dumps({'fresh': not dirty, 'dirty': dirty, 'count': len(dirty)}, ensure_ascii=False, indent=2))
        return 0
    payload = write_snapshot(args.deck, args.stage, files, outputs)
    print(json.dumps({'stage': args.stage, 'pages': len(payload['pages'])}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
