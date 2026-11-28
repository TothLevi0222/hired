"""Saját API-kulcs a felületről: bárki megadhatja, a HIRED kipróbálja és újraindítás nélkül átvált rá."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from hired import config, keycheck, providers, server
from hired.llm import FallbackLLM, OpenAICompatLLM
from hired.mock_llm import MockLLM

SECRET = "sk-proj-titkos-kulcs-1234567890"


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "llm", MockLLM())  # a teszt végén visszaáll
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "FALLBACK", "mock")
    return TestClient(server.app)


def _fake_probe(ok=True):
    async def probe(key, base_url="", model="", transport=None):
        if not ok:
            return {"ok": False, "log": ["→ OpenAI", "a kulcsot nem fogadja el (401)."]}
        return {"ok": True, "provider": providers.OPENAI, "model": "gpt-4.1", "key": key, "log": ["MŰKÖDIK"]}

    return probe


def test_key_from_ui_switches_engine_without_restart(client, monkeypatch, tmp_path):
    monkeypatch.setattr(keycheck, "probe", _fake_probe())
    response = client.post("/api/settings/llm", json={"api_key": SECRET, "remember": False})
    body = response.json()
    assert response.status_code == 200 and body["ok"] and body["model"] == "gpt-4.1"
    assert SECRET not in response.text  # a kulcs nem jön vissza a felületre
    assert isinstance(server.llm, FallbackLLM) and server.llm.mode == "api"
    config_now = client.get("/api/config").json()
    assert config_now["mode"] == "api" and config_now["provider"] == "OpenAI" and SECRET not in json.dumps(config_now)
    assert not (tmp_path / ".env").exists()  # megjegyzés nélkül nem ír semmit


def test_remember_writes_env_on_this_machine(client, monkeypatch, tmp_path):
    monkeypatch.setattr(keycheck, "probe", _fake_probe())
    (tmp_path / ".env").write_text("HIRED_LLM=omniroute\nHIRED_TOP_N=5\n", encoding="utf-8")
    assert client.post("/api/settings/llm", json={"api_key": SECRET, "remember": True}).json()["saved"]
    env = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "HIRED_LLM=api" in env and f"HIRED_API_KEY={SECRET}" in env and "HIRED_TOP_N=5" in env


def test_bad_key_keeps_current_engine_and_shows_why(client, monkeypatch):
    monkeypatch.setattr(keycheck, "probe", _fake_probe(ok=False))
    body = client.post("/api/settings/llm", json={"api_key": "rossz"}).json()
    assert not body["ok"] and "401" in " ".join(body["log"])
    assert isinstance(server.llm, MockLLM)


def test_switch_back_to_mock(client, monkeypatch):
    monkeypatch.setattr(server, "llm", FallbackLLM(OpenAICompatLLM(api_key="x", model="m"), MockLLM()))
    assert client.post("/api/settings/mock", json={}).json()["ok"]
    assert client.get("/api/config").json()["mode"] == "mock"


def test_other_websites_cannot_change_the_key(client, monkeypatch):
    monkeypatch.setattr(keycheck, "probe", _fake_probe())
    foreign = client.post("/api/settings/llm", json={"api_key": SECRET}, headers={"Origin": "https://gonosz.example"})
    assert foreign.status_code == 403
    form = client.post("/api/settings/mock", content="{}", headers={"Content-Type": "text/plain"})
    assert form.status_code == 415
    assert isinstance(server.llm, MockLLM)
    own = client.post("/api/settings/mock", json={}, headers={"Origin": "http://hired.localhost:8000"})
    assert own.status_code == 200


def test_probe_collects_log_instead_of_printing(capsys):
    def handler(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "gpt-4.1"}]})
        body = json.loads(request.content)
        if "response_format" in body:
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(
                {"ok": True, "nyelv": "magyar", "osszeg": 42})}, "finish_reason": "stop"}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]})

    result = asyncio.run(keycheck.probe(f"  {SECRET} ", transport=httpx.MockTransport(handler)))
    assert result["ok"] and result["model"] == "gpt-4.1" and result["key"] == SECRET
    assert capsys.readouterr().out == ""
    assert any("sémás válasz rendben" in line for line in result["log"])
    assert not any(SECRET in line for line in result["log"])
