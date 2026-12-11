#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single-source sync script for meiyao-ppt across Antigravity, Codex, Qoder, and DeepSeek Harness.

Usage:
    python3 sync_hosts.py          # sync SKILL.md, references/, scripts/ + verify shared assets symlinks
    python3 sync_hosts.py --test   # also run regression tests after syncing
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent
HOME = Path.home()
SHARED_ASSETS = HOME / '.meiyao-ppt-assets'

HOST_TARGETS = [
    HOME / '.gemini/config/plugins/meiyao-ppt/skills/meiyao-ppt',
    HOME / '.codex/skills/meiyao-ppt',
    HOME / '.qoder-cn/skills/meiyao-ppt',
    HOME / '.qoder/skills/meiyao-ppt',
    HOME / 'Documents/deepseek-harness/default-workspace/dsh-plugin-meiyao-ppt/skill',
]


def sync_dir(src_sub: Path, dst_sub: Path):
    dst_sub.mkdir(parents=True, exist_ok=True)
    count = 0
    for p in src_sub.rglob('*'):
        if p.is_dir() or '__pycache__' in p.parts or p.name.startswith('.'):
            continue
        rel = p.relative_to(src_sub)
        target = dst_sub / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
        count += 1
    return count


def main():
    ap = argparse.ArgumentParser(description='Sync meiyao-ppt skill files across all local AI hosts')
    ap.add_argument('--test', action='store_true', help='Run test_pipeline.py and test_editable_mode.py after syncing')
    args = ap.parse_args()

    print(f'Canonical source: {SOURCE}')
    for target in HOST_TARGETS:
        if target.resolve() == SOURCE.resolve():
            continue
        if not target.exists():
            print(f'  [skip] {target} (not installed)')
            continue
        shutil.copy2(SOURCE / 'SKILL.md', target / 'SKILL.md')
        n_ref = sync_dir(SOURCE / 'references', target / 'references')
        n_scr = sync_dir(SOURCE / 'scripts', target / 'scripts')
        n_bin = sync_dir(SOURCE / 'bin', target / 'bin') if (SOURCE / 'bin').is_dir() else 0
        # Ensure shared assets symlink stays intact
        assets_link = target / 'assets'
        if SHARED_ASSETS.exists() and not assets_link.is_symlink():
            if assets_link.exists():
                shutil.rmtree(assets_link)
            assets_link.symlink_to(SHARED_ASSETS)
        bin_note = f' + {n_bin} bin' if n_bin else ''
        print(f'  [synced] {target} (SKILL.md + {n_ref} refs + {n_scr} scripts{bin_note})')

    if args.test:
        for t in ('test_pipeline.py', 'test_editable_mode.py', 'test_v2_upgrades.py'):
            tp = SOURCE / 'tests' / t
            if tp.exists():
                print(f'Running {t}...')
                subprocess.run([sys.executable, str(tp)], check=True)


if __name__ == '__main__':
    main()
