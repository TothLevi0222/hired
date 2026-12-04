"""Az önéletrajz strukturált adatmodellje: megjelenítés, visszaolvasás és mezőnkénti tényvédelem.

A modell nem Markdownt ír, hanem CvData-t (mezők, tételek, és mindegyikhez a forrás: a felhasználó mely
üzenetéből jön). A Markdownt a kód állítja elő (render), determinisztikusan: a sorrend, a dátumforma, a
fordított időrend, a nyelvvizsga-szint és a telefonszám formája innen jön, nem a modelltől.

A tényvédelem mezőnként dolgozik (verify): egy hibás mező vagy tagmondat kiesik, a tétel többi része – a
cég, az iskola – megmarad. A már ellenőrzött tétel nem veszhet el attól, hogy a modell egy körben kihagyja
(merge): az önéletrajzot a böngésző tartja, és minden körben visszaküldi.

A parse a régi utakhoz kell (szabályalapú kérdező, tartalék, régi böngésző): Markdownból CvData.
"""

from __future__ import annotations

import re

from ..models import CvData, CvItem
from . import cv_interviewer as ci

# szakasz → (CvData-mező, cím)
SECTIONS = (
    ("summary", "Szakmai összefoglaló"),
    ("education", "Tanulmányok"),
    ("experience", "Munkatapasztalat"),
    ("projects", "Projektek"),
    ("skills", "Készségek"),
    ("languages", "Nyelvek"),
    ("other", "Egyéb"),
)
_TOPIC_FIELD = {
    "cel": "summary", "tanulmanyok": "education", "tapasztalat": "experience", "projektek": "projects",
    "keszsegek": "skills", "nyelvek": "languages", "egyeb": "other",
}
_PERIOD = re.compile(r"\s*\(([^()]*\d[^()]*|[^()]*(?:jelenleg|óta|nyár|nyara)[^()]*)\)\s*$", re.I)


# --- megjelenítés ---------------------------------------------------------------------------


def period(item: CvItem) -> str:
    start, end = item.start.strip(), item.end.strip()
    if start and end and start != end:
        return f"{start}–{end}"
    return start or end


def item_heading(item: CvItem) -> str:
    where = ", ".join(part for part in (item.org.strip(), item.place.strip()) if part)
    text = " – ".join(part for part in (item.title.strip(), where) if part)
    when = period(item)
    return f"{text} ({when})" if text and when else text or when


def _render_item(item: CvItem) -> list[str]:
    heading = item_heading(item)
    bullets = [f"- {b.strip()}" for b in item.bullets if b.strip()]
    if not heading:
        return bullets
    if not bullets and not (item.org or item.start or item.end):
        return [f"- {heading}"]  # egyszerű tétel (pl. a szó szerinti módban egy sor)
    return [f"### {heading}"] + bullets


def _render_skill(item: CvItem) -> list[str]:
    skills = [b.strip() for b in item.bullets if b.strip()]
    if item.title.strip() and skills:
        return [f"- {item.title.strip()}: {', '.join(skills)}"]
    return [f"- {s}" for s in skills] or ([f"- {item.title.strip()}"] if item.title.strip() else [])


def _render_language(item: CvItem) -> list[str]:
    text = " – ".join(part for part in (item.title.strip(), item.level.strip()) if part)
    return [f"- {text}"] if text else []


def _year(item: CvItem) -> int:
    return ci._latest_year(f"{item.start} {item.end}")


def render(data: CvData) -> str:
    """A CvData Markdownként: a szerkezet, a sorrend és a forma a kódé, a tartalom a felhasználóé."""
    lines: list[str] = []
    if data.name.strip():
        lines.append(f"# {data.name.strip()}")
    contacts = [c.strip() for c in data.contacts if c.strip()]
    if contacts:
        lines.append(" · ".join(contacts))
    order = [field for field, _title in SECTIONS]
    # pályakezdőnél a tanulmányok, tapasztaltnál (2+ munkahely) a munkatapasztalat áll elöl
    if len([i for i in data.experience if item_heading(i)]) >= 2:
        order.remove("experience")
        order.insert(order.index("education"), "experience")
    titles = dict(SECTIONS)
    for field in order:
        if field == "summary":
            body = [data.summary.strip()] if data.summary.strip() else []
        else:
            items = list(getattr(data, field))
            if field in ("education", "experience") and all(_year(i) >= 0 for i in items):
                items.sort(key=lambda i: -_year(i))
            render_one = {"skills": _render_skill, "languages": _render_language}.get(field, _render_item)
            body = [line for item in items for line in render_one(item)]
        if body:
            lines += ["", f"## {titles[field]}"] + body
    return ci._finish("\n".join(lines)) if lines else ""


# --- visszaolvasás Markdownból ------------------------------------------------------------------


def _parse_heading(text: str) -> CvItem:
    item = CvItem()
    when = _PERIOD.search(text)
    if when:
        text = text[: when.start()].strip()
        span = re.split(r"\s*[–-]\s*", when.group(1), maxsplit=1)
        item.start, item.end = (span[0].strip(), span[1].strip()) if len(span) == 2 else (span[0].strip(), "")
    title, _sep, org = text.partition(" – ")
    item.title, item.org = title.strip(), org.strip()
    return item


def parse(markdown: str) -> CvData:
    """Markdown → CvData (a régi utakhoz: szabályalapú kérdező, tartalék, régi böngésző)."""
    data = CvData()
    field = None
    item: CvItem | None = None
    for raw in markdown.splitlines():
        line = raw.strip()
        if not line:
            continue
        heading = ci._HEADING_LINE.match(line)
        if heading and len(heading.group(1)) == 1:
            data.name = heading.group(2).strip()
        elif heading and len(heading.group(1)) == 2:
            topic = next((t for t, p in ci._SECTION_TOPICS if re.search(p, heading.group(2), re.I)), "egyeb")
            field, item = _TOPIC_FIELD.get(topic, "other"), None
        elif field is None:
            data.contacts += [c.strip() for c in re.split(r"\s+·\s+", line) if c.strip()]
        elif field == "summary":
            data.summary = f"{data.summary} {line}".strip()
        elif heading:  # ###
            item = _parse_heading(heading.group(2))
            getattr(data, field).append(item)
        else:
            text = ci._LINE_START.sub("", line).strip()
            if field == "skills":
                label, colon, rest = text.partition(":")
                if colon and len(label.split()) <= 4:
                    data.skills.append(CvItem(title=label.strip(), bullets=[s.strip() for s in rest.split(",") if s.strip()]))
                else:
                    data.skills.append(CvItem(bullets=[text]))
            elif field == "languages":
                parts = re.split(r"\s+[–-]\s+|:\s*", text, maxsplit=1)
                data.languages.append(CvItem(title=parts[0].strip(), level=parts[1].strip() if len(parts) > 1 else ""))
            elif item is not None and _BULLET.match(raw):
                item.bullets.append(text)
            else:
                getattr(data, field).append(CvItem(title=text))
    return data


_BULLET = re.compile(r"^\s*[-*•+]\s+")
