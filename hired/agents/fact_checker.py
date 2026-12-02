"""Tényellenőr: kiszűri a kitalált tapasztalatot és készséget.

Két réteg:
1. a modell (vagy mock módban a szabályalapú helyettesítő) minden állítást visszakeres az eredeti
   anyagban – megkapja azt is, mely követelményekre NINCS bizonyíték, mert a kitalálás jellemzően
   ezeket próbálja „lefedni”;
2. utána egy kódszintű őr (missing_requirement_claims) mechanikusan is kidob minden olyan sort, ami
   egy hiányzó követelmény jellegzetes kifejezését tartalmazza, holott az az eredetiben nem szerepel.
   Ez akkor is véd, ha a modell átsiklik egy enyhébb megfogalmazáson („érdeklődöm iránta”).
"""

from __future__ import annotations

import re
from datetime import date

from ..llm import LLM
from ..mock_llm import TECH, tech_in
from ..models import Claim, Draft, FactCheck, JobAnalysis, MatchTable, RemovedItem

_TECH = {name.lower() for name in TECH} | {
    "qt", "sqlalchemy", "hibernate", "rust", "golang", "scala", "swift", "php", "laravel", "ruby", "rails",
    "spark", "hadoop", "airflow", "snowflake", "tableau", "looker", "sap", "salesforce", "jira", "jenkins",
    "ansible", "helm", "openshift", "rabbitmq", "elasticsearch", "unity", "unreal", "opengl", "vulkan",
    "matlab", "labview", "solidworks", "autocad", "selenium", "cypress", "playwright", "pytorch",
    "tensorflow", "keras", "scikit-learn", "numpy", "svelte", "nextjs", ".net", "dotnet", "blazor",
}

SYSTEM = """\
Te a HIRED tényellenőr ügynöke vagy. Kapod a jelentkező eredeti önéletrajzát (és projektlistáját),
az író által készített önéletrajz- és levéltervezetet, valamint azoknak a hirdetési követelményeknek
a listáját, amelyekre az eredeti anyagban NINCS bizonyíték (missing_requirements).

Feladatod: megtalálni minden olyan állítást a tervezetekben, amit az eredeti anyag nem támaszt alá.
Menj végig a tervezeteken SORONKÉNT, és minden sort keress vissza az eredetiben.

Alátámasztatlan minden, ami a jelentkezőről állít valamit, és nem szerepel az eredetiben:
- kitalált készség, technológia, munkahely, végzettség, szám, időtartam vagy eredmény;
- túlzás: ha az eredetiben „alapszintű Docker” áll, a „haladó Docker-tapasztalat” alátámasztatlan;
- „puha” állítás is: érdeklődés, önképzés, ismerkedés, rálátás, alapismeret egy területen
  („actively exploring X”, „familiar with X”, „exposure to X”, „érdeklődöm X iránt”, „önállóan
  tanulom X-et”), ha X nem szerepel az eredetiben;
- különösen: bármi, ami egy missing_requirements-beli követelményt a jelentkezőnek tulajdonít,
  akármilyen enyhe megfogalmazásban – ezek a kitalálás leggyakoribb helyei.

Rendben van, ezeket NE jelöld meg:
- az átfogalmazás, fordítás, átrendezés és rövidítés, ha a tartalom ugyanaz (pl. „angol B2
  (középfokú nyelvvizsga)” → „English B2”; „pytest tesztekkel” → „including pytest tests”);
- a cégről, a pozícióról szóló motivációs mondat („I am excited to contribute to X's projects”) –
  ez nem a jelentkezőről szóló tényállítás;
- a levél megszólítása, bevezetése és zárása;
- a motivációs LEVÉLBEN a jövőre vonatkozó, egyértelműen szándékként megfogalmazott mondat
  („szeretném elsajátítani X-et”, „I am keen to learn X”). Az ÖNÉLETRAJZBAN ilyen sem lehet olyan
  területről, ami nincs az eredetiben.

Minden alátámasztatlan állításhoz: text (a tervezet szó szerinti, karakterre pontos részlete),
where ("cv" vagy "level"), reason (magyarul, röviden: miért nem igazolható), és replacement: amire
a text-et cserélni kell. A replacement az igazolható, enyhített változat, vagy üres szöveg, ha a
részt törölni kell. A tervezetek többi részét NE küldd vissza: a cserét a rendszer végzi el.
Igaz, az eredetiből visszakereshető tartalmat soha ne törölj. Ha egy mondatban csak egy része
alátámasztatlan (pl. egy túlzó jelző: „strong SQL competence”), a text csak a kifogásolt rész
legyen, ne az egész mondat, a replacement pedig az igaz változat („SQL”).
Ha nem találtál ilyet, az unsupported lista legyen üres. A cleaned_cv_markdown és a
cleaned_cover_letter_markdown mező mindig legyen üres szöveg.

Második feladat – hiányok (wrongly_removed): nézd végig az EREDETI önéletrajz elemeit (készségek,
technológiák, projektek, munkatapasztalat, végzettség, nyelvtudás), és keresd meg azokat, amelyek
kimaradtak az igazított önéletrajzból (fordításban vagy átfogalmazva sem szerepelnek), pedig van
közük a hirdetéshez (job_analysis) – akár közvetve is. Csak az maradhat ki jogosan, aminek semmi köze
a hirdetéshez. Minden ilyen elemhez: text = az eredeti szöveg szó szerint, reason = magyarul, miért
kapcsolódik a hirdetéshez. Ha nincs ilyen, a lista legyen üres."""


def missing_requirements_text(analysis: JobAnalysis, table: MatchTable) -> str:
    by_id = {requirement.id: requirement for requirement in analysis.requirements}
    lines = [
        f"- {by_id[row.requirement_id].text}"
        for row in table.rows
        if row.status == "hianyzik" and row.requirement_id in by_id
    ]
    return "\n".join(lines) or "(nincs)"


async def check(
    llm: LLM,
    *,
    cv_text: str,
    projects: str,
    draft: Draft,
    analysis: JobAnalysis | None = None,
    table: MatchTable | None = None,
) -> FactCheck:
    inputs = {
        "original_cv": cv_text,
        "projects": projects or "(nincs megadva)",
        "draft_cv": draft.cv_markdown,
        "draft_letter": draft.cover_letter_markdown,
    }
    if analysis is not None and table is not None:
        inputs["missing_requirements"] = missing_requirements_text(analysis, table)
        inputs["job_analysis"] = analysis.model_dump_json(indent=2)
    return await llm.structured(
        agent="fact_checker",
        system=SYSTEM,
        inputs=inputs,
        schema=FactCheck,
        effort="medium",
    )


# --- kódszintű őr: hiányzó követelmények kifejezései a tervezetben ------------

# Általános szavak, amik egy követelményben gyakoriak, de önmagukban nem jellegzetesek.
_GENERIC = {
    # angol
    "ability", "able", "about", "advanced", "and", "basic", "being", "candidate", "communication",
    "deliver", "development", "efficiently", "experience", "experienced", "expertise", "field",
    "framework", "frameworks", "good", "having", "hours", "interest", "knowledge", "least", "methods",
    "must", "nice", "plus", "preferred", "related", "relevant", "skills", "solid", "spoken", "strong",
    "team", "tools", "understanding", "using", "with", "work", "working", "written", "years", "week",
    "level", "degree", "studies", "towards", "approach", "least", "under", "pressure", "calmly",
    "schedule", "flexible", "perform", "least", "fluent", "language", "english", "hungarian",
    # magyar
    "alapszintű", "alapos", "előny", "elvárás", "erős", "felsőfokú", "fejlesztés", "gyakorlat",
    "haladó", "használata", "ismeret", "ismerete", "iránti", "érdeklődés", "képesség", "készség",
    "középfokú", "legalább", "magabiztos", "nyelvtudás", "szintű", "tapasztalat", "terén", "tudás",
    "végzettség", "angol", "magyar", "német", "csapatmunka", "kommunikáció", "önálló", "munkavégzés",
    "vagy", "valamint", "illetve", "saját", "egyéb", "mint", "ahol", "amely", "szerint", "területén",
    "területen", "egyetemi", "projekt", "projektek", "projektekből", "munka", "munkában", "rendszerek",
    "such", "other", "their", "from", "into", "within", "including", "similar", "equivalent",
}
_WORD = re.compile(r"[\w+#.-]+", re.UNICODE)
_LINE_MARKER = re.compile(r"^\s*(?:[-*•]\s+|#+\s+)")
_INTENT = re.compile(
    r"\b(learn|learning|keen to|eager to|would like to|hope to|tanul|elsajátít|szeretné|fejlőd)", re.I
)


def _is_distinctive_token(token: str, first: bool) -> bool:
    """Önmagában is jellegzetes szó: technológia- vagy terméknév, rövidítés
    (SQLAlchemy, Django, Qt, ORM, C#, Node.js). A mondat eleji nagybetű nem számít."""
    core = token.strip(".,;:()-")
    if len(core) < 2 or core.lower() in _GENERIC:
        return False
    has_inner_upper = any(char.isupper() for char in core[1:])
    has_symbol = any(char in "+#." for char in core) and any(char.isalpha() for char in core)
    # A sima nagybetűs szó („Object”, „Graphic”) NEM jellegzetes: egy ilyen szóra minden igaz
    # sort is törölnénk, amiben előfordul. Csak ismert technológianév, belső nagybetű, szimbólum
    # vagy rövidítés számít.
    known_tech = core.lower() in _TECH
    return has_inner_upper or has_symbol or (core.isupper() and len(core) >= 2) or known_tech


def requirement_terms(text: str) -> list[str]:
    """Egy követelmény jellegzetes kifejezései: tartalmas szópárok és technológianevek."""
    tokens = [token.strip(".,;:()") for token in _WORD.findall(text)]
    terms: list[str] = []
    for index, token in enumerate(tokens):
        if _is_distinctive_token(token, first=index == 0):
            terms.append(token.strip(".,;:()-"))
    content = [
        token.lower() if len(token) >= 4 and token.lower() not in _GENERIC and token.isalpha() else None
        for token in tokens
    ]
    for first, second in zip(content, content[1:]):
        if first and second:
            terms.append(f"{first} {second}")
    seen: set[str] = set()
    return [term for term in terms if not (term.lower() in seen or seen.add(term.lower()))]


def _mentions(term: str, text: str) -> bool:
    # Rövid rövidítés (BA, MA, QA) csak pontos írásmóddal: a magyar „ma” ne legyen találat.
    flags = 0 if term.isupper() and len(term) <= 4 else re.IGNORECASE
    return re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text, flags) is not None


def missing_requirement_claims(
    draft: Draft, analysis: JobAnalysis, table: MatchTable, cv_text: str, projects: str
) -> list[Claim]:
    """A tervezet azon sorai, amik egy hiányzó követelmény jellegzetes kifejezését tartalmazzák,
    pedig az az eredeti anyagban nem szerepel. A levélben a szándékot kifejező sor kivétel."""
    source = f"{cv_text}\n{projects}"
    by_id = {requirement.id: requirement for requirement in analysis.requirements}
    leaks: list[tuple[str, str]] = []  # (kifejezés, követelmény)
    for row in table.rows:
        requirement = by_id.get(row.requirement_id)
        if row.status != "hianyzik" or requirement is None:
            continue
        for term in requirement_terms(requirement.text):
            if not _mentions(term, source):
                leaks.append((term, requirement.text))

    claims: list[Claim] = []
    for where, text in (("cv", draft.cv_markdown), ("level", draft.cover_letter_markdown)):
        for line in text.splitlines():
            stripped = _LINE_MARKER.sub("", line).strip()
            if not stripped:
                continue
            hit = next(((term, req) for term, req in leaks if _mentions(term, line)), None)
            if hit is None or (where == "level" and _INTENT.search(line)):
                continue
            claims.append(
                Claim(
                    text=stripped,
                    where=where,  # type: ignore[arg-type]
                    reason=f"„{hit[0]}” egy hiányzó követelményből jön ({hit[1]}); az eredeti anyagban nincs rá bizonyíték.",
                )
            )
    return claims


# --- kihagyások: csak az hiányozhat, aminek semmi köze a hirdetéshez -----------------

# Ezek a szakaszok mindig maradnak: egy junior/medior önéletrajzban szinte mindig kapcsolódnak.
_PROTECTED_SECTION = re.compile(
    r"tanulm|végzetts|képzés|oktatás|education|nyelv|language|projekt|project|készség|skill|kompetenc", re.I
)


def _norm(text: str) -> str:
    text = re.sub(r"\*\*|__|`", "", text)
    text = _LINE_MARKER.sub("", text)
    # A vessző és a perjel is levágandó: a modell gyakran listatöredéket jelöl meg („React, ”,
    # „GitHub Actions / ”), és a végén maradt írásjel miatt nem ismernénk fel az eredetiben.
    return re.sub(r"\s+", " ", text).strip(" .;:-–,/").lower()


def in_source(text: str, source: str, *, strict: bool = False) -> bool:
    """Az elem tényleg az eredeti anyag része-e (és nem a tervezet egy mondata, vagy kitalált).

    strict=True: csak a szó szerinti egyezés számít. A megengedő ág (az eredeti egy sora benne van
    az elemben) a kihagyások visszakereséséhez kell; a kitaláltnak jelölt állítások felmentésénél
    nem használható, mert egy „## Tapasztalat” címsor minden „…tapasztalat…” állítást felmentene.
    """
    needle = _norm(text)
    if len(needle) < 4:
        return False
    if needle in _norm(source):
        return True
    if strict:
        return False
    return any(len(_norm(line)) >= 4 and _norm(line) in needle for line in source.splitlines())


def section_of(text: str, cv_text: str) -> str:
    """Melyik címsor alatt van az elem az eredeti önéletrajzban."""
    needle = _norm(text)
    heading = ""
    for line in cv_text.splitlines():
        if line.lstrip().startswith("#"):
            heading = line.strip("# ").strip()
        elif needle and (needle in _norm(line) or (len(_norm(line)) >= 4 and _norm(line) in needle)):
            return heading
    return ""


def review_omissions(
    removed_by_writer: list[RemovedItem], flagged: list[RemovedItem], cv_text: str, projects: str
) -> tuple[list[RemovedItem], list[RemovedItem]]:
    """(elfogadott kihagyások, visszateendők).

    - Csak az eredetiben szó szerint szereplő elem számít; a modell által kitalált „elem” nem.
    - A védett szakaszok (tanulmányok, nyelvek, projektek, készségek) elemei mindig visszakerülnek.
    - A tényellenőr által jelzett, eredetiben szereplő elemek is visszakerülnek.
    """
    source = f"{cv_text}\n{projects}"
    accepted: list[RemovedItem] = []
    restore: list[RemovedItem] = [item for item in flagged if in_source(item.text, source)]
    for item in removed_by_writer:
        if not in_source(item.text, source):
            continue
        heading = section_of(item.text, cv_text)
        if heading and _PROTECTED_SECTION.search(heading):
            restore.append(RemovedItem(text=item.text, reason=f"A(z) „{heading}” szakasz elemei mindig maradnak."))
        else:
            accepted.append(item)
    seen: set[str] = set()
    unique = [item for item in restore if not (_norm(item.text) in seen or seen.add(_norm(item.text)))]
    restored = {_norm(item.text) for item in unique}
    return [item for item in accepted if _norm(item.text) not in restored], unique


# --- szó nélkül kihagyott sorok ------------------------------------------------------------------
# Az író a kihagyásait a removed_items listában jelzi, és ott indokolnia kell őket. Ha viszont egy
# eredeti sort egyszerűen elhagy, és nem is jelzi, azt eddig semmi nem vette észre (valós eset: egy
# belgyógyász önéletrajzából eltűnt a „Hasi ultrahangvizsgálatok … kb. 400 vizsgálat” sor, egy
# belgyógyászati hirdetéshez). Ez a kódszintű ellenőrzés minden eredeti sort visszakeres.

_WORD = re.compile(r"\w+", re.UNICODE)
# Csak magyarban előforduló szavak (az angol „a” névelő és az ékezetes cégnevek ne számítsanak).
_HU_WORDS = re.compile(r"\b(és|vagy|hogy|egy|az|valamint|mellett|során|tanulmányok|készségek|nyelvek)\b", re.I)


def _stems_of(text: str) -> list[str]:
    """Tartalmas szavak tövei (első 5 karakter) és a számok – ragozástól, átfogalmazástól függetlenül."""
    return [
        word[:5] if not word.isdigit() else word
        for word in (token.lower() for token in _WORD.findall(text.replace("**", "")))
        if len(word) >= 4 or word.isdigit()
    ]


def text_language(text: str) -> str:
    return "hu" if len(_HU_WORDS.findall(text)) >= 2 else "en"


_YEAR = re.compile(r"^(19|20)\d\d$")
# A bemutatkozó bekezdést az író a hirdetéshez igazítva újraírhatja – ott nem soronként mérünk.
_SUMMARY_SECTION = re.compile(r"bemutatkoz|összefoglal|rólam|profil|summary|profile|about", re.I)


def has_summary(markdown: str) -> bool:
    """Van-e tartalom bemutatkozó jellegű címsor alatt."""
    heading = ""
    for line in markdown.splitlines():
        if line.lstrip().startswith("#"):
            heading = line.strip("# ").strip()
        elif line.strip() and _SUMMARY_SECTION.search(heading):
            return True
    return False


def silently_dropped(
    cv_text: str, tailored_cv: str, accepted: list[RemovedItem], *, min_coverage: float = 0.4
) -> list[RemovedItem]:
    """Az eredeti önéletrajz azon sorai, amelyek se az igazított CV-ben, se a jelzett kihagyások között
    nincsenek. Egy sor akkor számít benne lévőnek, ha tartalmas szavainak legalább 40%-a (tőre
    vetítve) és minden nem-évszám száma megtalálható az igazított CV-ben. Így a tömörítés és az
    átfogalmazás megengedett, a tartalom vagy egy adat (pl. 400 vizsgálat) eltűnése nem.
    """
    # Soronként vetjük össze: egy eredeti sor akkor van benne, ha az igazított CV-nek van egy sora,
    # ami a tartalmát hordozza. (Az egész dokumentum szókészletével mérve egy hosszabb CV-ben a
    # kihagyott sor szavai máshol is előfordulnak, és a kihagyás észrevétlen maradna.)
    tailored_lines = [set(_stems_of(line)) for line in tailored_cv.splitlines() if line.strip()]
    excused = {_norm(item.text) for item in accepted}
    # A bemutatkozás átírható, de el nem tűnhet: ha az igazított CV-ben már nincs bemutatkozás
    # (valós eset: kimaradt, és üres „Bemutatkozás” cím maradt a PDF-ben), az eredeti sorai is
    # ugyanúgy visszakeresendők, kihagyásként sem fogadhatók el.
    summary_kept = has_summary(tailored_cv)
    missing: list[RemovedItem] = []
    lines = [line for line in cv_text.splitlines() if line.strip()]
    heading = ""
    for index, line in enumerate(lines):
        if line.lstrip().startswith("#"):
            heading = line.strip("# ").strip()
            continue
        in_summary = bool(_SUMMARY_SECTION.search(heading))
        if index < 2 or (in_summary and summary_kept):
            continue  # név és elérhetőség (a személyes adatok mindig maradnak), megtartott bemutatkozás
        if in_summary:  # nincs bemutatkozás: a szavai máshol is előfordulhatnak, ezért nem mérünk
            text = _LINE_MARKER.sub("", line).replace("**", "").strip()
            missing.append(RemovedItem(text=text, reason="Eltűnt a bemutatkozás az igazított önéletrajzból."))
            continue
        if _excused(line, excused):
            continue
        stems = [stem for stem in _stems_of(line) if not _YEAR.match(stem)]  # évszám elhagyható
        if len(stems) < 3:
            continue  # túl rövid sor („Angol B2”) – ezeket a védett szakaszok szabálya kezeli
        numbers = [stem for stem in stems if stem.isdigit()]

        def score(have: set[str]) -> tuple[float, bool]:
            return sum(stem in have for stem in stems) / len(stems), all(number in have for number in numbers)

        best = max((score(have) for have in tailored_lines), default=(0.0, False))
        if best[0] < min_coverage or not best[1]:
            text = _LINE_MARKER.sub("", line).replace("**", "").strip()
            missing.append(
                RemovedItem(text=text, reason="Kimaradt az igazított önéletrajzból, és nem volt jelezve kihagyásként.")
            )
    return missing


def _excused(line: str, excused: set[str]) -> bool:
    """A sor az író elfogadott (a hirdetéshez nem kapcsolódó) kihagyásai között van-e."""
    norm = _norm(line)
    return norm in excused or any(norm in item or item in norm for item in excused if len(item) >= 8)


# --- fordítás: nyelvfüggetlen elemek ---------------------------------------------------------------
# Más nyelvű hirdetésnél az író lefordítja az önéletrajzot, ezért a szavak nem vethetők össze
# (silently_dropped). A számok, az évszámok, az elérhetőségek és a technológianevek viszont a
# fordításban is ugyanazok: ezeket a kód fordításnál is visszakeresi.

# Dátum hónappal, nappal („2021.09.”, „2021. 09. 15.”, „09/2021”): csak az évszám számít, mert a
# fordítás a hónapot szóval is írhatja („September 2021”).
_DATE = re.compile(
    r"(?<!\d)((?:19|20)\d\d)(?:\s?[./-]\s?\d{1,2}(?!\d)){1,2}\.?|(?<!\d)\d{1,2}\s?[./-]\s?((?:19|20)\d\d)(?!\d)"
)
# Ezres tagolás („1 500”, „1,500”, „1.500”): egy szám, hogy a nyelvek írásmódja ne számítson.
_THOUSANDS = re.compile(r"(?<!\d)\d{1,3}(?:[  .,]\d{3})+(?!\d)")


def numbers(text: str) -> set[str]:
    """A szöveg számai és évszámai, elérhetőségek (telefonszám, e-mail, link) nélkül, írásmódtól
    függetlenül („1 500” = „1,500” = „1500”; „1,5” = „1.5”)."""
    chars = list(text)
    for _, start, end in _contact_spans(text):
        chars[start:end] = " " * (end - start)
    text = _DATE.sub(lambda m: m.group(1) or m.group(2), "".join(chars))
    text = _THOUSANDS.sub(lambda m: re.sub(r"\D", "", m.group()), text)
    return {str(int(number)) for number in re.findall(r"\d+", text)}


def dropped_in_translation(cv_text: str, tailored_cv: str, accepted: list[RemovedItem]) -> list[RemovedItem]:
    """Fordításnál: az eredeti önéletrajz azon sorai, amelyeknek egy nyelvfüggetlen eleme (szám,
    évszám, e-mail-cím, telefonszám, link, technológianév) hiányzik az igazított CV-ből, és a sor
    nincs az elfogadott kihagyások között. A bemutatkozást az író szabadon újraírhatja (mint
    azonos nyelvnél). Ezeket a sorokat a kód nem írja vissza (eredeti nyelvűek lennének): az író a
    következő körben lefordítva teszi vissza, a végén a felület „még hiányzik”-ként mutatja."""
    have_numbers = numbers(tailored_cv)
    have_contacts = {_contact_key(kind, token) for kind, token in contacts(tailored_cv)}
    have_tech = set(tech_in(tailored_cv))
    excused = {_norm(item.text) for item in accepted}
    summary_kept = has_summary(tailored_cv)
    missing: list[RemovedItem] = []
    heading = ""
    for line in cv_text.splitlines():
        if not line.strip():
            continue
        if line.lstrip().startswith("#"):
            heading = line.strip("# ").strip()
            continue
        if (summary_kept and _SUMMARY_SECTION.search(heading)) or _excused(line, excused):
            continue
        lost = [token for kind, token in contacts(line) if _contact_key(kind, token) not in have_contacts]
        lost += sorted(numbers(line) - have_numbers, key=int)
        lost += [name for name in tech_in(line) if name not in have_tech]
        if lost:
            missing.append(
                RemovedItem(
                    text=_LINE_MARKER.sub("", line).replace("**", "").strip(),
                    reason=f"A fordításból kimaradt belőle: {', '.join(lost)}.",
                )
            )
    return missing


# --- motivációs levél: a saját levél gondolatai és a hossz ----------------------------------------
# Valós eset: élő futásban a gyenge modell zavaros mondatokat írt, a tényellenőr ezeket jogosan
# törölte, és 47 szavas levél maradt; a jelentkező saját levelének motivációja is elveszett.

MIN_LETTER_WORDS = 120
_SALUTATION = re.compile(r"^(tisztelt|kedves|dear|hello|hi)\b", re.I)
_CLOSING = re.compile(r"^(üdvözlettel|tisztelettel|köszönettel|kind regards|best regards|sincerely|regards)", re.I)


def letter_paragraphs(letter: str) -> list[str]:
    """A levél bekezdései megszólítás, elköszönés és aláírás nélkül."""
    paragraphs = [re.sub(r"\s+", " ", block).strip() for block in re.split(r"\n\s*\n", letter.strip()) if block.strip()]
    if paragraphs and _SALUTATION.match(paragraphs[0]) and len(paragraphs[0]) < 80:
        paragraphs = paragraphs[1:]
    for index, block in enumerate(paragraphs):
        if _CLOSING.match(block):
            return paragraphs[:index]
    return paragraphs


def letter_issues(own_letter: str, letter: str, *, check_length: bool = True) -> list[str]:
    """Teendők a levélhez: túl rövid, vagy a jelentkező saját levelének egy gondolata kimaradt."""
    issues: list[str] = []
    words = len(letter.split())
    if check_length and words < MIN_LETTER_WORDS:
        issues.append(
            f"A levél csak {words} szó – bővítsd kb. 280–380 szóra a megadott szerkezet szerint, "
            "kizárólag igazolt tényekkel, helyes magyar (vagy angol) mondatokkal."
        )
    have = [set(_stems_of(paragraph)) for paragraph in letter_paragraphs(letter)] or [set(_stems_of(letter))]
    for paragraph in letter_paragraphs(own_letter):
        stems = [stem for stem in _stems_of(paragraph) if not _YEAR.match(stem)]
        if len(stems) < 4:
            continue
        coverage = max(sum(stem in line for stem in stems) / len(stems) for line in have)
        if coverage < 0.4:
            issues.append(
                "A jelentkező saját levelének ez a gondolata kimaradt – tartsd meg, ehhez a céghez és "
                f"pozícióhoz igazítva: „{paragraph}”"
            )
    return issues


def _heading_key(line: str) -> str:
    return _norm(line.replace("**", "").strip("# "))


def restore_lines(tailored_cv: str, cv_text: str, items: list[RemovedItem]) -> str:
    """A végül is hiányzó eredeti sorokat szó szerint visszaírja az igazított CV-be, az eredeti helyük
    szerinti tétel (pl. munkahely) vagy szakasz végére. Az eredetiből származnak, így nem lehetnek
    hamisak; ez a garancia arra, hogy semmi kapcsolódó nem vész el, ha a modell nem tette vissza.
    """
    lines = tailored_cv.rstrip("\n").split("\n")
    for item in items:
        # Az eredetiben az elem fölötti címsorok, a legközelebbitől kifelé (### tétel, ## szakasz).
        parents: list[str] = []
        for line in cv_text.splitlines():
            if line.lstrip().startswith("#"):
                level = len(line) - len(line.lstrip("#"))
                parents = [p for p in parents if p[0] < level] + [(level, line)]
            elif _norm(item.text) and _norm(item.text) in _norm(line):
                break
        summary_heading = next((p[1].strip() for p in parents if p[0] > 1 and _SUMMARY_SECTION.search(p[1])), "")
        if summary_heading:  # a bemutatkozás csak a saját címe alá kerülhet, a `# Név` alá nem
            parents = [(2, summary_heading)]
        target = None
        for _, parent in sorted(parents, key=lambda p: -p[0]):
            key = _heading_key(parent)
            target = next((i for i, line in enumerate(lines) if key and _heading_key(line) == key), None)
            if target is not None:
                break
        new_line = item.text if summary_heading else f"- {item.text}"  # a bemutatkozás bekezdés, nem tétel
        if target is None:
            if summary_heading:  # a címével együtt a név és az elérhetőség után, az első szakasz elé
                first = next((i for i, line in enumerate(lines) if line.startswith("## ")), len(lines))
                lines[first:first] = [summary_heading, "", new_line, ""]
            else:
                lines += ["", new_line]
            continue
        # A tétel/szakasz vége: a következő címsor (vagy félkövér tétel-sor) előtti utolsó nem üres sor.
        end = target
        for i in range(target + 1, len(lines)):
            stripped = lines[i].strip()
            if stripped.startswith("#") or (stripped.startswith("**") and stripped.endswith("**")):
                break
            if stripped:
                end = i
        lines.insert(end + 1, new_line)
    return "\n".join(lines) + "\n"


# --- kódszintű őr: kitalált elérhetőség (telefonszám, e-mail, link) -------------
# Valós eset (data/omniroute_proba_eredmeny.md): az író kicserélte a telefonszámot, és kitalált
# egy LinkedIn-címet. A modell tényellenőre ezt nem mindig veszi észre, ezért a kód is ellenőrzi:
# az anyagban csak olyan elérhetőség maradhat, ami az eredetiben (önéletrajz, projektek, saját
# levél, hirdetés) is szerepel.

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.UNICODE)
# Telefonszám: „06…” vagy nemzetközi „+országkód…” alak, 7–13 további számjeggyel (szóköz, kötőjel,
# perjel, pont, zárójel tagolással). Évszám, százalék, dátum ezért nem számít telefonszámnak.
# Pénzösszeg vagy arány („+1 500 000 000 Ft”, „+12%”) nem telefonszám (második Claude-os review).
_PHONE = re.compile(
    r"(?<![\w+])(?:\+\s?\d{1,3}|06)(?:[\s\-/().]*\d){7,13}(?!\d)"
    r"(?!\s*(?:Ft|HUF|EUR|USD|forint|eur|doll|€|\$|%))"
)
# Link: webcím http(s)://, www. előtaggal vagy útvonallal (linkedin.com/in/…, github.com/…). A mondat
# közbeni puszta domain („a profession.hu oldalán láttam”) nem elérhetőség, azt nem bántjuk. Csak
# kisbetűs domain és ismert végződés: így a „Node.js”, „ASP.NET” nem számít linknek.
_LINK = re.compile(
    r"(?<![\w@.-])(?:(?:https?://|www\.)(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:hu|com|io|dev|net|org|eu|me|app|co|info)"
    r"(?:/[^\s)\]·,;|]*)?"
    r"|[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:hu|com|io|dev|net|org|eu|me|app|co|info)/[^\s)\]·,;|]+)(?![\w-])"
)


def _contact_key(kind: str, token: str) -> str:
    if kind == "phone":
        digits = re.sub(r"\D", "", token)
        return "36" + digits[2:] if digits.startswith("06") else digits
    if kind == "link":
        token = re.sub(r"^(https?://)?(www\.)?", "", token.lower())
        return token.rstrip("/.")
    return token.lower().rstrip(".")


def _contact_spans(text: str) -> list[tuple[str, int, int]]:
    """Az elérhetőségek (fajta, kezdet, vég) a szövegben. Az e-mail-címeket azonos hosszúságú
    szóközzel takarjuk le, mielőtt telefonszámot és linket keresünk, így egy cím domainje nem
    számít külön linknek, és a helyek pontosak maradnak."""
    spans = [("email", m.start(), m.end()) for m in _EMAIL.finditer(text)]
    masked = _EMAIL.sub(lambda m: " " * len(m.group()), text)
    spans += [("phone", m.start(), m.end()) for m in _PHONE.finditer(masked)]
    for m in _LINK.finditer(masked):
        end = m.end()
        while end > m.start() and text[end - 1] in ".":
            end -= 1  # mondatvégi pont
        spans.append(("link", m.start(), end))
    return spans


def contacts(text: str) -> list[tuple[str, str]]:
    """Az elérhetőségek (fajta, eredeti alak) a szövegben: e-mail, telefonszám, link."""
    return [(kind, text[start:end].strip()) for kind, start, end in _contact_spans(text)]


def invented_contacts(text: str, source: str) -> list[str]:
    """Az eredetiben nem szereplő elérhetőségek a szövegben (eredeti alakjukban)."""
    known = {_contact_key(kind, token) for kind, token in contacts(source)}
    return list(dict.fromkeys(token for kind, token in contacts(text) if _contact_key(kind, token) not in known))


# --- kódszintű őr: kitalált szám ------------------------------------------------------------
# Az elérhetőséget a fenti őr nézi; a tervezetben megjelenő új számot („40%-kal gyorsabb”, „150
# felhasználó”) eddig csak a tényellenőr modellje. Nyelvtől függetlenül működik, fordításnál is.
# shortcut: az egyjegyű számokat és az időtartamokat („8 év”, „10+ years”) nem nézi, mert az író a
# dátumokból jogosan kiszámolhatja őket; ezeket a tényellenőr modellje nézi. Ha ebből gond lesz, az
# időtartamot a dátumokból kellene visszaszámolni.
_DURATION = re.compile(r"(?<!\d)\d+\+?\s*(?:év|year|yrs|hónap|month)", re.I)
# Mondathatár a levélben: csak nagybetű előtt, így a dátum („2021. 09. 15.”) nem esik szét.
_SENTENCE_BREAK = re.compile(r"(?<=[.!?…])\s+(?=[A-ZÁÉÍÓÖŐÚÜŰ„\"(])")


def invented_number_claims(draft: Draft, source: str) -> list[Claim]:
    """A tervezet azon részei, amelyekben az eredetiben (önéletrajz, projektek, saját levél, hirdetés)
    nem szereplő, legalább kétjegyű szám áll: az önéletrajzban a sor, a levélben a mondat (ott egy
    bekezdés egy sor, és egy szám miatt nem eshet ki az egész). Az idei év nem számít."""
    known = numbers(source) | {str(date.today().year)}
    claims: list[Claim] = []
    for where, text in (("cv", draft.cv_markdown), ("level", draft.cover_letter_markdown)):
        for line in text.splitlines():
            for part in _SENTENCE_BREAK.split(line) if where == "level" else [line]:
                new = sorted((n for n in numbers(_DURATION.sub(" ", part)) - known if len(n) >= 2), key=int)
                if not new:
                    continue
                claims.append(
                    Claim(
                        text=_LINE_MARKER.sub("", part).strip(),
                        where=where,  # type: ignore[arg-type]
                        reason=f"Az eredetiben nem szereplő szám ({', '.join(new)}) – a kód törölte.",
                    )
                )
    return claims


_LEFTOVER = re.compile(r"^[\s\-*•#]*[\w .()-]{0,30}:?\s*$", re.UNICODE)


def strip_contacts(text: str, tokens: list[str]) -> str:
    """A megadott elérhetőségeket kiveszi a szövegből – csak a talált egyezés pontos helyét, így egy
    valódi e-mail-címhez vagy a sor többi részéhez nem nyúl –, és az üresen maradt sort
    („Telefonszám:”) is."""
    if not tokens:
        return text
    wanted = set(tokens)
    out = []
    for line in text.splitlines():
        spans = [(start, end) for _, start, end in _contact_spans(line) if line[start:end].strip() in wanted]
        if not spans:
            out.append(line)
            continue
        for start, end in sorted(spans, reverse=True):
            line = line[:start] + line[end:]
        line = re.sub(r"[ \t]{2,}", " ", line)
        line = re.sub(r"\s*([·|,])\s*(?=[·|,]|$)", "", line)  # elárvult elválasztók
        line = re.sub(r"(^[\s\-*•]*)[·|,]\s*", r"\1", line).rstrip()
        if not line.strip() or (_LEFTOVER.match(line) and line.rstrip().endswith(":")):
            continue
        out.append(line)
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")
