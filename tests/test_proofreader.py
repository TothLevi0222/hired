"""Nyelvi ellenőr: helyesírás, nyelvtan, fordítás – általánosan, minden végleges anyagon; és a kész
önéletrajzban nem maradhat tartalom nélküli cím."""

from __future__ import annotations

import asyncio

import pytest

from hired import config, orchestrator
from hired.agents import proofreader
from hired.agents.cv_interviewer import CvChatMessage, chat_turn, unsupported_words
from hired.agents.proofreader import Correction, Proofread, check_correction, drop_empty_headings, rule_fixes
from hired.mock_llm import MockLLM
from hired.models import CvChatTurn
from hired.sources import saved_posting


@pytest.fixture(autouse=True)
def no_delay(monkeypatch):
    monkeypatch.setattr(config, "MOCK_DELAY", 0)


# --- üres címek ---------------------------------------------------------------------


def test_empty_headings_are_dropped():
    cv = (
        "# Szőke Éva\n\nBudapest · eva@example.com\n\n## Bemutatkozás\n\n## Szakmai tapasztalat\n\n"
        "### Ügyfélszolgálati munkatárs\n- Napi 45–60 megkeresés\n\n## Projektek\n\n### Szakdolgozat\n\n"
        "## Nyelvtudás\n-\n---\n\n## Egyéb\n"
    )
    assert drop_empty_headings(cv) == (
        "# Szőke Éva\n\nBudapest · eva@example.com\n\n## Szakmai tapasztalat\n\n"
        "### Ügyfélszolgálati munkatárs\n- Napi 45–60 megkeresés\n"
    )


def test_headings_with_content_stay():
    cv = "# Kiss Anna\n\n## Tapasztalat\n### Eladó – Tesco (2020–2022)\n- pénztár\n\n## Nyelvek\n- angol B2\n"
    assert drop_empty_headings(cv) == cv
    # a szülőcím alatt csak alcím van, de annak van tartalma: marad
    assert drop_empty_headings("## Projektek\n### Webshop\nForgalmi adatok elemzése\n") == (
        "## Projektek\n### Webshop\nForgalmi adatok elemzése\n"
    )
    # a név a dokumentum címe: akkor is marad, ha még nincs alatta semmi (az interjú elején)
    assert drop_empty_headings("# Kiss Anna\n\n## Készségek\n") == "# Kiss Anna\n"


# --- szabályalapú javítások -----------------------------------------------------------


def test_rule_fixes_punctuation_spacing_and_doubled_words():
    text = "- Napi 45 megkeresés kezelése telefonon , e- mailben és  chaten\n- Excel,Word, a a csapat\n"
    fixed, applied = rule_fixes(text, "hu", "cv")
    assert fixed == "- Napi 45 megkeresés kezelése telefonon, e-mailben és chaten\n- Excel, Word, a csapat\n"
    # soronként egy bejegyzés, benne minden javítás oka
    assert len(applied) == 2
    assert applied[0].original.endswith("telefonon , e- mailben és  chaten")
    assert applied[0].corrected.endswith("telefonon, e-mailben és chaten")
    assert "e-mail" in applied[0].reason and "szóköz" in applied[0].reason
    assert applied[1].kind == "helyesiras" and "kétszer" in applied[1].reason


def test_rule_fixes_leave_contacts_alone():
    line = "Szeged · kiss.anna@example.com · linkedin.com/in/kiss,anna · +36 30 123 4567"
    assert rule_fixes(line, "hu", "cv")[0] == line


def test_rule_fixes_translate_headings_and_present():
    hu, applied = rule_fixes("# Kiss Anna\n## Skills\n- Eladó, 2021 – present\n", "hu", "cv")
    assert hu == "# Kiss Anna\n## Készségek\n- Eladó, 2021 – jelenleg\n"
    assert all(item.kind == "forditas" for item in applied)
    en, _ = rule_fixes("## Tanulmányok\n- Sales assistant, 2021–jelenleg\n", "en", "cv")
    assert en == "## Education\n- Sales assistant, 2021–present\n"
    # a szó közepén lévő kötőjel nem dátum: „co-present” marad
    assert rule_fixes("We co-present results", "hu", "level")[0] == "We co-present results"
    # angolban a „had had” helyes
    assert rule_fixes("I had had two roles", "en", "level")[0] == "I had had two roles"


def test_untranslated_lines_are_reported():
    text = "## Tapasztalat\n- Responsible for the maintenance of the CI pipeline\n- Python, SQL, Excel\n"
    warnings = proofreader.language_warnings(text, "hu", "cv")
    assert len(warnings) == 1 and "Responsible for the maintenance" in warnings[0]
    assert proofreader.language_warnings("- Napi 45 megkeresés kezelése telefonon és e-mailben", "hu", "cv") == []
    # magyar tulajdonnév angol szövegben nem gond
    assert proofreader.language_warnings("- Production engineer at Győri Szerszámgyártó Kft., Győr", "en", "cv") == []


# --- a modell javításainak őre --------------------------------------------------------

TEXT = "Ügyfélszolgálati munkatárs, 2021-tól. Napi 70 hívás. anna@example.com. Magyar anyanyelv, angol B2."


def _fix(original: str, corrected: str, kind: str = "helyesiras") -> Correction:
    return Correction(where="cv", original=original, corrected=corrected, kind=kind, reason="teszt")


@pytest.mark.parametrize(
    ("original", "corrected", "problem"),
    [
        ("Napi 70 hívás", "Napi 80 hívás", "számot"),
        ("anna@example.com", "anna@gmail.com", "elérhetőséget"),
        ("nincs ilyen", "nincsen ilyen", "nem található"),
        ("ma", "Ma", "nem található"),  # a „Magyar” eleje nem javítható „ma”-ként
        ("angol B2", "angol B2, német C1 és francia B1 szint, tárgyalóképesen", "számot"),
        ("Magyar anyanyelv", "Magyar anyanyelv, kiváló kommunikációs és tárgyalási készség", "hosszabb"),
    ],
)
def test_corrections_that_would_change_facts_are_rejected(original, corrected, problem):
    assert problem in (check_correction(_fix(original, corrected), TEXT) or "")


def test_strict_mode_only_allows_spelling():
    text = "- B kategóriás jogositvany\n- junior adatelemzo pozicio"
    assert check_correction(_fix("jogositvany", "jogosítvány"), text, strict=True) is None
    assert check_correction(_fix("adatelemzo pozicio", "adatelemző pozíció"), text, strict=True) is None
    assert "új szót" in check_correction(_fix("junior", "senior"), text, strict=True)
    assert "új szót" in check_correction(_fix("jogositvany", "jogosítvány, megbízható"), text, strict=True)
    # nem kötött módban fordítani is lehet
    assert check_correction(_fix("junior adatelemzo", "junior data analyst", "forditas"), text) is None


class _Scripted:
    """„Modell”: a nyelvi ellenőrnek előre megadott javításokat ad, a többi ügynöknek a mockot."""

    mode, model = "test", "test"

    def __init__(self, corrections: list[Correction], *, fail: bool = False, writer_extra: str = "") -> None:
        self.corrections, self.fail, self.writer_extra = corrections, fail, writer_extra
        self.mock = MockLLM()
        self.proofread_inputs: dict[str, str] = {}

    async def structured(self, *, agent, system, inputs, schema, effort="medium"):
        if agent == "proofreader":
            self.proofread_inputs = inputs
            if self.fail:
                raise RuntimeError("nincs hálózat")
            return Proofread(corrections=self.corrections)
        result = await self.mock.structured(agent=agent, system=system, inputs=inputs, schema=schema, effort=effort)
        if agent == "writer" and self.writer_extra:
            name, _, rest = result.cv_markdown.partition("\n")
            result.cv_markdown = f"{name}\n{self.writer_extra}\n{rest}"
        return result


def test_proofread_applies_safe_corrections_and_reports_the_rest():
    cv = "# Kiss Anna\n\n## Tapasztalat\n- Eladó a Tesconál, 2020–2022 , napi 70 vásárlo kiszolgálása\n\n## Projektek\n"
    letter = "Tisztelt Csapat!\n\nÖrömmel jelentkezek a pozícióra ."
    llm = _Scripted([
        _fix("vásárlo", "vásárló"),
        Correction(where="level", original="jelentkezek", corrected="jelentkezem", kind="nyelvtan", reason="Iktelen ige."),
        _fix("napi 70", "napi 90"),
    ])
    new_cv, new_letter, report = asyncio.run(
        proofreader.proofread(llm, cv_markdown=cv, letter_markdown=letter, language="hu")
    )
    assert new_cv == "# Kiss Anna\n\n## Tapasztalat\n- Eladó a Tesconál, 2020–2022, napi 70 vásárló kiszolgálása\n"
    assert new_letter == "Tisztelt Csapat!\n\nÖrömmel jelentkezem a pozícióra."
    assert [item.original for item in report.rejected] == ["napi 70"]
    assert "számot" in report.rejected[0].reason
    assert {item.kind for item in report.applied} == {"helyesiras", "nyelvtan", "kozpontozas"}
    assert llm.proofread_inputs["cv_language"] == "hu" and llm.proofread_inputs["level_language"] == "hu"


def test_document_is_checked_in_its_own_language():
    """Angol hirdetés, de magyarul maradt önéletrajz (pl. az író nem fordított): a címek nem fordulnak
    félig angolra, hanem a kód jelzi az eltérést."""
    cv = (
        "# Kiss Anna\n\n## Tapasztalat\n- Eladó voltam egy pékségben, ahol a pénztár és a rendelések "
        "kezelése volt a feladatom.\n- Több mint egy évig dolgoztam ott, és a betanításban is részt vettem.\n"
    )
    new_cv, _, report = asyncio.run(proofreader.proofread(_Scripted([]), cv_markdown=cv, language="en"))
    assert "## Tapasztalat" in new_cv
    assert any("nagyrészt magyar" in warning for warning in report.warnings)
    # egy angol önéletrajz néhány magyar maradványa viszont nem fordítja meg a nyelvet
    english = "## Experience\n- I was responsible for the onboarding of new colleagues and the training plan, jelenleg is.\n"
    assert proofreader.document_language(english, "en") == "en"


def test_model_failure_still_runs_the_rules():
    cv = "# Kiss Anna\n\n## Bemutatkozás\n\n## Skills\n- Excel,Word\n"
    new_cv, _, report = asyncio.run(proofreader.proofread(_Scripted([], fail=True), cv_markdown=cv, language="hu"))
    assert new_cv == "# Kiss Anna\n\n## Készségek\n- Excel, Word\n"
    assert report.skipped and report.applied


def test_repeated_line_is_reported_once_and_in_full():
    """Ha ugyanaz a sor kétszer szerepel, a javítás egyszer jelenik meg; és a teljes szöveggel, mert a
    felület ezzel veti össze az eredetit (a levágott részlet nem találna)."""
    line = "- Harmadéves hallgató vagyok . " + "Python backend-fejlesztéssel foglalkoztam, " * 3 + "és és adatbázisokkal"
    cv = f"# Kiss Anna\n\n## Tapasztalat\n{line}\n\n## Bemutatkozás\n{line}\n"
    new_cv, _, report = asyncio.run(proofreader.proofread(_Scripted([]), cv_markdown=cv, language="hu"))
    assert "vagyok ." not in new_cv and "és és" not in new_cv
    assert len(report.applied) == 1
    fix = report.applied[0]
    assert len(fix.original) > 140 and not fix.original.endswith("…")
    assert line.replace(fix.original, fix.corrected) == new_cv.split("\n")[3]


# --- a teljes folyamatban ------------------------------------------------------------


def _run(llm) -> list[dict]:
    async def go():
        run = orchestrator.Run()
        cv = (config.DATA_DIR / "cv_palyakezdo.md").read_text(encoding="utf-8")
        orchestrator.start(run, orchestrator.apply(
            run, llm, cv_text=cv, projects="", posting_text=saved_posting("4000000001"),
        ))
        return [event async for event in run.stream()]

    return asyncio.run(go())


def test_pipeline_runs_the_proofreader_on_every_final_result():
    events = _run(MockLLM())
    assert events[-1]["type"] == "run_done", events[-1]
    agents = [event["agent"] for event in events if event["type"] == "agent_start"]
    # A nyelvi ellenőr az utolsó lépés, ami az anyagot módosítja (a záró tényellenőrzés után); utána
    # már csak a kritikus pontozza a végleges anyagot.
    assert agents[-2:] == ["proofreader", "critic"]
    proof = next(event for event in events if event["type"] == "proofread")
    assert {"applied", "rejected", "warnings", "skipped", "removed"} <= proof.keys()


def test_final_cv_has_no_empty_heading_and_proofreader_fixes_are_applied():
    llm = _Scripted([], writer_extra="\n## Érdeklődési kör\n\n## Tanúsítványok\n-\n\n## Skills\n- Git,Docker\n")
    events = _run(llm)
    assert events[-1]["type"] == "run_done", events[-1]
    cv = next(event for event in events if event["type"] == "result")["cv_markdown"]
    assert "## Érdeklődési kör" not in cv and "## Tanúsítványok" not in cv
    assert "## Készségek\n- Git, Docker" in cv
    lines = cv.splitlines()
    for index, line in enumerate(lines):
        if line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            body = []
            for after in lines[index + 1:]:
                if after.startswith("#") and len(after) - len(after.lstrip("#")) <= level:
                    break
                body.append(after)
            assert any(part.strip() for part in body), f"üres cím: {line}"
    proof = next(event for event in events if event["type"] == "proofread")
    assert any(item["corrected"] == "Készségek" for item in proof["applied"])


# --- önéletrajz-interjú --------------------------------------------------------------

MESSAGES = [
    CvChatMessage(role="bot", text="Neved?", topic="nev"),
    CvChatMessage(role="user", text="Kiss Anna"),
    CvChatMessage(role="bot", text="Készségek?", topic="keszsegek"),
    CvChatMessage(role="user", text="Excel , B kategoriás jogositvany"),
    CvChatMessage(role="bot", text="Egyéb?", topic="egyeb"),
    CvChatMessage(role="user", text="kész"),
]


class _InterviewLLM:
    mode, model = "test", "test"

    def __init__(self, cv: str, corrections: list[Correction]) -> None:
        self.cv, self.corrections = cv, corrections

    async def structured(self, *, agent, **_kwargs):
        if agent == "proofreader":
            return Proofread(corrections=self.corrections)
        return CvChatTurn(reply="Kész!", topic="kesz", cv_markdown=self.cv, done=True)


@pytest.mark.anyio
async def test_finished_interview_cv_is_proofread_without_new_words():
    draft = "# Kiss Anna\n\n## Szakmai összefoglaló\n\n## Készségek\n- Excel , B kategoriás jogositvany\n"
    llm = _InterviewLLM(draft, [
        _fix("kategoriás jogositvany", "kategóriás jogosítvány"),
        _fix("Excel", "Excel, megbízható"),  # új szó: kötött módban nem mehet be
    ])
    turn, note = await chat_turn(llm, MESSAGES, "")
    assert turn.cv_markdown == "# Kiss Anna\n\n## Készségek\n- Excel, B kategóriás jogosítvány\n"
    assert "nyelvi ellenőr" in note and "jogosítvány" in note
    # a javított szavak a felhasználó szavainak számítanak, a tényvédelem nem dobja vissza őket
    user_text = "\n".join(message.text for message in MESSAGES if message.role == "user")
    assert unsupported_words(turn.cv_markdown, user_text) == []


@pytest.mark.anyio
async def test_interview_never_shows_an_empty_heading_mid_way():
    llm = _InterviewLLM("# Kiss Anna\n\n## Munkatapasztalat\n\n## Készségek\n- Excel\n", [])

    async def mid_way(**kwargs):
        return CvChatTurn(reply="Tovább?", topic="nyelvek", cv_markdown=llm.cv, done=False)

    llm.structured = mid_way
    turn, _ = await chat_turn(llm, MESSAGES[:4], "")
    assert "## Munkatapasztalat" not in turn.cv_markdown and "## Készségek\n- Excel" in turn.cv_markdown
