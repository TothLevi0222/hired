"""Univerzális API-kulcs – hálózat nélkül, kamu szolgáltatókkal.

A tanári kulcsot csak az előadás előtt kapjuk meg, ezért itt minden olyan eltérést
szimulálunk, amibe élesben belefuthatunk: más-más kulcsformátum és cím, gpt-5-szerű
`max_completion_tokens`, rate limit, sémát nem ismerő modell, rossz kulcs, nem létező modell.
"""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from hired import config, keycheck, orchestrator, providers
from hired.llm import FallbackLLM, LLMError, OpenAICompatLLM, make_llm
from hired.mock_llm import MockLLM
from hired.models import JobAnalysis
from hired.sources import saved_posting

ANALYSIS = {
    "title": "Junior Python fejlesztő",
    "company": "ACME",
    "level": "junior",
    "language": "hu",
    "requirements": [{"id": "", "text": "Python", "kind": "kotelezo"}],
    "keywords": ["Python"],
}
PING = {"ok": True, "nyelv": "magyar", "osszeg": 42}


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(config, "MOCK_DELAY", 0)
    real_sleep = asyncio.sleep

    async def no_wait(_seconds, *args, **kwargs):
        await real_sleep(0)

    monkeypatch.setattr("hired.llm.asyncio.sleep", no_wait)


def _reply(content) -> httpx.Response:
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    return httpx.Response(200, json={"choices": [{"message": {"content": text}, "finish_reason": "stop"}]})


def _llm(handler, **kwargs) -> OpenAICompatLLM:
    kwargs.setdefault("api_key", "sk-proj-teszt")
    kwargs.setdefault("model", "gpt-teszt")
    return OpenAICompatLLM(transport=httpx.MockTransport(handler), **kwargs)


def _ask(llm, schema=JobAnalysis):
    return asyncio.run(llm.structured(agent="analyzer", system="s", inputs={"a": "b"}, schema=schema))


# --- szolgáltató felismerése ----------------------------------------------------


@pytest.mark.parametrize(
    ("key", "provider"),
    [
        ("sk-ant-api03-abc", "anthropic"),
        ("sk-or-v1-abc", "openrouter"),
        ("AIzaSyAbc", "gemini"),
        ("gsk_abc", "groq"),
        ("xai-abc", "xai"),
        ("sk-proj-abc", "openai"),
        ("sk-abc123", "openai"),
        ("valami-ismeretlen", "openai"),
    ],
)
def test_provider_is_guessed_from_key_prefix(key, provider):
    assert providers.resolve(key).id == provider


def test_plain_sk_key_also_tries_lookalike_providers():
    ids = [p.id for p in providers.candidates("sk-abc123")]
    assert ids[0] == "openai" and "deepseek" in ids and "mistral" in ids
    # Egyértelmű előtagnál nem küldjük a kulcsot máshova.
    assert [p.id for p in providers.candidates("sk-ant-api03-x")] == ["anthropic"]


def test_explicit_base_url_wins_and_is_named_by_host():
    found = providers.candidates("sk-ant-xyz", "https://llm.egyetem.hu/v1/")
    assert len(found) == 1 and found[0].base_url == "https://llm.egyetem.hu/v1" and found[0].name == "llm.egyetem.hu"
    assert providers.custom("https://api.openai.com/v1").name == "OpenAI"


@pytest.mark.parametrize(
    "raw", ["  sk-abc  ", '"sk-abc"', "Bearer sk-abc", "OPENAI_API_KEY=sk-abc", "OPENAI_API_KEY='sk-abc'\n"]
)
def test_pasted_key_is_cleaned(raw):
    assert providers.clean_key(raw) == "sk-abc"


def test_key_is_masked_for_the_projector():
    shown = providers.mask("sk-proj-abcdefghijklmnopqrstuvwxyz1234")
    assert shown == "sk-pro…1234" and "abcdef" not in shown


def test_chat_models_are_ranked_before_others():
    openai_list = ["text-embedding-3-large", "whisper-1", "gpt-4o-mini-tts", "gpt-4o", "gpt-4.1", "gpt-5", "gpt-5-mini",
                   "dall-e-3", "gpt-4o-realtime-preview", "omni-moderation-latest"]
    ranked = providers.rank_models(openai_list)
    assert ranked[0] == "gpt-5" and "whisper-1" not in ranked and "text-embedding-3-large" not in ranked
    assert providers.rank_models(["claude-haiku-4-5", "claude-sonnet-4-5", "claude-sonnet-5-5"])[0] == "claude-sonnet-5-5"
    gemini = providers.rank_models(["models/embedding-001", "models/gemini-2.5-flash", "models/gemini-2.5-pro",
                                    "models/gemini-3-pro-preview"])
    assert gemini[0] == "gemini-2.5-pro" and "models/embedding-001" not in gemini
    assert providers.rank_models(["sajat-modell"]) == ["sajat-modell"]  # ismeretlen gateway: ami van


# --- a kliens alkalmazkodása -------------------------------------------------------


def test_default_base_url_and_auth_header_come_from_key():
    seen = []

    def handler(request):
        seen.append(request)
        return _reply(ANALYSIS)

    _ask(_llm(handler, api_key="AIzaTeszt", model="gemini-2.5-flash"))
    assert str(seen[0].url) == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    assert seen[0].headers["Authorization"] == "Bearer AIzaTeszt"


def test_anthropic_key_also_sends_x_api_key():
    seen = []
    _ask(_llm(lambda r: seen.append(r) or _reply(ANALYSIS), api_key="sk-ant-teszt", model="claude-sonnet-5-5"))
    assert seen[0].url.host == "api.anthropic.com"
    assert seen[0].headers["x-api-key"] == "sk-ant-teszt" and "anthropic-version" in seen[0].headers


def test_switches_to_max_completion_tokens_for_newer_models():
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        if "max_tokens" in body:
            return httpx.Response(400, json={"error": {"message": "Unsupported parameter: 'max_tokens' is not "
                                                       "supported with this model. Use 'max_completion_tokens' instead."}})
        return _reply(ANALYSIS)

    llm = _llm(handler)
    assert _ask(llm).company == "ACME"
    assert "max_completion_tokens" in bodies[-1] and "response_format" in bodies[-1]  # a séma megmaradt
    _ask(llm)  # a második hívás már elsőre jó
    assert "max_tokens" not in bodies[-1] and len(bodies) == 3


def test_lowers_max_tokens_when_model_limit_is_smaller():
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        if body["max_tokens"] > 4096:
            return httpx.Response(400, json={"error": "max_tokens must be less than or equal to 4096"})
        return _reply(ANALYSIS)

    _ask(_llm(handler))
    assert bodies[-1]["max_tokens"] == 4096


def test_truncated_answer_is_retried_with_bigger_limit():
    # Valós eset (élő próbafutás): az író ügynök válasza kifutott a 8000 tokenből.
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        if body["max_tokens"] <= 8000:
            return httpx.Response(200, json={"choices": [{"message": {"content": '{"title": "Jun'},
                                                          "finish_reason": "length"}]})
        return _reply(ANALYSIS)

    assert _ask(_llm(handler)).company == "ACME"
    assert [b["max_tokens"] for b in bodies] == [8000, 16000]


def test_rate_limit_is_waited_out():
    replies = iter([httpx.Response(429, headers={"retry-after": "1"}, json={}),
                    httpx.Response(429, json={}), _reply(ANALYSIS)])
    assert _ask(_llm(lambda r: next(replies))).level == "junior"


def test_model_without_json_schema_still_works():
    def handler(request):
        if "response_format" in json.loads(request.content):
            return httpx.Response(400, json={"error": "response_format json_schema is not supported"})
        return _reply("Persze! ```json\n" + json.dumps(ANALYSIS) + "\n```")

    assert _ask(_llm(handler)).title == "Junior Python fejlesztő"


def test_readable_errors():
    with pytest.raises(LLMError, match="elutasította a kulcsot.*HIRED_API_KEY"):
        _ask(_llm(lambda r: httpx.Response(401, json={"error": "invalid api key"})))
    with pytest.raises(LLMError, match="„nincs-ilyen” modell nem érhető el"):
        _ask(_llm(lambda r: httpx.Response(404, json={"error": "The model `nincs-ilyen` does not exist"}),
                  model="nincs-ilyen"))

    def offline(request):
        raise httpx.ConnectError("nincs net")

    with pytest.raises(LLMError, match="Nem sikerült elérni: OpenAI"):
        _ask(_llm(offline))


def test_mode_selection(monkeypatch):
    monkeypatch.setenv("HIRED_LLM", "auto")
    monkeypatch.setattr(config, "API_KEY", "sk-ant-x")
    assert config.llm_mode() == "api"
    monkeypatch.setattr(config, "API_KEY", "")
    monkeypatch.setattr(config, "OMNIROUTE_BASE_URL", "")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    assert config.llm_mode() == "mock"


def test_make_llm_api_mode_with_fallback(monkeypatch):
    monkeypatch.setenv("HIRED_LLM", "api")
    monkeypatch.setattr(config, "API_KEY", "gsk_teszt")
    monkeypatch.setattr(config, "API_BASE_URL", "")
    monkeypatch.setattr(config, "API_MODEL", "")
    monkeypatch.setattr(config, "FALLBACK", "mock")
    llm = make_llm()
    assert isinstance(llm, FallbackLLM)
    assert llm.mode == "api" and llm.label == "Groq" and llm.model == "llama-3.3-70b-versatile"
    assert not hasattr(llm, "warm_up")  # csak az OmniRoute-nak kell bemelegítés


# --- demóbiztosíték: ha minden elromlik, a bemutató akkor is végigmegy ----------------


def test_fallback_keeps_full_run_alive_when_provider_is_down():
    llm = FallbackLLM(_llm(lambda r: httpx.Response(503, json={"error": "overloaded"})), MockLLM())

    async def go():
        run = orchestrator.Run()
        cv = (config.DATA_DIR / "cv_palyakezdo.md").read_text(encoding="utf-8")
        orchestrator.start(run, orchestrator.apply(run, llm, cv_text=cv, projects="",
                                                   posting_text=saved_posting("4000000001")))
        return [event async for event in run.stream()]

    events = asyncio.run(go())
    assert events[-1]["type"] == "run_done", events[-1]
    assert llm.fallbacks >= 4 and "503" in llm.last_error


# --- a kulcsellenőrző végig ---------------------------------------------------------------


def _provider_server(accepts: str, models: list[str], working: set[str]):
    """Kamu szolgáltatók: csak az `accepts` hoston fogadják el a kulcsot."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method} {request.url.host}{request.url.path}")
        if request.url.host != accepts:
            return httpx.Response(401, json={"error": "invalid key"})
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"object": "list", "data": [{"id": m} for m in models]})
        body = json.loads(request.content)
        if body["model"] not in working:
            return httpx.Response(404, json={"error": f"model {body['model']} not found"})
        if "response_format" in body:
            return _reply(PING)
        return _reply("ok")

    return handler, calls


def test_keycheck_finds_provider_model_and_writes_env(tmp_path, capsys):
    env = tmp_path / ".env"
    env.write_text("# megjegyzés\nHIRED_LLM=auto\nOMNIROUTE_BASE_URL=http://localhost:20128/v1\nHIRED_TOP_N=5\n",
                   encoding="utf-8")
    # Sima „sk-” kulcs, ami valójában DeepSeeké; az első két modell nem megy.
    handler, calls = _provider_server("api.deepseek.com", ["deepseek-reasoner", "deepseek-chat", "deepseek-coder"],
                                      {"deepseek-coder"})
    code = asyncio.run(keycheck.main(["--kulcs", "sk-titkoskulcs1234567890", "--igen"],
                                     transport=httpx.MockTransport(handler), env_path=env))
    out = capsys.readouterr().out
    assert code == 0, out
    assert "MŰKÖDIK: DeepSeek · deepseek-coder" in out
    assert "sk-titkoskulcs1234567890" not in out  # a kulcs nem jelenik meg

    written = env.read_text(encoding="utf-8")
    assert "HIRED_LLM=api\n" in written and "HIRED_LLM=auto" not in written
    assert "HIRED_API_KEY=sk-titkoskulcs1234567890" in written
    assert "HIRED_API_BASE_URL=https://api.deepseek.com/v1" in written
    assert "HIRED_API_MODEL=deepseek-coder" in written
    assert "# megjegyzés" in written and "HIRED_TOP_N=5" in written  # a többi sor marad
    assert (tmp_path / ".env.bak").read_text(encoding="utf-8").startswith("# megjegyzés")
    assert calls[0] == "GET api.openai.com/v1/models"  # először a legvalószínűbbet próbálta


def test_keycheck_full_run_and_explicit_model(tmp_path, capsys, monkeypatch):
    def handler(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(404, text="not found")  # gateway modellista nélkül
        body = json.loads(request.content)
        assert body["model"] == "sajat-modell"
        return _reply(PING) if "response_format" in body else _reply("ok")

    # A teljes futást itt a mock adja (a kamu szerver csak a Ping-sémát ismeri), így a futás
    # menetét és a kiírást teszteljük, nem a modellt.
    monkeypatch.setattr(keycheck, "OpenAICompatLLM", _wrap_full_run(keycheck.OpenAICompatLLM))
    code = asyncio.run(keycheck.main(
        ["--kulcs", "sk-x", "--cim", "https://gw.egyetem.test/v1", "--modell", "sajat-modell", "--teljes", "--nem-ir"],
        transport=httpx.MockTransport(handler), env_path=tmp_path / ".env"))
    out = capsys.readouterr().out
    assert code == 0, out
    assert "MŰKÖDIK: gw.egyetem.test · sajat-modell" in out and "A teljes folyamat végigfutott." in out
    assert not (tmp_path / ".env").exists()


def _wrap_full_run(cls):
    calls = {"n": 0}

    def factory(**kwargs):
        calls["n"] += 1
        llm = cls(**kwargs)
        # A próbák (1. és 2. példány) az igazi kliensek, a teljes futás mockra esik vissza.
        return llm if calls["n"] <= 2 else FallbackLLM(llm, MockLLM())

    return factory


def test_keycheck_reports_when_nothing_accepts_the_key(tmp_path, capsys):
    handler, _ = _provider_server("sehol.test", [], set())
    code = asyncio.run(keycheck.main(["--kulcs", "sk-rossz", "--igen"], transport=httpx.MockTransport(handler),
                                     env_path=tmp_path / ".env"))
    out = capsys.readouterr().out
    assert code == 1 and "--cim" in out
    assert not (tmp_path / ".env").exists()


def test_fast_model_serves_low_effort_agents_only(monkeypatch):
    monkeypatch.setattr(config, "API_MODEL_FAST", "gyors-teszt")
    used = []

    def handler(request):
        used.append(json.loads(request.content)["model"])
        return _reply(ANALYSIS)

    llm = _llm(handler)
    for effort in ("low", "medium"):
        asyncio.run(llm.structured(agent="x", system="s", inputs={"a": "b"}, schema=JobAnalysis, effort=effort))
    assert used == ["gyors-teszt", "gpt-teszt"]


@pytest.mark.parametrize("fast", ["claude-haiku-5-5", ""])
def test_claude_mode_fast_model_serves_low_effort_agents_only(monkeypatch, fast):
    """Claude-módban a HIRED_MODEL_FAST ugyanígy a mellékes lépéseket gyorsítja; üresen nincs változás.
    A nem létező modellnél a hibaüzenet a megfelelő változót nevezi meg."""
    import anthropic
    from types import SimpleNamespace

    from hired.llm import ClaudeLLM

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-teszt")
    monkeypatch.setattr(config, "MODEL", "claude-opus-5-5")
    monkeypatch.setattr(config, "MODEL_FAST", fast)
    used, missing = [], set()

    async def parse(**kwargs):
        used.append(kwargs["model"])
        if kwargs["model"] in missing:
            request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
            raise anthropic.NotFoundError("not found", response=httpx.Response(404, request=request), body=None)
        return SimpleNamespace(stop_reason="end_turn", parsed_output="ok")

    llm = ClaudeLLM()
    llm._client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=parse)))

    def call(effort):
        return asyncio.run(llm.structured(agent="x", system="s", inputs={"a": "b"}, schema=JobAnalysis, effort=effort))

    for effort in ("low", "medium"):
        assert call(effort) == "ok"
    assert used == [fast or "claude-opus-5-5", "claude-opus-5-5"]

    missing.update({"claude-opus-5-5", "claude-haiku-5-5"})
    with pytest.raises(LLMError, match="HIRED_MODEL_FAST" if fast else r"HIRED_MODEL-t"):
        call("low")
    with pytest.raises(LLMError, match=r"Állítsd be a HIRED_MODEL-t"):
        call("medium")
