# -*- coding: utf-8 -*-
"""Make @font-face file URLs portable across machines and platforms.

The starters carry macOS user paths from the original author. On another
machine we rewrite them to a font directory that actually exists. If the
requested file is missing, the @font-face rule is left alone and CSS
font-family fallbacks take over; check_fonts.py reports it.
"""
import re
from pathlib import Path

import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from platform_compat import file_url, font_dirs, font_install_hint

_FONT_URL = re.compile(r'file:///[^)\'"]+/([^/)\'"]+)')


def home_font_dir():
    dirs = font_dirs()
    return dirs[0] if dirs else Path.home()


def _find_font(filename):
    for d in font_dirs():
        if not d.is_dir():
            continue
        p = d / filename
        if p.is_file():
            return p
        for q in d.rglob(filename):
            if q.is_file():
                return q
    return None


def rewrite(text):
    def sub(m):
        found = _find_font(m.group(1))
        if found:
            return file_url(found)
        return m.group(0)
    return _FONT_URL.sub(sub, text)


def rewrite_file(path):
    p = Path(path)
    if not p.is_file():
        return False
    text = p.read_text(encoding='utf-8', errors='ignore')
    new = rewrite(text)
    if new != text:
        p.write_text(new, encoding='utf-8')
        return True
    return False


def missing_fonts(text):
    names = []
    for m in _FONT_URL.finditer(text):
        if not _find_font(m.group(1)):
            names.append(m.group(1))
    return sorted(set(names))


def install_hint():
    return font_install_hint()
