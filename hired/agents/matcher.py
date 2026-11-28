"""Illesztő: gyors pontozás a talált hirdetésekre, majd részletes illesztési tábla."""

from __future__ import annotations

from ..llm import LLM
from ..models import JobAnalysis, JobLead, JobLeadList, MatchRow, MatchTable, QuickScore, QuickScoreList

QUICK_SYSTEM = """\
Te a HIRED illesztő ügynöke vagy, gyors előszűrés módban. Kapsz egy önéletrajzot és egy listát
álláshirdetésekről (csak pozíció, cég, helyszín – a teljes szöveg még nem ismert).

Minden hirdetéshez adj 0–100 közötti pontszámot arra, mennyire illik a jelentkező profiljához
(szakterület, technológiák, szint), és egy mondatos magyar indoklást. A job_id a hirdetés id-ja
legyen, változtatás nélkül. Minden hirdetés pontosan egyszer szerepeljen."""

MATCH_SYSTEM = """\
Te a HIRED illesztő ügynöke vagy. Kapsz egy önéletrajzot (és esetleg egy projektlistát), valamint
egy hirdetés kinyert követelményeit. Minden követelményhez keresd meg a bizonyítékot.

Követelményenként egy sor:
- requirement_id: a követelmény id-ja, változtatás nélkül.
- status: "bizonyitek" (egyértelműen alátámasztja az önéletrajz), "reszleges" (rokon vagy gyengébb
  tapasztalat van), "hianyzik" (nincs rá nyom).
- evidence: szó szerinti idézet az önéletrajzból vagy a projektlistából. Ha hianyzik: üres.
- suggestion: konkrét, magyar nyelvű javaslat. Bizonyítéknál: mit és honnan emeljen ki (pl. „a
  Docker-tapasztalatodat emeld ki az Adatbázisok projektből”). Hiánynál: hogyan pótolható, vagy mi
  a legközelebbi meglévő tapasztalat, amire őszintén hivatkozhat.

Ne találj ki tapasztalatot: ha nincs az anyagban, a státusz "hianyzik". A summary 2-3 mondatos
magyar összegzés legyen az erősségekről és a legfontosabb hiányokról."""


async def quick_score(llm: LLM, cv_text: str, leads: list[JobLead]) -> list[QuickScore]:
    if not leads:
        return []
    result = await llm.structured(
        agent="matcher_quick",
        system=QUICK_SYSTEM,
        inputs={
            "original_cv": cv_text,
            "leads": JobLeadList(jobs=leads).model_dump_json(indent=2),
        },
        schema=QuickScoreList,
        effort="low",
    )
    known = {lead.id for lead in leads}
    scores: list[QuickScore] = []
    seen: set[str] = set()
    for score in result.scores:
        job_id = score.job_id.strip()
        if job_id not in known and f"web-{job_id}" in known:
            job_id = f"web-{job_id}"  # a modell néha lehagyja az előtagot
        if job_id in known and job_id not in seen:
            seen.add(job_id)
            score.job_id = job_id
            score.score = max(0, min(100, score.score))
            scores.append(score)
    # Amit a modell nem pontozott (kihagyta vagy átírta az id-ját), az nem tűnhet el csendben.
    scores += [
        QuickScore(job_id=lead.id, score=0, reason="A modell ezt a hirdetést nem pontozta – nézd meg kézzel.")
        for lead in leads
        if lead.id not in seen
    ]
    return sorted(scores, key=lambda score: score.score, reverse=True)


async def match(llm: LLM, cv_text: str, projects: str, analysis: JobAnalysis) -> MatchTable:
    table = await llm.structured(
        agent="matcher",
        system=MATCH_SYSTEM,
        inputs={
            "original_cv": cv_text,
            "projects": projects or "(nincs megadva)",
            "job_analysis": analysis.model_dump_json(indent=2),
        },
        schema=MatchTable,
        effort="medium",
    )
    # Követelményenként pontosan egy sor, az elemzés sorrendjében. A modell néha kihagy egy sort,
    # megismétel egyet, vagy kisbetűvel írja az id-t; a kihagyott követelmény nem tűnhet el (különben
    # a hiánylistából és a kódszintű őr elől is kiesne), ezért „hianyzik”-ként pótoljuk.
    by_id: dict[str, MatchRow] = {}
    for row in table.rows:
        row.requirement_id = row.requirement_id.strip().upper()
        by_id.setdefault(row.requirement_id, row)
    table.rows = [
        by_id.get(requirement.id.upper())
        or MatchRow(
            requirement_id=requirement.id,
            status="hianyzik",
            evidence="",
            suggestion="Az illesztő ezt a követelményt nem értékelte – ellenőrizd kézzel.",
        )
        for requirement in analysis.requirements
    ]
    for row, requirement in zip(table.rows, analysis.requirements):
        row.requirement_id = requirement.id  # az eredeti írásmód, hogy a felület megtalálja
    return table
