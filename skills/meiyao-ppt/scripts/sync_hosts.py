#!/usr/bin/env python3
"""One-way local release. Preview by default; --apply tests a snapshot before publishing."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

HOME = Path.home()
SOURCE = HOME / '.gemini/config/plugins/meiyao-ppt/skills/meiyao-ppt'
HOSTS = {
    'codex': HOME / '.codex/skills/meiyao-ppt',
    'qoder-cn': HOME / '.qoder-cn/skills/meiyao-ppt',
    'qoder': HOME / '.qoder/skills/meiyao-ppt',
    'deepseek': HOME / 'Documents/deepseek-harness/default-workspace/dsh-plugin-meiyao-ppt/skill',
}
STATE = '.meiyao-sync.json'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def manifest(root):
    files = [root / 'SKILL.md', root / 'SKILL_VERSION']
    for name in ('scripts', 'references', 'tests', 'bin'):
        folder = root / name
        if not folder.is_dir():
            raise SystemExit(f'缺少主版本目录：{folder}')
        for p in folder.rglob('*'):
            if any(part.startswith('.') or part in ('_cache', '__pycache__') for part in p.relative_to(root).parts):
                continue
            if p.is_file() and p.suffix not in ('.pyc', '.pyo', '.log', '.tmp'):
                files.append(p)
    result = {}
    for p in sorted(files):
        if p.resolve() != p.absolute() or not p.is_file():
            raise SystemExit(f'主版本文件缺失或使用链接：{p}')
        result[str(p.relative_to(root))] = digest(p)
    return result


def inspect_host(root, files):
    if root.resolve() != root.absolute():
        raise SystemExit(f'宿主目录含符号链接，需手工检查：{root}')
    metadata = root / STATE
    if metadata.is_symlink():
        raise SystemExit(f'同步状态不能是软链接：{metadata}')
    state = json.loads(metadata.read_text()) if metadata.exists() else {}
    base = state.get('files', {})
    changes, conflicts = {}, []
    for name, wanted in files.items():
        p = root / name
        if p.resolve() != p.absolute() or (p.exists() and not p.is_file()):
            raise SystemExit(f'目标文件路径异常：{p}')
        current = digest(p)
        if current == wanted:
            continue
        changes[name] = current
        if base.get(name) != current:
            conflicts.append(name)
    return changes, conflicts, digest(metadata)


def copy_checked(src, dst, expected):
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dst.parent) as tmp:
        candidate = Path(tmp) / 'copy'
        shutil.copy2(src, candidate)
        if digest(candidate) != expected:
            raise SystemExit(f'校验失败：{src}')
        os.replace(candidate, dst)


def release(source, hosts, apply=False, test=False, approve='', assets=None):
    files = manifest(source)
    version = (source / 'SKILL_VERSION').read_text().strip()
    if not version:
        raise SystemExit('缺少版本号')
    print(f'唯一主版本：{source}  版本 {version}  管理 {len(files)} 个文件', flush=True)
    plans = {}
    for host, root in hosts.items():
        if root.resolve() == source.resolve():
            raise SystemExit('禁止同步到主版本自身')
        if not root.is_dir():
            print(f'{host}: 未安装，跳过')
            continue
        if not (root / 'SKILL.md').is_file():
            raise SystemExit(f'目标不是已安装技能：{root}')
        changed, conflicts, previous = inspect_host(root, files)
        plans[host] = (changed, conflicts, previous)
        print(f'{host}: 变化 {len(changed)}，冲突 {len(conflicts)}')
        for name in sorted(changed):
            print('  ' + ('[冲突] ' if name in conflicts else '[更新] ') + name)
    key = hashlib.sha256(json.dumps([files, plans], sort_keys=True).encode()).hexdigest()
    conflict = any(c for _, c, _ in plans.values())
    if conflict:
        print('核对并合并差异后，若明确采用主版本覆盖以上冲突，追加 --approve-plan ' + key)
        if apply and approve != key:
            raise SystemExit('计划未获确认或已发生变化，未写入任何宿主。')
    if not (apply or test):
        return key
    with tempfile.TemporaryDirectory(prefix='meiyao-release-') as tmp:
        snapshot = Path(tmp).resolve() / 'main'
        for name, sha in files.items():
            copy_checked(source / name, snapshot / name, sha)
        shared = assets or HOME / '.meiyao-ppt-assets'
        if not (shared / 'templates/catalog.json').is_file():
            raise SystemExit('本机缺少完整共享模板库；不会修改现有 assets。')
        (snapshot / 'assets').symlink_to(shared, target_is_directory=True)
        subprocess.run([sys.executable, '-B', str(snapshot / 'scripts/test_skill.py'),
                        '--level', 'all', '--timeout', '240'], check=True, cwd=snapshot,
                       env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
        if not apply:
            return key
        if manifest(source) != files or manifest(snapshot) != files:
            raise SystemExit('测试中主版本或快照发生变化，停止发布。')
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
        if any(inspect_host(hosts[h], files) != p for h, p in plans.items()):
            raise SystemExit('回归测试期间宿主变化，未发布。')
        for host, plan in plans.items():
            root = hosts[host]
            changes, _, prior = plan
            if inspect_host(root, files) != plan:
                raise SystemExit(f'{host} 测试期间发生变化，停止发布')
            if not changes and prior:
                state = json.loads((root / STATE).read_text())
                if state.get('files') == files and state.get('source') == str(source):
                    continue
            backup = root / '.meiyao-backups' / stamp
            if backup.resolve() != backup.absolute():
                raise SystemExit(f'备份路径异常：{backup}')
            backup.mkdir(parents=True, exist_ok=False)
            old = dict(changes, **{STATE: prior})
            (backup / 'prior.json').write_text(json.dumps(old, indent=2))
            for name, sha in old.items():
                if sha:
                    copy_checked(root / name, backup / name, sha)
            if inspect_host(root, files) != plan:
                raise SystemExit(f'{host} 备份期间发生变化，停止发布')
            for name in changes:
                if digest(root / name) != changes[name]:
                    raise SystemExit(f'{host} 文件发生变化：{name}')
                copy_checked(snapshot / name, root / name, files[name])
            if inspect_host(root, files)[0]:
                raise SystemExit(f'{host} 校验失败，请核对备份 {backup}')
            meta = Path(tmp) / 'state.json'
            meta.write_text(json.dumps({'source': str(source), 'version': version,
                                       'released': stamp, 'files': files}, indent=2))
            copy_checked(meta, root / STATE, digest(meta))
            print(f'{host}: SHA-256 核对通过；备份 {backup}')
    return key


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--apply', action='store_true', help='通过全量测试后发布')
    ap.add_argument('--test', action='store_true', help='运行隔离全量回归，默认不发布')
    ap.add_argument('--approve-plan', default='', help='仅确认指定哈希的冲突计划')
    args = ap.parse_args()
    if not (SOURCE / 'scripts/sync_hosts.py').is_file():
        ap.error('未找到反重力插件安装版，禁止回退到已安装副本')
    if Path(__file__).resolve() != (SOURCE / 'scripts/sync_hosts.py').resolve():
        # Installed copies never publish their own files or stale release logic.
        raise SystemExit(subprocess.call([sys.executable, '-B', str(SOURCE / 'scripts/sync_hosts.py'), *sys.argv[1:]]))
    release(SOURCE, HOSTS, args.apply, args.test, args.approve_plan)


if __name__ == '__main__':
    main()
