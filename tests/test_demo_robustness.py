"""Demóbiztonság: a teljes kódbázis átnézésekor talált hibák regressziós tesztjei.

Mind olyan eset, ami egy élő bemutatón eltörte volna a futást vagy félrevezető eredményt adott
volna: közös (rate limitelt) kulcs, akadozó Wi-Fi, ismeretlen gateway, valódi Word/PDF-önéletrajz,
a mock tartalék vegyes (élő + mock) futásban. Hálózat nélkül futnak.
"""

from __future__ import annotations

import asyncio
import io
import json
import zipfile

import httpx
import pytest

from hired import browser, config, keycheck, orchestrator, providers
from hired.agents import cv_formatter, fact_checker, matcher
from hired.cv_parser import Line, extract_text, letter_text, lines_to_markdown
from hired.llm import FallbackLLM, LLMError, LLMUnavailable, OpenAICompatLLM, extract_json, make_llm
from hired.mock_llm import MockLLM, tech_in
from hired.models import JobAnalysis, JobLead, MatchRow, MatchTable, Requirement
from hired.sources import saved_posting

REAL_SLEEP = asyncio.sleep  # a gyorsító fixture előtti, valódi várakozás

ANALYSIS = {
    "title": "Junior Python fejlesztő",
    "company": "ACME",
    "level": "junior",
    "language": "hu",
    "requirements": [{"id": "", "text": "Python", "kind": "kotelezo"}],
    "keywords": ["Python"],
}


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(config, "MOCK_DELAY", 0)
    real_sleep = asyncio.sleep

    async def no_wait(_seconds, *args, **kwargs):
        await real_sleep(0)

    monkeypatch.setattr("hired.llm.asyncio.sleep", no_wait)
    monkeypatch.setattr("hired.keycheck.asyncio.sleep", no_wait)


def _reply(content) -> httpx.Response:
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    return httpx.Response(200, json={"choices": [{"message": {"content": text}, "finish_reason": "stop"}]})


def _llm(handler, **kwargs) -> OpenAICompatLLM:
    kwargs.setdefault("api_key", "sk-proj-teszt")
    kwargs.setdefault("model", "gpt-teszt")
    return OpenAICompatLLM(transport=httpx.MockTransport(handler), **kwargs)


def _ask(llm):
    return asyncio.run(llm.structured(agent="analyzer", system="s", inputs={"a": "b"}, schema=JobAnalysis))


class _Down:
    mode = "api"
    model = "m"
    label = "Teszt"

    def __init__(self, exc=None):
        self.calls = 0
        self.exc = exc or LLMUnavailable("Túl sok kérés (rate limit) – Teszt.")

    async def structured(self, **kwargs):
        self.calls += 1
        raise self.exc


def _cv(name: str) -> str:
    return (config.DATA_DIR / name).read_text(encoding="utf-8")


def _run(llm, **kwargs) -> list[dict]:
    async def go():
        run = orchestrator.Run()
        orchestrator.start(run, orchestrator.apply(run, llm, **kwargs))
        return [event async for event in run.stream()]

    return asyncio.run(go())


# --- demóbiztosíték (FallbackLLM) ----------------------------------------------------------


def test_fallback_without_mock_handler_keeps_rule_based_cv():
    # Valós hiba: HIRED_FALLBACK=mock mellett egy PDF-feltöltés KeyError-ral 500-at adott.
    llm = FallbackLLM(_Down(), MockLLM())
    markdown, problem = asyncio.run(cv_formatter.format_cv(llm, [Line("Kovács Péter", 20), Line("Python", 11)]))
    assert markdown is None and "rate limit" in problem
    assert llm.fallbacks == 0  # ezt nem a mock szolgálta ki


def test_breaker_skips_dead_provider_for_a_while():
    primary = _Down()
    llm = FallbackLLM(primary, MockLLM())
    cv = _cv("cv_palyakezdo.md")
    events = _run(llm, cv_text=cv, projects="", posting_text=saved_posting("4000000001"))
    assert events[-1]["type"] == "run_done", events[-1]
    assert primary.calls == 1  # utána a megszakító miatt már nem próbálta (nem vár percekig)
    assert llm.fallbacks >= 5 and "rate limit" in llm.last_error


def test_fallback_on_unexpected_exception_too():
    llm = FallbackLLM(_Down(RuntimeError("valami váratlan")), MockLLM())
    result = asyncio.run(llm.structured(agent="analyzer", system="s", inputs={"job_posting": saved_posting("4000000001")},
                                        schema=JobAnalysis))
    assert result.requirements and llm.fallbacks == 1


def test_mock_letter_is_not_judged_by_length_in_fallback_runs():
    # A mock szándékosan rövid levelet ír: demóbiztosítéknál ne legyen ettől extra kör és figyelmeztetés.
    llm = FallbackLLM(_Down(), MockLLM())
    events = _run(llm, cv_text=_cv("cv_senior.md"), projects="", posting_text=saved_posting("4000000002"))
    result = next(e for e in events if e["type"] == "result")
    pure = _run(MockLLM(), cv_text=_cv("cv_senior.md"), projects="", posting_text=saved_posting("4000000002"))
    assert result["scores"] == next(e for e in pure if e["type"] == "result")["scores"]
    assert not any("csak" in w and "szó" in w for w in result["letter_warnings"])


def test_bad_live_config_still_starts_server(monkeypatch):
    monkeypatch.setenv("HIRED_LLM", "omniroute")
    monkeypatch.setattr(config, "OMNIROUTE_BASE_URL", "")
    assert isinstance(make_llm(), MockLLM)


# --- OpenAI-kompatibilis kliens: szolgáltatói eltérések -------------------------------------------


def test_non_streamed_slow_body_times_out_as_llm_error(monkeypatch):
    # Valós hiba: a nem streamelt válasz lassú törzse sima TimeoutError-t dobott, ami átcsúszott a
    # demóbiztosítékon, és „Váratlan hiba: ” lett belőle.
    monkeypatch.setattr(config, "OMNIROUTE_STALL_TIMEOUT", 0.05)
    monkeypatch.setattr(config, "API_FIRST_TOKEN_TIMEOUT", 0.05)

    class SlowBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            await REAL_SLEEP(0.3)
            yield b"{}"

    handler = lambda request: httpx.Response(200, headers={"content-type": "application/json"}, stream=SlowBody())  # noqa: E731
    with pytest.raises(LLMUnavailable, match="nem válaszolt időben"):
        _ask(_llm(handler))


def test_dead_connection_fails_with_short_wait_not_first_token_patience(monkeypatch):
    # A gondolkodó modelleknek járó hosszú türelem csak a fejlécek után számít; egy halott
    # kapcsolat (nem jönnek fejlécek) a rövid határidővel bukjon el, hogy a megszakító időben lépjen.
    import time

    monkeypatch.setattr(config, "OMNIROUTE_STALL_TIMEOUT", 0.05)
    monkeypatch.setattr(config, "API_FIRST_TOKEN_TIMEOUT", 30)

    async def never_answers(request):
        await REAL_SLEEP(60)

    started = time.perf_counter()
    with pytest.raises(LLMUnavailable, match="nem válaszolt időben"):
        _ask(_llm(never_answers))
    assert time.perf_counter() - started < 5


def test_concurrent_calls_switching_token_param_do_not_crash():
    # Valós hiba: két párhuzamos hívás (előretöltés) közül a második KeyError-ral elszállt.
    def handler(request):
        if "max_tokens" in json.loads(request.content):
            return httpx.Response(400, json={"error": "Unsupported parameter: 'max_tokens'. Use 'max_completion_tokens'."})
        return _reply(ANALYSIS)

    llm = _llm(handler)

    async def both():
        return await asyncio.gather(*[llm.structured(agent="a", system="s", inputs={}, schema=JobAnalysis) for _ in range(3)])

    assert all(r.company == "ACME" for r in asyncio.run(both()))


def test_vllm_context_error_lowers_limit_instead_of_ping_pong():
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        limit = body.get("max_tokens", body.get("max_completion_tokens"))
        if limit > 8192 - 3000 - 64:
            return httpx.Response(400, json={"error": {"message": f"'max_tokens' or 'max_completion_tokens' is too large: {limit}. "
                                                       "This model's maximum context length is 8192 tokens and your request "
                                                       "has 3000 input tokens"}})
        return _reply(ANALYSIS)

    assert _ask(_llm(handler)).company == "ACME"
    assert "max_tokens" in bodies[-1] and bodies[-1]["max_tokens"] == 8192 - 3000 - 64


def test_schema_generation_failure_behind_gateway_falls_back_to_plain_json():
    # Valós eset (élő kiértékelés, Groq az OmniRoute mögött): „Failed to generate JSON”, 502-ként.
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        if "response_format" in body:
            return httpx.Response(502, json={"message": "[groq/openai/gpt-oss-120b] [400]: Failed to generate JSON. "
                                                        "Please adjust your prompt."})
        return _reply(ANALYSIS)

    assert _ask(_llm(handler)).company == "ACME"
    assert len(bodies) == 2 and "response_format" not in bodies[1]


def test_rate_limit_wrapped_in_502_is_waited_out_as_told(monkeypatch):
    # Valós eset (élő kiértékelés): Groq TPM-korlát („try again in 11.91s”), az OmniRoute 502-ként adja.
    waits = []

    async def record(seconds, *args, **kwargs):
        waits.append(seconds)

    monkeypatch.setattr("hired.llm.asyncio.sleep", record)
    replies = iter([
        httpx.Response(502, json={"message": "[groq/openai/gpt-oss-120b] [429]: Rate limit reached for model on tokens per "
                                             "minute (TPM): Limit 8000, Used 4227, Requested 5361. Please try again in 11.91s."}),
        _reply(ANALYSIS),
    ])
    assert _ask(_llm(lambda r: next(replies))).company == "ACME"
    assert waits and 12 <= waits[0] <= 13


def test_request_too_large_for_free_tier_shrinks_output_limit():
    # Valós eset: ingyenes Groq, 8000 TPM; a bemenet + max_tokens=8000 együtt 11174 → 413.
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        requested = 3174 + body["max_tokens"]  # bemenet + kimeneti korlát
        if requested > 8000:
            return httpx.Response(502, json={"message": "[413]: Request too large for model `openai/gpt-oss-120b` on tokens "
                                                        f"per minute (TPM): Limit 8000, Requested {requested}, please reduce your message size"})
        return _reply(ANALYSIS)

    assert _ask(_llm(handler)).company == "ACME"
    assert bodies[-1]["max_tokens"] == 8000 - 3174 - 200


def test_transient_connection_drop_is_retried():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.RemoteProtocolError("peer closed connection")
        return _reply(ANALYSIS)

    assert _ask(_llm(handler)).company == "ACME" and calls["n"] == 2


def test_quota_exhausted_fails_fast():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(429, json={"error": {"code": "insufficient_quota", "message": "You exceeded your current quota"}})

    with pytest.raises(LLMUnavailable, match="Elfogyott"):
        _ask(_llm(handler))
    assert calls["n"] == 1


def test_think_blocks_and_examples_do_not_break_json():
    text = '<think>Egy ilyen objektum kell: {"title": "..."}</think>\n' + json.dumps(ANALYSIS)
    assert json.loads(extract_json(text))["company"] == "ACME"
    text = 'Példa: {"x": 1} és a válasz:\n' + json.dumps(ANALYSIS) + "\nKész."
    assert json.loads(extract_json(text))["company"] == "ACME"


def test_model_is_picked_at_runtime_when_missing():
    seen = []

    def handler(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "text-embedding-3"}, {"id": "meta-llama/Llama-3.3-70B-Instruct"}]})
        seen.append(json.loads(request.content)["model"])
        return _reply(ANALYSIS)

    llm = OpenAICompatLLM(api_key="x", base_url="https://gw.egyetem.test/v1", model="", transport=httpx.MockTransport(handler))
    assert _ask(llm).company == "ACME"
    assert seen == ["meta-llama/Llama-3.3-70B-Instruct"]


# --- kulcsellenőrző ----------------------------------------------------------------------------------


def test_keycheck_waits_out_rate_limit_and_never_blames_a_valid_key(tmp_path, capsys):
    hosts = []

    def handler(request):
        hosts.append(request.url.host)
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "gpt-4.1"}]})
        return httpx.Response(429, json={"error": "rate limit"})

    code = asyncio.run(keycheck.main(["--kulcs", "sk-abc123456789012345", "--igen"], transport=httpx.MockTransport(handler),
                                     env_path=tmp_path / ".env"))
    out = capsys.readouterr().out
    assert code == 4 and "érvényes" in out and "--cim" not in out
    assert set(hosts) == {"api.openai.com"}  # nem küldte el más szolgáltatóknak
    assert not (tmp_path / ".env").exists()


def test_keycheck_always_asks_and_enter_keeps_old_key(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(config, "API_KEY", "sk-regi-kulcs-000000000000")
    monkeypatch.setattr(keycheck.getpass, "getpass", lambda prompt: asked.append(prompt) or "")
    seen = []

    def handler(request):
        seen.append(request.headers["Authorization"])
        return httpx.Response(401, json={})

    asyncio.run(keycheck.main(["--nem-ir"], transport=httpx.MockTransport(handler), env_path=tmp_path / ".env"))
    assert asked and "marad" in asked[0] and "sk-regi-kulcs-000000000000" not in asked[0]
    assert seen[0] == "Bearer sk-regi-kulcs-000000000000"


def test_write_env_comments_out_later_duplicates(tmp_path):
    env = tmp_path / ".env"
    env.write_text("﻿HIRED_LLM=auto\nexport HIRED_API_KEY=regi\nHIRED_LLM=mock\n", encoding="utf-8")
    keycheck.write_env({"HIRED_LLM": "api", "HIRED_API_KEY": "uj"}, env)
    lines = env.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "HIRED_LLM=api" and lines[1] == "HIRED_API_KEY=uj" and lines[2].startswith("# HIRED_LLM=mock")


def test_unambiguous_openai_key_is_not_sent_elsewhere():
    assert [p.id for p in providers.candidates("sk-proj-abc")] == ["openai"]
    assert "deepseek" in [p.id for p in providers.candidates("sk-abc")]


# --- tényellenőrzés és illesztés -----------------------------------------------------------------------


def test_planted_fabrication_is_removed_for_every_demo_posting():
    # Valós hiba: a „## Tapasztalat” címsor felmentett minden „…tapasztalat…” állítást.
    cv = _cv("cv_palyakezdo.md")
    for posting_id in ("4000000001", "4000000004"):
        events = _run(MockLLM(), cv_text=cv, projects="", posting_text=saved_posting(posting_id), plant=True)
        planted = next(e for e in events if e["type"] == "planted")
        first_check = next(e for e in events if e["type"] == "factcheck")
        assert first_check["unsupported"], (posting_id, planted)


def test_list_fragment_from_the_original_is_not_deleted():
    # Valós eset (élő futás): a modell a „React, ” töredéket jelölte kitaláltnak, pedig a React
    # benne van az önéletrajzban; a végén maradt vessző miatt a kódszintű őr nem ismerte fel.
    cv = _cv("cv_palyakezdo.md")
    assert fact_checker.in_source("React, ", cv, strict=True)
    assert not fact_checker.in_source("GitHub Actions / ", cv, strict=True)


def test_flagged_claim_with_bold_label_is_really_removed():
    draft_cv = "# Név\n\n- **Leadership:** led a team of 15 engineers across three countries\n- Python\n"
    assert not orchestrator._still_present("Python developer", type("D", (), {"cv_markdown": draft_cv, "cover_letter_markdown": ""})())
    cleaned = orchestrator._drop_lines(draft_cv, ["Leadership: led a team of 15 engineers across three countries"])
    assert "Leadership" not in cleaned and "- Python" in cleaned


def _analysis(n: int) -> JobAnalysis:
    return JobAnalysis(title="t", company="c", level="junior", language="hu", keywords=[],
                       requirements=[Requirement(id=f"R{i}", text=f"req {i}", kind="kotelezo") for i in range(1, n + 1)])


class _Fixed:
    mode = "api"
    model = "m"

    def __init__(self, result):
        self.result = result

    async def structured(self, **kwargs):
        return self.result


def test_matcher_fills_skipped_rows_and_drops_duplicates():
    rows = [MatchRow(requirement_id="r1", status="bizonyitek", evidence="x", suggestion=""),
            MatchRow(requirement_id="R1", status="hianyzik", evidence="", suggestion=""),
            MatchRow(requirement_id="R3", status="reszleges", evidence="y", suggestion="")]
    table = asyncio.run(matcher.match(_Fixed(MatchTable(rows=rows, summary="")), "cv", "", _analysis(3)))
    assert [(r.requirement_id, r.status) for r in table.rows] == [("R1", "bizonyitek"), ("R2", "hianyzik"), ("R3", "reszleges")]


def test_quick_score_never_drops_found_leads():
    from hired.models import QuickScore, QuickScoreList

    leads = [JobLead(id=f"web-{i}", title=f"Állás {i}", company="c", location="", url=f"https://x.test/{i}") for i in range(3)]
    scores = QuickScoreList(scores=[QuickScore(job_id="0", score=70, reason="ok"), QuickScore(job_id="nincs", score=90, reason="")])
    result = asyncio.run(matcher.quick_score(_Fixed(scores), "cv", leads))
    assert [s.job_id for s in result] == ["web-0", "web-1", "web-2"] and result[0].score == 70


def test_own_hungarian_letter_with_english_posting_does_not_loop():
    letter = ("Tisztelt Csapat!\n\nKisgyerekkorom óta érdekel, hogyan működnek a számítógépek, ezért választottam "
              "a programtervező informatikus szakot az egyetemen.\n\nÜdvözlettel:\nSzabó Lili\n")
    events = _run(MockLLM(), cv_text=_cv("cv_senior.md"), projects="", posting_text=saved_posting("4000000002"),
                  cover_letter=letter)
    result = next(e for e in events if e["type"] == "result")
    assert not any("kimaradt" in w for w in result["letter_warnings"])


def test_mock_tech_detection_ignores_common_words():
    assert tech_in("University hackathon (spring 2025), I excel at teaching") == []
    assert tech_in("Spring Boot, Excel, React") == ["React", "Spring", "Excel"]


def test_mock_writer_has_no_empty_lists_for_non_it_postings():
    posting = "# Intenzív osztályos ápoló\n\nCég: Szent Kórház\n\n## Elvárások\n\n- Ápolói végzettség\n- Műszakos munkarend vállalása\n"
    events = _run(MockLLM(), cv_text=_cv("cv_apolo.md"), projects="", posting_text=posting)
    result = next(e for e in events if e["type"] == "result")
    assert "Releváns ismereteim: ." not in result["cv_markdown"]
    assert "**Kulcsszavak:** \n" not in result["cv_markdown"]
    assert "felmutatni:\n\n\n" not in result["cover_letter_markdown"]


def test_every_demo_cv_and_posting_runs_clean_in_mock_and_fallback():
    postings = [p.stem for p in (config.DATA_DIR / "postings").glob("*.md")]
    assert len(postings) == 6  # a demó-postafiók minden hirdetésének van szövege
    for cv_file in sorted(config.DATA_DIR.glob("cv_*.md")):
        for posting_id in postings:
            for llm in (MockLLM(), FallbackLLM(_Down(), MockLLM())):
                events = _run(llm, cv_text=cv_file.read_text(encoding="utf-8"), projects="",
                              posting_text=saved_posting(posting_id))
                assert events[-1]["type"] == "run_done", (cv_file.name, posting_id, events[-1])


# --- önéletrajz beolvasása --------------------------------------------------------------------------

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _docx(body: str) -> bytes:
    xml = (f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{_W_NS}" '
           'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
           f"<w:body>{body}</w:body></w:document>")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return buffer.getvalue()


def _p(text: str, style: str = "") -> str:
    props = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    runs = "<w:r><w:br/></w:r>".join(f"<w:r><w:t>{piece}</w:t></w:r>" for piece in text.split("|"))
    return f"<w:p>{props}{runs}</w:p>"


def test_docx_content_controls_line_breaks_text_boxes_and_layout_tables():
    box = (f"<w:p><w:r><mc:AlternateContent><mc:Choice><w:drawing><w:txbxContent>{_p('Kovács Péter', 'Title')}"
           f"{_p('kovacs@example.com')}</w:txbxContent></w:drawing></mc:Choice><mc:Fallback><w:pict><w:txbxContent>"
           f"{_p('Kovács Péter')}</w:txbxContent></w:pict></mc:Fallback></mc:AlternateContent></w:r></w:p>")
    sdt = f"<w:sdt><w:sdtContent>{_p('Szakmai tapasztalat', 'Heading1')}{_p('Senior fejlesztő|Példa Kft., 2020–2024')}</w:sdtContent></w:sdt>"
    layout = (f"<w:tbl><w:tr><w:tc>{_p('Készségek', 'Heading1')}{_p('Python')}{_p('Docker')}</w:tc>"
              f"<w:tc>{_p('Projektek', 'Heading1')}{_p('Webshop backend')}</w:tc></w:tr></w:tbl>")
    markdown = extract_text("cv.docx", _docx(box + sdt + layout))
    assert markdown.startswith("# Kovács Péter\n")
    assert markdown.count("Kovács Péter") == 1  # a Fallback-másolat nem duplázza
    assert "## Szakmai tapasztalat" in markdown  # a tartalomvezérlő nem tűnik el
    assert "Senior fejlesztő\n\nPélda Kft." in markdown  # a sortörés nem ragasztja össze a szavakat
    assert "## Készségek" in markdown and "## Projektek" in markdown  # a kéthasábos táblázat szerkezete megmarad


def test_pdf_generic_title_and_sidebar_do_not_become_the_name():
    markdown = lines_to_markdown([Line("ÖNÉLETRAJZ", 14, True), Line("Kovács Péter", 20), Line("Tapasztalat", 13, True),
                                  Line("Backend fejlesztő a Példa Kft.-nél, 2020 óta.", 11)])
    assert markdown.startswith("# Kovács Péter\n")
    markdown = lines_to_markdown([Line("KAPCSOLAT", 12, True), Line("kovacs@example.com", 10), Line("Kovács Péter", 22),
                                  Line("Backend fejlesztő", 14), Line("Szakmai tapasztalat", 13, True),
                                  Line("Fizetési rendszerek fejlesztése Pythonban.", 10)])
    assert markdown.startswith("# Kovács Péter")


def test_letter_pdf_does_not_split_sentences_at_commas():
    from tests.test_cv_parser import make_pdf

    pdf = make_pdf([("Tisztelt Csapat,", 11), ("Nagy erdeklodessel olvastam a hirdetesuket,", 11),
                    ("mert az egyetemi projektjeim soran ezt tanultam.", 11), ("Üdvözlettel,", 11), ("Szabo Lili", 11)])
    assert letter_text("level.pdf", pdf) == (
        "Tisztelt Csapat,\n\nNagy erdeklodessel olvastam a hirdetesuket, mert az egyetemi projektjeim soran ezt tanultam."
        "\n\nÜdvözlettel,\n\nSzabo Lili"
    )


def test_utf16_text_cv_is_decoded():
    assert extract_text("CV.TXT", "# Kovács Péter\nPython".encode("utf-16")) == "# Kovács Péter\nPython"


def test_broken_pdf_is_a_readable_error():
    from hired.cv_parser import CvParseError

    with pytest.raises(CvParseError):
        extract_text("cv.pdf", b"%PDF-1.4\n" + b"\x00" * 200)


# --- böngésző ---------------------------------------------------------------------------------------------


def test_malformed_links_and_html_do_not_crash_the_snapshot():
    html = ('<html><head><title>Állások | Cég</title></head><body><svg><title>Facebook</title></svg>'
            '<a href="//[[ cdnHost ]]/logo.svg">logo</a><a href="https://[object Object]/x">x</a>'
            '<a href="/allas/1">Junior fejlesztő</a><![nettó 600e]></body></html>')
    page = browser.snapshot_from_html("https://ceg.test/karrier", html)
    assert page.title == "Állások | Cég"
    assert [link.href for link in page.links] == ["https://ceg.test/allas/1"]


@pytest.mark.parametrize("url", ["https://www..profession.hu/allasok", "https://ceg.test:80a/", "https://ceg.test]/"])
def test_typo_url_is_a_readable_error(url):
    with pytest.raises(browser.BrowserError):
        browser.check_url(url)


def test_keyword_with_slash_or_comma_stays_one_search_term():
    url = browser.profession_search_url("UX/UI designer, junior")
    assert url.startswith("https://www.profession.hu/allasok/1,0,0,") and url.count("/") == 4
    assert "UX%20UI%20designer%2C%20junior" in url


def test_write_env_strips_newlines(tmp_path):
    """A review találta: egy sortörés az értékben (pl. a postafiók-mezőkből) új sort csempészhetne a .env-be."""
    from hired.keycheck import write_env

    env = tmp_path / ".env"
    write_env({"HIRED_MAIL_HOST": "imap.pelda.hu\nHIRED_LLM=mock\r"}, env)
    settings = [line for line in env.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    assert settings == ["HIRED_MAIL_HOST=imap.pelda.huHIRED_LLM=mock"]
