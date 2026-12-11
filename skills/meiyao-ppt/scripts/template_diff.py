#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compare rendered pages with the selected strict template and bind the evidence.

Scores combine normalised edge correlation, low-resolution tone similarity and ink
coverage.  A score is usable only while the template, profile/lock, every source
page, every template reference image and every screenshot still have the hashes
recorded in the report.  Old or edited evidence is stale, never a pass.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

try:
    import numpy as np
    from PIL import Image, ImageFilter
except ImportError:  # pragma: no cover - skill dependencies
    raise SystemExit('需要 numpy 与 Pillow：python3 -m pip install numpy Pillow')

from workflow_state import file_sha256, source_fingerprint

SKILL = Path(__file__).resolve().parent.parent
THUMB = (640, 360)
SCHEMA_VERSION = 2


def load_gray(path):
    with Image.open(path) as image:
        return image.convert('L').resize(THUMB, Image.LANCZOS)


def edge_map(image):
    """Real gradients, unlike FIND_EDGES which amplifies the image border."""
    array = np.asarray(image.filter(ImageFilter.GaussianBlur(1.0)), dtype=np.float32) / 255.0
    grad_y, grad_x = np.gradient(array)
    return np.hypot(grad_x, grad_y)


def normalize(array):
    peak = float(np.percentile(array, 99.5)) or 1.0
    return np.clip(array / peak, 0.0, 1.0)


def similarity_details(output_path, reference_path):
    """Return (score, structure, tone, ink, heat) for two rendered pages."""
    out_gray = load_gray(output_path)
    ref_gray = load_gray(reference_path)
    out_edge = normalize(edge_map(out_gray))
    ref_edge = normalize(edge_map(ref_gray))
    a = out_edge - out_edge.mean()
    b = ref_edge - ref_edge.mean()
    denom = float(np.sqrt((a * a).sum() * (b * b).sum()))
    structure = float((a * b).sum() / denom) if denom > 1e-6 else 0.0
    if float(out_edge.std()) < 0.02 or float(ref_edge.std()) < 0.02:
        structure = 0.0
    structure = max(0.0, structure)
    small_out = np.asarray(out_gray.resize((80, 45), Image.LANCZOS), dtype=np.float32) / 255.0
    small_ref = np.asarray(ref_gray.resize((80, 45), Image.LANCZOS), dtype=np.float32) / 255.0
    tone_delta = float(np.abs(small_out - small_ref).mean())
    tone = max(0.0, 1.0 - tone_delta * 2.5)
    ink_out = float((small_out < 0.82).mean())
    ink_ref = float((small_ref < 0.82).mean())
    ink = max(0.0, 1.0 - abs(ink_out - ink_ref) / max(0.06, ink_ref))
    score = 0.5 * structure + 0.3 * tone + 0.2 * ink
    heat = np.abs(out_edge - ref_edge)
    return (round(score, 3), round(structure, 3), round(tone, 3),
            round(ink, 3), heat)


def similarity(output_path, reference_path):
    """DSH-compatible four-tuple; ink is included in score and detailed reports."""
    score, structure, tone, _ink, heat = similarity_details(output_path, reference_path)
    return score, structure, tone, heat


def write_heatmap(heat, path):
    scaled = np.clip(heat * 3.0, 0.0, 1.0)
    rgb = np.zeros((*scaled.shape, 3), dtype=np.uint8)
    rgb[..., 0] = (scaled * 255).astype(np.uint8)
    rgb[..., 1] = (scaled * 120).astype(np.uint8)
    Image.fromarray(rgb).save(path)


def load_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def file_record(path):
    path = Path(path).resolve()
    return {'path': str(path), 'sha256': file_sha256(path)}


def reference_page(reference_dir, slide):
    for pattern in ('p%d.png', 'p%d.jpg', '%02d.png', '%02d.jpg', '%d.png', '%d.jpg'):
        path = Path(reference_dir) / (pattern % slide)
        if path.is_file():
            return path
    return None


def page_pairs(src, reference_dir):
    """Keep every HTML page, including malformed pages that cannot be scored."""
    pairs = []
    for html in sorted(Path(src).glob('*.html')):
        match = re.search(r'data-template-slide="(\d+)"', html.read_text(encoding='utf-8'))
        slide = int(match.group(1)) if match else None
        pairs.append((html, slide, reference_page(reference_dir, slide) if slide else None))
    return pairs


def find_shots(deck, explicit=''):
    if explicit:
        return Path(explicit)
    deck = Path(deck)
    for candidate in ('build/shots-rep', 'build/shots', 'representative',
                      'build/representative', 'build/preview'):
        folder = deck / candidate
        if folder.is_dir() and any(folder.glob('*.png')):
            return folder
    return deck / 'representative'


def screenshot_map(shots_dir):
    images = sorted(shots_dir.glob('*.png')) + sorted(shots_dir.glob('*.jpg'))
    images = [p for p in images if 'contact' not in p.name and '-diff' not in p.name]
    by_name = {}
    for path in images:
        # PNG wins when both formats exist for one page.
        if path.stem not in by_name or path.suffix.lower() == '.png':
            by_name[path.stem] = path
    return by_name


def template_binding(deck, template_profile=''):
    """Resolve and verify the same strict template chain used by check_template."""
    deck = Path(deck).resolve()
    profile_path = Path(template_profile).resolve() if template_profile else deck / 'template/template.json'
    lock_path = profile_path.parent / 'template-lock.json'
    selection_path = deck / 'template-selection.json'
    for path in (profile_path, lock_path, selection_path):
        if not path.is_file():
            raise SystemExit('缺少严格模板绑定文件：' + str(path))
    profile = load_json(profile_path)
    lock = load_json(lock_path)
    selection = load_json(selection_path)
    if selection.get('mode') != 'template' or not selection.get('template'):
        raise SystemExit('模板差异评分只用于内置严格模板模式')
    source = (SKILL / selection['template']['path']).resolve()
    if not source.is_file():
        raise SystemExit('锁定模板不存在：' + str(source))
    digest = file_sha256(source)
    if not (digest == lock.get('source_sha256') == profile.get('source_sha256')):
        raise SystemExit('模板文件、template.json 与 template-lock.json 哈希不一致；先重新提取模板')
    return {
        'source_template': file_record(source),
        'template_profile': file_record(profile_path),
        'template_lock': file_record(lock_path),
        'template_selection': file_record(selection_path),
        'source_sha256': digest,
        'expected_layout': lock.get('recommended_layout'),
    }


def evidence_binding(src, shots_dir, reference_dir):
    return {
        'src': {'path': str(Path(src).resolve()), 'sha256': source_fingerprint(src)},
        'screenshots': {'path': str(Path(shots_dir).resolve()),
                        'sha256': source_fingerprint(shots_dir)},
        'template_references': {'path': str(Path(reference_dir).resolve()),
                                'sha256': source_fingerprint(reference_dir)},
    }


def build(deck, src, reference, fail_under, accept_low, heatmap_dir, shots='',
          template_profile=''):
    deck = Path(deck).resolve()
    src = Path(src).resolve()
    reference = Path(reference).resolve()
    if not reference.is_dir():
        raise SystemExit('缺少模板参考渲染：先运行 real_render.py <锁定模板.pptx> --out %s'
                         % (deck / 'template/render'))
    shots_dir = find_shots(deck, shots).resolve()
    by_name = screenshot_map(shots_dir)
    pairs = page_pairs(src, reference)
    binding = template_binding(deck, template_profile)
    binding.update(evidence_binding(src, shots_dir, reference))
    page_map_path = deck / 'template/page-map.json'
    page_map = load_json(page_map_path) if page_map_path.is_file() else {}
    custom_plan_nos = {
        row.get('page_no') for row in page_map.get('pages') or []
        if row.get('status') == 'template-custom'
    }
    rows = []
    for html, slide, ref in pairs:
        text = html.read_text(encoding='utf-8')
        shot = by_name.get(html.stem)
        row = {'page': html.stem, 'template_slide': slide,
               'source_page': file_record(html), 'score': None,
               'structure': None, 'tone': None, 'ink': None, 'issues': []}
        if 'data-template-custom="true"' in text:
            m_no = re.search(r'data-plan-no="(\d+)"', text)
            if m_no and int(m_no.group(1)) in custom_plan_nos:
                row['custom_shell'] = True
                row['skipped_diff'] = True
                if shot is not None:
                    row['screenshot'] = file_record(shot)
                rows.append(row)
                continue
            row['issues'].append('声明了 data-template-custom 但未在 page-map.json 中登记')
        if slide is None:
            row['issues'].append('缺少 data-template-slide')
        if shot is None:
            row['issues'].append('缺少输出截图')
        else:
            row['screenshot'] = file_record(shot)
        if ref is None:
            row['issues'].append('缺少模板参考页')
        else:
            row['template_reference'] = file_record(ref)
        if not row['issues']:
            score, structure, tone, ink, heat = similarity_details(shot, ref)
            row.update(score=score, structure=structure, tone=tone, ink=ink)
            if heatmap_dir:
                target = Path(heatmap_dir) / (html.stem + '-diff.png')
                target.parent.mkdir(parents=True, exist_ok=True)
                write_heatmap(heat, target)
                row['heatmap'] = str(target.resolve())
        rows.append(row)
    if not rows:
        rows.append({'page': '', 'template_slide': None, 'score': None,
                     'structure': None, 'tone': None, 'ink': None,
                     'issues': ['没有可比较的 HTML 源页']})
    scored = [row for row in rows if row.get('score') is not None]
    low = [row for row in scored if row['score'] < fail_under]
    missing = [row for row in rows if row.get('score') is None and not row.get('skipped_diff')]
    if missing:
        status = 'incomplete'
    elif low and not accept_low.strip():
        status = 'failed'
    elif low:
        status = 'accepted'
    else:
        status = 'passed'
    return {
        'schema_version': SCHEMA_VERSION,
        'status': status,
        'binding': binding,
        'threshold': fail_under,
        'accept_reason': accept_low.strip(),
        'pages': rows,
        'low_pages': [row['page'] for row in low],
        'mean_score': round(sum(row['score'] for row in scored) / len(scored), 3) if scored else 0.0,
        'note': '分数=0.5×结构边缘相关+0.3×明暗接近度+0.2×墨水覆盖；'
                '仅用于发现明显差异，不代替用户批准。报告必须通过哈希复核才算有效。',
    }


def binding_issues(report, deck, src, reference, shots='', template_profile=''):
    """Return why a report cannot pass now; schema-1 reports are always stale."""
    if report.get('schema_version') != SCHEMA_VERSION or not report.get('binding'):
        return ['旧版或缺少哈希绑定的模板差异报告；重新运行 template_diff.py']
    issues = []
    try:
        current = template_binding(deck, template_profile)
        current.update(evidence_binding(src, find_shots(deck, shots).resolve(),
                                        Path(reference).resolve()))
    except (OSError, ValueError, SystemExit) as exc:
        return ['无法复核模板差异绑定：%s' % exc]
    old = report['binding']
    for key in ('source_template', 'template_profile', 'template_lock', 'template_selection'):
        if old.get(key) != current.get(key):
            issues.append('%s 已变化或与当前严格模板不一致' % key)
    for key in ('src', 'screenshots', 'template_references'):
        if old.get(key) != current.get(key):
            issues.append('%s 已变化；旧截图/参考图评分不可复用' % key)
    expected_pages = {html.stem: html for html, _, _ in page_pairs(src, reference)}
    rows = report.get('pages') or []
    if {row.get('page') for row in rows} != set(expected_pages):
        issues.append('报告页集合与当前 HTML 源页不一致')
    for row in rows:
        html = expected_pages.get(row.get('page'))
        if html is None:
            continue
        if row.get('source_page') != file_record(html):
            issues.append('%s 的源页哈希已变化' % html.name)
        for key in ('screenshot', 'template_reference'):
            record = row.get(key)
            if not record:
                if row.get('score') is not None:
                    issues.append('%s 的 %s 缺少哈希' % (html.name, key))
                continue
            try:
                if file_record(record['path']) != record:
                    issues.append('%s 的 %s 哈希已变化' % (html.name, key))
            except (OSError, KeyError, ValueError):
                issues.append('%s 的 %s 无法读取' % (html.name, key))
    return issues


def markdown(report):
    lines = ['# 模板结构相似度', '',
             '状态：**%s**（阈值 %.2f，均值 %.3f）'
             % (report['status'], report['threshold'], report['mean_score']), '',
             '| 页 | 模板页 | 相似度 | 结构 | 明暗 | 墨水 | 热图 |',
             '| --- | --- | --- | --- | --- | --- | --- |']
    for row in report['pages']:
        if row.get('skipped_diff'):
            lines.append('| %s | %s | 豁免 | — | — | — | 模板壳自绘页（已登记 template-custom） |'
                         % (row['page'], row['template_slide'] or '—'))
            continue
        if row.get('score') is None:
            lines.append('| %s | %s | — | — | — | — | %s |'
                         % (row['page'], row['template_slide'], '；'.join(row['issues'])))
            continue
        lines.append('| %s | %s | %.3f | %.3f | %.3f | %.3f | %s |' % (
            row['page'], row['template_slide'], row['score'], row['structure'],
            row['tone'], row['ink'], '`%s`' % row['heatmap'] if row.get('heatmap') else '—'))
    if report['accept_reason']:
        lines += ['', '低分放行理由：%s' % report['accept_reason']]
    source = report['binding']['source_template']
    lines += ['', '绑定模板：`%s` · SHA-256 `%s`' % (source['path'], source['sha256']),
              '', '> %s' % report['note'], '']
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description='输出页与锁定模板页的哈希绑定差异评分')
    ap.add_argument('--deck', required=True)
    ap.add_argument('--src', required=True)
    ap.add_argument('--template', default='', help='template.json（默认 <deck>/template/template.json）')
    ap.add_argument('--reference', default='', help='模板逐页渲染目录')
    ap.add_argument('--shots', default='', help='逐页截图目录')
    ap.add_argument('--fail-under', type=float, default=0.50)
    ap.add_argument('--accept-low', default='', help='低于阈值但仍放行时写明理由')
    ap.add_argument('--heatmap-dir', default='')
    ap.add_argument('--out-json', default='')
    ap.add_argument('--out-md', default='')
    args = ap.parse_args(argv)
    if not 0.0 < args.fail_under <= 1.0:
        ap.error('--fail-under 必须在 0–1 之间')
    deck = Path(args.deck)
    profile = args.template or str(deck / 'template/template.json')
    reference = args.reference or str(deck / 'template/render/pages')
    heats = args.heatmap_dir or str(deck / 'build/diff')
    report = build(deck, args.src, reference, args.fail_under, args.accept_low, heats,
                   args.shots, profile)
    out_json = Path(args.out_json or (deck / 'build/template-diff.json'))
    out_md = Path(args.out_md or (deck / 'build/template-diff.md'))
    for path in (out_json, out_md):
        path.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    out_md.write_text(markdown(report), encoding='utf-8')
    print(markdown(report))
    print('saved %s' % out_json)
    return 0 if report['status'] in ('passed', 'accepted') else 1


if __name__ == '__main__':
    raise SystemExit(main())
