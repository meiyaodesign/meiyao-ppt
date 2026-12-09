# -*- coding: utf-8 -*-
"""Create visual reference/candidate boards. Does not score or approve design."""
import argparse
import hashlib
import json
from pathlib import Path
from PIL import Image, ImageOps, ImageDraw, ImageFont


def build(candidate_paths, reference_paths, out, panel_width=800):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    panels, records = [], []
    for kind, paths in [('reference', reference_paths), ('candidate', candidate_paths)]:
        for path in paths:
            path = Path(path).resolve()
            with Image.open(path) as original:
                im = ImageOps.exif_transpose(original).convert('RGB')
                size = list(im.size)
                # Full canvas preserved; same fit scale for every slide ratio.
                thumb = ImageOps.contain(im, (panel_width, int(panel_width * 9 / 16)))
            panel = Image.new('RGB', (panel_width, int(panel_width * 9 / 16)), '#dce1e5')
            panel.paste(thumb, ((panel.width - thumb.width)//2, (panel.height-thumb.height)//2))
            panels.append(panel)
            records.append({'role': kind, 'source': str(path), 'size': size,
                            'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
    if not panels:
        raise ValueError('At least one candidate/reference image required')
    width = panel_width * 2
    row_h = panels[0].height + 56
    board = Image.new('RGB', (width, row_h * len(panels)), '#f4f6f7')
    draw = ImageDraw.Draw(board)
    for i, (panel, record) in enumerate(zip(panels, records)):
        draw.text((18, i*row_h+14), '%s %d | COLOR / GRAYSCALE' % (record['role'].upper(), i+1), fill='#152838')
        y = i*row_h + 48
        board.paste(panel, (0, y))
        board.paste(ImageOps.grayscale(panel).convert('RGB'), (panel_width, y))
    board.save(out/'board.png')
    report = {'status': 'observation-required', 'quality_score': None,
              'note': 'Comparisons only. File hashes and grayscale do not prove visual quality, content preservation, or user acceptance.',
              'panels': records}
    (out/'board.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--candidate', action='append', required=True, help='rendered slide PNG/JPG; repeat for alternatives')
    ap.add_argument('--reference', action='append', default=[], help='specific reference page image; repeat as needed')
    ap.add_argument('--out', required=True)
    ap.add_argument('--panel-width', type=int, default=800)
    args = ap.parse_args(argv)
    if not 320 <= args.panel_width <= 2400:
        ap.error('--panel-width must be 320..2400')
    try:
        report = build(args.candidate, args.reference, args.out, args.panel_width)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
    print('Board: %s; %d images; observation required, no aesthetic score.' % (Path(args.out)/'board.png', len(report['panels'])))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
