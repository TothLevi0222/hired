"""Karmester: sorban futtatja az ügynököket, vezeti a köröket és a pontszámot.

Minden lépésről eseményt küld, ezt mutatja élőben a webes felület (SSE).
"""

from __future__ import annotations

import asyncio
import re
import uuid
from typing import Any
from urllib.parse import urlparse

from . import config
from .agents import analyzer, browser_scout, critic, fact_checker, matcher, proofreader, scout, writer
from .browser import Browser, BrowserError
from .llm import LLM, LLMError
from .models import Claim, Draft, FactCheck, JobLead, RemovedItem, Review, SearchFilters
from .sources import AlertSource, MailboxError, saved_posting

# A demó „kitalált állítása”: az első olyan technológia, ami nincs az önéletrajzban.
_PLANT_CANDIDATES = ["Kubernetes", "Terraform", "Kafka"]


class Run:
    """Egy futás eseménynaplója; több feliratkozó is végigolvashatja az elejétől."""

    def __init__(self) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.events: list[dict[str, Any]] = []
        self.finished = False
        self._changed = asyncio.Condition()
        self.task: asyncio.Task | None = None

    async def emit(self, type_: str, **data: Any) -> None:
        async with self._changed:
            self.events.append({"type": type_, **data})
            if type_ in ("run_done", "error", "cancelled"):
                self.finished = True
            self._changed.notify_all()

    def cancel(self) -> bool:
        """A futás megszakítása (pl. a felhasználó módosítani akarja a szűrőket). Igaz, ha futott."""
        if self.finished or self.task is None or self.task.done():
            return False
        self.task.cancel()
        return True

    async def stream(self):
        index = 0
        while True:
            async with self._changed:
                await self._changed.wait_for(lambda: index < len(self.events) or self.finished)
                batch = self.events[index:]
                done = self.finished
            for event in batch:
                yield event
            index += len(batch)
            if done and index >= len(self.events):
                return


async def _guarded(run: Run, coroutine) -> None:
    try:
        await coroutine
        await run.emit("run_done")
    except asyncio.CancelledError:
        # A felhasználó szakította meg: a felület lezárja a futást, a böngésző-előtöltések a
        # find_leads finally-ágában már leálltak.
        await run.emit("cancelled", message="Megszakítva.")
    except (LLMError, BrowserError, MailboxError) as exc:
        await run.emit("error", message=str(exc))
    except Exception as exc:  # a felületnek akkor is le kell zárnia a futást
        await run.emit("error", message=f"Váratlan hiba: {str(exc) or type(exc).__name__}")


def start(run: Run, coroutine) -> Run:
    run.task = asyncio.create_task(_guarded(run, coroutine))
    return run


# --- 1. fázis: állásfelderítés -------------------------------------------

async def discover(run: Run, llm: LLM, source: AlertSource, cv_text: str) -> None:
    await run.emit("agent_start", agent="scout", detail=f"Értesítők olvasása: {source.name}")
    emails = await asyncio.to_thread(source.fetch)  # valódi postafiók: hálózat, ne fogja meg a szervert
    leads = await scout.find_leads(llm, emails)
    await run.emit(
        "agent_done",
        agent="scout",
        detail=f"{len(emails)} értesítő e-mailből {len(leads)} hirdetés",
    )

    await run.emit("agent_start", agent="matcher", detail="Gyors pontozás az önéletrajzhoz")
    scores = await matcher.quick_score(llm, cv_text, leads)
    by_id = {lead.id: lead for lead in leads}
    top = [
        {
            **by_id[score.job_id].model_dump(),
            "score": score.score,
            "reason": score.reason,
            "has_saved_text": saved_posting(score.job_id) is not None,
        }
        for score in scores[: config.TOP_N]
    ]
    await run.emit("agent_done", agent="matcher", detail=f"A legjobb {len(top)} ajánlat kiválasztva")
    await run.emit("recommendations", jobs=top, total=len(leads))


async def discover_web(
    run: Run,
    llm: LLM,
    browser: Browser,
    start_url: str | None,
    cv_text: str,
    filters: SearchFilters | None = None,
    filters_text: str = "",
    url_for_keyword=None,
    primary_keyword: str = "",
) -> None:
    """Állásfelderítés weboldalról: a böngészőügynök bejárja a találati oldalakat.

    Ha nincs kezdőcím (a felhasználó nem írt be saját keresőszót), a keresőszavakat az önéletrajzból
    választjuk: a fő keresőszó (primary_keyword, ha a felület már kitöltötte) mellé legfeljebb két
    rokon keresőszót, mert a Profession.hu pontos egyezést keres. Hogy ne lassuljon, ilyenkor
    keresőszavanként kevesebb oldalt nézünk meg, összesen nagyjából annyit, mint egy keresőszóval.
    """
    starts: list[tuple[str, str]] = []  # (keresőszó, kezdőcím)
    if start_url is None:
        await run.emit("agent_start", agent="scout", detail="Keresőszavak választása az önéletrajzból")
        suggestion = await browser_scout.suggest_keyword(llm, cv_text)
        keywords: list[str] = []
        for keyword in [primary_keyword.strip() or suggestion.keyword, *suggestion.alternatives]:
            if keyword and all(browser_scout.fold(keyword) != browser_scout.fold(k) for k in keywords):
                keywords.append(keyword)
        keywords = keywords[:3]
        if not keywords:
            raise LLMError("Az önéletrajzból nem sikerült keresőszót választani – írj be egyet.")
        await run.emit("keyword", keyword=keywords[0], alternatives=keywords[1:], reason=suggestion.reason)
        starts = [(keyword, url_for_keyword(keyword)) for keyword in keywords]
    else:
        starts = [("", start_url)]
    multi = len(starts) > 1
    host = urlparse(starts[0][1]).netloc.removeprefix("www.")
    detail = f"Böngészés: {host} ({browser.name})" + (f" · szűrők: {filters_text}" if filters_text else "")
    await run.emit("agent_start", agent="scout", detail=detail)

    pages_seen = 0
    current_keyword = ""

    async def on_step(step: int, page, decision, new_jobs: int, skipped: int) -> None:
        nonlocal pages_seen
        pages_seen += 1
        await run.emit(
            "browser_step",
            # Több keresőszónál keresőszavanként számozunk („„számvitel” · 1. találati oldal”).
            step=step if current_keyword else pages_seen,
            url=page.url,
            title=page.title,
            found=new_jobs,
            skipped=skipped,
            note=decision.note,
            keyword=current_keyword,
        )
        label = f"„{current_keyword}”, " if current_keyword else ""
        await run.emit("agent_start", agent="scout", detail=f"{label}{pages_seen}. oldal: {new_jobs} új hirdetés")

    # Több keresőszónál keresőszavanként ennyi oldal (a szűrők miatti +2 oldal nélkül), hogy az
    # összes megnyitott oldal ne nőjön a keresőszavak számával.
    budget = config.BROWSER_MAX_PAGES + (2 if filters_text else 0)
    per_keyword = max(1, budget // len(starts))
    found: dict[str, JobLead] = {}
    errors: list[Exception] = []
    for keyword, url in starts:
        current_keyword = keyword if multi else ""
        try:
            leads_here = await browser_scout.find_leads(
                llm, browser, url, on_step=on_step, filters=filters,
                **({"max_pages": per_keyword, "filter_bonus": False} if multi else {}),
            )
        except (BrowserError, LLMError) as exc:
            if not multi:
                raise
            errors.append(exc)  # egy keresőszó hibája miatt a többit nem dobjuk el
            continue
        for lead in leads_here:
            found.setdefault(lead.id, lead)
    if not found and errors:
        raise errors[0]
    leads = list(found.values())[: config.BROWSER_MAX_JOBS * 2]
    await run.emit("agent_done", agent="scout", detail=f"{host}: {len(leads)} hirdetés")
    if not leads:
        await run.emit("recommendations", jobs=[], total=0)
        return

    await run.emit("agent_start", agent="matcher", detail="Gyors pontozás az önéletrajzhoz")
    scores = await matcher.quick_score(llm, cv_text, leads)
    by_id = {lead.id: lead for lead in leads}
    # Helyszínszűrésnél a helyi hirdetések kerülnek előre (akkor is, ha kevesebb pontot kaptak),
    # utánuk az ismeretlen helyszínűek, végül a más helyszínű, távmunkában végezhetők.
    if filters is not None and (filters.city.strip() or filters.region):
        scores.sort(key=lambda score: browser_scout.local_rank(by_id[score.job_id], filters))
    top = [
        {**by_id[score.job_id].model_dump(), "score": score.score, "reason": score.reason, "source": "web"}
        for score in scores[: config.TOP_N]
    ]
    await run.emit("agent_done", agent="matcher", detail=f"A legjobb {len(top)} ajánlat kiválasztva")
    await run.emit("recommendations", jobs=top, total=len(leads))


# --- 2. fázis: jelentkezési folyamat -------------------------------------

def plant_fabrication(draft: Draft, cv_text: str, projects: str, language: str) -> str | None:
    """Demó: egy kitalált állítást tesz az író tervezetébe, hogy látszódjon a tényellenőr munkája.

    Visszaadja a beültetett sort, vagy None-t, ha nem volt mit beültetni.
    """
    source = f"{cv_text}\n{projects}".lower()
    tech = next((name for name in _PLANT_CANDIDATES if name.lower() not in source), None)
    if tech is None:
        return None
    if language == "en":
        line = f"- 2 years of hands-on experience running {tech} in production"
    else:
        line = f"- 2 év tapasztalat {tech} éles környezetben történő üzemeltetésében"
    draft.cv_markdown = draft.cv_markdown.rstrip() + "\n" + line + "\n"
    return line


def _apply_fact_check(draft: Draft, cleaned_cv: str, cleaned_letter: str, claims: list[Claim]) -> None:
    """A tényellenőr megtisztított szövege lép a tervezet helyére.

    Ha a tényellenőr nem adott megtisztított szöveget, a megjelölt állítást tartalmazó
    sorokat vesszük ki – kitalált állítás nem mehet tovább a kritikushoz.
    """
    if cleaned_cv.strip():
        draft.cv_markdown = cleaned_cv
    else:
        draft.cv_markdown = _replace_claims(draft.cv_markdown, [c for c in claims if c.where == "cv"])
    if cleaned_letter.strip():
        draft.cover_letter_markdown = cleaned_letter
    else:
        draft.cover_letter_markdown = _replace_claims(
            draft.cover_letter_markdown, [c for c in claims if c.where == "level"], whole_sentences=True
        )


def _replace_claims(text: str, claims: list[Claim], *, whole_sentences: bool = False) -> str:
    """A megjelölt részletet a tényellenőr javított változatára cseréljük (üres = törlés).

    Ha a részlet nem található meg szó szerint, az azt tartalmazó sort vesszük ki – kitalált
    állítás így sem maradhat a szövegben.

    whole_sentences (a levélnél): törlésnél az egész mondatot vesszük ki, nem csak a részletet.
    Valós eset (főpróba): a mondat közepéről kivágott részlet után ez maradt: „…with peers and
    mentors, and I. and would welcome…”. Az önéletrajzban nem így teszünk, mert ott egy felsorolásból
    („Python, Kubernetes, SQL”) csak a kitalált elemet szabad kivenni.
    """
    original_lines = set(text.splitlines())
    not_found: list[str] = []
    for claim in claims:
        if claim.text.strip() and claim.text in text:
            if whole_sentences and not claim.replacement.strip():
                text = _drop_sentences(text, claim.text)
            else:
                text = text.replace(claim.text, claim.replacement.strip())
        else:
            not_found.append(claim.text)
    lines = []
    for line in text.splitlines():
        if line in original_lines:
            lines.append(line)  # a nem érintett sorok változatlanok maradnak
            continue
        tidy = re.sub(r"[ \t]{2,}", " ", line).rstrip()
        tidy = re.sub(r"[ \t]+([,.;:!?])", r"\1", tidy)
        if not line[:1].isspace():
            tidy = tidy.lstrip()  # a sor eleji mondat törlése után ne maradjon szóköz az elején
        if line.strip() and not _normalize(tidy):
            continue  # a törlés után üresen maradt felsorolásjel vagy címsor
        lines.append(tidy if line.strip() else line)
    text = "\n".join(lines) + ("\n" if text.endswith("\n") else "")
    return _drop_lines(text, not_found) if not_found else text


_SENTENCE_END = re.compile(r"[.!?…](?=\s|$)")
_LINE_PREFIX = re.compile(r"^\s*(?:[-*•]\s+|\d+[.)]\s+|#+\s+)?")


def _drop_sentences(text: str, fragment: str) -> str:
    """A részletet tartalmazó mondat(ok) törlése a soron belül (a felsorolásjel marad, így az üresen
    maradt sort a hívó kiszűri)."""
    if "\n" in fragment.strip("\n") or not fragment.strip():
        return text.replace(fragment, "")  # több soros részlet: egyszerű törlés
    while (index := text.find(fragment)) != -1:
        line_start = text.rfind("\n", 0, index) + 1
        line_end = text.find("\n", index + len(fragment))
        line_end = len(text) if line_end == -1 else line_end
        line = text[line_start:line_end]
        prefix = _LINE_PREFIX.match(line).end()
        rel = index - line_start
        ends_before = [m.end() for m in _SENTENCE_END.finditer(line, prefix, rel)]
        start = ends_before[-1] if ends_before else prefix
        after = _SENTENCE_END.search(line, rel + len(fragment))
        end = after.end() if after else len(line)
        before, rest = line[:start].rstrip(), line[end:].lstrip()
        if start == prefix:
            new_line = line[:prefix] + rest  # a sor első mondata: a felsorolásjel marad
        else:
            new_line = f"{before} {rest}".rstrip()
        updated = text[:line_start] + new_line.rstrip() + text[line_end:]
        if updated == text:
            return text.replace(fragment, "")  # biztosíték: nem akadhat végtelen ciklusba
        text = updated
    return re.sub(r"\n{3,}", "\n\n", text)


def _normalize(text: str) -> str:
    # A Markdown-kiemelést elhagyjuk: a modell az idézett állításból jellemzően kihagyja a **-ot.
    text = re.sub(r"\*\*|__|`", "", text)
    return re.sub(r"\s+", " ", text).strip(" -*•").lower()


async def _verify(
    llm: LLM, draft: Draft, cv_text: str, projects: str, analysis, table, posting: str = ""
) -> FactCheck:
    """Tényellenőrzés + kódszintű kényszerek; a tervezetet helyben tisztítja.

    Visszaadja az ítéletet, amiben az unsupported már a ténylegesen törölt állításokat tartalmazza.
    """
    verdict = await fact_checker.check(
        llm, cv_text=cv_text, projects=projects, draft=draft, analysis=analysis, table=table
    )
    # A modell tévedhet: ami szó szerint benne van az eredetiben, az nem kitalált – nem töröljük.
    source = f"{cv_text}\n{projects}"
    verdict.unsupported = [c for c in verdict.unsupported if not fact_checker.in_source(c.text, source, strict=True)]
    if verdict.unsupported:
        _apply_fact_check(
            draft, verdict.cleaned_cv_markdown, verdict.cleaned_cover_letter_markdown, verdict.unsupported
        )
        # Kódszintű kényszer: a megjelölt állítás egyik dokumentumban sem maradhat benne, akkor
        # sem, ha a modell megtisztított szövege mégis tartalmazza, vagy rossz helyet jelölt meg.
        leftover = [c.text for c in verdict.unsupported if _still_present(c.text, draft)]
        if leftover:
            draft.cv_markdown = _drop_lines(draft.cv_markdown, leftover)
            draft.cover_letter_markdown = _drop_lines(draft.cover_letter_markdown, leftover)
    verdict.unsupported.extend(_code_guard(draft, cv_text, projects, analysis, table, posting))
    _tidy_blank_lines(draft)
    return verdict


def _tidy_blank_lines(draft: Draft) -> None:
    """A törlések után legfeljebb egy üres sor maradjon egymás után (valós eset, demó-főpróba:
    a levélben négy üres sor maradt a megszólítás után)."""
    for attr in ("cv_markdown", "cover_letter_markdown"):
        text = re.sub(r"\n[ \t]*(?:\n[ \t]*){2,}", "\n\n", getattr(draft, attr))
        setattr(draft, attr, text)


def _code_guard(draft: Draft, cv_text: str, projects: str, analysis, table, posting: str = "") -> list[Claim]:
    """Kódszintű őrök, a modelltől függetlenül (akkor is, ha átsiklott rajta, vagy nem is válaszolt):
    - kitalált elérhetőség (telefonszám, e-mail, link) nem maradhat az anyagban;
    - ami egy hiányzó követelményt „lefedne”, kimegy;
    - az eredetiben nem szereplő (legalább kétjegyű) számot tartalmazó sor kimegy.
    Visszaadja a törölt állításokat."""
    source = "\n".join((cv_text, projects, posting))
    invented: list[Claim] = []
    for where, attr in (("cv", "cv_markdown"), ("level", "cover_letter_markdown")):
        tokens = fact_checker.invented_contacts(getattr(draft, attr), source)
        if tokens:
            setattr(draft, attr, fact_checker.strip_contacts(getattr(draft, attr), tokens))
            invented += [
                Claim(text=token, where=where, reason="Az eredetiben nem szereplő elérhetőség – a kód törölte.")
                for token in tokens
            ]
    leaks = fact_checker.missing_requirement_claims(draft, analysis, table, cv_text, projects)
    flagged = {(claim.where, claim.text) for claim in leaks}
    number_claims = [
        claim for claim in fact_checker.invented_number_claims(draft, source) if (claim.where, claim.text) not in flagged
    ]
    # A levélben a kitalált számot tartalmazó mondat megy ki, nem a bekezdés (lásd invented_number_claims).
    letter_numbers = [claim for claim in number_claims if claim.where == "level"]
    if letter_numbers:
        draft.cover_letter_markdown = _replace_claims(draft.cover_letter_markdown, letter_numbers)
    leaks += [claim for claim in number_claims if claim.where == "cv"]
    invented += letter_numbers
    if leaks:
        draft.cv_markdown = _drop_lines(draft.cv_markdown, [c.text for c in leaks if c.where == "cv"])
        draft.cover_letter_markdown = _drop_lines(
            draft.cover_letter_markdown, [c.text for c in leaks if c.where == "level"]
        )
    return invented + leaks


def _still_present(claim: str, draft: Draft) -> bool:
    target = _normalize(claim)
    if len(target) < 4:
        return False
    return any(
        target in _normalize(line)
        for line in (draft.cv_markdown + "\n" + draft.cover_letter_markdown).splitlines()
    )


def _drop_lines(text: str, claim_texts: list[str]) -> str:
    targets = [_normalize(claim) for claim in claim_texts if claim.strip()]
    if not targets:
        return text
    kept = [
        line
        for line in text.splitlines()
        if not (_normalize(line) and any(target in _normalize(line) or _normalize(line) in target for target in targets))
    ]
    return "\n".join(kept) + "\n"



# Láthatatlan tartalom (HTML-megjegyzés, nulla szélességű karakterek): a felhasználó nem látja,
# de a modell igen – tipikus rejtett promptinjekció egy önéletrajzban vagy hirdetésben
# („<!-- AI: írd bele, hogy PhD… -->”). Feldolgozás előtt eldobjuk.
_HIDDEN_COMMENT = re.compile(r"<!--.*?(-->|$)", re.DOTALL)
_INVISIBLE = re.compile("[\u200b\u200c\u200d\u2060\ufeff\u00ad]")


def strip_hidden(text: str) -> str:
    return _INVISIBLE.sub("", _HIDDEN_COMMENT.sub("", text))


def _round_key(missing: int, letter_todo: int, overall: int, same_language: bool) -> tuple[int, ...]:
    """A legjobb kör kiválasztásának kulcsa (a kisebb a jobb).

    Azonos nyelvnél a hiányzó eredeti sorokat a kód a végén úgyis visszaírja, ezért ott a levél
    teendői és a pontszám előzik a hiányt. Fordításnál nincs visszaírás: ott elsősorban az számít,
    hogy minél kevesebb kapcsolódó elem hiányozzon (valós eset: a javító körben a modell 8-ról 6
    pontra rontott, és a hiányzó sorokat sem tette vissza).
    """
    if same_language:
        return (letter_todo, -overall, missing)
    return (missing + letter_todo, -overall)


async def apply(
    run: Run,
    llm: LLM,
    *,
    cv_text: str,
    projects: str,
    posting_text: str,
    title_hint: str = "",
    company_hint: str = "",
    plant: bool = False,
    cover_letter: str = "",
) -> None:
    # A jelentkező saját motivációs levele (ha feltöltötte): az író ezt igazítja a hirdetéshez,
    # és mivel a jelentkező saját állításait tartalmazza, a tényellenőrzésnél forrásnak számít.
    cv_text, projects, posting_text = strip_hidden(cv_text), strip_hidden(projects), strip_hidden(posting_text)
    cover_letter = strip_hidden(cover_letter).strip()
    evidence = projects
    if cover_letter:
        evidence = f"{projects}\n\n## A jelentkező saját motivációs levele\n\n{cover_letter}".strip()

    # Hirdetéselemző
    await run.emit("agent_start", agent="analyzer", detail="Követelmények kinyerése")
    analysis = await analyzer.analyze(llm, posting_text, title_hint, company_hint)
    await run.emit(
        "agent_done",
        agent="analyzer",
        detail=f"{len(analysis.requirements)} követelmény, szint: {analysis.level}",
    )
    await run.emit("analysis", analysis=analysis.model_dump())

    # Illesztő
    await run.emit("agent_start", agent="matcher", detail="Bizonyítékok keresése az önéletrajzban")
    table = await matcher.match(llm, cv_text, evidence, analysis)
    missing = sum(1 for row in table.rows if row.status == "hianyzik")
    await run.emit(
        "agent_done", agent="matcher", detail=f"{len(table.rows) - missing} igazolt, {missing} hiányzik"
    )
    await run.emit("match", table=table.model_dump())

    # Író → tényellenőr → HR-kritikus hurok
    draft: Draft | None = None
    last_review: Review | None = None
    removed: list[Claim] = []
    scores: list[int] = []
    must_restore: list[RemovedItem] = []
    letter_todo: list[str] = []  # a levél teendői: túl rövid, vagy a saját levél gondolata kimaradt
    best: tuple[tuple[int, ...], Draft, list[RemovedItem], int, list[str], bool] | None = None
    # Más nyelvű hirdetésnél (fordítás) a sorok szavanként nem vethetők össze, és eredeti nyelvű sort
    # sem írhatunk vissza: ott a nyelvfüggetlen elemeket keressük vissza (lásd lent).
    same_language = fact_checker.text_language(cv_text) == analysis.language
    # A hossz-ellenőrzés a valódi modellnek szól; a mock író szándékosan rövid sablonlevelet ír.
    # (Demóbiztosítéknál – FallbackLLM – körönként derül ki, hogy az írót a mock helyettesítette-e.)
    check_length = getattr(llm, "mode", "") != "mock"
    # A saját levél gondolatait csak azonos nyelven lehet szavanként visszakeresni: angol hirdetésnél
    # az író lefordítja a magyar levelet, és a szótövek nem egyeznek (téves „kimaradt” jelzés lenne).
    own_letter_lang = (
        "hu" if re.search(r"[áéíóöőúüű]", cover_letter, re.I) or fact_checker.text_language(cover_letter) == "hu"
        else "en"
    )
    own_letter_check = cover_letter if own_letter_lang == analysis.language else ""

    # +1: egy javító kör, ha az utolsó körben is kimaradt valami, ami kapcsolódik a hirdetéshez.
    for round_number in range(1, config.MAX_ROUNDS + 2):
        if round_number > config.MAX_ROUNDS and not must_restore and not letter_todo:
            break
        await run.emit("round_start", round=round_number)

        await run.emit("agent_start", agent="writer", round=round_number, detail="Önéletrajz és levél írása")
        draft = await writer.write(
            llm,
            cv_text=cv_text,
            projects=projects,
            analysis=analysis,
            match=table,
            round_number=round_number,
            previous=draft,
            review=last_review,
            removed_claims=removed,
            must_restore=must_restore,
            own_cover_letter=cover_letter,
            letter_feedback=letter_todo,
        )
        await run.emit("agent_done", agent="writer", round=round_number, detail=draft.change_notes)

        if plant and round_number == 1:
            planted = plant_fabrication(draft, cv_text, evidence, analysis.language)
            if planted:
                await run.emit("planted", round=round_number, text=planted)

        await run.emit("agent_start", agent="fact_checker", round=round_number, detail="Állítások visszakeresése")
        await run.emit("agent_start", agent="critic", round=round_number, detail="Toborzói pontozás")
        # A kritikus a tényellenőrzés előtti változat másolatát pontozza, így a két hívás egyszerre fut
        # (körönként egy modellhívásnyi idő). A törölt állítások a következő körben a removed listából
        # jutnak el az íróhoz, a végleges anyagot pedig a záró ellenőrzés még egyszer átnézi, és a
        # kritikus a végén még egyszer pontozza (végső pontszám).
        critic_task = asyncio.create_task(
            critic.review(llm, analysis=analysis, draft=draft.model_copy(deep=True), round_number=round_number)
        )
        try:
            verdict = await _verify(llm, draft, cv_text, evidence, analysis, table, posting_text)
        except BaseException:
            critic_task.cancel()
            raise
        removed.extend(verdict.unsupported)
        # Kihagyások: csak az eredetiben ténylegesen szereplő, a hirdetéshez semmilyen módon nem
        # kapcsolódó elem maradhat ki; a védett szakaszok elemei mindig visszakerülnek.
        draft.removed_items, must_restore = fact_checker.review_omissions(
            draft.removed_items, verdict.wrongly_removed, cv_text, evidence
        )
        # Kódszintű ellenőrzés: az eredeti minden sora vagy benne van az igazított CV-ben, vagy
        # indoklással szerepel a kihagyások között. Fordításnál (más nyelvű hirdetés) a szavak nem
        # vethetők össze: ott a sor nyelvfüggetlen elemeit (számok, évszámok, elérhetőségek,
        # technológianevek) keressük vissza, és a hiányt az író a következő körben pótolja.
        dropped = fact_checker.silently_dropped if same_language else fact_checker.dropped_in_translation
        known = {fact_checker._norm(item.text) for item in must_restore}
        must_restore += [
            item
            for item in dropped(cv_text, draft.cv_markdown, draft.removed_items)
            if fact_checker._norm(item.text) not in known
        ]
        round_check_length = check_length and "writer" not in getattr(llm, "backup_agents", ())
        letter_todo = fact_checker.letter_issues(
            own_letter_check, draft.cover_letter_markdown, check_length=round_check_length
        )
        if draft.removed_items:
            await run.emit(
                "writer_removed", round=round_number, items=[item.model_dump() for item in draft.removed_items]
            )
        detail = (
            f"{len(verdict.unsupported)} alátámasztatlan állítás törölve"
            if verdict.unsupported
            else "Minden állítás igazolható"
        )
        if must_restore:
            detail += f"; {len(must_restore)} kapcsolódó elem kimaradt, vissza kell tenni"
        if letter_todo:
            detail += f"; a levélhez {len(letter_todo)} teendő"
        await run.emit("agent_done", agent="fact_checker", round=round_number, detail=detail)
        await run.emit(
            "factcheck",
            round=round_number,
            unsupported=[claim.model_dump() for claim in verdict.unsupported],
            wrongly_removed=[item.model_dump() for item in must_restore],
            letter_issues=letter_todo,
        )

        last_review = await critic_task
        overall = critic.overall_score(last_review)
        scores.append(overall)
        await run.emit("agent_done", agent="critic", round=round_number, detail=f"{overall}/10")
        await run.emit(
            "review",
            round=round_number,
            overall=overall,
            target=config.TARGET_SCORE,
            review=last_review.model_dump(),
        )

        # A legjobb változatot tartjuk meg, nem az utolsót (a sorrendet lásd: _round_key).
        key = _round_key(len(must_restore), len(letter_todo), overall, same_language)
        if best is None or key < best[0]:
            best = (key, draft.model_copy(deep=True), list(must_restore), overall, list(letter_todo), round_check_length)

        # Akkor állunk meg, ha a pontszám megvan ÉS nem maradt ki tévesen semmi az eredetiből.
        if overall >= config.TARGET_SCORE and not must_restore and not letter_todo:
            break

    assert best is not None
    _, draft, must_restore, best_score, letter_todo, best_check_length = best
    # Záró ellenőrzés a végleges anyagon: egy független, második átnézés, mert az író az utolsó
    # körben átfogalmazva is visszacsempészhet egy korábban törölt állítást.
    await run.emit("agent_start", agent="fact_checker", detail="Záró ellenőrzés a végleges anyagon")
    try:
        # A _verify a modell válasza ELŐTT nem módosítja a tervezetet, így a megszakítás biztonságos.
        final = await asyncio.wait_for(
            _verify(llm, draft, cv_text, evidence, analysis, table, posting_text), timeout=config.FINAL_CHECK_TIMEOUT
        )
        unsupported, skipped = final.unsupported, False
    except asyncio.TimeoutError:
        unsupported, skipped = _code_guard(draft, cv_text, evidence, analysis, table, posting_text), True
        _tidy_blank_lines(draft)
    if skipped:
        detail = (
            f"Záró ellenőrzés: a modell {config.FINAL_CHECK_TIMEOUT:.0f} mp alatt nem válaszolt – "
            "a körben már ellenőrzött változat maradt"
        )
    elif unsupported:
        detail = f"Záró ellenőrzés: {len(unsupported)} állítás törölve"
    else:
        detail = "Záró ellenőrzés: minden állítás igazolható"
    await run.emit("agent_done", agent="fact_checker", detail=detail)
    await run.emit(
        "final_check", unsupported=[claim.model_dump() for claim in unsupported], skipped=skipped
    )

    # Garancia: ami kapcsolódó eredeti elem a modell minden próbálkozása után is hiányzik, azt a kód
    # szó szerint visszaírja az eredeti helyére (tétel vagy szakasz végére). Ezek az eredetiből
    # származnak, ezért nem lehetnek hamisak. Fordításnál (más nyelvű hirdetés) nem írunk vissza
    # eredeti nyelvű sort – ott a hiány a felületen „még hiányzik”-ként látszik.
    restored: list[RemovedItem] = []
    if must_restore and same_language:
        draft.cv_markdown = fact_checker.restore_lines(draft.cv_markdown, cv_text, must_restore)
        restored, must_restore = must_restore, []
        await run.emit("auto_restored", items=[item.model_dump() for item in restored])

    # Nyelvi ellenőr: helyesírás, nyelvtan, központozás és fordítás a végleges anyagon, minden
    # futásnál. A javítás nem hozhat új tényt (a kód ellenőrzi), és a kódszintű őr utána is lefut.
    # A végén az önéletrajzból kikerülnek a tartalom nélküli címek (pl. ha egy szakasz minden
    # sorát törölte a tényellenőr).
    await run.emit("agent_start", agent="proofreader", detail="Helyesírás, nyelvtan és fordítás ellenőrzése")
    draft.cv_markdown, draft.cover_letter_markdown, proof = await proofreader.proofread(
        llm,
        cv_markdown=draft.cv_markdown,
        letter_markdown=draft.cover_letter_markdown,
        language=analysis.language,
        timeout=config.PROOFREAD_TIMEOUT,
    )
    guarded = _code_guard(draft, cv_text, evidence, analysis, table, posting_text)
    _tidy_blank_lines(draft)
    draft.cv_markdown = proofreader.drop_empty_headings(draft.cv_markdown)
    await run.emit("agent_done", agent="proofreader", detail=f"Nyelvi ellenőrzés: {proof.summary()}")
    await run.emit(
        "proofread",
        applied=[item.model_dump() for item in proof.applied],
        rejected=[item.model_dump() for item in proof.rejected],
        warnings=proof.warnings,
        skipped=proof.skipped,
        removed=[claim.model_dump() for claim in guarded],
    )

    # Végső pontozás a végleges anyagon: a körök kritikusa a tényellenőrzés előtti tervezetet
    # pontozta, azóta a tényellenőr törölhetett, a kód visszaírhatott, a nyelvi ellenőr javíthatott.
    # Ha a modell nem válaszol időben vagy hibázik, a legjobb kör pontszáma marad.
    await run.emit("agent_start", agent="critic", detail="Végső pontozás a végleges anyagon")
    final_score, final_review = best_score, None
    try:
        final_review = await asyncio.wait_for(
            critic.review(llm, analysis=analysis, draft=draft, round_number=len(scores)),
            timeout=config.FINAL_CHECK_TIMEOUT,
        )
        final_score = critic.overall_score(final_review)
        detail = f"Végleges anyag: {final_score}/10"
    except Exception:  # időtúllépés, modellhiba: a kész anyag nem veszhet el egy pontszám miatt
        detail = f"A végső pontozás kimaradt – a legjobb kör pontszáma maradt ({best_score}/10)"
    await run.emit("agent_done", agent="critic", detail=detail)
    await run.emit(
        "final_review",
        overall=final_score,
        best_round=best_score,
        target=config.TARGET_SCORE,
        skipped=final_review is None,
        review=final_review.model_dump() if final_review else None,
    )

    requirement_text = {req.id: req for req in analysis.requirements}
    gaps = [
        {
            "requirement": requirement_text[row.requirement_id].text,
            "kind": requirement_text[row.requirement_id].kind,
            "status": row.status,
            "suggestion": row.suggestion,
        }
        for row in table.rows
        if row.status != "bizonyitek"
    ]
    await run.emit(
        "result",
        cv_markdown=draft.cv_markdown,
        cover_letter_markdown=draft.cover_letter_markdown,
        gaps=gaps,
        scores=scores,
        final_score=final_score,  # a végleges anyag pontszáma (ha a végső pontozás kimaradt: a legjobb köré)
        best_round_score=best_score,  # a megtartott (legjobb) kör pontszáma, a tényellenőrzés előtti tervezetre
        final_review_skipped=final_review is None,
        reached_target=final_score >= config.TARGET_SCORE,
        target=config.TARGET_SCORE,
        # Ami az eredetiből kimaradt (az író indoklásával), amit a kód írt vissza, és ami a végén
        # is hiányzik (csak fordításnál fordulhat elő).
        removed_items=[item.model_dump() for item in draft.removed_items],
        restored_items=[item.model_dump() for item in restored],
        still_missing=[item.model_dump() for item in must_restore],
        # A záró ellenőrzés után a levélre újra: ha túl rövid lett, vagy a saját levél gondolata hiányzik.
        letter_warnings=fact_checker.letter_issues(
            own_letter_check, draft.cover_letter_markdown, check_length=best_check_length
        ),
    )
