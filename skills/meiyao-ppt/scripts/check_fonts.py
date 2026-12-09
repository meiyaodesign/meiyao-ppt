# -*- coding: utf-8 -*-
"""Check whether the fonts a deck needs are available on this machine.

Reads HTML/CSS font-family + @font-face declarations, or the fonts used by a
.pptx, and reports missing families with fallbacks. The PPTX itself only stores
font names; if the recipient lacks them, PowerPoint substitutes — this script
catches that before delivery.

Usage:
    python3 check_fonts.py slides/ --out build/fonts
    python3 check_fonts.py deck.pptx --out build/fonts --strict
"""
import argparse
import os
import re
from pathlib import Path

FONT_FILES = {
    '阿里巴巴普惠体 3.0': ['AlibabaPuHuiTi-3-55-Regular.otf',
                         'AlibabaPuHuiTi-3-85-Bold.otf',
                         'AlibabaPuHuiTi-3-105-Heavy.otf',
                         'AlibabaPuHuiTi-3-115-Black.otf'],
    'D-DIN-PRO': ['D-DIN-PRO-400-Regular.otf', 'D-DIN-PRO-500-Medium.otf',
                  'D-DIN-PRO-700-Bold.otf', 'D-DIN-PRO-900-Heavy.otf'],
    'Montserrat': ['Montserrat-Regular.otf', 'Montserrat-Bold.otf',
                   'Montserrat-Black.otf'],
    'Bebas Neue': ['BebasNeue-Regular.otf', 'BebasNeue-Bold.otf'],
}
FALLBACK = {
    '阿里巴巴普惠体 3.0': 'Microsoft YaHei / PingFang SC / Noto Sans CJK SC',
    'D-DIN-PRO': 'Arial / Segoe UI / DIN Alternate',
    'Montserrat': 'Arial / Segoe UI / Helvetica',
    'Bebas Neue': 'Arial Narrow / Impact / Arial',
}
def _search_dirs():
    from platform_compat import font_dirs
    return [d for d in font_dirs() if d.is_dir()]
ALIASES = {
    'Alibaba PuHuiTi 3.0': '阿里巴巴普惠体 3.0',
    'Alibaba PuHuiTi': '阿里巴巴普惠体 3.0',
    '阿里巴巴普惠体': '阿里巴巴普惠体 3.0',
    'APHT Black': '阿里巴巴普惠体 3.0',
    'APHT Heavy': '阿里巴巴普惠体 3.0',
    'APHT Reg': '阿里巴巴普惠体 3.0',
    'APHT': '阿里巴巴普惠体 3.0',
    'D-DIN': 'D-DIN-PRO',
    'DIN': 'D-DIN-PRO',
    'DDIN Mid': 'D-DIN-PRO',
    'DDIN': 'D-DIN-PRO',
    'Montserrat Black': 'Montserrat',
    'Mont Black': 'Montserrat',
    'Mont': 'Montserrat',
    'Bebas': 'Bebas Neue',
}


def installed_files():
    out = {}
    for d in _search_dirs():
        for p in d.rglob('*'):
            if p.suffix.lower() in ('.otf', '.ttf', '.ttc', '.otc'):
                out.setdefault(p.name, []).append(p)
    return out


def installed_families():
    files = installed_files()
    found = {}
    for fam, names in FONT_FILES.items():
        hit = [files[n][0] for n in names if n in files]
        if hit:
            found[fam] = hit
    return found, files


def norm(fam):
    f = (fam or '').strip().strip('"\'')
    return ALIASES.get(f, f)


def scan_html(paths):
    fams = set()
    for p in paths:
        text = p.read_text(encoding='utf-8', errors='ignore')
        for m in re.finditer(r'font-family\s*:\s*([^;}]+)', text, re.I):
            for f in m.group(1).split(','):
                f = norm(f)
                if f and f.lower() not in ('inherit', 'sans-serif', 'serif', 'system-ui',
                                           'monospace', 'cursive', 'fantasy'):
                    fams.add(f)
        for m in re.finditer(r'@font-face\{[^}]*font-family\s*:\s*["\']?([^;"\'}]+)',
                             text, re.I):
            f = norm(m.group(1))
            if f:
                fams.add(f)
    return fams


def scan_pptx(path):
    from pptx import Presentation
    fams = set()
    prs = Presentation(str(path))
    for slide in prs.slides:
        for sh in slide.shapes:
            if not getattr(sh, 'has_text_frame', False):
                continue
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    if r.font.name:
                        fams.add(norm(r.font.name))
    return fams


def main(argv=None):
    ap = argparse.ArgumentParser(description='check font availability for HTML or PPTX')
    ap.add_argument('target', help='folder of HTML/CSS or a .pptx')
    ap.add_argument('--out', default='build/fonts')
    ap.add_argument('--strict', action='store_true', help='exit 1 if any known font is missing')
    args = ap.parse_args(argv)

    target = Path(args.target)
    if target.suffix.lower() == '.pptx':
        wanted = scan_pptx(target)
        source = 'PPTX'
    else:
        files = list(target.glob('*.html')) + list(target.glob('*.css'))
        wanted = scan_html(files)
        source = '%d HTML/CSS files' % len(files)

    found, files = installed_families()
    missing = []
    lines = ['# 字体检查', '', '来源：`%s`（%s）' % (target, source), '',
             '| 字体 | 状态 | 本机文件 / fallback |', '| --- | --- | --- |']
    for fam in sorted(wanted):
        if fam in found:
            lines.append('| %s | OK | `%s` |' % (fam, found[fam][0].name))
        else:
            # a family may be present under a different filename; check names
            guesses = [n for names in FONT_FILES.values() for n in names if fam.lower() in n.lower()]
            present = [files[g][0].name for g in guesses if g in files]
            if present:
                lines.append('| %s | OK | `%s` |' % (fam, present[0]))
            else:
                missing.append(fam)
                lines.append('| %s | MISSING | %s |' % (fam, FALLBACK.get(fam, '系统默认')))
    lines += ['', '## 交付建议', '']
    if missing:
        lines.append('- 本机缺：%s' % '、'.join(missing))
        lines.append('- 要么安装字体，要么在 `style.md` 里把字体换成 fallback，并重跑代表页。')
        lines.append('- PPTX 不会自动携带字体；收件人机器也要确认。')
    else:
        lines.append('- 所有检测到的字体在本机可用；仍需在目标机器确认一次。')

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'font-report.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))
    print('saved %s' % (out / 'font-report.md'))
    if args.strict and missing:
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
