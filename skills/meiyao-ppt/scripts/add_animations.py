#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Built-in OOXML slide transition & semantic entrance animation injector for meiyao-ppt.

Usage:
    python3 add_animations.py deck.pptx --preset executive|storytelling|minimal
"""
import argparse
from lxml import etree
from pptx import Presentation

P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
P159_NS = "http://schemas.microsoft.com/office/powerpoint/2015/09/main"
EMU_PER_PX = 7620.0


def _p(tag, **attrib):
    return etree.Element(f"{{{P_NS}}}{tag}", **attrib)


def add_transition(slide, kind="fade", spd="med", direction="l"):
    sld = slide._element
    for old in list(sld.findall(f"{{{P_NS}}}transition")):
        sld.remove(old)
    for old_mc in list(sld.findall(f"{{{MC_NS}}}AlternateContent")):
        if old_mc.find(f".//{{{P159_NS}}}morph") is not None:
            sld.remove(old_mc)
    if kind == "morph":
        mc = etree.Element(f"{{{MC_NS}}}AlternateContent", nsmap={"mc": MC_NS})
        choice = etree.SubElement(mc, f"{{{MC_NS}}}Choice", {"Requires": "p159"}, nsmap={"p159": P159_NS})
        t_morph = _p("transition", spd=spd)
        t_morph.append(etree.Element(f"{{{P159_NS}}}morph", option="byObject"))
        choice.append(t_morph)
        fb = etree.SubElement(mc, f"{{{MC_NS}}}Fallback")
        t_fb = _p("transition", spd=spd)
        t_fb.append(_p("fade"))
        fb.append(t_fb)
        node = mc
    else:
        trans = _p("transition", spd=spd)
        if kind == "push":
            trans.append(_p("push", dir=direction))
        elif kind == "wipe":
            trans.append(_p("wipe", dir=direction))
        else:
            trans.append(_p("fade"))
        node = trans
    idx = len(sld)
    for i, child in enumerate(sld):
        if etree.QName(child).localname in ("timing", "extLst"):
            idx = i
            break
    sld.insert(idx, node)


def _fade_par(spid, next_id, node_type="clickEffect", dur="420"):
    par = _p("par")
    cTn = _p(
        "cTn",
        id=str(next_id()),
        presetID="10",
        presetClass="entr",
        presetSubtype="0",
        fill="hold",
        nodeType=node_type,
    )
    st = _p("stCondLst")
    st.append(_p("cond", delay="0"))
    cTn.append(st)
    child = _p("childTnLst")

    s = _p("set")
    cb = _p("cBhvr")
    sctn = _p("cTn", id=str(next_id()), dur="1", fill="hold")
    sst = _p("stCondLst")
    sst.append(_p("cond", delay="0"))
    sctn.append(sst)
    cb.append(sctn)
    tgt = _p("tgtEl")
    tgt.append(_p("spTgt", spid=str(spid)))
    cb.append(tgt)
    al = _p("attrNameLst")
    an = _p("attrName")
    an.text = "style.visibility"
    al.append(an)
    cb.append(al)
    s.append(cb)
    to = _p("to")
    to.append(_p("strVal", val="visible"))
    s.append(to)
    child.append(s)

    eff = _p("animEffect", transition="in", filter="fade")
    ecb = _p("cBhvr")
    ectn = _p("cTn", id=str(next_id()), dur=str(dur))
    ecb.append(ectn)
    etgt = _p("tgtEl")
    etgt.append(_p("spTgt", spid=str(spid)))
    ecb.append(etgt)
    eff.append(ecb)
    child.append(eff)

    cTn.append(child)
    par.append(cTn)
    return par


def _add_timing(slide, groups):
    non_empty = [g for g in groups if g.get("spids")]
    if not non_empty:
        return
    sld = slide._element
    if sld.find(f".//{{{P_NS}}}video") is not None:
        return
    for old in sld.findall(f"{{{P_NS}}}timing"):
        sld.remove(old)
    counter = [0]

    def next_id():
        counter[0] += 1
        return counter[0]

    timing = _p("timing")
    tnLst = _p("tnLst")
    root_par = _p("par")
    root_cTn = _p("cTn", id=str(next_id()), dur="indefinite", restart="never", nodeType="tmRoot")
    root_child = _p("childTnLst")
    seq = _p("seq", concurrent="1", nextAc="seek")
    seq_cTn = _p("cTn", id=str(next_id()), dur="indefinite", nodeType="mainSeq")
    seq_child = _p("childTnLst")

    for g in non_empty:
        auto = bool(g.get("auto", False))
        dur = str(g.get("dur", 420))
        delay = str(g.get("delay", 0))
        outer = _p("par")
        octn = _p("cTn", id=str(next_id()), fill="hold")
        ost = _p("stCondLst")
        ost.append(_p("cond", delay="0" if auto else "indefinite"))
        octn.append(ost)
        ochild = _p("childTnLst")

        inner = _p("par")
        ictn = _p("cTn", id=str(next_id()), fill="hold")
        ist = _p("stCondLst")
        ist.append(_p("cond", delay=delay if auto else "0"))
        ictn.append(ist)
        ichild = _p("childTnLst")

        for i, spid in enumerate(g["spids"]):
            ntype = ("afterEffect" if auto else "clickEffect") if i == 0 else "withEffect"
            ichild.append(_fade_par(spid, next_id, node_type=ntype, dur=dur))

        ictn.append(ichild)
        inner.append(ictn)
        ochild.append(inner)
        octn.append(ochild)
        outer.append(octn)
        seq_child.append(outer)

    seq_cTn.append(seq_child)
    seq.append(seq_cTn)
    for tag, evt in (("prevCondLst", "onPrev"), ("nextCondLst", "onNext")):
        lst = _p(tag)
        c = _p("cond", evt=evt, delay="0")
        t = _p("tgtEl")
        t.append(_p("sldTgt"))
        c.append(t)
        lst.append(c)
        seq.append(lst)

    root_child.append(seq)
    root_cTn.append(root_child)
    root_par.append(root_cTn)
    tnLst.append(root_par)
    timing.append(tnLst)
    idx = len(sld)
    for i, child in enumerate(sld):
        if etree.QName(child).localname == "extLst":
            idx = i
            break
    sld.insert(idx, timing)


def _auto_groups(slide, is_cover_or_closing=False):
    """Group body shapes into 2-3 clean spatial reading-order bands."""
    left_ids, right_ids = [], []
    for sh in slide.shapes:
        cx = (sh.left + sh.width / 2.0) / EMU_PER_PX
        cy = (sh.top + sh.height / 2.0) / EMU_PER_PX
        w = sh.width / EMU_PER_PX
        h = sh.height / EMU_PER_PX
        if w > 1550 and h > 850:
            continue
        if not is_cover_or_closing and (cy < 165 or cy > 840):
            continue
        if cx < 780:
            left_ids.append(sh.shape_id)
        else:
            right_ids.append(sh.shape_id)
    if is_cover_or_closing:
        return [{"auto": True, "delay": 120, "dur": 480, "spids": left_ids + right_ids}]
    groups = []
    if left_ids:
        groups.append({"auto": False, "dur": 420, "spids": left_ids})
    if right_ids:
        groups.append({"auto": False, "dur": 420, "spids": right_ids})
    return groups


def _groups_from_zones(slide, zones):
    """Map slide shapes into explicit HTML `data-anim="auto|1|2|3"` step groups."""
    buckets = {}
    seen = set()
    # Sort smaller zones first so nested elements match the tightest data-anim container
    ordered_zones = sorted(zones, key=lambda z: (z['rect'][2] * z['rect'][3]))
    for sh in slide.shapes:
        cx = (sh.left + sh.width / 2.0) / EMU_PER_PX
        cy = (sh.top + sh.height / 2.0) / EMU_PER_PX
        w = sh.width / EMU_PER_PX
        h = sh.height / EMU_PER_PX
        if w > 1550 and h > 850:
            continue
        for z in ordered_zones:
            x, y, zw, zh = z['rect']
            if x - 4 <= cx <= x + zw + 4 and y - 4 <= cy <= y + zh + 4:
                step = str(z.get('step') or '').strip().lower()
                if step and sh.shape_id not in seen:
                    buckets.setdefault(step, []).append(sh.shape_id)
                    seen.add(sh.shape_id)
                break
    groups = []
    if 'auto' in buckets:
        groups.append({"auto": True, "delay": 120, "dur": 450, "spids": buckets.pop('auto')})
    def _sort_key(k):
        return (0, int(k)) if k.isdigit() else (1, k)
    for k in sorted(buckets.keys(), key=_sort_key):
        groups.append({"auto": False, "dur": 420, "spids": buckets[k]})
    return groups


def apply_preset(pptx_path, preset="executive", anim_map=None):
    prs = Presentation(pptx_path)
    total = len(prs.slides)
    for idx, slide in enumerate(prs.slides, start=1):
        is_edge = idx == 1 or idx == total
        zones = (anim_map[idx - 1] if anim_map and idx - 1 < len(anim_map) else []) or []
        if preset == "minimal":
            add_transition(slide, kind="fade", spd="med")
        elif preset == "morph":
            add_transition(slide, kind="morph", spd="med")
        elif preset == "storytelling":
            kind = "fade" if is_edge or idx % 2 == 0 else "push"
            spd = "slow" if is_edge else "med"
            add_transition(slide, kind=kind, spd=spd)
            groups = _groups_from_zones(slide, zones) if zones else _auto_groups(slide, is_cover_or_closing=is_edge)
            _add_timing(slide, groups)
        else:  # executive
            add_transition(slide, kind="fade", spd="med")
            groups = _groups_from_zones(slide, zones) if zones else _auto_groups(slide, is_cover_or_closing=is_edge)
            _add_timing(slide, groups)
    prs.save(pptx_path)
    print(f"animations applied ({preset}) -> {pptx_path} ({total} slides)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("pptx")
    ap.add_argument("--preset", choices=("executive", "storytelling", "minimal", "morph"), default="executive")
    args = ap.parse_args()
    apply_preset(args.pptx, preset=args.preset)
