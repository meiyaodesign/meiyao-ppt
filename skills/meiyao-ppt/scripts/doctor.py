# -*- coding: utf-8 -*-
"""Preflight: check everything the deck pipeline needs on this machine.

Usage:
    python3 doctor.py
    python3 doctor.py --strict --json build/doctor.json
"""
import argparse
import os
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path

import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from platform_compat import (find_chrome, find_soffice, chrome_version, font_dirs,
                             font_install_hint, is_windows, is_mac, is_linux, platform_key)
FONTS = [
    'AlibabaPuHuiTi-3-55-Regular.otf',
    'AlibabaPuHuiTi-3-85-Bold.otf',
    'D-DIN-PRO-400-Regular.otf',
    'Montserrat-Regular.otf',
]


def cmd(args):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=10)
        return r.returncode == 0, (r.stdout or r.stderr).strip().splitlines()[0] if (r.stdout or r.stderr) else ''
    except Exception as e:  # noqa: BLE001
        return False, str(e)


def main(argv=None):
    ap = argparse.ArgumentParser(description='preflight check for meiyao-ppt')
    ap.add_argument('--strict', action='store_true')
    ap.add_argument('--json', default='')
    assets_dir = Path(os.environ.get('MEIYAO_PPT_ASSETS_DIR') or (Path(__file__).resolve().parents[1] / 'assets'))
    ap.add_argument('--library', default=str(assets_dir / 'reference-library'))
    ap.add_argument('--deck', default='', help='按实际项目字体与渲染路径检查')
    ap.add_argument('--template', default='', help='PPTX 或已提取 template.json')
    ap.add_argument('--font', action='append', default=[])
    ap.add_argument('--probe', action='store_true', help='实际运行浏览器与 PPTX 字体样张')
    ap.add_argument('--manual-render-note', default='', help='已在 PowerPoint/Keynote 实际核对字体的记录')
    ap.add_argument('--safe-font', action='store_true', help='配合 build_deck --safe-font，按 Microsoft YaHei 核对预检字体')
    ap.add_argument('--force', action='store_true')
    args = ap.parse_args(argv)

    rows = []
    required_ok = True

    def add(name, ok, detail, required=False):
        nonlocal required_ok
        rows.append({'check': name, 'ok': ok, 'detail': detail, 'required': required})
        if required and not ok:
            required_ok = False

    add('python', True, platform.python_version(), True)
    for mod in ('pptx', 'PIL', 'lxml'):
        try:
            __import__(mod)
            add('python: ' + mod, True, 'installed', True)
        except Exception:  # noqa: BLE001
            add('python: ' + mod, False, 'missing', True)
    for mod in ('fontTools', 'openpyxl', 'pdfplumber', 'pypdfium2', 'fitz'):
        try:
            __import__(mod)
            add('python: ' + mod, True, 'installed')
        except Exception:  # noqa: BLE001
            add('python: ' + mod, False, 'optional')
    if not any(r['ok'] for r in rows if r['check'] in ('python: pypdfium2', 'python: fitz', 'python: pdfplumber')):
        add('pdf backend', False, '缺 PDF 库；pip install pypdfium2（macOS 仍可回退 PDFKit）', is_windows())

    chrome = find_chrome(required=False)
    add('chrome', bool(chrome), chrome_version(chrome) if chrome else
        'missing（设置 MEIYAO_CHROME 或安装 Chrome/Edge）', True)

    soffice = find_soffice(required=False)
    add('libreoffice', bool(soffice), cmd([soffice, '--version'])[1] if soffice else 'missing（真实渲染不可用）')

    if is_mac():
        ppt = Path('/Applications/Microsoft PowerPoint.app')
        keynote = Path('/Applications/Keynote.app')
        add('powerpoint', ppt.exists(), str(ppt))
        add('keynote', keynote.exists(), str(keynote))
        wps = Path('/Applications/wpsoffice.app/Contents/MacOS/wpscli')
        add('wps', wps.exists(), str(wps) if wps.exists() else 'missing（WPS 兼容性渲染不可用）')
    elif is_windows():
        ppt = shutil.which('POWERPNT.EXE') or ''
        wps = shutil.which('wpscli') or ''
        add('powerpoint', bool(ppt), ppt or 'missing（可选，真实渲染用 LibreOffice）')
        add('wps', bool(wps), wps or 'missing（可选）')

    swift = shutil.which('swiftc') if is_mac() else None
    add('swiftc', bool(swift), '可用' if swift else '跳过（Vision 仅 macOS）')
    vision_bin = Path(__file__).resolve().parent / 'bin' / 'vision_index'
    add('vision binary', vision_bin.exists() if is_mac() else True,
        str(vision_bin) if vision_bin.exists() else '首次运行 vision_index.py 自动编译')

    search = [str(d) for d in font_dirs()]
    for f in FONTS:
        p = next((Path(d) / f for d in search if (Path(d) / f).is_file()), None)
        add('font: ' + f, bool(p), str(p) if p else 'missing（%s）' % font_install_hint())

    lib = Path(args.library).expanduser()
    add('asset library', lib.exists(), str(lib))
    index = lib / '_refs/references.json'
    if not index.is_file():
        index = lib / '_index/index.json'
    add('asset index', index.is_file(), str(index))

    free_gb = shutil.disk_usage(str(Path.home())).free / (1024 ** 3)
    add('disk free', free_gb >= 2, '%.1f GB' % free_gb, True)

    lines = ['# 环境自检', '',
             '| 项 | 结果 | 说明 |', '| --- | --- | --- |']
    for r in rows:
        lines.append('| %s | %s | %s |' % (r['check'], 'OK' if r['ok'] else 'MISSING', r['detail']))
    lines += ['', '平台：%s' % platform_key(),
              '必需项：python / pptx / PIL / lxml / Chrome(或 Edge) / 磁盘 ≥2GB；其余缺失只影响对应功能。']
    text = '\n'.join(lines) + '\n'
    print(text)
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
        print('saved %s' % args.json)
    if args.deck:
        from task_preflight import check_task
        task = check_task(args.deck, args.template, args.font, args.probe, args.manual_render_note, args.force,
                          safe_font=args.safe_font)
        print('任务预检：' + task['status'], flush=True)
        for issue in task['issues']:
            print('  - ' + issue, flush=True)
        if args.strict and task['status'] != 'ready':
            return 1
    if args.strict and not required_ok:
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
