"""Normalize unavailable template fonts while preserving original slide objects."""
import argparse
import json
from pathlib import Path
import zipfile
from lxml import etree as ET
from font_support import scan_fonts, matching_faces
from platform_compat import font_dirs


def normalize(source, target, policy):
    faces = scan_fonts(font_dirs())
    changes = {}
    active = {name: row for name, row in policy.items() if not matching_faces(name, faces)}
    for row in active.values():
        if not matching_faces(row['typeface'], faces):
            raise ValueError('替换字体尚不可用：' + row['typeface'])
    source, target = Path(source).resolve(), Path(target).resolve()
    if source == target:
        raise ValueError('请将规范化副本写入新路径，保留输入模板')
    target.parent.mkdir(parents=True, exist_ok=True)
    P = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
    A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(target, 'w') as output:
        for item in original.infolist():
            data = original.read(item.filename)
            if item.filename.startswith('ppt/') and item.filename.endswith('.xml'):
                root = ET.fromstring(data)
                changed = False
                for embedded in list(root.iter(P + 'embeddedFont')):
                    font = embedded.find(P + 'font')
                    if font is not None and font.get('typeface') in active:
                        embedded.getparent().remove(embedded)
                        changed = True
                for node in root.iter():
                    name = node.get('typeface')
                    if name not in active:
                        continue
                    row = active[name]
                    node.set('typeface', row['typeface'])
                    if row.get('italic') and node.getparent().tag in (A+'rPr', A+'defRPr', A+'endParaRPr'):
                        node.getparent().set('i', '1')
                    changes[name] = changes.get(name, 0) + 1
                    changed = True
                if changed:
                    data = ET.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)
            output.writestr(item, data)
    return {'status': 'normalized', 'font_names_changed': len(changes),
            'declarations_changed': sum(changes.values()), 'output': str(target)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('source')
    ap.add_argument('--out', required=True)
    ap.add_argument('--policy', default=str(Path(__file__).resolve().parents[1] / 'assets/fonts/fallback-policy.json'))
    args = ap.parse_args()
    policy = json.loads(Path(args.policy).read_text())['fallbacks']
    print(json.dumps(normalize(args.source, args.out, policy), ensure_ascii=False))


if __name__ == '__main__':
    main()
