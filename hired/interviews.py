"""Interjúfigyelő: a postafiókban talált interjúmeghívókból naptár (.ics) lesz.

A HIRED (amíg fut) időközönként átnézi a saját postafiók utolsó napjainak leveleit – csak
olvasásra –, és a felismert interjúkat egy naptárfeedbe teszi (/api/interviews.ics). A feedre
az Apple Naptár, a Thunderbird vagy az asztali Outlook fel tud iratkozni, és magától frissül;
egy-egy interjú egy kattintással a Google Naptárba vagy bármelyik naptárba is felvehető.

Naptárba csak az kerül magától, aminek az időpontja a levélből igazolható (csatolt
naptármeghívó, vagy a modell szó szerinti idézete, amit a kód ellenőriz). A többi
„ellenőrizendő”: a felületen egy kattintással jóváhagyható vagy elvethető.
Az adatok csak ezen a gépen vannak (data/local/interjuk.json, nincs verziókezelve).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import urlencode

from .agents import interview_finder as finder
from .llm import LLM, LLMError
from .models import InterviewExtract
from .sources import InboxMail, MailboxError

# Az interjúk állapota a felületen és a naptárban.
IN_CALENDAR = "naptarban"  # igazolt időpont: benne van a naptárfeedben
TO_CHECK = "ellenorizendo"  # van időpont, de a levélből nem igazolható: jóváhagyásra vár
CHOOSE = "idopontvalasztas"  # interjúra hívnak, de időpontot kell választani / javasolni
CANCELLED = "lemondva"  # lemondták: a naptárban „lemondva” lesz
DISMISSED = "elvetve"  # a felhasználó elvetette (téves találat)
ACTIVE = (IN_CALENDAR, TO_CHECK)

DEFAULT_MINUTES = 60
TZID = "Europe/Budapest"
_FREE_MAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "freemail.hu", "citromail.hu", "icloud.com"}
_LEGAL = re.compile(r"\b(?:kft|zrt|nyrt|bt|kkt|ltd|inc|gmbh|llc|plc|co)\b\.?", re.I)


def _company_key(company: str) -> str:
    return re.sub(r"[^\w]+", " ", _LEGAL.sub(" ", company.lower())).strip()


def _domain(sender: str) -> str:
    address = finder._address(sender)
    domain = address.rsplit("@", 1)[-1] if address else ""
    return "" if domain in _FREE_MAIL else domain


def _display_name(sender: str) -> str:
    return sender.split("<")[0].strip().strip('"') or finder._address(sender)


class InterviewStore:
    """A felismert interjúk és a már átnézett levelek azonosítói (hogy egy levelet ne
    küldjünk kétszer a modellnek). path=None: csak a memóriában (demó)."""

    MAX_SEEN = 3000

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self.items: list[dict] = []
        self.seen: list[str] = []
        self.last_scan = ""
        self.last_error = ""
        self.lock = asyncio.Lock()
        if path and path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                self.items = list(data.get("items", []))
                self.seen = list(data.get("seen", []))
                self.last_scan = str(data.get("last_scan", ""))
            except (OSError, ValueError):
                pass  # sérült fájl: elölről kezdjük (a postafiók megvan, újra átnézzük)

    def save(self) -> None:
        if self.path is None:
            return
        self.seen = self.seen[-self.MAX_SEEN :]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(
            json.dumps({"items": self.items, "seen": self.seen, "last_scan": self.last_scan}, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        os.replace(temp, self.path)

    def get(self, item_id: str) -> dict | None:
        return next((item for item in self.items if item["id"] == item_id), None)

    def visible(self) -> list[dict]:
        shown = [item for item in self.items if item["status"] != DISMISSED]
        return sorted(shown, key=lambda item: (item.get("start") or "9999", item["found_at"]))


    def clear(self) -> None:
        """Minden tárolt interjúadat és az átnézett levelek listájának törlése (a fájllal együtt)."""
        self.items, self.seen, self.last_scan, self.last_error = [], [], "", ""
        if self.path is not None:
            self.path.unlink(missing_ok=True)


# --- hozzájárulás az adatkezeléshez -------------------------------------------------------------
# A saját postafiókot az interjúfigyelő csak kifejezett megerősítés után olvassa. A hozzájárulás
# egy postafiókra ÉS egy címzettre (modellszolgáltatóra) szól: ha bármelyik változik, vagy az
# adatkezelési tájékoztató új változata jelenik meg, újra meg kell erősíteni.

CONSENT_VERSION = 1


class Consent:
    def __init__(self, path: Path | None) -> None:
        self.path = path
        self.record: dict = {}
        if path and path.is_file():
            try:
                self.record = dict(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                self.record = {}  # sérült fájl: nincs hozzájárulás

    def granted_for(self, address: str, recipient: str) -> bool:
        record = self.record
        return (
            bool(address)
            and record.get("version") == CONSENT_VERSION
            and str(record.get("address", "")).lower() == address.strip().lower()
            and record.get("recipient") == recipient
        )

    def grant(self, address: str, recipient: str) -> None:
        self.record = {
            "version": CONSENT_VERSION,
            "address": address.strip(),
            "recipient": recipient,
            "granted_at": datetime.now().isoformat(timespec="seconds"),
        }
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.record, ensure_ascii=False, indent=1), encoding="utf-8")

    def revoke(self) -> None:
        self.record = {}
        self.pending = None
        if self.path is not None:
            self.path.unlink(missing_ok=True)

    # Ha a felhasználó még a postafiók megadása előtt erősít meg (ez az első lépés), a hozzájárulás
    # „függőben” marad: csak a memóriában, rövid ideig, és csak arra a postafiókra lesz érvényes,
    # amelyet közvetlenül utána beállít. Addig semmit nem olvasunk.
    pending: tuple[str, datetime] | None = None
    PENDING_MINUTES = 30

    def grant_pending(self, recipient: str) -> None:
        self.pending = (recipient, datetime.now() + timedelta(minutes=self.PENDING_MINUTES))

    def has_pending(self, recipient: str) -> bool:
        return self.pending is not None and self.pending[0] == recipient and datetime.now() < self.pending[1]

    def bind_pending(self, address: str, recipient: str) -> bool:
        """A függő hozzájárulás az éppen beállított postafiókra (ha még érvényes)."""
        if not self.has_pending(recipient):
            self.pending = None
            return False
        self.pending = None
        self.grant(address, recipient)
        return True


# --- egy levél feldolgozása ---------------------------------------------------------------------

def _end_of(start: datetime, minutes: int) -> datetime:
    return start + timedelta(minutes=minutes if 10 <= minutes <= 600 else DEFAULT_MINUTES)


def _match(store: InterviewStore, company: str, mail: InboxMail) -> dict | None:
    """A levélhez tartozó, már felvett interjú (átütemezésnél, lemondásnál): azonos cég vagy
    azonos céges feladódomain; ha több is van, a legkésőbbi."""
    key, domain = _company_key(company), _domain(mail.sender)
    candidates = [
        item for item in store.items
        if item["status"] in ACTIVE
        and ((key and _company_key(item["company"]) == key) or (domain and item.get("domain") == domain))
    ]
    return max(candidates, key=lambda item: item.get("start") or "", default=None)


def apply(store: InterviewStore, mail: InboxMail, extract: InterviewExtract, calendar: dict | None) -> dict | None:
    """Egy levél eredménye a tárolóba: új interjú, átütemezés vagy lemondás. Visszaadja az
    érintett interjút (vagy None-t, ha a levél nem változtatott semmin)."""
    kind = calendar["kind"] if calendar else extract.kind
    if kind == "egyeb":
        return None
    company = extract.company.strip() or _display_name(mail.sender)
    start: datetime | None = None
    end: datetime | None = None
    problem = ""
    source = "naptármeghívó" if calendar else "levél"
    if calendar:
        start, end = calendar["start"], calendar["end"]
    elif kind in ("meghivo", "atutemezes"):
        problem = finder.check(extract, mail)
        try:
            start = datetime.fromisoformat(f"{extract.date.strip()}T{extract.time.strip()}")
        except ValueError:
            start = None
    if start is not None and end is None:
        end = _end_of(start, extract.duration_minutes)
    now = datetime.now().isoformat(timespec="seconds")
    link = finder.safe_link(calendar["online_link"] if calendar else extract.online_link, mail) or finder.meeting_link(mail.body)
    location = (calendar["location"] if calendar and calendar["location"] else extract.location).strip()

    if kind == "lemondas":
        target = _match(store, company, mail)
        if target is None:
            return None
        target.update(status=CANCELLED, sequence=target.get("sequence", 0) + 1, updated_at=now,
                      note=f"Lemondva: „{mail.subject}” ({_display_name(mail.sender)})")
        return target

    if kind == "atutemezes" and start is not None and not problem:
        target = _match(store, company, mail)
        if target is not None:
            old = target.get("start", "")
            if not calendar and extract.duration_minutes <= 0 and old and target.get("end"):
                # Az új levél nem írja a hosszt: marad a korábbi interjú hossza.
                length = datetime.fromisoformat(target["end"]) - datetime.fromisoformat(old)
                end = start + (length if timedelta(minutes=10) <= length <= timedelta(hours=10) else timedelta(minutes=DEFAULT_MINUTES))
            target.update(
                status=IN_CALENDAR, start=start.isoformat(timespec="minutes"), end=end.isoformat(timespec="minutes"),
                location=location or target.get("location", ""), online_link=link or target.get("online_link", ""),
                evidence=extract.evidence.strip(), sequence=target.get("sequence", 0) + 1, updated_at=now,
                note=f"Átütemezve (korábban: {old.replace('T', ' ')})" if old else "Átütemezve",
            )
            return target

    start_text = start.isoformat(timespec="minutes") if start else ""
    if start_text and any(
        item["status"] in ACTIVE + (CANCELLED,) and item.get("start") == start_text and _company_key(item["company"]) == _company_key(company)
        for item in store.items
    ):
        return None  # ugyanaz az interjú egy újabb levélben (pl. visszaigazolás)

    if kind == "idopontvalasztas":
        status, note = CHOOSE, "Időpontot kell választanod vagy javasolnod: válaszolj a levélre."
        start_text, end = "", None
    elif start is None:
        status, note = TO_CHECK, problem or "A levélből nem derül ki pontos időpont."
    elif problem:
        status, note = TO_CHECK, problem + " Nézd meg a levelet, és ha jó, vedd fel a naptárba."
    else:
        status, note = IN_CALENDAR, ""
    item = {
        "id": hashlib.sha1(mail.message_id.encode("utf-8", "replace")).hexdigest()[:12],
        "message_id": mail.message_id,
        "status": status,
        "source": source,
        "company": company[:150],
        "position": extract.position.strip()[:200],
        "start": start_text,
        "end": end.isoformat(timespec="minutes") if end and start_text else "",
        "location": location[:300],
        "online_link": link,
        "contact": (extract.contact.strip() or mail.sender)[:200],
        "evidence": extract.evidence.strip()[:500],
        "subject": mail.subject[:300],
        "sender": mail.sender[:300],
        "domain": _domain(mail.sender),
        "mail_date": mail.sent.isoformat(timespec="minutes") if mail.sent else "",
        "note": note,
        "found_at": now,
        "updated_at": now,
        "sequence": 0,
    }
    if store.get(item["id"]):
        return None
    store.items.append(item)
    return item


async def scan(store: InterviewStore, fetch: Callable[[], list[InboxMail]], llm: LLM) -> dict:
    """A postafiók átnézése. Csak az új (még nem látott), interjúra utaló leveleket nézi meg a modell."""
    async with store.lock:
        store.last_error = ""
        try:
            mails = await asyncio.to_thread(fetch)
        except MailboxError as exc:
            store.last_error = str(exc)
            raise
        seen = set(store.seen)
        candidates = changed = 0
        changes: list[dict] = []
        for mail in sorted(mails, key=lambda m: m.sent.timestamp() if m.sent else 0):
            if mail.message_id in seen:
                continue
            if finder.looks_like_interview(mail):
                candidates += 1
                calendar = finder.from_calendar(mail)
                try:
                    extract = await finder.extract(llm, mail)
                except LLMError as exc:
                    store.last_error = f"A modell nem válaszolt, a levelet később újra megnézem: {exc}"
                    continue  # nem jelöljük átnézettnek: a következő körben újra próbáljuk
                if calendar and extract.kind == "egyeb" and not finder._KEYWORDS.search(f"{mail.subject} {calendar['summary']}"):
                    calendar = None  # más jellegű naptármeghívó (pl. megbeszélés), nem interjú
                result = apply(store, mail, extract, calendar)
                if result is not None:
                    changed += 1
                    changes.append(result)
            store.seen.append(mail.message_id)
            seen.add(mail.message_id)
        store.last_scan = datetime.now().isoformat(timespec="seconds")
        store.save()
        return {"checked": len(mails), "candidates": candidates, "changed": changed, "changes": changes}


async def watch(store: InterviewStore, get_fetch: Callable[[], Callable[[], list[InboxMail]] | None],
                get_llm: Callable[[], LLM], minutes: float) -> None:
    """Háttérfigyelés, amíg a HIRED fut: ha van beállított postafiók, időközönként átnézi."""
    await asyncio.sleep(5)  # az indulást ne lassítsa
    while True:
        fetch = get_fetch()
        if fetch is not None:
            try:
                await scan(store, fetch, get_llm())
            except MailboxError:
                pass  # az ok a store.last_error-ban van, a felület megmutatja
            except Exception as exc:  # a figyelő ne álljon le egy váratlan hibától
                store.last_error = f"Váratlan hiba az interjúfigyelőben: {exc}"
        await asyncio.sleep(max(1.0, minutes) * 60)


# --- naptár (.ics) és Google Naptár-link -------------------------------------------------------

_VTIMEZONE = [
    "BEGIN:VTIMEZONE", f"TZID:{TZID}",
    "BEGIN:DAYLIGHT", "TZOFFSETFROM:+0100", "TZOFFSETTO:+0200", "TZNAME:CEST",
    "DTSTART:19700329T020000", "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU", "END:DAYLIGHT",
    "BEGIN:STANDARD", "TZOFFSETFROM:+0200", "TZOFFSETTO:+0100", "TZNAME:CET",
    "DTSTART:19701025T030000", "RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU", "END:STANDARD",
    "END:VTIMEZONE",
]


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\n").replace("\n", "\\n")


def _fold(line: str) -> str:
    """75 bájtos sorok (RFC 5545), több bájtos karaktert nem vágunk ketté."""
    parts, current = [], ""
    for char in line:
        limit = 75 if not parts else 74
        if len((current + char).encode("utf-8")) > limit:
            parts.append(current)
            current = char
        else:
            current += char
    parts.append(current)
    return "\r\n ".join(parts)


def _stamp(value: str) -> str:
    return datetime.fromisoformat(value).strftime("%Y%m%dT%H%M%S")


def title_of(item: dict) -> str:
    title = f"Állásinterjú – {item['company']}"
    if item.get("position"):
        title += f" ({item['position']})"
    return title


def details_of(item: dict) -> str:
    lines = []
    if item.get("position"):
        lines.append(f"Pozíció: {item['position']}")
    if item.get("online_link"):
        lines.append(f"Online: {item['online_link']}")
    if item.get("contact"):
        lines.append(f"Kapcsolattartó: {item['contact']}")
    lines.append(f"A levél tárgya: {item.get('subject', '')}")
    if item.get("evidence"):
        lines.append(f"Idézet a levélből: {item['evidence']}")
    lines.append("A HIRED interjúfigyelője vette fel.")
    return "\n".join(lines)


def in_feed(item: dict) -> bool:
    return bool(item.get("start")) and item["status"] in (IN_CALENDAR, CANCELLED)


def to_ics(items: list[dict], name: str = "HIRED – állásinterjúk") -> str:
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//HIRED//Interjufigyelo//HU", "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH", f"X-WR-CALNAME:{_escape(name)}", f"X-WR-TIMEZONE:{TZID}",
        "REFRESH-INTERVAL;VALUE=DURATION:PT15M", "X-PUBLISHED-TTL:PT15M", *_VTIMEZONE,
    ]
    for item in items:
        if not item.get("start"):
            continue
        cancelled = item["status"] == CANCELLED
        summary = ("LEMONDVA – " if cancelled else "") + title_of(item)
        location = item.get("location") or item.get("online_link") or ""
        lines += [
            "BEGIN:VEVENT",
            f"UID:{item['id']}@hired.local",
            f"DTSTAMP:{now}",
            f"SEQUENCE:{item.get('sequence', 0)}",
            f"DTSTART;TZID={TZID}:{_stamp(item['start'])}",
            f"DTEND;TZID={TZID}:{_stamp(item.get('end') or item['start'])}",
            f"SUMMARY:{_escape(summary)}",
            f"DESCRIPTION:{_escape(details_of(item))}",
            f"STATUS:{'CANCELLED' if cancelled else 'CONFIRMED'}",
            "TRANSP:OPAQUE",
        ]
        if location:
            lines.append(f"LOCATION:{_escape(location)}")
        if item.get("online_link"):
            lines.append(f"URL:{item['online_link']}")
        if not cancelled:
            for trigger, text in (("-P1D", "Holnap állásinterjú"), ("-PT1H", "Egy óra múlva állásinterjú")):
                lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"TRIGGER:{trigger}",
                          f"DESCRIPTION:{_escape(text + ': ' + item['company'])}", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"


def google_link(item: dict) -> str:
    """„Hozzáadás a Google Naptárhoz” link: a felhasználó kattint rá, a Google megnyitja a kitöltött eseményt."""
    if not item.get("start"):
        return ""
    query = {
        "action": "TEMPLATE",
        "text": title_of(item),
        "dates": f"{_stamp(item['start'])}/{_stamp(item.get('end') or item['start'])}",
        "ctz": TZID,
        "details": details_of(item),
        "location": item.get("location") or item.get("online_link") or "",
    }
    return "https://calendar.google.com/calendar/render?" + urlencode(query)


def public(item: dict) -> dict:
    """A felületnek: a belső mezők nélkül, a Google-linkkel."""
    hidden = {"message_id", "domain", "sequence"}
    return {**{key: value for key, value in item.items() if key not in hidden}, "in_calendar": in_feed(item) and item["status"] == IN_CALENDAR, "google_url": google_link(item)}

