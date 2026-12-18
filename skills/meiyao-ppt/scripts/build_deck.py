# -*- coding: utf-8 -*-
"""Turn 1600x900 HTML slides into an ALL-EDITABLE pptx.

Strict mode (default): the plate only carries the page background layer; every
content card / block / rule becomes a native shape, tables and charts stay
native, and text is rebuilt as real PowerPoint text boxes. Elements that cannot
be native are reported and must be chosen by the user (standalone PNG or
degrade).

Usage:
    python3 build_deck.py --src slides/ --out deck.pptx [--size 1600x900]
                          [--editable-report build/editable.md]
                          [--fallback-policy build/fallback.json]

HTML requirements
    * one file per slide, sortable names (01.html, 02.html, ...)
    * a single <div class="stage"> holding the whole page
    * background decoration marked data-bg (grid/glow/bg/noise/texture also work)
    * optional <meta name="notes" content="speaker notes">
"""
import argparse
import base64
import glob
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import (XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION,
                             XL_MARKER_STYLE)
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt
from pptx.oxml.ns import qn
from lxml import etree

import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from platform_compat import find_chrome, file_url

CHROME = find_chrome(required=False)


def _chrome_or_die():
    global CHROME
    if not CHROME:
        CHROME = find_chrome(required=True)
    return CHROME

# bump when the plate/probe output changes so old plates are not reused
CACHE_VERSION = '2026-11-24.1'

# hide every glyph, keep every shape/picture/shadow
TEXTLESS = """<style>
*{color:transparent!important;-webkit-text-fill-color:transparent!important;text-shadow:none!important}
.grad{background:none!important}
</style>"""

# pages may declare native objects (tables / charts); their preview markup is
# hidden so the plate does not double-draw under the real pptx shape
HIDE_NATIVE = '<style>[data-native]{display:none!important}</style>'
HIDE_SHAPES = '<style>[data-native-shape]{visibility:hidden!important}</style>'
NATIVE_RE = re.compile(r'<script[^>]*id="__native"[^>]*>(.*?)</script>', re.S)

# strict mode: the plate may only carry the page background and explicitly
# marked background decoration. Every content module (card / block / rule)
# stays out of the image so it can be moved and restyled inside PowerPoint.
BG_SELECTOR = ('[data-bg],.grid,.glow,.bg,.noise,.texture')
UNSUPPORTED_TYPES = {'gradient-text', 'bg-image', 'gradient-unsupported',
                     'effect-dropped', 'rounded-image', 'inline-svg'}
_BG_SELS = [s.strip() for s in BG_SELECTOR.split(',') if s.strip()]
_BG_SCOPE = ','.join('.stage %s' % s for s in _BG_SELS)
_BG_SCOPE_ALL = ','.join('.stage %s *' % s for s in _BG_SELS)
STRICT_PLATE = """<style>
html,body{background:transparent!important}
.stage *{visibility:hidden!important}
%s,%s{visibility:visible!important}
</style>""" % (_BG_SCOPE, _BG_SCOPE_ALL)


def native_of(src):
    m = NATIVE_RE.search(src)
    if not m:
        return []
    try:
        return json.loads(m.group(1)).get('objects', [])
    except ValueError:
        return []

# walk the DOM, emit one record per text block
SPEC_JS = r"""<script>
(function(){
var done=false;
function px(v){var n=parseFloat(v);return isNaN(n)?0:n;}
function colorOf(s){
  var m=s.match(/rgba?\(([^)]+)\)/);
  if(!m) return {rgb:[11,42,91],a:1};
  var p=m[1].split(',').map(function(x){return parseFloat(x);});
  return {rgb:[p[0],p[1],p[2]],a:(p.length>3?p[3]:1)};
}
function runsOf(el){
  var out=[];
  function walk(n){
    if(n.nodeType===3){
      var t=n.textContent;
      if(!t||!t.replace(/\s/g,'')) return;
      var p=n.parentElement,cs=getComputedStyle(p);
      var c=colorOf(cs.color);
      var g=p.closest?p.closest('.grad'):null;
      // gradient text: the fill is painted by background-clip, so the glyphs
      // themselves are transparent or ink; both must come back as flat accent
      if(g){c={rgb:[46,123,255],a:1};}
      out.push({t:t,c:c,b:(parseInt(cs.fontWeight)>=600),
        f:cs.fontFamily.split(',')[0].replace(/["']/g,''),s:px(cs.fontSize)});
    } else if(n.nodeType===1){
      if(n.tagName==='BR'){out.push({br:1});return;}
      var cs=getComputedStyle(n);
      if(cs.display==='none'||cs.visibility==='hidden') return;
      for(var i=0;i<n.childNodes.length;i++) walk(n.childNodes[i]);
    }
  }
  for(var i=0;i<el.childNodes.length;i++) walk(el.childNodes[i]);
  return out;
}
function textBox(n,out){
  var t=n.textContent;
  if(!t||!t.replace(/\s/g,'')) return;
  var p=n.parentElement, cs=getComputedStyle(p);
  if(cs.display==='none'||cs.visibility==='hidden') return;
  if(p.closest && p.closest('[data-native],[data-no-text]')) return;
  if(inRaster(p)) return;
  if((cs.writingMode||'').indexOf('vertical')>=0) return;
  var rng=document.createRange(); rng.selectNodeContents(n);
  var rs=rng.getClientRects(); if(!rs.length) return;
  var x0=1e9,x1=-1e9,y0=1e9,y1=-1e9,nl=0;
  for(var k=0;k<rs.length;k++){var rc=rs[k]; if(rc.width<0.5) continue; nl++;
    if(rc.left<x0) x0=rc.left; if(rc.right>x1) x1=rc.right;
    if(rc.top<y0) y0=rc.top; if(rc.bottom>y1) y1=rc.bottom;}
  if(x1<=x0) return;
  var c=colorOf(cs.color);
  var g=p.closest?p.closest('.grad'):null; if(g){c={rgb:[46,123,255],a:1};}
  var fam=cs.fontFamily.split(',')[0].replace(/["']/g,'');
  out.push({x:x0,y:y0,w:x1-x0,h:y1-y0,al:cs.textAlign,
    lh:px(cs.lineHeight)||px(cs.fontSize)*1.2,sp:px(cs.letterSpacing),
    f:fam,s:px(cs.fontSize),wr:nl>1,
    runs:[{t:t,c:c,b:(parseInt(cs.fontWeight)>=600),f:fam,s:px(cs.fontSize)}]});
}
function collect(el,out){
  if(!el.innerText||!el.innerText.replace(/\s/g,'')) return;
  if(el.closest && el.closest('[data-native],[data-no-text]')) return;
  if(inRaster(el)) return;
  var cs0=getComputedStyle(el);
  if((cs0.writingMode||'').indexOf('vertical')>=0) return;
  var kids=[].slice.call(el.children);
  var hasBlock=kids.some(function(k){
    var d=getComputedStyle(k).display;
    return (d==='block'||d==='flex'||d==='grid'||d==='list-item')&&
      k.innerText&&k.innerText.replace(/\s/g,'');
  });
  var isFlex=cs0.display.indexOf('flex')>=0||cs0.display==='grid';
  var kidText=kids.some(function(k){return k.innerText&&k.innerText.replace(/\s/g,'');});
  if((hasBlock||isFlex)&&kidText){
    kids.forEach(function(k){collect(k,out);});
    // bare text sitting next to element children (icon + label rows) would
    // otherwise be dropped, because only element kids get recursed into
    for(var j=0;j<el.childNodes.length;j++){
      if(el.childNodes[j].nodeType===3) textBox(el.childNodes[j],out);
    }
    return;
  }
  var r=el.getBoundingClientRect();
  if(r.width<1||r.height<1) return;
  var runs=runsOf(el);
  if(!runs.length) return;
  var x=r.left,w=r.width;
  try{
    var rng=document.createRange(); rng.selectNodeContents(el);
    var rs=rng.getClientRects(), tx0=1e9, tx1=-1e9;
    for(var k=0;k<rs.length;k++){
      var rc=rs[k];
      if(rc.width<0.5) continue;
      if(rc.left<tx0) tx0=rc.left;
      if(rc.right>tx1) tx1=rc.right;
    }
    if(tx1>tx0){x=tx0;w=tx1-tx0;}
  }catch(e){}
  var jEl=el.closest?el.closest('[data-jump]'):null;
  out.push({x:x,y:r.top,w:w,h:r.height,
    al:(isFlex&&cs0.justifyContent==='center')?'center':cs0.textAlign,
    lh:px(cs0.lineHeight)||px(cs0.fontSize)*1.2,
    sp:px(cs0.letterSpacing),
    f:cs0.fontFamily.split(',')[0].replace(/["']/g,''),
    s:px(cs0.fontSize),
    wr:el.innerText.indexOf('\n')>=0,
    jump:jEl?jEl.getAttribute('data-jump')||'' : '',
    runs:runs});
}
function selOf(el){
  var s=el.tagName.toLowerCase();
  if(el.id) s+='#'+el.id;
  var c=(el.className&&el.className.toString?el.className.toString():'').trim().split(/\s+/).filter(Boolean).slice(0,3);
  return s+(c.length?'.'+c.join('.'):'');
}
function domIndex(el){
  var all=document.querySelectorAll('.stage *');
  for(var i=0;i<all.length;i++){ if(all[i]===el) return i; }
  return 0;
}
function hasImg(el){ return !!(el.querySelector&&el.querySelector('img')); }
function isBg(el){ return !!(el.closest&&el.closest('[data-bg],.grid,.glow,.bg,.noise,.texture')); }
function inRaster(el){
  if(!el||!el.closest) return false;
  var ids=(typeof RASTER_IDS!=='undefined')?RASTER_IDS:[];
  if(!ids.length) return false;
  var n=el.closest('[data-meiyao-rid]');
  if(!n) return false;
  return ids.indexOf(parseInt(n.getAttribute('data-meiyao-rid'),10))>=0;
}
function pushIssue(list,type,sev,el,detail){
  var r=el?el.getBoundingClientRect():{left:0,top:0,width:0,height:0};
  list.push({type:type,sev:sev,sel:selOf(el||document.body),
    rid:el?domIndex(el):-1,box:[r.left,r.top,r.width,r.height],
    text:((el&&el.innerText)||'').replace(/\s+/g,' ').trim().slice(0,24),
    detail:detail||''});
}
function auditVisuals(stage,issues,warnings){
  var out=[], all=stage.querySelectorAll('*');
  for(var i=0;i<all.length;i++){
    var el=all[i], tag=el.tagName.toLowerCase();
    if(tag==='img'||tag==='svg') continue;
    if(el.closest&&el.closest('[data-native]')) continue;
    if(isBg(el)) continue;
    if(inRaster(el)) continue;
    var cs=getComputedStyle(el);
    if(cs.display==='none'||cs.visibility==='hidden'||px(cs.opacity)<=0.02) continue;
    var r=el.getBoundingClientRect();
    if(r.width<1||r.height<1) continue;
    var fill=colorOf(cs.backgroundColor), bw=px(cs.borderTopWidth)||0,
        lc=colorOf(cs.borderTopColor), bi=cs.backgroundImage||'none';
    var clip=(cs.webkitBackgroundClip||cs.backgroundClip||'');
    if(clip.indexOf('text')>=0){
      if(bi!=='none') pushIssue(issues,'gradient-text','warn',el,'渐变文字只能输出为纯色');
      continue;
    }
    var hasFill=fill.a>0.01, hasLine=bw>0.5&&lc.a>0.01;
    if(!hasFill&&!hasLine&&bi==='none') continue;
    if(bi!=='none'){
      if(bi.indexOf('url(')>=0){
        pushIssue(issues,'bg-image','error',el,'背景图无法原生还原');
        out.push({x:r.left,y:r.top,w:r.width,h:r.height,kind:'rect',
          fill:fill,line:lc,bw:bw,radius:px(cs.borderTopLeftRadius),
          opacity:px(cs.opacity),grad:null,degraded:'bg-image',
          z:domIndex(el),sel:selOf(el),rid:domIndex(el)});
        continue;
      }
      var linear=bi.indexOf('linear-gradient')>=0;
      var radial=bi.indexOf('radial-gradient')>=0;
      var multi=((bi.match(/gradient\(/g)||[]).length>1)||bi.indexOf('conic-gradient')>=0;
      if((!linear&&!radial)||multi){
        pushIssue(issues,'gradient-unsupported','error',el,'复杂渐变无法原生还原');
        var fm=bi.match(/rgba?\([^)]+\)/g);
        var fallback=fm?colorOf(fm[0]):fill;
        out.push({x:r.left,y:r.top,w:r.width,h:r.height,kind:'rect',
          fill:fallback,line:lc,bw:bw,radius:px(cs.borderTopLeftRadius),
          opacity:px(cs.opacity),grad:null,degraded:'gradient',
          z:domIndex(el),sel:selOf(el),rid:domIndex(el)});
        continue;
      }
    }
    var mask=(cs.maskImage&&cs.maskImage!=='none')||
             (cs.webkitMaskImage&&cs.webkitMaskImage!=='none');
    if(mask||(cs.clipPath&&cs.clipPath!=='none')||(cs.filter&&cs.filter!=='none')||
       (cs.backdropFilter&&cs.backdropFilter!=='none')||
       (cs.mixBlendMode&&cs.mixBlendMode!=='normal')){
      pushIssue(issues,'effect-dropped','warn',el,'遮罩/滤镜/混合模式无法原生还原');
    }
    function radiusPx(val, rw, rh){
      var s=String(val||'').trim().split(/\s+/)[0]||'';
      if(s.slice(-1)==='%') return (parseFloat(s)||0)/100.0*Math.min(rw,rh);
      return parseFloat(s)||0;
    }
    var radius=radiusPx(cs.borderTopLeftRadius, r.width, r.height), kind='rect';
    if(r.height<=3.5||r.width<=3.5) kind='line';
    else if(radius>=Math.min(r.width,r.height)/2-0.5&&Math.min(r.width,r.height)>8&&Math.max(r.width,r.height)/Math.max(1,Math.min(r.width,r.height))<=1.08) kind='oval';
    var sjEl=el.closest?el.closest('[data-jump]'):null;
    out.push({x:r.left,y:r.top,w:r.width,h:r.height,kind:kind,
      fill:fill,line:lc,bw:bw,radius:radius,opacity:px(cs.opacity),
      arrow:el.getAttribute('data-arrow')||'',
      dash:el.getAttribute('data-dash')||cs.borderTopStyle||'',
      shadow:(cs.boxShadow&&cs.boxShadow!=='none')?cs.boxShadow:'',
      jump:sjEl?sjEl.getAttribute('data-jump')||'' : '',
      grad:(bi!=='none'&&bi.indexOf('url(')<0)?bi:null,
      z:domIndex(el),sel:selOf(el),rid:domIndex(el)});
  }
  return out;
}
function collectImgs(stage,issues,warnings){
  var out=[], imgs=stage.querySelectorAll('img');
  for(var i=0;i<imgs.length;i++){
    var el=imgs[i];
    if(el.closest&&el.closest('[data-native]')) continue;
    if(isBg(el)) continue;
    if(inRaster(el)) continue;
    var cs=getComputedStyle(el);
    if(cs.display==='none'||cs.visibility==='hidden'||px(cs.opacity)<=0.02) continue;
    var r=el.getBoundingClientRect();
    if(r.width<1||r.height<1) continue;
    out.push({src:el.currentSrc||el.src||'',x:r.left,y:r.top,w:r.width,h:r.height,
      of:cs.objectFit||'fill',op:px(cs.opacity),radius:px(cs.borderTopLeftRadius),
      alt:el.getAttribute('alt')||'',z:domIndex(el),rid:domIndex(el)});
    if(px(cs.borderTopLeftRadius)>0) pushIssue(issues,'rounded-image','warn',el,
      '圆角图片只能按矩形输出');
  }
  var svgs=stage.querySelectorAll('svg');
  for(var j=0;j<svgs.length;j++){
    var sv=svgs[j];
    if(sv.closest&&sv.closest('[data-native]')) continue;
    if(inRaster(sv)) continue;
    if(isBg(sv)) continue;
    if(getComputedStyle(sv).display==='none') continue;
    var sr=sv.getBoundingClientRect();
    if(sr.width<4||sr.height<4) continue;
    if(sv.hasAttribute('data-icon')) continue;
    pushIssue(issues,'inline-svg','error',sv,'内联 SVG 无法原生还原');
  }
  return out;
}
function bgOf(){
  var nodes=[document.querySelector('.stage'),document.body,document.documentElement];
  var deco=document.querySelectorAll('.stage [data-bg],.stage .grid,.stage .glow,.stage .bg,.stage .noise,.stage .texture').length;
  for(var i=0;i<nodes.length;i++){
    if(!nodes[i]) continue;
    var cs=getComputedStyle(nodes[i]);
    if(cs.backgroundImage&&cs.backgroundImage!=='none')
      return {color:cs.backgroundColor,image:cs.backgroundImage,elements:deco};
    var c=colorOf(cs.backgroundColor);
    if(c.a>0.01) return {color:cs.backgroundColor,image:'none',elements:deco};
  }
  return {color:'rgb(255,255,255)',image:'none',elements:deco};
}
function textOf(rootEl){
  var out='';
  var tw=document.createTreeWalker(rootEl,NodeFilter.SHOW_TEXT,null,false), n;
  while((n=tw.nextNode())){
    if(n.parentElement&&(inRaster(n.parentElement)||(n.parentElement.closest&&n.parentElement.closest('[data-native="chart"]')))) continue;
    out+=n.nodeValue+' ';
  }
  return out;
}
function run(){
  if(done) return; done=true;
  var out=[];
  var rootEl=document.querySelector('.stage')||document.body;
  var allEls=document.querySelectorAll('.stage *');
  for(var ai=0;ai<allEls.length;ai++) allEls[ai].setAttribute('data-meiyao-rid',String(ai));
  collect(rootEl,out);
  var shapes=[];
  var nodes=document.querySelectorAll('[data-native-shape]');
  for(var i=0;i<nodes.length;i++){
    var el=nodes[i], cs=getComputedStyle(el), r=el.getBoundingClientRect();
    if(cs.display==='none'||cs.visibility==='hidden'||px(cs.opacity)===0) continue;
    if(r.width<1||r.height<1) continue;
    if(cs.backgroundImage&&cs.backgroundImage!=='none') continue;
    shapes.push({x:r.left,y:r.top,w:r.width,h:r.height,
      kind:el.getAttribute('data-native-shape')||'rect',
      arrow:el.getAttribute('data-arrow')||'',
      dash:el.getAttribute('data-dash')||cs.borderTopStyle||'',
      fill:colorOf(cs.backgroundColor), line:colorOf(cs.borderTopColor),
      bw:px(cs.borderTopWidth), radius:px(cs.borderTopLeftRadius),
      opacity:px(cs.opacity)});
  }
  var issues=[], warnings=[];
  var autoShapes=auditVisuals(rootEl,issues,warnings);
  var imgs=collectImgs(rootEl,issues,warnings);
  var s=document.createElement('script');
  s.type='application/json'; s.id='__spec';
  // native table preview is hidden from the plate, so innerText misses it.
  // add its textContent back for source-vs-pptx loss checking.
  // native chart previews are replaced by real Excel charts, so exclude their
  // preview DOM text from page_text to prevent false verify_text failures.
  var tableText='';
  var tns=document.querySelectorAll('[data-native="table"]');
  for(var ti=0;ti<tns.length;ti++) tableText+=' '+tns[ti].textContent;
  var cns=document.querySelectorAll('[data-native="chart"]');
  var savedDisp=[];
  for(var ci=0;ci<cns.length;ci++){savedDisp.push(cns[ci].style.display); cns[ci].style.display='none';}
  var rootText=textOf(rootEl);
  for(var ci=0;ci<cns.length;ci++){cns[ci].style.display=savedDisp[ci];}
  var animEls=document.querySelectorAll('.stage [data-anim]');
  var animZones=[];
  for(var ai=0;ai<animEls.length;ai++){
    var ar=animEls[ai].getBoundingClientRect();
    if(ar.width>2&&ar.height>2){
      animZones.push({step:String(animEls[ai].getAttribute('data-anim')||'').trim(),
        rect:[Math.round(ar.left),Math.round(ar.top),Math.round(ar.width),Math.round(ar.height)]});
    }
  }
  s.textContent=JSON.stringify({texts:out,shapes:shapes,auto_shapes:autoShapes,
    imgs:imgs,bg:bgOf(),issues:issues,warnings:warnings,anim_zones:animZones,
    page_text:rootText+' '+tableText});
  document.body.appendChild(s);
}
window.addEventListener('load',function(){
  if(document.fonts&&document.fonts.ready){document.fonts.ready.then(function(){setTimeout(run,60);});}
  setTimeout(run,900);
});
})();
</script>"""

# CSS/local family prefixes -> (pptx typeface, force bold)
FONT_MAP = [
    ('APHT Black', '阿里巴巴普惠体 3.0', True),
    ('APHT Heavy', '阿里巴巴普惠体 3.0', True),
    ('APHT', '阿里巴巴普惠体 3.0', False),
    ('Mont', 'Montserrat', True),
    ('DDIN Mid', 'D-DIN-PRO', False),
    ('DDIN', 'D-DIN-PRO', True),
    ('Bebas', 'Bebas Neue', False),
]


FONT_OVERRIDE = {}
SAFE_FONT = ''
MEDIA_OPTIMIZE = False
MEDIA_STATS = {'count': 0, 'before': 0, 'after': 0}


def map_font(fam):
    if SAFE_FONT:
        for prefix, face, bold in FONT_MAP:
            if fam.startswith(prefix):
                return SAFE_FONT, bold
        return SAFE_FONT, False
    for prefix, face, bold in FONT_MAP:
        if fam.startswith(prefix):
            return FONT_OVERRIDE.get(face, face), bold
    return FONT_OVERRIDE.get(fam, fam), False


def set_run_font(run, fam, size_px, bold, color, alpha, sp_px, px_per_in):
    latin, force_bold = map_font(fam)
    run.font.size = Pt(size_px * 72.0 / px_per_in)
    run.font.bold = bool(bold or force_bold)
    run.font.color.rgb = RGBColor(*color)
    rPr = run._r.get_or_add_rPr()
    rPr.set('lang', 'zh-CN')
    rPr.set('altLang', 'en-US')
    for tag in ('a:latin', 'a:ea', 'a:cs'):
        el = rPr.find(qn(tag))
        if el is None:
            el = etree.SubElement(rPr, qn(tag))
        el.set('typeface', latin)
    if sp_px:
        # tracking is stored in 1/100 pt; canvas px -> pt uses the canvas dpi
        rPr.set('spc', str(int(round(sp_px * 72.0 / px_per_in * 100))))
    if alpha < 0.999:
        srgb = rPr.find(qn('a:solidFill')).find(qn('a:srgbClr'))
        a = etree.SubElement(srgb, qn('a:alpha'))
        a.set('val', str(int(alpha * 100000)))


def _set_fill_alpha(shape, alpha):
    if alpha >= 0.999:
        return
    solid = shape._element.spPr.find(qn('a:solidFill'))
    if solid is None:
        return
    srgb = solid.find(qn('a:srgbClr'))
    if srgb is None:
        return
    a = etree.SubElement(srgb, qn('a:alpha'))
    a.set('val', str(int(max(0.0, min(1.0, alpha)) * 100000)))


def _apply_line_dash(line_obj, dash_val):
    d = (dash_val or '').strip().lower()
    if d in ('dashed', 'dash'):
        line_obj.dash_style = MSO_LINE_DASH_STYLE.DASH
    elif d in ('dotted', 'dot'):
        line_obj.dash_style = MSO_LINE_DASH_STYLE.ROUND_DOT
    elif d in ('dash-dot', 'dashdot'):
        line_obj.dash_style = MSO_LINE_DASH_STYLE.DASH_DOT


def _apply_outer_shadow(shape, shadow_css, px_per_in):
    """Translate CSS box-shadow into native OOXML <a:effectLst><a:outerShdw>."""
    if not shadow_css or not isinstance(shadow_css, str):
        return
    layers = re.split(r',(?![^()]*\))', shadow_css)
    chosen = None
    for layer in layers:
        l = layer.strip()
        if not l or 'inset' in l.lower():
            continue
        chosen = l
        break
    if not chosen:
        return
    r, g, b, a = 0, 0, 0, 0.14
    cm = re.search(r'rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)', chosen)
    if cm:
        r = max(0, min(255, int(round(float(cm.group(1))))))
        g = max(0, min(255, int(round(float(cm.group(2))))))
        b = max(0, min(255, int(round(float(cm.group(3))))))
        a = float(cm.group(4)) if cm.group(4) is not None else 1.0
        rest = (chosen[:cm.start()] + ' ' + chosen[cm.end():]).strip()
    else:
        rest = chosen
    if a <= 0.005:
        return
    nums = [float(x) for x in re.findall(r'-?[\d.]+(?=px)', rest)]
    if len(nums) < 2:
        return
    ox, oy = nums[0], nums[1]
    blur = max(0.0, nums[2]) if len(nums) >= 3 else 0.0
    if blur <= 0.1 and abs(ox) <= 0.1 and abs(oy) <= 0.1:
        return
    emu_per_px = 914400.0 / max(1.0, float(px_per_in))
    blur_emu = int(round(blur * emu_per_px))
    dist_emu = int(round(math.hypot(ox, oy) * emu_per_px))
    angle_deg = (math.degrees(math.atan2(oy, ox)) + 360.0) % 360.0
    dir_val = int(round(angle_deg * 60000.0))
    alpha_val = max(1000, min(100000, int(round(a * 100000.0))))

    spPr = shape._element.spPr
    old_eff = spPr.find(qn('a:effectLst'))
    if old_eff is not None:
        spPr.remove(old_eff)
    eff_lst = etree.SubElement(spPr, qn('a:effectLst'))
    shdw = etree.SubElement(eff_lst, qn('a:outerShdw'))
    shdw.set('blurRad', str(blur_emu))
    shdw.set('dist', str(dist_emu))
    shdw.set('dir', str(dir_val))
    shdw.set('algn', 'ctr')
    shdw.set('rotWithShape', '0')
    srgb = etree.SubElement(shdw, qn('a:srgbClr'))
    srgb.set('val', f'{r:02X}{g:02X}{b:02X}')
    alp = etree.SubElement(srgb, qn('a:alpha'))
    alp.set('val', str(alpha_val))


def add_native_shape(slide, item, px_per_in):
    """Turn a painted HTML block / rule into a native PowerPoint shape."""
    s = 1.0 / px_per_in
    x, y, w, h = item.get('x', 0), item.get('y', 0), item.get('w', 0), item.get('h', 0)
    if w < 1 or h < 1:
        return
    line_c = item.get('line') or {'rgb': [11, 42, 91], 'a': 1}
    bw = item.get('bw') or 0
    kind = item.get('kind') or 'rect'
    if kind == 'line' or h <= 3:
        if w <= 3:
            conn = slide.shapes.add_connector(
                MSO_CONNECTOR.STRAIGHT, Inches((x + w / 2.0) * s), Inches(y * s),
                Inches((x + w / 2.0) * s), Inches((y + h) * s))
        else:
            conn = slide.shapes.add_connector(
                MSO_CONNECTOR.STRAIGHT, Inches(x * s), Inches((y + h / 2.0) * s),
                Inches((x + w) * s), Inches((y + h / 2.0) * s))
        fill_c = item.get('fill') or {}
        opacity = item.get('opacity', 1) or 1
        grad_info = parse_gradient(item.get('grad'))
        if bw > 0 and line_c.get('a', 0) > 0.01:
            use_c = line_c
        elif fill_c.get('a', 0) > 0.01:
            use_c = fill_c
        elif grad_info and grad_info.get('stops'):
            st0 = grad_info['stops'][0]
            use_c = {'rgb': st0[1], 'a': st0[2]}
        else:
            use_c = line_c
        conn.line.color.rgb = RGBColor(*use_c.get('rgb', [11, 42, 91]))
        line_alpha = (use_c.get('a', 1) or 1) * opacity
        if line_alpha < 0.999:
            try:
                ln_el = conn.line._get_or_add_ln()
                srgb = ln_el.find(qn('a:solidFill')).find(qn('a:srgbClr'))
                if srgb is not None:
                    a_el = etree.SubElement(srgb, qn('a:alpha'))
                    a_el.set('val', str(int(max(0.0, min(1.0, line_alpha)) * 100000)))
            except Exception:  # noqa: BLE001
                pass
        thick = bw if bw > 0 else (w if w <= 3 else h)
        conn.line.width = Pt(max(0.5, thick * 72.0 / px_per_in))
        _apply_line_dash(conn.line, item.get('dash'))
        arrow = (item.get('arrow') or '').strip().lower()
        if arrow in ('end', 'start', 'both'):
            ln = conn.line._get_or_add_ln()
            if arrow in ('start', 'both'):
                he = etree.SubElement(ln, qn('a:headEnd'))
                he.set('type', 'triangle')
                he.set('w', 'med')
                he.set('len', 'med')
            if arrow in ('end', 'both'):
                te = etree.SubElement(ln, qn('a:tailEnd'))
                te.set('type', 'triangle')
                te.set('w', 'med')
                te.set('len', 'med')
        mark_decorative(conn)
        return
    radius = item.get('radius') or 0
    if kind == 'oval':
        mso = MSO_SHAPE.OVAL
    elif radius > 0:
        mso = MSO_SHAPE.ROUNDED_RECTANGLE
    else:
        mso = MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(mso, Inches(x * s), Inches(y * s),
                                   Inches(w * s), Inches(h * s))
    shape.shadow.inherit = False
    try:
        style_el = shape._element.find(qn('p:style'))
        if style_el is not None:
            eff = style_el.find(qn('a:effectRef'))
            if eff is not None:
                eff.set('idx', '0')
    except Exception:  # noqa: BLE001
        pass
    mark_decorative(shape)
    fill = item.get('fill') or {}
    opacity = item.get('opacity', 1) or 1
    alpha = (fill.get('a', 1) or 1) * opacity
    grad = parse_gradient(item.get('grad'))
    if grad:
        shape.line.fill.background()
        _set_shape_gradient(shape, grad, opacity)
    elif fill.get('a', 1) > 0.001:
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor(*fill.get('rgb', [255, 255, 255]))
        _set_fill_alpha(shape, alpha)
    else:
        shape.fill.background()
    if bw > 0 and line_c.get('a', 1) > 0.01:
        shape.line.color.rgb = RGBColor(*line_c.get('rgb', [11, 42, 91]))
        shape.line.width = Pt(max(0.5, bw * 72.0 / px_per_in))
        _apply_line_dash(shape.line, item.get('dash'))
    else:
        if not grad:
            shape.line.fill.background()
    if kind != 'oval':
        try:
            radius = item.get('radius') or 0
            if radius > 0:
                shape.adjustments[0] = min(0.5, radius / max(1.0, min(w, h)))
        except Exception:  # noqa: BLE001
            pass
    _apply_outer_shadow(shape, item.get('shadow'), px_per_in)
    return shape



def mark_decorative(shape):
    """Mark the plate / native card as decorative for accessibility tools."""
    try:
        el = shape._element
        if hasattr(el, 'nvPicPr'):
            cNvPr = el.nvPicPr.cNvPr
        elif hasattr(el, 'nvCxnSpPr'):
            cNvPr = el.nvCxnSpPr.cNvPr
        else:
            cNvPr = el.nvSpPr.cNvPr
        cNvPr.set('decorative', '1')
    except Exception:  # noqa: BLE001
        pass


def add_text(slide, item, px_per_in, canvas_w=1600):
    s = 1.0 / px_per_in
    wrap = bool(item['wr'] or item['h'] > item['lh'] * 1.4)
    al = {'center': 'center', 'right': 'right', 'end': 'right'}.get(item['al'], 'left')
    x, w = item['x'], max(item['w'] + 3, 4)
    if not wrap:
        pad = max(48, int(item['w'] * 0.25))
        room = canvas_w - (x + w) - 2
        pad = max(12, min(pad, room))
        if al == 'right':
            x -= pad
            w += pad
        elif al == 'center':
            x -= pad / 2
            w += pad
        else:
            w += pad
    else:
        # Keep 10 px slack including the initial 3 px; don't push wrapping past the edge.
        extra = max(7, int(item['w'] * (0.02 if item['w'] < 360 else 0.025)))
        w = min(w + extra, max(item['w'], canvas_w - x))
    box = slide.shapes.add_textbox(Inches(x * s), Inches(item['y'] * s),
                                   Inches(w * s),
                                   Inches(max(item['h'], item['s'] * 1.2) * s))
    tf = box.text_frame
    for attr in ('margin_left', 'margin_right', 'margin_top', 'margin_bottom'):
        setattr(tf, attr, 0)
    tf.word_wrap = wrap
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.auto_size = None
    p = tf.paragraphs[0]
    p.alignment = {'center': PP_ALIGN.CENTER, 'right': PP_ALIGN.RIGHT}.get(al, PP_ALIGN.LEFT)
    if wrap:
        p.line_spacing = Pt(item['lh'] * 72.0 / px_per_in)
    else:
        # Single-line pills using CSS line-height == height push text downward in OOXML if line_spacing is huge
        eff_lh = min(item['lh'], item['s'] * 1.25)
        p.line_spacing = Pt(eff_lh * 72.0 / px_per_in)
    p.space_before = Pt(0)
    p.space_after = Pt(0)
    for r in item['runs']:
        if r.get('br'):
            p.add_line_break()
            continue
        for i, part in enumerate(r['t'].split('\n')):
            if i:
                p.add_line_break()
            if not part:
                continue
            run = p.add_run()
            run.text = part
            alpha = r['c']['a']
            # huge light watermarks: 700 weight reads thinner than the design's 900
            if r['s'] >= 150 and alpha < 0.12:
                alpha = min(1.0, alpha * 1.25)
            set_run_font(run, r['f'], r['s'], r['b'],
                         [int(round(v)) for v in r['c']['rgb']], alpha,
                         item['sp'], px_per_in)
    return box


def shot(name, html, out_png, w, h, transparent=False):
    cmd = [_chrome_or_die(), '--headless=new', '--disable-gpu', '--hide-scrollbars',
           '--allow-file-access-from-files', '--force-device-scale-factor=2',
           '--window-size=%d,%d' % (w, h), '--screenshot=' + out_png]
    if transparent:
        cmd.insert(-1, '--default-background-color=00000000')
    subprocess.run(cmd + [file_url(html)],
                   check=True, timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def spec_of(html):
    out = subprocess.run([_chrome_or_die(), '--headless=new', '--disable-gpu', '--hide-scrollbars',
                          '--allow-file-access-from-files',
                          '--window-size=1600,900',
                          '--virtual-time-budget=9000', '--dump-dom',
                          file_url(html)],
                         check=True, timeout=60, capture_output=True, text=True).stdout
    m = re.search(r'<script type="application/json" id="__spec">(.*?)</script>', out, re.S)
    if not m:
        raise RuntimeError('no text spec produced for ' + html)
    return json.loads(m.group(1))


def notes_of(src):
    h = open(src).read()
    m = re.search(r'<meta\s+name="notes"\s+content="(.*?)"', h, re.S)
    return m.group(1) if m else ''



def rgb(hexstr, fallback=(11, 42, 91)):
    h = (hexstr or '').lstrip('#')
    if len(h) != 6:
        return RGBColor(*fallback)
    return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def parse_css_color(text, fallback=(11, 42, 91)):
    """rgb()/rgba() -> ([r, g, b], alpha)."""
    m = re.search(r'rgba?\(([^)]+)\)', text or '')
    if not m:
        h = (text or '').strip().lstrip('#')
        if len(h) == 6:
            try:
                return [int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)], 1.0
            except ValueError:
                pass
        return list(fallback), 1.0
    parts = [p.strip() for p in re.split(r'[,/]', m.group(1)) if p.strip()]
    try:
        vals = [float(p) for p in parts]
    except ValueError:
        return list(fallback), 1.0
    if len(vals) < 3:
        return list(fallback), 1.0
    alpha = vals[3] if len(vals) > 3 else 1.0
    if alpha > 1:
        alpha /= 255.0
    return [int(round(vals[0])), int(round(vals[1])), int(round(vals[2]))], max(0.0, min(1.0, alpha))


def _split_top(text, sep=','):
    out, cur, depth = [], '', 0
    for ch in text:
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        if ch == sep and depth == 0:
            out.append(cur)
            cur = ''
        else:
            cur += ch
    out.append(cur)
    return out


GRAD_DIRS = {
    'to top': 0, 'to top right': 45, 'to right': 90, 'to bottom right': 135,
    'to bottom': 180, 'to bottom left': 225, 'to left': 270, 'to top left': 315,
}


def _parse_stops(parts):
    stops = []
    for p in parts:
        mpos = re.search(r'([\d.]+)%\s*$', p)
        pos = float(mpos.group(1)) / 100.0 if mpos else None
        colstr = re.sub(r'[\d.]+%\s*$', '', p).strip()
        rgbv, alpha = parse_css_color(colstr)
        stops.append({'rgb': rgbv, 'a': alpha, 'pos': pos})
    if len(stops) < 2:
        return []
    if stops[0]['pos'] is None:
        stops[0]['pos'] = 0.0
    if stops[-1]['pos'] is None:
        stops[-1]['pos'] = 1.0
    for i in range(1, len(stops) - 1):
        if stops[i]['pos'] is None:
            prev = stops[i - 1]['pos']
            nxt = next((s['pos'] for s in stops[i + 1:] if s['pos'] is not None), 1.0)
            stops[i]['pos'] = prev + (nxt - prev) / 2.0
    return stops


def _gradient_inner(css, name):
    start = css.index(name + '(') + len(name) + 1
    depth, end = 1, start
    while end < len(css) and depth:
        if css[end] == '(':
            depth += 1
        elif css[end] == ')':
            depth -= 1
        end += 1
    return css[start:end - 1]


def parse_linear_gradient(css):
    """CSS linear-gradient(...) -> {kind, angle, stops} or None."""
    if not css or 'linear-gradient' not in css:
        return None
    parts = [p.strip() for p in _split_top(_gradient_inner(css, 'linear-gradient'))]
    if len(parts) < 2:
        return None
    angle = 180.0
    head = parts[0].strip()
    m = re.match(r'^(-?[\d.]+)deg$', head)
    if m:
        angle = float(m.group(1))
        parts = parts[1:]
    elif head.startswith('to '):
        angle = GRAD_DIRS.get(re.sub(r'\s+', ' ', head), 180.0)
        parts = parts[1:]
    stops = _parse_stops(parts)
    return {'kind': 'linear', 'angle': angle, 'stops': stops} if stops else None


def parse_radial_gradient(css):
    """CSS radial-gradient(...) -> {kind, cx, cy, stops} or None (path gradient)."""
    if not css or 'radial-gradient' not in css:
        return None
    parts = [p.strip() for p in _split_top(_gradient_inner(css, 'radial-gradient'))]
    if len(parts) < 2:
        return None
    head, cx, cy = parts[0], 0.5, 0.5
    m = re.search(r'\bat\s+([\d.]+)%\s+([\d.]+)%', head)
    if m:
        cx, cy = float(m.group(1)) / 100.0, float(m.group(2)) / 100.0
        parts = parts[1:]
    elif not re.match(r'^(circle|ellipse|closest|farthest|at\b|[\d.]+px)', head):
        # no shape/position descriptor: first part is already a colour stop
        pass
    else:
        parts = parts[1:]
    stops = _parse_stops(parts)
    return {'kind': 'radial', 'cx': cx, 'cy': cy, 'stops': stops} if stops else None


def parse_gradient(css):
    return parse_linear_gradient(css) or parse_radial_gradient(css)



def _gradient_xml(grad, opacity=1.0):
    fill = etree.Element(qn('a:gradFill'))
    fill.set('rotWithShape', '1')
    gs_lst = etree.SubElement(fill, qn('a:gsLst'))
    for st in grad['stops']:
        gs = etree.SubElement(gs_lst, qn('a:gs'))
        gs.set('pos', str(int(round(st['pos'] * 100000))))
        clr = etree.SubElement(gs, qn('a:srgbClr'))
        clr.set('val', '%02X%02X%02X' % tuple(st['rgb']))
        alpha = st['a'] * opacity
        if alpha < 0.999:
            etree.SubElement(clr, qn('a:alpha')).set('val', str(int(alpha * 100000)))
    if grad.get('kind') == 'radial':
        path = etree.SubElement(fill, qn('a:path'))
        path.set('path', 'circle')
        rect = etree.SubElement(path, qn('a:fillToRect'))
        cx = max(0.0, min(1.0, grad.get('cx', 0.5)))
        cy = max(0.0, min(1.0, grad.get('cy', 0.5)))
        rect.set('l', str(int(cx * 100000)))
        rect.set('t', str(int(cy * 100000)))
        rect.set('r', str(int((1.0 - cx) * 100000)))
        rect.set('b', str(int((1.0 - cy) * 100000)))
    else:
        lin = etree.SubElement(fill, qn('a:lin'))
        # DrawingML angle is clockwise from +x; CSS 0deg points up.
        lin.set('ang', str(int(round(((grad['angle'] - 90.0) % 360.0) * 60000))))
        lin.set('scaled', '0')
    return fill


def _set_shape_gradient(shape, grad, opacity=1.0):
    spPr = shape._element.spPr
    for tag in ('a:noFill', 'a:solidFill', 'a:gradFill', 'a:pattFill',
                'a:blipFill', 'a:grpFill'):
        old = spPr.find(qn(tag))
        if old is not None:
            spPr.remove(old)
    fill = _gradient_xml(grad, opacity)
    ln = spPr.find(qn('a:ln'))
    if ln is not None:
        ln.addprevious(fill)
    else:
        spPr.append(fill)


def _set_picture_opacity(pic, opacity):
    if opacity >= 0.999:
        return
    blip = pic._element.blipFill.find(qn('a:blip'))
    if blip is None:
        return
    alpha = etree.SubElement(blip, qn('a:alphaModFix'))
    alpha.set('amt', str(int(max(0.0, min(1.0, opacity)) * 100000)))


def _cell_borders(cell, color, width_pt=0.75):
    """四边细线；必须在设置填充之前调用，保证 tcPr 子元素顺序合法。"""
    tcPr = cell._tc.get_or_add_tcPr()
    tags = ('a:lnL', 'a:lnR', 'a:lnT', 'a:lnB')
    for tag in tags:
        old = tcPr.find(qn(tag))
        if old is not None:
            tcPr.remove(old)
    for i, tag in enumerate(tags):
        ln = etree.Element(qn(tag))
        ln.set('w', str(int(width_pt * 12700)))
        ln.set('cap', 'flat')
        ln.set('cmpd', 'sng')
        ln.set('algn', 'ctr')
        sf = etree.SubElement(ln, qn('a:solidFill'))
        clr = etree.SubElement(sf, qn('a:srgbClr'))
        clr.set('val', color)
        dash = etree.SubElement(ln, qn('a:prstDash'))
        dash.set('val', 'solid')
        tcPr.insert(i, ln)


def _cell_text(cell, text, px, color, bold, px_per_in, align=PP_ALIGN.LEFT):
    tf = cell.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    set_run_font(run, 'APHT Heavy' if bold else 'APHT', px, bold,
                 (color[0], color[1], color[2]), 1.0, 0, px_per_in)


def add_native_table(slide, obj, px_per_in):
    rows = obj.get('rows') or []
    if not rows:
        return
    ncols = max(len(r) for r in rows)
    x, y, w, h = [v / px_per_in for v in obj['rect']]
    frame = slide.shapes.add_table(len(rows), ncols, Inches(x), Inches(y), Inches(w), Inches(h))
    table = frame.table
    table.first_row = bool(obj.get('header'))
    table.horz_banding = False
    for i, cw in enumerate(obj.get('col_widths') or []):
        if i < len(table.columns):
            table.columns[i].width = Inches(cw / px_per_in)
    for i, rh in enumerate(obj.get('row_heights') or []):
        if i < len(table.rows):
            table.rows[i].height = Inches(rh / px_per_in)
    header_color = rgb(obj.get('header_color'), (255, 255, 255))
    body_color = rgb(obj.get('body_color'))
    avg_row_h_in = (h / len(rows)) if rows else 0.35
    is_dense = bool(obj.get('compact')) or len(rows) >= 12 or avg_row_h_in < 0.26
    col_widths_px = obj.get('col_widths') or []
    default_ml = float(obj.get('cell_margin_h', 0.04 if is_dense else 0.13))
    default_mr = float(obj.get('cell_margin_h', 0.03 if is_dense else 0.08))
    default_mv = float(obj.get('cell_margin_v', 0.008 if is_dense else 0.03))
    # Ensure font height fits dense row heights without pushing bottom total rows off-slide
    max_dense_px = (avg_row_h_in * px_per_in * 0.68) if is_dense else None
    for r in range(len(rows)):
        is_head = bool(obj.get('header')) and r == 0
        for c in range(ncols):
            cell = table.cell(r, c)
            text = rows[r][c] if c < len(rows[r]) else ''
            _cell_borders(cell, obj.get('border_color') or 'D9E3F3')
            col_w_in = (col_widths_px[c] / px_per_in) if c < len(col_widths_px) and col_widths_px[c] else (w / max(1, ncols))
            narrow_col = is_dense and col_w_in < 0.55
            cell.margin_left = Inches(0.02 if narrow_col else default_ml)
            cell.margin_right = Inches(0.02 if narrow_col else default_mr)
            cell.margin_top = Inches(default_mv)
            cell.margin_bottom = Inches(default_mv)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            if is_head:
                cell.fill.solid()
                cell.fill.fore_color.rgb = rgb(obj.get('header_fill'))
            elif r % 2 == 0:
                cell.fill.solid()
                cell.fill.fore_color.rgb = rgb(obj.get('zebra_fill'), (243, 247, 252))
            else:
                cell.fill.solid()
                cell.fill.fore_color.rgb = rgb(obj.get('body_fill'), (255, 255, 255))
            px = obj.get('header_font_px' if is_head else 'font_px') or 16
            if max_dense_px is not None and px > max_dense_px:
                px = max(9.5, round(max_dense_px, 1))
            _cell_text(cell, text, px, header_color if is_head else body_color,
                       is_head, px_per_in)
            aligns = obj.get('aligns') or []
            if c < len(aligns) and aligns[c]:
                al_map = {'left': PP_ALIGN.LEFT, 'center': PP_ALIGN.CENTER, 'right': PP_ALIGN.RIGHT}
                al_val = al_map.get(str(aligns[c]).lower())
                if al_val is not None:
                    for para in cell.text_frame.paragraphs:
                        para.alignment = al_val
    for m in obj.get('merges') or []:
        if isinstance(m, (list, tuple)) and len(m) == 4:
            r1, c1, r2, c2 = [int(v) for v in m]
            if 0 <= r1 <= r2 < len(rows) and 0 <= c1 <= c2 < ncols:
                table.cell(r1, c1).merge(table.cell(r2, c2))


def _reverse_categories(chart):
    """横向条形图默认把第一个类目放最下面；翻转让顺序和文档一致。"""
    ax = chart.category_axis._element
    scaling = ax.find(qn('c:scaling'))
    if scaling is None:
        scaling = etree.SubElement(ax, qn('c:scaling'))
    old = scaling.find(qn('c:orientation'))
    if old is not None:
        scaling.remove(old)
    orient = etree.Element(qn('c:orientation'))
    orient.set('val', 'maxMin')
    scaling.insert(0, orient)


def _chart_area(chart, color=None):
    """python-pptx 没暴露 chart area 的填充，直接写 c:spPr。"""
    cs = chart._chartSpace
    spPr = cs.find(qn('c:spPr'))
    if spPr is None:
        spPr = etree.Element(qn('c:spPr'))
        chart_el = cs.find(qn('c:chart'))
        idx = list(cs).index(chart_el) + 1 if chart_el is not None else 0
        cs.insert(idx, spPr)
    for child in list(spPr):
        spPr.remove(child)
    if color:
        sf = etree.SubElement(spPr, qn('a:solidFill'))
        clr = etree.SubElement(sf, qn('a:srgbClr'))
        clr.set('val', color)
    else:
        etree.SubElement(spPr, qn('a:noFill'))
    ln = etree.SubElement(spPr, qn('a:ln'))
    etree.SubElement(ln, qn('a:noFill'))


def _plot_area_no_fill(chart):
    pa = chart._chartSpace.find(qn('c:chart')).find(qn('c:plotArea'))
    if pa is None:
        return
    spPr = pa.find(qn('c:spPr'))
    if spPr is None:
        spPr = etree.Element(qn('c:spPr'))
        pa.append(spPr)
    for child in list(spPr):
        spPr.remove(child)
    etree.SubElement(spPr, qn('a:noFill'))


def _make_combo_dual_axis(ch, obj, line_indices, colors):
    """Convert selected series of a COLUMN_CLUSTERED chart into a secondary-axis lineChart."""
    pa = ch._chartSpace.find(qn('c:chart')).find(qn('c:plotArea'))
    bar_chart = pa.find(qn('c:barChart'))
    if bar_chart is None or not line_indices:
        return
    all_sers = bar_chart.findall(qn('c:ser'))
    cat_ax = pa.find(qn('c:catAx'))
    val_ax = pa.find(qn('c:valAx'))
    if cat_ax is None or val_ax is None:
        return
    cat_id = cat_ax.find(qn('c:axId')).get('val')
    # Create unique secondary value axis ID
    sec_val_id = '2147400001'
    line_chart = etree.Element(qn('c:lineChart'))
    grp = etree.SubElement(line_chart, qn('c:grouping'))
    grp.set('val', 'standard')
    vary = etree.SubElement(line_chart, qn('c:varyColors'))
    vary.set('val', '0')

    sec_unit = obj.get('secondary_unit') or ''
    sec_fmt = obj.get('secondary_format') or '0'
    for idx in line_indices:
        if idx >= len(all_sers):
            continue
        ser = all_sers[idx]
        bar_chart.remove(ser)
        # Replace fill spPr with clean line stroke + circle marker
        old_sp = ser.find(qn('c:spPr'))
        if old_sp is not None:
            ser.remove(old_sp)
        col_hex = (colors[idx % len(colors)] or 'C2410C').lstrip('#')
        spPr = etree.Element(qn('c:spPr'))
        ln = etree.SubElement(spPr, qn('a:ln'))
        ln.set('w', '28575')  # 2.25pt
        sf = etree.SubElement(ln, qn('a:solidFill'))
        clr = etree.SubElement(sf, qn('a:srgbClr'))
        clr.set('val', col_hex)
        # Insert spPr right after c:tx or c:order
        insert_at = 2
        for ci, child in enumerate(ser):
            if child.tag in (qn('c:idx'), qn('c:order'), qn('c:tx')):
                insert_at = ci + 1
        ser.insert(insert_at, spPr)
        marker = etree.Element(qn('c:marker'))
        sym = etree.SubElement(marker, qn('c:symbol'))
        sym.set('val', 'circle')
        sz = etree.SubElement(marker, qn('c:size'))
        sz.set('val', '7')
        msp = etree.SubElement(marker, qn('c:spPr'))
        msf = etree.SubElement(msp, qn('a:solidFill'))
        mclr = etree.SubElement(msf, qn('a:srgbClr'))
        mclr.set('val', col_hex)
        ser.insert(insert_at + 1, marker)
        smooth = etree.Element(qn('c:smooth'))
        smooth.set('val', '0')
        ser.append(smooth)
        line_chart.append(ser)

    # Data labels on line series (above)
    if obj.get('line_labels', True) and len(obj.get('categories') or []) <= 8:
        dl = etree.SubElement(line_chart, qn('c:dLbls'))
        nf = etree.SubElement(dl, qn('c:numFmt'))
        nf.set('formatCode', sec_fmt + ('"%s"' % sec_unit if sec_unit else ''))
        nf.set('sourceLinked', '0')
        dpos = etree.SubElement(dl, qn('c:dLblPos'))
        dpos.set('val', 't')
        for tag, val in (('c:showLegendKey', '0'), ('c:showVal', '1'),
                         ('c:showCatName', '0'), ('c:showSerName', '0'),
                         ('c:showPercent', '0'), ('c:showBubbleSize', '0')):
            el = etree.SubElement(dl, qn(tag))
            el.set('val', val)
    for ax_val in (cat_id, sec_val_id):
        aid = etree.SubElement(line_chart, qn('c:axId'))
        aid.set('val', ax_val)

    # Insert lineChart right after barChart
    pa.insert(list(pa).index(bar_chart) + 1, line_chart)

    # Secondary right-side value axis
    sec_ax = etree.Element(qn('c:valAx'))
    ax_id = etree.SubElement(sec_ax, qn('c:axId'))
    ax_id.set('val', sec_val_id)
    scaling = etree.SubElement(sec_ax, qn('c:scaling'))
    ori = etree.SubElement(scaling, qn('c:orientation'))
    ori.set('val', 'minMax')
    if obj.get('secondary_min') is not None:
        mn = etree.SubElement(scaling, qn('c:min'))
        mn.set('val', str(float(obj['secondary_min'])))
    if obj.get('secondary_max') is not None:
        mx = etree.SubElement(scaling, qn('c:max'))
        mx.set('val', str(float(obj['secondary_max'])))
    dl_el = etree.SubElement(sec_ax, qn('c:delete'))
    dl_el.set('val', '0')
    ax_pos = etree.SubElement(sec_ax, qn('c:axPos'))
    ax_pos.set('val', 'r')
    num_fmt = etree.SubElement(sec_ax, qn('c:numFmt'))
    num_fmt.set('formatCode', sec_fmt + ('"%s"' % sec_unit if sec_unit else ''))
    num_fmt.set('sourceLinked', '0')
    for tag, val in (('c:majorTickMark', 'none'), ('c:minorTickMark', 'none'),
                     ('c:tickLblPos', 'nextTo')):
        el = etree.SubElement(sec_ax, qn(tag))
        el.set('val', val)
    # Hide secondary axis line, style tick text with muted color
    sp = etree.SubElement(sec_ax, qn('c:spPr'))
    ln = etree.SubElement(sp, qn('a:ln'))
    etree.SubElement(ln, qn('a:noFill'))
    txPr = etree.SubElement(sec_ax, qn('c:txPr'))
    etree.SubElement(txPr, qn('a:bodyPr'))
    etree.SubElement(txPr, qn('a:lstStyle'))
    ap = etree.SubElement(txPr, qn('a:p'))
    pPr = etree.SubElement(ap, qn('a:pPr'))
    defR = etree.SubElement(pPr, qn('a:defRPr'))
    defR.set('sz', '800')
    sf = etree.SubElement(defR, qn('a:solidFill'))
    sc = etree.SubElement(sf, qn('a:srgbClr'))
    sc.set('val', (obj.get('muted') or '78716C').lstrip('#'))
    cax = etree.SubElement(sec_ax, qn('c:crossAx'))
    cax.set('val', cat_id)
    crosses = etree.SubElement(sec_ax, qn('c:crosses'))
    crosses.set('val', 'max')
    pa.append(sec_ax)


def add_native_chart(slide, obj, px_per_in):
    cats = obj.get('categories') or []
    series = obj.get('series') or []
    if not cats or not series:
        return
    data = CategoryChartData()
    data.categories = cats
    for s in series:
        data.add_series(s.get('name') or '', s.get('values') or [])
    x, y, w, h = [v / px_per_in for v in obj['rect']]
    ctype = obj.get('type') or 'bar'
    kinds = {'bar': XL_CHART_TYPE.BAR_CLUSTERED,
             'column': XL_CHART_TYPE.COLUMN_CLUSTERED,
             'line': XL_CHART_TYPE.LINE_MARKERS,
             'stacked': XL_CHART_TYPE.BAR_STACKED,
             'stacked_bar': XL_CHART_TYPE.BAR_STACKED,
             'stacked_column': XL_CHART_TYPE.COLUMN_STACKED,
             'combo': XL_CHART_TYPE.COLUMN_CLUSTERED,
             'pie': XL_CHART_TYPE.PIE,
             'doughnut': XL_CHART_TYPE.DOUGHNUT}
    frame = slide.shapes.add_chart(kinds.get(ctype, XL_CHART_TYPE.BAR_CLUSTERED),
                                   Inches(x), Inches(y), Inches(w), Inches(h), data)
    ch = frame.chart
    ch.has_title = False
    ch.font.size = Pt((obj.get('font_px') or 13) * 72.0 / px_per_in)
    ch.font.color.rgb = rgb(obj.get('ink'))
    ch.font.name = 'D-DIN-PRO'
    _chart_area(ch, (obj.get('bg') or 'FFFFFF').lstrip('#'))
    _plot_area_no_fill(ch)
    ch.has_legend = ctype == 'pie' or len(series) > 1
    if ch.has_legend:
        ch.legend.position = XL_LEGEND_POSITION.RIGHT if ctype == 'pie' else XL_LEGEND_POSITION.TOP
        ch.legend.include_in_layout = False
        ch.legend.font.size = Pt(9)
    plot = ch.plots[0]
    if ctype not in ('pie', 'doughnut'):
        plot.gap_width = 60
    unit = obj.get('unit') or ''
    fmt = obj.get('number_format') or '0'
    colors = obj.get('colors') or ['1E62FF', '4FA6FF', 'C2410C']
    cats_n = len(cats)
    is_stacked = ctype in ('stacked', 'stacked_bar', 'stacked_column')
    labelable = cats_n <= 6 and (len(series) == 1 or ctype in ('bar', 'stacked', 'stacked_bar', 'stacked_column', 'combo', 'pie')) \
        if ctype != 'line' else (cats_n <= 5 and len(series) <= 2)
    plot.has_data_labels = bool(labelable)
    if labelable:
        labels = plot.data_labels
        if ctype == 'pie':
            labels.show_percentage = True
            labels.show_value = False
            labels.show_category_name = False
        else:
            labels.number_format = fmt + ('\"%s\"' % unit if unit else '')
            labels.number_format_is_linked = False
        labels.font.size = Pt(8.5)
        if is_stacked:
            labels.position = XL_LABEL_POSITION.CENTER
            labels.font.color.rgb = rgb(obj.get('bg'), (255, 255, 255))
        elif ctype == 'line':
            labels.position = XL_LABEL_POSITION.ABOVE
            labels.font.color.rgb = rgb(obj.get('ink'))
        else:
            labels.position = XL_LABEL_POSITION.OUTSIDE_END
            labels.font.color.rgb = rgb(obj.get('ink'))
    if ctype in ('pie', 'doughnut'):
        pts = ch.series[0].points
        for i, p in enumerate(pts):
            p.format.fill.solid()
            p.format.fill.fore_color.rgb = rgb(colors[i % len(colors)])
            p.format.line.fill.background()
    point_colors = obj.get('point_colors') or []
    for i, s in enumerate(ch.series):
        color = rgb(colors[i % len(colors)])
        if ctype in ('pie', 'doughnut'):
            continue
        if ctype == 'line':
            s.format.line.color.rgb = color
            s.format.line.width = Pt(2.25)
            s.smooth = False
            s.marker.style = XL_MARKER_STYLE.CIRCLE
            s.marker.size = 7
            s.marker.format.fill.solid()
            s.marker.format.fill.fore_color.rgb = color
            s.marker.format.line.color.rgb = color
        else:
            s.format.fill.solid()
            s.format.fill.fore_color.rgb = color
            s.format.line.fill.background()
            if point_colors and i == 0:
                for pi, p in enumerate(s.points):
                    if pi < len(point_colors) and point_colors[pi]:
                        p.format.fill.solid()
                        p.format.fill.fore_color.rgb = rgb(point_colors[pi])
                        p.format.line.fill.background()
    if is_stacked:
        plot.overlap = 100
        plot.gap_width = 55
    elif ctype == 'bar' and len(series) > 1:
        plot.overlap = -8
    if ctype in ('bar', 'stacked', 'stacked_bar'):
        _reverse_categories(ch)
    if ctype in ('pie', 'doughnut'):
        return
    va = ch.value_axis
    if obj.get('axis_max'):
        va.minimum_scale = 0
        va.maximum_scale = float(obj['axis_max'])
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = rgb(obj.get('line'))
    va.major_gridlines.format.line.width = Pt(0.5)
    va.tick_labels.font.size = Pt(8)
    va.tick_labels.font.color.rgb = rgb(obj.get('muted'))
    va.format.line.fill.background()
    ca = ch.category_axis
    ca.tick_labels.font.size = Pt(9)
    ca.tick_labels.font.color.rgb = rgb(obj.get('ink'))
    ca.format.line.color.rgb = rgb(obj.get('line'))
    if ctype == 'combo' and len(series) >= 2:
        line_indices = [i for i, sd in enumerate(series) if (sd.get('as') or '').lower() == 'line']
        if not line_indices:
            line_indices = [len(series) - 1]
        _make_combo_dual_axis(ch, obj, line_indices, colors)


def add_native_connector(slide, obj, px_per_in):
    """Add an orthogonal / multi-segment native connector with optional arrow and pill label."""
    s = 1.0 / px_per_in
    pts = obj.get('points')
    if not pts:
        p0 = obj.get('from')
        p1 = obj.get('to')
        if not p0 or not p1:
            return
        style = (obj.get('style') or 'straight').strip().lower()
        x1, y1 = float(p0[0]), float(p0[1])
        x2, y2 = float(p1[0]), float(p1[1])
        if style in ('elbow', 'elbow-h') and abs(x2 - x1) > 2 and abs(y2 - y1) > 2:
            mx = (x1 + x2) / 2.0
            pts = [[x1, y1], [mx, y1], [mx, y2], [x2, y2]]
        elif style == 'elbow-v' and abs(x2 - x1) > 2 and abs(y2 - y1) > 2:
            my = (y1 + y2) / 2.0
            pts = [[x1, y1], [x1, my], [x2, my], [x2, y2]]
        else:
            pts = [[x1, y1], [x2, y2]]
    if len(pts) < 2:
        return
    color_hex = (obj.get('color') or '64748B').lstrip('#')
    line_rgb = RGBColor.from_string(color_hex) if len(color_hex) == 6 else RGBColor(100, 116, 139)
    width_pt = float(obj.get('width', 1.5))
    dash = obj.get('dash') or ''
    arrow = (obj.get('arrow') or 'end').strip().lower()
    segs = []
    for i in range(len(pts) - 1):
        ax, ay = float(pts[i][0]), float(pts[i][1])
        bx, by = float(pts[i + 1][0]), float(pts[i + 1][1])
        if abs(bx - ax) < 0.5 and abs(by - ay) < 0.5:
            continue
        conn = slide.shapes.add_connector(
            MSO_CONNECTOR.STRAIGHT, Inches(ax * s), Inches(ay * s),
            Inches(bx * s), Inches(by * s))
        conn.line.color.rgb = line_rgb
        conn.line.width = Pt(max(0.5, width_pt))
        _apply_line_dash(conn.line, dash)
        mark_decorative(conn)
        segs.append((conn, ax, ay, bx, by))
    if not segs:
        return
    if arrow in ('start', 'both'):
        ln = segs[0][0].line._get_or_add_ln()
        he = etree.SubElement(ln, qn('a:headEnd'))
        he.set('type', 'triangle')
        he.set('w', 'med')
        he.set('len', 'med')
    if arrow in ('end', 'both'):
        ln = segs[-1][0].line._get_or_add_ln()
        te = etree.SubElement(ln, qn('a:tailEnd'))
        te.set('type', 'triangle')
        te.set('w', 'med')
        te.set('len', 'med')
    label = (obj.get('label') or '').strip()
    if label:
        lpos = obj.get('label_pos')
        if lpos and len(lpos) == 2:
            lx, ly = float(lpos[0]), float(lpos[1])
        else:
            best = max(segs, key=lambda t: abs(t[3] - t[1]) + abs(t[4] - t[2]))
            lx, ly = (best[1] + best[3]) / 2.0, (best[2] + best[4]) / 2.0
        font_px = float(obj.get('label_size', 11.5))
        cjk = sum(1 for ch in label if ord(ch) > 127)
        latin = len(label) - cjk
        pill_w = max(56.0, cjk * font_px * 1.15 + latin * font_px * 0.68 + 20.0)
        pill_h = max(22.0, font_px * 1.85)
        pill = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE,
            Inches((lx - pill_w / 2.0) * s), Inches((ly - pill_h / 2.0) * s),
            Inches(pill_w * s), Inches(pill_h * s))
        try:
            pill.adjustments[0] = 0.45
        except Exception:  # noqa: BLE001
            pass
        bg_hex = (obj.get('label_bg') or 'FFFFFF').lstrip('#')
        bd_hex = (obj.get('label_border') or color_hex).lstrip('#')
        fg_hex = (obj.get('label_color') or '334155').lstrip('#')
        pill.fill.solid()
        pill.fill.fore_color.rgb = RGBColor.from_string(bg_hex) if len(bg_hex) == 6 else RGBColor(255, 255, 255)
        pill.line.color.rgb = RGBColor.from_string(bd_hex) if len(bd_hex) == 6 else line_rgb
        pill.line.width = Pt(0.75)
        tf = pill.text_frame
        tf.word_wrap = False
        tf.margin_left = tf.margin_right = Inches(0.04)
        tf.margin_top = tf.margin_bottom = Inches(0.01)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = label
        r.font.name = 'MiSans'
        r.font.size = Pt(max(7.5, font_px * 72.0 / px_per_in))
        r.font.bold = bool(obj.get('label_bold', False))
        r.font.color.rgb = RGBColor.from_string(fg_hex) if len(fg_hex) == 6 else RGBColor(51, 65, 85)


def _resolve_media_path(src, page_dir):
    if not src:
        return None
    p = os.path.expanduser(str(src))
    if not os.path.isabs(p) and page_dir:
        p = os.path.join(page_dir, p)
    return p if os.path.isfile(p) else None


def _ensure_poster_png(poster_path, cache_dir, label='media', video_path=None):
    if poster_path and os.path.isfile(poster_path):
        return poster_path
    os.makedirs(cache_dir, exist_ok=True)
    key = hashlib.md5(f'{label}:{video_path or ""}'.encode('utf-8')).hexdigest()[:12]
    out = os.path.join(cache_dir, f'poster-{key}.png')
    if os.path.isfile(out):
        return out
    if video_path and os.path.isfile(video_path):
        try:
            r = subprocess.run(
                ['ffmpeg', '-y', '-i', video_path, '-frames:v', '1', '-q:v', '2', out],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
            )
            if r.returncode == 0 and os.path.isfile(out):
                return out
        except Exception:  # noqa: BLE001
            pass
    # Fallback crisp dark slate poster via PIL
    img = Image.new('RGB', (1280, 720), (15, 23, 42))
    img.save(out, 'PNG')
    return out


def add_native_video_bg(slide, obj, px_per_in, page_dir=None, cache_dir=None):
    """Embed a native MP4 video background with autoplay, loop, mute and bottom z-order."""
    vid = _resolve_media_path(obj.get('src'), page_dir)
    if not vid:
        print(f"[warn] video_bg 未找到视频文件: {obj.get('src')}")
        return
    rect = obj.get('rect') or [0, 0, 1600, 900]
    s = 1.0 / px_per_in
    poster_src = _resolve_media_path(obj.get('poster'), page_dir)
    poster = _ensure_poster_png(poster_src, cache_dir or tempfile.gettempdir(), 'video', video_path=vid)
    movie = slide.shapes.add_movie(
        vid, Inches(rect[0] * s), Inches(rect[1] * s),
        Inches(rect[2] * s), Inches(rect[3] * s),
        poster_frame_image=poster, mime_type='video/mp4',
    )
    # Send video to bottom of spTree (right after nvGrpSpPr & grpSpPr) so text/shapes sit on top
    sp_tree = slide.shapes._spTree
    sp_el = movie._element
    sp_tree.remove(sp_el)
    sp_tree.insert(2, sp_el)
    # Inject OOXML autoplay + loop + mute timing for PowerPoint / WPS
    if obj.get('autoplay', True):
        P_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'
        sld = slide._element
        for old in list(sld.findall(f'{{{P_NS}}}timing')):
            sld.remove(old)
        loop_attr = 'indefinite' if obj.get('loop', True) else '1'
        mute_attr = '1' if obj.get('mute', True) else '0'
        timing_xml = f'''
        <p:timing xmlns:p="{P_NS}">
          <p:tnLst>
            <p:par>
              <p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot">
                <p:childTnLst>
                  <p:seq concurrent="1" nextAc="seek">
                    <p:cTn id="2" dur="indefinite" nodeType="mainSeq">
                      <p:childTnLst>
                        <p:par>
                          <p:cTn id="3" fill="hold">
                            <p:stCondLst><p:cond delay="0"/></p:stCondLst>
                            <p:childTnLst>
                              <p:par>
                                <p:cTn id="4" fill="hold">
                                  <p:stCondLst><p:cond delay="0"/></p:stCondLst>
                                  <p:childTnLst>
                                    <p:cmd type="call" cmd="playFrom(0.0)">
                                      <p:cBhvr>
                                        <p:cTn id="5" dur="1" fill="hold" nodeType="afterEffect"/>
                                        <p:tgtEl><p:spTgt spid="{movie.shape_id}"/></p:tgtEl>
                                      </p:cBhvr>
                                    </p:cmd>
                                  </p:childTnLst>
                                </p:cTn>
                              </p:par>
                            </p:childTnLst>
                          </p:cTn>
                        </p:par>
                      </p:childTnLst>
                    </p:cTn>
                  </p:seq>
                  <p:video>
                    <p:cMediaNode mute="{mute_attr}" vol="0">
                      <p:cTn id="6" repeatCount="{loop_attr}" fill="hold" display="0">
                        <p:stCondLst><p:cond delay="0"/></p:stCondLst>
                      </p:cTn>
                      <p:tgtEl><p:spTgt spid="{movie.shape_id}"/></p:tgtEl>
                    </p:cMediaNode>
                  </p:video>
                </p:childTnLst>
              </p:cTn>
            </p:par>
          </p:tnLst>
        </p:timing>'''
        timing_el = etree.fromstring(timing_xml.encode('utf-8'))
        idx = len(sld)
        for i, ch in enumerate(sld):
            if etree.QName(ch).localname == 'extLst':
                idx = i
                break
        sld.insert(idx, timing_el)


def add_native_model_3d(slide, obj, px_per_in, page_dir=None, cache_dir=None):
    """Embed a native .glb 3D model with mc:AlternateContent static poster fallback."""
    from pptx.opc.packuri import PackURI
    from pptx.opc.package import Part

    glb = _resolve_media_path(obj.get('src'), page_dir)
    if not glb:
        print(f"[warn] model_3d 未找到 .glb 文件: {obj.get('src')}")
        return
    rect = obj.get('rect') or [100, 160, 640, 560]
    s = 1.0 / px_per_in
    poster_src = _resolve_media_path(obj.get('poster'), page_dir)
    poster = _ensure_poster_png(poster_src, cache_dir or tempfile.gettempdir(), 'model3d')
    # Add static fallback picture first so python-pptx wires image rId cleanly
    pic = slide.shapes.add_picture(
        poster, Inches(rect[0] * s), Inches(rect[1] * s),
        width=Inches(rect[2] * s), height=Inches(rect[3] * s),
    )
    # Register .glb part in PPTX package and relate it from this slide
    blob = open(glb, 'rb').read()
    media_name = f'/ppt/media/model3d_{hashlib.md5(blob[:4096]).hexdigest()[:10]}.glb'
    pkg = slide.part.package
    existing = next((p for p in pkg.iter_parts() if str(p.partname) == media_name), None)
    if existing is None:
        m_part = Part(PackURI(media_name), 'model/gltf-binary', pkg, blob)
    else:
        m_part = existing
    reltype = 'http://schemas.microsoft.com/office/2017/06/relationships/model3d'
    r_id = slide.part.relate_to(m_part, reltype)

    # Wrap pic in mc:AlternateContent with am3d:model3d Choice + p:pic Fallback
    MC_NS = 'http://schemas.openxmlformats.org/markup-compatibility/2006'
    AM3D_NS = 'http://schemas.microsoft.com/office/drawing/2017/model3d'
    A_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'
    R_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    P_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'

    pic_el = pic._element
    sp_tree = slide.shapes._spTree
    pos = list(sp_tree).index(pic_el)
    sp_tree.remove(pic_el)

    mc = etree.Element(f'{{{MC_NS}}}AlternateContent', nsmap={'mc': MC_NS})
    choice = etree.SubElement(mc, f'{{{MC_NS}}}Choice', {'Requires': 'am3d'}, nsmap={'am3d': AM3D_NS})
    alt_name = obj.get('alt') or os.path.basename(glb)
    left_emu = int(Inches(rect[0] * s))
    top_emu = int(Inches(rect[1] * s))
    w_emu = int(Inches(rect[2] * s))
    h_emu = int(Inches(rect[3] * s))
    choice_xml = f'''
    <p:sp xmlns:p="{P_NS}" xmlns:a="{A_NS}" xmlns:r="{R_NS}" xmlns:am3d="{AM3D_NS}">
      <p:nvSpPr>
        <p:cNvPr id="{pic.shape_id + 9000}" name="{alt_name}"/>
        <p:cNvSpPr/>
        <p:nvPr/>
      </p:nvSpPr>
      <p:spPr>
        <a:xfrm><a:off x="{left_emu}" y="{top_emu}"/><a:ext cx="{w_emu}" cy="{h_emu}"/></a:xfrm>
        <a:prstGeom prst="rect"><a:avLst/></a:prstGeom>
        <a:extLst>
          <a:ext uri="{{E8034E78-7F5D-4C2E-B375-FC64B27BC917}}">
            <am3d:model3d>
              <am3d:spPr><a:xfrm><a:off x="{left_emu}" y="{top_emu}"/><a:ext cx="{w_emu}" cy="{h_emu}"/></a:xfrm></am3d:spPr>
              <am3d:embed r:embed="{r_id}"/>
            </am3d:model3d>
          </a:ext>
        </a:extLst>
      </p:spPr>
    </p:sp>'''
    choice.append(etree.fromstring(choice_xml.encode('utf-8')))
    fb = etree.SubElement(mc, f'{{{MC_NS}}}Fallback')
    fb.append(pic_el)
    sp_tree.insert(pos, mc)


def _attach_slide_jump(shape, target, prs):
    """Attach native PowerPoint internal slide jump hyperlink (ppaction://hlinksldjump)."""
    if not shape or not target:
        return
    t = str(target).strip().lower()
    A_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'
    R_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    # Locate cNvPr on shape or pic
    cnv = shape._element.find(f'.//{{{shape._element.nsmap.get("p", "http://schemas.openxmlformats.org/presentationml/2006/main")}}}cNvPr')
    if cnv is None:
        return
    for old in list(cnv.findall(f'{{{A_NS}}}hlinkClick')):
        cnv.remove(old)
    if t in ('next', 'prev', 'first', 'last'):
        jump_map = {'next': 'nextslide', 'prev': 'previousslide', 'first': 'firstslide', 'last': 'lastslide'}
        etree.SubElement(cnv, f'{{{A_NS}}}hlinkClick', {'action': f'ppaction://hlinkshowjump?jump={jump_map[t]}'})
        return
    m = re.search(r'(\d+)', t)
    if not m:
        return
    idx = int(m.group(1)) - 1
    if 0 <= idx < len(prs.slides):
        target_slide = prs.slides[idx]
        r_id = shape.part.relate_to(
            target_slide.part,
            'http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide',
        )
        etree.SubElement(
            cnv, f'{{{A_NS}}}hlinkClick',
            {f'{{{R_NS}}}id': r_id, 'action': 'ppaction://hlinksldjump'},
        )


def add_native(slide, obj, px_per_in, page_dir=None, cache_dir=None):
    kind = obj.get('kind')
    if kind == 'table':
        add_native_table(slide, obj, px_per_in)
    elif kind == 'chart':
        add_native_chart(slide, obj, px_per_in)
    elif kind == 'connector':
        add_native_connector(slide, obj, px_per_in)
    elif kind == 'video_bg':
        add_native_video_bg(slide, obj, px_per_in, page_dir=page_dir, cache_dir=cache_dir)
    elif kind == 'model_3d':
        add_native_model_3d(slide, obj, px_per_in, page_dir=page_dir, cache_dir=cache_dir)


def strip_slides(prs):
    """Remove every slide but keep master / layouts / theme / media."""
    sld_ids = prs.slides._sldIdLst
    for sld_id in list(sld_ids):
        r_id = sld_id.get(qn('r:id'))
        if r_id:
            prs.part.drop_rel(r_id)
        sld_ids.remove(sld_id)


def pick_layout(prs, wanted):
    if wanted:
        for layout in prs.slide_layouts:
            if layout.name == wanted:
                return layout
        low = wanted.lower()
        for layout in prs.slide_layouts:
            if low in layout.name.lower() or layout.name.lower() in low:
                return layout
        names = ' / '.join(l.name for l in prs.slide_layouts)
        raise SystemExit('版式「%s」不存在，可选：%s' % (wanted, names))
    for layout in prs.slide_layouts:
        if layout.name.lower() in ('blank', '空白'):
            return layout
    return min(prs.slide_layouts, key=lambda l: len(l.placeholders))


def clear_placeholders(slide):
    for shape in list(slide.shapes):
        if getattr(shape, 'is_placeholder', False):
            shape._element.getparent().remove(shape._element)


def unblock_layout(layout, width, height):
    """Delete a full-bleed solid rectangle hiding everything above the layout.

    Client templates sometimes put a full-size background rectangle on the
    layout. It would cover the slide background picture, so remove it without
    touching logo / footer / other decorations.
    """
    removed = []
    for shape in list(layout.shapes):
        try:
            if shape.left is None or shape.top is None or not shape.width or not shape.height:
                continue
            covers = (shape.left <= width * 0.02 and shape.top <= height * 0.02
                      and shape.width >= width * 0.96 and shape.height >= height * 0.96)
            if not covers:
                continue
            if getattr(shape, 'has_text_frame', False) and shape.text_frame.text.strip():
                continue
            shape._element.getparent().remove(shape._element)
            removed.append(shape.name)
        except Exception:  # noqa: BLE001
            continue
    return removed


def set_slide_bg_picture(slide, image_path):
    """Put the plate on the slide background, not as a shape.

    PowerPoint draws layout/master shapes above the slide background, so a
    background picture keeps the client's logo and footer visible. A normal
    full-bleed picture shape would cover them.
    """
    _, r_id = slide.part.get_or_add_image_part(image_path)
    c_sld = slide._element.find(qn('p:cSld'))
    old = c_sld.find(qn('p:bg'))
    if old is not None:
        c_sld.remove(old)
    bg = etree.Element(qn('p:bg'))
    bg_pr = etree.SubElement(bg, qn('p:bgPr'))
    blip_fill = etree.SubElement(bg_pr, qn('a:blipFill'))
    blip_fill.set('rotWithShape', '1')
    blip = etree.SubElement(blip_fill, qn('a:blip'))
    blip.set(qn('r:embed'), r_id)
    stretch = etree.SubElement(blip_fill, qn('a:stretch'))
    etree.SubElement(stretch, qn('a:fillRect'))
    etree.SubElement(bg_pr, qn('a:effectLst'))
    c_sld.insert(0, bg)


def set_slide_bg_fill(slide, color=None, grad=None):
    """Native slide background: solid or linear gradient, never a plate."""
    c_sld = slide._element.find(qn('p:cSld'))
    old = c_sld.find(qn('p:bg'))
    if old is not None:
        c_sld.remove(old)
    bg = etree.Element(qn('p:bg'))
    bg_pr = etree.SubElement(bg, qn('p:bgPr'))
    if grad:
        bg_pr.append(_gradient_xml(grad))
    else:
        rgbv, alpha = parse_css_color(color or 'rgb(255,255,255)', (255, 255, 255))
        solid = etree.SubElement(bg_pr, qn('a:solidFill'))
        clr = etree.SubElement(solid, qn('a:srgbClr'))
        clr.set('val', '%02X%02X%02X' % tuple(rgbv))
        if alpha < 0.999:
            etree.SubElement(clr, qn('a:alpha')).set('val', str(int(alpha * 100000)))
    etree.SubElement(bg_pr, qn('a:effectLst'))
    c_sld.insert(0, bg)


def _css_url(css):
    m = re.search(r'url\((["\']?)(.*?)\1\)', css or '')
    return m.group(2) if m else ''


def _src_to_path(src, page_dir, cache_dir):
    if not src:
        return ''
    if src.startswith('data:'):
        try:
            head, payload = src.split(',', 1)
            raw = base64.b64decode(payload) if ';base64,' in head else \
                urllib.parse.unquote(payload).encode('utf-8')
        except Exception:  # noqa: BLE001
            return ''
        ext = '.png' if 'png' in head else ('.jpg' if 'jpeg' in head or 'jpg' in head else '.png')
        path = os.path.join(cache_dir, 'data-%s%s'
                            % (hashlib.sha1(src.encode()).hexdigest()[:12], ext))
        if not os.path.isfile(path):
            os.makedirs(cache_dir, exist_ok=True)
            open(path, 'wb').write(raw)
        return path
    if src.startswith('file:'):
        path = urllib.parse.unquote(urllib.parse.urlparse(src).path)
        if re.match(r'^/[A-Za-z]:/', path):
            path = path[1:]
    elif os.path.isabs(src):
        path = src
    else:
        path = os.path.join(page_dir, src)
    return path if os.path.isfile(path) else ''


def _svg_size(path):
    head = open(path, encoding='utf-8', errors='ignore').read(4000)
    mw = re.search(r'\bwidth=["\']?([\d.]+)', head)
    mh = re.search(r'\bheight=["\']?([\d.]+)', head)
    if mw and mh:
        return max(16, int(float(mw.group(1)))), max(16, int(float(mh.group(1))))
    mv = re.search(r'viewBox=["\']([\d.\s-]+)["\']', head)
    if mv:
        p = [float(v) for v in mv.group(1).split()]
        if len(p) == 4 and p[2] > 0 and p[3] > 0:
            return max(16, int(p[2])), max(16, int(p[3]))
    return 512, 512


def svg_to_png(path, cache_dir):
    """Rasterize an SVG asset via Chrome with inline SVG (avoids async file:// blank frames)."""
    raw_bytes = open(path, 'rb').read()
    key = hashlib.sha1(b'v2-inline|' + raw_bytes).hexdigest()[:12]
    out = os.path.join(cache_dir, 'svg-%s.png' % key)
    if os.path.isfile(out):
        try:
            with Image.open(out) as im:
                if im.getbbox() is not None:
                    return out
        except Exception:  # noqa: BLE001
            pass
    os.makedirs(cache_dir, exist_ok=True)
    w, h = _svg_size(path)
    min_dim = 256.0
    scale = max(min_dim / max(1.0, min(w, h)), 4.0)
    scale = min(scale, 2048.0 / max(1.0, max(w, h)))
    w, h = max(32, int(round(w * scale))), max(32, int(round(h * scale)))
    svg_txt = raw_bytes.decode('utf-8', errors='ignore')
    svg_txt = re.sub(r'<\?xml[^>]*\?>', '', svg_txt).strip()
    svg_txt = re.sub(r'<!DOCTYPE[^>]*>', '', svg_txt, flags=re.I).strip()
    html_path = os.path.join(cache_dir, 'svg-%s.html' % key)
    open(html_path, 'w', encoding='utf-8').write(
        '<!doctype html><html><head><meta charset="utf-8"><style>'
        'html,body{margin:0;padding:0;width:%dpx;height:%dpx;overflow:hidden;background:transparent}'
        'svg{display:block;width:%dpx;height:%dpx}'
        '</style></head><body>%s</body></html>'
        % (w, h, w, h, svg_txt))
    subprocess.run([_chrome_or_die(), '--headless=new', '--disable-gpu',
                    '--hide-scrollbars', '--allow-file-access-from-files',
                    '--default-background-color=00000000',
                    '--window-size=%d,%d' % (w, h), '--screenshot=' + out,
                    file_url(html_path)],
                   check=True, timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out


def _ensure_pptx_raster(path, cache_dir):
    """Convert formats unsupported by python-pptx (e.g. .webp/.bmp/.tif) to cached PNG."""
    ext = os.path.splitext(path)[1].lower()
    if ext not in ('.webp', '.bmp', '.tif', '.tiff', '.avif'):
        return path
    os.makedirs(cache_dir, exist_ok=True)
    key = hashlib.sha1(open(path, 'rb').read()).hexdigest()[:12]
    out = os.path.join(cache_dir, 'conv-%s.png' % key)
    if not os.path.isfile(out):
        with Image.open(path) as im:
            im.convert('RGBA' if im.mode in ('RGBA', 'LA', 'PA', 'P') else 'RGB').save(out, 'PNG')
    return out


def strip_embedded_fonts(path):
    import zipfile
    path = Path(path)
    with zipfile.ZipFile(path) as source:
        entries = {info.filename: source.read(info.filename) for info in source.infolist()}
    fonts = {name for name in entries if name.startswith('ppt/fonts/')}
    if not fonts:
        return 0, 0
    removed_bytes = sum(len(entries[name]) for name in fonts)
    rels = entries['ppt/_rels/presentation.xml.rels'].decode('utf-8')
    entries['ppt/_rels/presentation.xml.rels'] = re.sub(
        r'<Relationship[^>]*Target="[^"]*fonts/[^"]*"[^>]*/>', '', rels).encode('utf-8')
    presentation = entries['ppt/presentation.xml'].decode('utf-8')
    entries['ppt/presentation.xml'] = re.sub(
        r'<p:embeddedFontLst>.*?</p:embeddedFontLst>', '', presentation, flags=re.S).encode('utf-8')
    for name in fonts:
        entries.pop(name, None)
    tmp = path.with_suffix('.fonts-stripped')
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as target:
        for name, data in entries.items():
            target.writestr(name, data)
    tmp.replace(path)
    return len(fonts), removed_bytes


def optimize_media(path, box_w, box_h, cache_dir):
    box_w, box_h = float(box_w or 0), float(box_h or 0)
    if box_w < 1 or box_h < 1:
        return path
    try:
        with Image.open(path) as probe:
            width, height = probe.size
            alpha = probe.mode in ('RGBA', 'LA', 'PA') or (
                probe.mode == 'P' and 'transparency' in probe.info)
    except (OSError, ValueError):
        return path
    tw, th = max(1, int(round(box_w * 2))), max(1, int(round(box_h * 2)))
    scale = min(1.0, tw / float(width), th / float(height))
    already_jpeg = path.lower().endswith(('.jpg', '.jpeg')) and not alpha
    if scale >= 1.0 and already_jpeg:
        return path
    target_dir = Path(cache_dir) / 'media-opt'
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = hashlib.sha1(('%s|%d|%s|%s' % (path, round(scale, 4), alpha, tw)).encode()).hexdigest()[:10]
    target = target_dir / (Path(path).stem + '-' + stamp + ('.png' if alpha else '.jpg'))
    if not target.exists():
        try:
            with Image.open(path) as image:
                image.load()
                if scale < 1.0:
                    image = image.resize(
                        (max(1, int(round(width * scale))), max(1, int(round(height * scale)))),
                        Image.LANCZOS)
                if alpha:
                    image.convert('RGBA').save(target, 'PNG', optimize=True)
                else:
                    image.convert('RGB').save(target, 'JPEG', quality=88, optimize=True, progressive=True)
        except (OSError, ValueError):
            return path
    before, after = os.path.getsize(path), os.path.getsize(target)
    if after >= before and scale >= 1.0:
        return path
    MEDIA_STATS['count'] += 1
    MEDIA_STATS['before'] += before
    MEDIA_STATS['after'] += after
    return str(target)


def add_picture_item(slide, item, px_per_in, page_dir, cache_dir, issues):
    path = _src_to_path(item.get('src'), page_dir, cache_dir)
    if not path:
        issues.append({'type': 'image-missing', 'sev': 'error',
                       'sel': item.get('src', '')[:60],
                       'detail': '图片路径解析失败；严格模式不会把页面截图当底板'})
        return
    if path.lower().endswith('.svg'):
        path = svg_to_png(path, cache_dir)
    else:
        path = _ensure_pptx_raster(path, cache_dir)
    s = 1.0 / px_per_in
    x, y, w, h = item.get('x', 0), item.get('y', 0), item.get('w', 0), item.get('h', 0)
    if w < 1 or h < 1:
        return
    fit = item.get('of') or 'fill'
    try:
        natural_w, natural_h = Image.open(path).size
    except Exception:  # noqa: BLE001
        issues.append({'type': 'image-unreadable', 'sev': 'error',
                       'sel': os.path.basename(path), 'detail': 'Pillow 读不了这张图'})
        return
    crop_l = crop_r = crop_t = crop_b = 0.0
    if fit == 'contain':
        scale = min(w / float(natural_w), h / float(natural_h))
        bw, bh = natural_w * scale, natural_h * scale
        x += (w - bw) / 2.0
        y += (h - bh) / 2.0
        w, h = bw, bh
    elif fit == 'cover':
        src_ratio = natural_w / float(natural_h or 1)
        box_ratio = w / float(h or 1)
        if src_ratio > box_ratio:
            excess = 1.0 - (box_ratio / src_ratio)
            crop_l = crop_r = excess / 2.0
        else:
            excess = 1.0 - (src_ratio / box_ratio)
            crop_t = crop_b = excess / 2.0
    if MEDIA_OPTIMIZE:
        path = optimize_media(path, w, h, cache_dir)
    try:
        pic = slide.shapes.add_picture(path, Inches(x * s), Inches(y * s),
                                       Inches(w * s), Inches(h * s))
    except Exception as e:  # noqa: BLE001
        issues.append({'type': 'image-embed', 'sev': 'error',
                       'sel': os.path.basename(path), 'detail': str(e)[:80]})
        return
    if crop_l or crop_r or crop_t or crop_b:
        pic.crop_left, pic.crop_right = crop_l, crop_r
        pic.crop_top, pic.crop_bottom = crop_t, crop_b
    _set_picture_opacity(pic, item.get('op') or 1.0)
    if item.get('alt'):
        try:
            pic._element.nvPicPr.cNvPr.set('descr', item['alt'])
        except Exception:  # noqa: BLE001
            pass
    return pic



def rasterize_element(page_html, rid, box, cache_dir, canvas_w, canvas_h):
    """Render one non-native element as a standalone transparent PNG.

    Only the element (and its children) is visible; the page background and
    other modules are stripped, so the PNG is an element asset, not a plate.
    """
    key = hashlib.sha1((hashlib.sha1(page_html.encode()).hexdigest()
                        + '|%s|%s' % (rid, box)).encode()).hexdigest()[:14]
    out = os.path.join(cache_dir, 'raster-%s.png' % key)
    if os.path.isfile(out):
        return out
    os.makedirs(cache_dir, exist_ok=True)
    css = ('<style>html,body{background:transparent!important}'
           '.stage{background:transparent!important;box-shadow:none!important}'
           '.stage *{visibility:hidden!important}'
           '.stage [data-meiyao-rid="%d"],.stage [data-meiyao-rid="%d"] *'
           '{visibility:visible!important}</style>' % (rid, rid))
    tag = ('<script>document.querySelectorAll(".stage *").forEach(function(el,i){'
           'el.setAttribute("data-meiyao-rid",String(i));});</script>')
    html_path = os.path.join(cache_dir, 'raster-%s.html' % key)
    open(html_path, 'w', encoding='utf-8').write(
        page_html.replace('</body>', css + tag + '</body>'))
    full = os.path.join(cache_dir, 'raster-%s.full.png' % key)
    shot('raster', html_path, full, canvas_w, canvas_h, transparent=True)
    im = Image.open(full)
    scale = im.width / float(canvas_w)
    pad = 24
    x = max(0, int((box[0] - pad) * scale))
    y = max(0, int((box[1] - pad) * scale))
    x2 = min(im.width, int((box[0] + box[2] + pad) * scale))
    y2 = min(im.height, int((box[1] + box[3] + pad) * scale))
    im.crop((x, y, x2, y2)).save(out)
    os.remove(full)
    return out


def skip_css(classes):
    names = [c.strip().lstrip('.') for c in (classes or '').split(',') if c.strip()]
    names = [c for c in names if re.match(r'^[A-Za-z0-9_-]+$', c)]
    if not names:
        return ''
    return '<style>%s{display:none!important}</style>' % ','.join('.' + c for c in names)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True, help='folder with the slide html files')
    ap.add_argument('--out', required=True, help='output .pptx path')
    ap.add_argument('--size', default='1600x900', help='CSS canvas, e.g. 1600x900')
    ap.add_argument('--slide-inches', default='', help='Optional exact physical slide size in inches, e.g. 10x5.625')
    ap.add_argument('--mixed-custom-for', default='',
                    help='Controlled sub-build for lite mixed external_slide custom pages: matches target template physical EMU dimensions while enforcing project approvals and shell manifest')
    ap.add_argument('--title', default='')
    ap.add_argument('--author', default='')
    ap.add_argument('--subject', default='')
    ap.add_argument('--keywords', default='')
    ap.add_argument('--language', default='zh-CN')
    ap.add_argument('--keep-build', action='store_true')
    ap.add_argument('--no-cache', action='store_true',
                    help='re-render every plate even if the page is unchanged')
    ap.add_argument('--native-shapes', action='store_true',
                    help='(legacy) turn [data-native-shape] cards/lines into editable shapes')
    ap.add_argument('--legacy-plate', action='store_true',
                    help='debug only: burn the whole page into a plate. '
                         'Never use for delivery; strict mode is the default.')
    ap.add_argument('--editable-report', default='',
                    help='write the per-page editable audit (strict mode) to this path')
    ap.add_argument('--editable-json', default='',
                    help='write the machine-readable editable audit and authorized raster exceptions')
    ap.add_argument('--on-unsupported', choices=['ask', 'degrade', 'raster'], default='ask',
                    help='what to do when an element cannot be native: ask (default), '
                         'degrade, or rasterize that element as a standalone PNG')
    ap.add_argument('--fallback-policy', default='',
                    help='JSON map of element rid / selector / type to "raster" or "degrade"')
    ap.add_argument('--fallback-report', default='',
                    help='write the pending choice list here when --on-unsupported ask')
    ap.add_argument('--jobs', type=int, default=4,
                    help='parallel plate/spec renders (default 3)')
    ap.add_argument('--font-map', default='',
                    help='JSON map of PPTX font faces to fallbacks')
    ap.add_argument('--template', default='',
                    help='existing .pptx used as the base: keeps master / layouts / theme')
    ap.add_argument('--template-lock', default='',
                    help='strict template-lock.json; validates source hash, layout and rendered profile')
    ap.add_argument('--layout', default='',
                    help='layout name in the template (default: Blank or fewest placeholders)')
    ap.add_argument('--keep-placeholders', action='store_true',
                    help='keep the layout placeholders that add_slide copies onto each slide')
    ap.add_argument('--skip-class', default='',
                    help='comma-separated classes to hide from the plate and text extraction; '
                         'use for logos already supplied by the template layout')
    ap.add_argument('--bg', default='',
                    help='replace the page background with this solid color (e.g. FFFFFF)')
    ap.add_argument('--text-source', default='',
                    help='write rendered innerText per page as JSON for verify_text.py')
    ap.add_argument('--verify-text', action='store_true',
                    help='compare rendered innerText with the saved PPTX text')
    ap.add_argument('--embed-fonts', action='store_true',
                    help='keep embedded template fonts; default strips them for generate tasks')
    ap.add_argument('--compress-media', action='store_true',
                    help='optimize generated-deck photos to 2x placed size; ignored for beautify')
    ap.add_argument('--animate', choices=('none', 'executive', 'storytelling', 'minimal', 'morph'),
                    default='none',
                    help='inject native OOXML slide transitions and entrance animations')
    ap.add_argument('--safe-font', action='store_true',
                    help='map all fonts to Microsoft YaHei (微软雅黑) for cross-machine compatibility')
    ap.add_argument('--safe-font-name', default='Microsoft YaHei',
                    help='font family used when --safe-font is enabled (default: Microsoft YaHei)')
    args = ap.parse_args()
    from workflow_state import (require_outline, require_design_entry,
                                require_reference_review)
    outline = require_outline(Path(args.src).resolve().parent, optional=True)
    design_entry = require_design_entry(Path(args.src).resolve().parent, optional=True) or {}
    require_reference_review(Path(args.src).resolve().parent, optional=True)
    if outline and outline.get('content_sha256'):
        from workflow_state import require_preflight
        require_preflight(Path(args.src).resolve().parent)

    global FONT_OVERRIDE, SAFE_FONT, MEDIA_OPTIMIZE, MEDIA_STATS
    SAFE_FONT = args.safe_font_name if args.safe_font else ''
    beautify_task = design_entry.get('task_type') == 'beautify'
    MEDIA_OPTIMIZE = args.compress_media and not beautify_task
    MEDIA_STATS = {'count': 0, 'before': 0, 'after': 0}
    if args.compress_media and beautify_task:
        print('美化任务保留原始图片像素，已忽略 --compress-media。')
    if args.font_map:
        FONT_OVERRIDE = json.loads(open(args.font_map, encoding='utf-8').read())

    w, h = [int(v) for v in args.size.lower().split('x')]
    src = os.path.abspath(args.src)
    pages = sorted(glob.glob(os.path.join(src, '*.html')))
    pages = [p for p in pages if '_build' not in p]
    if not pages:
        sys.exit('no .html slides in ' + src)

    selection_path = os.path.join(os.path.dirname(src), 'template-selection.json')
    selection_mode = ''
    if os.path.exists(selection_path):
        selection_mode = json.load(open(selection_path, encoding='utf-8')).get('mode', '')
    mixed_target_prs = None
    if args.mixed_custom_for:
        if not os.path.isfile(args.mixed_custom_for):
            sys.exit('--mixed-custom-for 目标模板不存在：' + args.mixed_custom_for)
        # Controlled sub-build: verify every HTML in --src is declared in build/shells/manifest.json as custom
        manifest_path = os.path.join(os.path.dirname(src), 'build', 'shells', 'manifest.json')
        if not os.path.isfile(manifest_path):
            sys.exit('受控混编定制页构建缺少 build/shells/manifest.json；请先运行 prep 与 compose')
        manifest_data = json.load(open(manifest_path, encoding='utf-8'))
        allowed_outputs = {
            os.path.abspath(os.path.join(os.path.dirname(src), e.get('output_rel', '')))
            for e in (manifest_data.get('entries') or [])
            if e.get('template_custom')
        }
        for page in pages:
            if os.path.abspath(page) not in allowed_outputs:
                sys.exit('受控混编定制页未在 build/shells/manifest.json 中登记为 template_custom：' + page)
        mixed_target_prs = Presentation(args.mixed_custom_for)
    elif selection_mode == 'template' and not args.template:
        sys.exit('当前项目已选择严格模板，但构建未指定 --template；必须传入同一模板文件，禁止生成默认版式')

    build = os.path.join(src, '_build')
    cache = os.path.join(src, '_cache')
    os.makedirs(cache, exist_ok=True)
    plate, spec = os.path.join(build, 'plate'), os.path.join(build, 'spec')
    for d in (plate, spec):
        if os.path.isdir(d):
            shutil.rmtree(d)
        os.makedirs(d)

    strict_template = False
    template_lock = None
    if args.template and (args.template_lock or selection_mode == 'template'):
        lock_path = args.template_lock or os.path.join(os.path.dirname(src), 'template', 'template-lock.json')
        if not os.path.isfile(lock_path):
            sys.exit('严格模板模式缺少 template-lock.json；先运行 pptx_template.py')
        template_lock = json.load(open(lock_path, encoding='utf-8'))
        source_hash = hashlib.sha256(open(args.template, 'rb').read()).hexdigest()
        if template_lock.get('source_sha256') != source_hash:
            sys.exit('模板文件与 template-lock.json 的 SHA256 不一致')
        wanted = template_lock.get('recommended_layout') or args.layout
        if args.layout and args.layout != wanted:
            sys.exit('严格模板模式必须使用锁定版式「%s」，不能改成「%s」' % (wanted, args.layout))
        args.layout = wanted
        css_path = os.path.join(src, 'style.css')
        if not os.path.isfile(css_path) or 'template-profile: strict' not in open(css_path, encoding='utf-8').read():
            sys.exit('严格模板模式缺少 template.css 标记；请用 render_plan.py --template 重渲染')
        map_path = os.path.join(os.path.dirname(src), 'template', 'page-map.json')
        if not os.path.isfile(map_path):
            sys.exit('严格模板模式缺少 template/page-map.json；先运行 map_template_pages.py')
        page_map = json.load(open(map_path, encoding='utf-8'))
        if page_map.get('status') != 'mapped' or page_map.get('template_sha256') != template_lock.get('source_sha256'):
            sys.exit('模板逐页映射未完成或与模板锁不一致')
        custom_plan_nos = {
            row.get('page_no') for row in page_map.get('pages') or []
            if row.get('status') == 'template-custom'
        }
        for page in pages:
            html = open(page, encoding='utf-8').read()
            if ('name="template-profile"' not in html
                    or template_lock.get('source_sha256', '') not in html):
                sys.exit('严格模板页面缺少 profile 标记：' + page)
            if 'data-template-custom="true"' in html:
                m_no = re.search(r'data-plan-no="(\d+)"', html)
                if not m_no or int(m_no.group(1)) not in custom_plan_nos:
                    sys.exit('严格模板页面声明了 data-template-custom="true"，但未在 page-map.json 中登记为 template-custom：' + page)
                continue
            if 'data-template-slide=' not in html or 'data-template-slot=' not in html:
                sys.exit('严格模板页面缺少逐页骨架标记：' + page)
        strict_template = True

    if args.template:
        prs = Presentation(args.template)
        ratio = float(prs.slide_width) / float(prs.slide_height or 1)
        if abs(ratio - float(w) / float(h)) > 0.01:
            sys.exit('模板比例 %.3f 与画布 %dx%d 不一致；用 --size 匹配模板（例如 1440x1080）'
                     % (ratio, w, h))
        strip_slides(prs)
        blank = pick_layout(prs, args.layout)
        removed = unblock_layout(blank, prs.slide_width, prs.slide_height)
        if removed:
            print('removed full-bleed layout blocker: %s' % ' / '.join(removed))
        print('template %s · layout「%s」· %.2f×%.2f in'
              % (os.path.basename(args.template), blank.name,
                 prs.slide_width / 914400.0, prs.slide_height / 914400.0))
        if strict_template:
            print('strict template lock verified · source sha256 %s' % template_lock['source_sha256'][:12])
    elif mixed_target_prs is not None:
        prs = Presentation()
        prs.slide_width = mixed_target_prs.slide_width
        prs.slide_height = mixed_target_prs.slide_height
        ratio = float(prs.slide_width) / float(prs.slide_height or 1)
        if abs(ratio - float(w) / float(h)) > 0.01:
            sys.exit('混编目标模板比例 %.3f 与画布 %dx%d 不一致；请用 --size 匹配目标模板'
                     % (ratio, w, h))
        blank = prs.slide_layouts[6]
        print('mixed custom sub-build for %s · exact physical %.3f×%.3f in (%d×%d EMU)'
              % (os.path.basename(args.mixed_custom_for),
                 prs.slide_width / 914400.0, prs.slide_height / 914400.0,
                 prs.slide_width, prs.slide_height))
    else:
        prs = Presentation()
        if args.slide_inches.strip():
            sw, sh = [float(v) for v in args.slide_inches.lower().split('x')]
            prs.slide_width = Inches(sw)
            prs.slide_height = Inches(sh)
        else:
            slide_w_in = 13.333333
            prs.slide_width = Inches(slide_w_in)
            prs.slide_height = Inches(h / (w / slide_w_in))
        blank = prs.slide_layouts[6]
    px_per_in = w / (prs.slide_width / 914400.0)
    total = 0

    policy = {}
    if args.fallback_policy:
        try:
            policy = json.load(open(args.fallback_policy, encoding='utf-8'))
        except Exception as e:  # noqa: BLE001
            sys.exit('fallback policy 读取失败：%s' % e)

    # copies live in a subfolder: keep relative css/font/img paths working
    from platform_compat import file_base_href
    base_tag = '<base href="%s">' % file_base_href(src)

    def prepare(i, page, raster_items=()):
        name = os.path.splitext(os.path.basename(page))[0]
        html = open(page).read()
        if '<base ' not in html:
            html = re.sub(r'(<head[^>]*>)', r'\1' + base_tag, html, count=1)
        natives = native_of(html)
        hide = HIDE_NATIVE if natives else ''
        skip = skip_css(args.skip_class)
        bg = ('<style>html,body,.stage{background:#%s!important}</style>'
              % args.bg.lstrip('#')) if args.bg else ''
        raster_ids = sorted({int(it['rid']) for it in raster_items if it.get('rid', -1) >= 0})
        raster_js = '<script>var RASTER_IDS=%s;</script>' % json.dumps(raster_ids)
        spec_html = os.path.join(spec, name + '.html')
        open(spec_html, 'w').write(html.replace(
            '</body>', hide + skip + raster_js + SPEC_JS + '</body>'))

        # a page is re-rendered only when its html or any linked stylesheet changed
        key = hashlib.sha1(CACHE_VERSION.encode())
        key.update(html.encode())
        key.update((args.skip_class + '|' + args.bg + '|'
                    + ('legacy' if args.legacy_plate else 'strict')
                    + '|' + ','.join(map(str, raster_ids))).encode())
        for link in re.findall(r'<link[^>]+href="([^"]+\.css)"', html):
            css = os.path.join(src, link)
            if os.path.isfile(css):
                key.update(open(css, 'rb').read())
        stamp = key.hexdigest()[:16]
        ext = 'jpg' if args.legacy_plate else 'png'
        plate_path = os.path.join(cache, '%s-%s.%s' % (name, stamp, ext))
        cached_spec = os.path.join(cache, '%s-%s.json' % (name, stamp))
        hit = (not args.no_cache and os.path.isfile(cached_spec)
               and os.path.isfile(plate_path))
        if hit:
            raw = json.load(open(cached_spec))
            hit = isinstance(raw, dict) and 'page_text' in raw

        plate_html = os.path.join(plate, name + '.html')
        if args.legacy_plate:
            open(plate_html, 'w').write(html.replace(
                '</body>', hide + skip + bg + (HIDE_SHAPES if args.native_shapes else '')
                + TEXTLESS + '</body>'))
        else:
            open(plate_html, 'w').write(html.replace(
                '</body>', hide + skip + bg + STRICT_PLATE + TEXTLESS + '</body>'))
        if hit:
            print('%s  boxes=%d  native=%d  (cached)' % (
                name, len(raw.get('texts', raw) if isinstance(raw, dict) else raw), len(natives)))
        else:
            png = os.path.join(plate, name + '.png')
            shot(name, plate_html, png, w, h, transparent=not args.legacy_plate)
            if args.legacy_plate:
                Image.open(png).convert('RGB').save(plate_path, quality=92, optimize=True)
            else:
                shutil.copyfile(png, plate_path)
            raw = spec_of(spec_html)
            json.dump(raw, open(cached_spec, 'w'), ensure_ascii=False)
            print('%s  boxes=%d  native=%d' % (
                name, len(raw.get('texts', []) if isinstance(raw, dict) else raw), len(natives)))
        if isinstance(raw, dict):
            items = raw.get('texts') or []
            shapes = (raw.get('shapes') or []) if args.native_shapes else []
        else:
            items = raw
            shapes = []
        rasters = []
        if raster_items:
            for it in raster_items:
                try:
                    png = rasterize_element(html, int(it['rid']), it['box'],
                                            os.path.join(cache, 'assets'), w, h)
                except Exception as e:  # noqa: BLE001
                    issues = raw.setdefault('issues', []) if isinstance(raw, dict) else []
                    issues.append({'type': 'raster-failed', 'sev': 'error',
                                   'sel': it.get('sel', ''), 'detail': str(e)[:120]})
                    continue
                rasters.append({'png': png, 'rid': int(it['rid']),
                                'box': it['box'], 'z': int(it['rid'])})
        bg_info = (raw.get('bg') or {}) if isinstance(raw, dict) else {}
        has_plate = True
        if not args.legacy_plate:
            has_plate = ((bg_info.get('image') or 'none') != 'none'
                         or int(bg_info.get('elements') or 0) > 0)
        return {'jpg': plate_path, 'plate': plate_path, 'has_plate': has_plate,
                'rasters': rasters,
                'natives': natives, 'items': items, 'shapes': shapes,
                'auto_shapes': (raw.get('auto_shapes') or []) if isinstance(raw, dict) else [],
                'imgs': (raw.get('imgs') or []) if isinstance(raw, dict) else [],
                'bg': (raw.get('bg') or {}) if isinstance(raw, dict) else {},
                'issues': (raw.get('issues') or []) if isinstance(raw, dict) else [],
                'warnings': (raw.get('warnings') or []) if isinstance(raw, dict) else [],
                'page_dir': os.path.dirname(page),
                'note': notes_of(page), 'page': os.path.basename(page),
                'text': raw.get('page_text', '') if isinstance(raw, dict) else ''}

    def run_prepare(raster_map=None):
        raster_map = raster_map or {}
        jobs = [(i, page, raster_map.get(os.path.basename(page), []))
                for i, page in enumerate(pages, 1)]
        if args.jobs > 1:
            with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
                return list(pool.map(lambda ip: prepare(*ip), jobs))
        return [prepare(*ip) for ip in jobs]

    strict = not args.legacy_plate
    prepared = run_prepare()

    def decide(it):
        for key in (str(it.get('rid')), it.get('sel'), it.get('type'), '*'):
            if key in policy:
                v = policy[key]
                return v if v in ('raster', 'degrade') else None
        return None if args.on_unsupported == 'ask' else args.on_unsupported

    if strict:
        pending = []
        for p in prepared:
            for it in p['issues']:
                if it['type'] not in UNSUPPORTED_TYPES:
                    continue
                if not decide(it):
                    pending.append((p['page'], it))
        if pending:
            lines = ['# 需要选择：无法原生还原的元素', '',
                     '这些元素不能 1:1 转成 PowerPoint 原生对象。请逐项选择：',
                     '- `raster`：把该元素单独导出为透明 PNG（外观保留，但这一块不可再改字/改色）',
                     '- `degrade`：保持可编辑，接受降级（纯色/直角/去掉效果）', '',
                     '| 页 | rid | 类型 | 元素 | 内容 |', '| --- | --- | --- | --- | --- |']
            template = {}
            for page, it in pending:
                lines.append('| %s | %s | %s | `%s` | %s |' % (
                    page, it.get('rid'), it.get('type'), it.get('sel'),
                    it.get('text', '')[:20]))
                key = str(it.get('rid')) if int(it.get('rid', -1)) >= 0 else it.get('sel', '')
                template.setdefault(key, '')
            lines += ['', '同类可一次答复：JSON 里也可以用类型键，例如 `"rounded-image": "degrade"`、'
                          '`"inline-svg": "raster"`、`"*": "degrade"`。']
            report = args.fallback_report or os.path.splitext(os.path.abspath(args.out))[0] + '.fallback.md'
            os.makedirs(os.path.dirname(os.path.abspath(report)) or '.', exist_ok=True)
            open(report, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
            json_path = os.path.splitext(report)[0] + '.json'
            json.dump(template, open(json_path, 'w', encoding='utf-8'),
                      ensure_ascii=False, indent=1)
            print('\n有 %d 处无法原生还原，需要用户选择 PNG 还是降级：' % len(pending))
            for page, it in pending:
                print('  %s [%s] %s %s' % (page, it.get('type'), it.get('sel'),
                                           it.get('detail', '')))
            print('选择后写入 %s（值：raster / degrade），用 --fallback-policy 重跑。' % json_path)
            sys.exit(2)

        raster_map = {}
        for p in prepared:
            items = [it for it in p['issues']
                     if it['type'] in UNSUPPORTED_TYPES and decide(it) == 'raster']
            if items:
                raster_map[p['page']] = items
        if raster_map:
            prepared = run_prepare(raster_map)

    audit = []
    hard = []
    for p in prepared:
        if strict:
            for it in p['issues']:
                if it.get('sev') == 'error' and it['type'] not in UNSUPPORTED_TYPES:
                    hard.append((p['page'], it))
        audit.append({'page': p['page'],
                      'texts': len(p['items']),
                      'shapes': len(p['auto_shapes']) if strict else len(p['shapes']),
                      'pictures': (len(p['imgs']) + len(p.get('rasters') or [])) if strict else 1,
                      'rasters': len(p.get('rasters') or []),
                      'natives': len(p['natives']),
                      'raster_items': p.get('rasters') or [],
                      'issues': p.get('issues') or [],
                      'warnings': p.get('warnings') or []})
    if hard:
        print('\n严格可编辑构建被拒绝（不会生成带底板色块的 PPT）：')
        for page, it in hard:
            print('  %s  [%s] %s %s' % (page, it.get('type'), it.get('sel'),
                                       it.get('detail', '')))
        print('修正 HTML 或用独立 <img> 承载真实图片后重跑；不要用 --legacy-plate 绕过交付要求。')
        sys.exit(1)

    pending_jumps = []
    for p in prepared:
        s = prs.slides.add_slide(blank)
        if not args.keep_placeholders:
            clear_placeholders(s)
        if strict:
            bg = p.get('bg') or {}
            bg_color = bg.get('color') or 'rgb(255,255,255)'
            if args.bg:
                bg_color = '#' + args.bg.lstrip('#')
            set_slide_bg_fill(s, color=bg_color)
            if p.get('has_plate'):
                # background plate only: page background / grid / glow / texture.
                # Content modules are native shapes and never enter this image.
                if args.template:
                    set_slide_bg_picture(s, p['plate'])
                else:
                    pic = s.shapes.add_picture(p['plate'], 0, 0, width=prs.slide_width,
                                               height=prs.slide_height)
                    mark_decorative(pic)
            layers = [('img', it) for it in p['imgs']] + \
                     [('shape', it) for it in p['auto_shapes']] + \
                     [('raster', it) for it in (p.get('rasters') or [])]
            layers.sort(key=lambda kv: kv[1].get('z', 0))
            for kind, it in layers:
                if kind == 'img':
                    add_picture_item(s, it, px_per_in, p['page_dir'],
                                     os.path.join(cache, 'assets'), p['issues'])
                elif kind == 'raster':
                    box = it['box']
                    pad = 24
                    add_picture_item(s, {'src': it['png'],
                                         'x': max(0, box[0] - pad),
                                         'y': max(0, box[1] - pad),
                                         'w': box[2] + pad * 2,
                                         'h': box[3] + pad * 2,
                                         'of': 'fill', 'op': 1}, px_per_in,
                                     p['page_dir'], os.path.join(cache, 'assets'),
                                     p['issues'])
                else:
                    sh = add_native_shape(s, it, px_per_in)
                    if sh is not None and it.get('jump'):
                        pending_jumps.append((sh, it['jump']))
        else:
            if args.template:
                # background picture stays under master/layout shapes (logo, footer)
                set_slide_bg_picture(s, p['jpg'])
            else:
                pic = s.shapes.add_picture(p['jpg'], 0, 0, width=prs.slide_width,
                                           height=prs.slide_height)
                mark_decorative(pic)
            for shp in p['shapes']:
                sh = add_native_shape(s, shp, px_per_in)
                if sh is not None and shp.get('jump'):
                    pending_jumps.append((sh, shp['jump']))
        for obj in p['natives']:
            add_native(s, obj, px_per_in, page_dir=p['page_dir'],
                       cache_dir=os.path.join(cache, 'assets'))
        for item in p['items']:
            tb = add_text(s, item, px_per_in, w)
            if tb is not None and item.get('jump'):
                pending_jumps.append((tb, item['jump']))
        if p['note']:
            s.notes_slide.notes_text_frame.text = p['note']
        total += len(p['items'])

    for sh, target in pending_jumps:
        _attach_slide_jump(sh, target, prs)

    if strict:
        for p in prepared:
            for it in p['issues']:
                if it.get('sev') == 'error' and it['type'] not in UNSUPPORTED_TYPES:
                    hard.append((p['page'], it))

    if hard:
        print('\n严格可编辑构建被拒绝：')
        for page, it in hard:
            print('  %s  [%s] %s %s' % (page, it.get('type'), it.get('sel'),
                                       it.get('detail', '')))
        sys.exit(1)

    if args.title:
        prs.core_properties.title = args.title
    if args.author:
        prs.core_properties.author = args.author
    if args.subject:
        prs.core_properties.subject = args.subject
    kw = [k for k in (args.keywords.split(',') if args.keywords else []) if k.strip()]
    kw.append('native-editable' if strict else 'legacy-plate')
    prs.core_properties.keywords = ','.join(kw)
    prs.core_properties.language = args.language
    prs.save(os.path.abspath(args.out))
    if not args.embed_fonts and not beautify_task:
        parts, removed = strip_embedded_fonts(os.path.abspath(args.out))
        if parts:
            print('已移除嵌入字体 %d 个（%.1f MB）；需要随文件分发字体时用 --embed-fonts'
                  % (parts, removed / 1048576.0))
    if MEDIA_STATS['count']:
        print('媒体优化：%d 张，%.1f MB → %.1f MB'
              % (MEDIA_STATS['count'], MEDIA_STATS['before'] / 1048576.0,
                 MEDIA_STATS['after'] / 1048576.0))
    print('saved %s  (%d slides, %d editable boxes, %s)'
          % (args.out, len(pages), total,
             'native-editable' if strict else 'LEGACY PLATE'))
    if args.editable_report:
        out_md = os.path.abspath(args.editable_report)
        parent = os.path.dirname(out_md)
        if parent:
            os.makedirs(parent, exist_ok=True)
        lines = ['# 可编辑构建报告', '',
                 '模式：%s' % ('native-editable（默认；授权栅格化例外逐项记录）'
                                if strict else 'legacy plate（仅调试）'),
                 '', '| 页 | 文本 | 原生形状 | 图片 | 转图 | 表格/图表 | 警告 |',
                 '| --- | --- | --- | --- | --- | --- | --- |']
        for a in audit:
            lines.append('| %s | %d | %d | %d | %d | %d | %d |' % (
                a['page'], a['texts'], a['shapes'], a['pictures'],
                a.get('rasters', 0), a['natives'], len(a['warnings'])))
        warns = [(a['page'], w) for a in audit for w in ((a['warnings'] or []) + (a['issues'] or []))]
        if warns:
            lines += ['', '## 已降级 / 已处理', '']
            for page, w in warns:
                lines.append('- %s `%s` %s：%s' % (page, w.get('sel'), w.get('type'),
                                                  w.get('detail', '')))
        lines += ['', '底图策略：底图只含页面背景层（渐变、网格、光效、纹理、满版照片）；内容模块的卡片/色块/线条/表格/图表/文字均为独立原生对象，真实图片为独立素材；"转图"列仅包含用户明确授权的栅格化例外，必须在交付说明中逐项列出。内容模块禁止标 data-bg。', '']
        open(out_md, 'w', encoding='utf-8').write('\n'.join(lines))
        print('editable report -> %s' % out_md)
    if args.editable_json:
        out_json = os.path.abspath(args.editable_json)
        parent = os.path.dirname(out_json)
        if parent:
            os.makedirs(parent, exist_ok=True)
        json.dump({'mode': 'native-editable' if strict else 'legacy-plate',
                   'pages': audit}, open(out_json, 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=2)
        print('editable json -> %s' % out_json)
    if args.text_source:
        out_ts = os.path.abspath(args.text_source)
        parent = os.path.dirname(out_ts)
        if parent:
            os.makedirs(parent, exist_ok=True)
        json.dump({'canvas': [w, h],
                   'pages': [{'source': p['page'], 'text': p['text']} for p in prepared]},
                  open(out_ts, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('text source -> %s' % out_ts)
    if args.animate and args.animate != 'none':
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import add_animations
        anim_map = [p.get('spec', {}).get('anim_zones') or [] for p in prepared]
        add_animations.apply_preset(os.path.abspath(args.out), preset=args.animate, anim_map=anim_map)
    if args.verify_text:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import verify_text
        pages = [{'no': i, 'source': p['page'], 'text': p['text']}
                 for i, p in enumerate(prepared, 1)]
        report = os.path.splitext(os.path.abspath(args.out))[0] + '.text-verify.md'
        rc = verify_text.verify(os.path.abspath(args.out), pages, out=report, strict=True)
        if rc:
            sys.exit(rc)
    if not args.keep_build:
        shutil.rmtree(build, ignore_errors=True)


if __name__ == '__main__':
    main()
