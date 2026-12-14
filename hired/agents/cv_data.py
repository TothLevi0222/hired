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
from . import fact_checker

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
    seen: set[str] = set()  # ugyanaz a sor (normalizálva) csak egyszer szerepel
    for field in order:
        if field == "summary":
            body = [data.summary.strip()] if data.summary.strip() else []
        else:
            items = list(getattr(data, field))
            structured = [i for i in items if i.bullets or i.org or i.start or i.end]
            if field in ("education", "experience") and all(_year(i) >= 0 for i in structured):
                structured.sort(key=lambda i: -_year(i))
            if field not in ("skills", "languages"):
                # az egysoros tétel a szakasz elején áll, hogy ne látszódjon egy másik tétel pontjának
                items = [i for i in items if i not in structured] + structured
            render_one = {"skills": _render_skill, "languages": _render_language}.get(field, _render_item)
            body = []
            for line in (line for item in items for line in render_one(item)):
                key = re.sub(r"[\W_]+", " ", ci._plain(re.sub(r"^(?:#{1,6}|[-*•+])\s*", "", line))).strip()
                if key and key in seen:
                    continue
                seen.add(key)
                body.append(line)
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


# --- tényvédelem mezőnként ---------------------------------------------------------------------


class _Sources:
    """A felhasználó üzenetei (1-től számozva). Egy mezőt előbb a megjelölt forrásüzenetei alapján
    ellenőrzünk; ha ott nem igazolható, a teljes szöveg alapján (így a védelem legalább olyan erős,
    mint üzenetek nélkül, de a forrás pontosabb)."""

    def __init__(self, user_messages: list[str]) -> None:
        self.messages = user_messages
        text = "\n".join(user_messages)
        self.all = text + "\n" + " ".join(sorted(ci.exam_levels(text)))
        self.retracted = ci.retracted_words(text)

    def cited(self, src: list[int]) -> str:
        texts = [self.messages[i - 1] for i in src if isinstance(i, int) and 1 <= i <= len(self.messages)]
        text = "\n".join(texts)
        return text + "\n" + " ".join(sorted(ci.exam_levels(text))) if text else ""

    def check(self, markdown: str, src: list[int]) -> list[tuple[str, str]]:
        cited = self.cited(src)
        # a visszavont adat („nem X, hanem Y”) a forrásüzenetben még szerepelhet: azt a teljes szöveg dönti el
        retracted = any(re.search(rf"(?<!\w){re.escape(w)}", markdown, re.I) for w in self.retracted)
        if cited and not retracted and not ci.unconfirmed(markdown, cited):
            return []
        return ci.unconfirmed(markdown, self.all)


def _clean(markdown: str, problems: list[tuple[str, str]], prefix: str) -> str:
    """A hibás rész kivétele egy egysoros mezőből; ami marad, a mező új értéke."""
    cleaned = ci.remove_unconfirmed(markdown, problems).splitlines()
    line = next((l for l in cleaned if l.startswith(prefix)), "")
    return line[len(prefix):].strip(" ,;–-") if line else ""


# A készségcsoport címe szerkezet, nem tény: csak ebből a listából lehet (ékezet nélkül, kisbetűvel).
SKILL_GROUPS = {
    "programozas", "programozasi nyelvek", "programnyelvek", "keretrendszerek", "webfejlesztes", "adatbazisok",
    "verziokezeles", "fejlesztoi eszkozok", "eszkozok", "szoftverek", "programok", "irodai szoftverek",
    "irodai programok", "tervezes", "tervezoi eszkozok", "gepek", "jogositvanyok", "jogositvany",
    "engedelyek", "szakmai ismeretek", "egyeb",
}


def user_languages(floor: CvData) -> list[CvItem]:
    """A nyelvek a felhasználó nyelvi válaszából, nyelvenként, a saját szavaival („angol középfokú
    nyelvvizsga, német alapfok” → Angol – középfokú nyelvvizsga; Német – alapfok). A KER-szintet a
    rögzített táblázat teszi mellé (add_exam_levels), nem a modell – élesben „Középfokú” lett a B2-ből,
    és a német kimaradt."""
    items: list[CvItem] = []
    for item in floor.languages:
        text = " ".join(p for p in (item.title, item.level) if p)
        starts = [m for m in ci._WORD.finditer(text) if ci._language_of(m.group())]
        for number, (match, after) in enumerate(zip(starts, starts[1:] + [None])):
            level = text[match.end(): after.start() if after else len(text)].strip(" ,;.–-")
            level = re.sub(r"^(nyelv|nyelvből|nyelven)\b\s*", "", level, flags=re.I)
            before = text[:match.start()].strip(" ,;.–-") if number == 0 else ""
            if _LEVEL.search(before) and not _LEVEL.search(level):  # „anyanyelvem magyar”
                level = before
            items.append(CvItem(title=match.group()[:1].upper() + match.group()[1:], level=level, src=item.src))
    # csak ha minden szint tartalmas; különben („angolul és németül beszélek, mindkettőt középfokon”) a modellé marad
    return items if items and all(_LEVEL.search(i.level) and len(i.level) <= 40 for i in items) else []


_LEVEL = re.compile(r"\b[ABC][12]\b|alapf|középf|kozepf|felsőf|felsof|anyanyelv|nyelvvizsg|kezdő|kezdo|haladó|"
                    r"halado|folyékony|folyekony|társalgási|tarsalgasi|beszélgetés|beszelgetes|alapszint", re.I)


def verify(data: CvData, user_messages: list[str]) -> tuple[CvData, list[tuple[str, str]]]:
    """Mezőnkénti tényvédelem: ami nem a felhasználótól jön, kiesik – csak az a mező, felsoroláspont vagy
    tagmondat, a tétel többi része marad. (ellenőrzött adat, kivett elemek)"""
    sources = _Sources(user_messages)
    found: list[tuple[str, str]] = []
    out = data.model_copy(deep=True)

    def field(markdown: str, src: list[int], prefix: str, value: str) -> str:
        if not value.strip():
            return ""
        problems = sources.check(markdown, src)
        if not problems:
            return value.strip()
        found.extend(p for p in problems if p not in found)
        return _clean(markdown, problems, prefix)

    out.name = field(f"# {out.name}", out.name_src, "# ", out.name)
    out.contacts = [c for c in (field(f"{c}", out.contacts_src, "", c) for c in out.contacts) if c]
    out.summary = field(f"## Szakmai összefoglaló\n{out.summary}", out.summary_src, "", out.summary)
    titles = dict(SECTIONS)
    for name in ("education", "experience", "projects", "other"):
        kept = []
        for item in getattr(out, name):
            section = f"## {titles[name]}\n"
            item.title = field(f"{section}### {item.title}", item.src, "### ", item.title)
            item.org = field(f"{section}### {item.org}", item.src, "### ", item.org)
            item.place = field(f"{section}### {item.place}", item.src, "### ", item.place)
            item.start = field(f"{section}### {item.start}", item.src, "### ", item.start)
            if not (item.end.strip().lower() == "jelenleg" and ongoing(
                    CvData(experience=[item.model_copy(update={"end": ""})]), user_messages).experience[0].end):
                item.end = field(f"{section}### {item.end}", item.src, "### ", item.end)  # „óta” = jelenleg
            # a tétel saját nevei: a cég szavai és a címben lévő technológia/rövidítés
            names = frozenset(
                ci._plain(w) for w in ci._WORD.findall(item.org) if w[:1].isupper()
            ) | frozenset(
                ci._plain(t) for t in re.findall(r"[\w+#.]+", item.title) if fact_checker._is_distinctive_token(t, first=False)
            )
            bullets = []
            for bullet in item.bullets:
                value = field(f"{section}- {bullet}", item.src, "- ", bullet)
                # a tétel nevei és a pont nevei együtt kellett, hogy elhangozzanak
                if value and ci.unrelated_entities(value, sources.all.splitlines(), names):
                    found.append(("sentence", value))
                    value = ""
                if value:
                    bullets.append(value)
            item.bullets = bullets
            if item.title or item.org or item.bullets:
                kept.append(item)
        setattr(out, name, kept)
    skills = []
    for item in out.skills:
        said_title = all(ci._Said(sources.all).has(w) for w in ci._WORD.findall(item.title))
        if item.title.strip() and ci._plain(item.title.strip(" :")) not in SKILL_GROUPS and not said_title:
            found.append(("word", item.title))  # „Gépészmérnöki alapismertető:”, „Irodái késznevek:” (élesben)
            item.title = ""
        claims = [w for w in ci._WORD.findall(item.title) if any(ci._plain(w).startswith(r) for r in ci.CLAIM_ROOTS)]
        if claims and not all(ci._Said(sources.all).has_root(next(r for r in ci.CLAIM_ROOTS if ci._plain(w).startswith(r))) for w in claims):
            found.append(("claim", item.title))
            item.title = ""  # „Vezetői készségek:” – a csoportcím sem lehet új tulajdonság
        item.bullets = [v for v in (field(f"## Készségek\n- {s}", item.src, "- ", s) for s in item.bullets) if v]
        if item.bullets:
            skills.append(item)
    out.skills = skills
    languages = []
    for item in out.languages:
        line = " – ".join(p for p in (item.title, item.level) if p)
        problems = sources.check(f"## Nyelvek\n- {line}", item.src)
        if problems:
            found.extend(p for p in problems if p not in found)
            item.level = ""  # a szint esik ki; ha a nyelv maga sem a felhasználótól jön, az egész
            if sources.check(f"## Nyelvek\n- {item.title}", item.src):
                continue
        if item.title:
            languages.append(item)
    out.languages = languages
    return out, found


_SENTENCE_SPLIT = re.compile(r"(?<!\bkb\.)(?<!\bpl\.)(?<!\bstb\.)(?<!\bill\.)(?<=[.!?])\s+(?=[A-ZÁÉÍÓÖŐÚÜŰ0-9])")
# Nem tartalom: kihagyás („– nincs”), javító mondat („nem X, hanem Y”), mellékes megjegyzés („Bocsi, …”).
_NOT_CONTENT = re.compile(r"^[^:]{0,30}:?\s*[–-]?\s*(nincs|nincsen|nincs több|-+)\W*$|\bnem\b.{0,60}\bhanem\b|^\W*hanem\b", re.I)


def _not_content(text: str) -> bool:
    return bool(_NOT_CONTENT.search(text) or ci.ASIDE.match(text) or ci.correction(text))


def ongoing(data: CvData, user_messages: list[str]) -> CvData:
    """„2018 óta vezető fejlesztő vagyok az Optitechnél” → 2018–jelenleg (élesben „(2018)” lett belőle).
    Csak ha ugyanabban az üzenetben a tétel neve is szerepel – a „jelenleg” a felhasználó „óta”-ja."""
    out = data.model_copy(deep=True)
    for item in [*out.education, *out.experience, *out.projects, *out.other]:
        name = ci._plain((ci._WORD.findall(item.org or item.title) or [""])[0])[:5]
        if not re.fullmatch(r"(?:19|20)\d\d", item.start.strip()) or item.end.strip() or len(name) < 3:
            continue
        since = re.compile(rf"\b{item.start.strip()}\s*(?:óta|[-‑]?t[óő]l kezdve)\b", re.I)
        if any(since.search(text) and name in ci._plain(text) for text in user_messages):
            item.end = "jelenleg"
    return out


_RANGE = re.compile(r"\s*\b(?:19|20)\d\d\s*[–-]\s*(?:(?:19|20)\d\d|jelenleg)\b\s*")


def _sort_bullets(items: list[CvItem]) -> list[CvItem]:
    """Egy pont egy tételé: a másik tétel cégét említő pont oda kerül (élesben az Optitech mondatai a
    DataSoft alatt álltak), és a pontban a címétől eltérő időszak nem maradhat (élesben a cím 2020–2021,
    a pont 2019–2021 volt) – az időszakot a cím mondja."""
    def key(item: CvItem) -> str:
        return ci._plain((ci._WORD.findall(item.org) or [""])[0])[:5]

    keys = [key(item) for item in items]
    moved: list[list[str]] = [[] for _ in items]
    for index, item in enumerate(items):
        kept = []
        for bullet in item.bullets:
            plain = ci._plain(bullet)
            owner = next((j for j, k in enumerate(keys) if len(k) >= 3 and j != index and k in plain
                          and not (keys[index] and keys[index] in plain)), None)
            if period(item) and any(m.group().strip().replace("-", "–") != period(item) for m in _RANGE.finditer(bullet)):
                bullet = _RANGE.sub(" ", bullet).strip(" ,;")
                bullet = bullet[:1].upper() + bullet[1:]
            if owner is None:
                kept.append(bullet)
            elif bullet not in items[owner].bullets:
                moved[owner].append(bullet)
        item.bullets = [b for b in kept if b]
    for item, extra in zip(items, moved):
        item.bullets += extra
    return items


def tidy(data: CvData) -> CvData:
    """Rendrakás minden úton (modell, szabályalapú kérdező, tartalék): a mellékes, javító és „nincs”-féle sor
    kiesik, a többmondatos egysoros tétel mondatonként külön tétel lesz (egy pont egy tény)."""
    out = data.model_copy(deep=True)
    for name in ("education", "experience", "projects", "other"):
        items: list[CvItem] = []
        for item in getattr(out, name):
            item.bullets = [b for b in item.bullets if not _not_content(b)]
            if item.bullets or item.org or item.start or item.end:
                if not _not_content(item.title) or item.org:
                    items.append(item)
                continue
            for sentence in _SENTENCE_SPLIT.split(item.title):
                sentence = sentence.strip().rstrip(".")
                if sentence and not _not_content(sentence):
                    items.append(CvItem(title=sentence, src=item.src))
        setattr(out, name, _sort_bullets(items))
    for item in out.skills:
        item.bullets = [b for b in item.bullets if not _not_content(b)]
    out.skills = [item for item in out.skills if item.bullets]
    out.languages = [item for item in out.languages if not _not_content(f"{item.title} {item.level}")]
    if _not_content(out.summary):
        out.summary = ""
    return out


def _missing(text: str, have: "ci._Said") -> bool:
    """Hiányzik-e az önéletrajzból egy elmondott mondat: a neve (nagybetűs szó a mondat belsejében,
    rövidítés, technológia) nincs benne, vagy a tartalmas szavainak több mint a fele hiányzik. Az évszám
    nem kulcs: a szóegyeztetés nem látja, és élesben emiatt minden körben újra bekerült a mondat."""
    words = ci._WORD.findall(text)
    # a mondat eleji szó is név, ha nagybetűs szó követi („Debreceni Egyetem”)
    names = [w for i, w in enumerate(words) if w[:1].isupper() and len(w) >= 3
             and (i or (len(words) > 1 and words[1][:1].isupper()))]
    names += [t for t in re.findall(r"[\w+#.]+", text) if fact_checker._is_distinctive_token(t.strip("."), first=False)]
    if any(not have.grounded(name.strip(".")) for name in names):  # „Lidlnél” ↔ „Lidl”
        return True
    # szám (évszámon kívül: azt a cím időszaka hordozza) – „kb. 20 csoporttársam használta”
    if any(int(n) not in have.numbers for n in re.findall(r"\d+", text) if not 1900 <= int(n) <= 2099):
        return True
    content = [w for w in words if len(ci._plain(w)) >= 4 and w.lower() not in ci._CONNECTORS
               and not ci._plain(w).startswith(ci.WORDING_ROOTS)]
    return bool(content) and 2 * sum(not have.grounded(w) for w in content) >= len(content)


def _content(data: CvData) -> "ci._Said":
    """Az önéletrajz tartalma szakaszcímek és elérhetőség nélkül (a „Szakmai” cím ne „igazolja” a
    „szakiskola” szót, a „Debrecen” város a „Debreceni Egyetem”-et)."""
    text = render(data.model_copy(update={"contacts": []}))
    return ci._Said("\n".join(line for line in text.splitlines() if not line.startswith("## ")))


def fill_missing_facts(data: CvData, floor: CvData) -> CvData:
    """Padló: amit a felhasználó elmondott, de a modell kihagyott, mondatonként, a saját szavaival kerül be
    (minden mondat külön tétel – így két munkahely nem kerül egy pontba). Csak a hiányzó mondat kerül be,
    egyszer: ami már szerepel, nem ismétlődik."""
    out = data.model_copy(deep=True)
    if not out.name.strip():
        out.name, out.name_src = floor.name, floor.name_src
    if not out.summary.strip():
        out.summary, out.summary_src = floor.summary, floor.summary_src
    have = _content(out)
    for name in ("education", "experience", "projects", "other"):
        for item in getattr(floor, name):
            for sentence in _SENTENCE_SPLIT.split(item_heading(item) or " ".join(item.bullets)):
                sentence = sentence.strip().rstrip(".")
                if sentence and _missing(sentence, have):
                    # a már meglévő tétel cégét említő mondat annak pontja lesz (időszak nélkül: azt a cím mondja)
                    plain = ci._plain(sentence)
                    # a teljes cégnév kell („Szegedi Tudományegyetem” ≠ „Szegedi Radnóti Miklós Gimnázium”);
                    # a vessző utáni hely („Lidl, Győr”) nem; a toldalék belefér („lidlnel” ⊃ „lidl”)
                    owner = next((i for i in getattr(out, name) if len(key := ci._plain(i.org.split(",")[0]).strip()) >= 3
                                  and key in plain), None)
                    if owner is not None:
                        bullet = _RANGE.sub(" ", sentence).strip(" ,;")
                        owner.bullets.append(bullet[:1].upper() + bullet[1:])
                        owner.src = sorted(set(owner.src) | set(item.src))
                    else:
                        getattr(out, name).append(CvItem(title=sentence, src=item.src))
                    have = _content(out)
    for item in floor.skills:
        lost = [skill for skill in item.bullets if _missing(skill, have)]
        if lost:
            out.skills.append(CvItem(bullets=lost, src=item.src))
            have = _content(out)
    for item in floor.languages:
        if _missing(" ".join([item.title, item.level]), have):
            out.languages.append(item)
    return out


def _contact_key(contact: str) -> str:
    """Egy elérhetőség kulcsa: a telefonszám formától független („06 20…” = „+36 20…”)."""
    spans = ci.phone_spans(contact)
    return spans[0][2] if spans else ci._plain(contact).strip()


def _same_item(a: CvItem, b: CvItem) -> bool:
    for x, y in ((a.org, b.org), (a.title, b.title)):
        x, y = ci._plain(x).strip(), ci._plain(y).strip()
        if x and y and (x == y or x in y or y in x):
            return True
    return False


def merge(previous: CvData, new: CvData) -> CvData:
    """A már ellenőrzött adat nem veszhet el attól, hogy a modell egy körben kihagyja: az előző körben
    meglévő, az újban hiányzó tétel visszakerül. (A törlés kérése ritka; betöltés után a szövegmezőben
    bármi törölhető.)"""
    out = new.model_copy(deep=True)
    for scalar in ("name", "summary"):
        if not getattr(out, scalar).strip() and getattr(previous, scalar).strip():
            setattr(out, scalar, getattr(previous, scalar))
            setattr(out, f"{scalar}_src", getattr(previous, f"{scalar}_src"))
    known = {_contact_key(c) for c in out.contacts}
    out.contacts += [c for c in previous.contacts if _contact_key(c) not in known]
    for name in ("education", "experience", "projects", "other", "languages"):
        items = getattr(out, name)
        items += [p for p in getattr(previous, name) if not any(_same_item(p, n) for n in items)]
    have = [ci._plain(s) for item in out.skills for s in item.bullets]
    for item in previous.skills:
        # egy készség akkor is megvan, ha egy hosszabb sor része („Excel” ⊂ „Excel, B kategóriás jogosítvány”)
        lost = [s for s in item.bullets if not any(ci._plain(s) in h or h in ci._plain(s) for h in have)]
        if lost:
            out.skills.append(CvItem(title=item.title, bullets=lost, src=item.src))
    return out
