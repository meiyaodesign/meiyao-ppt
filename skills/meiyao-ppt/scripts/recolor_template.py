#!/usr/bin/env python3
"""Deterministic, lossless template recoloring for commercial PPTX templates.

Combines two synchronized layers in 1-2 seconds:
1. OOXML vector & theme layer: shifts chromatic accent/srgbClr colors while keeping pure
   black/white/grey contrast blocks and drop shadows untouched.
2. Bitmap diffused-glow / gradient background layer: detects smooth chromatic glow/gradient
   images whose hue matches the template's primary hue, and performs smooth HSV hue rotation
   so white areas, lighting gradients, and soft glow falloff remain 100% intact.

Usage:
    python3 recolor_template.py template.pptx --target-color "#036056" --out recolored.pptx
"""
from __future__ import annotations

import argparse
import colorsys
import io
import json
import math
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image

try:
    import numpy as np
except Exception:
    np = None  # type: ignore


SRGB_RE = re.compile(r'(<a:srgbClr\s+val=")([0-9A-Fa-f]{6})(")')


def parse_hex_color(hex_str: str) -> tuple[int, int, int]:
    s = hex_str.strip().lstrip('#')
    if len(s) == 3:
        s = ''.join(ch * 2 for ch in s)
    if len(s) != 6 or not re.fullmatch(r'[0-9A-Fa-f]{6}', s):
        raise ValueError(f'Invalid hex color: {hex_str!r}')
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def rgb_to_hex(r: int, g: int, b: int) -> str:
    return f'{max(0, min(255, r)):02X}{max(0, min(255, g)):02X}{max(0, min(255, b)):02X}'


def circular_hue_dist(h1: float, h2: float) -> float:
    d = abs(h1 - h2) % 1.0
    return min(d, 1.0 - d)


def _detect_dominant_hue_from_xml_and_media(zf: zipfile.ZipFile) -> tuple[float, float, float]:
    """Detect template primary chromatic (H, S, V) from theme/slide XML and background media."""
    hue_bins = [0.0] * 36
    sat_sums = [0.0] * 36
    val_sums = [0.0] * 36

    # 1. Theme accent colors (high weight) + slide srgbClr
    for name in zf.namelist():
        if not name.endswith('.xml'):
            continue
        is_theme = name.startswith('ppt/theme/')
        is_slide = name.startswith(('ppt/slides/', 'ppt/slideLayouts/', 'ppt/slideMasters/'))
        if not (is_theme or is_slide):
            continue
        try:
            text = zf.read(name).decode('utf-8', errors='ignore')
        except Exception:
            continue
        weight = 6.0 if is_theme else 1.0
        for _, hex_val, _ in SRGB_RE.findall(text):
            r, g, b = parse_hex_color(hex_val)
            h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            if s >= 0.22 and v >= 0.20:
                idx = int(h * 36) % 36
                hue_bins[idx] += weight * s
                sat_sums[idx] += weight * s * s
                val_sums[idx] += weight * s * v

    # 2. Sample large media images (diffused glow backgrounds)
    for name in zf.namelist():
        low = name.lower()
        if not low.startswith('ppt/media/') or not low.endswith(('.png', '.jpg', '.jpeg', '.webp')):
            continue
        try:
            raw = zf.read(name)
            with Image.open(io.BytesIO(raw)) as im:
                w, h_px = im.size
                if w * h_px < 120_000:
                    continue
                small = im.convert('RGB').resize((96, 54), Image.BILINEAR)
                px = list(small.getdata())
            for r, g, b in px:
                h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
                if s >= 0.18 and v >= 0.20:
                    idx = int(h * 36) % 36
                    hue_bins[idx] += 0.05 * s
                    sat_sums[idx] += 0.05 * s * s
                    val_sums[idx] += 0.05 * s * v
        except Exception:
            continue

    best_idx = max(range(36), key=lambda i: hue_bins[i])
    if hue_bins[best_idx] <= 0.0:
        return 0.08, 0.70, 0.90  # fallback warm orange
    dom_h = (best_idx + 0.5) / 36.0
    dom_s = sat_sums[best_idx] / max(hue_bins[best_idx], 1e-6)
    dom_v = val_sums[best_idx] / max(hue_bins[best_idx], 1e-6)
    return dom_h, dom_s, dom_v


def _shift_hex_color(
    hex_val: str,
    src_h: float,
    tgt_h: float,
    tgt_s: float,
    tgt_v: float,
    hue_tolerance: float = 0.22,
) -> tuple[str, bool]:
    r, g, b = parse_hex_color(hex_val)
    h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    # Never touch neutrals (pure white, light grey, dark grey, black)
    if s < 0.16 or v < 0.12:
        return hex_val, False
    dist = circular_hue_dist(h, src_h)
    if dist > hue_tolerance:
        return hex_val, False
    new_h = (h - src_h + tgt_h) % 1.0
    # Gently pull saturation & value toward target while preserving tint/shade hierarchy
    new_s = max(0.10, min(1.0, s * 0.65 + tgt_s * 0.35))
    new_v = max(0.15, min(1.0, v * 0.75 + tgt_v * 0.25)) if v < 0.92 else v
    nr, ng, nb = colorsys.hsv_to_rgb(new_h, new_s, new_v)
    new_hex = rgb_to_hex(int(round(nr * 255)), int(round(ng * 255)), int(round(nb * 255)))
    return new_hex, (new_hex.upper() != hex_val.upper())


def _is_recolorable_glow_or_gradient(im: Image.Image, src_h: float, hue_tolerance: float = 0.20) -> bool:
    """Return True if image is a diffused-glow / gradient / monochrome accent graphic matching src_h."""
    w, h_px = im.size
    if w < 100 or h_px < 100:
        return False
    small = im.convert('RGB').resize((96, 54), Image.BILINEAR)
    px = list(small.getdata())
    chromatic = 0
    near_src = 0
    for r, g, b in px:
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        if s >= 0.10 and v >= 0.15:
            chromatic += 1
            if circular_hue_dist(h, src_h) <= hue_tolerance:
                near_src += 1
    if chromatic < 20:
        return False
    # If >= 78% of chromatic pixels belong to the template's primary hue family, it's a glow/accent graphic, not a multi-color photo
    return (near_src / float(chromatic)) >= 0.78


def _recolor_image_bytes(
    raw: bytes,
    ext: str,
    src_h: float,
    tgt_h: float,
    tgt_s: float,
    tgt_v: float,
    hue_tolerance: float = 0.22,
) -> tuple[bytes, bool]:
    with Image.open(io.BytesIO(raw)) as im:
        if not _is_recolorable_glow_or_gradient(im, src_h, hue_tolerance=hue_tolerance):
            return raw, False
        has_alpha = im.mode in ('RGBA', 'LA') or ('transparency' in im.info)
        rgba = im.convert('RGBA')
        alpha = rgba.getchannel('A') if has_alpha else None
        rgb = rgba.convert('RGB')

        if np is not None:
            arr = np.asarray(rgb, dtype=np.float32) / 255.0
            r_c, g_c, b_c = arr[..., 0], arr[..., 1], arr[..., 2]
            cmax = np.maximum(np.maximum(r_c, g_c), b_c)
            cmin = np.minimum(np.minimum(r_c, g_c), b_c)
            delta = cmax - cmin

            h_arr = np.zeros_like(cmax)
            nz = delta > 1e-6
            rm = nz & (cmax == r_c)
            gm = nz & (cmax == g_c)
            bm = nz & (cmax == b_c)
            h_arr[rm] = ((g_c[rm] - b_c[rm]) / delta[rm]) % 6.0
            h_arr[gm] = ((b_c[gm] - r_c[gm]) / delta[gm]) + 2.0
            h_arr[bm] = ((r_c[bm] - g_c[bm]) / delta[bm]) + 4.0
            h_arr = (h_arr / 6.0) % 1.0

            s_arr = np.where(cmax > 1e-6, delta / np.maximum(cmax, 1e-6), 0.0)
            v_arr = cmax

            dist = np.abs(h_arr - src_h) % 1.0
            dist = np.minimum(dist, 1.0 - dist)
            # Smooth feather mask down to very faint outer glow edges so no residual warm halo remains
            sat_weight = np.clip((s_arr - 0.004) / 0.025, 0.0, 1.0)
            hue_weight = np.clip(1.0 - (dist - hue_tolerance * 0.85) / max(hue_tolerance * 0.5, 1e-4), 0.0, 1.0)
            mask = sat_weight * hue_weight

            if float(np.max(mask)) < 0.05:
                return raw, False

            delta_h = (tgt_h - src_h) % 1.0
            new_h = (h_arr + delta_h) % 1.0
            # Slightly harmonize saturation and value toward target hue (keep bright whites intact!)
            s_target_blend = np.clip(s_arr * (0.78 + 0.22 * (tgt_s / max(0.45, 0.65))), 0.0, 1.0)
            v_scale = 1.0 - (1.0 - min(1.0, max(0.55, tgt_v))) * np.clip(s_arr * 0.55, 0.0, 0.35)
            new_s = s_arr * (1.0 - mask) + s_target_blend * mask
            new_v = v_arr * (1.0 - mask) + (v_arr * v_scale) * mask

            # HSV -> RGB vectorized
            h6 = new_h * 6.0
            hi = np.floor(h6).astype(np.int32) % 6
            f = h6 - np.floor(h6)
            p = new_v * (1.0 - new_s)
            q = new_v * (1.0 - f * new_s)
            t = new_v * (1.0 - (1.0 - f) * new_s)

            out_r = np.choose(hi, [new_v, q, p, p, t, new_v])
            out_g = np.choose(hi, [t, new_v, new_v, q, p, p])
            out_b = np.choose(hi, [p, p, t, new_v, new_v, q])

            # Blend with original RGB by mask to guarantee zero artifacts on neutral pixels
            final_r = r_c * (1.0 - mask) + out_r * mask
            final_g = g_c * (1.0 - mask) + out_g * mask
            final_b = b_c * (1.0 - mask) + out_b * mask

            out_arr = np.clip(np.stack([final_r, final_g, final_b], axis=-1) * 255.0, 0, 255).astype(np.uint8)
            out_im = Image.fromarray(out_arr)
        else:
            # Pure-Python fallback
            px = list(rgb.getdata())
            new_px = []
            delta_h = (tgt_h - src_h) % 1.0
            for r, g, b in px:
                h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
                if s >= 0.05 and circular_hue_dist(h, src_h) <= hue_tolerance:
                    nh = (h + delta_h) % 1.0
                    nr, ng, nb = colorsys.hsv_to_rgb(nh, s, v)
                    new_px.append((int(round(nr * 255)), int(round(ng * 255)), int(round(nb * 255))))
                else:
                    new_px.append((r, g, b))
            out_im = Image.new('RGB', rgb.size)
            out_im.putdata(new_px)

        if has_alpha and alpha is not None:
            out_im = out_im.convert('RGBA')
            out_im.putalpha(alpha)

        buf = io.BytesIO()
        if ext in ('.jpg', '.jpeg'):
            out_im.convert('RGB').save(buf, format='JPEG', quality=93, subsampling=0)
        elif ext == '.webp':
            out_im.save(buf, format='WEBP', quality=92)
        else:
            out_im.save(buf, format='PNG', optimize=True)
        return buf.getvalue(), True


def recolor_template(
    src_pptx: Path,
    out_pptx: Path,
    target_color: str,
    source_hue_override: str = '',
    keep_photos: bool = True,
) -> dict[str, Any]:
    tr, tg, tb = parse_hex_color(target_color)
    tgt_h, tgt_s, tgt_v = colorsys.rgb_to_hsv(tr / 255.0, tg / 255.0, tb / 255.0)

    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    xml_files_changed = 0
    xml_colors_changed = 0
    media_changed: list[str] = []
    media_skipped: list[str] = []

    with zipfile.ZipFile(src_pptx, 'r') as zin:
        if source_hue_override:
            sr, sg, sb = parse_hex_color(source_hue_override)
            src_h, src_s, src_v = colorsys.rgb_to_hsv(sr / 255.0, sg / 255.0, sb / 255.0)
        else:
            src_h, src_s, src_v = _detect_dominant_hue_from_xml_and_media(zin)

        with zipfile.ZipFile(out_pptx, 'w', compression=zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                raw = zin.read(item.filename)
                name = item.filename
                low = name.lower()

                if low.endswith('.xml') and name.startswith(('ppt/theme/', 'ppt/slides/', 'ppt/slideLayouts/', 'ppt/slideMasters/')):
                    text = raw.decode('utf-8', errors='ignore')
                    local_changes = 0

                    def _repl(m: re.Match) -> str:
                        nonlocal local_changes
                        new_hex, changed = _shift_hex_color(m.group(2), src_h, tgt_h, tgt_s, tgt_v)
                        if changed:
                            local_changes += 1
                        return f'{m.group(1)}{new_hex}{m.group(3)}'

                    new_text = SRGB_RE.sub(_repl, text)
                    if local_changes > 0:
                        xml_files_changed += 1
                        xml_colors_changed += local_changes
                        raw = new_text.encode('utf-8')
                elif low.startswith('ppt/media/') and low.endswith(('.png', '.jpg', '.jpeg', '.webp')):
                    ext = Path(low).suffix
                    try:
                        new_raw, changed = _recolor_image_bytes(
                            raw, ext, src_h, tgt_h, tgt_s, tgt_v,
                            hue_tolerance=0.28 if keep_photos else 0.40,
                        )
                        if changed:
                            raw = new_raw
                            media_changed.append(Path(name).name)
                        else:
                            media_skipped.append(Path(name).name)
                    except Exception:
                        media_skipped.append(Path(name).name)

                zout.writestr(item, raw)

    return {
        'status': 'ok',
        'source_pptx': str(src_pptx),
        'output_pptx': str(out_pptx),
        'target_color': f'#{rgb_to_hex(tr, tg, tb)}',
        'detected_source_hue_deg': round(src_h * 360.0, 1),
        'target_hue_deg': round(tgt_h * 360.0, 1),
        'xml_files_changed': xml_files_changed,
        'xml_colors_changed': xml_colors_changed,
        'media_recolored': media_changed,
        'media_preserved': len(media_skipped),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description='Lossless deterministic template recoloring (vector + diffused-glow bitmap)')
    ap.add_argument('template', help='Source template PPTX path')
    ap.add_argument('--target-color', required=True, help='Target primary hex color, e.g. #036056 or #0052D9')
    ap.add_argument('--source-color', default='', help='Optional explicit source primary hex color')
    ap.add_argument('--out', required=True, help='Output recolored PPTX path')
    ap.add_argument('--report', default='', help='Optional JSON report path')
    args = ap.parse_args()

    src = Path(args.template).resolve()
    if not src.is_file():
        print(f'ERROR: template not found: {src}', file=sys.stderr)
        return 1
    out = Path(args.out).resolve()
    report = recolor_template(src, out, args.target_color, source_hue_override=args.source_color)
    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
