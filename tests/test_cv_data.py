"""A strukturált önéletrajz: determinisztikus megjelenítés, visszaolvasás, mezőnkénti tényvédelem."""

from __future__ import annotations

from hired.agents import cv_data
from hired.models import CvData, CvItem

CV = """# Szőke Éva
eva.szoke@example.com · +36 30 123 4567 · Szeged

## Szakmai összefoglaló
Frontend fejlesztő, aki szeret felületeket építeni.

## Tanulmányok
### Programtervező informatikus BSc – SZTE (2021–2024)

## Munkatapasztalat
### Pénztáros – Tesco (2022 nyara)
- Pénztárgép kezelése és az áru kipakolása

## Projektek
### Szakdolgozat – webshop React-tal
- A kosár és a fizetési oldal fejlesztése

## Készségek
- Webfejlesztés: React, JavaScript, HTML, CSS
- Git

## Nyelvek
- Angol – B2
"""


def test_render_and_parse_round_trip():
    data = cv_data.parse(CV)
    assert data.name == "Szőke Éva" and data.contacts == ["eva.szoke@example.com", "+36 30 123 4567", "Szeged"]
    assert data.experience[0] == CvItem(title="Pénztáros", org="Tesco", start="2022 nyara",
                                        bullets=["Pénztárgép kezelése és az áru kipakolása"])
    assert data.skills[0].title == "Webfejlesztés" and data.skills[0].bullets[0] == "React"
    assert data.languages == [CvItem(title="Angol", level="B2")]
    assert cv_data.render(data) == CV


def test_verbatim_lines_stay_verbatim():
    """A szabályalapú kérdező egysoros tételei („- …”) oda-vissza is egysorosak maradnak."""
    md = "# Kiss Anna\n\n## Tanulmányok\n- SZTE, gazdaságinformatikus BSc, 2022–2025\n\n## Nyelvek\n- angol középfokú nyelvvizsga, német alapfok\n"
    # a nyelvvizsga szintjét a táblázat adja hozzá – ez az egyetlen változás
    assert cv_data.render(cv_data.parse(md)) == md.replace("nyelvvizsga,", "nyelvvizsga (B2),")


def test_item_heading_without_bullets_is_content():
    """Éles mérés: a felsorolás nélküli tanulmány-tételek („### BSc – SZTE”) kiestek az önéletrajzból."""
    md = "# Kiss Anna\n\n## Tanulmányok\n### BSc – SZTE (2021–2024)\n\n## Projektek\n"
    assert cv_data.render(cv_data.parse(md)) == "# Kiss Anna\n\n## Tanulmányok\n### BSc – SZTE (2021–2024)\n"


def test_render_is_deterministic_hungarian_convention():
    data = CvData(
        name="Kiss Anna",
        contacts=["anna@example.com", "06301234567"],
        experience=[
            CvItem(title="Eladó", org="Spar", start="2015", end="2017"),
            CvItem(title="Raktáros", org="Lidl", start="2018", end="jelenleg", bullets=["Leltár"]),
        ],
        education=[CvItem(title="Érettségi", org="Gimnázium", start="2011", end="2015")],
        languages=[CvItem(title="Angol", level="középfokú nyelvvizsga")],
    )
    out = cv_data.render(data)
    assert "anna@example.com · +36 30 123 4567" in out  # telefonszám a kódtól
    # két munkahely: tapasztalat elöl, fordított időrendben; egységes kötőjel
    assert out.index("### Raktáros – Lidl (2018–jelenleg)") < out.index("### Eladó – Spar (2015–2017)")
    assert out.index("## Munkatapasztalat") < out.index("## Tanulmányok")
    assert "- Angol – középfokú nyelvvizsga (B2)" in out  # táblázatból
