from copy import deepcopy
import io
import zipfile
from presentation import ET, P, A, xml

def underline(shape, ranges):
    cursor = 0
    for p in shape.iter(A+"p"):
        for run in list(p.findall(A+"r")):
            text = run.findtext(A+"t") or ""
            stop = cursor+len(text)
            bounds = sorted({cursor,stop} | {i for span in ranges for i in span if cursor<i<stop})
            idx = list(p).index(run)
            p.remove(run)
            for x,y in zip(bounds,bounds[1:]):
                part = deepcopy(run)
                part.find(A+"t").text = text[x-cursor:y-cursor]
                if any(a<=x<b for a,b in ranges):
                    props = part.find(A+"rPr")
                    props.set("u","sng")
                    fill = props.find(A+"solidFill")
                    if fill is None:
                        fill = ET.Element(A+"solidFill")
                        props.insert(0,fill)
                    fill.clear()
                    ET.SubElement(fill,A+"srgbClr",val="981B22")
                p.insert(idx,part)
                idx+=1
            cursor=stop

def mark(blob,no,flags):
    if not flags:
        return blob
    path = f"ppt/slides/result{no}.xml"
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        parts = {k:archive.read(k) for k in archive.namelist()}
    slide = ET.fromstring(parts[path])
    tree = slide.find(".//"+P+"spTree")
    for shape in tree.findall(P+"sp"):
        sid = int(shape.find(".//"+P+"cNvPr").get("id"))
        spans = [f["span"] for f in flags if f["shape"]==sid]
        if spans:
            underline(shape,spans)
    for row in {f.get("row") for f in flags if f.get("object")=="table"}:
        cells = list(slide.iter(A+"tr"))[row].findall(A+"tc")
        for cell in cells:
            text = "".join(t.text or "" for t in cell.iter(A+"t"))
            spans = [(text.index(f["value"]),text.index(f["value"])+len(f["value"]))
                     for f in flags if f.get("row")==row and f["value"] in text]
            if spans:
                underline(cell,spans)
    add = ET.SubElement
    sp = add(tree,P+"sp")
    nv = add(sp,P+"nvSpPr")
    desc = "Не подтверждено: " + ", ".join(
        (f["slideText"] if f.get("object")=="chart" else f["value"]) for f in flags)
    add(nv,P+"cNvPr",id="999",name="Сверка с докладом",descr=desc)
    add(nv,P+"cNvSpPr",txBox="1")
    add(nv,P+"nvPr")
    props = add(sp,P+"spPr")
    xf = add(props,A+"xfrm")
    add(xf,A+"off",x=str(45*12700),y=str(488*12700))
    add(xf,A+"ext",cx=str(865*12700),cy=str(50*12700))
    add(add(props,A+"prstGeom",prst="rect"),A+"avLst")
    add(props,A+"noFill")
    body = add(sp,P+"txBody")
    add(body,A+"bodyPr",tIns="0",bIns="0",lIns="0",rIns="0",anchor="ctr")
    add(body,A+"lstStyle")
    p = add(body,A+"p")
    add(p,A+"pPr",algn="l")
    run = add(p,A+"r")
    fmt = add(run,A+"rPr",lang="ru-RU",sz="1800",b="1")
    add(add(fmt,A+"solidFill"),A+"srgbClr",val="981B22")
    add(fmt,A+"latin",typeface="Geologica")
    if len(desc)>74:
        desc = "Не подтверждено: " + ", ".join(f["value"] for f in flags)
    add(run,A+"t").text = desc if len(desc)<=74 else "Не подтверждено — см. отчёт сверки"
    parts[path] = xml(slide)
    out = io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        for name,data in parts.items():
            z.writestr(name,data)
    return out.getvalue()

