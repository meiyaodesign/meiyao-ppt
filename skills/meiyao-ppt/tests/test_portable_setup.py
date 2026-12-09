#!/usr/bin/env python3
"""Regression checks for portable skill path rebasing."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'portable_setup.py'


def fixture(root):
    scripts = root / 'scripts'
    assets = root / 'assets'
    scripts.mkdir(parents=True)
    assets.mkdir()
    script = scripts / 'portable_setup.py'
    shutil.copy2(SCRIPT, script)
    target = assets / 'paths.md'
    target.write_text('/Users/old/.codex/skills/meiyao-ppt/assets/example.png\n', encoding='utf-8')
    return script, target


def test_help_does_not_write_files():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        script, target = fixture(root)
        before = target.read_bytes()
        mtime = target.stat().st_mtime_ns
        result = subprocess.run([sys.executable, str(script), '--help'], capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        assert 'usage:' in result.stdout
        assert target.read_bytes() == before
        assert target.stat().st_mtime_ns == mtime


def test_rebase_accepts_previous_agent_root():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        script, target = fixture(root)
        result = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        assert 'Rebased files: 1' in result.stdout
        assert target.read_text(encoding='utf-8') == root.resolve().as_posix() + '/assets/example.png\n'


def main():
    test_help_does_not_write_files()
    test_rebase_accepts_previous_agent_root()
    print('PASS: portable setup help is read-only and previous agent roots are rebased.')


if __name__ == '__main__':
    main()
