#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""HTML Shell & Content Fragment Ownership Composer for meiyao-ppt (v2.1).

Implements the ownership contract + strict template compatibility with
`build_deck.py` and `check_template.py`:
- Native clone pages stay on `template_clone_fill.py` (`fill-spec.json`) and are
  NOT converted to HTML.
- All HTML-authored pages (both mixed-mode custom pages in stable lane and
  creative-lane HTML pages) use:
    * Program-owned shell:       build/shells/<page_id>.shell.html
    * Model-owned fragment:      content/<page_id>.fragment.html
    * Program-composed output:   slides/<nn>.html (or custom_html/<nn>.html)
    * Composed stylesheet:       <out_dir>/style.css (with strict template.css)
    * Integrity manifest:        build/shells/manifest.json

Hard guarantees:
1. Re-running `init` NEVER overwrites an existing model `content/<page_id>.fragment.html`.
2. `compose` checks synthesized output HTML against `manifest.json` before writing.
   If directly tampered with, `compose` FAILS LOUDLY with a diff and stops.
3. `verify` checks synthesized HTML, current fragment sha256, current shell sha256,
   and `plan.json` / `page-map.json` consistency — editing a fragment without
   re-composing is caught immediately!
4. Strict template shells include `<meta name="template-profile" content="<sha>">`,
   `data-plan-no`, `data-template-slide` / `data-template-slot` (from real
   `template/page-map.json` and `template/template.json`), or `data-template-custom="true"`
   ONLY when registered as `template-custom` in `page-map.json`.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import html as html_lib
import json
import re
from pathlib import Path
from typing import Any

CONTENT_MARKER = '<!-- MEIYAO:CONTENT_SLOT -->'
MANIFEST_REL = Path('build') / 'shells' / 'manifest.json'
FORBIDDEN_FRAGMENT_PATTERNS = (
    (re.compile(r'<\s*/?\s*(?:html|head|body)\b', re.IGNORECASE), 'fragment 不得包含 <html>/<head>/<body> 标签'),
    (re.compile(r'\bdata-template-custom(?:-reason)?\s*=', re.IGNORECASE), 'fragment 不得私自声明 data-template-custom 属性'),
    (re.compile(r'\bdata-template-source\s*=', re.IGNORECASE), 'fragment 不得私自声明 data-template-source 属性'),
    (re.compile(r'\bdata-template-slide\s*=', re.IGNORECASE), 'fragment 不得私自声明 data-template-slide 属性'),
    (re.compile(r'\bdata-template-slot\s*=', re.IGNORECASE), 'fragment 不得私自声明 data-template-slot 属性'),
    (re.compile(r'\bdata-plan-no\s*=', re.IGNORECASE), 'fragment 不得私自声明 data-plan-no 属性'),
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_text(text: str) -> str:
    return _sha256_bytes(text.encode('utf-8'))


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _load_json(path: Path, default: Any = None) -> Any:
    if path.is_file():
        return json.loads(path.read_text(encoding='utf-8'))
    return default


def _save_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return path


def resolve_asset_path(deck: Path, raw_path: str) -> Path:
    """Resolve an asset path once, preventing double deck-root prefixing."""
    raw = str(raw_path or '').strip()
    if not raw:
        return deck
    p = Path(raw)
    if p.is_absolute():
        return p.resolve()
    deck_res = deck.resolve()
    deck_name = deck_res.name
    parts = p.parts
    if len(parts) >= 2 and parts[0] == deck_name:
        cand = (deck_res / Path(*parts[1:])).resolve()
        if cand.exists():
            return cand
    cand_direct = (deck_res / p).resolve()
    if cand_direct.exists():
        return cand_direct
    cand_cwd = p.resolve()
    if cand_cwd.exists():
        return cand_cwd
    return cand_direct


def _page_id_for(page: dict[str, Any]) -> str:
    pid = str(page.get('page_id') or '').strip()
    if pid:
        return pid
    no = int(page.get('no') or page.get('page_no') or 1)
    return f'p{no:02d}'


def _page_no_for(page: dict[str, Any], idx: int) -> int:
    return int(page.get('no') or page.get('page_no') or idx)


def _needs_html_shell(page: dict[str, Any], lane: str) -> bool:
    """Native clone pages stay on fill-spec.json; only HTML pages use shells."""
    mode = str(page.get('render_mode') or page.get('mode') or '').lower()
    if mode in ('clone', 'template_clone', 'native_clone'):
        return False
    if mode in ('custom_html', 'html', 'hero', 'external_slide'):
        return True
    if page.get('template_custom') is True or page.get('external_slide'):
        return True
    return lane == 'full'


def _read_template_meta(deck: Path) -> dict[str, Any]:
    meta: dict[str, Any] = {
        'canvas_w': 1600,
        'canvas_h': 900,
        'template_id': '',
        'source_sha256': '',
        'strict': False,
        'page_map': {},
        'template_slides_by_no': {},
        'px_per_pt': 1600.0 / 960.0,
    }
    sel = _load_json(deck / 'template-selection.json', {})
    if isinstance(sel, dict):
        tpl = sel.get('template') or {}
        if isinstance(tpl, dict):
            meta['template_id'] = str(tpl.get('id') or '')
        if sel.get('mode') == 'template':
            meta['strict'] = True
    lock = _load_json(deck / 'template' / 'template-lock.json', {})
    if isinstance(lock, dict) and lock.get('source_sha256'):
        meta['source_sha256'] = str(lock['source_sha256'])
        meta['strict'] = True
    prof = _load_json(deck / 'template' / 'template.json', {})
    if isinstance(prof, dict):
        slide_size = prof.get('slide_size') or {}
        design_space = slide_size.get('design_space') or {}
        if design_space.get('px_per_pt'):
            meta['px_per_pt'] = float(design_space['px_per_pt'])
        if design_space.get('width_px'):
            meta['canvas_w'] = int(design_space['width_px'])
        if design_space.get('height_px'):
            meta['canvas_h'] = int(design_space['height_px'])
        canvas = prof.get('canvas') or {}
        if isinstance(canvas, dict):
            if canvas.get('width_px'):
                meta['canvas_w'] = int(canvas['width_px'])
            if canvas.get('height_px'):
                meta['canvas_h'] = int(canvas['height_px'])
            if canvas.get('width_pt') and canvas.get('width_px') and not design_space.get('px_per_pt'):
                meta['px_per_pt'] = float(canvas['width_px']) / float(canvas['width_pt'])
        if prof.get('source_sha256') and not meta['source_sha256']:
            meta['source_sha256'] = str(prof['source_sha256'])
        for sl in prof.get('slides') or []:
            sno = sl.get('no') if sl.get('no') is not None else sl.get('slide_no')
            if sno is not None:
                meta['template_slides_by_no'][int(sno)] = sl
    pm = _load_json(deck / 'template' / 'page-map.json', {})
    if isinstance(pm, dict):
        for row in pm.get('pages') or []:
            pno = row.get('page_no')
            if pno is not None:
                meta['page_map'][int(pno)] = row
    return meta


def _write_style_css(deck: Path, out_dir: Path, template_meta: dict[str, Any]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    canvas_w = int(template_meta.get('canvas_w') or 1600)
    canvas_h = int(template_meta.get('canvas_h') or 900)
    tpl_css_path = deck / 'template' / 'template.css'
    parts = []
    if template_meta.get('strict') or tpl_css_path.is_file():
        parts.append('/* template-profile: strict */')
    if tpl_css_path.is_file():
        parts.append(tpl_css_path.read_text(encoding='utf-8').strip())
    parts.append(
        f'html, body {{ margin: 0; padding: 0; width: {canvas_w}px; height: {canvas_h}px; overflow: hidden; }}\n'
        f'.stage {{ position: relative; width: {canvas_w}px; height: {canvas_h}px; box-sizing: border-box; }}\n'
        '.slide-content { position: relative; width: 100%; height: 100%; box-sizing: border-box; }\n'
    )
    css_path = out_dir / 'style.css'
    css_path.write_text('\n\n'.join(parts) + '\n', encoding='utf-8')
    return css_path


def _render_slot_anchors(template_meta: dict[str, Any], tpl_slide_no: int) -> str:
    """Emit real mapped template slot anchors from template/template.json (`text_slots` / `slots`)."""
    sl = (template_meta.get('template_slides_by_no') or {}).get(int(tpl_slide_no))
    if not isinstance(sl, dict):
        return ''
    # Real template.json uses `text_slots` (see check_template.py:230); fall back to `slots` for synthetic fixtures
    slots = sl.get('text_slots') if sl.get('text_slots') is not None else (sl.get('slots') or [])
    px_per_pt = float(template_meta.get('px_per_pt') or (1600.0 / 960.0))
    lines = []
    for slot in slots:
        sid = str(slot.get('slot_id') or '').strip()
        rect = slot.get('rect') or [0, 0, 0, 0]
        fpt = slot.get('font_size_pt')
        if not sid or len(rect) != 4:
            continue
        fpx = round(float(fpt) * px_per_pt, 1) if isinstance(fpt, (int, float)) and fpt > 0 else 18.0
        style = (
            f'position:absolute;left:{float(rect[0]):.1f}px;top:{float(rect[1]):.1f}px;'
            f'width:{float(rect[2]):.1f}px;height:{float(rect[3]):.1f}px;font-size:{fpx:.1f}px;'
        )
        lines.append(f'      <div class="tpl-text tpl-slot" data-template-slot="{html_lib.escape(sid)}" style="{style}"></div>')
    return '\n'.join(lines)


def _build_shell_html(
    deck: Path,
    page: dict[str, Any],
    page_id: str,
    page_no: int,
    template_meta: dict[str, Any],
) -> tuple[str, bool, str]:
    canvas_w = int(template_meta.get('canvas_w') or 1600)
    canvas_h = int(template_meta.get('canvas_h') or 900)
    source_hash = str(template_meta.get('source_sha256') or '')
    template_id = str(template_meta.get('template_id') or '')
    title = html_lib.escape(str(page.get('title') or f'Slide {page_no}'))

    map_row = (template_meta.get('page_map') or {}).get(page_no)
    if isinstance(map_row, dict):
        is_custom = map_row.get('status') == 'template-custom'
        custom_reason = str(map_row.get('template_custom_reason') or page.get('template_custom_reason') or '').strip()
        tpl_slide = map_row.get('template_slide')
        adaptation_sha = str((map_row.get('module_adaptation') or {}).get('sha256') or '').strip()
    else:
        is_custom = bool(page.get('template_custom'))
        custom_reason = str(page.get('template_custom_reason') or '').strip()
        tpl_slide = page.get('template_slide')
        adaptation_sha = ''

    body_attrs = [
        f'data-page-id="{html_lib.escape(page_id)}"',
        f'data-plan-no="{page_no}"',
        f'data-page-no="{page_no}"',
        f'data-canvas="{canvas_w}x{canvas_h}"',
    ]
    if template_id:
        body_attrs.append(f'data-template-id="{html_lib.escape(template_id)}"')
    if source_hash:
        body_attrs.append(f'data-template-source="{html_lib.escape(source_hash)}"')
    if is_custom:
        body_attrs.append('data-template-custom="true"')
        if custom_reason:
            body_attrs.append(f'data-template-custom-reason="{html_lib.escape(custom_reason)}"')
    elif tpl_slide is not None:
        body_attrs.append(f'data-template-slide="{int(tpl_slide)}"')
        if adaptation_sha:
            body_attrs.append(f'data-template-adaptation="{html_lib.escape(adaptation_sha)}"')

    profile_meta = (
        f'  <meta name="template-profile" content="strict:{html_lib.escape(source_hash)}">\n'
        if source_hash else ''
    )

    slot_block = ''
    if not is_custom and tpl_slide is not None:
        rendered_slots = _render_slot_anchors(template_meta, int(tpl_slide))
        if rendered_slots:
            slot_block = rendered_slots + '\n'
        else:
            slot_block = f'      <div class="tpl-slot" data-template-slot="slide_{int(tpl_slide)}_body" style="position:absolute;left:64.0px;top:120.0px;width:{canvas_w - 128}.0px;height:{canvas_h - 180}.0px;font-size:20.0px;"></div>\n'

    shell = (
        '<!DOCTYPE html>\n'
        '<html lang="zh-CN">\n'
        '<head>\n'
        '  <meta charset="utf-8">\n'
        f'{profile_meta}'
        f'  <title>{title}</title>\n'
        '  <link rel="stylesheet" href="style.css">\n'
        '</head>\n'
        f'<body {" ".join(body_attrs)}>\n'
        '  <div class="stage">\n'
        '    <div class="slide-content">\n'
        f'{slot_block}'
        f'      {CONTENT_MARKER}\n'
        '    </div>\n'
        '  </div>\n'
        '</body>\n'
        '</html>\n'
    )
    return shell, is_custom, custom_reason


def _initial_fragment_html(page: dict[str, Any], page_id: str, page_no: int) -> str:
    title = html_lib.escape(str(page.get('title') or f'第 {page_no} 页'))
    lead_raw = page.get('lead') or ''
    if isinstance(lead_raw, list):
        lead_raw = ' '.join(str(x) for x in lead_raw if x)
    lead = html_lib.escape(str(lead_raw))
    lead_block = f'  <p class="slide-lead">{lead}</p>\n' if lead else ''
    return (
        f'<!-- Model-owned fragment for {page_id} (P{page_no:02d}). Edit content layout inside this file only. -->\n'
        '<section class="content-body">\n'
        f'  <h1 class="slide-title">{title}</h1>\n'
        f'{lead_block}'
        '</section>\n'
    )


def init_shells(
    deck: Path,
    lane: str = 'lite',
    out_dir_rel: str = '',
    only_pages: list[int] | None = None,
) -> dict[str, Any]:
    """Generate program-owned shells and initialize missing fragments (NEVER overwrites existing fragments)."""
    plan = _load_json(deck / 'plan' / 'plan.json')
    if not isinstance(plan, dict) or not plan.get('pages'):
        raise SystemExit(f'缺少有效 {deck / "plan" / "plan.json"}，无法生成 HTML 骨架')

    if not out_dir_rel:
        out_dir_rel = 'custom_html' if lane == 'lite' else 'slides'

    manifest_path = deck / MANIFEST_REL
    prev_manifest = _load_json(manifest_path, {}) or {}
    prev_entries = {e['page_id']: e for e in (prev_manifest.get('entries') or []) if isinstance(e, dict) and e.get('page_id')}

    shells_dir = deck / 'build' / 'shells'
    content_dir = deck / 'content'
    shells_dir.mkdir(parents=True, exist_ok=True)
    content_dir.mkdir(parents=True, exist_ok=True)

    template_meta = _read_template_meta(deck)
    entries = []
    created_fragments = []
    preserved_fragments = []
    shell_changed_pages = []

    for idx, page in enumerate(plan['pages'], start=1):
        pno = _page_no_for(page, idx)
        if only_pages and pno not in only_pages:
            continue
        if not _needs_html_shell(page, lane):
            continue

        pid = _page_id_for(page)
        shell_path = shells_dir / f'{pid}.shell.html'
        frag_path = content_dir / f'{pid}.fragment.html'
        out_rel = f'{out_dir_rel}/{pno:02d}.html'

        shell_html, is_custom, custom_reason = _build_shell_html(deck, page, pid, pno, template_meta)
        new_shell_sha = _sha256_text(shell_html)
        prev = prev_entries.get(pid, {})
        shell_changed = bool(prev.get('shell_sha256')) and prev.get('shell_sha256') != new_shell_sha
        shell_path.write_text(shell_html, encoding='utf-8')

        if frag_path.is_file():
            preserved_fragments.append(pid)
        else:
            frag_path.write_text(_initial_fragment_html(page, pid, pno), encoding='utf-8')
            created_fragments.append(pid)

        if shell_changed:
            shell_changed_pages.append(pid)

        entries.append({
            'page_id': pid,
            'page_no': pno,
            'shell_rel': f'build/shells/{pid}.shell.html',
            'fragment_rel': f'content/{pid}.fragment.html',
            'output_rel': out_rel,
            'template_custom': is_custom,
            'template_custom_reason': custom_reason,
            'shell_sha256': new_shell_sha,
            'fragment_sha256': _sha256_file(frag_path),
            'composed_sha256': prev.get('composed_sha256', ''),
            'needs_visual_review': bool(shell_changed or prev.get('needs_visual_review', False)),
        })

    manifest = {
        'schema_version': 2,
        'lane': lane,
        'out_dir_rel': out_dir_rel,
        'template_meta': {
            'canvas_w': template_meta['canvas_w'],
            'canvas_h': template_meta['canvas_h'],
            'template_id': template_meta['template_id'],
            'source_sha256': template_meta['source_sha256'],
            'strict': template_meta['strict'],
        },
        'entries': entries,
    }
    _save_json(manifest_path, manifest)
    return {
        'manifest_path': str(manifest_path),
        'total_shells': len(entries),
        'created_fragments': created_fragments,
        'preserved_fragments': preserved_fragments,
        'shell_changed_pages': shell_changed_pages,
    }


def _validate_fragment_text(pid: str, text: str) -> list[str]:
    errs = []
    for pat, msg in FORBIDDEN_FRAGMENT_PATTERNS:
        if pat.search(text):
            errs.append(f'{pid} ({msg})')
    return errs


def compose_shells(
    deck: Path,
    only_pages: list[int] | None = None,
    accept_shell_rebuild: bool = False,
) -> dict[str, Any]:
    """Compose shell + fragment into output HTML + style.css, failing loudly on direct output edits."""
    manifest_path = deck / MANIFEST_REL
    manifest = _load_json(manifest_path)
    if not isinstance(manifest, dict) or 'entries' not in manifest:
        raise SystemExit(f'缺少 {manifest_path}；请先运行 shell_compose.py init')

    tampered = []
    fragment_errors = []
    composed_files = []

    for entry in manifest['entries']:
        pno = int(entry['page_no'])
        if only_pages and pno not in only_pages:
            continue
        pid = entry['page_id']
        shell_path = deck / entry['shell_rel']
        frag_path = deck / entry['fragment_rel']
        out_path = deck / entry['output_rel']

        if not shell_path.is_file():
            fragment_errors.append(f'{pid}: 缺少程序外壳 {entry["shell_rel"]}')
            continue
        if not frag_path.is_file():
            fragment_errors.append(f'{pid}: 缺少模型片段 {entry["fragment_rel"]}')
            continue

        frag_text = frag_path.read_text(encoding='utf-8')
        fragment_errors.extend(_validate_fragment_text(pid, frag_text))

        prev_sha = entry.get('composed_sha256') or ''
        if not accept_shell_rebuild and prev_sha and out_path.is_file():
            actual_sha = _sha256_file(out_path)
            if actual_sha != prev_sha:
                shell_text = shell_path.read_text(encoding='utf-8')
                expected_html = shell_text.replace(CONTENT_MARKER, frag_text, 1)
                diff_lines = list(difflib.unified_diff(
                    expected_html.splitlines(),
                    out_path.read_text(encoding='utf-8').splitlines(),
                    fromfile=f'expected:{entry["output_rel"]}',
                    tofile=f'tampered:{entry["output_rel"]}',
                    n=2,
                ))[:24]
                tampered.append({
                    'page_id': pid,
                    'page_no': pno,
                    'output_rel': entry['output_rel'],
                    'fragment_rel': entry['fragment_rel'],
                    'diff_preview': '\n'.join(diff_lines),
                })

    if tampered or fragment_errors:
        return {
            'status': 'failed',
            'composed': [],
            'tampered': tampered,
            'fragment_errors': fragment_errors,
        }

    # Write <out_dir>/style.css (with strict template.css marker when applicable)
    template_meta = _read_template_meta(deck)
    out_dir = deck / (manifest.get('out_dir_rel') or 'slides')
    css_path = _write_style_css(deck, out_dir, template_meta)

    for entry in manifest['entries']:
        pno = int(entry['page_no'])
        if only_pages and pno not in only_pages:
            continue
        shell_text = (deck / entry['shell_rel']).read_text(encoding='utf-8')
        frag_text = (deck / entry['fragment_rel']).read_text(encoding='utf-8')
        if CONTENT_MARKER not in shell_text:
            raise SystemExit(f'{entry["shell_rel"]} 缺少内容挂载点 {CONTENT_MARKER}')

        composed_html = shell_text.replace(CONTENT_MARKER, frag_text, 1)
        out_path = deck / entry['output_rel']
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(composed_html, encoding='utf-8')

        entry['shell_sha256'] = _sha256_text(shell_text)
        entry['fragment_sha256'] = _sha256_text(frag_text)
        entry['composed_sha256'] = _sha256_text(composed_html)
        composed_files.append(str(out_path))

    manifest['style_css_rel'] = str(css_path.relative_to(deck))
    manifest['style_css_sha256'] = _sha256_file(css_path)
    _save_json(manifest_path, manifest)
    return {
        'status': 'ok',
        'composed': composed_files,
        'style_css': str(css_path),
        'tampered': [],
        'fragment_errors': [],
    }


def verify_shells(deck: Path) -> dict[str, Any]:
    """Verify synthesized HTML, current fragment freshness, shell freshness, and style.css."""
    manifest_path = deck / MANIFEST_REL
    manifest = _load_json(manifest_path)
    if not isinstance(manifest, dict):
        return {'status': 'failed', 'issues': [f'缺少 {manifest_path}']}

    plan = _load_json(deck / 'plan' / 'plan.json', {}) or {}
    plan_by_id = {_page_id_for(pg): pg for pg in (plan.get('pages') or [])}
    template_meta = _read_template_meta(deck)
    issues = []

    css_rel = manifest.get('style_css_rel')
    if css_rel:
        css_path = deck / css_rel
        if not css_path.is_file():
            issues.append(f'缺少合成样式表 {css_rel}')
        elif template_meta.get('strict') and 'template-profile: strict' not in css_path.read_text(encoding='utf-8'):
            issues.append(f'{css_rel} 缺少 strict template-profile 标记')

    for entry in manifest.get('entries') or []:
        pid = entry['page_id']
        shell_path = deck / entry['shell_rel']
        frag_path = deck / entry['fragment_rel']
        out_path = deck / entry['output_rel']
        if not shell_path.is_file():
            issues.append(f'{pid}: 缺少程序外壳 {entry["shell_rel"]}')
            continue
        if not frag_path.is_file():
            issues.append(f'{pid}: 缺少模型片段 {entry["fragment_rel"]}')
            continue
        if not out_path.is_file():
            issues.append(f'{pid}: 缺少合成产物 {entry["output_rel"]}')
            continue

        frag_text = frag_path.read_text(encoding='utf-8')
        issues.extend(_validate_fragment_text(pid, frag_text))

        # P0-4: Catch fragment or shell edits made after compose without re-composing!
        if _sha256_text(frag_text) != entry.get('fragment_sha256'):
            issues.append(f'{pid}: 模型片段 {entry["fragment_rel"]} 已修改但尚未重新合成（请先运行 --stage compose）')
        if _sha256_file(shell_path) != entry.get('shell_sha256'):
            issues.append(f'{pid}: 程序外壳 {entry["shell_rel"]} 已变化但尚未重新合成（请先运行 --stage compose）')
        if _sha256_file(out_path) != entry.get('composed_sha256'):
            issues.append(f'{pid}: 合成产物 {entry["output_rel"]} 与 manifest 哈希不一致（疑似被直接篡改）')

        pg = plan_by_id.get(pid)
        map_row = (template_meta.get('page_map') or {}).get(int(entry['page_no']))
        expected_custom = (map_row.get('status') == 'template-custom') if isinstance(map_row, dict) else (bool(pg.get('template_custom')) if pg is not None else bool(entry.get('template_custom')))
        if bool(entry.get('template_custom')) != expected_custom:
            issues.append(f'{pid}: 定制页状态与最新计划/映射不一致，请先重新生成外壳')

    return {'status': 'ok' if not issues else 'failed', 'issues': issues}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='HTML shell & fragment ownership composer')
    sub = ap.add_subparsers(dest='action', required=True)

    p_init = sub.add_parser('init')
    p_init.add_argument('--deck', required=True)
    p_init.add_argument('--lane', choices=('lite', 'full'), default='lite')
    p_init.add_argument('--out-dir', default='')
    p_init.add_argument('--pages', default='')

    p_comp = sub.add_parser('compose')
    p_comp.add_argument('--deck', required=True)
    p_comp.add_argument('--pages', default='')
    p_comp.add_argument('--accept-shell-rebuild', action='store_true')

    p_ver = sub.add_parser('verify')
    p_ver.add_argument('--deck', required=True)

    args = ap.parse_args(argv)
    deck = Path(args.deck).resolve()

    if args.action == 'init':
        only = [int(x.strip()) for x in args.pages.split(',') if x.strip().isdigit()] if args.pages.strip() else None
        res = init_shells(deck, lane=args.lane, out_dir_rel=args.out_dir, only_pages=only)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.action == 'compose':
        only = [int(x.strip()) for x in args.pages.split(',') if x.strip().isdigit()] if args.pages.strip() else None
        res = compose_shells(deck, only_pages=only, accept_shell_rebuild=args.accept_shell_rebuild)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res['status'] == 'ok' else 1

    res = verify_shells(deck)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res['status'] == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
