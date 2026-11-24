"""A webszerver végpontjai mock módban."""

from __future__ import annotations

import base64
import json

import pytest
from fastapi.testclient import TestClient

from hired import config, server
from hired.mock_llm import MockLLM


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(config, "MOCK_DELAY", 0)
    monkeypatch.setattr(server, "llm", MockLLM())
    with TestClient(server.app) as test_client:
        yield test_client


def _events(client: TestClient, run_id: str) -> list[dict]:
    with client.stream("GET", f"/api/runs/{run_id}/events") as response:
        assert response.status_code == 200
        return [json.loads(line[len("data: "):]) for line in response.iter_lines() if line.startswith("data: ")]


def test_index_and_config(client):
    assert client.get("/").status_code == 200
    body = client.get("/api/config").json()
    assert body["mode"] == "mock"
    assert body["target_score"] == 8


def test_demo_cvs_and_saved_posting(client):
    cvs = client.get("/api/demo/cvs").json()
    assert [cv["id"] for cv in cvs][:2] == ["palyakezdo", "senior"]
    assert len(cvs) == 10 and {"Egészségügy", "Mérnöki", "Oktatás", "Kereskedelem"} <= {cv["group"] for cv in cvs}
    assert all(cv["text"].startswith("# ") and cv["keyword"] for cv in cvs)
    assert client.get("/api/postings/4000000001").status_code == 200
    assert client.get("/api/postings/9999").status_code == 404


def test_parse_markdown_cv_and_reject_unknown_type(client):
    payload = {"filename": "cv.md", "content_base64": base64.b64encode("# Teszt Elek".encode()).decode()}
    assert client.post("/api/cv/parse", json=payload).json() == {"text": "# Teszt Elek", "converted": False, "method": "rules"}
    payload["filename"] = "cv.docx"
    assert client.post("/api/cv/parse", json=payload).status_code == 422


def test_full_flow_over_http(client):
    cv = client.get("/api/demo/cvs").json()[0]["text"]

    run_id = client.post("/api/discover", json={"cv_text": cv}).json()["run_id"]
    events = _events(client, run_id)
    jobs = next(event for event in events if event["type"] == "recommendations")["jobs"]
    assert len(jobs) == 5

    posting = client.get("/api/postings/4000000001").json()["text"]
    run_id = client.post(
        "/api/apply", json={"cv_text": cv, "posting_text": posting, "plant_fabrication": True}
    ).json()["run_id"]
    events = _events(client, run_id)
    assert events[-1]["type"] == "run_done"
    scores = next(event for event in events if event["type"] == "result")["scores"]
    assert scores[-1] > scores[0]


def test_empty_input_is_rejected(client):
    assert client.post("/api/apply", json={"cv_text": " ", "posting_text": "x"}).status_code == 422
    assert client.get("/api/runs/nincs/events").status_code == 404
