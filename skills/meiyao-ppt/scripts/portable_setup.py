#!/usr/bin/env python3
"""Rebase bundled skill paths after moving the skill to another agent."""
import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SKILL_PATH = re.compile(
    r"""(?:[A-Za-z]:[\\/]+|/)[^"'\n<>`]*?[\\/]+skills[\\/]+meiyao-ppt(?=[\\/"'\s<>`]|$)""")
TEXT_SUFFIXES = {'.md', '.json', '.html', '.css', '.py', '.yaml', '.yml'}


def rebase(write=True):
    changed = 0
    hits = []
    replacement = ROOT.as_posix()
    for file in ROOT.rglob('*'):
        if not file.is_file() or file.resolve() == Path(__file__).resolve():
            continue
        if any(part in ('tests', 'decks', '__pycache__') for part in file.relative_to(ROOT).parts):
            continue
        if file.suffix.lower() not in TEXT_SUFFIXES:
            continue
        text = file.read_text(encoding='utf-8')
        updated = SKILL_PATH.sub(replacement, text)
        if updated != text:
            hits.append(file.relative_to(ROOT).as_posix())
            if write:
                file.write_text(updated, encoding='utf-8')
            changed += 1
    return changed, hits


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--dry-run', action='store_true', help='list matches without writing')
    mode.add_argument('--check', action='store_true', help='exit 1 when stale skill paths remain')
    args = parser.parse_args(argv)
    changed, hits = rebase(write=not (args.dry_run or args.check))
    print('Skill root:', ROOT)
    print(('Matches' if args.dry_run or args.check else 'Rebased files') + ':', changed)
    for hit in hits:
        print('  ' + hit)
    print('Original external material paths remain provenance only; use bundled source.file / crop paths.')
    return 1 if args.check and changed else 0


if __name__ == '__main__':
    raise SystemExit(main())
