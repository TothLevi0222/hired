"""Biztonsági regressziós tesztek: a biztonsági auditban talált és javított hibák."""

from __future__ import annotations

import asyncio
import io
import socket
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from hired import config, server
from hired.agents import scout
from hired import browser as browser_module
from hired.browser import BrowserError, HttpBrowser, PlaywrightBrowser
from hired.cv_parser import CvParseError, docx_to_markdown
from hired.models import JobLead


@pytest.fixture(autouse=True)
def no_delay(monkeypatch):
    monkeypatch.setattr(config, "MOCK_DELAY", 0)


# Hermetikus tesztek: a nyilvános tesztdomain kamu DNS-feloldást kap (internet nélkül, CI-ban is
# fusson); az IP-címeket (pl. 127.0.0.1) a valódi getaddrinfo oldja fel, hálózat nélkül.
_FAKE_PUBLIC = {"example.com": "93.184.215.14"}


@pytest.fixture
def fake_dns(monkeypatch):
    real = socket.getaddrinfo

    def getaddrinfo(host, port, *args, **kwargs):
        if host in _FAKE_PUBLIC:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (_FAKE_PUBLIC[host], port))]
        return real(host, port, *args, **kwargs)

    monkeypatch.setattr(browser_module.socket, "getaddrinfo", getaddrinfo)


@pytest.fixture
def client():
    return TestClient(server.app)


def test_redirect_to_internal_address_is_blocked_before_the_request_is_sent(fake_dns):
    """S1 – vak SSRF: egy nyilvános oldal átirányít a 127.0.0.1-re; a belső kérés nem mehet el."""
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"location": "http://127.0.0.1:8765/admin"})

    with pytest.raises(BrowserError, match="belső hálózati"):
        asyncio.run(HttpBrowser(transport=httpx.MockTransport(handler)).open("https://example.com/jobs"))
    assert not any("127.0.0.1" in url for url in sent)


def test_playwright_robots_redirect_to_internal_address_is_not_sent(fake_dns, monkeypatch):
    """S1b – a review találta: a Playwright-ág robots.txt-kérése ellenőrzés nélkül követte az
    átirányítást, így egy nyilvános oldal robots.txt-je a 127.0.0.1-re küldhette a kérést."""
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://127.0.0.1:8765/admin"})

    browser_module._robots_cache.clear()
    page = "<html><head><title>Állások</title></head><body>ok</body></html>"
    monkeypatch.setattr(PlaywrightBrowser, "_render_in_thread", lambda self, url: (url, page))
    snapshot = asyncio.run(PlaywrightBrowser(transport=httpx.MockTransport(handler)).open("https://example.com/jobs"))
    assert snapshot.title == "Állások"
    assert sent == ["https://example.com/robots.txt"]  # az átirányítás belső célja nem ment el
    browser_module._robots_cache.clear()


def test_scout_drops_non_http_links():
    """S2 – egy értesítő e-mailből a modell javascript: linket adhat vissza; ez nem kerülhet a felületre."""
    leads = [
        JobLead(id="", title="Rossz", company="X", location="", url="javascript:alert(document.cookie)"),
        JobLead(id="", title="Jó", company="Y", location="", url="https://www.linkedin.com/jobs/view/123/"),
    ]
    assert [lead.title for lead in scout._assign_ids(leads)] == ["Jó"]


def test_unknown_host_header_is_rejected(client):
    """S3 – DNS-rebinding: idegen Host fejléccel a szerver nem válaszol."""
    assert client.get("/api/config", headers={"host": "evil.example"}).status_code == 400
    assert client.get("/api/config", headers={"host": "localhost:8000"}).status_code == 200
    assert client.get("/api/config", headers={"host": "hired.localhost:8000"}).status_code == 200


def test_oversized_inputs_are_rejected(client):
    """S4 – túl nagy feltöltés / szöveg: 422, mielőtt bármi feldolgozná."""
    huge = "QUFB" * 4_000_000
    assert client.post("/api/cv/parse", json={"filename": "a.md", "content_base64": huge}).status_code == 422
    big_text = "a" * (server.MAX_TEXT + 1)
    assert client.post("/api/apply", json={"cv_text": big_text, "posting_text": "x"}).status_code == 422


def test_docx_zip_bomb_is_rejected_before_decompression(monkeypatch):
    """S5 – tömörítési bomba: a kicsomagolt méretet olvasás előtt ellenőrizzük."""
    monkeypatch.setattr("hired.cv_parser.MAX_DOCX_XML_BYTES", 1000)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", "<a>" + "x" * 5000 + "</a>")
    with pytest.raises(CvParseError, match="túl nagy"):
        docx_to_markdown(buffer.getvalue())


def test_text_plain_cross_site_post_is_rejected(client):
    """S6 – CSRF: egy idegen oldal text/plain űrlappal nem indíthat futást (nincs JSON)."""
    response = client.post(
        "/api/apply", content='{"cv_text":"x","posting_text":"y"}', headers={"content-type": "text/plain"}
    )
    assert response.status_code == 422


def test_run_registry_is_bounded(client, monkeypatch):
    """S7 – a befejezett futások naplója nem nőhet a végtelenségig."""
    monkeypatch.setattr(server, "MAX_RUNS", 3)
    server.runs.clear()
    for _ in range(6):
        run = server._register(server.orchestrator.Run())
        run.finished = True
    assert len(server.runs) <= 4


@pytest.mark.parametrize(
    "url",
    ["http://127.0.0.1:20128/v1/models", "http://localhost:8000", "file:///c:/windows/win.ini",
     "http://169.254.169.254/latest/meta-data/", "http://[::1]/"],
)
def test_posting_fetch_refuses_local_targets(client, url):
    """S8 – SSRF közvetlenül: helyi, belső, metaadat- és nem http címek elutasítása."""
    assert client.post("/api/postings/fetch", json={"url": url}).status_code == 422


def test_base64_garbage_is_a_clean_error(client):
    response = client.post("/api/cv/parse", json={"filename": "a.pdf", "content_base64": "@@@"})
    assert response.status_code == 422


def test_every_agent_prompt_carries_the_data_not_instructions_rule():
    """S9 – promptinjekció: minden ügynök rendszerpromptja megkapja, hogy a bemenet adat, nem utasítás."""
    import json as _json

    from hired.llm import DATA_RULE, OmniRouteLLM
    from hired.models import QuickScoreList

    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(_json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"scores": []}'}, "finish_reason": "stop"}]})

    llm = OmniRouteLLM(base_url="http://gateway.test/v1", api_key="x", model="m", transport=httpx.MockTransport(handler))
    asyncio.run(llm.structured(agent="t", system="FELADAT", inputs={"posting": "x"}, schema=QuickScoreList))
    assert DATA_RULE.strip() in sent[0]["messages"][0]["content"]
