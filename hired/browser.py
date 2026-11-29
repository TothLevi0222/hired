"""Böngészőréteg a böngészőügynöknek: oldal megnyitása és „pillanatkép” készítése.

A pillanatkép az, amit az ügynök (a modell) lát egy oldalból: cím, látható szöveg és a
számozott linkek. Az ügynök csak ezekre a sorszámokra hivatkozhat, így a modell nem tud
kitalált URL-t adni – minden hirdetéslink ténylegesen szerepelt az oldalon.

Két megvalósítás van ugyanazzal a felülettel:
- PlaywrightBrowser: headless Chromium, a JavaScripttel renderelt oldalakhoz (karrieroldalak),
- HttpBrowser: sima HTTP-letöltés, a szerveroldalon renderelt oldalakhoz (pl. Profession.hu).

Biztonság: csak nyilvános http(s) címet nyitunk meg (helyi hálózatot, localhostot nem), és
tiszteletben tartjuk az oldal robots.txt-jét.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
import sys
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Protocol
from urllib.parse import quote, urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from . import config

USER_AGENT = "Mozilla/5.0 (compatible; HIRED-jobassistant/0.1; +https://localhost)"
MAX_TEXT_CHARS = 14000
MAX_LINKS = 200


class BrowserError(RuntimeError):
    """Olyan hiba, amit a felületen érthető üzenetként meg lehet mutatni."""


@dataclass
class Link:
    index: int
    text: str
    href: str


@dataclass
class PageSnapshot:
    url: str
    title: str
    text: str
    links: list[Link] = field(default_factory=list)

    def link(self, index: int) -> Link | None:
        return next((link for link in self.links if link.index == index), None)

    def render(self, max_links: int = MAX_LINKS) -> str:
        """Ahogy a modell látja az oldalt."""
        links = "\n".join(f"[{link.index}] {link.text} -> {link.href}" for link in self.links[:max_links])
        return f"URL: {self.url}\nCím: {self.title}\n\n## Linkek\n{links or '(nincs)'}\n\n## Szöveg\n{self.text}"


# --- HTML → pillanatkép ---------------------------------------------------

_SKIP_TAGS = {"script", "style", "noscript", "template", "svg", "iframe"}
_BLOCK_TAGS = {
    "p", "div", "section", "article", "li", "ul", "ol", "br", "tr", "table", "header", "footer",
    "h1", "h2", "h3", "h4", "h5", "h6", "main", "aside", "nav", "dd", "dt", "form",
}


class _SnapshotParser(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.title = ""
        self.chunks: list[str] = []
        self.links: list[tuple[str, str]] = []
        self._skip = 0
        self._in_title = False
        self._anchor: tuple[str, list[str]] | None = None

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP_TAGS:
            self._skip += 1
            return
        if tag == "base":
            href = dict(attrs).get("href")
            if href:
                try:
                    self.base_url = urljoin(self.base_url, href)
                except ValueError:
                    pass  # hibás <base>: marad az oldal címe
        if tag == "title" and self._skip == 0:  # az SVG-ikonok <title>-je nem az oldal címe
            self._in_title = True
        if tag in _BLOCK_TAGS:
            self.chunks.append("\n")
        if tag in ("h1", "h2", "h3"):
            self.chunks.append("#" * int(tag[1]) + " ")
        if tag == "li":
            self.chunks.append("- ")
        if tag == "a" and self._skip == 0:
            href = dict(attrs).get("href") or ""
            self._anchor = (href, [])

    def handle_endtag(self, tag):
        if tag in _SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
            return
        if tag == "title":
            self._in_title = False
        if tag in _BLOCK_TAGS:
            self.chunks.append("\n")
        if tag == "a" and self._anchor is not None:
            href, parts = self._anchor
            self._anchor = None
            text = " ".join(" ".join(parts).split())
            if text and href:
                self.links.append((text, href))

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if self._skip:
            return
        self.chunks.append(data)
        if self._anchor is not None:
            self._anchor[1].append(data)


def _clean_text(chunks: list[str]) -> str:
    lines = []
    marker = ""  # címsor- vagy felsorolásjel, ha a szöveg csak a következő sorban jön
    for raw in "".join(chunks).splitlines():
        line = " ".join(raw.split())
        if not line:
            continue
        if line in ("-", "#", "##", "###"):
            marker = line + " "
            continue
        if marker and not line.startswith(("- ", "# ", "## ", "### ")):
            line = marker + line
        marker = ""
        lines.append(line)
    # Ugyanaz a sor egymás után többször (menük, ismétlődő gombok) – egyszer elég.
    deduped = [line for i, line in enumerate(lines) if i == 0 or line != lines[i - 1]]
    return "\n".join(deduped)


def snapshot_from_html(url: str, html: str) -> PageSnapshot:
    parser = _SnapshotParser(url)
    try:
        parser.feed(html)
        parser.close()
    except (AssertionError, ValueError):
        pass  # hibás HTML (pl. „<![…]>”): ami addig beolvasható volt, az megmarad
    links: list[Link] = []
    seen: set[str] = set()
    for text, href in parser.links:
        try:  # egy hibás link (pl. ki nem töltött sablon: „//[[ cdnHost ]]/…”) ne döntse el az oldalt
            absolute, _ = urldefrag(urljoin(parser.base_url, href.strip()))
            scheme = urlparse(absolute).scheme
        except ValueError:
            continue
        if scheme not in ("http", "https") or absolute in seen:
            continue
        seen.add(absolute)
        links.append(Link(index=len(links) + 1, text=text[:150], href=absolute))
        if len(links) >= MAX_LINKS:
            break
    text = _clean_text(parser.chunks)
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS] + "\n…(az oldal szövege itt le van vágva)"
    return PageSnapshot(url=url, title=" ".join(parser.title.split()), text=text, links=links)


# --- URL-védelem és robots.txt -------------------------------------------

def check_url(url: str) -> str:
    """Csak nyilvános http(s) címet engedünk: a szerver ne nyúlhasson be a helyi hálózatba."""
    try:
        parsed = urlparse(url.strip())
        host = parsed.hostname
        port = parsed.port
    except ValueError as exc:  # pl. „https://www..profession.hu”, „:80a”, kósza „]”
        raise BrowserError("Érvénytelen webcím – nézd át a beírt címet.") from exc
    if parsed.scheme not in ("http", "https") or not host:
        raise BrowserError("Csak http:// vagy https:// kezdetű webcímet tudok megnyitni.")
    try:
        infos = socket.getaddrinfo(host, port or (443 if parsed.scheme == "https" else 80))
    except (socket.gaierror, UnicodeError) as exc:
        raise BrowserError(
            f"Nem található ez a webcím: {host} – elírás, vagy nincs internet? "
            "(Ha a Wi-Fi bejelentkező oldalt kér, előbb azt fogadd el.)"
        ) from exc
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if not address.is_global:
            raise BrowserError(f"Helyi vagy belső hálózati címet nem nyitok meg ({host}).")
    return url.strip()


async def _check_request(request: httpx.Request) -> None:
    """httpx-esemény: minden kimenő kérés (az átirányítások minden lépése is) nyilvános címre
    menjen. Enélkül egy nyilvános oldal átirányíthatna egy belső címre, és a kérés még az
    ellenőrzés előtt elmenne (vak SSRF)."""
    try:
        await asyncio.to_thread(check_url, str(request.url))
    except BrowserError as exc:
        raise httpx.RequestError(str(exc), request=request) from exc


def _empty_results_page(url: str, status: int) -> bool:
    """A Profession.hu a találat nélküli keresésre 404-et ad, de rendes oldalt mutat („Nem találtunk
    állást a megadott feltételekkel.”). Ez nem hiba: üres találati lista."""
    parsed = urlparse(url)
    return status == 404 and parsed.netloc.removeprefix("www.") == "profession.hu" and parsed.path.startswith("/allasok/")


_robots_cache: dict[str, RobotFileParser | None] = {}


async def robots_allows(url: str, client: httpx.AsyncClient) -> bool:
    parsed = urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    if origin not in _robots_cache:
        parser: RobotFileParser | None = None
        try:
            response = await client.get(f"{origin}/robots.txt", timeout=10)
            if response.status_code == 200:
                parser = RobotFileParser()
                parser.parse(response.text.splitlines())
        except httpx.HTTPError:
            parser = None  # ha nem érhető el, nincs tiltás
        _robots_cache[origin] = parser
    parser = _robots_cache[origin]
    return parser is None or parser.can_fetch(USER_AGENT, url)


# --- böngészők ------------------------------------------------------------

class Browser(Protocol):
    name: str

    async def open(self, url: str) -> PageSnapshot: ...


class HttpBrowser:
    """Sima HTTP-letöltés – gyors, de a JavaScripttel betöltött tartalmat nem látja."""

    name = "HTTP"

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None, check: bool = True) -> None:
        self._transport = transport
        self._check = check

    def _client(self) -> httpx.AsyncClient:
        hooks = {"request": [_check_request]} if self._check else {}
        return httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT, "Accept-Language": "hu,en;q=0.8"},
            follow_redirects=True,
            max_redirects=5,
            timeout=config.BROWSER_TIMEOUT,
            transport=self._transport,
            event_hooks=hooks,
        )

    async def open(self, url: str) -> PageSnapshot:
        if self._check:
            url = check_url(url)
        async with self._client() as client:
            if not await robots_allows(url, client):
                raise BrowserError(f"Az oldal robots.txt-je nem engedi az automatikus megnyitást: {url}")
            try:
                response = await client.get(url)
            except httpx.HTTPError as exc:
                if "belső hálózati" in str(exc):
                    raise BrowserError(str(exc)) from exc
                raise BrowserError(f"Nem sikerült megnyitni az oldalt: {url}") from exc
            if self._check:
                check_url(str(response.url))  # átirányítás után is nyilvános címen kell lennünk
        if response.status_code >= 400 and not _empty_results_page(str(response.url), response.status_code):
            raise BrowserError(f"Az oldal hibát adott ({response.status_code}): {url}")
        return snapshot_from_html(str(response.url), response.text)


class PlaywrightBrowser:
    """Headless Chromium a JavaScripttel renderelt oldalakhoz.

    Külön szálon, saját eseményhurokban fut: Windowson a Playwrightnak Proactor-hurok kell,
    a uvicorn viszont (főleg --reload módban) Selector-hurkot használ.
    """

    name = "Chromium (Playwright)"

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport  # tesztekhez

    async def open(self, url: str) -> PageSnapshot:
        url = check_url(url)
        # A robots.txt kérése is ugyanazt az ellenőrzést kapja, mint a HttpBrowser kérései: az
        # átirányítás minden lépése nyilvános címre menjen (különben vak SSRF – a review találta).
        async with httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
            max_redirects=5,
            transport=self._transport,
            event_hooks={"request": [_check_request]},
        ) as client:
            if not await robots_allows(url, client):
                raise BrowserError(f"Az oldal robots.txt-je nem engedi az automatikus megnyitást: {url}")
        final_url, html = await asyncio.to_thread(self._render_in_thread, url)
        check_url(final_url)
        return snapshot_from_html(final_url, html)

    def _render_in_thread(self, url: str) -> tuple[str, str]:
        loop = asyncio.ProactorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()
        try:
            return loop.run_until_complete(self._render(url))
        finally:
            loop.close()

    @staticmethod
    async def _render(url: str) -> tuple[str, str]:
        from playwright.async_api import Error as PlaywrightError
        from playwright.async_api import async_playwright

        timeout_ms = int(config.BROWSER_TIMEOUT * 1000)
        async with async_playwright() as playwright:
            browser = None
            # Előbb a beállított csatorna; aztán a Playwright saját Chromiuma; végül a gépen lévő
            # Edge / Chrome (Windowson az Edge mindig ott van, és aláírt program).
            channels = [config.BROWSER_CHANNEL] if config.BROWSER_CHANNEL else []
            for channel in [*channels, None, "msedge", "chrome"]:
                try:
                    browser = await playwright.chromium.launch(headless=True, channel=channel)
                    break
                except PlaywrightError:
                    continue
            if browser is None:
                raise BrowserError(
                    "Nem indult el böngésző a Playwrighthoz – futtasd: uv run playwright install chromium, "
                    "vagy állítsd be: HIRED_BROWSER=http"
                )
            try:
                page = await browser.new_page(user_agent=USER_AGENT, locale="hu-HU")
                # Az oldal se közvetlenül, se átirányítással, se JavaScriptből ne érhessen el
                # belső címet: minden kérést ellenőrzünk, a nem nyilvános címre menőket eldobjuk.
                await page.route("**/*", _guard_route)
                try:
                    await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                    # A karrieroldalak gyakran utólag töltik be a listát.
                    try:
                        await page.wait_for_load_state("networkidle", timeout=4000)
                    except PlaywrightError:
                        pass
                    return page.url, await page.content()
                except PlaywrightError as exc:  # a tartalom lekérése is elbukhat („page is navigating”)
                    raise BrowserError(f"Nem sikerült megnyitni az oldalt: {url}") from exc
            finally:
                await browser.close()


async def _guard_route(route) -> None:
    try:
        await asyncio.to_thread(check_url, route.request.url)
    except BrowserError:
        await route.abort()
        return
    await route.continue_()


class AutoBrowser:
    """Előbb sima HTTP (gyors, és a szerveroldalon renderelt oldalakon tisztább: nincs
    sütiablak, ami kitakarná a tartalmat); ha az oldal JavaScript nélkül üresnek tűnik
    (tipikus karrieroldal), akkor Playwrighttal rendereljük."""

    name = "HTTP + Chromium (Playwright)"

    def __init__(self, http: Browser | None = None, rendered: Browser | None = None) -> None:
        self._http = http or HttpBrowser()
        self._rendered = rendered or PlaywrightBrowser()

    @staticmethod
    def looks_empty(page: PageSnapshot) -> bool:
        return len(page.text) < 1500 or len(page.links) < 5

    async def open(self, url: str) -> PageSnapshot:
        try:
            page = await self._http.open(url)
        except BrowserError as exc:
            if "robots.txt" in str(exc):
                raise
            page = None
        if page is None or self.looks_empty(page):
            return await self._rendered.open(url)
        return page


def playwright_available() -> bool:
    try:
        import playwright.async_api  # noqa: F401
    except ImportError:
        return False
    return True


def make_browser() -> Browser:
    choice = config.BROWSER
    if choice == "http":
        return HttpBrowser()
    if choice == "playwright":
        return PlaywrightBrowser()
    if choice == "auto" and playwright_available():
        return AutoBrowser()
    return HttpBrowser()


# --- ismert oldalak ---------------------------------------------------------

# Profession.hu helyszínek: URL-azonosító → (megnevezés, belső sorszám a keresési URL-ben).
PROFESSION_REGIONS: dict[str, tuple[str, int]] = {
    "budapest": ("Budapest", 23),
    "bacs-kiskun": ("Bács-Kiskun megye", 25),
    "baranya": ("Baranya megye", 26),
    "bekes": ("Békés megye", 27),
    "borsod-abauj-zemplen": ("Borsod-Abaúj-Zemplén megye", 28),
    "csongrad-csanad": ("Csongrád-Csanád megye", 29),
    "fejer": ("Fejér megye", 30),
    "gyor-moson-sopron": ("Győr-Moson-Sopron megye", 31),
    "hajdu-bihar": ("Hajdú-Bihar megye", 32),
    "heves": ("Heves megye", 33),
    "jasz-nagykun-szolnok": ("Jász-Nagykun-Szolnok megye", 34),
    "komarom-esztergom": ("Komárom-Esztergom megye", 35),
    "nograd": ("Nógrád megye", 36),
    "pest": ("Pest megye", 37),
    "somogy": ("Somogy megye", 38),
    "szabolcs-szatmar-bereg": ("Szabolcs-Szatmár-Bereg megye", 39),
    "tolna": ("Tolna megye", 40),
    "vas": ("Vas megye", 41),
    "veszprem": ("Veszprém megye", 42),
    "zala": ("Zala megye", 43),
}

# A Profession.hu keresési URL vesszővel elválasztott mezői közül, amit használunk
# (0: oldal, 2: helyszín, 3: keresőszó, 36: home office / távmunka, 37: munkaidő).
_PROF_WORK_MODE_FIELD, _PROF_HOURS_FIELD = 36, 37
_PROF_WORK_MODE = {"hybrid": "5", "remote": "6"}  # 5 = home office lehetőség, 6 = távmunka
_PROF_HOURS = {"full": "1", "part": "2"}  # 1 = teljes munkaidő, 2 = részmunkaidő


def profession_search_url(keyword: str, filters=None) -> str:
    """Profession.hu találati oldal egy kulcsszóra (pl. „python fejlesztő”), a szűrőkkel.

    A „bejárós” munkavégzésre és a településre a Profession.hu nem tud szűrni: ezeket a
    böngészőügynök a találati listán szűri ki.
    """
    # A „/” (UX/UI, C/C++) és a „,” szétszedné az útvonalat: a perjel szóköz lesz, a többi kódolva.
    fields = ["1", "0", "0", quote(keyword.replace("/", " ").strip(), safe="")] + ["0"] * (_PROF_HOURS_FIELD - 3)
    prefix = ""
    if filters is not None:
        region = PROFESSION_REGIONS.get(filters.region)
        if region:
            prefix = f"{filters.region}/"
            fields[2] = str(region[1])
        fields[_PROF_WORK_MODE_FIELD] = _PROF_WORK_MODE.get(filters.work_mode, "0")
        fields[_PROF_HOURS_FIELD] = _PROF_HOURS.get(filters.hours, "0")
    while len(fields) > 4 and fields[-1] == "0":
        fields.pop()
    return f"https://www.profession.hu/allasok/{prefix}{','.join(fields)}"
