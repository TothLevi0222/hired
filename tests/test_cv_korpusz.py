"""Minden önéletrajz-teszt végigmegy a teljes korpuszon: tests/cv_korpusz/ és data/demo/cv_*.md.

Új teszt-önéletrajzot elég a tests/cv_korpusz/ mappába tenni (.md vagy .pdf), a tesztek felveszik.

Valós eset, ami miatt készült: az álláshoz igazított önéletrajzból kimaradt a teljes bemutatkozás,
és a PDF-ben csak az üres „BEMUTATKOZÁS” cím maradt. A bemutatkozást az író átírhatja, ezért a
soronkénti hiányellenőrzés átugrotta – de ha teljesen eltűnt, azt senki nem vette észre.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest

from hired import config, orchestrator
from hired.agents import fact_checker, proofreader
from hired.agents.cv_formatter import check_faithful
from hired.cv_parser import lines_to_markdown, pdf_lines
from hired.mock_llm import MockLLM
from hired.models import RemovedItem
from hired.sources import saved_posting

ROOT = Path(__file__).resolve().parent.parent
CORPUS = sorted((ROOT / "tests" / "cv_korpusz").glob("*.md")) + sorted((ROOT / "tests" / "cv_korpusz").glob("*.pdf"))
CORPUS += sorted((ROOT / "data" / "demo").glob("cv_*.md"))
IDS = [path.name for path in CORPUS]

_SUMMARY = fact_checker._SUMMARY_SECTION


@pytest.fixture(autouse=True)
def no_delay(monkeypatch):
    monkeypatch.setattr(config, "MOCK_DELAY", 0)


def load(path: Path) -> str:
    if path.suffix == ".pdf":
        return lines_to_markdown(pdf_lines(path.read_bytes()))
    return path.read_text(encoding="utf-8")


def _split_summary(markdown: str) -> tuple[str, list[str]]:
    """(önéletrajz a bemutatkozó szakasz nélkül, a bemutatkozás tartalmi sorai)."""
    kept: list[str] = []
    summary: list[str] = []
    inside = False
    for line in markdown.splitlines():
        if line.startswith("## "):
            inside = bool(_SUMMARY.search(line))
        if inside:
            if line.strip() and not line.startswith("#"):
                summary.append(line)
            continue
        kept.append(line)
    return "\n".join(kept) + "\n", summary


def _plain(line: str) -> str:
    return fact_checker._LINE_MARKER.sub("", line).replace("**", "").strip()


WITH_SUMMARY = [path for path in CORPUS if _split_summary(load(path))[1]]


def test_corpus_is_large_and_varied():
    assert len(CORPUS) >= 30
    assert any(path.suffix == ".pdf" for path in CORPUS)
    assert len(WITH_SUMMARY) < len(CORPUS)  # van bemutatkozás nélküli is
    assert any(path.name.startswith("en_") for path in CORPUS)


@pytest.mark.parametrize("path", [p for p in CORPUS if p.suffix == ".pdf"], ids=lambda p: p.name)
def test_pdf_conversion_is_lossless(path):
    lines = pdf_lines(path.read_bytes())
    markdown = lines_to_markdown(lines)
    assert check_faithful("\n".join(line.text for line in lines), markdown) is None
    if any(_SUMMARY.search(line.text) for line in lines if line.bold):
        assert fact_checker.has_summary(markdown)


@pytest.mark.parametrize("path", WITH_SUMMARY, ids=lambda p: p.name)
def test_lost_summary_is_restored(path):
    cv = load(path)
    tailored, summary = _split_summary(cv)
    # Akkor is vissza kell kerülnie, ha az író kihagyásként jelezte.
    excused = [RemovedItem(text=_plain(summary[0]), reason="nem kapcsolódik")]
    missing = fact_checker.silently_dropped(cv, tailored, excused)
    flagged = {fact_checker._norm(item.text) for item in missing}
    assert {fact_checker._norm(_plain(line)) for line in summary} <= flagged

    restored = fact_checker.restore_lines(tailored, cv, missing)
    assert fact_checker.has_summary(restored)
    for line in summary:
        assert _plain(line) in restored
    headings = [line for line in restored.splitlines() if line.startswith("## ")]
    assert _SUMMARY.search(headings[0]), "a bemutatkozás az első szakasz legyen, a név és elérhetőség után"


@pytest.mark.parametrize("path", WITH_SUMMARY, ids=lambda p: p.name)
def test_rewritten_summary_is_allowed(path):
    cv = load(path)
    _, summary = _split_summary(cv)
    rewritten = cv.replace(summary[0], "A hirdetéshez igazítva újrafogalmazott bemutatkozás.")
    for line in summary[1:]:
        rewritten = rewritten.replace(line, "")
    flagged = {fact_checker._norm(item.text) for item in fact_checker.silently_dropped(cv, rewritten, [])}
    assert not flagged & {fact_checker._norm(_plain(line)) for line in summary}


def _apply(cv: str) -> list[dict]:
    posting = saved_posting("4000000002" if fact_checker.text_language(cv) == "en" else "4000000001")

    async def go():
        run = orchestrator.Run()
        orchestrator.start(run, orchestrator.apply(run, MockLLM(), cv_text=cv, projects="", posting_text=posting))
        return [event async for event in run.stream()]

    return asyncio.run(go())


@pytest.mark.parametrize("path", CORPUS, ids=IDS)
def test_tailored_cv_keeps_the_essentials(path):
    cv = load(path)
    events = _apply(cv)
    assert events[-1]["type"] == "run_done", events[-1]
    final = next(event for event in reversed(events) if event["type"] == "result")["cv_markdown"]

    name = re.search(r"^#\s+(.+)$", cv, re.M).group(1).strip()
    assert name in final
    for email in fact_checker._EMAIL.findall(cv):
        assert email in final
    final_digits = re.sub(r"\D", "", final)
    for phone in fact_checker._PHONE.findall(cv):
        assert re.sub(r"\D", "", phone) in final_digits
    assert proofreader.drop_empty_headings(final).strip() == final.strip(), "üres cím maradt"
    if path in WITH_SUMMARY:
        assert fact_checker.has_summary(final), "eltűnt a bemutatkozás"
    assert not re.search(r"(?<=\s)–(?=[^\W_])", final), "szóköz hiányzik a gondolatjel után"
