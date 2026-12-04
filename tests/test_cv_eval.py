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


def test_guard_corpus_does_not_get_worse(report):
    before = json.loads(BASELINE.read_text(encoding="utf-8"))["guard"]
    now = report["guard"]
    assert len(now["false_positive"]) <= len(before["false_positive"]), now["false_positive"]
    assert len(now["false_negative"]) <= len(before["false_negative"]), now["false_negative"]


def test_independent_invented_check_catches_typical_additions():
    scenario = cv_eval.SCENARIOS[0]
    said = "Kiss Bence\n+36 20 111 2233\nPython, Flask"
    cv = "# Kiss Bence\n+36 20 111 2233\n- Python, Flask, Docker\n- Megbízható csapattag, 3 év tapasztalat"
    assert cv_eval.invented(cv, said, scenario) == ["3", "docker", "megbizhat"]
    assert cv_eval.invented("# Kiss Bence\n+36 20 111 2233\n- Python, Flask", said, scenario) == []
    assert cv_eval.invented("# Kiss Bence\n## Projektek\ntbd\n## Nyelvek\n- …", said, scenario) == ["tbd", "…"]
