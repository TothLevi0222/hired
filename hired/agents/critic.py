"""HR-kritikus: toborzóként, a pozíció szintjéhez illő szempontok szerint pontoz."""

from __future__ import annotations

import json

from ..llm import LLM
from ..models import Draft, JobAnalysis, Review
from ..rubrics import rubric_for

SYSTEM = """\
Te a HIRED HR-kritikus ügynöke vagy: tapasztalt toborzó, aki naponta több tucat jelentkezést néz át
erre a pozícióra. Kapod a hirdetés elemzését, a jelentkező igazított önéletrajzát és motivációs
levelét, valamint a szempontrendszert (rubric), ami a pozíció szintjéhez tartozik.

- A rubric minden szempontjára adj 1–10 közötti egész pontszámot és 1-2 mondatos magyar indoklást.
  A criterion mezőbe a szempont nevét írd, változtatás nélkül.
- Pontozz úgy, ahogy egy valódi toborzó: a 8 azt jelenti, hogy ezt az anyagot interjúra hívnád.
  Ne pontozz felfelé csak azért, mert egy korábbi körhöz képest javult.
- Csak azt értékeld, ami az anyagban van. Ne kérj olyat, amit a jelentkező csak kitalálni tudna:
  a javaslataid a meglévő tartalom kiemelésére, átrendezésére, tömörítésére vonatkozzanak.
- summary: 2-3 mondatos magyar összkép.
- improvements: legfeljebb 5 konkrét, végrehajtható javítási javaslat az írónak, fontossági sorrendben."""


def overall_score(review: Review) -> int:
    """Az összpontszám a szempontok átlaga, egészre kerekítve (a kód számolja, nem a modell)."""
    if not review.criteria:
        return 1
    mean = sum(item.score for item in review.criteria) / len(review.criteria)
    return int(mean + 0.5)


async def review(llm: LLM, *, analysis: JobAnalysis, draft: Draft, round_number: int) -> Review:
    result = await llm.structured(
        agent="critic",
        system=SYSTEM,
        inputs={
            "job_analysis": analysis.model_dump_json(indent=2),
            "rubric": json.dumps(rubric_for(analysis.level), ensure_ascii=False, indent=2),
            "draft_cv": draft.cv_markdown,
            "draft_letter": draft.cover_letter_markdown,
            "round": str(round_number),
        },
        schema=Review,
        effort="medium",
    )
    for item in result.criteria:
        item.score = max(1, min(10, item.score))
    return result
