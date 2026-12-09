#!/usr/bin/env python3
"""Build full-deck previews from real PPTX renders, with source hash binding."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def build(templates, pdf_root=None, render_script=None):
    import fitz
    templates = Path(templates).resolve()
    catalog = json.loads((templates / 'catalog.json').read_text())
    total = 0
    for item in catalog['templates']:
        source = templates / item['path']
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        folder = templates / 'previews' / item['id']
        folder.mkdir(parents=True, exist_ok=True)
        if pdf_root:
            pdf = Path(pdf_root) / item['id'] / (source.stem + '.pdf')
        else:
            render_script = render_script or ROOT / 'scripts/real_render.py'
            cache = templates / 'previews' / '_render' / item['id']
            subprocess.run([sys.executable, str(render_script), str(source), '--out', str(cache)],
                           check=True, timeout=120)
            pdf = cache / (source.stem + '.pdf')
        pages = []
        with fitz.open(pdf) as doc:
            if len(doc) != item['slide_count']:
                raise ValueError('Preview page count differs: ' + item['id'])
            for index, page in enumerate(doc):
                scale = 1440 / page.rect.width
                pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
                image = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
                filename = '%02d.webp' % (index+1)
                image.save(folder / filename, 'WEBP', quality=80, method=5)
                pages.append({'no': index+1, 'src': 'previews/%s/%s' % (item['id'], filename),
                              'width': image.width, 'height': image.height})
        item['preview'] = {'source_sha256': digest, 'pages': pages}
        total += len(pages)
        print(item['id'], len(pages), flush=True)
    (templates / 'catalog.json').write_text(json.dumps(catalog, ensure_ascii=False, indent=2)+'\n')
    print('Built %d full-deck page previews' % total)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--templates', default=str(ROOT / 'assets/templates'))
    parser.add_argument('--pdf-root', help='Existing verified PDFs: ROOT/tNN/NAME.pdf')
    args = parser.parse_args()
    build(args.templates, args.pdf_root)
