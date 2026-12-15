# -*- coding: utf-8 -*-
"""Cross-platform runtime helpers for meiyao-ppt.

Windows/macOS/Linux differences live here so no script hardcodes
/Applications/Google Chrome.app or file:///Users/<name>/Library/Fonts.

Environment overrides:
    MEIYAO_CHROME         full path to Chrome/Chromium/Edge
    MEIYAO_FONT_DIR       extra font directory (repeat with os.pathsep)
    MEIYAO_PPT_ASSETS_DIR shared assets directory (fallback: <skill>/assets, ~/.meiyao-ppt-assets)
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent


def is_windows():
    return sys.platform.startswith('win')


def is_mac():
    return sys.platform == 'darwin'


def is_linux():
    return sys.platform.startswith('linux')


def _windows_candidates():
    roots = [os.environ.get('PROGRAMFILES'), os.environ.get('PROGRAMFILES(X86)'),
             os.environ.get('LOCALAPPDATA')]
    rel = [
        r'Google\Chrome\Application\chrome.exe',
        r'Microsoft\Edge\Application\msedge.exe',
        r'Chromium\Application\chrome.exe',
    ]
    out = []
    for root in roots:
        if not root:
            continue
        for tail in rel:
            out.append(str(Path(root) / tail))
    return out


def _mac_candidates():
    return [
        '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
        str(Path.home() / 'Applications/Google Chrome.app/Contents/MacOS/Google Chrome'),
        '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
        '/Applications/Chromium.app/Contents/MacOS/Chromium',
    ]


def _real_chrome_candidates():
    out = []
    if is_windows():
        out.extend(_windows_candidates())
    elif is_mac():
        out.extend(_mac_candidates())
    for name in ('google-chrome', 'google-chrome-stable', 'chromium',
                 'chromium-browser', 'microsoft-edge', 'msedge'):
        found = shutil.which(name)
        if found:
            out.append(found)
    return out


def _host_launcher():
    """Return bundled POSIX chrome-headless shim when a real browser is present."""
    if is_windows():
        return ''
    shim = HERE.parent / 'bin' / 'chrome-headless'
    if not (shim.is_file() and os.access(str(shim), os.X_OK)):
        return ''
    if os.environ.get('MEIYAO_CHROME_REAL'):
        return str(shim)
    for cand in _real_chrome_candidates():
        if Path(cand).expanduser().is_file():
            return str(shim)
    return ''


def chrome_candidates():
    out = []
    env = os.environ.get('MEIYAO_CHROME') or os.environ.get('CHROME_PATH')
    if env:
        out.append(env)
    shim = _host_launcher()
    if shim:
        out.append(shim)
    out.extend(_real_chrome_candidates())
    return out


def find_chrome(required=True):
    for cand in chrome_candidates():
        p = Path(cand).expanduser()
        if p.is_file():
            return str(p)
    if required:
        raise SystemExit(
            '找不到 Chrome/Chromium/Edge。请安装 Chrome，或设置 MEIYAO_CHROME '
            '指向浏览器可执行文件。')
    return ''


def find_soffice(required=False):
    candidates = []
    env = os.environ.get('MEIYAO_SOFFICE')
    if env:
        candidates.append(env)
    candidates += [
        str(Path.home() / 'Applications/LibreOffice.app/Contents/MacOS/soffice'),
        '/Applications/LibreOffice.app/Contents/MacOS/soffice',
        '/usr/local/bin/soffice',
        '/opt/homebrew/bin/soffice',
        r'C:\Program Files\LibreOffice\program\soffice.exe',
        r'C:\Program Files (x86)\LibreOffice\program\soffice.exe',
    ]
    found = shutil.which('soffice')
    if found:
        candidates.append(found)
    for candidate in candidates:
        path = Path(candidate).expanduser()
        if path.is_file():
            return str(path)
    if required:
        raise SystemExit('找不到 LibreOffice；请安装或设置 MEIYAO_SOFFICE')
    return ''


def chrome_version(chrome=''):
    chrome = chrome or find_chrome(required=False)
    if not chrome:
        return ''
    try:
        r = subprocess.run([chrome, '--version'], capture_output=True, text=True,
                           timeout=10)
        return (r.stdout or r.stderr).strip().splitlines()[0]
    except Exception:  # noqa: BLE001
        return ''


def _posix_abs(path):
    posix = Path(path).expanduser().resolve().as_posix()
    # Windows drive letters need a leading slash: file:///C:/Users/...
    if len(posix) >= 2 and posix[1] == ':' and posix[0].isalpha():
        posix = '/' + posix
    return posix.replace('\\', '/')


def file_url(path):
    """Local path -> browser-safe file:// URL (handles spaces, CJK, Windows drive)."""
    return 'file://' + quote(_posix_abs(path), safe='/:@')


def file_base_href(directory):
    return 'file://' + quote(_posix_abs(directory).rstrip('/') + '/', safe='/:@')


def find_assets_dir(skill_root=None, required=False):
    """Locate the shared meiyao-ppt assets directory without relying on a hardcoded symlink.

    Resolution order:
      1. MEIYAO_PPT_ASSETS_DIR / MEIYAO_ASSETS_DIR environment override
      2. <skill_root>/assets (only if it is an existing, non-broken directory)
      3. ~/.meiyao-ppt-assets (cross-host default shared assets location)
    """
    root = Path(skill_root) if skill_root else HERE.parent
    candidates = []
    for var in ('MEIYAO_PPT_ASSETS_DIR', 'MEIYAO_ASSETS_DIR'):
        raw = (os.environ.get(var) or '').strip()
        if raw:
            candidates.append(Path(raw).expanduser())
    candidates.append(root / 'assets')
    candidates.append(Path.home() / '.meiyao-ppt-assets')
    for cand in candidates:
        try:
            if cand.is_dir():
                return cand.resolve()
        except OSError:
            continue
    if required:
        raise SystemExit(
            '找不到 meiyao-ppt 素材库目录。请设置 MEIYAO_PPT_ASSETS_DIR，'
            '或将素材库放置到 ~/.meiyao-ppt-assets（或当前技能目录的 assets/ 下）。')
    return root / 'assets'


def font_dirs():
    dirs = []
    for raw in (os.environ.get('MEIYAO_FONT_DIR') or '').split(os.pathsep):
        if raw:
            dirs.append(Path(raw).expanduser())
    # bundled fonts first: makes Windows work without installing anything
    dirs.append(find_assets_dir() / 'fonts')
    if is_windows():
        local = os.environ.get('LOCALAPPDATA')
        if local:
            dirs.append(Path(local) / 'Microsoft/Windows/Fonts')
        windir = os.environ.get('WINDIR') or r'C:\Windows'
        dirs.append(Path(windir) / 'Fonts')
        dirs.append(Path.home() / 'AppData/Local/Microsoft/Windows/Fonts')
    elif is_mac():
        dirs += [Path.home() / 'Library/Fonts', Path('/Library/Fonts'),
                 Path('/System/Library/Fonts'),
                 Path('/System/Library/Fonts/Supplemental')]
        from font_support import extra_mac_font_dirs
        dirs += extra_mac_font_dirs()
    else:
        dirs += [Path.home() / '.local/share/fonts', Path.home() / '.fonts',
                 Path('/usr/share/fonts'), Path('/usr/local/share/fonts')]
    seen, out = set(), []
    for d in dirs:
        key = str(d)
        if key not in seen:
            seen.add(key)
            out.append(d)
    return out


def font_search():
    out = []
    for d in font_dirs():
        if d.is_dir():
            for p in d.rglob('*'):
                if p.suffix.lower() in ('.otf', '.ttf', '.ttc', '.otc'):
                    out.append(p)
    return out


_CJK_FALLBACK = {
    'windows': ['Microsoft YaHei', 'Microsoft YaHei UI', 'SimHei', 'Noto Sans CJK SC'],
    'mac': ['PingFang SC', 'Hiragino Sans GB', 'Songti SC'],
    'linux': ['Noto Sans CJK SC', 'Source Han Sans SC', 'WenQuanYi Micro Hei'],
}

_LATIN_FALLBACK = {
    'windows': ['Arial', 'Segoe UI', 'Helvetica'],
    'mac': ['Arial', 'Helvetica Neue', 'Helvetica'],
    'linux': ['DejaVu Sans', 'Liberation Sans', 'Arial'],
}


def platform_key():
    if is_windows():
        return 'windows'
    if is_mac():
        return 'mac'
    return 'linux'


def cjk_fonts():
    return list(_CJK_FALLBACK[platform_key()])


def latin_fonts():
    return list(_LATIN_FALLBACK[platform_key()])


def pil_font_candidates():
    """Preferred TrueType files for drawing labels on contact sheets."""
    names = []
    key = platform_key()
    if key == 'windows':
        windir = Path(os.environ.get('WINDIR') or r'C:\Windows')
        names += [windir / 'Fonts/msyh.ttc', windir / 'Fonts/msyhbd.ttc',
                  windir / 'Fonts/simhei.ttf', windir / 'Fonts/arial.ttf']
    elif key == 'mac':
        names += [Path.home() / 'Library/Fonts/AlibabaPuHuiTi-3-55-Regular.otf',
                  Path('/System/Library/Fonts/Hiragino Sans GB.ttc'),
                  Path('/System/Library/Fonts/Supplemental/Arial.ttf')]
    else:
        names += [Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
                  Path('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')]
    for p in font_search():
        if p.name.lower() in ('msyh.ttc', 'simhei.ttf', 'arial.ttf',
                              'notosanscjk-regular.ttc', 'dejavusans.ttf'):
            names.append(p)
    return names


def font_install_hint():
    if is_windows():
        return ('把 .ttf/.otf 拖进「设置 → 个性化 → 字体」，或复制到 '
                r'%LOCALAPPDATA%\Microsoft\Windows\Fonts')
    if is_mac():
        return '把字体复制到 ~/Library/Fonts 后重开 PowerPoint'
    return '把字体复制到 ~/.local/share/fonts 后运行 fc-cache -f'
