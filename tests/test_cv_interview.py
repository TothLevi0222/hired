"""Önéletrajz-interjú (chatbot): önéletrajz nélkül érkezőknek – megfogalmazás új adat nélkül,
telefonszám-formázás, mock mód és tartalék."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from hired import config, server
from hired.agents import cv_interviewer
from hired.agents.cv_interviewer import (
    AccentedText,
    CvChatMessage,
    chat_turn,
    format_phones,
    needs_accents,
    same_letters,
    phone_key,
    remove_unconfirmed,
    unconfirmed,
    unsupported_words,
)
from hired.mock_llm import MockLLM
from hired.models import CvChatTurn

ANSWERS = [  # a témák sorrendjében: név, cél, elérhetőség, …
    "Szőke Éva",
    "Junior adatelemző állást keresek. Szeretem a számokat és a rendszerezést.",
    "eva.szoke@example.com, 06301234567, Szeged",
    "Szegedi Tudományegyetem – gazdaságinformatikus BSc, 2022–2025",
    "nincs",
    "- Szakdolgozat: webshop forgalmi adatainak elemzése Pythonnal\n- Költségvetés-táblázat a diákönkormányzatnak",
    "Python, SQL, Excel, B kategóriás jogosítvány",
    "angol – B2, középfokú nyelvvizsga",
    "kész",
]

# Amit a felhasználó elmondott, és egy hű, de megfogalmazott (nem bemásolt) önéletrajz belőle.
SAID = """Szőke Éva
eva.szoke@example.com, 06301234567, Szeged
Junior adatelemző állást keresek. Szeretem a számokat és a rendszerezést.
Szegedi Tudományegyetem, gazdaságinformatikus BSc, 2022-2025, most fejeztem be
Adatrögzítő diákmunka a Pick Szeged Zrt.-nél 2023 nyarán, rendelési adatokat rögzítettem és ellenőriztem Excelben
Szakdolgozat: webshop forgalmi adatainak elemzése Pythonnal, pandas-szal
Python, SQL, Excel, Power BI, B kategóriás jogsi
angol B2 középfokú nyelvvizsga"""

WRITTEN = """# Szőke Éva
eva.szoke@example.com · +36 30 123 4567 · Szeged

## Szakmai összefoglaló
Gazdaságinformatikus BSc-végzettséggel junior adatelemzői pozíciót keresek. Szeretek számokkal dolgozni és adatokat rendszerezni; a szakdolgozatomban webshop-forgalmi adatokat elemeztem Pythonnal.

## Tanulmányok
### Gazdaságinformatikus BSc – Szegedi Tudományegyetem (2022–2025)
- Szakdolgozat: webshop forgalmi adatainak elemzése Python és pandas segítségével

## Munkatapasztalat
### Adatrögzítő (diákmunka) – Pick Szeged Zrt. (2023 nyara)
- Rendelési adatok rögzítése és ellenőrzése Excelben

## Készségek
- Programozás és adatelemzés: Python, SQL
- Irodai szoftverek: Excel, Power BI
- B kategóriás jogosítvány

## Nyelvek
- Angol – B2, középfokú nyelvvizsga
"""


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(config, "MOCK_DELAY", 0)
    monkeypatch.setattr(server, "llm", MockLLM())
    with TestClient(server.app) as test_client:
        yield test_client


def _interview(client: TestClient, answers: list[str]) -> tuple[dict, list[dict]]:
    messages: list[dict] = []
    turn = client.post("/api/cv/chat", json={"messages": [], "cv_markdown": ""}).json()
    messages.append({"role": "bot", "text": turn["reply"], "topic": turn["topic"]})
    for answer in answers:
        messages.append({"role": "user", "text": answer})
        response = client.post("/api/cv/chat", json={"messages": messages, "cv_markdown": turn["cv_markdown"]})
        assert response.status_code == 200
        turn = response.json()
        messages.append({"role": "bot", "text": turn["reply"], "topic": turn["topic"]})
    return turn, messages


# --- végpont, mock mód ------------------------------------------------------------------------


def test_greeting_asks_for_the_name_and_explains_mock_mode(client):
    turn = client.post("/api/cv/chat", json={"messages": []}).json()
    assert turn["topic"] == "nev" and "neved" in turn["reply"]
    assert turn["cv_markdown"] == "" and not turn["done"]
    assert "szó szerint" in turn["note"] and "AI-mód" in turn["note"]


def test_mock_interview_builds_a_full_cv(client):
    turn, messages = _interview(client, ANSWERS)
    assert turn["done"] and turn["topic"] == "kesz"
    asked = [message["topic"] for message in messages if message["role"] == "bot"]
    assert asked == cv_interviewer.TOPIC_IDS + ["kesz"]
    cv = turn["cv_markdown"]
    assert cv.startswith("# Szőke Éva\n")
    # a telefonszám a magyar szabvány szerint
    assert "eva.szoke@example.com · +36 30 123 4567 · Szeged" in cv
    assert "## Tanulmányok\n- Szegedi Tudományegyetem – gazdaságinformatikus BSc, 2022–2025" in cv
    assert "## Munkatapasztalat" not in cv  # „nincs” → üres szakasz nem kerül bele
    assert "- SQL" in cv and "- B kategóriás jogosítvány" in cv
    assert "## Egyéb" not in cv  # a „kész” nem tartalom
    assert unconfirmed(cv, "\n".join(ANSWERS)) == []
    assert "jóváhagy" in turn["reply"]  # a végén jóváhagyást kér


def test_finished_cv_goes_through_the_normal_pipeline(client):
    turn, _ = _interview(client, ANSWERS)
    keyword = client.post("/api/cv/keyword", json={"cv_text": turn["cv_markdown"]})
    assert keyword.status_code == 200 and keyword.json()["keyword"]
    started = client.post(
        "/api/apply",
        json={"cv_text": turn["cv_markdown"], "posting_text": "Junior adatelemző\n\nElvárások:\n- Python\n- SQL\n- angol nyelvtudás"},
    )
    assert started.status_code == 200


def test_rejects_unknown_roles_and_oversized_conversations(client):
    bad_role = client.post("/api/cv/chat", json={"messages": [{"role": "system", "text": "x"}]})
    assert bad_role.status_code == 422
    huge = [{"role": "user", "text": "a" * 60_000}, {"role": "user", "text": "b" * 60_000}]
    assert client.post("/api/cv/chat", json={"messages": huge}).status_code == 422


# --- telefonszám --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "given, expected",
    [
        ("06301234567", "+36 30 123 4567"),
        ("+36 30/123-4567", "+36 30 123 4567"),
        ("30 123 4567", "+36 30 123 4567"),
        ("(06 30) 123 4567", "+36 30 123 4567"),
        ("0036 1 234 5678", "+36 1 234 5678"),
        ("06-62-123-456", "+36 62 123 456"),
        ("+49 151 12345678", "+49 151 12345678"),  # külföldi szám: marad
    ],
)
def test_phone_numbers_get_the_hungarian_format(given, expected):
    assert format_phones(given) == expected


def test_years_dates_and_postcodes_are_not_phone_numbers():
    text = "Tel.: (06301234567), született 1998.06.15, 6720 Szeged, 2019-2023, 1998 - 2002, azonosító 12345678"
    assert format_phones(text) == (
        "Tel.: (+36 30 123 4567), született 1998.06.15, 6720 Szeged, 2019-2023, 1998 - 2002, azonosító 12345678"
    )
    assert phone_key("1998-2002") is None and phone_key("12345678") is None


# --- tényvédelem ----------------------------------------------------------------------------


def test_rephrased_and_expanded_cv_is_accepted():
    """Megfogalmazás, kifejtés, csoportosítás, más telefonszám-forma: mind a felhasználó adata."""
    assert unconfirmed(WRITTEN, SAID) == []


@pytest.mark.parametrize(
    "invented, kind",
    [
        ("- Napi 200 rendelés feldolgozása", "number"),
        ("- Riportok készítése Tableau-ban", "term"),
        ("- Kapcsolattartás a Microsoft partnereivel", "name"),
        ("Precíz, megbízható csapatjátékos vagyok.", "claim"),
        ("- Haladó szintű SQL-tudás", "claim"),
        ("eva@gmail.com · +36 20 999 8888", "contact"),
    ],
)
def test_invented_facts_are_detected(invented, kind):
    cv = WRITTEN.replace("- Rendelési adatok rögzítése", f"{invented}\n- Rendelési adatok rögzítése")
    assert kind in {found_kind for found_kind, _ in unconfirmed(cv, SAID)}


def test_embellished_sentences_and_inverted_meaning_are_detected():
    """Az éles próbán (gpt-oss-20b) született hibák: az összefoglaló saját állításai és a „pandas-szal”
    helyett „pandasnélkül”. Csak a hibás mondat megy ki, a sor többi mondata marad."""
    summary = (
        "Gazdaságinformatikus BSc-végzettséggel junior adatelemzői pozíciót keresek. Python, SQL, Power BI "
        "és Excel kombinációjával konkrét riportokon, vizualizációkon és elemzéseken dolgozik, fókuszban az "
        "adatelemzői szakirányra."
    )
    cv = WRITTEN.replace(
        WRITTEN.split("## Szakmai összefoglaló\n")[1].split("\n")[0], summary
    ).replace("Python és pandas segítségével", "Pythonon és pandasnélkül")
    found = unconfirmed(cv, SAID)
    assert ("claim", "pandasnélkül") in found
    flagged = [text for kind, text in found if kind == "sentence"]
    # tagmondat-szint: csak a kitalált tagmondatok mennek ki, mind a második mondatból
    assert flagged and all(text in summary.split(". ", 1)[1] for text in flagged)
    cleaned = remove_unconfirmed(cv, found)
    assert "Gazdaságinformatikus BSc-végzettséggel junior adatelemzői pozíciót keresek." in cleaned
    assert "riportokon" not in cleaned and "pandasnélkül" not in cleaned


def test_language_level_cannot_move_to_another_language():
    """Éles próba (gpt-oss-20b): „angol középfokú nyelvvizsga B2, német alapfok” → „Német: alapfokú
    nyelvvizsga”. Minden szót mondott a felhasználó, de a nyelvvizsga az angolé volt."""
    said = "angol középfokú nyelvvizsga B2, német alapfok"
    cv = "## Nyelvek\n- Angol: B2 – középfokú nyelvvizsga\n- Német: alapfokú nyelvvizsga\n"
    found = unconfirmed(cv, said)
    assert found == [("item", "Német: alapfokú nyelvvizsga")]
    assert remove_unconfirmed(cv, found) == "## Nyelvek\n- Angol: B2 – középfokú nyelvvizsga"
    assert unconfirmed("## Nyelvek\n- Angol – B2, középfokú nyelvvizsga\n- Német – alapfok\n", said) == []
    # egy nyelv leírása vesszővel tagolva is egy nyelvé (korábban téves riasztás volt)
    said = "angol – B2, középfokú nyelvvizsga"
    assert unconfirmed("## Nyelvek\n- angol – B2, középfokú nyelvvizsga\n", said) == []
    assert unconfirmed("## Nyelvek\n- Angol: B2 (középfokú nyelvvizsga)\n", said) == []


def test_half_invented_summary_sentence_is_detected():
    """Éles próba: a mondat fele a felhasználóé, a másik fele a modellé – ez sem maradhat."""
    sentence = (
        "Gazdaságinformatikusként adatrögzítőként dolgoztam a Pick Szeged Zrt.-nél, ahol rengeteg "
        "adatkezelő feladatot végeztem Excel és bizonyítékok elemzésével."
    )
    cv = WRITTEN.replace("Szeretek számokkal dolgozni", sentence + " Szeretek számokkal dolgozni")
    found = unconfirmed(cv, SAID)
    # a kitalált fele megy ki, a felhasználó adataiból álló fele marad
    assert ("sentence", "ahol rengeteg adatkezelő feladatot végeztem Excel és bizonyítékok elemzésével") in found
    cleaned = remove_unconfirmed(cv, found)
    assert "Gazdaságinformatikusként adatrögzítőként dolgoztam a Pick Szeged Zrt.-nél" in cleaned
    assert "bizonyítékok" not in cleaned


def test_claim_level_check_catches_short_and_recombined_claims():
    """Az 1. lépés felmérésében átcsúszott minták: rövid tétel, betűvel írt szám, vezetés, kisbetűs eszköz,
    két külön válasz nevei egy állításban, visszavont adat."""
    cases = {
        "- Új kollégák betanítása": "sentence",
        "- Hatfős csapatban dolgoztam": "sentence",
        "- A csapat vezetése": "sentence",
        "- Felületek tervezése figmában": "sentence",
    }
    for line, kind in cases.items():
        cv = WRITTEN.replace("- Rendelési adatok rögzítése", f"{line}\n- Rendelési adatok rögzítése")
        assert kind in {k for k, _t in unconfirmed(cv, SAID)}, line
    said = "Pénztáros voltam a Tescóban.\nSzakdolgozat: webshop React-tal."
    assert unconfirmed("## Projektek\n- A Tesco webshopjának React-alapú fejlesztése\n", said)
    assert unconfirmed("## Projektek\n- Webshop fejlesztése Reacttal\n", said) == []
    said = "Recepciós voltam az Aranyhíd Hotelben.\nBocsi, a cég neve nem Aranyhíd Hotel, hanem Ezüsthíd Hotel."
    assert ("retracted", "Aranyhíd") in unconfirmed("### Recepciós – Aranyhíd Hotel\n", said)
    assert unconfirmed("### Recepciós – Ezüsthíd Hotel\n", said) == []


class _NeverDone:
    """„Modell”, amely mindig ugyanazt a vázlatot adja, és sosem zár le magától."""

    mode = model = "test"

    def __init__(self, cv: str) -> None:
        self.cv, self.inputs = cv, []

    async def structured(self, *, agent, inputs, **_kwargs):
        if agent == "accent_restorer":
            return AccentedText(text=inputs["text"])
        self.inputs.append(inputs)
        return CvChatTurn(reply="Még valami?", topic="egyeb", cv_markdown=self.cv, done=False)


@pytest.mark.anyio
async def test_done_first_lists_what_is_missing_then_closes():
    """Lezárás előtt egyszer felsorolja a hiányzó témákat; a következő „kész” után zár."""
    messages = MESSAGES + [CvChatMessage(role="bot", text="Egyéb?", topic="egyeb"), CvChatMessage(role="user", text="kész")]
    turn, _ = await chat_turn(_NeverDone("# Kiss Anna\nanna@example.com\n"), list(messages), "")
    assert not turn.done and turn.topic == "kesz"
    assert turn.reply.startswith("Mielőtt lezárom") and "tanulmányok" in turn.reply and "név" not in turn.reply
    messages += [CvChatMessage(role="bot", text=turn.reply, topic="kesz"), CvChatMessage(role="user", text="kesz")]
    turn, _ = await chat_turn(_NeverDone("# Kiss Anna\nanna@example.com\n"), list(messages), "")
    assert turn.done and turn.topic == "kesz" and "jóváhagy" in turn.reply


@pytest.mark.anyio
async def test_nothing_missing_closes_at_once_and_nincs_tobb_does_not_close():
    cv = ("# Kiss Anna\nanna@example.com\n\n## Szakmai összefoglaló\nAdatelemző.\n\n## Tanulmányok\n- SZTE\n\n"
          "## Munkatapasztalat\n- Tesco\n\n## Projektek\n- Webshop\n\n## Készségek\n- Excel\n\n## Nyelvek\n- Angol\n\n"
          "## Egyéb\n- Önkéntes\n")
    llm = _NeverDone(cv)
    # a „nincs több” egy rákérdezésre adott válasz, nem az interjú vége
    messages = MESSAGES + [
        CvChatMessage(role="bot", text="Mesélj!", topic="tapasztalat"),
        CvChatMessage(role="user", text="Adatelemző leszek; SZTE; Tesco; Webshop; Excel; angol; önkéntes"),
        CvChatMessage(role="bot", text="Van még?", topic="projektek"), CvChatMessage(role="user", text="nincs több"),
    ]
    turn, _ = await chat_turn(llm, list(messages), cv)
    assert not turn.done and turn.reply == "Még valami?"
    messages[-1] = CvChatMessage(role="user", text="kész")
    turn, _ = await chat_turn(llm, list(messages), cv)
    assert turn.done and "jóváhagy" in turn.reply
    # a modell megkapja, mi van meg és mi hiányzik
    assert "tanulmanyok" in llm.inputs[0]["covered_topics"]


@pytest.mark.anyio
async def test_reversed_date_range_is_asked_back():
    assert cv_interviewer.date_question("raktáros 2021-2019 között").startswith("A(z) „2021–2019”")
    assert cv_interviewer.date_question("2019–2021, és 2019 óta jelenleg is") == ""
    messages = MESSAGES + [CvChatMessage(role="bot", text="Munka?", topic="tapasztalat"),
                           CvChatMessage(role="user", text="Raktáros voltam a Lidlnél 2021-2019")]
    turn, _ = await chat_turn(_NeverDone("# Kiss Anna\n"), messages, "")
    assert "Melyik a helyes?" in turn.reply and not turn.done


@pytest.mark.anyio
async def test_correction_changes_only_the_affected_part():
    before = "# Kiss Anna\n\n## Munkatapasztalat\n### Recepciós – Aranyhíd Hotel (2020–2023)\n- Vendégek fogadása\n"
    messages = MESSAGES + [
        CvChatMessage(role="bot", text="Munka?", topic="tapasztalat"),
        CvChatMessage(role="user", text="Recepciós voltam az Aranyhíd Hotelben 2020-2023, vendégeket fogadtam."),
        CvChatMessage(role="bot", text="Projekt?", topic="projektek"),
        CvChatMessage(role="user", text="Bocsi, a cég neve nem Aranyhíd Hotel, hanem Ezüsthíd Hotel."),
    ]
    # a modell közben az egész önéletrajzot átírná – ezt nem vesszük át
    turn, note = await chat_turn(_ScriptedLLM("# Kiss Anna\n\n## Egyéb\n- Valami egészen más\n"), messages, before)
    assert turn.cv_markdown == before.replace("Aranyhíd", "Ezüsthíd")
    assert "Javítottam: „Aranyhíd Hotel” → „Ezüsthíd Hotel”." in note


def test_hungarian_conventions_and_language_level_table():
    cv = (
        "# Kiss Anna\n\n## Munkatapasztalat\n### Eladó – Spar (2015-2017)\n- Pénztár\n"
        "### Raktáros – Lidl (2018 - jelenleg)\n- Leltár\n\n## Tanulmányok\n### Érettségi – Gimnázium (2011-2015)\n\n"
        "## Nyelvek\n- Angol – középfokú nyelvvizsga\n- Német – alapfok\n"
    )
    out = cv_interviewer.apply_conventions(cv_interviewer.add_exam_levels(cv))
    # fordított időrend, egységes kötőjel; két munkahely → a tapasztalat marad elöl
    assert out.index("Lidl (2018–jelenleg)") < out.index("Spar (2015–2017)") < out.index("## Tanulmányok")
    # a táblázat csak nyelvvizsgához ad szintet, az „alapfok” önmagában nem nyelvvizsga
    assert "- Angol – középfokú nyelvvizsga (B2)" in out and "- Német – alapfok\n" in out + "\n"
    # pályakezdő (egy munkahely): a tanulmányok kerülnek előre
    junior = "# Kiss Anna\n\n## Munkatapasztalat\n### Eladó – Spar (2023)\n\n## Tanulmányok\n### BSc – SZTE (2020–2024)\n"
    assert cv_interviewer.apply_conventions(junior).index("## Tanulmányok") < cv_interviewer.apply_conventions(
        junior
    ).index("## Munkatapasztalat")
    # a modell nem következtethet szintre: a „B2” csak a táblázatból jöhet
    assert ("term", "B2") in unconfirmed("## Nyelvek\n- Angol – B2\n", "angol, elég jól beszélem")


@pytest.mark.anyio
async def test_two_skips_in_a_row_move_on_to_the_next_missing_topic():
    """Éles mérés: a modell rossz címkével ugyanazt kérdezte, a „nincs több” rossz témához számított."""
    stuck = _NeverDone("# Kiss Anna\nanna@example.com\n")
    messages = MESSAGES + [
        CvChatMessage(role="bot", text="Milyen cégnél?", topic="elerhetoseg"), CvChatMessage(role="user", text="nincs több"),
        CvChatMessage(role="bot", text="Milyen cégnél?", topic="elerhetoseg"), CvChatMessage(role="user", text="nincs több"),
    ]
    turn, _ = await chat_turn(stuck, messages, "# Kiss Anna\nanna@example.com\n")
    assert turn.topic == "cel" and turn.reply == "Milyen munkát vagy pozíciót keresel?"


@pytest.mark.anyio
async def test_contradicting_year_is_asked_back_and_cv_is_not_changed():
    """Éles mérés: „2019–2021 a Lidlnél”, később „a Lidlnél 2020-ban kezdtem” – a modell nem kérdezett vissza."""
    before = "# Kiss Anna\n\n## Munkatapasztalat\n### Raktáros – Lidl (2019–2021)\n"
    messages = MESSAGES + [
        CvChatMessage(role="bot", text="Munka?", topic="tapasztalat"),
        CvChatMessage(role="user", text="2019-2021 raktáros voltam a Lidlnél."),
        CvChatMessage(role="bot", text="Projekt?", topic="projektek"),
        CvChatMessage(role="user", text="Most jut eszembe, a Lidlnél 2020-ban kezdtem."),
    ]
    turn, _ = await chat_turn(_ScriptedLLM("# Kiss Anna\n\n## Munkatapasztalat\n### Raktáros – Lidl (2020–2021)\n"), messages, before)
    assert turn.reply.startswith("Korábban azt írtad") and "Lidl" in turn.reply and "Melyik a helyes?" in turn.reply
    assert "(2019–2021)" in turn.cv_markdown and not turn.done
    # a visszakérdezésre adott választ már nem kérdezi újra
    messages += [CvChatMessage(role="bot", text=turn.reply, topic=turn.topic),
                 CvChatMessage(role="user", text="2020-ban kezdtem, a 2019 elírás volt.")]
    turn, _ = await chat_turn(_ScriptedLLM("# Kiss Anna\n\n## Munkatapasztalat\n### Raktáros – Lidl (2020–2021)\n"), messages, before)
    assert not turn.reply.startswith("Korábban") and "(2020–2021)" in turn.cv_markdown
    # új adat ugyanarról a helyről, dátumállítás nélkül: nincs visszakérdezés
    assert cv_interviewer.contradiction_question(messages[:-3] + [
        CvChatMessage(role="bot", text="?", topic="projektek"),
        CvChatMessage(role="user", text="A Lidlben 2020-ban kaptam egy díjat."),
    ]) == ""


def test_progress_and_skipped_topics_are_counted_by_code():
    messages = [
        CvChatMessage(role="bot", text="Neved?", topic="nev"), CvChatMessage(role="user", text="Kiss Anna"),
        CvChatMessage(role="bot", text="Munka?", topic="tapasztalat"), CvChatMessage(role="user", text="nincs"),
    ]
    cv = "# Kiss Anna\nanna@example.com\n\n## Projektek\ntbd\n"
    assert cv_interviewer.covered_topics(messages, cv) == {"nev", "elerhetoseg", "tapasztalat"}
    assert cv_interviewer.progress(messages, cv) == "3/9"


def test_headings_and_skill_lists_must_use_the_users_words():
    cv = (WRITTEN.replace("(2022–2025)", "(2022–2025, kitüntetéses diploma)")
          .replace("- Irodai szoftverek: Excel, Power BI", "- Irodai szoftverek: Excel, Power BI, Word")
          .replace("- Angol – B2, középfokú nyelvvizsga", "- Angol – B2, középfokú nyelvvizsga\n- Német – alapfok"))
    found = {text for _, text in unconfirmed(cv, SAID)}
    assert {"kitüntetéses", "diploma", "Word", "alapfok"} <= found
    cleaned = remove_unconfirmed(cv, unconfirmed(cv, SAID))
    assert "### Gazdaságinformatikus BSc – Szegedi Tudományegyetem (2022–2025)\n" in cleaned
    assert "- Irodai szoftverek: Excel, Power BI\n" in cleaned
    assert "- Német" not in cleaned and "- Angol – B2" in cleaned


def test_unsupported_words_still_reports_new_words():
    said = "Szakdolgozatom a webshop forgalmi adatainak elemzése volt Pythonnal. SQL-t is használtam."
    assert unsupported_words("## Projektek\n- Szakdolgozat: webshop forgalmi adatok elemzése, Python, SQL", said) == []
    assert unsupported_words("- Csapatjátékos", "Csapatban dolgoztam.") == ["csapatjátékos"]


class _ScriptedLLM:
    """„Modell”, amely sorban adja vissza a megadott vázlatokat (az első hívás, a javítókör…)."""

    mode = "test"
    model = "test"

    def __init__(self, *drafts: str) -> None:
        self.drafts = list(drafts)
        self.inputs: list[dict] = []

    async def structured(self, *, agent, inputs, **_kwargs):
        if agent == "accent_restorer":
            return AccentedText(text=inputs["text"])
        self.inputs.append(inputs)
        cv = self.drafts.pop(0) if len(self.drafts) > 1 else self.drafts[0]
        return CvChatTurn(reply="Mi a következő?", topic="cel", cv_markdown=cv, done=False)


MESSAGES = [
    CvChatMessage(role="bot", text="Neved?", topic="nev"),
    CvChatMessage(role="user", text="Kiss Anna"),
    CvChatMessage(role="bot", text="Elérhetőség?", topic="elerhetoseg"),
    CvChatMessage(role="user", text="anna@example.com, 06 20 123 4567, Szeged"),
]


@pytest.mark.anyio
async def test_faithful_draft_is_kept_and_phone_formatted():
    llm = _ScriptedLLM("# Kiss Anna\nSzeged · anna@example.com · 06201234567\n")
    turn, note = await chat_turn(llm, MESSAGES, "")
    assert turn.cv_markdown == "# Kiss Anna\nSzeged · anna@example.com · +36 20 123 4567\n"
    assert note == "" and len(llm.inputs) == 1


@pytest.mark.anyio
async def test_removed_claim_is_asked_once_and_not_written_back():
    """Egy kör egy modellhívás (nincs javítókör). A kivett állításra a chat rákérdez, a következő körben a
    modell bemenetként kapja, hogy ne írja vissza, és a rákérdezés nem ismétlődik minden körben."""
    clean = "# Kiss Anna\nanna@example.com · +36 20 123 4567 · Szeged\n"
    llm = _ScriptedLLM(clean + "\n## Szakmai összefoglaló\nMegbízható, 5 év tapasztalattal.\n")
    turn, _ = await chat_turn(llm, list(MESSAGES), "")
    assert turn.cv_markdown == clean and len(llm.inputs) == 1
    assert turn.reply.startswith("Kivettem, hogy „")
    messages = MESSAGES + [CvChatMessage(role="bot", text=turn.reply, topic=turn.topic),
                           CvChatMessage(role="user", text="nincs több")]
    turn, note = await chat_turn(llm, messages, clean)
    assert "Megbízható" in llm.inputs[-1]["rejected_claims"] or "5" in llm.inputs[-1]["rejected_claims"]
    assert not turn.reply.startswith("Kivettem") and "nem te mondtad" in note


@pytest.mark.anyio
async def test_invented_fact_that_stays_is_removed_and_reported():
    draft = (
        "# Kiss Anna\nanna@example.com · +36 20 123 4567 · Szeged\n\n## Szakmai összefoglaló\n"
        "Megbízható, 5 év tapasztalattal.\nSzegedi.\n"
    )
    turn, note = await chat_turn(_ScriptedLLM(draft), MESSAGES, "")
    assert "Megbízható" not in turn.cv_markdown and "Szeged" in turn.cv_markdown
    assert "nem te mondtad" in note and "„Megbízható”" in note and "„5”" in note
    # a chatben rá is kérdez, a következő kérdés előtt
    assert turn.reply.startswith("Kivettem, hogy „") and "visszateszem" in turn.reply
    assert turn.reply.endswith("Mi a következő?")


# --- ékezetek ---------------------------------------------------------------------------------


def test_accentless_answers_are_recognised():
    assert needs_accents("szoke eva, szeged")
    assert not needs_accents("Szőke Éva")  # már ékezetes
    assert not needs_accents("nincs") and not needs_accents("kész")
    assert not needs_accents("12")  # nincs benne szó


@pytest.mark.parametrize(
    "accented, ok",
    [
        ("Szőke Éva, eva.szoke@example.com, 06301234567, Szeged", True),
        ("Szőke Éva, éva.szőke@example.com, 06301234567, Szeged", False),  # az e-mail-cím nem változhat
        ("Szőke Éva, eva.szoke@example.com, 06301234568, Szeged", False),  # a szám sem
        ("Szőke Éva, eva.szoke@example.com, 06301234567, Szeged város", False),  # új szó
        ("Szőke Edit, eva.szoke@example.com, 06301234567, Szeged", False),  # más név
    ],
)
def test_accent_restoration_may_only_add_accents(accented, ok):
    assert same_letters("szoke eva, eva.szoke@example.com, 06301234567, szeged", accented) is ok


class _AccentLLM:
    """„Modell”: az ékezetesítő a megadott szöveget adja, az interjú a kapott beszélgetésből dolgozik."""

    mode = "test"
    model = "test"

    def __init__(self, accented: str) -> None:
        self.accented = accented
        self.conversations: list[str] = []

    async def structured(self, *, agent, inputs, **_kwargs):
        if agent == "accent_restorer":
            return AccentedText(text=self.accented)
        self.conversations.append(inputs["conversation"])
        return CvChatTurn(reply="Elérhetőség?", topic="elerhetoseg", cv_markdown="# Szőke Éva\n", done=False)


@pytest.mark.anyio
async def test_accentless_answer_is_accented_before_the_interview():
    llm = _AccentLLM("Szőke Éva")
    messages = [CvChatMessage(role="bot", text="Neved?", topic="nev"), CvChatMessage(role="user", text="szoke eva")]
    turn, note = await chat_turn(llm, messages, "")
    assert messages[-1].text == "Szőke Éva" and "Szőke Éva" in llm.conversations[0]
    assert turn.cv_markdown == "# Szőke Éva\n" and note == ""


@pytest.mark.anyio
async def test_accent_restoration_that_changes_content_is_ignored():
    llm = _AccentLLM("Szőke Edit")
    messages = [CvChatMessage(role="bot", text="Neved?", topic="nev"), CvChatMessage(role="user", text="szoke eva")]
    await chat_turn(llm, messages, "")
    assert messages[-1].text == "szoke eva"


def test_endpoint_returns_the_accented_answer(client, monkeypatch):
    monkeypatch.setattr(server, "llm", _AccentLLM("Szőke Éva"))
    messages = [{"role": "bot", "text": "Neved?", "topic": "nev"}, {"role": "user", "text": "szoke eva"}]
    turn = client.post("/api/cv/chat", json={"messages": messages}).json()
    assert turn["accented_user_text"] == "Szőke Éva"
    # ha nem változott semmi, a mező nincs ott
    messages[-1]["text"] = "Szőke Éva"
    assert "accented_user_text" not in client.post("/api/cv/chat", json={"messages": messages}).json()


class _BrokenLLM:
    mode = "test"
    model = "test"

    async def structured(self, **_kwargs):
        raise RuntimeError("nincs hálózat")


def test_model_failure_keeps_the_written_cv(client, monkeypatch):
    """Ha a modell nem válaszol, a szabályalapú kérdező kérdez tovább, de a már megfogalmazott
    önéletrajzot nem cseréli le a válaszok szó szerinti másolatára."""
    monkeypatch.setattr(server, "llm", _BrokenLLM())
    messages = [{"role": "bot", "text": "Neved?", "topic": "nev"}, {"role": "user", "text": "Kiss Anna"}]
    turn = client.post("/api/cv/chat", json={"messages": messages, "cv_markdown": "# Kiss Anna\n"}).json()
    assert turn["topic"] == "cel" and turn["cv_markdown"] == "# Kiss Anna\n"
    assert "nem válaszolt" in turn["note"]
    # ha még nincs önéletrajz, a válaszok szó szerint kerülnek bele
    turn = client.post("/api/cv/chat", json={"messages": messages}).json()
    assert turn["cv_markdown"].startswith("# Kiss Anna") and "szó szerint" in turn["note"]


def test_cv_keeps_growing_while_the_model_is_down(client, monkeypatch):
    """Ha a modell tartósan nem érhető el, a szó szerinti vázlat minden körben bővül (nem fagy be)."""
    monkeypatch.setattr(server, "llm", _BrokenLLM())
    turn, _ = _interview(client, ANSWERS[:4])
    cv = turn["cv_markdown"]
    assert cv.startswith("# Szőke Éva") and "+36 30 123 4567" in cv and "## Tanulmányok" in cv


# --- a complete-live-2 hibái (2026-12-05): ismétlődés, nyers sor, félig átvezetett javítás ---------------


def _conv(*pairs: tuple[str, str, str]) -> list:
    return [cv_interviewer.CvChatMessage(role=role, text=text, topic=topic) for role, text, topic in pairs]


def test_correction_reaches_earlier_answers_and_asides_stay_out_of_the_floor():
    messages = _conv(
        ("bot", "Volt már munkád?", "tapasztalat"),
        ("user", "2020-2023 recepciós voltam az Aranyhíd Hotelben, vendégeket fogadtam.", ""),
        ("bot", "Milyen programokat ismersz?", "keszsegek"),
        ("user", "Bocsi, a cég neve nem Aranyhíd Hotel, hanem Ezüsthíd Hotel.", ""),
        ("bot", "Milyen nyelveken beszélsz?", "nyelvek"),
        ("user", "Most jut eszembe, a Lidlnél 2020-ban kezdtem.", ""),
    )
    sources = cv_interviewer.source_messages(messages)
    assert "recepciós voltam az Ezüsthíd Hotelben" in sources[1].text  # nem csonkul („az Hotelben”)
    floor = [m.text for m in cv_interviewer.floor_messages(messages) if m.role == "user"]
    assert floor == ["2020-2023 recepciós voltam az Ezüsthíd Hotelben, vendégeket fogadtam.", "", ""]


def test_contradiction_needs_the_whole_place_name():
    # „Szegedi Vízmű” nem ugyanaz, mint „Szegedi Tudományegyetem” – élesben ez téves visszakérdezés volt
    messages = _conv(
        ("bot", "Milyen iskolát végeztél?", "tanulmanyok"),
        ("user", "Szegedi Tudományegyetem, gazdálkodás BSc, 2020-2024", ""),
        ("bot", "Volt már munkád?", "tapasztalat"),
        ("user", "2023 nyarán gyakornok voltam a Szegedi Vízműnél.", ""),
    )
    assert cv_interviewer.contradiction_question(messages) == ""
    messages += _conv(("bot", "Projekt?", "projektek"), ("user", "A Szegedi Tudományegyetemen 2019-ben kezdtem.", ""))
    assert cv_interviewer.contradiction_question(messages).startswith(cv_interviewer.CONTRADICTION_START)


def test_contacts_stay_letter_exact_after_proofreading():
    # élesben a nyelvi ellenőr a sor elején nagybetűsítette az e-mailt: „Nora.balogh@example.com”
    turn = CvChatTurn(reply="Kész.", topic="kesz", cv_markdown="# Balogh Nóra\nNora.balogh@example.com · +36 70 777 8899",
                      cv_data={"contacts": ["Nora.balogh@example.com", "+36 70 777 8899"]})
    cv_interviewer.exact_contacts(turn, ["nora.balogh@example.com, 06 70 777 8899, Eger"])
    assert "nora.balogh@example.com · +36 70 777 8899" in turn.cv_markdown
    assert turn.cv_data["contacts"] == ["nora.balogh@example.com", "+36 70 777 8899"]


def test_closing_answer_goes_to_its_topic():
    # fix-live-1: „Mielőtt lezárom: … – projektek, nyelvek” → „angol B2” a Projektek alá került
    messages = _conv(
        ("bot", "Mielőtt lezárom: ezekről még nem írtál – projektek, nyelvek. Ha szeretnéd, írd meg most őket.", "kesz"),
        ("user", "angol B2", ""),
    )
    md = cv_interviewer.assemble_cv(messages)
    assert "angol B2" in md.split("## Nyelvek", 1)[-1] and "## Projektek" not in md


def test_goal_from_a_multi_topic_answer_and_loop_closes_when_nothing_is_missing(monkeypatch):
    # fix-live-1 tobb_tema: a cél az első válaszban volt, és 30 kör „nincs több” után sem zárult le
    assert cv_interviewer.goal_clause(["szoke eva vagyok, szeged, eva.szoke@example.com, frontend allast keresek"]) == \
        "Frontend allast keresek."
    messages = _conv(("bot", "Van még valami?", "keszsegek"), ("user", "nincs több", ""),
                     ("bot", "Van még valami?", "keszsegek"), ("user", "nincs több", ""))
    turn = CvChatTurn(reply="Van még valami?", topic="keszsegek", cv_markdown="# X", done=False)
    monkeypatch.setattr(cv_interviewer, "missing_topics", lambda *_a: [])  # minden téma megvan
    cv_interviewer._break_loop(turn, messages)
    assert turn.done and turn.topic == "kesz"


def test_repeated_closing_question_uses_its_own_answer():
    # kódátnézés: azonos szövegű lezáró kérdésnél a második kör is az első választ nézte
    gate = "Mielőtt lezárom: ezekről még nem írtál – projektek, nyelvek. Ha szeretnéd, írd meg most őket."
    messages = _conv(("bot", gate, "kesz"), ("user", "Sudoku-megoldó Pythonban", ""),
                     ("bot", gate, "kesz"), ("user", "angol B2", ""))
    answers = cv_interviewer.answered_topics(messages)
    assert "angol B2" in answers.get("nyelvek", []) and "Sudoku-megoldó Pythonban" in answers.get("projektek", [])


def test_backup_after_timeout_still_adds_the_users_facts():
    # fix-live-2: a modell 10 körből 8-szor időtúllépett, a tartalék a régi önéletrajzot hagyta – tanulmány, cél hiányzott
    from hired.models import CvData
    messages = _conv(
        ("bot", "Milyen munkát keresel?", "cel"), ("user", "Junior Python fejlesztő gyakornoki helyet keresek.", ""),
        ("bot", "Milyen iskolát végeztél?", "tanulmanyok"),
        ("user", "Debreceni Egyetem, programtervező informatikus BSc, 2023 óta", ""),
    )
    previous = CvData(name="Kiss Bence", projects=[])
    turn = CvChatTurn(reply="Volt már munkád?", topic="tapasztalat", cv_markdown="", done=False)
    turn, _note = cv_interviewer.backup_turn(turn, messages, "# Kiss Bence\n\n## Készségek\n- Python", "Időtúllépés", previous)
    assert "Junior Python fejlesztő" in turn.cv_markdown and "Debreceni Egyetem" in turn.cv_markdown


@pytest.mark.anyio
async def test_finished_cv_keeps_every_told_fact(monkeypatch):
    # fix-live-3: a lezáró körben a Tanulmányok kétszer is kiesett; a kész önéletrajzon a padló még egyszer fut
    from hired.models import CvChatModelTurn, CvData

    class Stub:
        mode, label = "live", "stub"

        async def structured(self, **_kw):
            return CvChatModelTurn(reply="Kész.", topic="kesz", done=True, cv=CvData(name="Balogh Nóra"))

    async def no_proofread(*_a, **_k):
        return ""

    monkeypatch.setattr(cv_interviewer, "proofread_cv", no_proofread)
    messages = _conv(
        ("bot", "Hogy hívnak?", "nev"), ("user", "Balogh Nóra", ""),
        ("bot", "Milyen iskolát végeztél?", "tanulmanyok"),
        ("user", "Eszterházy Károly Egyetem, turizmus-vendéglátás BSc, 2016-2019", ""),
        ("bot", "Mielőtt lezárom: ezekről még nem írtál – nyelvek.", "kesz"), ("user", "kész", ""),
    )
    turn, _note = await cv_interviewer.chat_turn(Stub(), messages, "# Balogh Nóra\n", {"name": "Balogh Nóra"})
    assert turn.done and "Eszterházy Károly Egyetem" in turn.cv_markdown


def test_backup_turn_also_asks_about_a_contradiction():
    from hired.models import CvData
    messages = _conv(
        ("bot", "Volt már munkád?", "tapasztalat"), ("user", "2019-2021 raktáros voltam a Lidlnél.", ""),
        ("bot", "Milyen programokat ismersz?", "keszsegek"), ("user", "Most jut eszembe, a Lidlnél 2020-ban kezdtem.", ""),
    )
    turn = CvChatTurn(reply="Milyen nyelveken beszélsz?", topic="nyelvek", cv_markdown="", done=False)
    turn, _note = cv_interviewer.backup_turn(turn, messages, "# Horváth Máté\n", "Időtúllépés", CvData(name="Horváth Máté"))
    assert turn.reply.startswith(cv_interviewer.CONTRADICTION_START) and not turn.done
