# -*- coding: utf-8 -*-
"""Extract reusable visual elements (icons / 3D / diagrams / decoration) from refs.

The manifest is intentionally explicit: a human or agent names the crop, its
semantics and its usage. Automatic page segmentation is not reliable enough for
3D objects and diagrams, so the script does the boring part (crop, cutout,
sidecar, index, contact sheet) and leaves the judgement in the manifest.

Usage:
    python3 extract_elements.py element-manifest.json \
      --out candidate-elements

Manifest item:
    {
      "id": "diagram-layered-platform",
      "src": "architecture/01-agent-platform-layered-architecture.jpg",
      "box": [0.02, 0.04, 0.98, 0.96],   # normalized, or pixels if any > 1
      "kind": "diagram",
      "family": "layered-platform",
      "semantics": ["platform", "architecture", "data"],
      "style": "flat-tech",
      "palette": "green-white",
      "usage": "...",
      "avoid": "...",
      "cutout": false,
      "notes": "..."
    }
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
from platform_compat import find_assets_dir

SKILL = HERE.parent
DEFAULT_REF_ROOT = find_assets_dir(SKILL) / 'reference-library'

KIND_ORDER = ['diagram', 'illustration-3d', 'icon', 'data-viz',
              'decoration', 'image-treatment']
KIND_COLOR = {
    'diagram': '#1E62FF',
    'illustration-3d': '#7B61FF',
    'icon': '#00A878',
    'data-viz': '#E08A00',
    'decoration': '#D6336C',
    'image-treatment': '#6B7280',
}


def load_font(size):
    try:
        from platform_compat import pil_font_candidates
        for path in pil_font_candidates():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                continue
    except Exception:  # noqa: BLE001
        pass
    return ImageFont.load_default()


def parse_box(box, w, h):
    if not box or len(box) != 4:
        return (0, 0, w, h)
    if all(v <= 1.0 for v in box):
        x0, y0, x1, y1 = [int(round(v * d)) for v, d in
                          zip(box, (w, h, w, h))]
    else:
        x0, y0, x1, y1 = [int(round(v)) for v in box]
    x0, x1 = max(0, min(x0, x1)), min(w, max(x0, x1))
    y0, y1 = max(0, min(y0, y1)), min(h, max(y0, y1))
    if x1 - x0 < 8 or y1 - y0 < 8:
        raise ValueError('crop too small: %s' % (box,))
    return x0, y0, x1, y1


def alpha_ratio(im):
    if im.mode != 'RGBA':
        return 1.0
    a = im.getchannel('A')
    hist = a.histogram()
    total = sum(hist) or 1
    return sum(hist[16:]) / float(total)


def checker(size, tile=14):
    im = Image.new('RGB', size, '#F7F7F7')
    d = ImageDraw.Draw(im)
    for y in range(0, size[1], tile):
        for x in range(0, size[0], tile):
            if (x // tile + y // tile) % 2:
                d.rectangle([x, y, x + tile - 1, y + tile - 1], fill='#E9E9E9')
    return im


def save_contact(items, out, cols=4, thumb=360, base=None):
    items = [it for it in items if it.get('file')]
    if not items:
        return None
    rows = (len(items) + cols - 1) // cols
    tw, th = thumb, round(thumb * 0.72)
    pad, head, label = 14, 40, 42
    sheet = Image.new('RGB', (pad + cols * (tw + pad),
                              head + rows * (th + label + pad) + pad), '#0E1624')
    d = ImageDraw.Draw(sheet)
    font = load_font(13)
    small = load_font(11)
    d.text((pad, 12), 'visual elements · %d' % len(items), font=load_font(18),
           fill='#FFFFFF')
    for i, it in enumerate(items):
        x = pad + (i % cols) * (tw + pad)
        y = head + (i // cols) * (th + label + pad)
        try:
            p = Path(it.get('path') or ((Path(base) / it['file']) if base else it['file']))
            im = Image.open(p)
            if im.mode == 'RGBA':
                bg = checker((tw, th))
                im.thumbnail((tw, th), Image.LANCZOS)
                bg.paste(im, ((tw - im.width) // 2, (th - im.height) // 2), im)
                im = bg
            else:
                im = im.convert('RGB')
                im.thumbnail((tw, th), Image.LANCZOS)
                tile = Image.new('RGB', (tw, th), '#F7F7F7')
                tile.paste(im, ((tw - im.width) // 2, (th - im.height) // 2))
                im = tile
            sheet.paste(im, (x, y))
        except Exception:  # noqa: BLE001
            d.rectangle([x, y, x + tw, y + th], fill='#1A2A3F')
        color = KIND_COLOR.get(it.get('kind'), '#9EC5FE')
        d.rectangle([x, y + th, x + tw, y + th + 4], fill=color)
        d.text((x + 2, y + th + 8), it['id'][:44], font=font, fill='#EAF3FF')
        d.text((x + 2, y + th + 24),
               '%s · %s' % (it.get('kind', ''), it.get('family', '')), font=small,
               fill='#9EC5FE')
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, optimize=True)
    return out


def write_sidecar(path, it):
    lines = [
        'element: %s' % it['id'],
        'kind: %s' % it.get('kind', ''),
        'family: %s' % it.get('family', ''),
        'semantics: %s' % ', '.join(it.get('semantics') or []),
        'style: %s' % it.get('style', ''),
        'palette: %s' % it.get('palette', ''),
        'background: %s' % it.get('background', ''),
        'usage: %s' % it.get('usage', ''),
        'avoid: %s' % it.get('avoid', ''),
        'isolated: %s' % ('true' if it.get('isolated') else 'false'),
        'status: %s' % it.get('status', 'pilot'),
        'source: %s' % it.get('source', ''),
        'crop: %s' % ','.join('%.3f' % v for v in it.get('crop', [])),
    ]
    if it.get('cutout_alpha') is not None:
        lines.append('cutout_alpha: %.3f' % it['cutout_alpha'])
    if it.get('notes'):
        lines.append('notes: %s' % it['notes'])
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main(argv=None):
    ap = argparse.ArgumentParser(description='extract visual elements from reference images')
    ap.add_argument('manifest')
    ap.add_argument('--out', required=True)
    ap.add_argument('--ref-root', default=str(DEFAULT_REF_ROOT))
    ap.add_argument('--no-contact', action='store_true')
    ap.add_argument('--strict', action='store_true')
    args = ap.parse_args(argv)

    manifest = json.loads(Path(args.manifest).read_text(encoding='utf-8'))
    items = manifest.get('elements') if isinstance(manifest, dict) else manifest
    ref_root = Path(args.ref_root)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    records, warnings = [], []
    for spec in items:
        src = (ref_root / spec['src']).resolve()
        if not src.exists():
            warnings.append('%s: source missing %s' % (spec.get('id'), src))
            continue
        im = Image.open(src).convert('RGB')
        try:
            box = parse_box(spec.get('box'), im.width, im.height)
        except ValueError as e:
            warnings.append('%s: %s' % (spec.get('id'), e))
            continue
        crop = im.crop(box)
        kind = spec.get('kind', 'diagram')
        target_dir = out / kind
        target_dir.mkdir(parents=True, exist_ok=True)
        dst = target_dir / (spec['id'] + ('.png' if spec.get('cutout') else '.jpg'))
        isolated = False
        cutout_alpha = None

        if spec.get('cutout'):
            tmp = target_dir / ('_' + spec['id'] + '-crop.png')
            crop.save(tmp)
            try:
                from cutout import cutout as do_cutout
                do_cutout(tmp, dst, thresh=int(spec.get('cutout_thresh', 16)),
                          feather=1.0, crop=True)
                test = Image.open(dst)
                ratio = alpha_ratio(test)
                cutout_alpha = round(ratio, 3)
                if ratio < 0.02 or ratio > 0.90:
                    raise RuntimeError('cutout left %.1f%% opaque' % (ratio * 100))
                isolated = True
            except Exception as e:  # noqa: BLE001
                warnings.append('%s: cutout failed (%s), saved crop' % (spec['id'], e))
                try:
                    dst.unlink()
                except OSError:
                    pass
                dst = target_dir / (spec['id'] + '.jpg')
                crop.save(dst, quality=90, optimize=True)
            finally:
                tmp.unlink(missing_ok=True)
        else:
            crop.save(dst, quality=90, optimize=True)

        rec = dict(spec)
        rec.update({
            'file': str(dst.relative_to(out)),
            'path': str(dst),
            'rel': str(dst.relative_to(out)),
            'width': crop.width,
            'height': crop.height,
            'crop': [box[0] / im.width, box[1] / im.height,
                     box[2] / im.width, box[3] / im.height],
            'source': spec['src'],
            'isolated': isolated,
            'cutout_alpha': cutout_alpha,
            'status': spec.get('status', 'pilot'),
        })
        write_sidecar(dst.with_suffix('.md'), rec)
        records.append(rec)

    (out / 'index.json').write_text(
        json.dumps({'elements': records, 'warnings': warnings},
                   ensure_ascii=False, indent=2), encoding='utf-8')

    if not args.no_contact:
        save_contact(records, out / 'contact.png', base=out)
        for kind in KIND_ORDER:
            group = [r for r in records if r.get('kind') == kind]
            if group:
                save_contact(group, out / ('contact-%s.png' % kind), base=out)

    lines = ['# 视觉元素试点', '',
             '元素 %d 个 · 来源 %d 张 · 警告 %d 条' % (
                 len(records), len({r['source'] for r in records}), len(warnings)), '',
             '| id | kind | family | size | isolated | source |',
             '| --- | --- | --- | --- | --- | --- |']
    for r in records:
        lines.append('| %s | %s | %s | %dx%d | %s | `%s` |' % (
            r['id'], r.get('kind'), r.get('family'), r['width'], r['height'],
            'yes' if r['isolated'] else 'no', r['source']))
    if warnings:
        lines += ['', '## 警告', ''] + ['- ' + w for w in warnings]
    lines += ['', '看 `contact.png` 和各 kind 的联系表；确认后把 `status: pilot` 改成 '
              '`approved`，再移到 `assets/elements/<kind>/`。']
    (out / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')

    print('elements %d · sources %d · warnings %d' % (
        len(records), len({r['source'] for r in records}), len(warnings)))
    for w in warnings:
        print('  ! ' + w)
    print('saved %s' % (out / 'README.md'))
    if args.strict and warnings:
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
