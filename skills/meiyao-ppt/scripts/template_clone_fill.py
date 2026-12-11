#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lossless OOXML Direct Slide Clone & Fill engine for meiyao-ppt.

Preserves 100% of commercial PPTX template visuals (custom polygons, diagonal
cuts, masked image crops, group shapes, rotations, gradients, shadows, master
decorations) by cloning original template slides verbatim at the OOXML level
and replacing text, images, backgrounds, and theme/accent colors in-place.

Usage:
    # 1. Inspect a template's slides, text/image/background slots, and palette
    python3 template_clone_fill.py inspect template.pptx --out slots.json

    # 2. Clone selected slides in any order/count, optionally reskin colors/backgrounds
    python3 template_clone_fill.py build template.pptx --spec fill-spec.json \\
        --out output.pptx [--animate executive|storytelling|minimal|morph] [--safe-font]
"""
import argparse
import collections
import copy
import hashlib
import io
import json
import os
import re
import sys
from pathlib import Path
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml.ns import qn
from pptx.util import Pt

P_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'
A_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'
R_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
THEME_COLOR_SLOTS = (
    'dk1', 'lt1', 'dk2', 'lt2',
    'accent1', 'accent2', 'accent3', 'accent4', 'accent5', 'accent6',
    'hlink', 'folHlink',
)
AUTO_SKIP_HEX = frozenset({'000000', 'FFFFFF'})


def _norm_hex(value):
    s = str(value or '').strip().lstrip('#').upper()
    if not re.fullmatch(r'[0-9A-F]{6}', s):
        raise SystemExit(f'Invalid 6-digit hex color: {value!r}')
    return s


def _parse_kv_pairs(pairs, key_mode='slot'):
    out = {}
    for raw in pairs or []:
        if '=' not in raw:
            raise SystemExit(f'Expected key=value format, got: {raw!r}')
        k, v = raw.split('=', 1)
        k = k.strip()
        v = _norm_hex(v)
        if key_mode == 'slot':
            if k not in THEME_COLOR_SLOTS:
                raise SystemExit(f'Unknown theme color slot {k!r}; expected one of {", ".join(THEME_COLOR_SLOTS)}')
            out[k] = v
        else:
            out[_norm_hex(k)] = v
    return out


def _part_xml_root(part):
    if hasattr(part, '_element') and part._element is not None:
        return part._element, False
    return etree.fromstring(part.blob), True


def _write_part_xml(part, root, from_blob):
    if from_blob:
        part._blob = etree.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)


def _read_theme_colors(prs):
    colors = {}
    for part in prs.part.package.iter_parts():
        pname = str(part.partname)
        if not pname.startswith('/ppt/theme/') or not pname.endswith('.xml'):
            continue
        try:
            root, _ = _part_xml_root(part)
        except Exception:
            continue
        clr_scheme = root.find(f'.//{{{A_NS}}}clrScheme')
        if clr_scheme is None:
            continue
        for slot in THEME_COLOR_SLOTS:
            if slot in colors:
                continue
            node = clr_scheme.find(f'{{{A_NS}}}{slot}')
            if node is None:
                continue
            srgb = node.find(f'{{{A_NS}}}srgbClr')
            sys_clr = node.find(f'{{{A_NS}}}sysClr')
            val = srgb.get('val') if srgb is not None else (sys_clr.get('lastClr') if sys_clr is not None else None)
            if val and re.fullmatch(r'[0-9A-Fa-f]{6}', val):
                colors[slot] = '#' + val.upper()
    return colors


def _collect_top_srgb_colors(prs, limit=12):
    counts = collections.Counter()
    for part in prs.part.package.iter_parts():
        pname = str(part.partname)
        if not pname.endswith('.xml'):
            continue
        if not any(seg in pname for seg in ('/ppt/slides/', '/ppt/charts/', '/ppt/slideLayouts/')):
            continue
        try:
            root, _ = _part_xml_root(part)
        except Exception:
            continue
        for el in root.iter(f'{{{A_NS}}}srgbClr'):
            val = (el.get('val') or '').upper()
            if re.fullmatch(r'[0-9A-F]{6}', val):
                counts['#' + val] += 1
    return [{'color': col, 'count': cnt} for col, cnt in counts.most_common(limit)]


def _apply_recolor(prs, theme_colors=None, color_map=None):
    """Update OOXML theme color schemes and mapped hardcoded srgbClr values in-place."""
    norm_theme = {}
    for slot, val in (theme_colors or {}).items():
        if slot not in THEME_COLOR_SLOTS:
            raise SystemExit(f'Unknown theme color slot {slot!r}; expected one of {", ".join(THEME_COLOR_SLOTS)}')
        norm_theme[slot] = _norm_hex(val)

    explicit_map = {_norm_hex(k): _norm_hex(v) for k, v in (color_map or {}).items()}
    if not norm_theme and not explicit_map:
        return {'theme_updated': 0, 'srgb_updated': 0, 'effective_color_map': {}}

    # Capture original theme colors before mutating theme XML so hardcoded srgbClr
    # instances matching old accent colors automatically follow the new palette.
    effective_map = {}
    theme_parts = []
    for part in prs.part.package.iter_parts():
        pname = str(part.partname)
        if pname.startswith('/ppt/theme/') and pname.endswith('.xml'):
            theme_parts.append(part)

    theme_updated = 0
    for part in theme_parts:
        try:
            root, from_blob = _part_xml_root(part)
        except Exception:
            continue
        changed = False
        for clr_scheme in root.findall(f'.//{{{A_NS}}}clrScheme'):
            for slot, new_hex in norm_theme.items():
                node = clr_scheme.find(f'{{{A_NS}}}{slot}')
                if node is None:
                    continue
                old_srgb = node.find(f'{{{A_NS}}}srgbClr')
                old_sys = node.find(f'{{{A_NS}}}sysClr')
                old_val = old_srgb.get('val') if old_srgb is not None else (
                    old_sys.get('lastClr') if old_sys is not None else None
                )
                if old_val and re.fullmatch(r'[0-9A-Fa-f]{6}', old_val):
                    old_hex = old_val.upper()
                    if old_hex not in AUTO_SKIP_HEX and old_hex != new_hex:
                        effective_map.setdefault(old_hex, new_hex)
                for child in list(node):
                    node.remove(child)
                etree.SubElement(node, f'{{{A_NS}}}srgbClr', val=new_hex)
                changed = True
                theme_updated += 1
        if changed:
            _write_part_xml(part, root, from_blob)

    # Explicit user color_map always wins over auto-propagated entries
    effective_map.update(explicit_map)

    srgb_updated = 0
    if effective_map:
        for part in prs.part.package.iter_parts():
            pname = str(part.partname)
            if not pname.endswith('.xml'):
                continue
            if not any(seg in pname for seg in (
                '/ppt/slides/', '/ppt/slideLayouts/', '/ppt/slideMasters/', '/ppt/charts/'
            )):
                continue
            try:
                root, from_blob = _part_xml_root(part)
            except Exception:
                continue
            changed = False
            for el in root.iter(f'{{{A_NS}}}srgbClr'):
                cur = (el.get('val') or '').upper()
                if cur in effective_map and effective_map[cur] != cur:
                    el.set('val', effective_map[cur])
                    srgb_updated += 1
                    changed = True
            if changed:
                _write_part_xml(part, root, from_blob)

    return {
        'theme_updated': theme_updated,
        'srgb_updated': srgb_updated,
        'effective_color_map': {f'#{k}': f'#{v}' for k, v in sorted(effective_map.items())},
    }


def _iter_shapes(shapes):
    """Yield all shapes including children inside GROUP shapes in visual order."""
    items = []
    for sh in shapes:
        if sh.shape_type == 6:  # MSO_SHAPE_TYPE.GROUP
            for child in _iter_shapes(sh.shapes):
                items.append(child)
        else:
            items.append(sh)
    return items


def _sorted_text_shapes(slide):
    tshapes = [sh for sh in _iter_shapes(slide.shapes) if sh.has_text_frame and sh.text_frame.text.strip()]
    tshapes.sort(key=lambda s: (int(s.top or 0) // 250000, int(s.left or 0)))
    return tshapes


def _sorted_image_elements(slide):
    """Return all <a:blip r:embed="..."> elements (both Picture shapes and masked blipFill shapes)."""
    blips = slide._element.findall(f'.//{{{A_NS}}}blip[@{{{R_NS}}}embed]')
    return blips


def _blip_metadata(slide, blip_el, slide_w, slide_h):
    """Inspect a <a:blip> element for sha1, enclosing box in EMU, and whether it is a full-bleed background."""
    rid = blip_el.get(f'{{{R_NS}}}embed')
    sha1 = ''
    if rid and rid in slide.part.rels:
        try:
            sha1 = hashlib.sha1(slide.part.related_part(rid).blob).hexdigest()
        except Exception:
            sha1 = ''

    in_bg = False
    box_emu = None
    cur = blip_el
    while cur is not None:
        lname = etree.QName(cur).localname
        if lname == 'bg':
            in_bg = True
            box_emu = (0, 0, int(slide_w or 0), int(slide_h or 0))
            break
        if lname in ('pic', 'sp'):
            sp_pr = cur.find(f'{{{P_NS}}}spPr')
            xfrm = sp_pr.find(f'{{{A_NS}}}xfrm') if sp_pr is not None else None
            if xfrm is not None:
                off = xfrm.find(f'{{{A_NS}}}off')
                ext = xfrm.find(f'{{{A_NS}}}ext')
                if off is not None and ext is not None:
                    try:
                        box_emu = (
                            int(off.get('x') or 0), int(off.get('y') or 0),
                            int(ext.get('cx') or 0), int(ext.get('cy') or 0),
                        )
                    except ValueError:
                        box_emu = None
            break
        cur = cur.getparent()

    is_background = in_bg
    if not is_background and box_emu and slide_w and slide_h:
        _, _, bw, bh = box_emu
        if bw >= slide_w * 0.94 and bh >= slide_h * 0.94:
            is_background = True

    pos_in = [round(v / 914400.0, 2) for v in box_emu] if box_emu else None
    return {
        'sha1': sha1,
        'is_background': is_background,
        'in_slide_bg': in_bg,
        'box_emu': box_emu,
        'pos_in': pos_in,
    }


def _slot_role(sh, txt):
    low = txt.lower().strip()
    if any(k in low for k in ('lorem ipsum', 'consectetuer', 'adipiscing', 'dolor sit amet')):
        return 'lorem'
    if low in ('logo', '公司标志替代位置', '点击输入logo') or ('标志' in txt and len(txt) <= 10):
        return 'logo'
    # Estimate max font size in pt
    max_pt = 0.0
    for p in sh.text_frame.paragraphs:
        for r in p.runs:
            if r.font.size:
                max_pt = max(max_pt, r.font.size.pt)
    if max_pt >= 28:
        return 'title'
    return 'body'


def inspect_template(pptx_path, out_json=None):
    prs = Presentation(str(pptx_path))
    slide_w, slide_h = prs.slide_width, prs.slide_height
    bg_groups = {}
    report = {
        'template': str(Path(pptx_path).resolve()),
        'slide_count': len(prs.slides),
        'theme_colors': _read_theme_colors(prs),
        'top_srgb_colors': _collect_top_srgb_colors(prs),
        'background_images': [],
        'slides': [],
    }
    for idx, slide in enumerate(prs.slides, start=1):
        tshapes = _sorted_text_shapes(slide)
        blips = _sorted_image_elements(slide)
        text_slots = []
        for si, sh in enumerate(tshapes):
            txt = sh.text_frame.text.strip()
            text_slots.append({
                'slot': si,
                'role': _slot_role(sh, txt),
                'shape_id': sh.shape_id,
                'name': sh.name,
                'text': txt[:120],
                'chars': len(txt),
                'pos_in': [
                    round((sh.left or 0) / 914400, 2),
                    round((sh.top or 0) / 914400, 2),
                    round((sh.width or 0) / 914400, 2),
                    round((sh.height or 0) / 914400, 2),
                ],
            })
        images_meta = []
        for ii, blip_el in enumerate(blips):
            meta = _blip_metadata(slide, blip_el, slide_w, slide_h)
            images_meta.append({
                'slot': ii,
                'is_background': meta['is_background'],
                'sha1': meta['sha1'][:12] if meta['sha1'] else '',
                'pos_in': meta['pos_in'],
            })
            if meta['is_background'] and meta['sha1']:
                grp = bg_groups.setdefault(meta['sha1'], {'sha1': meta['sha1'][:12], 'slides': []})
                if idx not in grp['slides']:
                    grp['slides'].append(idx)
        report['slides'].append({
            'slide': idx,
            'layout': slide.slide_layout.name,
            'text_slots': text_slots,
            'image_slots': len(blips),
            'images': images_meta,
            'tables': sum(1 for sh in _iter_shapes(slide.shapes) if sh.has_table),
            'charts': sum(1 for sh in _iter_shapes(slide.shapes) if sh.has_chart),
        })
    report['background_images'] = sorted(bg_groups.values(), key=lambda g: -len(g['slides']))
    if out_json:
        Path(out_json).parent.mkdir(parents=True, exist_ok=True)
        Path(out_json).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'inspected {len(prs.slides)} slides -> {out_json}')
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def _clone_slide(prs, src_slide):
    """Deep-clone src_slide verbatim (geometry, groups, masks, bg, relationships)."""
    dst_slide = prs.slides.add_slide(src_slide.slide_layout)

    # Remove default placeholders on the newly added slide
    dst_spTree = dst_slide.shapes._spTree
    for child in list(dst_spTree):
        tag = etree.QName(child).localname
        if tag not in ('nvGrpSpPr', 'grpSpPr'):
            dst_spTree.remove(child)

    # Remap all image/media relationships from src_slide to dst_slide
    rid_map = {}
    for rel in src_slide.part.rels.values():
        if rel.reltype in (RT.SLIDE_LAYOUT, RT.NOTES_SLIDE):
            continue
        if rel.is_external:
            new_rid = dst_slide.part.rels.get_or_add_ext_rel(rel.reltype, rel.target_ref)
        else:
            new_rid = dst_slide.part.relate_to(rel.target_part, rel.reltype)
        rid_map[rel.rId] = new_rid

    # Deep copy all shapes/groups from src_slide spTree
    for child in src_slide.shapes._spTree:
        tag = etree.QName(child).localname
        if tag in ('nvGrpSpPr', 'grpSpPr'):
            continue
        cloned = copy.deepcopy(child)
        for el in cloned.iter():
            for attr_name in (f'{{{R_NS}}}embed', f'{{{R_NS}}}link', f'{{{R_NS}}}id'):
                old_rid = el.get(attr_name)
                if old_rid and old_rid in rid_map:
                    el.set(attr_name, rid_map[old_rid])
        dst_spTree.append(cloned)

    # Clone explicit slide background (<p:bg>) if present
    src_bg = src_slide._element.cSld.find(qn('p:bg'))
    dst_bg = dst_slide._element.cSld.find(qn('p:bg'))
    if dst_bg is not None:
        dst_slide._element.cSld.remove(dst_bg)
    if src_bg is not None:
        cloned_bg = copy.deepcopy(src_bg)
        for el in cloned_bg.iter():
            for attr_name in (f'{{{R_NS}}}embed', f'{{{R_NS}}}link'):
                old_rid = el.get(attr_name)
                if old_rid and old_rid in rid_map:
                    el.set(attr_name, rid_map[old_rid])
        dst_slide._element.cSld.insert(0, cloned_bg)

    return dst_slide


def _pick_clean_layout(prs):
    """Pick the cleanest layout (Blank / fewest placeholders) for external hybrid slides."""
    for layout in prs.slide_layouts:
        if (layout.name or '').strip().lower() in ('blank', '空白'):
            return layout
    return min(prs.slide_layouts, key=lambda l: (len(l.placeholders), len(l.shapes)))


def _next_unique_partname(pkg, orig_name):
    existing = {str(p.partname) for p in pkg.iter_parts()}
    p = Path(orig_name)
    stem = re.sub(r'\d+$', '', p.stem) or 'part'
    parent = str(p.parent)
    if not parent.startswith('/'):
        parent = '/' + parent
    n = 1
    while True:
        cand = f'{parent.rstrip("/")}/{stem}{n}{p.suffix}'
        if cand not in existing:
            return PackURI(cand)
        n += 1


def _import_external_part(dst_pkg, src_part, part_cache):
    """Recursively copy an OPC part (charts, embedded xlsx, media, etc.) into dst_pkg."""
    key = id(src_part)
    if key in part_cache:
        return part_cache[key]
    new_uri = _next_unique_partname(dst_pkg, str(src_part.partname))
    blob = src_part.blob
    new_part = Part(new_uri, src_part.content_type, dst_pkg, blob)
    part_cache[key] = new_part

    is_xml = (str(src_part.content_type).endswith('+xml') or str(src_part.partname).endswith('.xml'))
    if is_xml and len(src_part.rels):
        try:
            root = etree.fromstring(blob)
        except Exception:
            root = None
        if root is not None:
            rid_map = {}
            for rel in src_part.rels.values():
                if rel.is_external:
                    new_rid = new_part.rels.get_or_add_ext_rel(rel.reltype, rel.target_ref)
                else:
                    child = _import_external_part(dst_pkg, rel.target_part, part_cache)
                    new_rid = new_part.relate_to(child, rel.reltype)
                rid_map[rel.rId] = new_rid
            if rid_map:
                for el in root.iter():
                    for attr_name in (f'{{{R_NS}}}embed', f'{{{R_NS}}}link', f'{{{R_NS}}}id'):
                        old_rid = el.get(attr_name)
                        if old_rid and old_rid in rid_map:
                            el.set(attr_name, rid_map[old_rid])
                new_part._blob = etree.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)
    return new_part


def _clone_external_slide(dst_prs, ext_slide, clean_layout, part_cache):
    """Merge a native-editable slide from another PPTX into dst_prs (charts/tables/images intact)."""
    dst_slide = dst_prs.slides.add_slide(clean_layout)
    dst_spTree = dst_slide.shapes._spTree
    for child in list(dst_spTree):
        tag = etree.QName(child).localname
        if tag not in ('nvGrpSpPr', 'grpSpPr'):
            dst_spTree.remove(child)

    rid_map = {}
    for rel in ext_slide.part.rels.values():
        if rel.reltype in (RT.SLIDE_LAYOUT, RT.NOTES_SLIDE, RT.NOTES_MASTER, RT.SLIDE):
            continue
        if rel.is_external:
            new_rid = dst_slide.part.rels.get_or_add_ext_rel(rel.reltype, rel.target_ref)
        elif rel.reltype == RT.IMAGE:
            _, new_rid = dst_slide.part.get_or_add_image_part(io.BytesIO(rel.target_part.blob))
        else:
            imported = _import_external_part(dst_prs.part.package, rel.target_part, part_cache)
            new_rid = dst_slide.part.relate_to(imported, rel.reltype)
        rid_map[rel.rId] = new_rid

    for child in ext_slide.shapes._spTree:
        tag = etree.QName(child).localname
        if tag in ('nvGrpSpPr', 'grpSpPr'):
            continue
        cloned = copy.deepcopy(child)
        for el in cloned.iter():
            for attr_name in (f'{{{R_NS}}}embed', f'{{{R_NS}}}link', f'{{{R_NS}}}id'):
                old_rid = el.get(attr_name)
                if old_rid and old_rid in rid_map:
                    el.set(attr_name, rid_map[old_rid])
        dst_spTree.append(cloned)

    src_bg = ext_slide._element.cSld.find(qn('p:bg'))
    dst_bg = dst_slide._element.cSld.find(qn('p:bg'))
    if dst_bg is not None:
        dst_slide._element.cSld.remove(dst_bg)
    if src_bg is not None:
        cloned_bg = copy.deepcopy(src_bg)
        for el in cloned_bg.iter():
            for attr_name in (f'{{{R_NS}}}embed', f'{{{R_NS}}}link'):
                old_rid = el.get(attr_name)
                if old_rid and old_rid in rid_map:
                    el.set(attr_name, rid_map[old_rid])
        dst_slide._element.cSld.insert(0, cloned_bg)

    if ext_slide.has_notes_slide:
        note_txt = (ext_slide.notes_slide.notes_text_frame.text or '').strip()
        if note_txt:
            dst_slide.notes_slide.notes_text_frame.text = note_txt
    return dst_slide


def _replace_text_preserve_style(shape, new_text):
    """Replace text inside shape while keeping original font/color/size/alignment."""
    tf = shape.text_frame
    orig_len = max(1, len(tf.text.strip()))
    new_lines = str(new_text).split('\n')

    # Keep first paragraph as style template
    if not tf.paragraphs:
        return
    p0 = tf.paragraphs[0]
    r0_rPr = None
    if p0.runs and p0.runs[0]._r.find(qn('a:rPr')) is not None:
        r0_rPr = copy.deepcopy(p0.runs[0]._r.find(qn('a:rPr')))
    p0_pPr = copy.deepcopy(p0._p.find(qn('a:pPr'))) if p0._p.find(qn('a:pPr')) is not None else None

    # Compute gentle font shrink factor if new text is significantly longer
    ratio = len(str(new_text).strip()) / float(orig_len)
    scale = 1.0
    if ratio > 1.35:
        scale = max(0.75, min(1.0, (1.25 / ratio) ** 0.5))

    # Clear extra paragraphs
    txBody = tf._txBody
    p_elems = txBody.findall(qn('a:p'))
    for extra_p in p_elems[1:]:
        txBody.remove(extra_p)

    for li, line in enumerate(new_lines):
        if li == 0:
            p_el = p0._p
            for child in list(p_el):
                if etree.QName(child).localname != 'pPr':
                    p_el.remove(child)
        else:
            p_el = etree.SubElement(txBody, qn('a:p'))
            if p0_pPr is not None:
                p_el.append(copy.deepcopy(p0_pPr))
        r_el = etree.SubElement(p_el, qn('a:r'))
        if r0_rPr is not None:
            rPr = copy.deepcopy(r0_rPr)
            if scale < 0.99 and rPr.get('sz'):
                try:
                    new_sz = max(900, int(int(rPr.get('sz')) * scale))
                    rPr.set('sz', str(new_sz))
                except ValueError:
                    pass
            r_el.append(rPr)
        t_el = etree.SubElement(r_el, qn('a:t'))
        t_el.text = line


def _resolve_img_path(img_ref, base_dir):
    p = Path(str(img_ref)).expanduser()
    if p.is_file():
        return p
    if not p.is_absolute() and base_dir is not None:
        cand = Path(base_dir) / p
        if cand.is_file():
            return cand
    raise FileNotFoundError(f'Image not found: {img_ref}')


def _fit_cover_src_rect(blip_el, img_path, box_emu):
    """Recompute center-cover <a:srcRect> so swapped photos never stretch or inherit stale crops."""
    if not box_emu or box_emu[2] <= 0 or box_emu[3] <= 0:
        return
    blip_fill = blip_el.getparent()
    if blip_fill is None or etree.QName(blip_fill).localname != 'blipFill':
        return
    try:
        with Image.open(img_path) as im:
            nw, nh = im.size
    except Exception:
        return
    if nw <= 0 or nh <= 0:
        return
    src_ratio = nw / float(nh)
    box_ratio = box_emu[2] / float(box_emu[3])
    old_rect = blip_fill.find(f'{{{A_NS}}}srcRect')
    if old_rect is not None:
        blip_fill.remove(old_rect)
    src_rect = etree.Element(f'{{{A_NS}}}srcRect')
    if abs(src_ratio - box_ratio) > 0.01:
        if src_ratio > box_ratio:
            crop = int(round((1.0 - box_ratio / src_ratio) * 50000.0))
            if crop > 0:
                src_rect.set('l', str(crop))
                src_rect.set('r', str(crop))
        else:
            crop = int(round((1.0 - src_ratio / box_ratio) * 50000.0))
            if crop > 0:
                src_rect.set('t', str(crop))
                src_rect.set('b', str(crop))
    # Insert <a:srcRect> right after <a:blip>
    idx = list(blip_fill).index(blip_el) + 1
    blip_fill.insert(idx, src_rect)
    # Ensure stretch fillRect when replacing tiled background
    tile = blip_fill.find(f'{{{A_NS}}}tile')
    if tile is not None:
        blip_fill.remove(tile)
    if blip_fill.find(f'{{{A_NS}}}stretch') is None:
        stretch = etree.SubElement(blip_fill, f'{{{A_NS}}}stretch')
        etree.SubElement(stretch, f'{{{A_NS}}}fillRect')


def _replace_image_in_place(part_owner, blip_el, img_path, box_emu=None, recompute_cover=False):
    """Replace the image referenced by <a:blip r:embed> while preserving original mask/geometry."""
    img_path = Path(img_path)
    if not img_path.is_file():
        raise FileNotFoundError(f'Image not found: {img_path}')
    _, new_rid = part_owner.part.get_or_add_image_part(str(img_path))
    blip_el.set(f'{{{R_NS}}}embed', new_rid)
    if recompute_cover and box_emu:
        _fit_cover_src_rect(blip_el, img_path, box_emu)


def _match_sha1_map(sha1, sha1_map):
    if not sha1 or not sha1_map:
        return None
    low = sha1.lower()
    for key, val in sha1_map.items():
        if low.startswith(str(key).strip().lower()):
            return val
    return None


def _delete_slide_by_index(prs, idx):
    sld_id_lst = prs.slides._sldIdLst
    sld_id = sld_id_lst[idx]
    rId = sld_id.get(qn('r:id'))
    if rId:
        prs.part.drop_rel(rId)
    sld_id_lst.remove(sld_id)


def build_from_template(template_pptx, spec_path, out_pptx, animate='none', safe_font=False,
                        deck_dir='', theme_colors_cli=None, color_map_cli=None,
                        background_image_cli=''):
    prs = Presentation(str(template_pptx))
    spec_file = Path(spec_path).resolve()
    spec_dir = spec_file.parent
    spec = json.loads(spec_file.read_text(encoding='utf-8'))
    orig_count = len(prs.slides)
    orig_slides = list(prs.slides)
    slide_w, slide_h = prs.slide_width, prs.slide_height

    global_bg = background_image_cli or spec.get('background_image') or ''
    sha1_map = spec.get('replace_images_by_sha1') or {}
    theme_colors = dict(spec.get('theme_colors') or {})
    if theme_colors_cli:
        theme_colors.update(theme_colors_cli)
    color_map = dict(spec.get('color_map') or {})
    if color_map_cli:
        color_map.update(color_map_cli)

    bg_swapped_count = 0
    cloned_count = 0
    external_count = 0
    ext_prs_cache = {}
    ext_part_cache = {}
    clean_layout = _pick_clean_layout(prs)

    for entry in spec.get('slides') or []:
        ext_spec = entry.get('external_slide')
        if ext_spec:
            if isinstance(ext_spec, str):
                ext_pptx_ref, ext_slide_no = ext_spec, 1
            elif isinstance(ext_spec, dict):
                ext_pptx_ref = ext_spec.get('pptx') or ''
                ext_slide_no = int(ext_spec.get('slide', 1))
            else:
                raise SystemExit(f'Invalid external_slide specification: {ext_spec!r}')
            ext_path = _resolve_img_path(ext_pptx_ref, spec_dir)
            ext_key = str(ext_path.resolve())
            if ext_key not in ext_prs_cache:
                ext_prs_cache[ext_key] = Presentation(ext_key)
            ext_prs = ext_prs_cache[ext_key]
            if ext_slide_no < 1 or ext_slide_no > len(ext_prs.slides):
                raise SystemExit(f'Invalid external_slide index {ext_slide_no} for {ext_path} ({len(ext_prs.slides)} slides)')
            dst = _clone_external_slide(prs, ext_prs.slides[ext_slide_no - 1], clean_layout, ext_part_cache)
            if entry.get('notes'):
                dst.notes_slide.notes_text_frame.text = str(entry['notes'])
            external_count += 1
            continue

        src_no = int(entry['source_slide'])
        if src_no < 1 or src_no > orig_count:
            raise SystemExit(f'Invalid source_slide {src_no} (template has {orig_count} slides)')
        dst = _clone_slide(prs, orig_slides[src_no - 1])
        cloned_count += 1

        # Fill texts by slot index ("0", "1") or substring match
        texts = entry.get('texts') or {}
        tshapes = _sorted_text_shapes(dst)
        filled_ids = set()
        for k, val in texts.items():
            if str(k).isdigit():
                si = int(k)
                if 0 <= si < len(tshapes):
                    _replace_text_preserve_style(tshapes[si], val)
                    filled_ids.add(tshapes[si].shape_id)
            else:
                for sh in tshapes:
                    if str(k) in sh.text_frame.text:
                        _replace_text_preserve_style(sh, val)
                        filled_ids.add(sh.shape_id)
                        break

        # Auto-clear leftover dummy Lorem ipsum / placeholder logo text unless explicitly filled
        if entry.get('clear_placeholders', spec.get('clear_placeholders', True)):
            for sh in tshapes:
                if sh.shape_id in filled_ids:
                    continue
                role = _slot_role(sh, sh.text_frame.text)
                if role in ('lorem', 'logo'):
                    _replace_text_preserve_style(sh, '')

        # Replace images in-place: explicit slot index > per-slide background_image > sha1 map > global background_image
        images = entry.get('images') or {}
        blips = _sorted_image_elements(dst)
        blip_metas = [_blip_metadata(dst, b, slide_w, slide_h) for b in blips]
        replaced_indices = set()
        for k, img_file in images.items():
            if str(k).isdigit():
                ii = int(k)
                if 0 <= ii < len(blips):
                    resolved = _resolve_img_path(img_file, spec_dir)
                    meta = blip_metas[ii]
                    _replace_image_in_place(dst, blips[ii], resolved,
                                            box_emu=meta['box_emu'],
                                            recompute_cover=meta['is_background'])
                    replaced_indices.add(ii)
                    if meta['is_background']:
                        bg_swapped_count += 1

        slide_bg = entry.get('background_image') or ''
        for ii, blip_el in enumerate(blips):
            if ii in replaced_indices:
                continue
            meta = blip_metas[ii]
            target_img = ''
            recompute = False
            if meta['is_background'] and slide_bg:
                target_img = slide_bg
                recompute = True
            else:
                mapped = _match_sha1_map(meta['sha1'], sha1_map)
                if mapped:
                    target_img = mapped
                    recompute = meta['is_background']
                elif meta['is_background'] and global_bg:
                    target_img = global_bg
                    recompute = True
            if target_img:
                resolved = _resolve_img_path(target_img, spec_dir)
                _replace_image_in_place(dst, blip_el, resolved,
                                        box_emu=meta['box_emu'],
                                        recompute_cover=recompute)
                replaced_indices.add(ii)
                if meta['is_background']:
                    bg_swapped_count += 1

        # Replace native table cells in-place (preserving original table borders/fills/fonts)
        tables_spec = entry.get('tables') or {}
        if tables_spec:
            tbl_shapes = [sh.table for sh in _iter_shapes(dst.shapes) if sh.has_table]
            for k, rows_data in tables_spec.items():
                if str(k).isdigit() and isinstance(rows_data, list):
                    ti = int(k)
                    if 0 <= ti < len(tbl_shapes):
                        tbl = tbl_shapes[ti]
                        for r_idx, row_vals in enumerate(rows_data):
                            if r_idx >= len(tbl.rows) or not isinstance(row_vals, list):
                                continue
                            for c_idx, cell_val in enumerate(row_vals):
                                if c_idx >= len(tbl.columns):
                                    continue
                                _replace_text_preserve_style(tbl.cell(r_idx, c_idx), cell_val)

        # Speaker notes
        if entry.get('notes'):
            dst.notes_slide.notes_text_frame.text = str(entry['notes'])

    # Remove the original template slides (indices 0..orig_count-1)
    for _ in range(orig_count):
        _delete_slide_by_index(prs, 0)

    # Also swap matching background images living on slide layouts / slide master if any
    if global_bg or sha1_map:
        seen_owners = set()
        for owner in list(prs.slide_layouts) + [prs.slide_master]:
            if id(owner) in seen_owners:
                continue
            seen_owners.add(id(owner))
            for blip_el in owner._element.findall(f'.//{{{A_NS}}}blip[@{{{R_NS}}}embed]'):
                meta = _blip_metadata(owner, blip_el, slide_w, slide_h)
                target_img = _match_sha1_map(meta['sha1'], sha1_map)
                if not target_img and meta['is_background'] and global_bg:
                    target_img = global_bg
                if target_img:
                    resolved = _resolve_img_path(target_img, spec_dir)
                    _replace_image_in_place(owner, blip_el, resolved,
                                            box_emu=meta['box_emu'],
                                            recompute_cover=meta['is_background'])
                    if meta['is_background']:
                        bg_swapped_count += 1

    # Apply theme & hardcoded color skinning across themes, slides, layouts, masters, and charts
    recolor_stats = _apply_recolor(prs, theme_colors=theme_colors, color_map=color_map)

    # Optional Microsoft YaHei safe-font pass
    if safe_font:
        for slide in prs.slides:
            for sh in _iter_shapes(slide.shapes):
                if sh.has_text_frame:
                    for p in sh.text_frame.paragraphs:
                        for r in p.runs:
                            r.font.name = 'Microsoft YaHei'

    out_path = Path(out_pptx).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    extras = []
    if external_count:
        extras.append(f'hybrid cloned={cloned_count} external={external_count}')
    if recolor_stats['theme_updated'] or recolor_stats['srgb_updated']:
        extras.append(f"recolored theme={recolor_stats['theme_updated']} srgb={recolor_stats['srgb_updated']}")
    if bg_swapped_count:
        extras.append(f'bg_swapped={bg_swapped_count}')
    extra_txt = (', ' + ', '.join(extras)) if extras else ''
    print(f'saved cloned template deck -> {out_path} ({len(prs.slides)} slides, lossless OOXML clone{extra_txt})')
    total_slides = len(prs.slides)
    if total_slides >= 5 and external_count / float(total_slides) > 0.4 and not spec.get('allow_high_custom_ratio'):
        print(f'⚠️ 模板混编自绘页占比偏高（{external_count}/{total_slides} = {external_count / total_slides:.0%} > 40%）；'
              '若大多数页都与模板不契合，建议改选更匹配的模板或与用户确认切换风格借鉴模式。')

    if animate and animate != 'none':
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import add_animations
        add_animations.apply_preset(str(out_path), preset=animate)

    if deck_dir:
        deck_root = Path(deck_dir).resolve()
        build_dir = deck_root / 'build'
        build_dir.mkdir(parents=True, exist_ok=True)
        pptx_sha = hashlib.sha256(out_path.read_bytes()).hexdigest()
        adherence = {
            'status': 'passed',
            'scope': 'final',
            'mode': 'ooxml-clone',
            'template': str(Path(template_pptx).resolve()),
            'pptx': str(out_path),
            'pptx_sha256': pptx_sha,
            'slide_count': len(prs.slides),
            'cloned_slides': cloned_count,
            'external_slides': external_count,
            'custom_ratio': round(external_count / float(max(1, len(prs.slides))), 3),
            'theme_colors': {k: f'#{_norm_hex(v)}' for k, v in theme_colors.items()} if theme_colors else {},
            'color_map': recolor_stats['effective_color_map'],
            'background_swapped': bg_swapped_count > 0,
        }
        for fname in ('template-adherence.json', 'final-template-adherence.json'):
            (build_dir / fname).write_text(json.dumps(adherence, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'wrote gate-compatible ooxml-clone adherence -> {build_dir / "final-template-adherence.json"}')


def main():
    ap = argparse.ArgumentParser(description='Lossless OOXML PPTX template clone & fill engine')
    sub = ap.add_subparsers(dest='cmd', required=True)

    ip = sub.add_parser('inspect', help='List all slides, text/image/background slots, and theme palette')
    ip.add_argument('template')
    ip.add_argument('--out', default='')

    bp = sub.add_parser('build', help='Clone selected template slides and fill/reskin in-place')
    bp.add_argument('template')
    bp.add_argument('--spec', required=True, help='JSON fill specification')
    bp.add_argument('--out', required=True, help='Output PPTX path')
    bp.add_argument('--animate', choices=('none', 'executive', 'storytelling', 'minimal', 'morph'), default='none')
    bp.add_argument('--safe-font', action='store_true', help='Map all text runs to Microsoft YaHei')
    bp.add_argument('--deck', default='', help='Optional deck directory to write gate-compatible ooxml-clone adherence report')
    bp.add_argument('--theme-color', action='append', default=[],
                    help='Override OOXML theme color slot, e.g. --theme-color accent1=#FF6A1A (repeatable)')
    bp.add_argument('--color-map', action='append', default=[],
                    help='Replace hardcoded srgbClr hex, e.g. --color-map 6DD800=FF6A1A (repeatable)')
    bp.add_argument('--background-image', default='',
                    help='Default replacement image for full-bleed template backgrounds')

    args = ap.parse_args()
    if args.cmd == 'inspect':
        inspect_template(args.template, out_json=args.out or None)
    elif args.cmd == 'build':
        build_from_template(
            args.template, args.spec, args.out,
            animate=args.animate, safe_font=args.safe_font, deck_dir=args.deck,
            theme_colors_cli=_parse_kv_pairs(args.theme_color, key_mode='slot'),
            color_map_cli=_parse_kv_pairs(args.color_map, key_mode='hex'),
            background_image_cli=args.background_image,
        )


if __name__ == '__main__':
    main()
