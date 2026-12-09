# -*- coding: utf-8 -*-
"""Render a .pptx with PowerPoint/Keynote when available (best fidelity).

macOS: Keynote via AppleScript, or Microsoft PowerPoint via AppleScript.
Windows: PowerPoint COM (pywin32).
Fallback: print the manual export instruction and exit 2.

Usage:
    python3 powerpoint_render.py deck.pptx --out build/pptx-render
"""
import argparse
import subprocess
import sys
from pathlib import Path

KEYNOTE = Path('/Applications/Keynote.app')
POWERPOINT = Path('/Applications/Microsoft PowerPoint.app')


def applescript(script):
    r = subprocess.run(['osascript', '-e', script], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[-1200:])


def keynote_pdf(deck, pdf):
    script = '''
tell application "Keynote"
  set d to open POSIX file "%s"
  export d to file "%s" as PDF
  close d saving no
end tell
''' % (deck, pdf)
    applescript(script)


def powerpoint_pdf_mac(deck, pdf):
    script = '''
tell application "Microsoft PowerPoint"
  open POSIX file "%s"
  save active presentation in "%s" as save as PDF
  close active presentation saving no
end tell
''' % (deck, pdf)
    applescript(script)


def powerpoint_pdf_win(deck, pdf):
    try:
        import win32com.client
    except ImportError:
        raise RuntimeError('pywin32 未安装')
    app = win32com.client.Dispatch('PowerPoint.Application')
    pres = app.Presentations.Open(str(deck), WithWindow=False)
    pres.SaveAs(str(pdf), 32)  # ppSaveAsPDF
    pres.Close()


def main(argv=None):
    ap = argparse.ArgumentParser(description='PowerPoint/Keynote -> PDF -> page images')
    ap.add_argument('pptx')
    ap.add_argument('--out', default='build/pptx-render')
    args = ap.parse_args(argv)

    deck = Path(args.pptx).resolve()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    pdf = out / (deck.stem + '.pdf')

    if sys.platform == 'darwin':
        if KEYNOTE.exists():
            keynote_pdf(deck, pdf)
        elif POWERPOINT.exists():
            powerpoint_pdf_mac(deck, pdf)
        else:
            print('没有 Keynote / Microsoft PowerPoint，无法做原生渲染。')
            print('请在 PowerPoint/Keynote 里导出 PDF，再运行：')
            print('  python3 pdf_ingest.py <exported.pdf> --out %s' % out)
            return 2
    elif sys.platform.startswith('win'):
        try:
            powerpoint_pdf_win(deck, pdf)
        except Exception as e:  # noqa: BLE001
            print('PowerPoint COM 导出失败：%s' % e)
            print('请装 pywin32（pip install pywin32），或直接用 LibreOffice：')
            print('  python3 real_render.py "%s" --out %s' % (deck, out))
            return 2
    else:
        print('当前平台没有 PowerPoint 渲染路径；请导出 PDF 后用 pdf_ingest.py。')
        return 2

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from pdf_ingest import ingest
    rep, backend = ingest(pdf, out, want_pages=True)
    (out / 'powerpoint-render.md').write_text(
        '# 原生渲染\n\n来源：`%s`\n\nPDF：`%s`\n\n页面图：`pages/`\n'
        % (deck, pdf.name), encoding='utf-8')
    print('saved %s (%d pages, backend %s)' % (out / 'pages', rep.get('pages', 0), backend))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
