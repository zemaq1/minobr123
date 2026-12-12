"""Native PowerPoint data objects built from unambiguous rows of the source."""
import io
import re
import zipfile
import xml.etree.ElementTree as ET
import xlsxwriter
from core import NUM, fits, audit_text

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
ET.register_namespace("c", C[1:-1])
PAIR = re.compile(r"(.{2,65}?)(?:\s+[-–—]\s+|:\s*|\s+составил[аио]?\s+)(.+?)\.?$", re.I)
AMOUNT = re.compile(r"(\d+(?:[ \u00a0\u202f]\d{3})*(?:[.,]\d+)?)\s*([%‰]|[а-яёА-ЯЁ ]{1,24})?")
UNITS = {"школа":"школ", "школы":"школ", "ученика":"учеников", "ученик":"учеников",
         "балл":"баллов", "балла":"баллов", "участник":"участников", "участника":"участников"}


def recognize(fields):
    rows = []
    for quote in list(fields.values())[1:]:
        pair = PAIR.fullmatch(quote.text)
        if not pair or not fits(pair[1], 29, 2) or not fits(pair[2], 14, 2):
            return None
        number = AMOUNT.fullmatch(pair[2])
        if not number or len(NUM.findall(quote.text)) != 1:
            return None
        value = float(re.sub(r"\s", "", number[1]).replace(",", "."))
        digits = re.sub(r"\D", "", number[1])
        if value > 1e12 or len(digits) > 12 or re.match(r"0\d", number[1]):
            return None
        unit = (number[2] or "").strip().casefold()
        rows.append({"label":pair[1], "display":pair[2], "value":value,
                     "unit":UNITS.get(unit, unit)})
    if len(rows) < 2 or len({r["label"].casefold() for r in rows}) != len(rows):
        return None
    comparable = (len({r["unit"] for r in rows}) == 1 and rows[0]["unit"] and
                  max(r["value"] for r in rows) > 0 and
                  all(fits(r["label"], 15, 2) and fits(r["display"], 13, 1) for r in rows))
    return {"kind":"chart" if comparable else "table", "rows":rows}


def table(rows):
    node = ET.Element(A+"tbl")
    props = ET.SubElement(node, A+"tblPr", firstRow="1")
    ET.SubElement(props,A+"tableStyleId").text = "{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}"
    grid = ET.SubElement(node,A+"tblGrid")
    for width in (550,300):
        ET.SubElement(grid,A+"gridCol",w=str(width*12700))
    values = [("Показатель","Значение")] + [(r["label"], r["display"]) for r in rows]
    for i, row in enumerate(values):
        tr = ET.SubElement(node,A+"tr",h=str((52 if not i else 71)*12700))
        for col, value in enumerate(row):
            cell = ET.SubElement(tr,A+"tc")
            body = ET.SubElement(cell,A+"txBody")
            ET.SubElement(body,A+"bodyPr")
            ET.SubElement(body,A+"lstStyle")
            para = ET.SubElement(body,A+"p")
            ET.SubElement(para,A+"pPr",algn="l" if not col else "ctr")
            run = ET.SubElement(para,A+"r")
            style = ET.SubElement(run,A+"rPr",lang="ru-RU",sz="1900",b=str(int(not i or col)))
            ET.SubElement(ET.SubElement(style,A+"solidFill"),A+"srgbClr",val="38394A" if i else "FFFFFF")
            ET.SubElement(style,A+"latin",typeface="Geologica Roman")
            ET.SubElement(run,A+"t").text = value
            props = ET.SubElement(cell,A+"tcPr",anchor="ctr",marL="180000")
            fill = "13375B" if not i else ("E1EDFF" if i%2 else "FFFFFF")
            ET.SubElement(ET.SubElement(props,A+"solidFill"),A+"srgbClr",val=fill)
    return node


def workbook(rows, include_chart):
    buf = io.BytesIO()
    book = xlsxwriter.Workbook(buf, {"in_memory":True,"strings_to_formulas":False,"strings_to_urls":False})
    sheet = book.add_worksheet("Data")
    sheet.set_column(0,1,38)
    sheet.write_row(0,0,["Категория",rows[0]["unit"]])
    for i, row in enumerate(rows,1):
        sheet.write_row(i,0,[row["label"],row["value"]])
    if include_chart:
        chart = book.add_chart({"type":"bar"})
        font = {"name":"Geologica Roman","size":19,"color":"#38394A"}
        unit = rows[0]["unit"].replace('"',"")
        decimals = max((len(match[1]) for row in rows
                        if (match := re.search(r"[.,](\d+)", row["display"]))), default=0)
        fmt = "0" + ("." + "#"*decimals if decimals else "") + f' "{unit}"'
        varying = len({AMOUNT.fullmatch(row["display"])[2] for row in rows}) > 1
        if varying:
            fmt = fmt.split(" ")[0]
            chart.set_title({"name":"Количество " + unit, "name_font":font})
        chart.add_series({"categories":["Data",1,0,len(rows),0], "values":["Data",1,1,len(rows),1],
                          "name":["Data",0,1], "fill":{"color":"#0083C7"}, "border":{"none":True},
                          "gap":95, "data_labels":{"value":True,"position":"outside_end","font":font,"num_format":fmt}})
        chart.set_x_axis({"visible":False,"min":0,"max":max(r["value"] for r in rows)*1.6,
                          "major_gridlines":{"visible":False}})
        chart.set_y_axis({"reverse":True,"num_font":font,"line":{"none":True},"major_tick_mark":"none"})
        chart.set_legend({"none":True})
        chart.set_chartarea({"border":{"none":True},"fill":{"color":"#FFFFFF"}})
        sheet.insert_chart("E2",chart)
    book.close()
    return buf.getvalue()


def relationship(kind, target, rid):
    return ET.Element(PKG+"Relationship",{"Id":rid,"Type":R[1:-1]+"/"+kind,"Target":target})


def serialize(node):
    return ET.tostring(node,encoding="utf-8",xml_declaration=True)


def insert_visual(parts, index, slide, rels, visual, fields, source):
    node = ET.fromstring(slide)
    tree = node.find(".//"+P+"spTree")
    for item in list(tree)[2:]:
        if item.find(".//"+P+"cNvPr").get("id") != "18":
            tree.remove(item)
    rows = visual["rows"]
    is_chart = visual["kind"] == "chart"
    frame = ET.SubElement(tree,P+"graphicFrame")
    props = ET.SubElement(frame,P+"nvGraphicFramePr")
    ET.SubElement(props,P+"cNvPr",id="55",name="Диаграмма" if is_chart else "Таблица")
    ET.SubElement(props,P+"cNvGraphicFramePr")
    ET.SubElement(props,P+"nvPr")
    xf = ET.SubElement(frame,P+"xfrm")
    ET.SubElement(xf,A+"off",x=str(45*12700),y=str(122*12700))
    height = 355 if is_chart else 52+71*len(rows)
    ET.SubElement(xf,A+"ext",cx=str(850*12700),cy=str(height*12700))
    data = ET.SubElement(ET.SubElement(frame,A+"graphic"),A+"graphicData",
                         uri=C[1:-1] if is_chart else "http://schemas.openxmlformats.org/drawingml/2006/table")
    links = ET.fromstring(rels)
    if is_chart:
        with zipfile.ZipFile(io.BytesIO(workbook(rows,True))) as xls:
            chart = ET.fromstring(xls.read("xl/charts/chart1.xml"))
        axis = chart.find(".//"+C+"catAx")
        axis.insert(2, ET.Element(C+"delete", val="0"))
        labels = chart.find(".//"+C+"dLbls")
        labels.remove(labels.find(C+"showVal"))
        for key, value in (("dLblPos","outEnd"), ("showLegendKey","0"), ("showVal","1"),
                           ("showCatName","0"), ("showSerName","0"), ("showPercent","0"),
                           ("showBubbleSize","0")):
            ET.SubElement(labels,C+key,val=value)
        chart.remove(chart.find(C+"printSettings"))
        external = ET.SubElement(chart,C+"externalData",{R+"id":"rId1"})
        ET.SubElement(external,C+"autoUpdate",val="0")
        chart_path = f"charts/metrics{index}.xml"
        book_path = f"embeddings/data{index}.xlsx"
        parts["ppt/"+chart_path] = serialize(chart)
        parts["ppt/"+book_path] = workbook(rows,False)
        package_links = ET.Element(PKG+"Relationships")
        package_links.append(relationship("package","../"+book_path,"rId1"))
        parts[f"ppt/charts/_rels/metrics{index}.xml.rels"] = serialize(package_links)
        links.append(relationship("chart","../"+chart_path,"rIdChart"))
        ET.SubElement(data,C+"chart",{R+"id":"rIdChart"})
        actual = [float(v.text) for v in chart.findall(".//"+C+"val//"+C+"pt/"+C+"v")]
        labels = [v.text for v in chart.findall(".//"+C+"cat//"+C+"pt/"+C+"v")]
        if actual != [r["value"] for r in rows] or labels != [r["label"] for r in rows]:
            raise ValueError("Проверка данных диаграммы не пройдена.")
    else:
        data.append(table(rows))
        cells = [v.text for v in data.iter(A+"t")][2:]
        if cells != [v for r in rows for v in (r["label"],r["display"])]:
            raise ValueError("Проверка таблицы не пройдена.")
    audit = audit_text(index,18,fields[18],source)
    for i,quote in enumerate(list(fields.values())[1:],1):
        for entry in audit_text(index,55,quote,source):
            entry.update(object=visual["kind"],row=i)
            audit.append(entry)
    return serialize(node),serialize(links),audit

