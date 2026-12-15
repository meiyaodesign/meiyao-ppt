"""Check fonts actually used by a project and exercise the selected renderer."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

from workflow_state import digest, load, save
from font_support import resolve_theme_font, scan_fonts, matching_faces, libreoffice_env


def normalized(name):
    return re.sub(r'[^a-z0-9\u4e00-\u9fff]', '', name.lower())


def used_fonts(deck, template='', extra=()):
    root = Path(deck)
    path = Path(template) if template else root / 'template/template.json'
    fonts = list(extra)
    if path.is_file():
        if path.suffix.lower() == '.pptx':
            from pptx_template import extract
            profile = extract(path)
        else:
            profile = load(path)
        theme_fonts = (profile.get('theme') or {}).get('fonts') or {}
        slides = profile.get('slides') or []
        mapping = root / 'template/page-map.json'
        if mapping.is_file():
            mapped = load(mapping)
            if mapped.get('status') == 'mapped' and mapped.get('template_sha256') == profile.get('source_sha256'):
                selected = {r['template_slide'] for r in mapped.get('pages') or []}
                slides = [s for s in slides if s['no'] in selected]
        for slide in slides:
            fonts.extend(resolve_theme_font(s['font'], theme_fonts)
                         for s in slide.get('text_slots') or [] if s.get('font'))
        for role in theme_fonts.values():
            fonts.extend(role.get(k) for k in ('ea', 'latin') if role.get(k))
    # Authored style may store font-family strings or a fonts list/dictionary.
    style = root / 'style.md'
    if style.exists():
        fonts.extend(re.findall(r'font-family\s*:\s*[\'"]?([^;\n]+)', style.read_text()))
    return sorted({str(f).split(',')[0].strip(' "\'') for f in fonts if str(f).strip()})


def resolve_fonts(fonts):
    from platform_compat import font_dirs
    rows = scan_fonts(font_dirs())
    return {f: sorted({r['path'] for r in matching_faces(f, rows)}) for f in fonts}


def probe_fonts(fonts, out, chrome, soffice, cjk):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    sample = '字体渲染验证 ABC 123' if cjk else 'Font rendering check ABC 123'
    html = out / 'font-probe.html'
    from html import escape
    html.write_text('<meta charset="utf-8">' + ''.join(
        '<p style="font-family:%s;font-size:24px">%s</p>' % (escape(json.dumps(f)), sample) for f in fonts))
    from platform_compat import file_url
    subprocess.run([chrome, '--headless=new', '--disable-gpu', '--allow-file-access-from-files',
                    '--screenshot=' + str(out / 'font-probe.png'), file_url(html)],
                   check=True, timeout=30, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if not soffice:
        return {'status': 'manual-required', 'note': '浏览器可运行；须用实际 PowerPoint/Keynote 验证字体并记录'}
    prs = Presentation()
    for f in fonts:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        shape = slide.shapes.add_textbox(Inches(.5), Inches(1), Inches(9), Inches(1))
        shape.text = sample
        run = shape.text_frame.paragraphs[0].runs[0]
        run.font.name, run.font.size = f, Pt(24)
    pptx = out / 'font-probe.pptx'
    prs.save(pptx)
    # Isolated profile prevents an already-running office instance consuming
    # this conversion request or blocking behind an unrelated user document.
    subprocess.run([soffice, '-env:UserInstallation=' + (out / 'office-profile').resolve().as_uri(),
                    '--headless', '--convert-to', 'pdf', '--outdir', str(out), str(pptx)],
                   check=True, timeout=60, env=libreoffice_env(),
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    import fitz
    from platform_compat import font_dirs
    font_faces = scan_fonts(font_dirs())
    doc = fitz.open(out / 'font-probe.pdf')
    substitutions = []
    for i, requested in enumerate(fonts):
        if i >= len(doc):
            substitutions.append({'requested': requested, 'actual': [], 'reason': '缺少渲染页'})
            continue
        page = doc[i]
        actual = sorted({row[3].split('+')[-1] for row in page.get_fonts()})
        # PDF font tables can include resources used on other pages. Inspect
        # actual text spans on this page, not that document-wide resource list.
        actual = sorted({s['font'] for b in page.get_text('dict')['blocks']
                         for line in b.get('lines', []) for s in line['spans']})
        aliases = {normalized(requested)}
        for face in matching_faces(requested, font_faces):
            aliases.update(normalized(n) for n in face['names'])
        def _matches_alias(actual_name):
            n = normalized(actual_name)
            if n in aliases:
                return True
            # LibreOffice PDF subsets occasionally truncate long PostScript names (e.g. AlibabaPuHuiTi_3_55_Regu)
            return any(len(n) >= 12 and (a.startswith(n) or n.startswith(a)) for a in aliases)

        if not any(_matches_alias(name) for name in actual):
            substitutions.append({'requested': requested, 'actual': actual})
        page.get_pixmap(matrix=fitz.Matrix(1.2, 1.2)).save(out / ('font-%02d.png' % (i+1)))
    doc.close()
    return {'status': 'font-substitution' if substitutions else 'rendered',
            'substitutions': substitutions,
            'note': '实际导出检测不替代画面目检；查看样张的中文、换行和缺字'}


def check_task(deck, template='', extra_fonts=(), probe=False, manual_note='', force=False, safe_font=False):
    from platform_compat import find_chrome, chrome_version
    from real_render import find_soffice
    root = Path(deck).resolve()
    fonts = ['Microsoft YaHei'] if safe_font else used_fonts(root, template, extra_fonts)
    plan = root / 'plan/plan.json'
    cjk = bool(plan.exists() and re.search(r'[\u4e00-\u9fff]', plan.read_text(encoding='utf-8')))
    chrome, soffice = find_chrome(required=False), find_soffice()
    try:
        resolved = resolve_fonts(fonts)
    except ImportError:
        resolved = {}
    signature = dict(fonts=fonts, cjk=cjk, chrome=chrome,
                     chrome_version=chrome_version(chrome) if chrome else '',
                     soffice=soffice, python=sys.executable, probe=probe,
                     manual_note=manual_note, safe_font=bool(safe_font))
    # 只认「实际用到的那几个字体文件」的 mtime，不看字体目录的 mtime：
    # macOS 与 WPS 每天都在改 /Library/Fonts、/System/Library/Fonts 的目录时间，
    # 目录级签名会让缓存天天误判失效，把每次构建都拖回 15 秒预检。
    signature['font_files'] = {
        name: [[str(path), Path(path).stat().st_mtime_ns]
               for path in paths if Path(path).exists()]
        for name, paths in resolved.items()
    }
    signature['soffice_mtime'] = Path(soffice).stat().st_mtime_ns if soffice else None
    signature['font_check_version'] = 3
    signature['fontconfig'] = {}
    config = Path(libreoffice_env().get('FONTCONFIG_FILE', '/nonexistent'))
    for file in [config, config.parent / 'template-fonts.conf']:
        if file.is_file():
            signature['fontconfig'][str(file)] = hashlib.sha256(file.read_bytes()).hexdigest()
    cache = root / 'build/preflight.json'
    if not force and cache.exists() and load(cache).get('input_sha256') == digest(signature):
        return load(cache)
    issues = []
    if not resolved:
        issues.append('任务字体核对需要 fontTools')
    issues.extend('字体未解析：' + f for f in fonts if not resolved.get(f))
    if not fonts:
        issues.append('尚未确定实际字体；选定模板或用 --font 指定后重新预检')
    if not chrome:
        issues.append('HTML 管线缺少 Chrome/Edge')
    renderer = {'status': 'pending', 'note': '代表页导出前运行 --probe 或完成实际人工渲染确认'}
    if probe and fonts and chrome:
        try:
            renderer = probe_fonts(fonts, root / 'build/preflight', chrome, soffice, cjk)
        except (subprocess.SubprocessError, OSError, ImportError, ValueError) as exc:
            renderer = {'status': 'failed', 'note': str(exc)}
    if manual_note.strip():
        renderer['manual_note'] = manual_note.strip()
        renderer['status'] = 'manual-verified'
    if renderer['status'] not in ('rendered', 'manual-verified'):
        issues.append('实际渲染待验证：' + renderer['status'])
    report = dict(schema_version=1, status='ready' if not issues else 'needs-action',
                  input_sha256=digest(signature), signature=signature, fonts=resolved,
                  renderer=renderer, issues=issues)
    save(cache, report)
    return report
