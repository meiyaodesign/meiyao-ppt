"""Resolve Office theme fonts and inspect real font faces, including collections."""
import json
import os
from pathlib import Path
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile

A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'


def normalized(name):
    return ''.join(c for c in name.casefold() if c.isalnum())


def resolve_theme_font(name, fonts):
    match = re.fullmatch(r'\+(mj|mn)-(lt|ea|cs)', name or '')
    if not match:
        return name
    role = 'majorFont' if match[1] == 'mj' else 'minorFont'
    key = {'lt': 'latin', 'ea': 'ea', 'cs': 'cs'}[match[2]]
    row = fonts.get(role) or {}
    return row.get(key) or row.get('latin') or name


def pptx_fonts(path):
    """Resolve aliases against each slide master's own theme, not theme1 globally."""
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        relations = {}
        themes = {}
        for part in names:
            if not part.endswith('.xml') or '/theme/' not in part:
                continue
            root = ET.fromstring(z.read(part))
            fonts = {}
            for role in ('majorFont', 'minorFont'):
                node = root.find('.//' + A + role)
                if node is None:
                    continue
                row = {k: (node.find(A + k).get('typeface') if node.find(A + k) is not None else '')
                       for k in ('latin', 'ea', 'cs')}
                if not row['ea']:
                    hans = node.find(A + 'font[@script="Hans"]')
                    if hans is not None:
                        row['ea'] = hans.get('typeface')
                fonts[role] = row
            themes[part] = fonts
        default = themes.get('ppt/theme/theme1.xml') or next(iter(themes.values()), {})

        def theme_for(part, visited=None):
            visited = set() if visited is None else visited
            if part in visited:
                return default
            visited.add(part)
            if part in themes:
                return themes[part]
            if part not in relations:
                folder, filename = posixpath.split(part)
                rp = posixpath.join(folder, '_rels', filename + '.rels')
                links = []
                if rp in names:
                    for r in ET.fromstring(z.read(rp)):
                        if r.get('TargetMode') == 'External':
                            continue
                        if r.get('Type', '').rsplit('/', 1)[-1] in ('theme', 'slideMaster', 'slideLayout'):
                            target = r.get('Target', '')
                            links.append(target.lstrip('/') if target.startswith('/') else
                                         posixpath.normpath(posixpath.join(folder, target)))
                relations[part] = links
            for target in relations[part]:
                return theme_for(target, visited)
            return default

        result = set()
        for part in sorted(names):
            if not part.endswith('.xml') or not any('/' + k + '/' in part for k in ('slides', 'slideLayouts', 'slideMasters')):
                continue
            theme = theme_for(part)
            for node in ET.fromstring(z.read(part)).iter():
                name = node.get('typeface')
                if name:
                    result.add(resolve_theme_font(name, theme))
        return sorted(result)


def extra_mac_font_dirs():
    if os.sys.platform != 'darwin':
        return []
    home = Path.home()
    base = home / 'Library/Containers/com.kingsoft.wpsoffice.mac/Data'
    return [Path('/System/Library/AssetsV2/com_apple_MobileAsset_Font8'),
            Path('/System/Library/AssetsV2/com_apple_MobileAsset_Font7'),
            base / '.kingsoft/office6/docerFonts',
            base / '.kingsoft/office6/data/fonts/extend_font',
            # hiddenfonts often contains document-only subsets; never count it
            # as a complete installed family.
            Path('/Applications/wpsoffice.app/Contents/Resources/office6/fonts')]


def scan_fonts(directories):
    from fontTools.ttLib import TTCollection, TTFont
    rows, seen = [], set()
    for directory in directories:
        for root, _, files in os.walk(directory, onerror=lambda e: None):
            for filename in files:
                path = Path(root) / filename
                if path.suffix.lower() not in ('.otf', '.ttf', '.ttc', '.otc') or filename.startswith('._'):
                    continue
                key = str(path.resolve())
                if key in seen:
                    continue
                seen.add(key)
                collection = None
                single = None
                try:
                    if path.suffix.lower() in ('.ttc', '.otc'):
                        collection = TTCollection(path, lazy=True)
                        readers = collection.fonts
                    else:
                        single = TTFont(path, lazy=True)
                        readers = [single]
                    for index, font in enumerate(readers):
                        # Do not close individual collection faces: they share
                        # one reader. Closing face 0 loses PingFang SC etc.
                        names, families = set(), set()
                        for record in font['name'].names:
                            if record.nameID not in (1, 4, 6, 16):
                                continue
                            try:
                                value = record.toUnicode()
                            except (UnicodeError, LookupError):
                                continue
                            names.add(value)
                            if record.nameID in (1, 16):
                                families.add(value)
                        family = font['name'].getBestFamilyName()
                        style = font['name'].getBestSubFamilyName()
                        os2 = font.get('OS/2')
                        rows.append(dict(path=str(path), index=index, names=sorted(names), families=sorted(families),
                                         family=family, style=style,
                                         weight=os2.usWeightClass if os2 else 400,
                                         italic=bool(os2.fsSelection & 1) if os2 else bool(font['head'].macStyle & 2)))
                except Exception:
                    continue
                finally:
                    if collection:
                        collection.close()
                    elif single:
                        single.close()
    return rows


def matching_faces(name, rows):
    key = normalized(name)
    found = []
    for row in rows:
        keys = {normalized(n) for n in row['names']}
        # Regular is often omitted from a full name. It is a face name alias,
        # not permission to substitute a different font family or version.
        for family in row.get('families', [row['family']]):
            keys.add(normalized(family + ' ' + row['style']))
        if key in keys:
            found.append(row)
    return sorted(found, key=lambda r: (r['italic'] != ('italic' in key or 'slant' in key),
                                       abs(r['weight'] - (400 if not any(w in key for w in ('bold', 'heavy', 'black', 'light', 'thin', 'medium')) else r['weight'])),
                                       'docerFonts' in r['path'], r['path'], r['index']))


def libreoffice_env():
    """Use the repaired user font configuration for fresh office processes."""
    env = os.environ.copy()
    config = Path.home() / '.config/fontconfig/fonts.conf'
    if os.sys.platform == 'darwin' and config.is_file():
        env['FONTCONFIG_FILE'] = str(config)
    return env
