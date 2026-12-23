"""Export human-approved, arbitrary labels to a separate EAF document."""
from pathlib import Path
import re
import xml.etree.ElementTree as ET


def export_eaf(template, out, rows, prefix="T"):
    template, out = Path(template), Path(out)
    if template.resolve() == out.resolve() or out.exists():
        raise ValueError("Choose a new output file; originals are never overwritten.")
    if not prefix or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", prefix):
        raise ValueError("Invalid tier prefix.")
    tree = ET.parse(template)
    root = tree.getroot()
    order = root.find("TIME_ORDER")
    if root.tag != "ANNOTATION_DOCUMENT" or order is None:
        raise ValueError("Expected standard non-namespaced EAF with TIME_ORDER.")
    tiers = {t.get("TIER_ID"):t for t in root.findall("TIER")}
    base = tiers.get(prefix+"1")
    if base is None or base.get("PARENT_REF"):
        raise ValueError(f"Template must have an independent {prefix}1 tier.")
    typ = next((t for t in root.findall("LINGUISTIC_TYPE")
                if t.get("LINGUISTIC_TYPE_ID")==base.get("LINGUISTIC_TYPE_REF")),None)
    if typ is None or typ.get("TIME_ALIGNABLE","false")!="true":
        raise ValueError("Template tier must be time-alignable.")
    cvref = typ.get("CONTROLLED_VOCABULARY_REF")
    cv_map = {}
    if cvref:
        cv = next((c for c in root.findall("CONTROLLED_VOCABULARY") if c.get("CV_ID")==cvref), None)
        if cv is None or cv.get("EXT_REF"):
            raise ValueError("Use a local controlled vocabulary.")
        for e in cv.findall("CV_ENTRY_ML"):
            for v in e.findall("CVE_VALUE"):
                if v.text:
                    cv_map[v.text.strip()] = e.get("CVE_ID")
        for e in cv.findall("CV_ENTRY"):
            if e.text:
                cv_map[e.text.strip()] = e.get("CVE_ID")
    ids = {x.get("TIME_SLOT_ID") for x in order.findall("TIME_SLOT")}
    aids = {x.get("ANNOTATION_ID") for x in root.iter() if x.get("ANNOTATION_ID")}
    slots = {int(x.get("TIME_VALUE")):x.get("TIME_SLOT_ID") for x in order.findall("TIME_SLOT") if x.get("TIME_VALUE","").isdigit()}
    seq_ts = max([int(i[2:]) for i in ids if i and re.fullmatch(r"ts\d+",i)] or [0])
    seq_a = max([int(i[1:]) for i in aids if i and re.fullmatch(r"a\d+",i)] or [0])
    def slot(t):
        nonlocal seq_ts
        if t not in slots:
            seq_ts += 1
            sid = f"ts{seq_ts}"
            slots[t] = sid
            ET.SubElement(order,"TIME_SLOT",TIME_SLOT_ID=sid,TIME_VALUE=str(t))
        return slots[t]
    kept = sorted((r for r in rows if r["status"]!="EXCLUDE"),key=lambda r:(int(r["start_ms"]),int(r["track_id"])))
    count = 0
    for i,r in enumerate(kept,1):
        name = f"{prefix}{i}"
        tier = tiers.get(name)
        if tier is None:
            tier = ET.Element("TIER",dict(base.attrib,TIER_ID=name))
            last = max(j for j,e in enumerate(root) if e.tag=="TIER")
            root.insert(last+1,tier)
            tiers[name] = tier
        if tier.get("PARENT_REF") or tier.get("LINGUISTIC_TYPE_REF") != base.get("LINGUISTIC_TYPE_REF"):
            raise ValueError(f"{name} has a different tier type or parent.")
        if tier.findall("ANNOTATION"):
            raise ValueError(f"{name} already contains annotations.")
        if r["status"]!="APPROVED":
            continue
        a,b = int(r["start_ms"]),int(r["end_ms"])
        label = r["label"].strip()
        if a<0 or b<=a or not label:
            raise ValueError(f"{name}: invalid reviewed interval or empty label.")
        if cvref and label not in cv_map:
            raise ValueError(f"{name}: label missing from controlled vocabulary.")
        seq_a+=1
        w=ET.SubElement(tier,"ANNOTATION")
        props=dict(ANNOTATION_ID=f"a{seq_a}",TIME_SLOT_REF1=slot(a),TIME_SLOT_REF2=slot(b))
        if cvref and cv_map[label]:
            props["CVE_REF"]=cv_map[label]
        ET.SubElement(ET.SubElement(w,"ALIGNABLE_ANNOTATION",props),"ANNOTATION_VALUE").text=label
        count+=1
    if all(e.get("TIME_VALUE","").isdigit() for e in order):
        order[:]=sorted(order,key=lambda e:int(e.get("TIME_VALUE")))
    header=root.find("HEADER")
    if header is not None:
        prop=next((p for p in header.findall("PROPERTY") if p.get("NAME")=="lastUsedAnnotationId"),None)
        if prop is None:
            prop=ET.SubElement(header,"PROPERTY",NAME="lastUsedAnnotationId")
        prop.text=str(seq_a)
    with out.open("xb") as f:
        tree.write(f,encoding="UTF-8",xml_declaration=True)
    return count,len(kept)
