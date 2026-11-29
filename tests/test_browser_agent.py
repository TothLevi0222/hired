"""A böngészőügynök és az OmniRoute-réteg – hálózat nélkül (kamu böngészővel és HTTP-vel)."""

from __future__ import annotations

import asyncio
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from hired import config, orchestrator, server
from hired.agents import browser_scout
from hired.browser import AutoBrowser, BrowserError, check_url, profession_search_url, snapshot_from_html
from hired.llm import LLMError, OmniRouteLLM
from hired.mock_llm import MockLLM
from hired.models import BrowsedJob, BrowseStep, JobAnalysis

BASE = "https://www.example-allas.hu"

PAGE_1 = f"""<!doctype html><html><head><title>Python állások – 1. oldal</title>
<script>var x = "<a href='/allas/kamu'>nem link</a>";</script></head>
<body>
  <nav><a href="/belepes">Belépés</a> <a href="/allasok">Összes állás</a></nav>
  <h1>Python állások</h1>
  <ul>
    <li><a href="/allas/junior-python-fejleszto-acme-budapest-111?keyword=python">Junior Python fejlesztő</a> ACME Kft. · Budapest</li>
    <li><a href="/allas/python-backend-developer-beta-szeged-222">Python backend developer</a> Beta Zrt. · Szeged</li>
    <li><a href="{BASE}/allas/senior-data-engineer-gamma-333#apply">Senior Data Engineer</a> Gamma · Remote</li>
    <li><a href="/allas/junior-python-fejleszto-acme-budapest-111?keyword=python">Junior Python fejlesztő</a></li>
  </ul>
  <a href="/allasok/2,0,0,python">Következő</a>
  <a href="mailto:hr@example.com">Kapcsolat</a>
</body></html>"""

PAGE_2 = """<html><head><title>Python állások – 2. oldal</title></head><body>
  <a href="/allas/python-tesztautomatizalo-delta-debrecen-444">Python tesztautomatizáló</a>
  <a href="/allas/django-fejleszto-epsilon-budapest-555">Django fejlesztő</a>
</body></html>"""

POSTING = """<html><head><title>Junior Python fejlesztő – ACME</title></head><body>
  <nav>Menü</nav>
  <h1>Junior Python fejlesztő</h1>
  <h2>Elvárások</h2><ul><li>Python alapok</li><li>SQL ismeret</li></ul>
  <h2>Előny</h2><ul><li>Docker</li></ul>
</body></html>"""

PAGES = {
    f"{BASE}/allasok/1,0,0,python": PAGE_1,
    f"{BASE}/allasok/2,0,0,python": PAGE_2,
    f"{BASE}/allas/junior-python-fejleszto-acme-budapest-111?keyword=python": POSTING,
}


class FakeBrowser:
    name = "kamu böngésző"

    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.opened: list[str] = []

    async def open(self, url: str):
        self.opened.append(url)
        if url not in self.pages:
            raise BrowserError(f"Nincs ilyen oldal: {url}")
        return snapshot_from_html(url, self.pages[url])


@pytest.fixture(autouse=True)
def no_delay(monkeypatch):
    monkeypatch.setattr(config, "MOCK_DELAY", 0)


# --- pillanatkép és URL-védelem ---------------------------------------------

def test_snapshot_links_are_absolute_deduplicated_and_scriptless():
    page = snapshot_from_html(f"{BASE}/allasok/1,0,0,python", PAGE_1)
    assert page.title == "Python állások – 1. oldal"
    hrefs = [link.href for link in page.links]
    assert f"{BASE}/allas/junior-python-fejleszto-acme-budapest-111?keyword=python" in hrefs
    assert f"{BASE}/allas/senior-data-engineer-gamma-333" in hrefs  # a #töredék lekerül
    assert len(hrefs) == len(set(hrefs))
    assert not any(href.startswith("mailto:") or "kamu" in href for href in hrefs)
    assert [link.index for link in page.links] == list(range(1, len(page.links) + 1))
    assert "var x" not in page.text
    assert "# Python állások" in page.text


def test_snapshot_keeps_heading_markers_when_text_starts_on_new_line():
    page = snapshot_from_html(BASE, "<h1 id='t'>\nPython fejlesztő\n</h1><h3>\nElvárások\n</h3><ul><li>\nGit\n</li></ul>")
    assert page.text.splitlines() == ["# Python fejlesztő", "### Elvárások", "- Git"]


@pytest.mark.parametrize(
    "url",
    ["http://localhost:8000/", "http://127.0.0.1/", "http://10.0.0.5/admin", "ftp://example.com/", "file:///etc/passwd"],
)
def test_check_url_blocks_local_and_non_http(url):
    with pytest.raises(BrowserError):
        check_url(url)


def test_auto_browser_renders_only_when_page_looks_empty():
    class Rendered(FakeBrowser):
        name = "renderelt"

    rich = PAGE_1.replace("</body>", "<p>" + "Részletes leírás. " * 120 + "</p></body>")
    http_pages = {f"{BASE}/lista": rich, f"{BASE}/karrier": "<html><body><div id='app'></div></body></html>"}
    rendered = Rendered({f"{BASE}/karrier": PAGE_1})
    auto = AutoBrowser(http=FakeBrowser(http_pages), rendered=rendered)
    asyncio.run(auto.open(f"{BASE}/lista"))
    assert rendered.opened == []  # szerveroldalon renderelt oldal: elég a sima letöltés
    page = asyncio.run(auto.open(f"{BASE}/karrier"))
    assert rendered.opened[-1] == f"{BASE}/karrier"
    assert page.title == "Python állások – 1. oldal"


def test_profession_search_url():
    assert profession_search_url("junior python") == "https://www.profession.hu/allasok/1,0,0,junior%20python"


# --- böngészőügynök -----------------------------------------------------------

def test_find_leads_follows_next_page_and_uses_real_links():
    browser = FakeBrowser(PAGES)
    steps = []

    async def on_step(step, page, decision, found, skipped):
        steps.append((step, found))

    leads = asyncio.run(
        browser_scout.find_leads(MockLLM(), browser, f"{BASE}/allasok/1,0,0,python", on_step=on_step)
    )
    titles = [lead.title for lead in leads]
    assert titles == [
        "Junior Python fejlesztő",
        "Python backend developer",
        "Senior Data Engineer",
        "Python tesztautomatizáló",
        "Django fejlesztő",
    ]
    assert steps == [(1, 3), (2, 2)]
    assert all(lead.id.startswith("web-") and lead.url.startswith(BASE) for lead in leads)
    assert "Belépés" not in titles and "Összes állás" not in titles


class InventingLLM:
    """Olyan „modell”, ami nem létező linkre hivatkozik – ezt az ügynöknek ki kell dobnia."""

    mode, model = "test", "test"

    async def structured(self, *, agent, system, inputs, schema, effort="medium"):
        return BrowseStep(
            jobs=[
                BrowsedJob(title="Kitalált állás", company="X", location="", link_index=999),
                BrowsedJob(title="Valódi", company="ACME", location="Budapest", link_index=3),
            ],
            next_link_index=0,
            note="",
        )


def test_find_leads_ignores_invented_link_indices():
    leads = asyncio.run(browser_scout.find_leads(InventingLLM(), FakeBrowser(PAGES), f"{BASE}/allasok/1,0,0,python"))
    assert [lead.title for lead in leads] == ["Valódi"]


def test_discover_web_emits_steps_and_web_recommendations():
    async def go():
        run = orchestrator.Run()
        cv = (config.DATA_DIR / "cv_palyakezdo.md").read_text(encoding="utf-8")
        orchestrator.start(
            run, orchestrator.discover_web(run, MockLLM(), FakeBrowser(PAGES), f"{BASE}/allasok/1,0,0,python", cv)
        )
        return [event async for event in run.stream()]

    events = asyncio.run(go())
    assert events[-1]["type"] == "run_done"
    assert [event["step"] for event in events if event["type"] == "browser_step"] == [1, 2]
    recommendations = next(event for event in events if event["type"] == "recommendations")
    assert recommendations["total"] == 5
    assert len(recommendations["jobs"]) == 5  # alapból az 5 legjobb ajánlat
    assert all(job["source"] == "web" for job in recommendations["jobs"])


def test_discover_web_reports_browser_errors():
    async def go():
        run = orchestrator.Run()
        orchestrator.start(run, orchestrator.discover_web(run, MockLLM(), FakeBrowser({}), f"{BASE}/x", "cv"))
        return [event async for event in run.stream()]

    events = asyncio.run(go())
    assert events[-1]["type"] == "error"
    assert "Nincs ilyen oldal" in events[-1]["message"]


# --- végpontok ----------------------------------------------------------------

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(server, "llm", MockLLM())
    monkeypatch.setattr(server, "browser", FakeBrowser(PAGES))
    monkeypatch.setattr(server, "check_url", lambda url: url)  # a kamu domaint nem kell feloldani
    with TestClient(server.app) as test_client:
        yield test_client


def test_api_discover_web_and_fetch_posting(client):
    response = client.post("/api/discover/web", json={"cv_text": "Python", "url": f"{BASE}/allasok/1,0,0,python"})
    assert response.status_code == 200
    with client.stream("GET", f"/api/runs/{response.json()['run_id']}/events") as stream:
        events = [json.loads(line[6:]) for line in stream.iter_lines() if line.startswith("data: ")]
    jobs = next(event for event in events if event["type"] == "recommendations")["jobs"]
    junior = next(job for job in jobs if job["title"] == "Junior Python fejlesztő")

    posting = client.post("/api/postings/fetch", json={"url": junior["url"]})
    assert posting.status_code == 200
    assert "SQL ismeret" in posting.json()["text"]
    assert posting.json()["title"] == "Junior Python fejlesztő – ACME"


def test_api_discover_web_builds_profession_url(client):
    response = client.post("/api/discover/web", json={"cv_text": "Python", "keyword": "python"})
    assert response.json()["start_url"] == "https://www.profession.hu/allasok/1,0,0,python"


def test_api_discover_web_without_keyword_uses_cv(client):
    """Se cím, se keresőszó: az ügynök az önéletrajzból választ keresőszót (a futás része)."""
    cv = "# Kiss Bence\n\nVillanyszerelő · Kecskemét · kiss@example.com\n"
    response = client.post("/api/discover/web", json={"cv_text": cv, "filters": {"region": "bacs-kiskun"}})
    assert response.status_code == 200
    with client.stream("GET", f"/api/runs/{response.json()['run_id']}/events") as stream:
        events = [json.loads(line[6:]) for line in stream.iter_lines() if line.startswith("data: ")]
    keyword = next(event for event in events if event["type"] == "keyword")
    assert keyword["keyword"] == "villanyszerelő"
    assert any("bacs-kiskun" in event.get("url", "") for event in events) or events[-1]["type"] == "error"

    # Tesztelői kérés: a magától kitöltött (nem kézzel beírt) keresőszó mellé rokon keresőszavakkal
    # is keres, keresőszavanként kevesebb oldallal; a duplák (kis-nagybetű) kiesnek.
    from hired.models import SearchKeyword

    class WithAlternatives(MockLLM):
        async def structured(self, *, agent, system, inputs, schema, effort="medium"):
            if agent == "keyword":
                return SearchKeyword(keyword="x", alternatives=[
                    "python backend", "PYTHON BACKEND", "egy nagyon hosszú mondat keresőszó helyett", "python",
                ])
            return await super().structured(agent=agent, system=system, inputs=inputs, schema=schema, effort=effort)

    urls = {
        "python fejlesztő": f"{BASE}/allasok/1,0,0,python",
        "python backend": f"{BASE}/allasok/2,0,0,python",
        "python": f"{BASE}/allasok/1,0,0,python",  # ugyanaz az oldal: a hirdetések nem duplázódnak
    }

    async def scenario():
        run = orchestrator.Run()
        orchestrator.start(run, orchestrator.discover_web(
            run, WithAlternatives(), FakeBrowser(PAGES), None, "CV",
            url_for_keyword=urls.get, primary_keyword="python fejlesztő",
        ))
        return [event async for event in run.stream()]

    events = asyncio.run(scenario())
    keyword = next(event for event in events if event["type"] == "keyword")
    assert keyword["keyword"] == "python fejlesztő" and keyword["alternatives"] == ["python backend", "python"]
    steps = [event for event in events if event["type"] == "browser_step"]
    assert [(step["keyword"], step["step"]) for step in steps] == [
        ("python fejlesztő", 1), ("python backend", 1), ("python", 1),
    ]
    jobs = next(event for event in events if event["type"] == "recommendations")
    assert jobs["total"] >= 4 and len({job["url"] for job in jobs["jobs"]}) == len(jobs["jobs"])


def test_api_cv_keyword_suggestion(client):
    cv = "# Nagy Ádám\n\nVillamosmérnök · Miskolc · nagy@example.com\n"
    response = client.post("/api/cv/keyword", json={"cv_text": cv})
    assert response.status_code == 200 and response.json()["keyword"] == "villamosmérnök"
    assert client.post("/api/cv/keyword", json={"cv_text": " "}).status_code == 422


def test_api_discover_web_without_keyword_needs_usable_cv(client):
    response = client.post("/api/discover/web", json={"cv_text": "x"})
    with client.stream("GET", f"/api/runs/{response.json()['run_id']}/events") as stream:
        events = [json.loads(line[6:]) for line in stream.iter_lines() if line.startswith("data: ")]
    assert events[-1]["type"] == "error" and "keresőszó" in events[-1]["message"]


def test_run_can_be_cancelled(client):
    from hired import orchestrator

    async def scenario():
        run = orchestrator.Run()
        orchestrator.start(run, asyncio.sleep(30))
        await asyncio.sleep(0)
        assert run.cancel()
        events = [event async for event in run.stream()]
        assert events[-1]["type"] == "cancelled" and run.finished
        assert not run.cancel()  # a befejezett futást nem lehet újra megszakítani

    asyncio.run(scenario())
    assert client.post("/api/runs/nincs/cancel").status_code == 404


def test_region_check_and_remote_jobs_are_flagged():
    from hired.agents.browser_scout import _collect, region_matches
    from hired.models import SearchFilters

    assert region_matches("budapest", "Budapest XIII. kerület") and region_matches("budapest", "")
    assert not region_matches("budapest", "Debrecen")
    assert not region_matches("csongrad-csanad", "Budapest")
    assert region_matches("csongrad-csanad", "Csongrád-Csanád megye, Szeged") and region_matches("pest", "Budapest")

    page = snapshot_from_html(f"{BASE}/allasok/1,0,0,python", PAGE_1)
    decision = BrowseStep(
        jobs=[
            BrowsedJob(title="Szegedi", company="A", location="Szeged", link_index=1),
            BrowsedJob(title="Pesti, távmunka", company="B", location="Budapest", link_index=2, remote=True),
            BrowsedJob(title="Pesti, bejárós", company="C", location="Budapest", link_index=3),
        ],
        next_link_index=0,
        note="",
    )
    leads: dict = {}
    skipped = _collect(leads, page, decision, set(), SearchFilters(region="csongrad-csanad"))
    by_title = {lead.title: lead for lead in leads.values()}
    assert skipped == 1 and set(by_title) == {"Szegedi", "Pesti, távmunka"}
    assert by_title["Pesti, távmunka"].remote and "távmunkában" in by_title["Pesti, távmunka"].location_note
    assert by_title["Szegedi"].location_note == ""
    # Bejárós szűrőnél a távmunkás, más helyszínű hirdetés sem maradhat bent.
    leads = {}
    _collect(leads, page, decision, set(), SearchFilters(region="csongrad-csanad", work_mode="onsite"))
    assert [lead.title for lead in leads.values()] == ["Szegedi"]


def test_api_rejects_local_urls(monkeypatch):
    monkeypatch.setattr(server, "llm", MockLLM())
    with TestClient(server.app) as test_client:
        response = test_client.post("/api/discover/web", json={"cv_text": "x", "url": "http://localhost:8000/"})
    assert response.status_code == 422


# --- OmniRoute ----------------------------------------------------------------

ANALYSIS = {
    "title": "Junior Python fejlesztő",
    "company": "ACME",
    "level": "junior",
    "language": "hu",
    "requirements": [{"id": "", "text": "Python", "kind": "kotelezo"}],
    "keywords": ["Python"],
}


def _omniroute(handler) -> OmniRouteLLM:
    return OmniRouteLLM(
        base_url="http://omniroute.test/v1", api_key="test", model="combo", transport=httpx.MockTransport(handler)
    )


def _reply(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}, "finish_reason": "stop"}]})


def test_omniroute_falls_back_when_json_schema_unsupported():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append(body)
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer test"
        if "response_format" in body:
            return httpx.Response(400, json={"error": "response_format not supported"})
        return _reply("Íme:\n```json\n" + json.dumps(ANALYSIS, ensure_ascii=False) + "\n```")

    llm = _omniroute(handler)
    result = asyncio.run(llm.structured(agent="analyzer", system="s", inputs={"a": "b"}, schema=JobAnalysis))
    assert result.title == "Junior Python fejlesztő"
    assert [("response_format" in body) for body in requests] == [True, False]
    assert requests[0]["model"] == "combo"


def test_omniroute_retries_once_on_invalid_json():
    replies = iter(['{"title": "hiányos"}', json.dumps(ANALYSIS)])
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content)["messages"])
        return _reply(next(replies))

    result = asyncio.run(_omniroute(handler).structured(agent="analyzer", system="s", inputs={}, schema=JobAnalysis))
    assert result.level == "junior"
    assert "nem felel meg a sémának" in seen[1][-1]["content"]


def test_omniroute_retries_once_on_upstream_error():
    replies = iter([httpx.Response(502, json={}), _reply(json.dumps(ANALYSIS))])
    llm = _omniroute(lambda request: next(replies))
    result = asyncio.run(llm.structured(agent="analyzer", system="s", inputs={}, schema=JobAnalysis))
    assert result.company == "ACME"


def test_omniroute_auth_error_is_readable():
    llm = _omniroute(lambda request: httpx.Response(401, json={}))
    with pytest.raises(LLMError, match="OMNIROUTE_API_KEY"):
        asyncio.run(llm.structured(agent="analyzer", system="s", inputs={}, schema=JobAnalysis))


def _sse(*chunks: dict, hang: bool = False) -> httpx.Response:
    """Streamelt OmniRoute-válasz; hang=True: a darabok után a kapcsolat nyitva marad, de nem jön több."""

    class Stream(httpx.AsyncByteStream):
        async def __aiter__(self):
            for chunk in chunks:
                yield f"data: {json.dumps(chunk)}\n\n".encode()
            if hang:
                await asyncio.sleep(3600)
            yield b"data: [DONE]\n\n"

    return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Stream())


KEEPALIVE = {"model": "keepalive", "choices": [{"index": 0, "delta": {}, "finish_reason": None}]}


def _delta(text: str, finish=None) -> dict:
    return {"model": "m", "choices": [{"index": 0, "delta": {"content": text}, "finish_reason": finish}]}


def test_omniroute_assembles_streamed_reply(monkeypatch):
    body = json.dumps(ANALYSIS)
    llm = _omniroute(lambda request: _sse(KEEPALIVE, _delta(body[:20]), _delta(body[20:], "stop")))
    result = asyncio.run(llm.structured(agent="analyzer", system="s", inputs={}, schema=JobAnalysis))
    assert result.company == "ACME"
    # A ténylegesen válaszoló modell hívásonként egyszer számít; az életjel nem modell.
    assert llm.served_models == {"m": 1}

    # Valós eset: az OmniRoute az auto/claude-sonnet kérésre csendben a qwen/qwen3.8-27b-vel
    # válaszolt (a Claude-útvonal nem működött). A felület ezt jelzi; ugyanabból a családból
    # válaszoló modell vagy egy általános kombó (auto/best-chat) nem figyelmeztetés.
    monkeypatch.setattr(server, "llm", llm)
    llm.model, llm.served_models = "auto/claude-sonnet", {"qwen/qwen3.8-27b": 3}
    assert server.served_info()["served_other"] == ["qwen/qwen3.8-27b"]
    llm.served_models = {"anthropic/claude-sonnet-4-6": 2}
    assert server.served_info()["served_other"] == []
    llm.model, llm.served_models = "auto/best-chat", {"qwen/qwen3.8-27b": 1}
    assert server.served_info()["served_other"] == []


def test_omniroute_retries_stalled_provider_quickly(monkeypatch):
    # Valós eset: a gateway csak életjelet küldött, a szolgáltató percekig nem válaszolt.
    monkeypatch.setattr(config, "OMNIROUTE_STALL_TIMEOUT", 0.2)
    replies = iter([_sse(KEEPALIVE, hang=True), _sse(_delta(json.dumps(ANALYSIS), "stop"))])
    llm = _omniroute(lambda request: next(replies))
    started = time.monotonic()
    result = asyncio.run(llm.structured(agent="analyzer", system="s", inputs={}, schema=JobAnalysis))
    assert result.company == "ACME"
    assert time.monotonic() - started < 5


def test_omniroute_gives_readable_error_when_every_attempt_stalls(monkeypatch):
    monkeypatch.setattr(config, "OMNIROUTE_STALL_TIMEOUT", 0.1)
    llm = _omniroute(lambda request: _sse(KEEPALIVE, hang=True))
    with pytest.raises(LLMError, match="nem válaszolt időben"):
        asyncio.run(llm.structured(agent="scout", system="s", inputs={}, schema=JobAnalysis))


def test_omniroute_retries_when_routed_to_a_retired_model():
    # Valós eset: a gateway egy megszűnt modellhez irányított (410), a következő próbálkozás jó.
    replies = iter([httpx.Response(410, json={"error": "gone"}), _reply(json.dumps(ANALYSIS))])
    llm = _omniroute(lambda request: next(replies))
    assert asyncio.run(llm.structured(agent="analyzer", system="s", inputs={}, schema=JobAnalysis)).company == "ACME"


def test_find_leads_keeps_first_page_when_a_later_page_fails():
    class FailsOnPage2(MockLLM):
        calls = 0

        async def structured(self, **kwargs):
            FailsOnPage2.calls += 1
            if FailsOnPage2.calls == 2:
                raise LLMError("OmniRoute-hiba (410)")
            return await super().structured(**kwargs)

    leads = asyncio.run(browser_scout.find_leads(FailsOnPage2(), FakeBrowser(PAGES), f"{BASE}/allasok/1,0,0,python"))
    assert [lead.title for lead in leads] == ["Junior Python fejlesztő", "Python backend developer", "Senior Data Engineer"]


def test_omniroute_retries_upstream_error_reported_as_400_without_dropping_schema():
    upstream = {"error": {"message": "nvidia/openai/gpt-oss-120b: model — [410]: Upstream error: 410"}}
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        return httpx.Response(400, json=upstream) if len(requests) == 1 else _reply(json.dumps(ANALYSIS))

    llm = _omniroute(handler)
    assert asyncio.run(llm.structured(agent="matcher", system="s", inputs={}, schema=JobAnalysis)).company == "ACME"
    assert all("response_format" in body for body in requests)  # a sémás kimenetet nem kapcsoltuk ki


# --- keresési szűrők: megye, település, munkavégzés, óraszám -------------------------------

def test_profession_url_with_filters():
    from hired.models import SearchFilters

    plain = profession_search_url("python", SearchFilters())
    assert plain == "https://www.profession.hu/allasok/1,0,0,python"
    url = profession_search_url("python", SearchFilters(region="budapest", work_mode="hybrid", hours="part"))
    fields = url.removeprefix("https://www.profession.hu/allasok/budapest/").split(",")
    assert fields[:4] == ["1", "0", "23", "python"] and fields[36] == "5" and fields[37] == "2"
    remote = profession_search_url("python", SearchFilters(work_mode="remote")).split(",")
    assert remote[36] == "6" and len(remote) == 37
    # bejárósra és településre a Profession.hu nem szűr: ezeket az ügynök szűri
    assert profession_search_url("python", SearchFilters(work_mode="onsite", city="Szeged")) == plain


def test_find_leads_applies_filters():
    from hired.agents.browser_scout import city_matches
    from hired.models import SearchFilters

    assert city_matches("Győr", "Gyor, Győr-Moson-Sopron") and city_matches("szeged", "")
    assert not city_matches("Szeged", "Budapest XI. kerület")

    seen_inputs = []

    class FilteringLLM:
        mode, model = "test", "test"

        async def structured(self, *, agent, system, inputs, schema, effort="medium"):
            seen_inputs.append(inputs)
            return BrowseStep(
                jobs=[
                    BrowsedJob(title="Szegedi állás", company="A", location="Szeged", link_index=3),
                    BrowsedJob(title="Pesti állás", company="B", location="Budapest", link_index=4),
                    BrowsedJob(title="Ismeretlen hely", company="C", location="", link_index=5),
                    BrowsedJob(title="Csak távmunka", company="D", location="Szeged", link_index=6,
                               matches_filters=False),
                ],
                next_link_index=0,
                note="",
            )

    filters = SearchFilters(city="Szeged", work_mode="onsite")
    leads = asyncio.run(
        browser_scout.find_leads(FilteringLLM(), FakeBrowser(PAGES), f"{BASE}/allasok/1,0,0,python", filters=filters)
    )
    assert [lead.title for lead in leads] == ["Szegedi állás", "Ismeretlen hely"]
    assert "bejárós" in seen_inputs[0]["search_filters"] and "Szeged" in seen_inputs[0]["search_filters"]


def test_api_discover_web_passes_filters(client):
    response = client.post(
        "/api/discover/web",
        json={"cv_text": "CV", "keyword": "python", "filters": {"region": "csongrad-csanad", "hours": "full"}},
    )
    assert response.status_code == 200
    assert response.json()["start_url"].startswith("https://www.profession.hu/allasok/csongrad-csanad/1,0,29,python,")
    assert client.post("/api/discover/web", json={"cv_text": "CV", "keyword": "x", "filters": {"region": "mars"}}).status_code == 422
    assert {"id": "budapest", "label": "Budapest"} in client.get("/api/config").json()["regions"]


def test_omniroute_warm_up_survives_a_stalled_first_request(monkeypatch):
    # Valós eset: az OmniRoute indulás utáni első kérése beragad, a második már azonnal válaszol.
    monkeypatch.setattr(config, "OMNIROUTE_STALL_TIMEOUT", 0.1)
    replies = iter([_sse(KEEPALIVE, hang=True), _sse(_delta("ok", "stop"))])
    assert asyncio.run(_omniroute(lambda request: next(replies)).warm_up()) is True
    assert asyncio.run(_omniroute(lambda request: _sse(KEEPALIVE, hang=True)).warm_up()) is False


def test_omniroute_keeps_trying_when_routed_to_retired_models_repeatedly(monkeypatch):
    # Valós eset: a gateway háromszor egymás után megszűnt modellt választott (410).
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    gone = {"error": {"message": "nvidia/openai/gpt-oss-120b: model — [410]: Upstream error: 410"}}
    replies = iter([httpx.Response(410, json=gone)] * 4 + [_reply(json.dumps(ANALYSIS))])
    llm = _omniroute(lambda request: next(replies))
    assert asyncio.run(llm.structured(agent="writer", system="s", inputs={}, schema=JobAnalysis)).company == "ACME"


_real_sleep = asyncio.sleep


async def _no_sleep(seconds, *args, **kwargs):
    await _real_sleep(0)


# --- előretöltés (a következő találati oldal párhuzamos feldolgozása) --------

PAGED = {
    f"{BASE}/allasok/{n},0,0,python": f"""<html><head><title>{n}. oldal</title></head><body>
  <a href="/allas/allas-{n}-a">Állás {n}A</a> <a href="/allas/allas-{n}-b">Állás {n}B</a>
  <a href="/allasok/{n + 1},0,0,python">{n + 1}</a>
</body></html>"""
    for n in range(1, 6)
}


def test_guess_next_page_only_accepts_the_pager_link():
    page = snapshot_from_html(f"{BASE}/allasok/1,0,0,python", PAGED[f"{BASE}/allasok/1,0,0,python"])
    assert browser_scout.guess_next_page(page) == f"{BASE}/allasok/2,0,0,python"
    # A „Következő” szövegű link nem oldalszám: nincs találgatás.
    assert browser_scout.guess_next_page(snapshot_from_html(f"{BASE}/allasok/1,0,0,python", PAGE_1)) is None


class SlowPagerLLM:
    """Minden oldalon 0,2 mp-ig „gondolkodik”, felveszi a hirdetéseket, és a lapozó linkre lép."""

    mode, model = "test", "test"

    def __init__(self, follow: bool = True) -> None:
        self.follow = follow
        self.calls = 0

    async def structured(self, *, agent, system, inputs, schema, effort="medium"):
        self.calls += 1
        await asyncio.sleep(0.2)
        lines = inputs["page"].splitlines()
        jobs = [
            BrowsedJob(title=line.split("] ")[1].split(" -> ")[0], company="C", location="", link_index=int(line[1:line.index("]")]))
            for line in lines
            if line.startswith("[") and "/allas/" in line
        ]
        pager = next((int(line[1:line.index("]")]) for line in lines if line.startswith("[") and "/allasok/" in line), 0)
        return BrowseStep(jobs=jobs, next_link_index=pager if self.follow else 0, note="")


def test_prefetch_gives_same_leads_faster():
    llm = SlowPagerLLM()
    started = time.perf_counter()
    leads = asyncio.run(browser_scout.find_leads(llm, FakeBrowser(PAGED), f"{BASE}/allasok/1,0,0,python", max_pages=3))
    elapsed = time.perf_counter() - started
    assert [lead.title for lead in leads] == ["Állás 1A", "Állás 1B", "Állás 2A", "Állás 2B", "Állás 3A", "Állás 3B"]
    assert llm.calls == 3  # nincs fölösleges hívás a 4. oldalra
    assert elapsed < 0.45  # sorban 3 × 0,2 mp lenne


def test_prefetch_is_discarded_when_model_stops():
    llm = SlowPagerLLM(follow=False)
    browser = FakeBrowser(PAGED)
    leads = asyncio.run(browser_scout.find_leads(llm, browser, f"{BASE}/allasok/1,0,0,python", max_pages=3))
    assert [lead.title for lead in leads] == ["Állás 1A", "Állás 1B"]  # a 2. oldal előretöltése nem kerül be

