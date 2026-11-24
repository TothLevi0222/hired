"""A jelentkező saját motivációs levele: a HIRED ezt igazítja a hirdetéshez, nem ír helyette újat."""

from __future__ import annotations

import asyncio
import base64

from fastapi.testclient import TestClient

from hired import config, orchestrator, server
from hired.cv_parser import letter_text
from hired.mock_llm import MockLLM
from hired.sources import saved_posting

CV = (config.DATA_DIR / "cv_palyakezdo.md").read_text(encoding="utf-8")
OWN_LETTER = (
    "Tisztelt Hölgyem/Uram!\n\n"
    "Kisgyerekkorom óta szeretem a logikai feladványokat, ezért választottam az informatikát.\n\n"
    "A Webshop Kft. fejlesztői gyakornoki pozíciója azért vonz, mert csapatban tanulhatok.\n\n"
    "Üdvözlettel,\nSzabó Lili\n"
)


def _run(letter: str, capture: list | None = None):
    class Spy(MockLLM):
        async def structured(self, *, agent, system, inputs, schema, effort="medium"):
            if capture is not None and agent in ("writer", "fact_checker"):
                capture.append((agent, inputs))
            return await super().structured(agent=agent, system=system, inputs=inputs, schema=schema, effort=effort)

    async def go():
        run = orchestrator.Run()
        orchestrator.start(run, orchestrator.apply(
            run, Spy(), cv_text=CV, projects="", posting_text=saved_posting("4000000001"), cover_letter=letter))
        return [event async for event in run.stream()]

    return asyncio.run(go())


def test_own_letter_is_tailored_not_replaced(monkeypatch):
    monkeypatch.setattr(config, "MOCK_DELAY", 0)
    seen: list = []
    events = _run(OWN_LETTER, seen)
    result = next(e for e in events if e["type"] == "result")
    letter = result["cover_letter_markdown"]
    # A saját, személyes motiváció megmarad (a jelentkező saját állítása, forrásnak számít)…
    assert "logikai feladványokat" in letter
    # …a régi megszólítás és aláírás helyett a HIRED sajátja szerepel, egyszer.
    assert letter.count("Üdvözlettel") == 1
    writer_inputs = [inputs for agent, inputs in seen if agent == "writer"]
    assert all("logikai feladványokat" in inputs["own_cover_letter"] for inputs in writer_inputs)
    # A tényellenőr forrásként kapja a saját levelet, így nem törli belőle a valós állításokat.
    checker_inputs = [inputs for agent, inputs in seen if agent == "fact_checker"]
    assert checker_inputs and all("logikai feladványokat" in inputs["projects"] for inputs in checker_inputs)


def test_without_own_letter_nothing_changes(monkeypatch):
    monkeypatch.setattr(config, "MOCK_DELAY", 0)
    seen: list = []
    _run("", seen)
    assert all("own_cover_letter" not in inputs for agent, inputs in seen if agent == "writer")


def test_api_accepts_cover_letter_and_reads_letter_files(monkeypatch):
    monkeypatch.setattr(config, "MOCK_DELAY", 0)
    client = TestClient(server.app)
    response = client.post("/api/apply", json={
        "cv_text": CV, "posting_text": saved_posting("4000000001"), "cover_letter": OWN_LETTER,
    })
    assert response.status_code == 200
    payload = {"filename": "level.txt", "content_base64": base64.b64encode(OWN_LETTER.encode()).decode(), "kind": "letter"}
    assert client.post("/api/cv/parse", json=payload).json()["text"].startswith("Tisztelt Hölgyem/Uram!")


def test_letter_text_from_docx_has_no_markdown_headings():
    from tests.test_cv_parser import make_docx

    text = letter_text("level.docx", make_docx())
    assert text.startswith("Kovács Péter") and "#" not in text


def test_letter_text_from_pdf_joins_wrapped_lines():
    from tests.test_cv_parser import make_pdf

    pdf = make_pdf([("Tisztelt Csapat!", 11), ("Szeretnék jelentkezni a", 11), ("meghirdetett pozícióra.", 11)])
    assert letter_text("level.pdf", pdf) == "Tisztelt Csapat!\n\nSzeretnék jelentkezni a meghirdetett pozícióra."


# --- a levél kódszintű ellenőrzése ---------------------------------------------------------
# Valós eset: a gyenge modell zavaros mondatait a tényellenőr kitörölte, 47 szavas levél maradt,
# és a jelentkező saját levelének motivációja (a nagymama boltja) is elveszett.

GRANDMA = (
    "Kedves Napfény Drogéria!\n\n"
    "Már gyerekkoromban is szerettem a nagymamám boltjában segíteni, ezért választottam a kereskedelmet.\n\n"
    "Üdvözlettel:\nMolnár Krisztina\n"
)


def test_letter_issues_flag_short_letters_and_lost_own_thoughts():
    from hired.agents.fact_checker import letter_issues, letter_paragraphs

    assert letter_paragraphs(GRANDMA) == [
        "Már gyerekkoromban is szerettem a nagymamám boltjában segíteni, ezért választottam a kereskedelmet."
    ]
    short = "Tisztelt Csapat!\n\nJelentkezem.\n\nÜdvözlettel,\nKrisztina\n"
    issues = letter_issues(GRANDMA, short)
    assert any("csak" in issue and "szó" in issue for issue in issues)
    assert any("nagymamám" in issue for issue in issues)
    kept = "Tisztelt Cafe Lucida Csapata!\n\n" + (
        "Gyerekkoromban nagymamám boltjában segíteni szerettem, ezért választottam a kereskedelmet. " * 1
    ) + ("Tíz éve dolgozom a kiskereskedelemben, ma műszakvezető vagyok. " * 16) + "\n\nÜdvözlettel,\nKrisztina\n"
    assert letter_issues(GRANDMA, kept) == []
    assert letter_issues(GRANDMA, short, check_length=False) != []  # a gondolat hiánya hossz nélkül is számít


def test_writer_gets_letter_feedback_until_fixed(monkeypatch):
    from hired.models import CriterionScore, Draft, FactCheck, Review

    monkeypatch.setattr(config, "MOCK_DELAY", 0)
    feedback: list = []
    long_body = "Tíz éve dolgozom a kiskereskedelemben, ma műszakvezető vagyok. " * 16

    class Stub(MockLLM):
        mode = "test"  # „valódi” modell: a hossz-ellenőrzés is fut

        async def structured(self, *, agent, system, inputs, schema, effort="medium"):
            if agent == "writer":
                feedback.append(inputs.get("letter_feedback", ""))
                letter = "Tisztelt Csapat!\n\nJelentkezem.\n" if len(feedback) == 1 else (
                    "Tisztelt Csapat!\n\nGyerekkoromban a nagymamám boltjában segíteni szerettem, ezért "
                    f"választottam a kereskedelmet. {long_body}\n\nÜdvözlettel,\nSzabó Lili\n")
                return Draft(cv_markdown=CV, cover_letter_markdown=letter, change_notes="")
            if agent == "fact_checker":
                return FactCheck(unsupported=[], cleaned_cv_markdown="", cleaned_cover_letter_markdown="")
            if agent == "critic":
                return Review(criteria=[CriterionScore(criterion="x", score=9, reasoning="")], summary="", improvements=[])
            return await super().structured(agent=agent, system=system, inputs=inputs, schema=schema, effort=effort)

    async def go():
        run = orchestrator.Run()
        orchestrator.start(run, orchestrator.apply(
            run, Stub(), cv_text=CV, projects="", posting_text=saved_posting("4000000001"), cover_letter=GRANDMA))
        return [event async for event in run.stream()]

    events = asyncio.run(go())
    assert feedback[0] == "" and "nagymamám" in feedback[1] and "szó" in feedback[1]
    result = next(e for e in events if e["type"] == "result")
    assert "nagymamám" in result["cover_letter_markdown"] and result["letter_warnings"] == []
