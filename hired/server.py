"""Webszerver: REST végpontok + élő eseményfolyam (SSE) a felületnek.

Indítás:  uv run uvicorn hired.server:app --reload
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import re
from contextlib import asynccontextmanager

from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field

from . import config, interviews, keycheck, orchestrator
from .agents import browser_scout, cv_formatter, cv_interviewer, proofreader
from .browser import PROFESSION_REGIONS, BrowserError, check_url, make_browser, profession_search_url
from .models import SearchFilters
from .cv_parser import CvParseError, extract_text, image_count, letter_text, lines_to_markdown, pdf_lines
from .llm import FallbackLLM, LLMError, OpenAICompatLLM, make_llm
from .mock_llm import MockLLM
from .docx_export import markdown_to_docx
from .sources import FixtureInbox, ImapInbox, MailboxError, saved_posting

llm = make_llm()
browser = make_browser()
# Saját postafiók (IMAP, csak olvasás), ha a .env-ben vagy a felületen be van állítva.
mailbox: ImapInbox | None = (
    ImapInbox(config.MAIL_ADDRESS, config.MAIL_PASSWORD, config.MAIL_HOST)
    if config.MAIL_ADDRESS and config.MAIL_PASSWORD else None
)
runs: dict[str, orchestrator.Run] = {}
_background: set[asyncio.Task] = set()
# Interjúfigyelő: a saját postafiók interjúi ezen a gépen tárolva, a demóé csak a memóriában.
interview_store = interviews.InterviewStore(config.INTERVIEW_STORE)
demo_interviews = interviews.InterviewStore(None)
DEMO_INTERVIEW_INBOX = config.DATA_DIR / "interview_inbox"


interview_consent = interviews.Consent(config.INTERVIEW_CONSENT)


def _recipient() -> str:
    """Kihez kerülnek az interjúra utaló levelek: a modellszolgáltató (vagy senki, mock módban)."""
    if llm.mode == "mock":
        return "mock"
    if llm.mode == "claude":
        return "Anthropic (Claude API)"
    base = getattr(llm, "base_url", "") or ""
    host = urlparse(base).hostname or ""
    label = getattr(llm, "label", "") or llm.mode
    if llm.mode == "omniroute":
        return f"OmniRoute-gateway ({host or 'helyi'}) és az abban beállított szolgáltatók"
    return f"{label} ({host})" if host else label


def _consented() -> bool:
    box = mailbox
    return box is not None and interview_consent.granted_for(box.address, _recipient())


def _mailbox_fetch():
    """A saját postafiók friss leveleinek olvasója. None, ha nincs beállítva postafiók, vagy ha
    a felhasználó (erre a postafiókra és erre a modellszolgáltatóra) nem erősítette meg az adatkezelést."""
    box = mailbox
    if box is None or not _consented():
        return None

    def fetch():
        # Az átnézés a tároló zárja alatt fut: ha közben visszavonták a hozzájárulást, nem olvasunk.
        return box.fetch_recent(config.INTERVIEW_DAYS) if box is mailbox and _consented() else []

    return fetch


def _spawn(coroutine) -> None:
    task = asyncio.create_task(coroutine)
    _background.add(task)
    task.add_done_callback(_background.discard)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Az OmniRoute (újra)indítás utáni első kérése beragad: a háttérben „bemelegítjük”, hogy ne a
    # felhasználó első keresése akadjon el. Az indulást nem tartja fel.
    if hasattr(llm, "warm_up"):
        _spawn(llm.warm_up())
    watcher = None
    if config.INTERVIEW_POLL_MINUTES > 0:
        watcher = asyncio.create_task(
            interviews.watch(interview_store, _mailbox_fetch, lambda: llm, config.INTERVIEW_POLL_MINUTES)
        )
    yield
    if watcher is not None:
        watcher.cancel()


app = FastAPI(title="HIRED", lifespan=lifespan)

# DNS-rebinding ellen: egy idegen weboldal a saját domainjét a 127.0.0.1-re irányítva különben
# „azonos eredetűként” hívhatná a helyi HIRED-et (és vele a modellhívásokat, a kulcsunkkal).
app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.ALLOWED_HOSTS)

# Méretkorlátok: túl nagy bemenet lassítja a gépet és drága modellhívást okoz.
MAX_TEXT = 100_000  # karakter (egy hosszú önéletrajz kb. 10 000)
MAX_UPLOAD_BASE64 = 14_000_000  # kb. 10 MB-os fájl base64-ben
MAX_RUNS = 200  # ennyi futás eseménynaplóját tartjuk a memóriában

# (azonosító, csoport, felirat, fájl, javasolt Profession.hu-keresőszó)
DEMO_CVS = [
    ("palyakezdo", "Informatika", "Pályakezdő fejlesztő – Szabó Lili", "cv_palyakezdo.md", "junior python fejlesztő"),
    ("senior", "Informatika", "Senior backend fejlesztő – Bálint Nagy", "cv_senior.md", "senior backend fejlesztő"),
    ("orvos", "Egészségügy", "Belgyógyász rezidens – Dr. Kertész Anna", "cv_orvos.md", "belgyógyász orvos"),
    ("apolo", "Egészségügy", "Intenzíves ápoló – Tóth Mónika", "cv_apolo.md", "ápoló"),
    ("gepesz", "Mérnöki", "Gépészmérnök – Farkas Dániel", "cv_gepeszmernok.md", "gyártástechnológiai mérnök"),
    ("epitesz", "Mérnöki", "Építészmérnök – Horváth Eszter", "cv_epitesz.md", "építész tervező"),
    ("villany", "Szakmunka", "Villanyszerelő – Kiss Bence", "cv_villanyszerelo.md", "villanyszerelő"),
    ("kereskedelem", "Kereskedelem", "Áruházi műszakvezető – Molnár Krisztina", "cv_kereskedelem.md", "üzletvezető-helyettes"),
    ("konyvelo", "Pénzügy", "Mérlegképes könyvelő – Varga Péter", "cv_konyvelo.md", "mérlegképes könyvelő"),
    ("tanar", "Oktatás", "Matematika–fizika tanár – Szűcs Gábor", "cv_tanar.md", "matematika tanár"),
]


@app.middleware("http")
async def no_stale_frontend(request, call_next):
    """A felület fájljait a böngésző mindig ellenőrizze újra, különben fejlesztés közben
    (és a demón) a gyorsítótárból egy régi változat jöhet elő."""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


class CvFile(BaseModel):
    filename: str = Field(max_length=300)
    content_base64: str = Field(max_length=MAX_UPLOAD_BASE64)
    kind: str = "cv"  # "cv" vagy "letter" (saját motivációs levél)


class DiscoverRequest(BaseModel):
    cv_text: str = Field(max_length=MAX_TEXT)
    source: str = Field("demo", max_length=20)  # demo | mailbox


class DiscoverWebRequest(BaseModel):
    cv_text: str = Field(max_length=MAX_TEXT)
    # Vagy egy kezdő webcím (találati oldal, karrieroldal), vagy egy Profession.hu-kulcsszó.
    url: str = Field("", max_length=MAX_TEXT)
    keyword: str = Field("", max_length=MAX_TEXT)
    # A keresőszót a felület az önéletrajzból töltötte ki (a felhasználó nem írt be sajátot): ilyenkor
    # a fő keresőszó mellé rokon keresőszavakkal is keresünk.
    auto_keyword: bool = False
    filters: SearchFilters = SearchFilters()


class PostingFetchRequest(BaseModel):
    url: str = Field(max_length=MAX_TEXT)


class ApplyRequest(BaseModel):
    cv_text: str = Field(max_length=MAX_TEXT)
    posting_text: str = Field(max_length=MAX_TEXT)
    projects: str = Field("", max_length=MAX_TEXT)
    cover_letter: str = Field("", max_length=MAX_TEXT)  # a jelentkező saját motivációs levele (opcionális)
    title_hint: str = Field("", max_length=MAX_TEXT)
    company_hint: str = Field("", max_length=MAX_TEXT)
    plant_fabrication: bool = False


def _register(run: orchestrator.Run) -> orchestrator.Run:
    """Új futás felvétele; a legrégebbi befejezett futásokat elfelejtjük, hogy a memória ne nőjön."""
    runs[run.id] = run
    if len(runs) > MAX_RUNS:
        for run_id in [key for key, old in runs.items() if old.finished][: len(runs) - MAX_RUNS]:
            del runs[run_id]
    return run


# A PDF-önéletrajz modelles átrendezésére legfeljebb ennyit várunk (utána a szabályalapú marad).
CV_FORMAT_TIMEOUT = 25.0


def _require(text: str, what: str) -> str:
    if not text.strip():
        raise HTTPException(status_code=422, detail=f"Hiányzik: {what}.")
    return text.strip()


def _model_family(name: str) -> str:
    """A modellcsalád szava („auto/claude-sonnet” → „claude”, „gpt-4o” → „gpt”)."""
    last = name.rsplit("/", 1)[-1].lower()
    family = re.split(r"[-_:.\d]", last, maxsplit=1)[0]
    # Az OmniRoute általános kombói („auto/best-chat”, „auto/fast”) nem egy családot kérnek.
    return "" if family in _GENERIC_COMBOS else family


_GENERIC_COMBOS = {
    "auto", "best", "pro", "fast", "cheap", "chat", "coding", "reasoning", "smart", "free", "thrifty",
    "subscription", "offline", "vision", "multimodal", "chaos",
}


def served_info() -> dict:
    """Mely modellek válaszoltak ténylegesen, és ezek közül melyik más családból való, mint a kért."""
    served: dict[str, int] = dict(getattr(llm, "served_models", {}) or {})
    family = _model_family(getattr(llm, "model", "") or "")
    other = [name for name in served if family and family not in name.lower()] if llm.mode != "mock" else []
    return {"served": served, "served_other": other}


@app.get("/api/config")
def get_config() -> dict:
    return {
        **served_info(),
        "mode": llm.mode,
        "model": llm.model,
        "provider": getattr(llm, "label", ""),
        # Demóbiztosíték: hányszor futott mock tartalék egy sikertelen éles hívás helyett.
        "fallback": config.FALLBACK == "mock" and llm.mode != "mock",
        "fallbacks": getattr(llm, "fallbacks", 0),
        "last_error": getattr(llm, "last_error", ""),
        # A beállított saját postafiók címe (a jelszó soha nem jön vissza).
        "mailbox": mailbox.address if mailbox else "",
        "browser": browser.name,
        "max_rounds": config.MAX_ROUNDS,
        "target_score": config.TARGET_SCORE,
        "regions": [{"id": key, "label": label} for key, (label, _) in PROFESSION_REGIONS.items()],
    }


# --- saját API-kulcs a felületről -----------------------------------------------------------
# Bárki (csapattárs, aki letöltötte a GitHubról) a saját kulcsát a felületen adhatja meg: a HIRED
# ugyanazzal a próbával ellenőrzi, mint a kulcs_beallitas.bat, és újraindítás nélkül átvált rá.
# A kulcs csak ezen a gépen marad (memóriában, vagy kérésre a .env-ben), és sosem kerül vissza
# a felületre.

class LlmSettings(BaseModel):
    api_key: str = Field(max_length=500)
    base_url: str = Field("", max_length=500)
    model: str = Field("", max_length=200)
    remember: bool = False  # beírja a .env-be, hogy a következő indításkor is ez legyen


def _own_page_only(request: Request) -> None:
    """Beállítást csak a saját felület küldhet: egy idegen weboldal se a kulcsot, se a módot
    ne tudja átállítani (JSON-kérés + saját eredet; a Host-ellenőrzést a middleware végzi)."""
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
        raise HTTPException(status_code=415, detail="JSON-kérés kell.")
    origin = request.headers.get("origin")
    allowed = {host.strip("[]") for host in config.ALLOWED_HOSTS}
    if origin and (urlparse(origin).hostname or "") not in allowed:
        raise HTTPException(status_code=403, detail="Beállítást csak a HIRED saját felülete küldhet.")


@app.post("/api/settings/llm")
async def set_llm(settings: LlmSettings, request: Request) -> dict:
    global llm
    _own_page_only(request)
    result = await keycheck.probe(settings.api_key, settings.base_url, settings.model)
    if not result["ok"]:
        return {"ok": False, "log": result["log"]}
    provider = result["provider"]
    live = OpenAICompatLLM(api_key=result["key"], base_url=provider.base_url, model=result["model"], provider=provider)
    llm = FallbackLLM(live, MockLLM()) if config.FALLBACK == "mock" else live
    saved = False
    if settings.remember:
        keycheck.write_env(
            {
                "HIRED_LLM": "api",
                "HIRED_API_KEY": result["key"],
                "HIRED_API_BASE_URL": provider.base_url,
                "HIRED_API_MODEL": result["model"],
            },
            config.ROOT / ".env",
        )
        saved = True
    return {"ok": True, "provider": provider.name, "model": result["model"], "saved": saved, "log": result["log"]}


class MailboxSettings(BaseModel):
    address: str = Field(max_length=320)
    password: str = Field(max_length=200)
    host: str = Field("", max_length=200)
    remember: bool = False


@app.post("/api/settings/mailbox")
async def set_mailbox(settings: MailboxSettings, request: Request) -> dict:
    """Saját postafiók beállítása: kipróbáljuk (belépés + keresés, csak olvasás), és ha megy, használjuk."""
    global mailbox
    _own_page_only(request)
    candidate = ImapInbox(settings.address, settings.password, settings.host)
    try:
        mails = await asyncio.to_thread(candidate.fetch)
    except MailboxError as exc:
        return {"ok": False, "message": str(exc)}
    mailbox = candidate
    # Ha az interjúfigyelő adatkezelését közvetlenül előtte megerősítette, az erre a postafiókra szól.
    if interview_consent.bind_pending(candidate.address, _recipient()):
        _kick_interview_scan()
    saved = False
    if settings.remember:
        keycheck.write_env(
            {
                "HIRED_MAIL_ADDRESS": candidate.address,
                "HIRED_MAIL_PASSWORD": candidate.password,
                "HIRED_MAIL_HOST": candidate.host,
            },
            config.ROOT / ".env",
        )
        saved = True
    return {"ok": True, "address": candidate.address, "found": len(mails), "days": candidate.days, "saved": saved}


# --- interjúfigyelő ------------------------------------------------------------------------------
# A felismert interjúk listája, kézi átnézés, jóváhagyás/elvetés és a naptárfeed (.ics). A feedre
# feliratkozva (Apple Naptár, Thunderbird, asztali Outlook) a naptár magától frissül.

class InterviewSource(BaseModel):
    source: str = Field("mailbox", max_length=20)  # mailbox | demo


def _interview_store(source: str) -> interviews.InterviewStore:
    if source == "demo":
        return demo_interviews
    if source == "mailbox":
        return interview_store
    raise HTTPException(status_code=422, detail="Ismeretlen forrás.")


def _kick_interview_scan() -> None:
    """A megerősítés után azonnal egy átnézés (nem kell megvárni a következő időközt)."""
    fetch = _mailbox_fetch()
    if fetch is None:
        return

    async def run():
        try:
            await interviews.scan(interview_store, fetch, llm)
        except MailboxError:
            pass  # az ok a tároló last_error mezőjében van

    _spawn(run())


def _consent_info(source: str) -> dict:
    """Az adatkezelési tájékoztató adatai a felületnek (a demó kitalált levelekkel fut: nem kell hozzá)."""
    recipient = _recipient()
    record = interview_consent.record
    return {
        "required": source == "mailbox",
        "granted": source != "mailbox" or _consented(),
        # Volt korábban hozzájárulás, de már nem érvényes (más postafiók vagy más modellszolgáltató).
        "outdated": bool(record) and source == "mailbox" and not _consented(),
        "granted_at": record.get("granted_at", "") if _consented() else "",
        "pending": mailbox is None and interview_consent.has_pending(recipient),
        "address": mailbox.address if mailbox else "",
        "recipient": "" if recipient == "mock" else recipient,
        "days": config.INTERVIEW_DAYS,
        "max_chars": 6000,
        "stored_items": len(interview_store.items),
    }


def _interview_state(source: str) -> dict:
    store = _interview_store(source)
    return {
        "items": [interviews.public(item) for item in store.visible()],
        "last_scan": store.last_scan,
        "last_error": store.last_error,
        "mailbox": mailbox.address if mailbox else "",
        "poll_minutes": config.INTERVIEW_POLL_MINUTES if source == "mailbox" else 0,
        "feed_path": f"/api/interviews.ics?source={source}",
        "consent": _consent_info(source),
    }


class ConsentRequest(BaseModel):
    grant: bool
    delete_data: bool = False  # visszavonáskor a tárolt interjúk és az átnézett levelek listája is törlődjön


@app.post("/api/interviews/consent")
async def interview_consent_update(body: ConsentRequest, request: Request) -> dict:
    """Az adatkezelés megerősítése (ettől kezdve olvassa az interjúfigyelő a saját postafiókot)
    vagy visszavonása (a figyelés azonnal leáll; kérésre a tárolt adatok is törlődnek)."""
    _own_page_only(request)
    if body.grant:
        if mailbox is None:
            interview_consent.grant_pending(_recipient())  # a következő lépésben beállított postafiókra szól
        else:
            interview_consent.grant(mailbox.address, _recipient())
            _kick_interview_scan()
    else:
        async with interview_store.lock:  # egy éppen futó átnézés előbb befejeződik
            interview_consent.revoke()
            if body.delete_data:
                interview_store.clear()
    return _interview_state("mailbox")


@app.get("/api/interviews")
def list_interviews(source: str = "mailbox") -> dict:
    return _interview_state(source)


@app.post("/api/interviews/scan")
async def scan_interviews(body: InterviewSource, request: Request) -> dict:
    """Kézi átnézés (a háttérfigyelő mellett): a saját postafiók vagy a demó-postafiók."""
    _own_page_only(request)
    store = _interview_store(body.source)
    if body.source == "demo":
        fetch = interviews_demo_inbox().fetch_recent
    else:
        if mailbox is None:
            raise HTTPException(status_code=422, detail="Előbb állítsd be a saját postafiókot.")
        fetch = _mailbox_fetch()
        if fetch is None:
            raise HTTPException(status_code=409, detail="Előbb erősítsd meg az adatkezelést (Interjúk ablak).")
    try:
        summary = await interviews.scan(store, fetch, llm)
    except MailboxError as exc:
        return {"ok": False, "message": str(exc), **_interview_state(body.source)}
    return {"ok": True, "checked": summary["checked"], "candidates": summary["candidates"],
            "changed": summary["changed"], **_interview_state(body.source)}


def interviews_demo_inbox() -> FixtureInbox:
    return FixtureInbox(DEMO_INTERVIEW_INBOX)


@app.post("/api/interviews/{item_id}/{action}")
async def update_interview(item_id: str, action: str, body: InterviewSource, request: Request) -> dict:
    """Ellenőrizendő interjú felvétele a naptárba, vagy téves találat elvetése."""
    _own_page_only(request)
    store = _interview_store(body.source)
    async with store.lock:
        item = store.get(item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Nincs ilyen interjú.")
        if action == "confirm":
            if not item.get("start"):
                raise HTTPException(status_code=422, detail="Ehhez az interjúhoz nincs időpont.")
            item.update(status=interviews.IN_CALENDAR, note="Jóváhagytad.", sequence=item.get("sequence", 0) + 1)
        elif action == "dismiss":
            item.update(status=interviews.DISMISSED, sequence=item.get("sequence", 0) + 1)
        else:
            raise HTTPException(status_code=404, detail="Ismeretlen művelet.")
        store.save()
    return _interview_state(body.source)


_ICS_HEADERS = {"Cache-Control": "no-cache"}


@app.get("/api/interviews.ics")
def interviews_feed(source: str = "mailbox") -> Response:
    """Naptárfeed: a naptárba felvett (és a lemondott) interjúk."""
    store = _interview_store(source)
    feed = interviews.to_ics([item for item in store.visible() if interviews.in_feed(item)])
    return Response(content=feed, media_type="text/calendar; charset=utf-8",
                    headers={**_ICS_HEADERS, "Content-Disposition": 'inline; filename="hired-interjuk.ics"'})


@app.get("/api/interviews/{item_id}.ics")
def interview_event(item_id: str, source: str = "mailbox") -> Response:
    """Egyetlen interjú .ics-fájlként: megnyitva bármelyik naptár felveszi."""
    item = _interview_store(source).get(item_id)
    if item is None or not item.get("start") or item["status"] == interviews.DISMISSED:
        raise HTTPException(status_code=404, detail="Nincs ilyen interjú.")
    return Response(content=interviews.to_ics([item]), media_type="text/calendar; charset=utf-8",
                    headers={**_ICS_HEADERS, "Content-Disposition": f'attachment; filename="interju-{item_id}.ics"'})


class DocxRequest(BaseModel):
    markdown: str = Field(max_length=MAX_TEXT)
    title: str = Field("", max_length=300)


@app.post("/api/export/docx")
async def export_docx(request: DocxRequest) -> Response:
    """Az igazított önéletrajz vagy levél Word-fájlként (tartalom nélküli cím nem kerül bele)."""
    return Response(
        content=markdown_to_docx(proofreader.drop_empty_headings(request.markdown), request.title),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


@app.post("/api/settings/mock")
async def use_mock(request: Request) -> dict:
    """Átváltás mock módra (pl. ha a bemutató alatt elfogy a kulcs kerete). A .env nem változik."""
    global llm
    _own_page_only(request)
    llm = MockLLM()
    return {"ok": True}


@app.get("/api/demo/cvs")
def demo_cvs() -> list[dict]:
    return [
        {
            "id": id_,
            "group": group,
            "label": label,
            "keyword": keyword,
            "text": (config.DATA_DIR / filename).read_text(encoding="utf-8"),
        }
        for id_, group, label, filename, keyword in DEMO_CVS
    ]


def _images_note(filename: str, data: bytes) -> str:
    """A képeket (fénykép, ikon) nem olvassuk be: ha egyen szöveg is volt, azt a felhasználó írja be."""
    count = image_count(filename, data)
    if not count:
        return ""
    what = "1 kép van, pl. fénykép" if count == 1 else f"{count} kép van, pl. fénykép vagy ikon"
    return f"a fájlban {what} – a képeket nem olvasom be; ha valamelyiken szöveg is volt, azt írd be kézzel"


def _with_note(result: dict, *notes: str) -> dict:
    note = "; ".join(note for note in notes if note)
    return {**result, "note": note} if note else result


@app.post("/api/cv/parse")
async def parse_cv(file: CvFile) -> dict:
    name = file.filename.lower()
    try:
        data = base64.b64decode(file.content_base64, validate=True)
        if file.kind == "letter":
            # Motivációs levél: sima bekezdések, önéletrajz-szerkezet nélkül.
            return {"text": letter_text(file.filename, data), "converted": False, "method": "rules"}
        if not name.endswith(".pdf"):
            # converted: átalakítottuk (a felület ezt jelzi, mert érdemes átnézni).
            text = extract_text(file.filename, data)
            result = {"text": text, "converted": name.endswith(".docx"), "method": "rules"}
            return _with_note(result, _images_note(file.filename, data))
        lines = pdf_lines(data)
        rules = lines_to_markdown(lines).strip()
        images = _images_note(file.filename, data)
    except (binascii.Error, CvParseError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # egy furcsa fájl se legyen 500-as szerverhiba
        raise HTTPException(status_code=422, detail="Ezt a fájlt nem sikerült beolvasni.") from exc
    if llm.mode == "mock":
        return _with_note({"text": rules, "converted": True, "method": "rules"}, images)
    # A modell rendezi a szerkezetet; ha bármit hozzátett vagy kihagyott, a szabályalapú eredmény marad.
    # Legfeljebb CV_FORMAT_TIMEOUT másodpercig várunk rá (közös kulcsnál a rate limit miatt percekig
    # is tarthatna), utána a már kész szabályalapú változat megy.
    try:
        markdown, problem = await asyncio.wait_for(cv_formatter.format_cv(llm, lines), timeout=CV_FORMAT_TIMEOUT)
    except asyncio.TimeoutError:
        markdown, problem = None, "A modell nem válaszolt időben – szabályalapú átalakítás."
    except Exception as exc:
        markdown, problem = None, f"A modell nem tudta átrendezni ({exc or type(exc).__name__}) – szabályalapú átalakítás."
    if markdown is None:
        return _with_note({"text": rules, "converted": True, "method": "rules"}, problem, images)
    return _with_note({"text": markdown.strip(), "converted": True, "method": "ai"}, images)


class KeywordRequest(BaseModel):
    cv_text: str = Field(max_length=MAX_TEXT)


# A keresőszó-javaslatra legfeljebb ennyit várunk; utána (vagy hibánál) a szabályalapú javaslat jön.
KEYWORD_TIMEOUT = 20.0


@app.post("/api/cv/keyword")
async def cv_keyword(request: KeywordRequest) -> dict:
    """Keresőszó az önéletrajzból (pl. villamosmérnök → „villamosmérnök”): a felület az önéletrajz
    betöltésekor ezzel tölti ki a keresőmezőt, hogy ne kelljen kézzel beírni."""
    cv_text = orchestrator.strip_hidden(_require(request.cv_text, "önéletrajz"))
    try:
        suggestion = await asyncio.wait_for(browser_scout.suggest_keyword(llm, cv_text), timeout=KEYWORD_TIMEOUT)
    except Exception:  # időtúllépés, modellhiba: a szabályalapú javaslat is jobb a semminél
        suggestion = None
    if suggestion is None or not suggestion.keyword:
        suggestion = await browser_scout.suggest_keyword(MockLLM(), cv_text)
    return {"keyword": suggestion.keyword, "reason": suggestion.reason}


class CvChatRequest(BaseModel):
    messages: list[cv_interviewer.CvChatMessage] = Field(default_factory=list, max_length=200)
    cv_markdown: str = Field("", max_length=MAX_TEXT)
    cv_data: dict = Field(default_factory=dict)  # a strukturált önéletrajz (CvData), az előző körből


# Egy interjúkörre legfeljebb ennyit várunk (ékezetesítés, modellhívás, a végén nyelvi ellenőrzés – lásd
# cv_interviewer.TURN_BUDGET); utána (vagy modellhibánál) a szabályalapú kérdező folytatja.
CV_CHAT_TIMEOUT = cv_interviewer.TURN_BUDGET + 10


@app.post("/api/cv/chat")
async def cv_chat(request: CvChatRequest) -> dict:
    """Önéletrajz-interjú: a felhasználó válaszaiból lépésenként önéletrajz készül (önéletrajz nélkül
    érkezőknek). A böngésző minden körben a teljes beszélgetést küldi; a szerver nem tárol semmit."""
    return await _cv_chat_turn(request)


@app.post("/api/cv/chat/stream")
async def cv_chat_stream(request: CvChatRequest) -> StreamingResponse:
    """Ugyanaz, mint a /api/cv/chat, de a bot válasza már gépelés közben, soronként jön (NDJSON):
    {"type": "reply", "text": …} többször, a végén {"type": "turn", …a teljes kör…}. A végleges válasz
    a „turn”-ben van – a kód (lezárás, rákérdezés) még megváltoztathatja a streamelt szöveget."""
    _check_chat(request)
    queue: asyncio.Queue[str | None] = asyncio.Queue()

    def on_reply(text: str) -> None:
        queue.put_nowait(json.dumps({"type": "reply", "text": text}, ensure_ascii=False))

    async def run() -> None:
        try:
            turn = await _cv_chat_turn(request, on_reply)
            queue.put_nowait(json.dumps({"type": "turn", **turn}, ensure_ascii=False))
        except HTTPException as exc:
            queue.put_nowait(json.dumps({"type": "error", "detail": exc.detail}, ensure_ascii=False))
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(run())
    _background.add(task)
    task.add_done_callback(_background.discard)

    async def lines():
        while (line := await queue.get()) is not None:
            yield line + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson")


def _check_chat(request: CvChatRequest) -> None:
    if len(json.dumps(request.cv_data, ensure_ascii=False)) > MAX_TEXT:
        raise HTTPException(status_code=422, detail="Az önéletrajz túl hosszú lett.")
    if sum(len(message.text) for message in request.messages) > MAX_TEXT:
        raise HTTPException(status_code=422, detail="A beszélgetés túl hosszú lett – töltsd be az önéletrajzot, és ott írd át.")
    for message in request.messages:
        if message.role not in ("bot", "user"):
            raise HTTPException(status_code=422, detail="Ismeretlen üzenettípus.")


async def _cv_chat_turn(request: CvChatRequest, on_reply=None) -> dict:
    _check_chat(request)
    for message in request.messages:
        message.text = orchestrator.strip_hidden(message.text)
    last = request.messages[-1] if request.messages else None
    typed = last.text if last is not None and last.role == "user" else None
    try:
        turn, note = await asyncio.wait_for(
            cv_interviewer.chat_turn(llm, request.messages, request.cv_markdown, request.cv_data, on_reply),
            timeout=CV_CHAT_TIMEOUT,
        )
    except Exception as exc:  # időtúllépés, modellhiba: a szabályalapú kérdező kérdez tovább
        turn, note = await cv_interviewer.fallback_turn(
            request.messages, request.cv_markdown, str(exc) or type(exc).__name__, request.cv_data
        )
    response = {**turn.model_dump(), "note": note, "progress": cv_interviewer.progress(request.messages, turn.cv_markdown)}
    # Az ékezet nélkül beírt válasz ékezetes alakja: a böngésző ezt tárolja tovább a beszélgetésben.
    if typed is not None and last.text != typed:
        response["accented_user_text"] = last.text
    return response


@app.get("/api/postings/{job_id}")
def get_posting(job_id: str) -> dict:
    text = saved_posting(job_id)
    if text is None:
        raise HTTPException(status_code=404, detail="Ehhez a hirdetéshez nincs elmentett szöveg.")
    return {"text": text}


@app.post("/api/discover")
async def discover(request: DiscoverRequest) -> dict:
    cv_text = _require(request.cv_text, "önéletrajz")
    if request.source == "mailbox":
        if mailbox is None:
            raise HTTPException(status_code=422, detail="Előbb állítsd be a saját postafiókodat (Postafiók gomb).")
        source = mailbox
    else:
        source = FixtureInbox()
    run = _register(orchestrator.Run())
    orchestrator.start(run, orchestrator.discover(run, llm, source, cv_text))
    return {"run_id": run.id}


# A település megyéjének kitalálására legfeljebb ennyit várunk; utána marad a kiválasztott megye.
# (Egy frissen indult OmniRoute első válasza 10–15 mp is lehet; a nagyobb településeket a táblázat
# modell nélkül, azonnal ismeri.)
REGION_TIMEOUT = 25.0


@app.post("/api/discover/web")
async def discover_web(request: DiscoverWebRequest) -> dict:
    cv_text = _require(request.cv_text, "önéletrajz")
    filters = request.filters
    if filters.region and filters.region not in PROFESSION_REGIONS:
        raise HTTPException(status_code=422, detail="Ismeretlen megye.")
    start_url: str | None = None
    city_unknown = False
    if not request.url.strip() and filters.city.strip():
        # A Profession.hu településre nem tud szűrni (a városnév kimarad, országos lista jön):
        # a település megyéjére keresünk, a települést a böngészőügynök és a kód szűri. A település
        # dönt: egy közben kiválasztott másik megyét felülír (Budapest + Csongrád-Csanád → Budapest).
        # Ha a települést nem ismerjük fel (elírás), a megye „Mindegy”, és településre sem szűrünk –
        # különben minden hirdetés kiesne. Ha a modell nem válaszol, marad, amit a felhasználó választott.
        try:
            region = await asyncio.wait_for(browser_scout.guess_region(llm, filters.city), timeout=REGION_TIMEOUT)
        except Exception:
            region = None
        if region:
            filters = filters.model_copy(update={"region": region})
        elif region == "":
            filters = filters.model_copy(update={"region": "", "city": ""})
            city_unknown = True
    if request.url.strip():
        start_url = request.url.strip()
        if "://" not in start_url:
            start_url = "https://" + start_url
    elif request.keyword.strip() and not request.auto_keyword:
        start_url = profession_search_url(request.keyword, filters)
    # Se cím, se keresőszó: a keresőszót az önéletrajzból választja az ügynök (a futás része,
    # hogy látszódjon és megszakítható legyen). A Profession.hu-cím mindig átmegy a check_url-en.
    if start_url is not None:
        try:
            await asyncio.to_thread(check_url, start_url)  # a DNS-feloldás ne fogja meg a szervert
        except BrowserError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    run = _register(orchestrator.Run())
    filters_text = filters.describe(PROFESSION_REGIONS.get(filters.region, ("", 0))[0])
    agent_filters = filters
    if not request.url.strip():
        # A Profession.hu a megyére, a távmunkára/hibridre és a munkaidőre maga szűr, de a találati
        # listán így is felbukkan más megyei (kiemelt, országos, távmunkás) hirdetés: a helyszínt az
        # ügynök is ellenőrzi, a munkaidőt nem kell. A távmunkás, más helyszínű hirdetés jelölve marad.
        agent_filters = SearchFilters(region=filters.region, city=filters.city, work_mode=filters.work_mode)
    orchestrator.start(
        run,
        orchestrator.discover_web(
            run, llm, browser, start_url, cv_text, agent_filters, filters_text,
            url_for_keyword=lambda keyword: profession_search_url(keyword, filters),
            primary_keyword=request.keyword if request.auto_keyword else "",
        ),
    )
    # region: a ténylegesen használt megye (ha a településből találtuk ki, a felület kiírja).
    return {"run_id": run.id, "start_url": start_url or "", "region": filters.region, "city_unknown": city_unknown}


@app.post("/api/postings/fetch")
async def fetch_posting(request: PostingFetchRequest) -> dict:
    """A kiválasztott webes hirdetés teljes szövege (a böngészőügynök olvassa ki az oldalról)."""
    try:
        page = await browser_scout.read_posting(llm, browser, request.url)
    except (BrowserError, LLMError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # pl. Playwright-hiba: ne 500-as szerverhiba legyen
        raise HTTPException(status_code=422, detail="Ezt az oldalt nem sikerült beolvasni – másold be a hirdetést kézzel.") from exc
    if not page.posting_markdown.strip():
        raise HTTPException(status_code=422, detail="Az oldalon nem találtam hirdetésszöveget.")
    return {
        "text": page.posting_markdown,
        "title": page.title,
        "company": page.company,
        "location": page.location,
        "is_job_posting": page.is_job_posting,
    }


@app.post("/api/apply")
async def apply(request: ApplyRequest) -> dict:
    cv_text = _require(request.cv_text, "önéletrajz")
    posting_text = _require(request.posting_text, "a hirdetés szövege")
    run = _register(orchestrator.Run())
    orchestrator.start(
        run,
        orchestrator.apply(
            run,
            llm,
            cv_text=cv_text,
            projects=request.projects.strip(),
            posting_text=posting_text,
            title_hint=request.title_hint,
            company_hint=request.company_hint,
            plant=request.plant_fabrication,
            cover_letter=request.cover_letter,
        ),
    )
    return {"run_id": run.id}


@app.post("/api/runs/{run_id}/cancel")
async def cancel_run(run_id: str) -> dict:
    """Futó keresés vagy jelentkezési futás megszakítása (pl. a szűrők módosításához)."""
    run = runs.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Nincs ilyen futás.")
    return {"cancelled": run.cancel()}


@app.get("/api/runs/{run_id}/events")
async def run_events(run_id: str) -> StreamingResponse:
    run = runs.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Nincs ilyen futás.")

    async def event_stream():
        async for event in run.stream():
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/")
def index() -> FileResponse:
    return FileResponse(config.WEB_DIR / "index.html")


app.mount("/static", StaticFiles(directory=config.WEB_DIR), name="static")
