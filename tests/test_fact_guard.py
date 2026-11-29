"""A tényellenőr kódszintű őre: hiányzó követelmény nem csúszhat be „puha” megfogalmazásban sem.

Az eset valós: az OmniRoute-os próbafutásban a kész önéletrajzba bekerült egy
„Actively exploring computer graphics concepts through self-study” sor, pedig a jelentkező
önéletrajzában semmi nem szól számítógépes grafikáról.
"""

from __future__ import annotations

from hired import config
from hired.agents.fact_checker import missing_requirement_claims, missing_requirements_text, requirement_terms
from hired.models import Draft, JobAnalysis, MatchRow, MatchTable, Requirement

CV = (config.DATA_DIR / "cv_palyakezdo.md").read_text(encoding="utf-8")

REQUIREMENTS = [
    ("r1", "Knowledge of Python, or expertise in C++, Java or C#", "kotelezo", "bizonyitek"),
    ("r2", "Studies towards BA or MA degree in computer science and/or a related field", "kotelezo", "bizonyitek"),
    ("r3", "Interest in computer graphics", "kotelezo", "hianyzik"),
    ("r4", "Knowledge and experience of SQLAlchemy/Django frameworks", "elony", "hianyzik"),
    ("r5", "Knowledge of Qt Graphic Framework, Agile software development methods, DVCS tools", "elony", "hianyzik"),
    ("r6", "Ability to deliver on schedule, and work calmly and efficiently under pressure", "kotelezo", "hianyzik"),
]
ANALYSIS = JobAnalysis(
    title="Junior Python Developer",
    company="Puppetworks",
    level="junior",
    language="en",
    requirements=[Requirement(id=id_, text=text, kind=kind) for id_, text, kind, _ in REQUIREMENTS],
    keywords=["Python", "SQL"],
)
TABLE = MatchTable(
    rows=[MatchRow(requirement_id=id_, status=status, evidence="", suggestion="") for id_, _, _, status in REQUIREMENTS],
    summary="",
)

DRAFT_CV = """\
## Szabó Lili

### Education
- **BSc in Computer Science** – currently in 5th semester (2024–), expected graduation: 2027

### Skills
- **Programming:** Python (3 years), SQL, OOP fundamentals, JavaScript, HTML, CSS
- **Tools:** Git, Docker, Linux command line, pytest

- **Bonus Skills:** Actively exploring computer graphics concepts through self-study
- Familiar with SQLAlchemy and Django ORM
"""

DRAFT_LETTER = """\
Dear Hiring Team,

My Python experience includes building a FastAPI-based appointment scheduler for my thesis.

I am keen to learn Qt and computer graphics in a professional environment.

I have hands-on experience with DVCS tools beyond Git.
"""


def _claims():
    return missing_requirement_claims(
        Draft(cv_markdown=DRAFT_CV, cover_letter_markdown=DRAFT_LETTER, change_notes=""),
        ANALYSIS,
        TABLE,
        CV,
        "",
    )


def test_requirement_terms_pick_distinctive_phrases():
    assert "computer graphics" in requirement_terms("Interest in computer graphics")
    assert {"SQLAlchemy", "Django"} <= set(requirement_terms("Knowledge and experience of SQLAlchemy/Django frameworks"))
    assert {"Qt", "DVCS"} <= set(requirement_terms("Knowledge of Qt Graphic Framework, Agile software development methods, DVCS tools"))
    # csupa általános szó: nincs jellegzetes kifejezés, nem okozhat téves törlést
    assert requirement_terms("Ability to deliver on schedule, and work calmly and efficiently under pressure") == []


def test_guard_catches_soft_claims_about_missing_requirements():
    flagged = {(claim.where, claim.text) for claim in _claims()}
    assert ("cv", "**Bonus Skills:** Actively exploring computer graphics concepts through self-study") in flagged
    assert ("cv", "Familiar with SQLAlchemy and Django ORM") in flagged
    assert ("level", "I have hands-on experience with DVCS tools beyond Git.") in flagged


def test_guard_keeps_supported_lines_and_letter_intentions():
    flagged_texts = " ".join(claim.text for claim in _claims())
    assert "Computer Science" not in flagged_texts  # a végzettség-követelmény igazolt, nem nyúlunk hozzá
    assert "Python (3 years)" not in flagged_texts
    assert "keen to learn" not in flagged_texts  # a levélben a jövőbeli szándék megengedett
    assert len(_claims()) == 3


def test_missing_requirements_text_lists_only_missing():
    text = missing_requirements_text(ANALYSIS, TABLE)
    assert "- Interest in computer graphics" in text
    assert "computer science" not in text


# --- tévesen kihagyott elemek: a hurok nem állhat meg, amíg vissza nem kerülnek ------------

def test_loop_continues_until_wrongly_removed_items_are_restored(monkeypatch):
    import asyncio

    from hired import orchestrator
    from hired.mock_llm import MockLLM
    from hired.models import FactCheck, RemovedItem, Review, CriterionScore

    monkeypatch.setattr(config, "MOCK_DELAY", 0)
    writer_inputs: list[dict] = []
    fact_checks = 0

    class Stub(MockLLM):
        async def structured(self, *, agent, system, inputs, schema, effort="medium"):
            nonlocal fact_checks
            if agent == "writer":
                writer_inputs.append(inputs)
            if agent == "fact_checker":
                fact_checks += 1
                missing = [RemovedItem(text="Docker", reason="a hirdetés kéri")] if fact_checks == 1 else []
                return FactCheck(unsupported=[], cleaned_cv_markdown="", cleaned_cover_letter_markdown="",
                                 wrongly_removed=missing)
            if agent == "critic":  # már az 1. körben eléri a célt
                return Review(criteria=[CriterionScore(criterion="x", score=10, reasoning="")], summary="", improvements=[])
            return await super().structured(agent=agent, system=system, inputs=inputs, schema=schema, effort=effort)

    posting = (config.DATA_DIR / "postings" / "4000000001.md").read_text(encoding="utf-8")

    async def go():
        run = orchestrator.Run()
        orchestrator.start(run, orchestrator.apply(run, Stub(), cv_text=CV, projects="", posting_text=posting))
        return [event async for event in run.stream()]

    events = asyncio.run(go())
    assert [e["round"] for e in events if e["type"] == "round_start"] == [1, 2]
    assert "must_restore" not in writer_inputs[0]
    assert "Docker" in writer_inputs[1]["must_restore"]
    result = next(e for e in events if e["type"] == "result")
    assert result["still_missing"] == []


def test_plain_capitalized_words_are_not_terms():
    # Ez okozta a valódi téves törlést: az „Object” miatt kiesett egy „object-oriented” projektsor.
    terms = requirement_terms("Good understanding of the ORM (Object Relational Mapper) approach")
    assert "Object" not in terms and "ORM" in terms
    draft = Draft(
        cv_markdown="- **Timetable Planner** – web app in Python, object-oriented design, pytest tests\n",
        cover_letter_markdown="",
        change_notes="",
    )
    analysis = ANALYSIS.model_copy(update={"requirements": [Requirement(id="o", text="Good understanding of the ORM (Object Relational Mapper) approach", kind="kotelezo")]})
    table = MatchTable(rows=[MatchRow(requirement_id="o", status="hianyzik", evidence="", suggestion="")], summary="")
    assert missing_requirement_claims(draft, analysis, table, CV, "") == []


def test_review_omissions_keeps_only_original_items_and_protects_sections():
    from hired.agents.fact_checker import review_omissions
    from hired.models import RemovedItem

    cv = "# Név\n\n## Tanulmányok\n- Kéttannyelvű gimnáziumi érettségi\n\n## Hobbik\n- Horgászat hétvégente\n\n## Nyelvek\n- német alapfok\n"
    removed = [
        RemovedItem(text="Kéttannyelvű gimnáziumi érettségi", reason="nem kapcsolódik"),
        RemovedItem(text="Horgászat hétvégente", reason="nem kapcsolódik"),
        RemovedItem(text="I am excited to join your team", reason="a levél előző mondata"),  # nem az eredetiből
    ]
    flagged = [
        RemovedItem(text="német alapfok", reason="nyelvtudás"),
        RemovedItem(text="magyar anyanyelvű", reason="kitalált, nincs az eredetiben"),
    ]
    accepted, restore = review_omissions(removed, flagged, cv, "")
    assert [item.text for item in accepted] == ["Horgászat hétvégente"]
    assert {item.text for item in restore} == {"Kéttannyelvű gimnáziumi érettségi", "német alapfok"}


def test_flagged_claims_are_removed_everywhere_but_original_facts_survive(monkeypatch):
    import asyncio

    from hired import orchestrator
    from hired.mock_llm import MockLLM
    from hired.models import Claim, CriterionScore, Draft as D, FactCheck, Review

    monkeypatch.setattr(config, "MOCK_DELAY", 0)

    class Stub(MockLLM):
        async def structured(self, *, agent, system, inputs, schema, effort="medium"):
            if agent == "writer":
                return D(
                    cv_markdown="# Szabó Lili\n- Python (3 év, egyetemi és saját projektek)\n- FastAPI webalkalmazás\n",
                    cover_letter_markdown="Tisztelt Csapat!\n\nMindig betartom a határidőket nyomás alatt is.\n\nÜdvözlettel\n",
                    change_notes="",
                )
            if agent == "fact_checker":
                return FactCheck(
                    unsupported=[
                        # rossz helyet jelöl („cv”), és a megtisztított levélben is benne hagyja
                        Claim(text="Mindig betartom a határidőket nyomás alatt is.", where="cv", reason="nincs az eredetiben"),
                        # téves jelölés: a FastAPI benne van az eredetiben
                        Claim(text="FastAPI", where="cv", reason="téves"),
                    ],
                    cleaned_cv_markdown="",
                    cleaned_cover_letter_markdown="",
                )
            if agent == "critic":
                return Review(criteria=[CriterionScore(criterion="x", score=10, reasoning="")], summary="", improvements=[])
            return await super().structured(agent=agent, system=system, inputs=inputs, schema=schema, effort=effort)

    posting = (config.DATA_DIR / "postings" / "4000000001.md").read_text(encoding="utf-8")

    async def go():
        run = orchestrator.Run()
        orchestrator.start(run, orchestrator.apply(run, Stub(), cv_text=CV, projects="", posting_text=posting))
        return [event async for event in run.stream()]

    result = next(e for e in asyncio.run(go()) if e["type"] == "result")
    assert "határidő" not in result["cover_letter_markdown"]
    assert "FastAPI webalkalmazás" in result["cv_markdown"]


def test_extra_repair_round_when_last_round_still_misses_items(monkeypatch):
    import asyncio

    from hired import orchestrator
    from hired.mock_llm import MockLLM
    from hired.models import FactCheck, RemovedItem

    monkeypatch.setattr(config, "MOCK_DELAY", 0)
    monkeypatch.setattr(config, "MAX_ROUNDS", 1)
    checks = 0

    class Stub(MockLLM):
        async def structured(self, *, agent, system, inputs, schema, effort="medium"):
            nonlocal checks
            if agent == "fact_checker":
                checks += 1
                missing = [RemovedItem(text="német alapfok", reason="nyelv")] if checks == 1 else []
                return FactCheck(unsupported=[], cleaned_cv_markdown="", cleaned_cover_letter_markdown="",
                                 wrongly_removed=missing)
            return await super().structured(agent=agent, system=system, inputs=inputs, schema=schema, effort=effort)

    posting = (config.DATA_DIR / "postings" / "4000000001.md").read_text(encoding="utf-8")

    async def go():
        run = orchestrator.Run()
        orchestrator.start(run, orchestrator.apply(run, Stub(), cv_text=CV, projects="", posting_text=posting))
        return [event async for event in run.stream()]

    events = asyncio.run(go())
    assert [e["round"] for e in events if e["type"] == "round_start"] == [1, 2]  # 1 rendes + 1 javító kör
    assert any(e["type"] == "final_check" for e in events)
    assert checks == 3  # két kör + a záró ellenőrzés


# --- szó nélkül kihagyott sorok ------------------------------------------------------------
# Valós eset: élő futásban az író egy belgyógyászati hirdetéshez úgy hagyta ki az eredeti
# „Hasi ultrahangvizsgálatok … 400 vizsgálat” sort, hogy kihagyásként sem jelezte.

DOCTOR_CV = (config.DATA_DIR / "cv_orvos.md").read_text(encoding="utf-8")
ULTRASOUND = "- Hasi ultrahangvizsgálatok végzése felügyelet mellett (eddig kb. 400 vizsgálat).\n"


def test_silently_dropped_line_is_detected_but_rephrasing_is_allowed():
    from hired.agents.fact_checker import silently_dropped

    tailored = DOCTOR_CV.replace(ULTRASOUND, "").replace(
        "- EKG-értékelés, vérgáz-analízis, centrális vénás kanül behelyezése.",
        "- Diagnosztikai és terápiás eszközök: EKG, vérgáz-analízis, centrális vénás kanül behelyezés.",
    )
    assert [item.text for item in silently_dropped(DOCTOR_CV, tailored, [])] == [ULTRASOUND.strip("- \n")]
    assert silently_dropped(DOCTOR_CV, DOCTOR_CV, []) == []


def test_declared_omission_is_not_flagged_and_changed_numbers_are():
    from hired.agents.fact_checker import silently_dropped
    from hired.models import RemovedItem

    tailored = DOCTOR_CV.replace("- Elsősegélynyújtás és alapellátás 150 résztvevő mellett.\n", "")
    declared = [RemovedItem(text="Elsősegélynyújtás és alapellátás 150 résztvevő mellett.", reason="nem kapcsolódik")]
    assert silently_dropped(DOCTOR_CV, tailored, declared) == []
    # a szám megváltozott (400 → 4000): az eredeti sor nem tekinthető benne lévőnek
    inflated = DOCTOR_CV.replace("eddig kb. 400 vizsgálat", "eddig kb. 4000 vizsgálat")
    assert len(silently_dropped(DOCTOR_CV, inflated, [])) == 1


def test_language_detection_for_demo_files():
    from hired.agents.fact_checker import text_language

    assert text_language(DOCTOR_CV) == "hu"
    assert text_language((config.DATA_DIR / "cv_senior.md").read_text(encoding="utf-8")) == "en"


def test_loop_restores_silently_dropped_line(monkeypatch):
    import asyncio

    from hired import orchestrator
    from hired.mock_llm import MockLLM
    from hired.models import CriterionScore, Draft as D, FactCheck, Review

    monkeypatch.setattr(config, "MOCK_DELAY", 0)
    writer_inputs: list[dict] = []

    class Stub(MockLLM):
        async def structured(self, *, agent, system, inputs, schema, effort="medium"):
            if agent == "writer":
                writer_inputs.append(inputs)
                cv = DOCTOR_CV if "must_restore" in inputs else DOCTOR_CV.replace(ULTRASOUND, "")
                return D(cv_markdown=cv, cover_letter_markdown="Tisztelt Csapat!\n", change_notes="")
            if agent == "fact_checker":
                return FactCheck(unsupported=[], cleaned_cv_markdown="", cleaned_cover_letter_markdown="")
            if agent == "critic":
                return Review(criteria=[CriterionScore(criterion="x", score=10, reasoning="")], summary="", improvements=[])
            return await super().structured(agent=agent, system=system, inputs=inputs, schema=schema, effort=effort)

    posting = (
        "# Belgyógyász rezidens\nVárosi Kórház – Kecskemét\n\n## Feladatok\n"
        "- Belgyógyászati osztályos betegellátás és ügyeleti feladatok ellátása\n"
        "- Részvétel a vizsgálatokban, valamint a hallgatók oktatásában\n\n## Elvárások\n"
        "- Általános orvosi diploma és belgyógyászati gyakorlat\n- Hasi ultrahang ismerete\n"
        "- Jó kommunikációs készség, csapatmunka\n"
    )

    async def go():
        run = orchestrator.Run()
        orchestrator.start(run, orchestrator.apply(run, Stub(), cv_text=DOCTOR_CV, projects="", posting_text=posting))
        return [event async for event in run.stream()]

    events = asyncio.run(go())
    assert [e["round"] for e in events if e["type"] == "round_start"] == [1, 2]
    assert "Hasi ultrahangvizsgálatok" in writer_inputs[1]["must_restore"]
    result = next(e for e in events if e["type"] == "result")
    assert "Hasi ultrahangvizsgálatok" in result["cv_markdown"] and result["still_missing"] == []


# --- tömörítés vs. kihagyás; garantált visszaírás; a legjobb változat marad ----------------
# Valós eset (tanár, élő futás): az író tömörített („Osztályfőnök: 32 fős osztályok…” évszámok
# nélkül) – ez rendben van –, de három sort valóban elhagyott, és háromszori kérésre sem tette
# vissza; a javító körben ráadásul 8-ról 6 pontra rontott.

TEACHER_CV = (config.DATA_DIR / "cv_tanar.md").read_text(encoding="utf-8")
CONDENSED = TEACHER_CV.replace(
    "- Osztályfőnök (2017–2021 és 2022–): 32 fős osztályok, szülői értekezletek, pályaorientáció.",
    "- Osztályfőnök: 32 fős osztályok, szülői értekezletek, pályaorientáció",
).replace(
    "- Emelt szintű matematika érettségire felkészítés; a csoport átlaga 2024-ben 78% volt.",
    "- Emelt matematika érettségi: csoport átlag 78%",
)
DROPPED = "- Heti 2 órás felzárkóztató foglalkozás matematikából a 9. évfolyamnak; a résztvevők év végi átlaga egy jeggyel javult.\n"


def test_condensing_is_allowed_but_real_drops_are_caught():
    from hired.agents.fact_checker import silently_dropped

    assert silently_dropped(TEACHER_CV, CONDENSED, []) == []  # évszámok nélküli tömörítés: rendben
    missing = silently_dropped(TEACHER_CV, CONDENSED.replace(DROPPED, ""), [])
    assert [item.text for item in missing] == [DROPPED.strip("- \n")]


def test_restore_lines_puts_original_line_back_under_its_job():
    from hired.agents.fact_checker import restore_lines, silently_dropped

    tailored = CONDENSED.replace(DROPPED, "").replace(
        "### Középiskolai tanár – Pécsi Városi Gimnázium (2013–)", "**Középiskolai tanár – Pécsi Városi Gimnázium (2013–)**"
    )
    fixed = restore_lines(tailored, TEACHER_CV, silently_dropped(TEACHER_CV, tailored, []))
    job = fixed.index("**Középiskolai tanár"); next_job = fixed.index("### Óraadó tanár")
    assert DROPPED.strip() in fixed[job:next_job]  # a saját munkahelye alá került, nem a végére
    assert silently_dropped(TEACHER_CV, fixed, []) == []


def test_best_draft_is_kept_and_code_restores_what_the_model_would_not(monkeypatch):
    import asyncio

    from hired import orchestrator
    from hired.mock_llm import MockLLM
    from hired.models import CriterionScore, Draft as D, FactCheck, Review

    monkeypatch.setattr(config, "MOCK_DELAY", 0)
    rounds = 0

    class Stubborn(MockLLM):
        async def structured(self, *, agent, system, inputs, schema, effort="medium"):
            nonlocal rounds
            if agent == "writer":
                rounds += 1  # minden körben elhagyja ugyanazt a sort, bárhogy kérjük
                return D(cv_markdown=CONDENSED.replace(DROPPED, ""), cover_letter_markdown=f"Levél {rounds}\n", change_notes="")
            if agent == "fact_checker":
                return FactCheck(unsupported=[], cleaned_cv_markdown="", cleaned_cover_letter_markdown="")
            if agent == "critic":  # 8, 8, 8, majd a javító körben 6
                score = 6 if rounds > config.MAX_ROUNDS else 8
                return Review(criteria=[CriterionScore(criterion="x", score=score, reasoning="")], summary="", improvements=[])
            return await super().structured(agent=agent, system=system, inputs=inputs, schema=schema, effort=effort)

    posting = (
        "# Matematika tanár\nGimnázium – Vác\n\n## Feladatok\n- Matematika tanítása és osztályfőnöki feladatok ellátása\n"
        "- Felzárkóztatás és tehetséggondozás, valamint a diákok érettségire való felkészítése\n\n## Elvárások\n"
        "- Matematika szakos tanári diploma\n- Tapasztalat a felzárkóztatásban és az érettségire felkészítésben\n"
    )

    async def go():
        run = orchestrator.Run()
        orchestrator.start(run, orchestrator.apply(run, Stubborn(), cv_text=TEACHER_CV, projects="", posting_text=posting))
        return [event async for event in run.stream()]

    events = asyncio.run(go())
    result = next(e for e in events if e["type"] == "result")
    assert result["scores"] == [8, 8, 8, 6]
    assert result["final_score"] == 8 and result["reached_target"] is True  # a 6 pontos javító kör nem nyer
    assert result["cover_letter_markdown"] == "Levél 1\n"  # az első, ugyanolyan jó változat maradt
    assert DROPPED.strip() in result["cv_markdown"]  # a kód visszaírta
    assert [item["text"] for item in result["restored_items"]] == [DROPPED.strip("- \n")]
    assert result["still_missing"] == []
    assert any(e["type"] == "auto_restored" for e in events)


def test_fact_check_replacements_edit_only_the_flagged_parts():
    """A tényellenőr csak cseréket küld (nem a teljes szöveget): a kód alkalmazza őket."""
    from hired.models import Claim
    from hired.orchestrator import _replace_claims

    text = "# CV\n\n- Strong SQL competence and Python.\n- Kubernetes-szakértő vagyok.\n- Angol C1  \nVége\n"
    claims = [
        Claim(text="Strong SQL competence", where="cv", reason="túlzás", replacement="SQL"),
        Claim(text="Kubernetes-szakértő vagyok.", where="cv", reason="nincs az eredetiben"),
        Claim(text="Nem szó szerinti idézet", where="cv", reason="x"),
    ]
    assert _replace_claims(text, claims) == "# CV\n\n- SQL and Python.\n- Angol C1  \nVége\n"

    # A levélben a törlés az egész mondatot viszi. Valós eset (demó-főpróba): a mondat közepéről
    # kivágott részlet után „…with peers and mentors, and I. and would welcome…” maradt.
    letter = (
        "Dear Team,\n\nAs a student, I learn best when I can discuss challenges with peers and mentors, "
        "and I enjoy raising blockers with context. I would welcome the opportunity to grow.\n\n"
        "I have solid Python skills.\n\nThank you.\n"
    )
    claims = [
        Claim(text="and I enjoy raising blockers with context", where="level", reason="x"),
        Claim(text="solid Python skills", where="level", reason="x"),
    ]
    assert _replace_claims(letter, claims, whole_sentences=True) == (
        "Dear Team,\n\nI would welcome the opportunity to grow.\n\nThank you.\n"
    )

    # A törlések után legfeljebb egy üres sor marad egymás után (főpróba: négy maradt).
    from hired.models import Draft
    from hired.orchestrator import _tidy_blank_lines

    draft = Draft(cv_markdown="# CV\n\n\n\n- Python\n", cover_letter_markdown="Dear Team,\n\n \n\n\nThank you.\n", change_notes="")
    _tidy_blank_lines(draft)
    assert draft.cv_markdown == "# CV\n\n- Python\n" and draft.cover_letter_markdown == "Dear Team,\n\nThank you.\n"


# --- kitalált elérhetőség (a review találta) ---------------------------------

def test_invented_contacts_are_removed_by_code():
    """Valós eset (data/omniroute_proba_eredmeny.md): az író kicserélte a telefonszámot, és kitalált
    egy LinkedIn-címet. Az eredetiben szereplő elérhetőség más írásmóddal is maradhat."""
    from hired.agents.fact_checker import invented_contacts, strip_contacts

    source = (config.DATA_DIR / "cv_palyakezdo.md").read_text(encoding="utf-8")
    draft = (
        "# Szabó Lili\n"
        "Budapest · szabo.lili@example.com · +36 30 555 0011 · github.com/szabolili-demo\n"
        "## Elérhetőség\n"
        "- Telefonszám: +36 20 123 4567\n"
        "- LinkedIn: linkedin.com/in/szabolili-demo\n"
        "- Python, Node.js, ASP.NET, Django\n"
        "Hívjon: 06 30 555 0011 vagy https://github.com/szabolili-demo/\n"
    )
    invented = invented_contacts(draft, source)
    assert invented == ["+36 20 123 4567", "linkedin.com/in/szabolili-demo"]
    cleaned = strip_contacts(draft, invented)
    assert "123 4567" not in cleaned and "linkedin" not in cleaned and "Telefonszám" not in cleaned
    assert "+36 30 555 0011" in cleaned and "06 30 555 0011" in cleaned and "Node.js, ASP.NET" in cleaned

    # A második AI-review esetei: a mondat közbeni domain nem elérhetőség, egy kitalált link törlése
    # nem rontja el a valódi e-mail-címet, és a külföldi telefonszámot is elkapja.
    source = "# Szabó Lili\nBudapest · szabo.lili@example.com · +36 30 555 0011\n"
    letter = "A hirdetést a profession.hu oldalán láttam.\n"
    assert invented_contacts(letter, source) == []

    line = "Elérhetőség: szabo.lili@example.com · https://example.com · +44 20 7946 0958\n"
    invented = invented_contacts(line, source)
    assert invented == ["+44 20 7946 0958", "https://example.com"]
    assert strip_contacts(line, invented) == "Elérhetőség: szabo.lili@example.com\n"

    # Évszám, dátum, százalék, pénzösszeg nem telefonszám („+1 500 000 000 Ft”: harmadik review).
    assert invented_contacts("2019–2021 · 06/2019 · +20% forgalom · 1 200 000 Ft\n", source) == []
    assert invented_contacts("+1 500 000 000 Ft éves forgalom · +12 500 000 HUF · +12 345 678%\n", source) == []


def test_pipeline_drops_invented_phone_even_if_the_model_misses_it():
    import asyncio

    from hired import orchestrator
    from hired.mock_llm import MockLLM
    from hired.sources import saved_posting

    class InventsPhone:
        mode, model = "test", "test"

        def __init__(self):
            self.mock = MockLLM()

        async def structured(self, *, agent, system, inputs, schema, effort="medium"):
            result = await self.mock.structured(agent=agent, system=system, inputs=inputs, schema=schema, effort=effort)
            if agent == "writer":
                result.cv_markdown += "\n- Telefon: +36 70 999 8877\n"
                result.cover_letter_markdown += "\nElérhetőségem: kamu.cim@pelda.hu\n"
            return result

    async def go():
        run = orchestrator.Run()
        orchestrator.start(run, orchestrator.apply(
            run, InventsPhone(), cv_text=(config.DATA_DIR / "cv_palyakezdo.md").read_text(encoding="utf-8"),
            projects="", posting_text=saved_posting("4000000001"),
        ))
        return [event async for event in run.stream()]

    events = asyncio.run(go())
    result = next(event for event in events if event["type"] == "result")
    assert "999 8877" not in result["cv_markdown"]
    assert "kamu.cim@pelda.hu" not in result["cover_letter_markdown"]
