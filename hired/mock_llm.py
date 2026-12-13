"""Mock ügynökök: szabályalapú, API-kulcs nélkül futó helyettesítők.

NEM mesterséges intelligencia – kulcsszó-egyeztetéssel és sablonokkal dolgozik, hogy
a karmestert és a felületet modellhívás (és költség) nélkül lehessen fejleszteni és
tesztelni, illetve legyen tartalék, ha a demón nincs hálózat. A kritikus pontszáma
itt is számolt érték: a tervezet mérhető jellemzőiből (kulcsszavak, számok, a levél
személyre szabottsága stb.) áll össze – mechanikus mérés, nem toborzói ítélet.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import TypeVar

from pydantic import BaseModel

from . import config
from .llm import LLMError
from .models import (
    BrowsedJob,
    BrowseStep,
    Claim,
    CvChatModelTurn,
    CvChatTurn,
    PostingPage,
    CriterionScore,
    Draft,
    FactCheck,
    JobAnalysis,
    JobLead,
    JobLeadList,
    MatchRow,
    MatchTable,
    QuickScore,
    QuickScoreList,
    Requirement,
    Review,
    SearchKeyword,
)

T = TypeVar("T", bound=BaseModel)

TECH = [
    "Python", "Java", "Kotlin", "JavaScript", "TypeScript", "React", "Angular", "Vue", "HTML", "CSS",
    "SQL", "PostgreSQL", "MySQL", "MongoDB", "Redis", "Docker", "Kubernetes", "Terraform", "Kafka",
    "AWS", "Azure", "GCP", "Git", "Linux", "CI/CD", "REST API", "FastAPI", "Django", "Flask",
    "Spring", "Node.js", "C#", "C++", "pandas", "Excel", "Power BI", "Figma", "Jest", "pytest",
    "Scrum", "GraphQL",
]
# Ezek köznapi szavak is („spring 2025”, „I excel at…”, „react quickly”): csak a pontos írásmód számít.
_CASE_SENSITIVE = {"Spring", "React", "Excel", "Flask", "Jest", "Angular", "Vue", "Kafka", "Azure", "Scrum", "Git"}
_TECH_PATTERNS = {
    name: re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", 0 if name in _CASE_SENSITIVE else re.IGNORECASE)
    for name in TECH
}

_MUST_HEADING = re.compile(r"elvárás|követelmény|amit kérünk|requirement|must.have|what you bring|you have", re.I)
_NICE_HEADING = re.compile(r"előny|plusz|nice.to.have|bonus|preferred", re.I)
_BULLET = re.compile(r"^\s*[-*•]\s+(.*\S)\s*$")
_HU_HINT = re.compile(r"[áéíóöőúüű]|\b(és|vagy|hogy|mi|mit|aki)\b", re.I)


def tech_in(text: str) -> list[str]:
    return [name for name, pattern in _TECH_PATTERNS.items() if pattern.search(text)]


def _stems(text: str) -> set[str]:
    return {word[:5] for word in re.findall(r"\w{5,}", text.lower())}


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def _plain_title(title: str) -> str:
    """A pozíció neve a zárójeles kiegészítés nélkül („… (Python, AWS)” → „…”)."""
    return re.sub(r"\s*\(.*?\)", "", title).strip() or title


def _level_of(text: str) -> str:
    lowered = text.lower()
    if re.search(r"gyakornok|\bintern(ship)?\b|trainee", lowered):
        return "gyakornok"
    if re.search(r"senior|szenior|vezető fejlesztő|staff|principal|tech lead", lowered):
        return "senior"
    if re.search(r"junior|pályakezdő|entry.level", lowered):
        return "junior"
    return "medior"


# --- az egyes ügynökök helyettesítői --------------------------------------

_JOB_LINK = re.compile(r"https?://\S*linkedin\.com/(?:comm/)?jobs/view/\S+")


def _scout(inputs: dict[str, str]) -> JobLeadList:
    """Értesítő-levelek: cím / cég (· helyszín) / [helyszín] / link, üres sorral elválasztva.

    A demó-levelek „cég · helyszín” sort használnak; a valódi LinkedIn-értesítőkben a cég és a
    helyszín külön sorban áll, a link pedig linkedin.com/comm/jobs/view/… alakú.
    """
    jobs = []
    seen: set[str] = set()
    for block in re.split(r"\n\s*\n", inputs["emails"]):
        lines = _lines(block)
        index = next((i for i, line in enumerate(lines) if _JOB_LINK.search(line)), None)
        if index is None:
            continue
        url = _JOB_LINK.search(lines[index]).group(0).rstrip(">)].,")
        before = [line for line in lines[:index] if not line.lower().startswith(("feladó:", "tárgy:"))][-3:]
        if len(before) < 2:
            continue
        if "·" in before[-1]:
            company, _, location = before[-1].partition("·")
            title = before[-2]
        elif len(before) == 3:
            title, company, location = before
        else:
            title, company, location = before[0], before[1], ""
        key = url.split("?")[0]
        if key in seen:
            continue
        seen.add(key)
        jobs.append(JobLead(title=title.strip(), company=company.strip(), location=location.strip(), url=url))
    return JobLeadList(jobs=jobs)


def _matcher_quick(inputs: dict[str, str]) -> QuickScoreList:
    cv = inputs["original_cv"]
    cv_tech = set(tech_in(cv))
    cv_senior = _level_of(cv[:600]) == "senior"
    scores = []
    for lead in JobLeadList.model_validate_json(inputs["leads"]).jobs:
        shared = [name for name in tech_in(lead.title) if name in cv_tech]
        level = _level_of(lead.title)
        score = 40 + 20 * min(len(shared), 2)
        if level == "senior":
            fit = cv_senior
        elif level in ("gyakornok", "junior"):
            fit = not cv_senior
        else:
            fit = None
        score += 20 if fit else (-25 if fit is False else 0)
        keywords = ", ".join(shared) if shared else "nincs"
        level_note = (
            f"a szint ({level}) illik a profilhoz" if fit else
            f"a szint ({level}) nem illik a profilhoz" if fit is False else
            f"a szint ({level}) részben illik"
        )
        scores.append(
            QuickScore(job_id=lead.id, score=score, reason=f"Egyező kulcsszavak: {keywords}; {level_note}.")
        )
    return QuickScoreList(scores=scores)


_RENDERED_LINK = re.compile(r"^\[(\d+)\] (.*) -> (\S+)$")
_JOB_PATH = re.compile(
    r"/(allas|job|jobs|position|positions|career|careers|karrier|vacancies|openings)/[^/?#]+",
    re.IGNORECASE,
)
_JOB_HOSTS = re.compile(r"greenhouse\.io|lever\.co|workable\.com|smartrecruiters\.com|personio\.|teamtailor", re.I)
_NOT_A_JOB = re.compile(
    r"belép|regisztr|login|sign|hírlevél|newsletter|összes|all jobs|kategór|feladás|cookie|adatvédelem|"
    r"^\d+$|keresés|search",
    re.IGNORECASE,
)
_NEXT_PAGE = re.compile(r"^(következő|tovább|next|›|»|>)", re.IGNORECASE)


def _browser_scout(inputs: dict[str, str]) -> BrowseStep:
    """Mock böngészőügynök: a hirdetésnek tűnő linkeket veszi fel (URL-minta és linkszöveg alapján)."""
    jobs, next_index = [], 0
    for line in inputs["page"].splitlines():
        match = _RENDERED_LINK.match(line)
        if not match:
            continue
        index, text, href = int(match.group(1)), match.group(2).strip(), match.group(3)
        if _NEXT_PAGE.match(text) and not next_index:
            next_index = index
            continue
        looks_like_job = _JOB_PATH.search(href) or _JOB_HOSTS.search(href)
        if looks_like_job and 6 <= len(text) <= 120 and not _NOT_A_JOB.search(text):
            jobs.append(BrowsedJob(title=text, company="", location="", link_index=index))
    note = f"{len(jobs)} hirdetésnek tűnő link (URL-minta alapján, nem AI)."
    return BrowseStep(jobs=jobs, next_link_index=next_index, note=note)


# Ha az önéletrajzból nem derül ki a szakma, a bemutatkozás szavai alapján.
_KEYWORD_HINTS = [
    (re.compile(r"python", re.I), "python fejlesztő"),
    (re.compile(r"java\b|javascript|react|fejleszt|programoz|informatik", re.I), "junior fejlesztő"),
    (re.compile(r"ápol", re.I), "ápoló"),
    (re.compile(r"könyvel|számvitel", re.I), "könyvelő"),
    (re.compile(r"tanár|tanít", re.I), "tanár"),
    (re.compile(r"villany", re.I), "villanyszerelő"),
    (re.compile(r"mérnök", re.I), "mérnök"),
]


def _keyword(inputs: dict[str, str]) -> SearchKeyword:
    """Mock: a fejléc szakmája (a név alatti első sor), vagy az első munkahely pozíciója."""
    lines = [line.strip() for line in inputs["original_cv"].splitlines() if line.strip()]
    for line in lines[1:3]:
        first = line.lstrip("#*_ ").split("·")[0].strip(" *_")
        if first and not re.search(r"[@\d]|\.(hu|com)", first) and len(first.split()) <= 5 and len(line.split("·")) > 1:
            if first.lower() not in {"budapest", "szeged", "debrecen", "pécs", "győr"}:
                return SearchKeyword(keyword=first.lower(), reason="Az önéletrajz fejlécéből (mock, nem AI).")
    for line in lines:
        if line.startswith("### "):
            role = re.split(r"\s[–-]\s|,|\(", line[4:])[0].strip()
            if role:
                return SearchKeyword(keyword=role.lower(), reason="Az első munkahely pozíciójából (mock, nem AI).")
    text = inputs["original_cv"]
    for pattern, keyword in _KEYWORD_HINTS:
        if pattern.search(text):
            return SearchKeyword(keyword=keyword, reason="Az önéletrajz szavai alapján (mock, nem AI).")
    return SearchKeyword(keyword="", reason="")


def _posting_reader(inputs: dict[str, str]) -> PostingPage:
    """Mock: az oldal teljes látható szövege, tisztítás nélkül."""
    page = inputs["page"]
    title = next((line[len("Cím: "):] for line in page.splitlines() if line.startswith("Cím: ")), "")
    _, _, text = page.partition("## Szöveg\n")
    # A sütisáv és a menü jellemzően a hirdetés fő címsora (h1) előtt van – onnan indulunk.
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("# ")), 0)
    text = "\n".join(lines[start:])
    return PostingPage(is_job_posting=True, title=title, company="", location="", posting_markdown=text.strip())


def _analyzer(inputs: dict[str, str]) -> JobAnalysis:
    posting = inputs["job_posting"]
    hint = inputs.get("known_from_alert", "")
    title = re.search(r"Pozíció:\s*(.+)", hint)
    company = re.search(r"Cég:\s*(.+)", hint)
    lines = _lines(posting)
    heading = next((line.lstrip("# ").strip() for line in lines if line.startswith("#")), lines[0] if lines else "")
    company_line = re.search(r"^(?:Cég|Company):\s*(.+)$", posting, re.M)

    requirements: list[Requirement] = []
    section: str | None = None
    for line in posting.splitlines():
        bullet = _BULLET.match(line)
        if bullet and section:
            requirements.append(Requirement(text=bullet.group(1), kind=section))  # type: ignore[arg-type]
        elif line.strip() and not bullet:
            if _NICE_HEADING.search(line):
                section = "elony"
            elif _MUST_HEADING.search(line):
                section = "kotelezo"
            elif line.lstrip().startswith("#") or line.rstrip().endswith(":"):
                section = None

    final_title = (title.group(1).strip() if title and title.group(1).strip() else heading)
    return JobAnalysis(
        title=final_title,
        company=(company.group(1).strip() if company and company.group(1).strip()
                 else company_line.group(1).strip() if company_line else ""),
        level=_level_of(final_title + "\n" + posting[:400]),  # type: ignore[arg-type]
        language="hu" if len(_HU_HINT.findall(posting)) > 15 else "en",
        requirements=requirements,
        keywords=tech_in(posting),
    )


def _matcher(inputs: dict[str, str]) -> MatchTable:
    analysis = JobAnalysis.model_validate_json(inputs["job_analysis"])
    source_lines = _lines(inputs["original_cv"] + "\n" + inputs.get("projects", ""))
    rows = []
    for requirement in analysis.requirements:
        wanted = tech_in(requirement.text)
        if wanted:
            found = [name for name in wanted if any(_TECH_PATTERNS[name].search(line) for line in source_lines)]
            evidence = next(
                (line for line in source_lines if any(_TECH_PATTERNS[name].search(line) for name in found)), ""
            )
            # „A vagy B” típusú elvárásnál egy találat is elég.
            either = re.search(r"\bvagy\b|\bor\b|/", requirement.text, re.I) is not None
            status = (
                "bizonyitek" if found and (len(found) == len(wanted) or either)
                else "reszleges" if found else "hianyzik"
            )
        else:
            stems = _stems(requirement.text)
            best = max(source_lines, key=lambda line: len(stems & _stems(line)), default="")
            overlap = len(stems & _stems(best))
            status = "bizonyitek" if overlap >= 2 else "reszleges" if overlap == 1 else "hianyzik"
            evidence = best if overlap else ""
        evidence = evidence.replace("**", "").lstrip("-*•# ").strip()
        suggestion = {
            "bizonyitek": f"Emeld ki és tedd előre ezt a sort: „{evidence}”",
            "reszleges": f"Csak részben igazolt. Fejtsd ki konkrétabban: „{evidence}”",
            "hianyzik": "Nincs rá nyom az önéletrajzban. Ha van ilyen tapasztalatod, írd be a projektlistába; "
                        "ha nincs, ne állítsd – legfeljebb a tanulási szándékot említsd a levélben.",
        }[status]
        rows.append(
            MatchRow(requirement_id=requirement.id, status=status, evidence=evidence, suggestion=suggestion)  # type: ignore[arg-type]
        )
    ok = sum(1 for row in rows if row.status == "bizonyitek")
    missing = sum(1 for row in rows if row.status == "hianyzik")
    return MatchTable(
        rows=rows,
        summary=f"{len(rows)} követelményből {ok} igazolható az önéletrajzból, {missing} hiányzik.",
    )


def _writer(inputs: dict[str, str]) -> Draft:
    """Körről körre többet igazít: 1. alig, 2. összefoglaló + kiemelések + célzott levél, 3. finomítás."""
    cv = inputs["original_cv"].strip()
    analysis = JobAnalysis.model_validate_json(inputs["job_analysis"])
    table = MatchTable.model_validate_json(inputs["match_table"])
    round_number = int(inputs["round"])
    english = analysis.language == "en"
    title = _plain_title(analysis.title)

    cv_lines = cv.splitlines()
    name = cv_lines[0].lstrip("# ").strip() if cv_lines else ""
    body = "\n".join(cv_lines[1:]).strip()
    requirement_text = {req.id: req.text for req in analysis.requirements}
    proven = [row for row in table.rows if row.status == "bizonyitek" and row.evidence]
    cv_tech = set(tech_in(cv))
    shared = [keyword for keyword in analysis.keywords if keyword in cv_tech]

    parts = [f"# {name}"]
    # Nem IT-s hirdetésnél (ápoló, villanyszerelő…) a technológia-kulcsszavak listája üres lehet:
    # üres felsorolást és „Releváns ismereteim: .” mondatot nem írunk.
    if round_number >= 3 and shared:
        parts.append(("**Keywords:** " if english else "**Kulcsszavak:** ") + ", ".join(shared))
    if round_number >= 2:
        parts.append("## " + ("Summary" if english else "Szakmai összefoglaló"))
        if english:
            summary = f"Applying for the {title} role." + (f" Relevant skills: {', '.join(shared)}." if shared else "")
        else:
            summary = f"A(z) {title} pozícióra jelentkezem." + (f" Releváns ismereteim: {', '.join(shared)}." if shared else "")
        parts.append(summary)
        highlights = list(dict.fromkeys(row.evidence for row in proven))[:5]
        if highlights:
            parts.append("## " + ("Most relevant experience" if english else "A pozícióhoz leginkább illő tapasztalat"))
            parts.append("\n".join(f"- {line}" for line in highlights))
    parts.append(body)

    # A levélbe csak olyan elvárás kerül, aminek minden technológiája szerepel az önéletrajzban.
    citable = [row for row in proven if set(tech_in(requirement_text[row.requirement_id])) <= cv_tech]
    bullets = "\n".join(f"- {requirement_text[row.requirement_id]}: {row.evidence}" for row in citable[:4])
    company = analysis.company or ("your company" if english else "a cég")
    # A jelentkező saját levele: a megszólítás és az elköszönés nélküli bekezdéseit megtartjuk.
    own = _own_letter_body(inputs.get("own_cover_letter", ""))
    if english:
        greeting = f"Dear {company} team," if round_number >= 2 else "Dear Hiring Manager,"
        paragraphs = [greeting, f"I am writing to apply for the {title} position.", *own]
        if round_number >= 2:
            paragraphs.append(
                "Here is how my background matches what you are looking for:\n\n" + bullets
                if bullets else
                "My CV details the experience that relates to the requirements in your posting."
            )
        if round_number >= 3:
            paragraphs.append(
                f"What draws me to {company} is the chance to grow in this role; where I lack experience, "
                "I learn quickly and I am motivated to close the gap."
            )
        paragraphs.append("I would welcome the chance to discuss the role in an interview.")
        paragraphs.append(f"Kind regards,\n{name}")
    else:
        greeting = f"Tisztelt {company} csapata!" if round_number >= 2 else "Tisztelt Hölgyem/Uram!"
        paragraphs = [greeting, f"Érdeklődéssel olvastam a(z) {title} pozícióra szóló hirdetésüket.", *own]
        if round_number >= 2:
            paragraphs.append(
                "Az elvárásaik közül az alábbiakra tudok konkrét tapasztalatot felmutatni:\n\n" + bullets
                if bullets else
                "A hirdetés elvárásaihoz kapcsolódó tapasztalatomat az önéletrajzom részletezi."
            )
        if round_number >= 3:
            paragraphs.append(
                f"A(z) {company} csapatában azért szeretnék dolgozni, mert ebben a szerepben fejlődni tudok; "
                "ahol még nincs tapasztalatom, ott gyorsan és motiváltan tanulok."
            )
        paragraphs.append("Örömmel venném, ha egy személyes beszélgetésen részletesebben is bemutatkozhatnék.")
        paragraphs.append(f"Üdvözlettel,\n{name}")

    notes = {
        1: "Első változat: az eredeti önéletrajz szerkezete megmaradt, a levél még általános.",
        2: "A kritikus javaslatai alapján: összefoglaló a hirdetés kulcsszavaival, előre került a pozícióhoz "
           "leginkább illő tapasztalat, a levél a cégnek szól és az igazolt elvárásokra épül.",
    }.get(round_number, "Kulcsszósor került a legelejére, a levélbe pedig a motiváció és a tanulási szándék.")
    return Draft(
        cv_markdown="\n\n".join(parts) + "\n",
        cover_letter_markdown="\n\n".join(paragraphs) + "\n",
        change_notes=notes,
    )


_SALUTATION = re.compile(r"^(tisztelt|kedves|dear|hello|hi)\b", re.I)
_CLOSING = re.compile(r"^(üdvözlettel|tisztelettel|köszönettel|kind regards|best regards|sincerely|regards)", re.I)


def _own_letter_body(letter: str) -> list[str]:
    """A saját levél bekezdései megszólítás, elköszönés és aláírás nélkül."""
    paragraphs = [block.strip() for block in re.split(r"\n\s*\n", letter.strip()) if block.strip()]
    if paragraphs and _SALUTATION.match(paragraphs[0]) and len(paragraphs[0]) < 80:
        paragraphs = paragraphs[1:]
    for index, block in enumerate(paragraphs):
        if _CLOSING.match(block):
            return paragraphs[:index]
    return paragraphs


def _fact_checker(inputs: dict[str, str]) -> FactCheck:
    known = set(tech_in(inputs["original_cv"] + "\n" + inputs.get("projects", "")))
    claims: list[Claim] = []
    cleaned: dict[str, str] = {}
    for where, key in (("cv", "draft_cv"), ("level", "draft_letter")):
        kept = []
        for line in inputs[key].splitlines():
            unknown = [name for name in tech_in(line) if name not in known]
            if unknown:
                claims.append(
                    Claim(
                        text=line.strip().lstrip("-*• ").strip(),
                        where=where,  # type: ignore[arg-type]
                        reason=f"Az eredeti önéletrajzban nem szerepel: {', '.join(unknown)}.",
                    )
                )
            else:
                kept.append(line)
        cleaned[key] = "\n".join(kept) + "\n"
    if not claims:
        return FactCheck(unsupported=[], cleaned_cv_markdown="", cleaned_cover_letter_markdown="")
    return FactCheck(
        unsupported=claims,
        cleaned_cv_markdown=cleaned["draft_cv"],
        cleaned_cover_letter_markdown=cleaned["draft_letter"],
    )


# --- HR-kritikus: a pontszám a tervezet mérhető jellemzőiből jön ---------------

_YEAR = re.compile(r"\b(19|20)\d{2}\b")


def _count(pattern: str, lines: list[str]) -> int:
    return sum(1 for line in lines if re.search(pattern, line, re.IGNORECASE))


def _mentions(keyword: str, text: str) -> bool:
    pattern = _TECH_PATTERNS.get(keyword) or re.compile(re.escape(keyword), re.IGNORECASE)
    return pattern.search(text) is not None


def _features(analysis: JobAnalysis, cv: str, letter: str) -> dict[str, tuple[float, str]]:
    """Jellemzők 0–1 között, mindegyikhez egy mondat arról, mit mért a kritikus."""
    lines = _lines(cv)
    top = "\n".join(lines[:12])
    first_third = lines[: max(1, len(lines) // 3)]
    keywords = analysis.keywords or tech_in(cv)
    in_cv = [keyword for keyword in keywords if _mentions(keyword, cv)]
    in_top = [keyword for keyword in in_cv if _mentions(keyword, top)]
    total = max(1, len(keywords))

    musts = [req for req in analysis.requirements if req.kind == "kotelezo"] or analysis.requirements
    upfront = 0
    for requirement in musts:
        wanted = tech_in(requirement.text)
        if wanted:
            hit = any(_TECH_PATTERNS[name].search(line) for name in wanted for line in first_third)
        else:
            stems = _stems(requirement.text)
            hit = any(len(stems & _stems(line)) >= 2 for line in first_third)
        upfront += bool(hit)
    relevant = upfront / max(1, len(musts))

    numeric = sum(1 for line in lines if re.search(r"\d", _YEAR.sub("", line)))
    lead = _count(r"mentor|lead|vezet|team|csapat", lines)
    ownership = _count(r"own|design|architect|migrat|introduc|built|tervez|felel|bevezet", lines)
    independent = _count(r"\bén\b|önálló|saját|írtam|készítettem|terveztem|owned|built|developed|introduced", lines)
    studies = _count(r"projekt|project|tanulm|bsc|msc|egyetem|education|szakdolgozat|university", lines)

    words = len(cv.split())
    concise = max(0.0, min(1.0, (900 - words) / 550))
    letter_words = len(letter.split())
    company_named = bool(analysis.company) and analysis.company.lower() in letter.lower()
    title_named = bool(analysis.title) and _plain_title(analysis.title).lower() in letter.lower()
    letter_bullets = sum(1 for line in letter.splitlines() if _BULLET.match(line))
    motivated = re.search(r"tanul|fejlőd|motivál|learn|grow|motivat", letter, re.IGNORECASE) is not None

    return {
        "keywords": (
            0.5 * len(in_cv) / total + 0.5 * len(in_top) / total,
            f"A hirdetés {len(keywords)} kulcsszavából {len(in_cv)} szerepel az önéletrajzban, "
            f"ebből {len(in_top)} az első 12 sorban.",
        ),
        "relevant": (
            relevant,
            f"A {len(musts)} kötelező elvárásból {upfront} látszik az önéletrajz első harmadában.",
        ),
        "numbers": (min(1.0, numeric / 6), f"{numeric} sorban van számszerű adat (az évszámokat nem számítva)."),
        "lead": (min(1.0, lead / 3), f"{lead} sor utal vezetésre, mentorálásra vagy csapatmunkára."),
        "ownership": (min(1.0, ownership / 4), f"{ownership} sor mutat saját döntést vagy felelősséget."),
        "independent": (min(1.0, independent / 3), f"{independent} sor írja le, mit csinált a jelentkező önállóan."),
        "studies": (
            0.4 * min(1.0, studies / 3) + 0.6 * relevant,
            f"{studies} sor szól projektről vagy tanulmányról.",
        ),
        "concise": (concise, f"Az önéletrajz {words} szó."),
        "motivation": (
            0.35 * (40 <= letter_words <= 260) + 0.3 * title_named + 0.35 * motivated,
            f"A levél {letter_words} szó, a pozíciót {'megnevezi' if title_named else 'nem nevezi meg'}, "
            f"tanulási szándék {'szerepel benne' if motivated else 'nem szerepel benne'}.",
        ),
        "letter": (
            0.3 * company_named + 0.3 * title_named + 0.4 * min(1.0, letter_bullets / 3),
            f"A levél a céget {'megnevezi' if company_named else 'nem nevezi meg'}, "
            f"és {letter_bullets} konkrét elvárásra hivatkozik.",
        ),
    }


# Szempont → mely jellemzőkből, milyen súllyal áll össze a pontszáma, és mit javasol, ha gyenge.
_CRITERIA: dict[str, tuple[list[tuple[str, float]], str]] = {
    "Kulcsszó-illeszkedés": (
        [("keywords", 1.0)],
        "A hirdetés kulcsszavai kerüljenek az önéletrajz elejére, ahol valódi tapasztalat áll mögöttük.",
    ),
    "Projektek és tanulmányok": (
        [("studies", 1.0), ("relevant", 0.0)],
        "A pozícióhoz illő projektek és tanulmányok kerüljenek előre.",
    ),
    "Motiváció és tanulási készség": (
        [("motivation", 1.0)],
        "A levélből derüljön ki, miért ez a pozíció, és hogy a jelentkező tanulni akar.",
    ),
    "Áttekinthetőség": (
        [("concise", 0.5), ("keywords", 0.5)],
        "Az elejére kerüljön rövid összefoglaló, hogy a lényeg fél perc alatt látsszon.",
    ),
    "Levél személyre szabottsága": (
        [("letter", 1.0)],
        "A levél szólítsa meg a céget, és hivatkozzon konkrét, igazolt elvárásokra.",
    ),
    "Releváns tapasztalat": (
        [("relevant", 1.0)],
        "A kötelező elvárásokhoz tartozó tapasztalat kerüljön az önéletrajz elejére.",
    ),
    "Mérhető eredmények": (
        [("numbers", 0.7), ("relevant", 0.3)],
        "A meglévő számszerű eredmények kerüljenek kiemelt helyre.",
    ),
    "Hatás és mérhető eredmények": (
        [("numbers", 0.7), ("relevant", 0.3)],
        "A meglévő számszerű eredmények kerüljenek kiemelt helyre.",
    ),
    "Önállóság": ([("independent", 1.0)], "Látszódjon, mit vitt végig a jelentkező önállóan."),
    "Vezetés és mentorálás": ([("lead", 1.0)], "A vezetői és mentori tapasztalat kapjon külön hangsúlyt."),
    "Felelősségi kör és architektúra": (
        [("ownership", 0.6), ("relevant", 0.4)],
        "A rendszerszintű döntések és a felelősség kerüljenek előtérbe.",
    ),
    "Tömörség": ([("concise", 0.6), ("keywords", 0.4)], "A nem releváns, régi tapasztalat rövidüljön."),
}


def _critic(inputs: dict[str, str]) -> Review:
    analysis = JobAnalysis.model_validate_json(inputs["job_analysis"])
    features = _features(analysis, inputs["draft_cv"], inputs["draft_letter"])
    criteria, weak = [], []
    for item in json.loads(inputs["rubric"]):
        parts, advice = _CRITERIA.get(
            item["criterion"], ([("keywords", 1.0)], "A hirdetés kulcsszavai jelenjenek meg az anyagban.")
        )
        value = sum(features[name][0] * weight for name, weight in parts)
        score = max(1, min(10, int(1 + 8 * value + 0.5)))
        criteria.append(
            CriterionScore(
                criterion=item["criterion"],
                score=score,
                reasoning=" ".join(features[name][1] for name, _ in parts),
            )
        )
        if score < 8:
            weak.append((score, advice))
    mean = sum(item.score for item in criteria) / max(1, len(criteria))
    summary = (
        "Ezt az anyagot interjúra hívnám: az illeszkedés és a bizonyítékok azonnal látszanak." if mean >= 7.5
        else "Jó irány, de még nem hívnám interjúra: néhány szempontnál a lényeg nincs elöl." if mean >= 6
        else "Az anyag még általános: a hirdetéshez alig van hozzáigazítva."
    )
    improvements = list(dict.fromkeys(advice for _, advice in sorted(weak)))[:5]
    return Review(criteria=criteria, summary=summary, improvements=improvements)


# --- önéletrajz-interjú --------------------------------------------------------


def _cv_interviewer(inputs: dict[str, str]) -> CvChatModelTurn:
    """Szabályalapú kérdező: sorra veszi a témákat, és a válaszokat szó szerint rendezi önéletrajzzá."""
    from .agents import cv_data
    from .agents.cv_interviewer import (
        DONE, FINISH, FINISHED, SKIP, TOPICS, CvChatMessage, answered_topics, assemble_cv, next_topic,
    )

    messages = [CvChatMessage(**item) for item in json.loads(inputs.get("conversation") or "[]")]
    from .agents.cv_interviewer import floor_messages

    # a szó szerinti önéletrajz a megtisztított üzenetekből (javítás átvezetve, mellékes megjegyzés nélkül)
    cv = cv_data.tidy(cv_data.parse(assemble_cv(floor_messages(messages))))
    last_user = next((message.text for message in reversed(messages) if message.role == "user"), "")
    topic = next_topic(messages)
    if FINISH.match(last_user) and "egyeb" in answered_topics(messages):
        topic = DONE
    finished_before = any(message.role == "bot" and message.topic == DONE for message in messages)
    if finished_before and not FINISH.match(last_user):
        return CvChatModelTurn(
            reply="Szabályalapú (mock) módban utólagos módosítást nem tudok beírni. Ha valami nem stimmel, "
            "ne hagyd jóvá: kezdd újra, vagy a betöltés után javítsd a szövegmezőben.",
            topic=DONE, cv=cv, done=True,
        )
    if topic == DONE:
        return CvChatModelTurn(reply=FINISHED, topic=DONE, cv=cv, done=True)
    question = next(question for topic_id, _, question in TOPICS if topic_id == topic)
    thanks = "Köszönöm! " if last_user and not SKIP.match(last_user) else "Rendben. "
    return CvChatModelTurn(reply=thanks + question, topic=topic, cv=cv, done=False)


# --- nyelvi ellenőr --------------------------------------------------------------


def _proofreader(inputs: dict[str, str]) -> BaseModel:
    """A szabályalapú módban nincs modellkorrektor: a nyelvi ellenőr szabályalapú javításai
    (írásjelek, szóközök, ismétlődő szó, címek nyelve) a proofreader.proofread-ben így is lefutnak."""
    from .agents.proofreader import Proofread

    return Proofread(corrections=[])


_CANCEL = re.compile(r"lemond(?:juk|tuk|t[aá]k|[aá]sra|va)|t[oö]r[oö]lj[uü]k|t[oö]r[oö]lt[eé]k|elmarad|cancel", re.I)
_REJECTION = re.compile(r"\bsajnos\b|nem tudjuk folytatni|m[aá]s jel[oö]lt|unfortunately|not (?:to )?proceed", re.I)
_CHOOSE = re.compile(
    r"v[aá]lassz|v[aá]lasszon|jel[oö]lj(?:e|ön)? meg|melyik\s+id[oő]pont|al[aá]bbi\s+id[oő]pont|javasolj|"
    r"choose|which of the following|your availability|when (?:you are|you're) available",
    re.I,
)
_INVITE = re.compile(r"megh[ií]v|invit|szeretn[eé]nk\s+(?:megismerni|besz[eé]lgetni)|szeretettel\s+v[aá]r", re.I)
_RESCHEDULE = re.compile(r"[aá]thelyez|m[oó]dosul|[uú]j\s+id[oő]pont|reschedul|moved to", re.I)
_COMPANY = re.compile(
    r"\b([A-ZÁÉÍÓÖŐÚÜŰ][\w&.-]*(?:\s+[A-ZÁÉÍÓÖŐÚÜŰ][\w&.-]*){0,3}\s+(?:Kft|Zrt|Nyrt|Bt|Kkt|Ltd|Inc|GmbH)\b\.?)"
)
_LABELLED = re.compile(r"^\s*(?:helysz[ií]n|c[ií]m|location|address)\s*:\s*(.+)$", re.I | re.M)


def _interview_finder(inputs: dict[str, str]) -> BaseModel:
    """Interjúmeghívó szabályalapúan: kulcsszavak a fajtához, az első sor (vagy sorpár), amelyben
    dátum és óra is áll, a „Helyszín:” sor, a videóhívás-link és a cégnév a jogiforma-utótagból."""
    from datetime import date as _date

    from .agents import interview_finder as finder
    from .models import InterviewExtract

    text = inputs["email"]
    header, _, body = text.partition("\n\n")
    sender = next((line[7:].strip() for line in header.splitlines() if line.startswith("Feladó:")), "")
    subject = next((line[6:].strip() for line in header.splitlines() if line.startswith("Tárgy:")), "")
    if not finder._KEYWORDS.search(text):
        return InterviewExtract(kind="egyeb")
    reference = _date.fromisoformat(inputs["reference_date"][:10])

    evidence, day, time = "", "", ""
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    for window in (1, 2):
        for index in range(len(lines) - window + 1):
            chunk = " ".join(lines[index : index + window])
            dates, spans = finder.find_dates(chunk, reference)
            times = [value for _, value in finder.find_times(chunk, spans)]
            if dates and times:
                daytime = [value for value in times if 7 <= int(value[:2]) <= 20] or times
                evidence, day, time = chunk, dates[0].isoformat(), daytime[0]
                break
        if evidence:
            break

    if _CANCEL.search(text):
        kind = "lemondas"
    elif _REJECTION.search(body) and not evidence:
        kind = "egyeb"
    elif _CHOOSE.search(body):
        kind = "idopontvalasztas"
        evidence, day, time = "", "", ""
    elif _RESCHEDULE.search(body):
        kind = "atutemezes"
    elif _INVITE.search(text) or (evidence and finder._KEYWORDS.search(evidence)):
        kind = "meghivo"
    else:
        kind = "egyeb"  # interjúról szól, de nem hívnak meg (pl. hírlevél interjútippekkel és webináriummal)
        evidence, day, time = "", "", ""

    duration = 0
    if evidence:
        span = re.search(r"(\d{1,2})[:.](\d{2})\s*[-–]\s*(\d{1,2})[:.](\d{2})", evidence)
        if span:
            h1, m1, h2, m2 = (int(group) for group in span.groups())
            duration = max(0, (h2 * 60 + m2) - (h1 * 60 + m1))
    minutes = re.search(r"(\d{2,3})\s*perc", body)
    if not duration and minutes:
        duration = int(minutes.group(1))

    company_match = _COMPANY.search(body) or _COMPANY.search(subject)
    display = sender.split("<")[0].strip().strip('"')
    company = company_match.group(1).strip() if company_match else display
    quoted = re.search(r"„([^”]{3,80})”", subject) or re.search(r"„([^”]{3,80})”", body)
    location = _LABELLED.search(body)
    return InterviewExtract(
        kind=kind,
        company=company[:120],
        position=quoted.group(1).strip() if quoted else "",
        date=day,
        time=time,
        duration_minutes=duration,
        location=location.group(1).strip()[:200] if location and not location.group(1).strip().lower().startswith("http") else "",
        online_link=finder.meeting_link(body),
        contact=sender[:200],
        evidence=evidence,
    )


_HANDLERS = {
    "interview_finder": _interview_finder,
    "scout": _scout,
    "browser_scout": _browser_scout,
    "keyword": _keyword,
    "posting_reader": _posting_reader,
    "matcher_quick": _matcher_quick,
    "analyzer": _analyzer,
    "matcher": _matcher,
    "writer": _writer,
    "fact_checker": _fact_checker,
    "critic": _critic,
    "cv_interviewer": _cv_interviewer,
    "proofreader": _proofreader,
}


def has_handler(agent: str) -> bool:
    return agent in _HANDLERS


class MockLLM:
    mode = "mock"
    model = "mock (szabályalapú, nem AI)"

    async def structured(
        self,
        *,
        agent: str,
        system: str,
        inputs: dict[str, str],
        schema: type[T],
        effort: str = "medium",
    ) -> T:
        handler = _HANDLERS.get(agent)
        if handler is None:
            raise LLMError(f"A(z) {agent} ügynöknek nincs szabályalapú (mock) változata.")
        if config.MOCK_DELAY > 0:
            await asyncio.sleep(config.MOCK_DELAY)
        result = handler(inputs)
        assert isinstance(result, schema)
        return result
