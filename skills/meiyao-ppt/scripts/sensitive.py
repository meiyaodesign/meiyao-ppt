# -*- coding: utf-8 -*-
"""Scan a deck project for obvious sensitive strings before sharing.

This is a smoke test, not a DLP system: ID numbers, phone numbers, emails,
API keys, passwords and private-key headers.

Usage:
    python3 sensitive.py decks/x --out build/sensitive.md --strict
"""
import argparse
import json
import re
from pathlib import Path

PATTERNS = [
    ('身份证', re.compile(r'(?<!\d)\d{17}[\dXx](?!\d)')),
    ('手机号', re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)')),
    ('邮箱', re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')),
    ('API key', re.compile(r'(sk-[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,})')),
    ('私钥', re.compile(r'-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----')),
    ('密码字段', re.compile(r'(密码|口令|password|passwd|pwd)\s*[:=：]\s*\S+', re.I)),
]
EXTS = ('.md', '.txt', '.json', '.html', '.csv', '.py', '.yaml', '.yml')


def main(argv=None):
    ap = argparse.ArgumentParser(description='scan for sensitive strings')
    ap.add_argument('deck')
    ap.add_argument('--out', default='build/sensitive.md')
    ap.add_argument('--strict', action='store_true')
    args = ap.parse_args(argv)

    root = Path(args.deck)
    hits = []
    for p in root.rglob('*'):
        if p.suffix.lower() not in EXTS or '_build' in p.parts or '_cache' in p.parts:
            continue
        try:
            text = p.read_text(encoding='utf-8', errors='ignore')
        except OSError:
            continue
        for name, rx in PATTERNS:
            for m in rx.finditer(text):
                line = text.count('\n', 0, m.start()) + 1
                hits.append({'file': str(p.relative_to(root)), 'line': line,
                             'type': name, 'match': m.group(0)[:24]})

    lines = ['# 敏感信息扫描', '', '命中 %d 处' % len(hits), '',
             '| 文件 | 行 | 类型 | 片段 |', '| --- | --- | --- | --- |']
    for h in hits:
        lines.append('| %s | %d | %s | `%s` |' % (h['file'], h['line'], h['type'],
                                                  h['match'].replace('|', '/')))
    if not hits:
        lines.append('没有发现明显敏感信息。')
    lines += ['', '注意：这是正则 smoke test，不替代脱敏/法务审核。']
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))
    print('saved %s' % out)
    return 1 if (args.strict and hits) else 0


if __name__ == '__main__':
    raise SystemExit(main())
