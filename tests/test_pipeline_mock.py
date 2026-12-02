"""A teljes folyamat végigfut mock módban (API-kulcs és hálózat nélkül)."""

from __future__ import annotations

import asyncio

import pytest

from hired import config, orchestrator
from hired.mock_llm import MockLLM
from hired.sources import FixtureInbox, saved_posting


@pytest.fixture(autouse=True)
def no_delay(monkeypatch):
    monkeypatch.setattr(config, "MOCK_DELAY", 0)


def _cv(name: str) -> str:
    return (config.DATA_DIR / name).read_text(encoding="utf-8")


def _run(make_coroutine) -> list[dict]:
    async def go():
        run = orchestrator.Run()
        orchestrator.start(run, make_coroutine(run))
        return [event async for event in run.stream()]

    return asyncio.run(go())


def _one(events: list[dict], type_: str) -> dict:
    return next(event for event in events if event["type"] == type_)


def test_demo_inbox_decodes():
    mails = FixtureInbox().fetch()
    assert len(mails) == 2
    assert "python fejlesztő" in mails[0].subject
    assert "linkedin.com/jobs/view/4000000001" in mails[0].body


def test_discover_recommends_top_five_for_junior():
    events = _run(lambda run: orchestrator.discover(run, MockLLM(), FixtureInbox(), _cv("cv_palyakezdo.md")))
    assert events[-1]["type"] == "run_done"
    recommendations = _one(events, "recommendations")
    assert recommendations["total"] == 6
    titles = [job["title"] for job in recommendations["jobs"]]
    assert len(titles) == 5  # alapból az 5 legjobb ajánlat
    assert titles[0] == "Junior Python fejlesztő"
    # a junior jelentkezőnek a senior pozíció a lista végére kerül
    assert not any("Senior" in title for title in titles[:4])


def test_discover_prefers_senior_roles_for_senior_cv():
    events = _run(lambda run: orchestrator.discover(run, MockLLM(), FixtureInbox(), _cv("cv_senior.md")))
    best = _one(events, "recommendations")["jobs"][0]
    assert best["id"] == "4000000002"
    assert best["has_saved_text"] is True


def test_apply_junior_loop_scores_and_fact_check():
    cv = _cv("cv_palyakezdo.md")
    events = _run(
        lambda run: orchestrator.apply(
            run, MockLLM(), cv_text=cv, projects="", posting_text=saved_posting("4000000001"), plant=True
        )
    )
    assert events[-1]["type"] == "run_done", events[-1]

    analysis = _one(events, "analysis")["analysis"]
    assert analysis["level"] == "junior"
    assert analysis["language"] == "hu"
    assert [req["kind"] for req in analysis["requirements"]].count("kotelezo") == 5

    statuses = {row["requirement_id"]: row["status"] for row in _one(events, "match")["table"]["rows"]}
    kubernetes = next(req["id"] for req in analysis["requirements"] if "Kubernetes" in req["text"])
    docker = next(req["id"] for req in analysis["requirements"] if "Docker" in req["text"])
    assert statuses[kubernetes] == "hianyzik"
    assert statuses[docker] == "bizonyitek"

    # A beültetett Kubernetes-állítást a tényellenőr az 1. körben kidobja.
    assert "Kubernetes" in _one(events, "planted")["text"]
    first_check = _one(events, "factcheck")
    assert first_check["round"] == 1
    assert any("Kubernetes" in claim["text"] for claim in first_check["unsupported"])

    # A pontszám a tervezetből számolt érték: javul, ahogy az író igazít, és eléri a célt.
    result = _one(events, "result")
    scores = result["scores"]
    assert scores == sorted(scores) and scores[0] < scores[-1]
    assert scores[-1] >= config.TARGET_SCORE
    assert result["reached_target"] is True
    first_review = _one(events, "review")["review"]
    assert len({item["score"] for item in first_review["criteria"]}) > 1
    assert first_review["improvements"]
    assert "Kubernetes" not in result["cv_markdown"]
    assert "Kubernetes" not in result["cover_letter_markdown"]
    assert any("Kubernetes" in gap["requirement"] for gap in result["gaps"])


def test_apply_senior_uses_senior_rubric_and_english():
    cv = _cv("cv_senior.md")
    events = _run(
        lambda run: orchestrator.apply(
            run, MockLLM(), cv_text=cv, projects="", posting_text=saved_posting("4000000002")
        )
    )
    assert events[-1]["type"] == "run_done", events[-1]
    analysis = _one(events, "analysis")["analysis"]
    assert (analysis["level"], analysis["language"]) == ("senior", "en")
    criteria = [item["criterion"] for item in _one(events, "review")["review"]["criteria"]]
    assert "Vezetés és mentorálás" in criteria
    # Beültetés nélkül a tényellenőrnek nincs mit törölnie.
    assert all(not event["unsupported"] for event in events if event["type"] == "factcheck")
    # Angol hirdetés → angol levél. (A gazdag senior önéletrajz már az 1. körben eléri a célt,
    # ezért ott még az általános megszólítás marad; a céges megszólítás a 2. körtől jön.)
    letter = _one(events, "result")["cover_letter_markdown"]
    assert letter.startswith("Dear ") and "Senior Platform Engineer" in letter


def test_scores_depend_on_the_material_not_on_the_round():
    """Rossz illeszkedésnél (pályakezdő önéletrajz, senior hirdetés) a pontszám alacsony marad."""

    def scores(cv_name: str, posting_id: str) -> list[int]:
        events = _run(
            lambda run: orchestrator.apply(
                run, MockLLM(), cv_text=_cv(cv_name), projects="", posting_text=saved_posting(posting_id)
            )
        )
        return _one(events, "result")["scores"]

    mismatch = scores("cv_palyakezdo.md", "4000000002")
    good_fit = scores("cv_senior.md", "4000000002")
    assert mismatch != good_fit
    assert len(mismatch) == config.MAX_ROUNDS and mismatch[-1] < config.TARGET_SCORE
    assert good_fit[-1] >= config.TARGET_SCORE


def test_error_is_reported_as_event():
    class Broken(MockLLM):
        async def structured(self, **kwargs):
            raise RuntimeError("bumm")

    events = _run(lambda run: orchestrator.apply(run, Broken(), cv_text="x", projects="", posting_text="y"))
    assert events[-1]["type"] == "error"
    assert "bumm" in events[-1]["message"]


def test_final_check_times_out_instead_of_hanging(monkeypatch):
    """Ha a záró tényellenőrzésnél a modell nem válaszol (pl. beragadt OmniRoute-szolgáltató),
    a futás nem áll a végén: a kódszintű őr lefut, és a körben ellenőrzött változat marad."""
    monkeypatch.setattr(config, "FINAL_CHECK_TIMEOUT", 0.2)
    monkeypatch.setattr(config, "TARGET_SCORE", 0)  # az 1. kör után már jön a záró ellenőrzés

    class StallsAtTheEnd:
        mode, model = "test", "test"

        def __init__(self):
            self.mock = MockLLM()
            self.critic_done = False

        async def structured(self, *, agent, system, inputs, schema, effort="medium"):
            # A záró ellenőrzés az egyetlen tényellenőrzés, ami közvetlenül a kritikus után jön
            # (egy új kör az íróval kezdődik).
            if agent in ("critic", "writer"):
                self.critic_done = agent == "critic"
            elif agent == "fact_checker" and self.critic_done:
                await asyncio.sleep(30)  # a modell „nem válaszol”
            return await self.mock.structured(agent=agent, system=system, inputs=inputs, schema=schema, effort=effort)

    events = _run(lambda run: orchestrator.apply(
        run, StallsAtTheEnd(), cv_text=_cv("cv_palyakezdo.md"), projects="",
        posting_text=saved_posting("4000000001"),
    ))
    assert events[-1]["type"] == "run_done"
    assert _one(events, "final_check")["skipped"] is True
    assert _one(events, "result")["cv_markdown"].strip()


def test_final_score_is_for_the_final_material():
    """A végső pontszám a végleges anyagra szól: a nyelvi ellenőr és a záró őr UTÁN egy kritikushívás
    pontozza (a körök kritikusa a tényellenőrzés előtti tervezetet pontozta)."""

    class Recording(MockLLM):
        critic_inputs: list[dict] = []

        async def structured(self, *, agent, system, inputs, schema, effort="medium"):
            if agent == "critic":
                self.critic_inputs.append(inputs)
            return await super().structured(agent=agent, system=system, inputs=inputs, schema=schema, effort=effort)

    llm = Recording()
    events = _run(lambda run: orchestrator.apply(
        run, llm, cv_text=_cv("cv_palyakezdo.md"), projects="", posting_text=saved_posting("4000000001"), plant=True,
    ))
    assert events[-1]["type"] == "run_done", events[-1]
    types = [event["type"] for event in events]
    assert types.index("proofread") < types.index("final_review") < types.index("result")
    final, result = _one(events, "final_review"), _one(events, "result")
    assert final["skipped"] is False and final["review"]["criteria"]
    assert result["final_score"] == final["overall"] and result["final_review_skipped"] is False
    assert result["best_round_score"] == final["best_round"] and result["best_round_score"] in result["scores"]
    assert len(result["scores"]) == len([e for e in events if e["type"] == "review"])  # a körök kártyái maradnak
    # Az utolsó kritikushívás a végleges anyagot kapta, nem egy kör tervezetét.
    assert llm.critic_inputs[-1]["draft_cv"] == result["cv_markdown"]
    assert llm.critic_inputs[-1]["draft_letter"] == result["cover_letter_markdown"]


@pytest.mark.parametrize("failure", ["stall", "error"])
def test_final_score_falls_back_to_the_best_round(monkeypatch, failure):
    """Ha a végső pontozás nem válaszol időben vagy hibázik, a legjobb kör pontszáma marad, és a
    felület ezt kapja meg (skipped); a kész anyag nem vész el."""
    monkeypatch.setattr(config, "FINAL_CHECK_TIMEOUT", 0.2)

    class FailsAtTheEnd(MockLLM):
        proofread = False

        async def structured(self, *, agent, system, inputs, schema, effort="medium"):
            self.proofread = self.proofread or agent == "proofreader"
            if agent == "critic" and self.proofread:
                if failure == "stall":
                    await asyncio.sleep(30)
                raise RuntimeError("bumm")
            return await super().structured(agent=agent, system=system, inputs=inputs, schema=schema, effort=effort)

    events = _run(lambda run: orchestrator.apply(
        run, FailsAtTheEnd(), cv_text=_cv("cv_palyakezdo.md"), projects="", posting_text=saved_posting("4000000001"),
    ))
    assert events[-1]["type"] == "run_done", events[-1]
    final, result = _one(events, "final_review"), _one(events, "result")
    assert final["skipped"] is True and final["review"] is None
    assert result["final_review_skipped"] is True
    assert result["final_score"] == result["best_round_score"] == final["overall"] == max(result["scores"])
    assert result["cv_markdown"].strip()
