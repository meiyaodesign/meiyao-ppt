# -*- coding: utf-8 -*-
"""Layout lint for 1600x900 slide HTML — catches what eyeballing misses.

Checks (per page):
  error  out-of-canvas   a painted element (text / image / bg) leaves the stage
  error  collision       two text blocks overlap each other
  warn   overlay         text sits on top of a photo / screenshot
  warn   orphan          a wrapped paragraph ends with only 1-2 characters
  warn   tight           a text block gets within 6px of the stage edge

Usage:
    python3 lint_pages.py slides/*.html --out build/lint
    python3 lint_pages.py slides/06.html --shot          # annotated PNG
    python3 lint_pages.py slides/*.html --fail-on warn   # stricter CI

Exit code: 1 if any error (or any warn with --fail-on warn).
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from platform_compat import find_chrome, file_url, file_base_href

CHROME = find_chrome(required=False)


def _chrome_or_die():
    global CHROME
    if not CHROME:
        CHROME = find_chrome(required=True)
    return CHROME

PROBE = r"""<script>
(function(){
var done=false;
function px(v){var n=parseFloat(v);return isNaN(n)?0:n;}
function hidden(el){var cs=getComputedStyle(el);
  return cs.display==='none'||cs.visibility==='hidden'||px(cs.opacity)===0;}
function colorAlpha(cs){
  var m=(cs.color||'').match(/rgba?\(([^)]+)\)/);
  if(!m) return 1;
  var p=m[1].split(',').map(parseFloat);
  return p.length>3?p[3]:1;
}
function decorative(el,cs){
  return px(cs.opacity)<0.25 || colorAlpha(cs)<0.18 || !!(el.closest&&el.closest('.wm'));
}
function leaves(){
  var out=[];
  var all=document.querySelectorAll('.stage *');
  for(var i=0;i<all.length;i++){
    var el=all[i];
    var t=el.innerText;
    if(!t||!t.replace(/\s/g,'')) continue;
    if(hidden(el)) continue;
    if(decorative(el,getComputedStyle(el))) continue;
    var hasTextChild=false;
    for(var j=0;j<el.children.length;j++){
      var c=el.children[j];
      if(c.innerText&&c.innerText.replace(/\s/g,'')){hasTextChild=true;break;}
    }
    if(hasTextChild) continue;
    out.push(el);
  }
  return out;
}
function lineRects(el,fs){
  var rng=document.createRange(); rng.selectNodeContents(el);
  var rs=[], raw=rng.getClientRects();
  for(var i=0;i<raw.length;i++){ if(raw[i].width>0.5&&raw[i].height>0.5) rs.push(raw[i]); }
  rs.sort(function(a,b){return a.top-b.top||a.left-b.left;});
  var lines=[], cur=null;
  for(var i=0;i<rs.length;i++){
    var r=rs[i];
    if(cur && Math.abs(r.top-cur.top) < Math.max(6, fs*0.6)){
      cur.left=Math.min(cur.left,r.left); cur.right=Math.max(cur.right,r.right);
      cur.top=Math.min(cur.top,r.top); cur.bottom=Math.max(cur.bottom,r.bottom);
    } else {
      cur={left:r.left,right:r.right,top:r.top,bottom:r.bottom};
      lines.push(cur);
    }
  }
  return lines;
}
function run(){
  if(done) return; done=true;
  var stage=document.querySelector('.stage')||document.body;
  var sr=stage.getBoundingClientRect();
  var W=sr.width, H=sr.height;
  var issues=[];
  var box=leaves();
  var hasContent=box.length>0||!!document.querySelector('[data-native="table"]');
  var pageImages=document.images;
  for(var i=0;i<pageImages.length;i++){
    var ir=pageImages[i].getBoundingClientRect();
    if(ir.width*ir.height>=2500) hasContent=true;
  }
  if(!hasContent){
    issues.push({type:'empty-page',sev:'error',text:'页面没有可见内容',box:[0,0,0,0]});
  }
  var boxes=[];
  for(var i=0;i<box.length;i++){
    var el=box[i], r=el.getBoundingClientRect(), cs=getComputedStyle(el);
    var fs=px(cs.fontSize);
    var rec={el:el,x:r.left,y:r.top,w:r.width,h:r.height,t:el.innerText.replace(/\s+/g,' ').trim().slice(0,28)};
    boxes.push(rec);
    if(r.right>W+1||r.bottom>H+1||r.left<-1||r.top<-1){
      issues.push({type:'out-of-canvas',sev:'error',text:rec.t,
        box:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)]});
    } else if(r.right>W-6||r.bottom>H-6||r.left<6||r.top<6){
      issues.push({type:'tight',sev:'warn',text:rec.t,
        box:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)]});
    }
    var lines=lineRects(el,fs);
    if(lines.length>=2 && rec.t.length>6){
      var last=lines[lines.length-1];
      if((last.right-last.left) < Math.max(fs*2.4,36)){
        issues.push({type:'orphan',sev:'warn',text:rec.t,
          box:[Math.round(last.left),Math.round(last.top),Math.round(last.right-last.left),Math.round(last.bottom-last.top)],
          detail:'末行 '+((last.right-last.left)/fs).toFixed(1)+' 字'});
      }
    }
  }
  // collisions between text blocks
  for(var i=0;i<boxes.length;i++){
    for(var j=i+1;j<boxes.length;j++){
      var a=boxes[i], b=boxes[j];
      if(a.el.contains(b.el)||b.el.contains(a.el)) continue;
      var ox=Math.min(a.x+a.w,b.x+b.w)-Math.max(a.x,b.x);
      var oy=Math.min(a.y+a.h,b.y+b.h)-Math.max(a.y,b.y);
      if(ox>4&&oy>4&&ox*oy>500){
        issues.push({type:'collision',sev:'error',text:a.t+' ✕ '+b.t,
          box:[Math.round(Math.max(a.x,b.x)),Math.round(Math.max(a.y,b.y)),Math.round(ox),Math.round(oy)]});
      }
    }
  }
  // text sitting on top of an image / screenshot
  var media=[];
  var imgs=document.images;
  for(var i=0;i<imgs.length;i++){
    if(imgs[i].hasAttribute('data-bg')||imgs[i].closest('[data-bg]')) continue;
    media.push(imgs[i]);
  }
  var all=document.querySelectorAll('.stage *');
  for(var i=0;i<all.length;i++){
    var el=all[i];
    if(el.tagName==='IMG') continue;
    if(el.hasAttribute('data-bg')||el.closest('[data-bg]')) continue;
    if(el.closest('.grid')||el.closest('.glow')||el.closest('.wm')) continue;
    var bi=getComputedStyle(el).backgroundImage;
    if(bi&&bi!=='none'&&bi.indexOf('url(')>=0) media.push(el);
  }
  for(var i=0;i<boxes.length;i++){
    var b=boxes[i];
    for(var k=0;k<media.length;k++){
      var mr=media[k].getBoundingClientRect();
      var ox=Math.min(b.x+b.w,mr.right)-Math.max(b.x,mr.left);
      var oy=Math.min(b.y+b.h,mr.bottom)-Math.max(b.y,mr.top);
      if(ox>4&&oy>4&&(ox*oy)/(b.w*b.h)>0.35){
        issues.push({type:'overlay',sev:'warn',text:b.t,
          box:[Math.round(Math.max(b.x,mr.left)),Math.round(Math.max(b.y,mr.top)),Math.round(ox),Math.round(oy)]});
      }
    }
  }
  var s=document.createElement('script');
  s.type='application/json'; s.id='__lint';
  s.textContent=JSON.stringify({w:W,h:H,issues:issues});
  document.body.appendChild(s);
}
window.addEventListener('load',function(){
  if(document.fonts&&document.fonts.ready){document.fonts.ready.then(function(){setTimeout(run,60);});}
  setTimeout(run,900);
});
})();
</script>"""

MARK = r"""<script>
(function(){
var s=document.querySelector('#__lint');
if(!s) return;
var data=JSON.parse(s.textContent);
var i=0;
data.issues.forEach(function(it){
  i++;
  var d=document.createElement('div');
  d.style.cssText='position:fixed;left:'+it.box[0]+'px;top:'+it.box[1]+'px;width:'+it.box[2]+'px;height:'+it.box[3]+'px;'+
    'border:2px solid '+(it.sev==='error'?'#FF2D55':'#FF9F0A')+';box-sizing:border-box;z-index:9999;pointer-events:none';
  var tag=document.createElement('div');
  tag.textContent=i;
  tag.style.cssText='position:fixed;left:'+it.box[0]+'px;top:'+Math.max(0,it.box[1]-18)+'px;'+
    'background:'+(it.sev==='error'?'#FF2D55':'#FF9F0A')+';color:#fff;font:11px/16px Menlo,monospace;'+
    'padding:0 5px;border-radius:3px;z-index:10000;pointer-events:none';
  document.body.appendChild(d); document.body.appendChild(tag);
});
})();
</script>"""


def table_issues(html):
    """Table layout rules: narrow index column, no stretched sparse tables."""
    m = re.search(r'<script[^>]*id="__native"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return []
    try:
        objects = json.loads(m.group(1)).get('objects') or []
    except ValueError:
        return []
    out = []
    for obj in objects:
        if obj.get('kind') != 'table':
            continue
        rows = obj.get('rows') or []
        widths = obj.get('col_widths') or []
        rect = obj.get('rect') or [0, 0, 0, 0]
        total = sum(widths) or rect[2] or 0
        head = (rows[0] if rows else []) or []
        ncols = max([len(head)] + [len(row) for row in rows])
        first = str(head[0]).strip() if head else ''
        if ncols > 10:
            out.append({'type': 'table-too-many-columns', 'sev': 'error',
                        'text': first or '表格',
                        'detail': '%d 列超过演示页容量；按语义拆页/拆表，保留全部单元格' % ncols})
        elif ncols > 8 and total and total / ncols < 110:
            out.append({'type': 'table-columns-tight', 'sev': 'warn',
                        'text': first or '表格',
                        'detail': '%d 列平均仅 %.0fpx；先重组，不靠缩字硬塞' % (ncols, total / ncols)})
        if total and widths and re.match(r'^(序号|序|编号|No\.?|#)$', first, re.I):
            ratio = widths[0] / float(total)
            if ratio > 0.08:
                out.append({'type': 'table-index-width', 'sev': 'error',
                            'text': first, 'detail': '序号列占 %.0f%%（上限 8%%）' % (ratio * 100)})
            elif ratio > 0.06:
                out.append({'type': 'table-index-width', 'sev': 'warn',
                            'text': first, 'detail': '序号列占 %.0f%%（建议 ≤6%%）' % (ratio * 100)})
        body = len(rows) - (1 if obj.get('header') else 0)
        if body <= 3 and rect[3] > 540:
            out.append({'type': 'table-too-tall', 'sev': 'warn', 'text': first or '表格',
                        'detail': '仅 %d 行却占 %dpx 高；内容少时改排版，不要拉大表格' % (body, rect[3])})
    return out


def run_chrome(html, mode, out_png, w, h):
    last = None
    for attempt in range(2):
        try:
            if mode == 'dom':
                out = subprocess.run([_chrome_or_die(), '--headless=new', '--disable-gpu', '--hide-scrollbars',
                                      '--allow-file-access-from-files',
                                      '--window-size=%d,%d' % (w, h), '--virtual-time-budget=9000',
                                      '--dump-dom', file_url(html)],
                                     check=True, capture_output=True, text=True).stdout
                m = re.search(r'<script type="application/json" id="__lint">(.*?)</script>', out, re.S)
                if not m:
                    raise RuntimeError('lint probe produced nothing for ' + html)
                return json.loads(m.group(1))
            subprocess.run([_chrome_or_die(), '--headless=new', '--disable-gpu', '--hide-scrollbars',
                            '--allow-file-access-from-files', '--force-device-scale-factor=2',
                            '--window-size=%d,%d' % (w, h), '--screenshot=' + out_png,
                            file_url(html)],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return None
        except subprocess.CalledProcessError as e:
            last = e
            if attempt == 1:
                raise
    raise last


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pages', nargs='+')
    ap.add_argument('--out', default='build/lint', help='folder for temp html and --shot images')
    ap.add_argument('--size', default='1600x900')
    ap.add_argument('--shot', action='store_true', help='write annotated PNG per page')
    ap.add_argument('--json', default='', help='write the full report to this path')
    ap.add_argument('--fail-on', choices=['error', 'warn', 'none'], default='error')
    ap.add_argument('--jobs', type=int, default=4, help='parallel Chrome probes (default 4)')
    args = ap.parse_args()

    w, h = [int(v) for v in args.size.lower().split('x')]
    files = []
    for p in args.pages:
        files.extend(sorted(glob.glob(p)) or [p])
    if not files:
        sys.exit('no pages matched')

    os.makedirs(args.out, exist_ok=True)
    tmp = os.path.join(args.out, '_tmp')
    os.makedirs(tmp, exist_ok=True)

    def one(f):
        src = os.path.abspath(f)
        name = os.path.splitext(os.path.basename(src))[0]
        html = open(src).read()
        if '<base ' not in html:
            html = re.sub(r'(<head[^>]*>)', r'\1<base href="%s">' % file_base_href(os.path.dirname(src)), html, count=1)
        probe = os.path.abspath(os.path.join(tmp, name + '.lint.html'))
        open(probe, 'w').write(html.replace('</body>', PROBE + '</body>'))
        data = run_chrome(probe, 'dom', None, w, h)
        if args.shot:
            mark = os.path.abspath(os.path.join(tmp, name + '.mark.html'))
            open(mark, 'w').write(html.replace('</body>', PROBE + MARK + '</body>'))
            run_chrome(mark, 'shot', os.path.abspath(os.path.join(args.out, name + '.png')), w, h)
        return {'page': os.path.basename(f), 'name': name,
                'issues': data['issues'] + table_issues(open(src).read())}

    jobs = max(1, args.jobs)
    if jobs == 1:
        results = [one(f) for f in files]
    else:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            results = list(pool.map(one, files))

    report, errors, warns = [], 0, 0
    for r in results:
        issues = r['issues']
        report.append({'page': r['page'], 'issues': issues})
        e = sum(1 for i in issues if i['sev'] == 'error')
        wn = len(issues) - e
        errors += e
        warns += wn
        flag = 'OK  ' if not issues else ('FAIL' if e else 'WARN')
        print('%s %-8s error=%d warn=%d' % (flag, r['name'], e, wn))
        for i in issues:
            print('     %-14s %-5s %-30s %s' % (i['type'], i['sev'], i['text'], i.get('detail', '')))

    if args.json:
        json.dump(report, open(args.json, 'w'), ensure_ascii=False, indent=1)
        print('report -> %s' % args.json)

    print('\n%d pages · %d error · %d warn' % (len(files), errors, warns))
    if args.fail_on == 'warn' and (errors or warns):
        sys.exit(1)
    if args.fail_on == 'error' and errors:
        sys.exit(1)


if __name__ == '__main__':
    main()
