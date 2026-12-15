#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build lightweight WebP thumbnails without touching full-size template previews.

    assets/templates/covers/t03.webp          -> covers/thumb/t03.webp
    assets/templates/previews/t03/01.webp     -> previews/t03/thumb-01.webp

Existing thumbnails are reused only when their dimensions and source mtime still
match.  Use --force after changing quality settings.
"""
import argparse
import sys
from pathlib import Path

try:
    from PIL import Image, ImageOps
except ImportError:  # pragma: no cover - skill dependency
    raise SystemExit('需要 Pillow：python3 -m pip install Pillow')

from platform_compat import find_assets_dir

SKILL = Path(__file__).resolve().parent.parent
DEFAULT_ROOT = find_assets_dir(SKILL) / 'templates'
COVER_DIR = 'covers'
COVER_THUMB_DIR = 'covers/thumb'
PREVIEW_DIR = 'previews'
THUMB_PREFIX = 'thumb-'
IMAGE_SUFFIXES = {'.webp', '.png', '.jpg', '.jpeg'}


def target_size(width, height, wanted):
    """Scale down to `wanted` wide, preserving aspect ratio; never upscale."""
    if width <= 0 or height <= 0:
        raise ValueError('图片尺寸无效')
    if width <= wanted:
        return width, max(1, height)
    return wanted, max(1, round(height * wanted / width))


def write_thumbnail(source, target, wanted, quality):
    """Return 'written', 'fresh', or 'failed'; originals are read-only."""
    source, target = Path(source), Path(target)
    try:
        with Image.open(source) as image:
            image = ImageOps.exif_transpose(image)
            width, height = image.size
            out_w, out_h = target_size(width, height, wanted)
            source_mtime = source.stat().st_mtime_ns
            if (target.is_file() and target.stat().st_mtime_ns >= source_mtime
                    and target.stat().st_size > 0):
                try:
                    with Image.open(target) as existing:
                        if existing.size == (out_w, out_h):
                            return 'fresh'
                except OSError:
                    pass
            target.parent.mkdir(parents=True, exist_ok=True)
            resized = image.convert('RGB').resize((out_w, out_h), Image.LANCZOS)
            resized.save(target, 'WEBP', quality=quality, method=4)
            return 'written'
    except (OSError, ValueError) as exc:
        print('  跳过 %s：%s' % (source, exc), file=sys.stderr)
        return 'failed'


def _sources(folder):
    return sorted(path for path in folder.glob('*')
                  if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES)


def build(root, cover_width, thumb_width, quality, force):
    root = Path(root)
    if not root.is_dir():
        raise SystemExit('模板目录不存在：%s' % root)
    stats = {'written': 0, 'fresh': 0, 'failed': 0}
    covers = _sources(root / COVER_DIR)
    previews = [page for page in sorted((root / PREVIEW_DIR).glob('*/*'))
                if page.is_file() and page.suffix.lower() in IMAGE_SUFFIXES
                and not page.name.startswith(THUMB_PREFIX)]
    jobs = [(cover, root / COVER_THUMB_DIR / (cover.stem + '.webp'), cover_width)
            for cover in covers]
    jobs += [(page, page.with_name(THUMB_PREFIX + page.stem + '.webp'), thumb_width)
             for page in previews]
    for source, target, wanted in jobs:
        if force and target.exists():
            target.unlink()
        result = write_thumbnail(source, target, wanted, quality)
        stats[result] += 1
    cover_total = sum(p.stat().st_size for p in (root / COVER_THUMB_DIR).glob('*.webp'))
    preview_files = list((root / PREVIEW_DIR).glob('*/' + THUMB_PREFIX + '*.webp'))
    preview_total = sum(p.stat().st_size for p in preview_files)
    print('封面：%d 张 → %d 张缩略（%d 宽，%s）'
          % (len(covers), len(list((root / COVER_THUMB_DIR).glob('*.webp'))),
             cover_width, human(cover_total)))
    print('预览页：%d 张 → %d 张缩略（%d 宽，%s）'
          % (len(previews), len(preview_files), thumb_width, human(preview_total)))
    print('本次写入 %d，已是最新 %d，失败 %d'
          % (stats['written'], stats['fresh'], stats['failed']))
    return 0 if stats['failed'] == 0 else 1


def human(size):
    if size < 1024:
        return '%d B' % size
    if size < 1024 * 1024:
        return '%.0f KB' % (size / 1024)
    return '%.1f MB' % (size / 1024 / 1024)


def main(argv=None):
    ap = argparse.ArgumentParser(description='生成模板封面与预览页轻量缩略图')
    ap.add_argument('--root', default=str(DEFAULT_ROOT), help='assets/templates 目录')
    ap.add_argument('--cover-width', type=int, default=560)
    ap.add_argument('--thumb-width', type=int, default=200)
    ap.add_argument('--quality', type=int, default=75)
    ap.add_argument('--force', action='store_true', help='忽略缓存，全部重写')
    args = ap.parse_args(argv)
    for name, value in (('--cover-width', args.cover_width), ('--thumb-width', args.thumb_width)):
        if value <= 0:
            ap.error('%s 必须大于 0' % name)
    if not 1 <= args.quality <= 100:
        ap.error('--quality 必须在 1–100')
    return build(args.root, args.cover_width, args.thumb_width, args.quality, args.force)


if __name__ == '__main__':
    raise SystemExit(main())
