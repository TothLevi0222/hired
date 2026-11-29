"""Település → megye, a „nincs találat” oldal és a helyi hirdetések előre sorolása."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from hired import config, server
from hired.agents import browser_scout
from hired.browser import _empty_results_page
from hired.llm import FallbackLLM, LLMError
from hired.mock_llm import MockLLM
from hired.models import JobLead, SearchFilters
from hired.places import known_region


@pytest.fixture(autouse=True)
def no_delay(monkeypatch):
    monkeypatch.setattr(config, "MOCK_DELAY", 0)


def test_known_region_table():
    assert known_region("Nagykanizsa") == "zala"
    assert known_region("  győr ") == "gyor-moson-sopron"
    assert known_region("Budapest XI. kerület") == "budapest"
    assert known_region("Kukutyin") == ""


def test_guess_region_uses_model_for_unknown_towns():
    class Llm:
        mode, model = "test", "test"

        async def structured(self, *, agent, system, inputs, schema, effort="medium"):
            # Elírásnál a modell a helyes nevet adja vissza.
            city = "Szeged" if "szeged" in inputs["city"].lower() else "Zalakaros"
            return schema(region="csongrad-csanad" if city == "Szeged" else "zala", city=city)

    assert asyncio.run(browser_scout.guess_region(Llm(), "Zalakaros")) == "zala"
    assert asyncio.run(browser_scout.guess_region(Llm(), "zalakaros")) == "zala"  # kisbetű nem hiba
    assert asyncio.run(browser_scout.guess_region(Llm(), "Zalakarosz")) == ""  # elírás: ismeretlen
    # A bővebb, de helyes bemenet nem elírás (a második Claude-os review közepes észrevétele).
    assert asyncio.run(browser_scout.guess_region(Llm(), "Szeged, Csongrád megye")) == "csongrad-csanad"
    # Elírás csak az, ami hasonlít a helyes névre (harmadik review): városrész, megye elöl nem az.
    assert browser_scout.is_misspelling("Bdapestt", "Budapest") and browser_scout.is_misspelling("Debrcen", "Debrecen")
    assert not browser_scout.is_misspelling("Kőbánya", "Budapest")
    assert not browser_scout.is_misspelling("Újpest", "Budapest")
    assert not browser_scout.is_misspelling("Csongrád megye, Mindszent", "Mindszent")
    # Mock-tartalék nincs: modell nélkül kivétel, hogy a hívó a felhasználó választását hagyja meg.
    with pytest.raises(LLMError):
        asyncio.run(browser_scout.guess_region(MockLLM(), "Kukutyin"))


def test_profession_empty_result_page_is_not_an_error():
    assert _empty_results_page("https://www.profession.hu/allasok/zala/1,0,43,python", 404)
    assert not _empty_results_page("https://www.profession.hu/allas/valami-123", 404)
    assert not _empty_results_page("https://pelda.hu/allasok/1", 404)
    assert not _empty_results_page("https://www.profession.hu/allasok/1,0,0,python", 500)


def test_local_jobs_rank_first():
    filters = SearchFilters(city="Nagykanizsa", region="zala")

    def lead(location, note=""):
        return JobLead(title="x", company="c", location=location, url="https://x", location_note=note)

    assert browser_scout.local_rank(lead("Nagykanizsa"), filters) == 0
    assert browser_scout.local_rank(lead(""), filters) == 1
    assert browser_scout.local_rank(lead("Budapest", "Más helyszín"), filters) == 2


def test_city_only_search_uses_the_towns_county(monkeypatch):
    monkeypatch.setattr(server, "llm", MockLLM())
    monkeypatch.setattr(server, "check_url", lambda url: url)
    with TestClient(server.app) as client:
        response = client.post(
            "/api/discover/web",
            json={"cv_text": "CV", "keyword": "könyvelő", "filters": {"city": "Nagykanizsa"}},
        )
    body = response.json()
    assert body["region"] == "zala" and body["city_unknown"] is False
    assert body["start_url"].startswith("https://www.profession.hu/allasok/zala/1,0,43,")

    # A település dönt: egy közben kiválasztott másik megyét felülír.
    with TestClient(server.app) as client:
        body = client.post(
            "/api/discover/web",
            json={"cv_text": "CV", "keyword": "könyvelő", "filters": {"city": "Budapest", "region": "csongrad-csanad"}},
        ).json()
    assert body["region"] == "budapest" and body["start_url"].startswith("https://www.profession.hu/allasok/budapest/")

    # Ismeretlen (elírt) település: megye „Mindegy”, országos keresés, településre sem szűrünk.
    class Misspelled:
        mode, model = "test", "test"

        async def structured(self, *, agent, system, inputs, schema, effort="medium"):
            return schema(region="budapest", city="Budapest")  # a modell kitalálná, mire gondolt

    monkeypatch.setattr(server, "llm", Misspelled())
    with TestClient(server.app) as client:
        body = client.post(
            "/api/discover/web",
            json={"cv_text": "CV", "keyword": "könyvelő", "filters": {"city": "Bdapestt", "region": "zala"}},
        ).json()
    assert body["region"] == "" and body["city_unknown"] is True
    assert body["start_url"].startswith("https://www.profession.hu/allasok/1,0,0,")

    # Ha az élő modell nem érhető el (a demóbiztosíték alapból be van kapcsolva), egy táblázaton
    # kívüli valódi település nem lehet „elírás”: marad a felhasználó megyéje és települése.
    class Down:
        mode, model = "test", "test"

        async def structured(self, **kwargs):
            raise LLMError("a szolgáltató nem érhető el")

    monkeypatch.setattr(server, "llm", FallbackLLM(Down(), MockLLM()))
    with TestClient(server.app) as client:
        body = client.post(
            "/api/discover/web",
            json={"cv_text": "CV", "keyword": "könyvelő", "filters": {"city": "Zalakaros", "region": "zala"}},
        ).json()
    assert body["region"] == "zala" and body["city_unknown"] is False
