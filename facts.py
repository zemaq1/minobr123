"""Local verification against the immutable source fragment for each slide field."""
from functools import lru_cache
import re
import pymorphy3
from core import NUM, parse

MONTH = (r"(?:янв\.?|февр?\.?|мар\.|апр\.?|июн\.|июл\.|авг\.?|сент?\.?|окт\.?|нояб?\.?|дек\.?|январ[ьяею]|феврал[ьяею]|март[аеу]?|апрел[ьяею]|ма[йяею]|"
         r"ию[нл][ьяею]|август[аеу]?|сентябр[ьяею]|октябр[ьяею]|ноябр[ьяею]|декабр[ьяею])")
DATE = re.compile(r"(?<!\w)(?:\d{4}-\d\d?-\d\d?|\d{1,2}([./-])\d{1,2}\1\d{2,4}|"
                  r"\d{1,2}\.\d{1,2}(?!\s*[%‰])|(?:\d{1,2}(?:[–-]\d{1,2})?\s+)?" + MONTH +
                  r"(?:\s+\d{4}(?:\s+г(?:ода|оду)?)?)?|\d{4}\s+г(?:ода|оду|од)?)(?!\w)", re.I)
CAP = re.compile(r"(?<![\w-])[А-ЯЁA-Z][а-яёa-z]+(?:-[А-ЯЁA-Z][а-яёa-z]+)*(?![\w-])")
ENDING = re.compile(r"(?:ов|ев|ёв|ин|ын)(?:а|у|ой|ым|ых|ым[и]?|е|ы)?$|(?:ск|цк)(?:ая|ий|ого|ой)$|енко$|швили$|дзе$|чук$|ян$|ич$")

@lru_cache(maxsize=1)
def dictionary():
    return pymorphy3.MorphAnalyzer()

@lru_cache(maxsize=4096)
def tags(word):
    return {t for p in dictionary().parse(word) for t in ("Surn","Name","Patr","Geox") if t in p.tag}

def surname(m):
    word = m[0]
    before, after = m.string[:m.start()], m.string[m.end():]
    if re.search(r"\b[А-ЯЁA-Z]\.\s*$",before) or re.match(r"\s+[А-ЯЁA-Z]\.",after):
        return True
    t = tags(word)
    if "Surn" in t:
        return True
    if t & {"Name","Patr","Geox"}:
        return False
    prev = re.search(r"([А-ЯЁ][а-яё]+)\s+$",before)
    nxt = re.match(r"\s+([А-ЯЁ][а-яё]+)",after)
    return bool(ENDING.search(word) or any(x and tags(x[1]) & {"Name","Patr"} for x in (prev,nxt))
                or re.search(r"\b(?:директор|учитель|педагог|докладчик|выступил[аи]?|фамилия|спикер)\s*[:—-]?\s*$",before,re.I))

def tokens(text):
    dates = [m for m in DATE.finditer(text) if not (
        re.fullmatch(r"\d\d?\.\d\d?",m[0]) and
        (not 1 <= int(m[0].split('.')[0]) <= 31 or not 1 <= int(m[0].split('.')[1]) <= 12))]
    result = [('Дата',m) for m in dates]
    for pattern,kind in ((NUM,'Число'),(CAP,'Фамилия')):
        for m in pattern.finditer(text):
            if any(d.start() <= m.start() < d.end() for d in dates):
                continue
            if pattern is NUM or surname(m):
                result.append((kind,m))
    return sorted(result,key=lambda x:x[1].start())

def check(deck):
    audit = deck["audit"]
    src, title, items, _ = parse(audit["normalizedSource"])
    facts, numeric = [], []
    for no,(slide,ids) in enumerate(zip(deck["slides"],deck["groups"]),1):
        slide["flags"] = []
        if slide["type"] == "end":
            continue
        refs = [items[i-1] for i in ids]
        quotes = [refs[0].heading if refs else title] + [t.quote for t in refs]
        for j,(q,text) in enumerate(zip(quotes,[slide["title"],*slide["bullets"]])):
            if q.start < 0:
                continue
            visual = j and slide["visual"]
            meta = dict(slide=no,shape=55 if visual else (18,8,27,16,21)[j] if ids else 2,
                        line=q.line,quote=q.text,slideText=text,field=j)
            if visual:
                meta.update(object=visual["kind"],row=j)
            original = tokens(q.text)
            current = tokens(text)
            # Fact edits preserve order. Match by position, never by global membership.
            for k,(kind,m) in enumerate(current):
                expected = original[k][1] if k<len(original) and original[k][0]==kind else None
                ok = expected is not None and m[0]==expected[0]
                start,end = expected.span() if expected is not None else (0,len(q.text))
                entry = dict(meta,kind=kind,value=m[0],expected=expected[0] if expected else None,
                             start=q.start+start,end=q.start+end,span=list(m.span()),
                             confirmed=ok,status="Подтверждено" if ok else "Не подтверждено")
                facts.append(entry)
                if not ok:
                    slide["flags"].append(entry)
                for num in NUM.finditer(m[0]):
                    row = dict(meta,number=num[0],confirmed=ok,start=None,end=None)
                    if ok:
                        row.update(start=q.start+start+num.start(),end=q.start+start+num.end())
                    numeric.append(row)
    audit.update(facts=facts,unconfirmed=[f for f in facts if not f["confirmed"]],
                 rows=numeric,numericOccurrences=len(numeric))

