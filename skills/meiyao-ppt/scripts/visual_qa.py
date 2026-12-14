# -*- coding: utf-8 -*-
"""Visual QA beyond geometry: contrast, small text, grid, margins, evidence scale, empty layout.

Runs a DOM probe in Chrome, then reports issues that lint_pages.py does not
cover. It works on 1600x900 slide HTML.

Usage:
    python3 visual_qa.py "slides/*.html" --out build/visual --fail-on error
    python3 visual_qa.py slides/06.html --json build/visual.json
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
from incremental_cache import dirty_pages, page_name, write_snapshot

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
function rgba(s){
  var m=(s||'').match(/rgba?\(([^)]+)\)/);
  if(!m) return null;
  var p=m[1].split(',').map(parseFloat);
  return {r:p[0],g:p[1],b:p[2],a:(p.length>3?p[3]:1)};
}
function lum(c){
  function f(v){v/=255;return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4);}
  return .2126*f(c.r)+.7152*f(c.g)+.0722*f(c.b);
}
function contrast(a,b){
  var l1=lum(a),l2=lum(b);
  return (Math.max(l1,l2)+.05)/(Math.min(l1,l2)+.05);
}
function bgOf(el){
  var e=el, image=false;
  while(e&&e.nodeType===1){
    var cs=getComputedStyle(e);
    if(cs.backgroundImage&&cs.backgroundImage!=='none') image=true;
    var c=rgba(cs.backgroundColor);
    if(c&&c.a>=.85) return {c:c,image:image};
    e=e.parentElement;
  }
  return {c:{r:255,g:255,b:255,a:1},image:image};
}
function hidden(el){var cs=getComputedStyle(el);return cs.display==='none'||cs.visibility==='hidden'||px(cs.opacity)===0;}
function visibleRect(el){
  var r=el.getBoundingClientRect();
  if(!r.width||!r.height) return r;
  if(el.tagName!=='IMG'||!el.naturalWidth||!el.naturalHeight) return r;
  var fit=getComputedStyle(el).objectFit;
  if(fit==='fill'||fit==='cover') return r;
  var scale=fit==='none'?1:Math.min(r.width/el.naturalWidth,r.height/el.naturalHeight);
  var w=el.naturalWidth*scale,h=el.naturalHeight*scale;
  return {left:r.left+(r.width-w)/2,top:r.top+(r.height-h)/2,
    right:r.left+(r.width+w)/2,bottom:r.top+(r.height+h)/2,width:w,height:h};
}
function leaves(){
  var out=[], all=document.querySelectorAll('.stage *');
  for(var i=0;i<all.length;i++){
    var el=all[i], t=el.innerText;
    if(!t||!t.replace(/\s/g,'')||hidden(el)) continue;
    if(el.closest&&el.closest('.wm')) continue;
    var has=false;
    for(var j=0;j<el.children.length;j++){
      var c=el.children[j];
      if(c.innerText&&c.innerText.replace(/\s/g,'')){has=true;break;}
    }
    if(!has) out.push(el);
  }
  return out;
}
function run(){
  if(done) return; done=true;
  var stage=document.querySelector('.stage')||document.body;
  var sr=stage.getBoundingClientRect(), W=sr.width, H=sr.height;
  var issues=[], boxes=[];
  var maxFont=0,minFont=999,textCount=0;
  var bx0=1e9,by0=1e9,bx1=-1,by1=-1;
  var els=leaves();
  for(var i=0;i<els.length;i++){
    var el=els[i], cs=getComputedStyle(el), r=el.getBoundingClientRect();
    var fg=rgba(cs.color); if(!fg) continue;
    var bg=bgOf(el);
    var fs=px(cs.fontSize), weight=parseInt(cs.fontWeight)||400;
    var chrome=el.closest&&el.closest('.foot,.brand,.meta,.pg');
    if(!chrome){
      maxFont=Math.max(maxFont,fs); minFont=Math.min(minFont,fs); textCount++;
      bx0=Math.min(bx0,r.left); by0=Math.min(by0,r.top);
      bx1=Math.max(bx1,r.right); by1=Math.max(by1,r.bottom);
    }
    var large=fs>=24||(fs>=18.66&&weight>=600);
    var txt=el.innerText.replace(/\s+/g,' ').trim().slice(0,30);
    if(!bg.image){
      var ratio=contrast(fg,bg.c);
      var need=large?3.0:4.5;
      if(ratio+0.05<need){
        issues.push({type:'contrast',sev:ratio<3?'error':'warn',text:txt,
          detail:ratio.toFixed(2)+':1 fg rgb('+fg.r+','+fg.g+','+fg.b+') bg rgb('+bg.c.r+','+bg.c.g+','+bg.c.b+')',
          box:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)]});
      }
    }
    var label=el.closest&&el.closest('.foot,.meta,.kick,.tag,.sub,.pg,.brand,.enline,.chip,.unit,.chips');
    if(!label&&fs<14&&txt.length>10){
      issues.push({type:'small-text',sev:'warn',text:txt,detail:fs.toFixed(1)+'px',
        box:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)]});
    }
    var left=((r.left%4)+4)%4;
    if(r.width>120&&left>1.5&&left<2.5){
      issues.push({type:'grid',sev:'info',text:txt,detail:'left '+r.left.toFixed(1)+'px',
        box:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)]});
    }
    if(r.left<72 || r.right>W-72+1){
      issues.push({type:'margin',sev:'warn',text:txt,
        detail:'left '+r.left.toFixed(0)+' / right '+r.right.toFixed(0),
        box:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)]});
    }
    boxes.push({el:el,x:r.left,y:r.top,w:r.width,h:r.height,t:txt});
  }
  // hard check: text overflow inside clipped/fixed-height containers (excluding [data-bg])
  var containers=document.querySelectorAll('.stage div,.stage section,.stage article,.stage p,.stage li,.stage td');
  for(var ci=0;ci<containers.length;ci++){
    var cel=containers[ci];
    if(cel.hasAttribute('data-bg')||cel.closest('[data-bg]')||cel.closest('[data-native]')) continue;
    var ccs=getComputedStyle(cel);
    if(ccs.display==='none'||ccs.visibility==='hidden') continue;
    if(ccs.overflowY==='hidden'||ccs.overflowY==='clip'||ccs.overflow==='hidden'||ccs.overflow==='clip'){
      var ctxt=(cel.innerText||'').trim();
      if(ctxt && cel.clientHeight>=14 && cel.scrollHeight > cel.clientHeight + 4){
        var cr=cel.getBoundingClientRect();
        issues.push({type:'text-overflow',sev:'error',text:ctxt.slice(0,40),
          detail:'scrollH '+cel.scrollHeight+' > clientH '+cel.clientHeight,
          box:[Math.round(cr.left),Math.round(cr.top),Math.round(cr.width),Math.round(cr.height)]});
      }
    }
    if(ccs.overflowX==='hidden'||ccs.overflowX==='clip'||ccs.overflow==='hidden'||ccs.overflow==='clip'){
      var ctxt2=(cel.innerText||'').trim();
      if(ctxt2 && cel.clientWidth>=20 && cel.scrollWidth > cel.clientWidth + 6 && ccs.whiteSpace==='nowrap'){
        var cr2=cel.getBoundingClientRect();
        issues.push({type:'text-overflow',sev:'error',text:ctxt2.slice(0,40),
          detail:'scrollW '+cel.scrollWidth+' > clientW '+cel.clientWidth,
          box:[Math.round(cr2.left),Math.round(cr2.top),Math.round(cr2.width),Math.round(cr2.height)]});
      }
    }
  }
  // quiet zone: text over real images / screenshot backgrounds
  var media=[],evidence=[];
  var imgs=document.images;
  for(var i=0;i<imgs.length;i++){
    if(imgs[i].hasAttribute('data-bg')||imgs[i].closest('[data-bg]')) continue;
    media.push(imgs[i]);
    var vr=visibleRect(imgs[i]);
    if(vr.width*vr.height>=2500&&!imgs[i].closest('.wm')) evidence.push(vr);
    if(imgs[i].naturalWidth>20&&imgs[i].naturalHeight>20&&vr.width>20&&vr.height>20){
      var ics=getComputedStyle(imgs[i]);
      if((ics.objectFit||'fill')==='fill'){
        var natRatio=imgs[i].naturalWidth/imgs[i].naturalHeight;
        var renRatio=vr.width/vr.height;
        var dist=Math.abs(natRatio-renRatio)/Math.max(natRatio,renRatio);
        if(dist>0.18){
          issues.push({type:'image-distorted',sev:'error',text:imgs[i].getAttribute('alt')||'图片',
            detail:'ratio '+renRatio.toFixed(2)+' vs '+natRatio.toFixed(2),
            box:[Math.round(vr.left),Math.round(vr.top),Math.round(vr.width),Math.round(vr.height)]});
        }
      }
    }
  }
  var all=document.querySelectorAll('.stage *');
  for(var i=0;i<all.length;i++){
    if(all[i].hasAttribute('data-bg')||all[i].closest('[data-bg]')) continue;
    if(all[i].closest('.grid')||all[i].closest('.glow')||all[i].closest('.wm')) continue;
    var bi=getComputedStyle(all[i]).backgroundImage;
    if(bi&&bi!=='none'&&bi.indexOf('url(')>=0){
      media.push(all[i]);
      var br=all[i].getBoundingClientRect();
      if(br.width*br.height>=2500) evidence.push(br);
    }
  }
  var evidenceArea=0;
  for(var i=0;i<evidence.length;i++){
    var er=evidence[i];
    evidenceArea+=er.width*er.height;
    bx0=Math.min(bx0,er.left); by0=Math.min(by0,er.top);
    bx1=Math.max(bx1,er.right); by1=Math.max(by1,er.bottom);
  }
  for(var i=0;i<boxes.length;i++){
    var b=boxes[i];
    for(var k=0;k<media.length;k++){
      var mr=media[k].getBoundingClientRect();
      var ox=Math.min(b.x+b.w,mr.right)-Math.max(b.x,mr.left);
      var oy=Math.min(b.y+b.h,mr.bottom)-Math.max(b.y,mr.top);
      if(ox>4&&oy>4&&(ox*oy)/(b.w*b.h)>0.35){
        issues.push({type:'quiet-zone',sev:'warn',text:b.t,
          box:[Math.round(Math.max(b.x,mr.left)),Math.round(Math.max(b.y,mr.top)),
               Math.round(ox),Math.round(oy)]});
      }
    }
  }
  var s=document.createElement('script');
  s.type='application/json'; s.id='__visual';
  var hasNativeTable=!!document.querySelector('[data-native="table"]');
  var hasContent=textCount>0||evidence.length>0||hasNativeTable;
  if(!hasContent){
    issues.push({type:'empty-page',sev:'error',text:'页面没有可见内容',box:[0,0,0,0]});
  }
  var fill=hasContent&&bx1>=bx0&&by1>=by0?((bx1-bx0)*(by1-by0))/(W*H):0;
  if(textCount>3&&maxFont<28){
    issues.push({type:'hierarchy',sev:'warn',text:'页面缺少明显标题层级',detail:'max '+maxFont.toFixed(1)+'px',box:[0,0,0,0]});
  }
  if(textCount>3&&maxFont/Math.max(1,minFont)<1.5){
    issues.push({type:'hierarchy',sev:'info',text:'字号层级偏弱',detail:maxFont.toFixed(1)+'/'+minFont.toFixed(1),box:[0,0,0,0]});
  }
  if(fill>0.88){
    issues.push({type:'whitespace',sev:'warn',text:'内容过满，缺少安静区',detail:(fill*100).toFixed(1)+'%',box:[0,0,0,0]});
  }
  var evidenceRatio=evidenceArea/(W*H);
  if(evidence.length&&evidenceRatio<0.08){
    issues.push({type:'evidence-small',sev:'error',text:'图像证据显示面积过小',
      detail:(evidenceRatio*100).toFixed(1)+'% · '+evidence.length+' 张',box:[0,0,0,0]});
  }
  if((evidence.length||hasNativeTable)&&by1<H*0.66&&evidenceRatio<0.22){
    issues.push({type:'underfilled-layout',sev:'error',text:'页面下部大片空白，主次与比例失衡',
      detail:'内容底部 '+Math.round(by1)+'px / '+Math.round(H)+'px',box:[0,0,0,0]});
  }
  var iconSizes=[];
  var icons=document.querySelectorAll('.stage img,.stage svg');
  for(var i=0;i<icons.length;i++){
    var ir=icons[i].getBoundingClientRect();
    if(ir.width>2) iconSizes.push(Math.round(ir.width));
  }
  var semanticIcons=document.querySelectorAll('.stage img[src*="elements/icons"],.stage img[src*="assets/icons"],.stage img[src*="/icons/"],.stage [data-icon]');
  var uniq={}; iconSizes.forEach(function(v){uniq[v]=1;});
  if(Object.keys(uniq).length>3){
    issues.push({type:'icons',sev:'info',text:'图标尺寸种类偏多',detail:Object.keys(uniq).join(','),box:[0,0,0,0]});
  }
  s.textContent=JSON.stringify({w:W,h:H,issues:issues,metrics:{
    max_font:maxFont,min_font:minFont,text_count:textCount,
    content_left:Math.round(bx0),content_top:Math.round(by0),
    content_right:Math.round(bx1),content_bottom:Math.round(by1),
    fill_ratio:Math.round(fill*1000)/1000,
    evidence_count:evidence.length,evidence_area_ratio:Math.round(evidenceRatio*1000)/1000,
    icon_sizes:iconSizes,semantic_icon_count:semanticIcons.length}});
  document.body.appendChild(s);
}
window.addEventListener('load',function(){
  if(document.fonts&&document.fonts.ready){document.fonts.ready.then(function(){setTimeout(run,60);});}
  setTimeout(run,900);
});
})();
</script>"""


def run_chrome(html, w, h):
    out = subprocess.run([_chrome_or_die(), '--headless=new', '--disable-gpu', '--hide-scrollbars',
                          '--allow-file-access-from-files',
                          '--window-size=%d,%d' % (w, h), '--virtual-time-budget=9000',
                          '--dump-dom', file_url(html)],
                         check=True, capture_output=True, text=True).stdout
    m = re.search(r'<script type="application/json" id="__visual">(.*?)</script>', out, re.S)
    if not m:
        raise RuntimeError('visual probe produced nothing for ' + html)
    return json.loads(m.group(1))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('pages', nargs='+')
    ap.add_argument('--out', default='build/visual')
    ap.add_argument('--size', default='1600x900')
    ap.add_argument('--json', default='')
    ap.add_argument('--fail-on', choices=['error', 'hard', 'warn', 'none'], default='error')
    ap.add_argument('--taste', default='', help='optional taste.json path for soft forbid warnings')
    ap.add_argument('--jobs', type=int, default=4, help='parallel Chrome probes (default 4)')
    ap.add_argument('--deck', default='', help='managed deck root for incremental cache')
    ap.add_argument('--incremental', action='store_true', help='skip unchanged pages when --deck is set')
    args = ap.parse_args(argv)

    w, h = [int(v) for v in args.size.lower().split('x')]
    files = []
    for p in args.pages:
        files.extend(sorted(glob.glob(p)) or [p])
    if not files:
        sys.exit('no pages matched')
    os.makedirs(args.out, exist_ok=True)
    tmp = os.path.join(args.out, '_tmp')
    cache_dir = os.path.join(args.out, '_cache')
    os.makedirs(tmp, exist_ok=True)
    os.makedirs(cache_dir, exist_ok=True)
    cache_map = {page_name(f): os.path.join(cache_dir, page_name(f) + '.json') for f in files}
    dirty = set(dirty_pages(args.deck, 'visual-qa', files, cache_map)) if args.incremental and args.deck else set()

    def one(index, f):
        src = os.path.abspath(f)
        name = os.path.splitext(os.path.basename(src))[0]
        if args.incremental and args.deck and src not in dirty and os.path.isfile(cache_map[name]):
            return json.load(open(cache_map[name], encoding='utf-8'))
        html = open(src, encoding='utf-8').read()
        if '<base ' not in html:
            html = re.sub(r'(<head[^>]*>)', r'\1<base href="%s">'
                          % file_base_href(os.path.dirname(src)), html, count=1)
        probe = os.path.join(tmp, '%02d-%s.visual.html' % (index, name))
        open(probe, 'w', encoding='utf-8').write(html.replace('</body>', PROBE + '</body>'))
        data = run_chrome(probe, w, h)
        result = {'page': os.path.basename(f), 'name': name, 'issues': data['issues'],
                  'metrics': data.get('metrics') or {}}
        json.dump(result, open(cache_map[name], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        return result

    jobs = max(1, args.jobs)
    if jobs == 1:
        results = [one(index, f) for index, f in enumerate(files)]
    else:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            results = list(pool.map(lambda pair: one(*pair), enumerate(files)))
    if args.incremental and args.deck:
        write_snapshot(args.deck, 'visual-qa', files, cache_map)

    HARD_TYPES = {'empty-page', 'text-overflow', 'contrast', 'evidence-small', 'image-distorted'}
    taste_forbid = set()
    if args.taste and os.path.isfile(args.taste):
        try:
            taste_forbid = set(json.load(open(args.taste, encoding='utf-8')).get('forbid') or [])
        except Exception:
            pass

    report, errors, hard_errors, warns = [], 0, 0, 0
    for item in results:
        issues = list(item['issues'])
        if 'pure-white-card' in taste_forbid and (item.get('metrics') or {}).get('fill_ratio', 0) > 0:
            pass  # Checked via style tokens; kept soft-only
        report.append({'page': item['page'], 'issues': issues, 'metrics': item['metrics']})
        e = sum(1 for i in issues if i['sev'] == 'error')
        he = sum(1 for i in issues if i['sev'] == 'error' and i.get('type') in HARD_TYPES)
        wn = sum(1 for i in issues if i['sev'] == 'warn')
        infos = len(issues) - e - wn
        errors += e
        hard_errors += he
        warns += wn
        flag = 'FAIL' if (he if args.fail_on == 'hard' else e) else ('WARN' if wn else 'OK  ')
        print('%s %-8s error=%d hard=%d warn=%d info=%d' % (flag, item['name'], e, he, wn, infos))
        for i in issues:
            print('     %-12s %-5s %-28s %s' % (i['type'], i['sev'], i['text'],
                                                i.get('detail', '')))
    if args.json:
        json.dump(report, open(args.json, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('report -> %s' % args.json)
    print('\n%d pages · %d error (%d hard) · %d warn' % (len(files), errors, hard_errors, warns))
    if args.fail_on == 'warn' and (errors or warns):
        return 1
    if args.fail_on == 'hard' and hard_errors:
        return 1
    if args.fail_on == 'error' and errors:
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
