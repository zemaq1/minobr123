import copy
from visuals import recognize, insert_visual
import io
import posixpath
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from core import FEDERAL_CAP, MAX_SLIDES, audit_text, fits, pack, NUM

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
TEMPLATE = Path(__file__).with_name("template.pptx")
BULLETS = {8: 9, 27: 28, 16: 17, 21: 22}

for prefix, namespace in [("", PKG), ("a", A), ("p", P), ("r", R),
                          ("asvg", "{http://schemas.microsoft.com/office/drawing/2016/SVG/main}"),
                          ("a16", "{http://schemas.microsoft.com/office/drawing/2014/main}")]:
    ET.register_namespace(prefix, namespace[1:-1])


def xml(node):
    return ET.tostring(node, encoding="utf-8", xml_declaration=True)


def relationships(path):
    directory, name = posixpath.split(path)
    return posixpath.join(directory, "_rels", name + ".rels")


def update_shape(shape, item, shape_id, variant):
    body = shape.find(P + "txBody")
    body_properties = body.find(A + "bodyPr")
    for child in list(body_properties):
        if child.tag in {A + "spAutoFit", A + "normAutofit", A + "noAutofit"}:
            body_properties.remove(child)
    body_properties.insert(0, ET.Element(A + "noAutofit"))
    body_properties.set("wrap", "square")
    first = body.find(A + "p")
    style = first.find(A + "pPr")
    style_run = first.find(".//" + A + "rPr")
    style_run = copy.deepcopy(style_run) if style_run is not None else ET.Element(A + "rPr")
    for para in body.findall(A + "p"):
        body.remove(para)
    para = ET.SubElement(body, A + "p")
    if style is not None:
        para.append(copy.deepcopy(style))
    run = ET.SubElement(para, A + "r")
    run.append(style_run)
    ET.SubElement(run, A + "t").text = item.text

    if variant != 9:
        return
    transform = shape.find(P + "spPr").find(A + "xfrm")
    offset, extent = transform.find(A + "off"), transform.find(A + "ext")
    if shape_id == 18:
        extent.set("cy", str(75 * 12700))
        return
    lane = list(BULLETS).index(shape_id)
    offset.set("x", str(124 * 12700))
    offset.set("y", str((125 + 90 * lane) * 12700))
    extent.set("cx", str(788 * 12700))
    height = 354 if lane == 0 and not fits(item.text.expandtabs(8), 30, 3) else 85
    extent.set("cy", str(height * 12700))
    style_run.set("sz", "2200")
    # Use the template's dark text colour and highlight numbers in its blue.
    para.remove(run)
    position = 0
    def add_run(text, colour):
        if not text:
            return
        fragment = copy.deepcopy(run)
        props = fragment.find(A + "rPr")
        fill = props.find(A + "solidFill")
        if fill is None:
            fill = ET.Element(A + "solidFill")
            props.insert(0, fill)
        fill.clear()
        ET.SubElement(fill, A + "schemeClr", {"val": colour})
        fragment.find(A + "t").text = text
        para.append(fragment)
    for number in NUM.finditer(item.text):
        add_run(item.text[position:number.start()], "dk1")
        add_run(number[0], "accent5")
        position = number.end()
    add_run(item.text[position:], "dk1")


def format_slide(doc, variant, fields, source, index):
    slide = ET.fromstring(doc.read("ppt/slides/slide%d.xml" % variant))
    tree = slide.find(".//" + P + "spTree")
    keep = set(fields) | {BULLETS[key] for key in fields if key in BULLETS}
    seen = set()
    for shape in list(tree)[2:]:
        prop = shape.find(".//" + P + "cNvPr")
        shape_id = int(prop.get("id"))
        if shape_id not in keep:
            tree.remove(shape)
        elif shape_id in fields:
            update_shape(shape, fields[shape_id], shape_id, variant)
            seen.add(shape_id)
        else:
            lane = list(BULLETS.values()).index(shape_id)
            off = shape.find(".//" + A + "off")
            off.set("x", str(20 * 12700))
            off.set("y", str((103 + 90 * lane) * 12700))
    if seen != set(fields):
        raise ValueError("Шаблон не содержит нужных полей.")

    out = xml(slide)
    audit = []
    for shape in list(ET.fromstring(out).find(".//" + P + "spTree"))[2:]:
        shape_id = int(shape.find(".//" + P + "cNvPr").get("id"))
        value = "".join(el.text or "" for el in shape.iter(A + "t"))
        if shape_id in fields:
            original = fields[shape_id]
            if value != original.text:
                raise ValueError("Проверка отклонена: содержимое PPTX отличается от цитаты.")
            audit.extend(audit_text(index, shape_id, original, source))
        elif NUM.search(value):
            raise ValueError("Проверка отклонена: в макете найдено число без источника.")
    rel = ET.fromstring(doc.read(relationships("ppt/slides/slide%d.xml" % variant)))
    for child in list(rel):
        if child.get("Type").endswith("/notesSlide"):
            rel.remove(child)
    return out, xml(rel), audit


def reachable(parts):
    names = set()
    pending = ["_rels/.rels"]
    while pending:
        rel_name = pending.pop()
        if rel_name not in parts or rel_name in names:
            continue
        names.add(rel_name)
        base = posixpath.dirname(posixpath.dirname(rel_name))
        for rel in ET.fromstring(parts[rel_name]):
            if rel.get("TargetMode") == "External":
                continue
            target = rel.get("Target")
            target = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(base, target))
            if target not in parts:
                raise ValueError("В шаблоне отсутствует связанный файл.")
            names.add(target)
            pending.append(relationships(target))
    return names


def attach_notes(parts, index, lines, slide_rels):
    node = ET.fromstring(parts["ppt/notesSlides/notesSlide1.xml"])
    content = node.find(P + "cSld")
    tree = content.find(P + "spTree")
    for ext in content.findall(P + "extLst"):
        content.remove(ext)
    for shape in tree.findall(P + "sp"):
        kind = shape.find(".//" + P + "ph").get("type")
        if kind == "sldNum":
            tree.remove(shape)
        elif kind == "body":
            body = shape.find(P + "txBody")
            for paragraph in body.findall(A + "p"):
                body.remove(paragraph)
            for line in lines:
                paragraph = ET.SubElement(body, A + "p")
                run = ET.SubElement(paragraph, A + "r")
                ET.SubElement(run, A + "rPr", {"lang":"ru-RU"})
                ET.SubElement(run, A + "t").text = line
    name = f"notesSlides/brief{index}.xml"
    parts["ppt/" + name] = xml(node)
    back = ET.fromstring(parts["ppt/notesSlides/_rels/notesSlide1.xml.rels"])
    for rel in back:
        if rel.get("Type").endswith("/slide"):
            rel.set("Target", f"../slides/result{index}.xml")
    parts[relationships("ppt/" + name)] = xml(back)
    forward = ET.fromstring(slide_rels)
    ET.SubElement(forward, PKG + "Relationship", {
        "Id":"rIdNotes", "Type":R[1:-1] + "/notesSlide", "Target":"../" + name})
    return xml(forward)


def generate(source, title, selected, notes=None, slide_limit=FEDERAL_CAP):
    plan = pack(title, selected, slide_limit is not None)
    if notes and ((slide_limit is not None and len(plan) > slide_limit) or len(notes) != len(plan)):
        raise ValueError("Проверьте объём краткой презентации и число заметок.")
    if len(plan) > MAX_SLIDES:
        raise ValueError("Получается больше 40 слайдов. Выберите меньше тезисов.")
    out = io.BytesIO()
    audit = []
    with zipfile.ZipFile(TEMPLATE) as doc:
        parts = {name: doc.read(name) for name in doc.namelist()}
        pres = ET.fromstring(parts["ppt/presentation.xml"])
        for tag in (("extLst",) if notes else ("notesMasterIdLst", "extLst")):
            node = pres.find(P + tag)
            if node is not None:
                pres.remove(node)
        ids = pres.find(P + "sldIdLst")
        ids.clear()
        rel_name = relationships("ppt/presentation.xml")
        pres_rels = ET.fromstring(parts[rel_name])
        for child in list(pres_rels):
            if notes and child.get("Type").endswith("/notesMaster"):
                continue
            if child.get("Type").split("/")[-1] in {
                "slide", "notesMaster", "revisionInfo", "commentAuthors", "changesInfo", "viewProps"
            }:
                pres_rels.remove(child)
        for index, (variant, fields) in enumerate(plan, 1):
            rid = "rId%d" % (100 + index)
            target = "slides/result%d.xml" % index
            ET.SubElement(ids, P + "sldId", {"id": str(255 + index), R + "id": rid})
            ET.SubElement(pres_rels, PKG + "Relationship",
                          {"Id": rid, "Type": R[1:-1] + "/slide", "Target": target})
            slide, slide_rels, verified = format_slide(doc, variant, fields, source, index)
            visual = recognize(fields) if variant == 9 else None
            if visual:
                slide, slide_rels, verified = insert_visual(parts, index, slide, slide_rels, visual, fields, source)
            if notes:
                slide_rels = attach_notes(parts, index, notes[index - 1], slide_rels)
            parts["ppt/" + target] = slide
            parts[relationships("ppt/" + target)] = slide_rels
            audit.extend(verified)
        parts["ppt/presentation.xml"] = xml(pres)
        parts[rel_name] = xml(pres_rels)
        # Discard stale preview/metadata and all orphaned example slides and charts.
        root_rels = ET.fromstring(parts["_rels/.rels"])
        for child in list(root_rels):
            if not child.get("Type").endswith("/officeDocument"):
                root_rels.remove(child)
        parts["_rels/.rels"] = xml(root_rels)
        names = reachable(parts)
        types = ET.fromstring(parts["[Content_Types].xml"])
        slide_type = next(child.get("ContentType") for child in types
                          if child.get("PartName") == "/ppt/slides/slide1.xml")
        for child in list(types):
            if child.get("PartName") and child.get("PartName")[1:] not in names:
                types.remove(child)
        for index in range(1, len(plan) + 1):
            ET.SubElement(types, types.tag.replace("Types", "Override"),
                          {"PartName": "/ppt/slides/result%d.xml" % index, "ContentType": slide_type})
            if notes:
                ET.SubElement(types, types.tag.replace("Types", "Override"), {
                    "PartName": f"/ppt/notesSlides/brief{index}.xml",
                    "ContentType": "application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"})
            if f"ppt/charts/metrics{index}.xml" in names:
                ET.SubElement(types, types.tag.replace("Types", "Override"), {
                    "PartName": f"/ppt/charts/metrics{index}.xml",
                    "ContentType": "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"})
        namespace = types.tag.split("}")[0][1:]
        types.set("xmlns", namespace)
        for node in types.iter():
            node.tag = node.tag.split("}")[-1]
        parts["[Content_Types].xml"] = xml(types)
        names.add("[Content_Types].xml")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as result:
            for name in sorted(names):
                result.writestr(name, parts[name])
    return out.getvalue(), audit




def patch_slide(original, number, fields, source, notes):
    """Replace only the target slide and its dependent parts, copying other XML verbatim."""
    with zipfile.ZipFile(io.BytesIO(original)) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    with zipfile.ZipFile(TEMPLATE) as doc:
        slide, links, audit = format_slide(doc, 9, fields, source, number)
        visual = recognize(fields)
        chart = f"ppt/charts/metrics{number}.xml"
        for path in (chart, relationships(chart), f"ppt/embeddings/data{number}.xlsx"):
            parts.pop(path, None)
        if visual:
            slide, links, audit = insert_visual(parts, number, slide, links, visual, fields, source)
        parts["ppt/notesSlides/notesSlide1.xml"] = doc.read("ppt/notesSlides/notesSlide1.xml")
        ref = relationships("ppt/notesSlides/notesSlide1.xml")
        parts[ref] = doc.read(ref)
        links = attach_notes(parts, number, notes, links)
        del parts[ref], parts["ppt/notesSlides/notesSlide1.xml"]
    path = f"ppt/slides/result{number}.xml"
    parts[path] = slide
    parts[relationships(path)] = links
    manifest = ET.fromstring(parts["[Content_Types].xml"])
    registered = next((e for e in manifest if e.get("PartName") == "/" + chart), None)
    if (chart in parts) != (registered is not None):
        if registered is not None:
            manifest.remove(registered)
        else:
            ET.SubElement(manifest, "Override", {
                "PartName":"/" + chart,
                "ContentType":"application/vnd.openxmlformats-officedocument.drawingml.chart+xml"})
        manifest.set("xmlns",manifest.tag.split("}")[0][1:])
        for node in manifest.iter():
            node.tag = node.tag.split("}")[-1]
        parts["[Content_Types].xml"] = xml(manifest)
    out = io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as result:
        for name, blob in parts.items():
            result.writestr(name,blob)
    return out.getvalue(), audit, visual
