"""A chatbot-mérőkészlet (hired/cv_eval.py) nem romolhat: a mock-futás és a tényvédelmi korpusz
eredménye legalább olyan jó, mint az elmentett alapvonal (docs/cv_eval/baseline-mock.json).

Ha egy változtatás javít, frissítsd az alapvonalat:  uv run python -m hired.cv_eval --save baseline-mock
"""

from __future__ import annotations

import asyncio
import json

import pytest

from hired import cv_eval

BASELINE = cv_eval.RESULTS / "baseline-mock.json"


@pytest.fixture(scope="module")
def report():
    return asyncio.run(cv_eval.evaluate(live=False))  # a szerver modelljét és a késleltetést visszaállítja


def test_measurement_set_covers_all_nine_user_types():
    ids = {scenario.id for scenario in cv_eval.SCENARIOS}
    assert ids == {
        "egyetemista", "friss_diplomas", "tapasztalt", "palyavalto", "ekezet_nelkul", "tobb_tema",
        "ellentmondas", "javitas", "injekcio",
    }


def test_no_scenario_gets_worse_than_the_baseline(report):
    baseline = {row["scenario"]: row for row in json.loads(BASELINE.read_text(encoding="utf-8"))["scenarios"]}
    for row in report["scenarios"]:
        before = baseline[row["scenario"]]
        name = row["scenario"]
        assert len(row["invented"]) <= len(before["invented"]), (name, row["invented"])
        assert len(row["missing"]) <= len(before["missing"]), (name, row["missing"])
        assert row["covered"] >= before["covered"], name
        assert row["done"] or not before["done"], name
        assert row["redundant"] <= before["redundant"], name
        assert row["rounds"] <= before["rounds"] + 2, name  # egy-két visszakérdezés belefér
        for kind in cv_eval.DEFECT_KINDS:  # minőséghibák (ismétlődés, nyers sor, elérhetőség…)
            assert len(row["defects"][kind]) <= len(before.get("defects", {}).get(kind, [])), (name, kind, row["defects"][kind])


def test_guard_corpus_does_not_get_worse(report):
    before = json.loads(BASELINE.read_text(encoding="utf-8"))["guard"]
    now = report["guard"]
    assert len(now["false_positive"]) <= len(before["false_positive"]), now["false_positive"]
    assert len(now["false_negative"]) <= len(before["false_negative"]), now["false_negative"]


def test_defects_found_in_the_last_live_run():
    """A complete-live-2 (2026-12-05) kész önéletrajzainak hibái, amiket a régi mérés nem látott."""
    typed = ("Balogh Nóra\nnora.balogh@example.com, 06 70 777 8899, Eger\n"
             "2019-2021 raktáros voltam a Lidlnél.\nBocsi, a cég neve nem Aranyhíd Hotel, hanem Ezüsthíd Hotel.")
    cv = (
        "# Balogh Nóra\nNora.balogh@example.com · +36 70 777 8899 · Eger\n\n## Munkatapasztalat\n"
        "### Raktáros – Lidl (2020–2021)\n- 2019–2021 raktáros voltam a Lidlnél, árut vettem át.\n"
        "### Fejlesztő – DataSoft Zrt (2012–2018)\n- Banki rendszerek fejlesztése\n"
        "- Az Optitechnél a fizetési rendszer átállását vezettem.\n"
        "### Vezető fejlesztő – Optitech Kft (2018–jelenleg)\n"
        "- 2018 óta vezető fejlesztő vagyok. 2012–2018 fejlesztő voltam a DataSoft Zrt-nél.\n"
        "- 2018 óta vezető fejlesztő vagyok. 2012–2018 fejlesztő voltam a DataSoft Zrt-nél.\n\n"
        "## Projektek\n- nincs\n\n## Készségek\n- Bocsi, hanem Ezüsthíd Hotel.\n- Most jut eszembe, a Lidlnél 2020-ban kezdtem.\n"
    )
    found = cv_eval.defects(cv, typed)
    assert len(found["duplicates"]) == 1  # a második Optitech-sor
    assert {"nincs", "Bocsi, hanem Ezüsthíd Hotel.", "Most jut eszembe, a Lidlnél 2020-ban kezdtem."} <= set(found["raw"])
    assert any(raw.startswith("2018 óta") for raw in found["raw"])  # több tényt összefűző pont
    assert found["contacts"] == ["nora.balogh@example.com"]  # betűre pontosan kell egyeznie
    # a Lidl-cím 2020-at mond, a pont 2019-et; az Optitech-pontban a DataSoft időszaka áll
    assert found["conflicts"] == ["Raktáros – Lidl (2020–2021)", "Vezető fejlesztő – Optitech Kft (2018–jelenleg)"]
    assert {"Fejlesztő – DataSoft Zrt (2012–2018)", "Vezető fejlesztő – Optitech Kft (2018–jelenleg)"} <= set(found["mixed"])
    assert cv_eval.defects("## Készségek\n- Irodái késznevek: Excel, Word\n- Jogosítványok: B kategória\n", "")["raw"] == [
        "- Irodái késznevek: Excel, Word"]  # a kitalált csoportcím is hiba (fix-live-1)
    clean = "# Balogh Nóra\nnora.balogh@example.com · +36 70 777 8899\n\n## Munkatapasztalat\n### Raktáros – Lidl (2019–2021)\n- Áruátvétel\n"
    assert cv_eval.defects(clean, typed) == {k: [] for k in cv_eval.DEFECT_KINDS}


def test_independent_invented_check_catches_typical_additions():
    scenario = cv_eval.SCENARIOS[0]
    said = "Kiss Bence\n+36 20 111 2233\nPython, Flask"
    cv = "# Kiss Bence\n+36 20 111 2233\n- Python, Flask, Docker\n- Megbízható csapattag, 3 év tapasztalat"
    assert cv_eval.invented(cv, said, scenario) == ["3", "docker", "megbizhat"]
    assert cv_eval.invented("# Kiss Bence\n+36 20 111 2233\n- Python, Flask", said, scenario) == []
    assert cv_eval.invented("# Kiss Bence\n## Projektek\ntbd\n## Nyelvek\n- …", said, scenario) == ["tbd", "…"]


def test_phone_check_does_not_read_across_lines():
    typed = "szoke eva, 06 30 555 6677\n2022 nyarán pénztáros voltam a Tescóban"
    assert cv_eval.defects("# Szőke Éva\n+36 30 555 6677\n", typed)["contacts"] == []
