# -*- coding: utf-8 -*-
"""Package the exact fonts a deck uses, with one-click install scripts.

These fonts cannot legally be embedded for editing (fsType = preview/print),
so the compliant fix is a font pack: recipient installs once, then opens the
pptx. Keeps the visual language and avoids license violations.

Usage:
    python3 font_pack.py --out delivery/font-pack
    python3 font_pack.py --out delivery/font-pack --font /path/to/MyFont.otf
"""
import argparse
import shutil
from pathlib import Path

DEFAULT_FONTS = [
    'AlibabaPuHuiTi-3-55-Regular.otf',
    'AlibabaPuHuiTi-3-85-Bold.otf',
    'AlibabaPuHuiTi-3-105-Heavy.otf',
    'AlibabaPuHuiTi-3-115-Black.otf',
    'D-DIN-PRO-400-Regular.otf',
    'D-DIN-PRO-500-Medium.otf',
    'D-DIN-PRO-700-Bold.otf',
    'D-DIN-PRO-900-Heavy.otf',
    'Montserrat-Regular.otf',
    'Montserrat-Bold.otf',
    'Montserrat-Black.otf',
    'BebasNeue-Regular.ttf',
]
def find(name):
    from platform_compat import font_dirs
    for d in font_dirs():
        if not d.is_dir():
            continue
        p = d / name
        if p.exists():
            return p
        for q in d.rglob(name):
            if q.exists():
                return q
    return None


def font_info(path):
    try:
        from fontTools.ttLib import TTFont
        f = TTFont(str(path), lazy=True)
        fs = f['OS/2'].fsType
        fmt = 'CFF/OTF' if 'CFF ' in f else 'TrueType'
        if fs & 0x0008:
            perm = '可安装嵌入'
        elif fs & 0x0200:
            perm = '可编辑嵌入'
        elif fs & 0x0004:
            perm = '仅预览/打印嵌入'
        elif fs & 0x0002:
            perm = '禁止嵌入'
        else:
            perm = '未声明'
        return fmt, fs, perm
    except Exception:  # noqa: BLE001
        return '未知', None, '未知'


MAC = '''#!/bin/bash
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/Library/Fonts"
cp "$DIR"/fonts/* "$HOME/Library/Fonts/"
atsutil databases -removeUser 2>/dev/null || true
echo "字体已安装到 ~/Library/Fonts；重新打开 PowerPoint 即可。"
'''

WIN = '''$dst = Join-Path $env:LOCALAPPDATA "Microsoft\\Windows\\Fonts"
New-Item -ItemType Directory -Force -Path $dst | Out-Null
Copy-Item "$PSScriptRoot\\fonts\\*" $dst -Force
Write-Host "字体已复制到 $dst；重新打开 PowerPoint 即可。"
'''


def main(argv=None):
    ap = argparse.ArgumentParser(description='package deck fonts + install scripts')
    ap.add_argument('--out', default='build/font-pack')
    ap.add_argument('--font', action='append', default=[],
                    help='extra font file path (repeatable)')
    args = ap.parse_args(argv)

    out = Path(args.out)
    fonts_dir = out / 'fonts'
    fonts_dir.mkdir(parents=True, exist_ok=True)
    found, missing = [], []
    for name in DEFAULT_FONTS:
        p = find(name)
        if p:
            found.append(p)
        else:
            missing.append(name)
    for raw in args.font:
        p = Path(raw).expanduser()
        if p.exists():
            found.append(p)
        else:
            missing.append(raw)

    rows = []
    for p in found:
        dst = fonts_dir / p.name
        if not dst.exists() or dst.stat().st_size != p.stat().st_size:
            shutil.copy2(p, dst)
        fmt, fs, perm = font_info(p)
        rows.append((p.name, fmt, fs, perm))

    (out / 'install-fonts.command').write_text(MAC, encoding='utf-8')
    (out / 'install-fonts.command').chmod(0o755)
    (out / 'install-fonts.ps1').write_text(WIN, encoding='utf-8')
    (out / 'install-fonts.bat').write_text(
        '@echo off\r\npowershell -ExecutionPolicy Bypass -File "%~dp0install-fonts.ps1"\r\n'
        'pause\r\n', encoding='utf-8')

    lines = ['# 字体包', '',
             '这份 deck 使用以下字体。请先安装字体，再打开 PPTX；否则 PowerPoint 会替换字体，版式会变。', '',
             '| 字体文件 | 格式 | fsType | 嵌入权限 |', '| --- | --- | --- | --- |']
    for name, fmt, fs, perm in rows:
        lines.append('| %s | %s | %s | %s |' % (name, fmt, fs if fs is not None else '—', perm))
    if missing:
        lines += ['', '## 缺失', ''] + ['- ' + m for m in missing]
    lines += ['', '## 安装', '',
              '- macOS：双击 `install-fonts.command`（如被拦截：右键 → 打开）。',
              '- Windows：右键 `install-fonts.ps1` → 使用 PowerShell 运行。',
              '- 安装后重启 PowerPoint / Keynote。',
              '', '## 授权说明', '',
              '- 若 fsType 为“仅预览/打印嵌入”或“禁止嵌入”，不要把字体嵌进 PPTX；',
              '  只分发字体包，并确认你有权把字体文件交给听众。',
              '- 没有授权时，改用可嵌入的开源字体（如 Noto Sans SC / 思源黑体）并重做代表页。']
    (out / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')

    zip_path = out.with_suffix('.zip')
    shutil.make_archive(str(out), 'zip', root_dir=out.parent, base_dir=out.name)
    print('saved %s (fonts %d, missing %d)' % (out, len(found), len(missing)))
    print('zip %s' % zip_path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
