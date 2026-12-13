import bisect
import re
from collections import Counter
from math import log, sqrt
from dataclasses import dataclass


NUM = re.compile(r"[+−-]?\d+(?:[ \u00a0\u202f]\d{3}(?!\d))*"
                 r"(?:[.,:/–—-]\d+)*(?:[ \u00a0\u202f]*[%‰])?")
HEADING = re.compile(r"\s*#{1,6}\s+")
BULLET = re.compile(r"\s*(?:[*•]\s+|-(?!\s+\d)\s+|\d{1,2}\)\s+)?")
SENTENCE = re.compile(r"(?<=[.!?…])\s+(?=[А-ЯЁA-Z«0-9])")
ABBREVIATION = re.compile(r"(?:\b[А-ЯЁA-Z]|\bг|\bим|\bул|\bсм|\bруб|\bтыс|\bмлн|\bдр|\bт\.\s*[дп])\.$", re.I)
MAX_INPUT = 60000
MAX_SLIDES = 40
MAX_CANDIDATES = 350
GENERIC_TITLE = "Материалы доклада"
@dataclass(frozen=True)
class Quote:
    text: str
    start: int
    end: int
    line: int


@dataclass(frozen=True)
class Thesis:
    id: int
    heading: Quote
    quote: Quote

    def full_slide(self):
        return not fits(self.quote.text.expandtabs(8), 30, 3)


def normalize(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Добавьте текст доклада или план выступления.")
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if len(text) > MAX_INPUT:
        raise ValueError("Доклад превышает 60 000 символов. Разделите его на части.")
    if any((ord(c) < 32 and c not in "\t\n") or
           0xd800 <= ord(c) <= 0xdfff or ord(c) in (0xfffe, 0xffff)
           or 0x202a <= ord(c) <= 0x202e or 0x2066 <= ord(c) <= 0x2069
           for c in text):
        raise ValueError("В докладе есть невидимые управляющие символы. Вставьте обычный текст.")
    return text


def char_width(char):
    if char.isspace():
        return .34
    if char in ".,:;!|'’·ijlI":
        return .39
    if char in "ЖШЩМЮФШW@%":
        return 1.10
    if char.isupper():
        return .83
    return .69 if ord(char) < 1024 or ord(char) <= 1279 else 1.15


def fits(text, width, lines):
    # Keep grouped numerals together for width estimation.
    text = NUM.sub(lambda match: re.sub(r"\s", "\u00a0", match[0]), text)
    used = 0
    for word in re.split(r"[ \t]+", text):
        size = sum(map(char_width, word))
        if size > width:
            return False
        if used and used + .35 + size > width:
            lines -= 1
            used = 0
        used += size + (.35 if used else 0)
    return lines > 0


def parse(raw):
    source = normalize(raw)
    breaks = [m.start() for m in re.finditer("\n", source)]

    def quote(start, end):
        while start < end and source[start].isspace():
            start += 1
        while end > start and source[end - 1].isspace():
            end -= 1
        return Quote(source[start:end], start, end, bisect.bisect_left(breaks, start) + 1)

    default = Quote(GENERIC_TITLE, -1, -1, 0)
    title = default
    heading = default
    theses = []
    skipped = []
    first = True
    rows = [m for m in re.finditer(r"[^\n]+", source) if m[0].strip()]
    for idx, match in enumerate(rows):
        if re.fullmatch(r"\s*#{1,6}\s*", match[0]):
            continue
        row = match[0]
        marker = HEADING.match(row)
        current = quote(match.start() + (marker.end() if marker else 0), match.end())
        title_like = (not BULLET.match(row)[0].strip() and len(current.text) <= 92
                      and not current.text.endswith((".", "!", "?", ";")))
        numbered = re.match(r"\s*\d{1,2}\.\s+", row)
        next_row = rows[idx + 1][0].strip() if idx + 1 < len(rows) else ""
        if first and not numbered and (marker or (title_like and not NUM.match(current.text))) and fits(current.text, 25, 4):
            title = current
            first = False
            continue
        first = False
        plain_heading = (
            title_like and not numbered and len(current.text.split()) <= 7
            and not NUM.search(current.text) and
            (current.text.endswith(":") or next_row.endswith((".", "!", "?", ";"))
             or bool(BULLET.match(next_row)[0].strip()))
        )
        if (marker or plain_heading) and next_row and fits(current.text, 26, 2):
            heading = current
            continue
        begin = match.start() + (marker.end() if marker else BULLET.match(row).end())
        # Keep a numbered plan item and its wording together.
        boundaries = []
        for sep in SENTENCE.finditer(source[begin:match.end()]):
            end = begin + sep.start()
            if numbered and end < match.start() + numbered.end():
                continue
            if not ABBREVIATION.search(source[begin:end]):
                boundaries.append((end, begin + sep.end()))
        for end, next_start in boundaries + [(match.end(), match.end())]:
            span = quote(begin, end)
            begin = next_start
            if not span.text:
                continue
            if not fits(span.text.expandtabs(8), 30, 11):
                skipped.append(span.line)
                continue
            theses.append(Thesis(len(theses) + 1, heading, span))
            if len(theses) > MAX_CANDIDATES:
                raise ValueError("В докладе слишком много фрагментов. Разделите его на части.")
    if not theses and not skipped:
        if title != default and fits(title.text, 30, 3):
            theses = [Thesis(1, default, title)]
        else:
            raise ValueError("Добавьте хотя бы один тезис, который помещается на слайде.")
    if skipped:
        lines = ", ".join(map(str, sorted(set(skipped))[:12]))
        raise ValueError("Разбейте слишком длинные предложения на строки покороче. Строки " + lines)
    return source, title, theses, []


def pack(title, theses, federal=False):
    groups = []
    for item in theses:
        if (not groups or groups[-1][0] != item.heading or len(groups[-1][1]) == (2 if federal else 4)
                or item.full_slide() or groups[-1][1][0].full_slide()):
            groups.append((item.heading, []))
        groups[-1][1].append(item)
    groups.sort(key=lambda group: bool(re.fullmatch(
        r"(?:выводы|заключение|основные выводы|итоговые выводы)[:.]?",
        group[0].text.strip(), re.I)))
    return [(1, {2: title})] + [
        (9, {18: heading, **{k: t.quote for k, t in zip((8, 27, 16, 21), items)}})
        for heading, items in groups
    ] + [(21, {2: Quote("Спасибо за внимание", -1, -1, 0)})]


def relevance(theses):
    # Cosine similarity between each TF-IDF vector and the report centroid.
    documents = [Counter(re.findall(r"[а-яёa-z]{4,}", t.quote.text.lower())) for t in theses]
    frequency = Counter(word for doc in documents for word in doc)
    center = Counter()
    vectors = []
    for doc in documents:
        vector = {word: count * (1 + log((1 + len(documents)) / (1 + frequency[word])))
                  for word, count in doc.items()}
        norm = sqrt(sum(v*v for v in vector.values())) or 1
        unit = {word: value / norm for word, value in vector.items()}
        center.update(unit)
        vectors.append(unit)
    norm = sqrt(sum(v*v for v in center.values())) or 1
    return {t.id: sum(center[w]*v for w, v in vec.items()) / norm
            for t, vec in zip(theses, vectors)}


def conflict_groups(theses):
    """Compare one number at a time, retaining other qualifiers and exact source offsets."""
    groups = {}
    for item in theses:
        quote = item.quote
        text = quote.text
        if len(re.findall(r"[а-яёa-z]", text.casefold())) < 6:
            continue
        for match in NUM.finditer(text):
            before, after = text[:match.start()], text[match.end():]
            context = " ".join((before + "…" + after).casefold().split()).rstrip(".;")
            key = (item.heading.text.casefold(), context)
            value = re.sub(r"\s", "", match[0]).replace(",", ".")
            group = groups.setdefault(key, {"label": before + "…" + after, "values": {}})
            group["values"].setdefault(value, []).append({
                "number": match[0], "line": quote.line, "start": quote.start + match.start(),
                "end": quote.start + match.end(), "quote": text
            })
    conflicts = []
    for group in groups.values():
        if len(group["values"]) > 1:
            entries = [row for rows in group["values"].values() for row in rows]
            conflicts.append({"label": group["label"], "entries": sorted(entries, key=lambda row: row["start"])})
    return conflicts


def conflict_lines(groups):
    return sorted({tuple(sorted({row["line"] for row in group["entries"]})) for group in groups})


def possible_conflicts(theses):
    return conflict_lines(conflict_groups(theses))


def choose_local(theses, limit):
    weights = relevance(theses)
    def score(item):
        return (weights[item.id] * 3 + bool(NUM.search(item.quote.text))
                + bool(re.search(r"итог|результат|план|предлага|риск|задач|необходим",
                                 item.quote.text, re.I)))
    groups = {}
    seen = set()
    for item in theses:
        key = (item.heading.text, item.quote.text.casefold())
        if key not in seen:
            seen.add(key)
            groups.setdefault(item.heading, []).append(item)
    ranked = [sorted(group, key=score, reverse=True) for group in groups.values()]
    picks = [row[i].id for i in range(max(map(len, ranked))) for row in ranked if i < len(row)]
    return picks[:limit]


def verify_quote(quote, source):
    if quote.start < 0:
        if NUM.search(quote.text) or quote.text not in (GENERIC_TITLE, "Спасибо за внимание"):
            raise ValueError("Проверка отклонена: обнаружен текст без источника.")
    elif source[quote.start:quote.end] != quote.text:
        raise ValueError("Проверка отклонена: текст отличается от исходника.")


def audit_text(slide, shape, quote, source):
    verify_quote(quote, source)
    return [{"slide": slide, "shape": shape, "number": m[0], "line": quote.line,
             "start": quote.start + m.start(), "end": quote.start + m.end(), "quote": quote.text}
            for m in NUM.finditer(quote.text)]



FEDERAL_CAP = 10

def brief_selection(title, candidates, model_ids, slide_limit=FEDERAL_CAP, ranking=None):
    """Prioritize outcomes and decisions, then fill remaining space by relevance."""
    weights = relevance(candidates)
    model_ids = set(model_ids or [])
    bonus = {key: 4 / (1 + i / 5) for i, key in enumerate(ranking or [])}
    def priority(item):
        heading = item.heading.text.lower()
        sentence = item.quote.text.lower()
        return (bonus.get(item.id, 0) + weights[item.id] * 2 + 2 * (item.id in model_ids)
                + 3 * bool(re.search("итог|результат|вывод|заключ|решени|следующ|приоритет", heading))
                + 2 * bool(re.search("планир|предлага|необходим|риск|проблем|достиг|составил", sentence))
                + bool(NUM.search(sentence)) - 2 * item.full_slide())

    ranked = sorted(candidates, key=priority, reverse=True)
    by_heading = {}
    seen = set()
    for item in ranked:
        key = (item.heading.text.casefold(), item.quote.text.casefold())
        if key not in seen:
            by_heading.setdefault(item.heading, []).append(item)
            seen.add(key)
    chosen = []
    capacity = (slide_limit - 2) * 2
    for rank in range(capacity):
        for group in by_heading.values():
            if rank >= len(group):
                continue
            trial = sorted(chosen + [group[rank]], key=lambda t: t.id)
            if len(pack(title, trial, True)) <= slide_limit:
                chosen = trial
            if len(chosen) == capacity:
                return chosen
    return chosen


def speaker_notes(plan):
    result = []
    for index, (variant, fields) in enumerate(plan):
        if variant == 1:
            lines = ["Уважаемые коллеги, представлю основные положения доклада «" + fields[2].text + "»."]
            topics = list(dict.fromkeys(f[18].text for v, f in plan if v == 9 and f[18].line))
            if topics:
                lines.append("Сегодня рассмотрим следующие темы — " + ", ".join(topics[:3]) + ".")
        elif variant == 21:
            lines = ["Спасибо за внимание. Готовы ответить на ваши вопросы."]
        else:
            items = list(fields.values())[1:]
            lines = [item.text for item in items]
            if index + 1 < len(plan) - 1:
                following = plan[index + 1][1][18].text
                if following != fields[18].text:
                    lines.append("Теперь перейдём к разделу «" + following + "».")
            else:
                lines.insert(0, "В завершение отмечу главное.")
        result.append(lines)
    return result
