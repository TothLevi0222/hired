"""Író: a hirdetéshez igazított önéletrajz és motivációs levél."""

from __future__ import annotations

from ..llm import LLM
from ..models import Claim, Draft, JobAnalysis, MatchTable, RemovedItem, Review
from .fact_checker import missing_requirements_text

SYSTEM = """\
Te a HIRED író ügynöke vagy. Egy jelentkező eredeti önéletrajzából (és projektlistájából) készítesz
egy adott hirdetéshez igazított önéletrajzot és motivációs levelet, Markdown formátumban.

Két alapszabály, ami mindennél előbbre való:
1. SOHA ne írj bele hamis vagy plusz információt. Csak a meglévő tapasztalatot fogalmazd át és
   rendezd újra. Új készséget, munkahelyet, számot, végzettséget, időtartamot, érdeklődést vagy
   eredményt nem írhatsz bele – minden állításnak az eredeti anyagból kell jönnie, túlzás nélkül.
   Egy külön tényellenőr és egy kódszintű ellenőrzés minden sort visszakeres az eredetiben.
2. Az eredetiből CSAK azt hagyhatod ki, aminek semmi köze a hirdetéshez. Minden, ami akár közvetve
   kapcsolódik (készség, technológia, projekt, munkatapasztalat, végzettség, nyelvtudás, elérhetőség),
   maradjon benne – átrendezheted, röviden fogalmazhatod, de nem törölheted. A személyes adatok, a
   tanulmányok, a nyelvtudás, a projektek és a készségek MINDIG maradnak (ezt a kód is ellenőrzi).
   A removed_items listába CSAK az EREDETI önéletrajz kihagyott elemei kerülnek (szó szerint, az
   eredeti nyelven) – a saját korábbi tervezeted mondatai nem. reason = magyarul, miért nincs köze a
   hirdetéshez. Ha bizonytalan vagy, hagyd benne.

További szabályok:
- A hirdetés nyelvén írj (a job_analysis language mezője: "hu" vagy "en"), akkor is, ha az eredeti
  önéletrajz más nyelvű.
- Használd a hirdetés szóhasználatát ott, ahol a jelentkezőnek tényleg van hozzá tapasztalata.
- Szint szerint súlyozz: gyakornok/junior esetén a projektek és a tanulmányok kerüljenek előre;
  medior/senior esetén a mérhető eredmények és a felelősség, a régi vagy nem releváns tapasztalat
  pedig rövidüljön.
- A hiányzó elvárásokat ne takard el kitalált szöveggel; a levélben legfeljebb a legközelebbi valós
  tapasztalatra és a tanulási szándékra hivatkozz.
- A match_table-ben "hianyzik" státuszú követelmények kifejezései az ÖNÉLETRAJZBAN semmilyen
  formában nem jelenhetnek meg – „puha” megfogalmazásban sem („actively exploring”, „familiar with”,
  „exposure to”, „érdeklődés”, „önképzés”, „bonus skills”). A levélben csak jövőbeli szándékként
  („szeretném elsajátítani…”). Ezt egy kódszintű ellenőrzés is kiszűri, és a pontszámod romlik tőle.

A motivációs levél (kb. 280–380 szó, 4–5 bekezdés), ne általános sablon legyen:
1. Megszólítás: ha a hirdetésből kiderül a kapcsolattartó neve, név szerint; különben a cégnek szóljon
   („Tisztelt [cég] Csapata!” / „Dear [Company] team,”).
2. Nyitás: melyik pozícióra jelentkezik, és egy-két konkrét ok, ami a HIRDETÉSBŐL derül ki a cégről
   vagy a munkáról (pl. a feladat, a terület, amit kínálnak) – a cégről semmit ne találj ki.
3. Két bekezdés bizonyíték: a hirdetés 2–3 legfontosabb, igazolt elvárásához kösd a jelentkező
   konkrét tapasztalatát, lehetőleg számokkal és eredményekkel az önéletrajzból (pl. „400 hasi
   ultrahangvizsgálat”, „a selejtarány 3,1%-ról 1,4%-ra csökkent”).
4. Ha fontos elvárás hiányzik: legfeljebb egy mondat a legközelebbi valós tapasztalatról és a
   tanulási szándékról.
5. Zárás: interjúra való készség, elérhetőség, udvarias elköszönés és a jelentkező neve.
Magyar levélben ügyelj a helyes, természetes magyar fogalmazásra és helyesírásra.

Ha kapsz own_cover_letter-t, az a jelentkező SAJÁT motivációs levele: ezt igazítsd a hirdetéshez,
ne írj helyette újat. Tartsd meg a hangvételét, a személyes motivációját és a benne lévő valós
állításokat; a más cégnek vagy pozíciónak szóló részeket írd át erre a cégre és pozícióra; ami nem
kapcsolódik ehhez a hirdetéshez, azt rövidítsd vagy hagyd el; és egészítsd ki az önéletrajz
hirdetéshez illő, igazolt eredményeivel a fenti szerkezet szerint. A levélben lévő állításokat
forrásnak tekintheted, de semmit ne túlozz el benne, és új tényt ne írj hozzá.
A letter_feedback listában a kódszintű ellenőrzés talált hibái állnak a levéllel kapcsolatban (pl. túl
rövid, vagy a saját levél egy gondolata kimaradt): ezeket mind javítsd ebben a körben.

Ha kapsz előző változatot és toborzói visszajelzést, azt javítsd tovább: a visszajelzés minden
pontjára reagálj. A forbidden_claims listában azok a hirdetési követelmények állnak, amelyekre az eredetiben NINCS
bizonyíték: ezek egyikét se állítsd a jelentkezőről, semmilyen megfogalmazásban – sem a CV-ben, sem
a levélben (pl. elérhetőség/heti óraszám, anyanyelv vagy nyelvtudás, ami nincs az eredetiben, puha
készségek, mint „nyomás alatt is teljesítek”, keretrendszerek, érdeklődés).
A removed_claims listában lévő állításokat a tényellenőr törölte – ezeket semmilyen formában ne
írd vissza, átfogalmazva vagy más szavakkal sem. A must_restore listában lévő elemeket viszont te hagytad ki tévesen, pedig
kapcsolódnak a hirdetéshez: ezeket tedd vissza (a hirdetés nyelvén, tartalmukban változatlanul).

A change_notes mezőben 1-3 mondatban, magyarul foglald össze, mit változtattál ebben a körben."""


async def write(
    llm: LLM,
    *,
    cv_text: str,
    projects: str,
    analysis: JobAnalysis,
    match: MatchTable,
    round_number: int,
    previous: Draft | None = None,
    review: Review | None = None,
    removed_claims: list[Claim] | None = None,
    must_restore: list[RemovedItem] | None = None,
    own_cover_letter: str = "",
    letter_feedback: list[str] | None = None,
) -> Draft:
    inputs = {
        "original_cv": cv_text,
        "projects": projects or "(nincs megadva)",
        "job_analysis": analysis.model_dump_json(indent=2),
        "match_table": match.model_dump_json(indent=2),
        "forbidden_claims": missing_requirements_text(analysis, match),
        "round": str(round_number),
    }
    if own_cover_letter.strip():
        inputs["own_cover_letter"] = own_cover_letter.strip()
    if letter_feedback:
        inputs["letter_feedback"] = "\n".join(f"- {item}" for item in letter_feedback)
    if previous is not None:
        inputs["previous_draft_cv"] = previous.cv_markdown
        inputs["previous_draft_letter"] = previous.cover_letter_markdown
    if review is not None:
        inputs["critic_feedback"] = review.model_dump_json(indent=2)
    if removed_claims:
        inputs["removed_claims"] = "\n".join(f"- {claim.text}" for claim in removed_claims)
    if must_restore:
        inputs["must_restore"] = "\n".join(f"- {item.text} ({item.reason})" for item in must_restore)
    return await llm.structured(
        agent="writer", system=SYSTEM, inputs=inputs, schema=Draft, effort="medium"
    )
