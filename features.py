from dataclasses import replace
from facts import tokens, check
from marking import mark
import base64
import hashlib
import hmac
import io
import json
import re
import secrets
import zipfile
from core import NUM, parse, conflict_groups, conflict_lines, speaker_notes, pack, fits
from presentation import patch_slide, A, P, ET
from reports import export_bundle

KEY = secrets.token_bytes(32)


def sign(deck, token):
    # Browsers serialize integral floats as integers.
    def canonical(value):
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, dict):
            return {k:canonical(v) for k,v in value.items() if k != "signature"}
        if isinstance(value, (list, tuple)):
            return [canonical(v) for v in value]
        return value
    body = json.dumps(canonical(deck),sort_keys=True,ensure_ascii=False).encode()
    return hmac.new(KEY, token + body, "sha256").hexdigest()


def verified(request, token):
    deck = request.get("deck")
    if not isinstance(deck,dict) or not hmac.compare_digest(sign(deck,token),deck.get("signature","")):
        raise ValueError("Сеанс изменился. Обновите слайды из доклада.")
    return deck


def ratio(a,b):
    def luminance(rgb):
        channels = [int(rgb[i:i+2],16)/255 for i in (0,2,4)]
        linear = [v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in channels]
        return sum(x*y for x,y in zip(linear,(.2126,.7152,.0722)))
    lo, hi = sorted((luminance(a),luminance(b)))
    return round((hi+.05)/(lo+.05),2)


def contrast(data):
    result = []
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        theme = ET.fromstring(archive.read("ppt/theme/theme1.xml"))
        colors = {e.tag.split("}")[-1]:e[0].get("val") for e in theme.find(".//"+A+"clrScheme")}
        colors.update(tx1=colors["dk1"], bg1=colors["lt1"])
        def color(node, default):
            fill = node.find(A+"solidFill") if node is not None else None
            if fill is None:
                return default
            val = fill[0].get("val")
            return colors.get(val,val)
        for i in range(1,41):
            path = f"ppt/slides/result{i}.xml"
            if path not in archive.namelist():
                break
            slide = ET.fromstring(archive.read(path))
            checks = set()
            def check(props, bg):
                size = int(props.get("sz","0"))/100
                fg = color(props,colors["dk1"])
                checks.add((fg,bg,size,ratio(fg,bg)))
            # The darkest region of the fixed white template is the pale grey pattern.
            for shape in slide.iter(P+"sp"):
                for run in shape.iter(A+"rPr"):
                    check(run,"EEEEEE")
                    check(run,"FFFFFF")
            for cell in slide.iter(A+"tc"):
                for run in cell.iter(A+"rPr"):
                    check(run,color(cell.find(A+"tcPr"),"FFFFFF"))
            chart = f"ppt/charts/metrics{i}.xml"
            if chart in archive.namelist():
                tree = ET.fromstring(archive.read(chart))
                for props in tree.iter(A+"defRPr"):
                    if props.get("sz"):
                        check(props,"FFFFFF")
            result.append({"slide":i,"pairs":sorted(checks),"minPt":min(r[2] for r in checks),
                           "minRatio":min(r[3] for r in checks),
                           "ok":all(r[2]>=18 and r[3]>=3 for r in checks)})
    return result


def enrich(deck):
    check(deck)
    audit = deck["audit"]
    data = base64.b64decode(deck["pptx"])
    for n,slide in enumerate(deck["slides"],1):
        if slide["flags"] and n==deck.get("edited",n):
            data = mark(data,n,slide["flags"])
    deck["pptx"] = base64.b64encode(data).decode()
    audit["pptxSha256"] = hashlib.sha256(data).hexdigest()
    if audit["unconfirmed"]:
        deck["warning"] = "Не подтверждено по докладу: " + str(len(audit["unconfirmed"])) + ". Откройте отчёт сверки. " + deck["warning"]
    deck["audit"]["accessibility"] = contrast(data)
    for slide in deck["slides"]:
        text = " ".join(slide["notes"])
        words = len(re.findall(r"\w+",text))
        slide["seconds"] = round(60*(words+len(NUM.findall(text)))/115 + 2)
    deck["seconds"] = sum(s["seconds"] for s in deck["slides"])
    return deck


def annotate(deck, plan, candidates):
    ids = {c.quote.start:c.id for c in candidates}
    deck["groups"] = [[ids[q.start] for q in list(fields.values())[1:]] for _,fields in plan]
    return enrich(deck)


def edit(request,token):
    deck = verified(request,token)
    raw = request.get("command")
    if not isinstance(raw,str) or len(raw)>160 or any(ord(ch)<32 for ch in raw):
        raise ValueError("Укажите короткую команду в одну строку.")
    cmd = raw.lower().strip()
    if len(re.findall(r"слайд[аеу]?\s*№?\s*\d+",cmd))>1 or re.search(r"слайд[аеу]?\s*№?\s*\d+\s*(?:[,–—-]|и\s+)\s*\d",cmd):
        raise ValueError("Укажите один слайд за раз.")
    match = re.search(r"слайд[аеу]?\s*№?\s*(\d+)",cmd)
    if not match:
        raise ValueError("Укажите слайд, например «Сделай слайд 3 короче».")
    number = int(match[1])
    groups = deck["groups"]
    if not 1 < number < len(groups):
        raise ValueError("Укажите номер содержательного слайда.")
    ids = groups[number-1]
    audit = deck["audit"]
    source,title,items,_ = parse(audit["normalizedSource"])
    raw = request["command"].strip().rstrip(".")
    change = re.fullmatch(r"(?:на\s+слайде\s*№?\s*\d+\s+)?замени(?:ть)?\s+(?:(?:число|цифру|дату|фамилию)\s+)?(.+?)\s+на\s+(.+?)(?:\s+на\s+слайде\s*№?\s*\d+)?",raw,re.I)
    overrides = deck.setdefault("overrides",{})
    target = r"слайд[ае]?\s*№?\s*\d+"
    remove = r"(?:убери|удали)\s+(?:пункт|тезис)\s*№?\s*\d+"
    shortened = cmd.rstrip(".!")
    commands = (rf"(?:сделай\s+)?{target}\s+короче",rf"(?:сократи|сделай\s+короче)\s+{target}",
                rf"{remove}\s+(?:на|со?)\s+{target}",rf"на\s+{target}\s+{remove}")
    if not change and any(re.fullmatch(pattern,shortened) for pattern in commands):
        if len(ids) < 2:
            raise ValueError("На слайде уже один тезис. Сократите его в докладе.")
        which = re.search(r"(?:пункт|тезис)\s*№?\s*(\d+)",cmd)
        pos = int(which[1]) if which else len(ids)
        if not 1 <= pos <= len(ids):
            raise ValueError("Такого пункта на слайде нет.")
        ids.pop(pos-1)
    elif change:
        old,new = [x.strip(" «»\"") for x in change.groups()]
        found = []
        for i in ids:
            text = overrides.get(str(i),items[i-1].quote.text)
            for kind,m in tokens(text):
                if m[0].casefold()==old.casefold():
                    found.append((i,text,kind,m))
        if len(found)!=1:
            raise ValueError("Укажите значение целиком, как на слайде. Оно должно встречаться один раз в тезисах.")
        i,text,kind,m = found[0]
        if kind=="Число" and (not NUM.fullmatch(new) or old[-1:]!=new[-1:] and (new[-1:] in "%‰" or old[-1:] in "%‰")):
            raise ValueError("Сохраните единицу измерения числа.")
        if new == m[0]:
            raise ValueError("Это значение уже указано на слайде.")
        revised = text[:m.start()]+new+text[m.end():]
        seq = tokens(revised)
        if ([k for k,_ in seq]!=[k for k,_ in tokens(text)] or
            not any(k==kind and v.start()==m.start() and v[0]==new for k,v in seq)):
            raise ValueError("Проверьте формат замены. Введите полную дату, число с единицей или фамилию с заглавной буквы.")
        if not fits(revised,30,11):
            raise ValueError("Текст не помещается на слайде.")
        overrides[str(i)] = revised
    else:
        raise ValueError("Пример команды «Замени 42 на 43 на слайде 2».")
    # The renderer verifies XML against the draft. check() independently uses
    # only the signed original report, including after several successive edits.
    draft = source
    for key,text in overrides.items():
        i = int(key)-1
        start = len(draft)+1
        draft += "\n"+text
        items[i] = replace(items[i],quote=replace(items[i].quote,text=text,start=start,end=len(draft)))
    plan = [pack(title,[items[groups[1][0]-1]])[0]]
    for group in groups[1:-1]:
        subset = [items[i-1] for i in group]
        body = pack(title,subset,deck["federal"])[1:-1]
        if len(body)!=1:
            raise ValueError("Текст не помещается на одном слайде.")
        plan.extend(body)
    plan.append(pack(title,[])[-1])
    notes = speaker_notes(plan)[number-1]
    fields = plan[number-1][1]
    data, _, visual = patch_slide(base64.b64decode(deck["pptx"]), number, fields, draft, notes)
    deck["pptx"] = base64.b64encode(data).decode()
    slide = deck["slides"][number-1]
    slide.update(notes=notes,visual=visual,bullets=[q.text for q in list(fields.values())[1:]],
                 full=items[ids[0]-1].full_slide())
    audit["speakerNotes"][number-1] = notes
    deck["selected"] = sorted(i for group in groups for i in group)
    deck["warning"] = "Проверьте расхождения в докладе." if audit["conflicts"] else ""
    deck["edited"] = number
    return enrich(deck)


def export(request,token):
    return export_bundle(verified(request,token))

