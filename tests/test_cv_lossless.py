"""Adatvesztés nélküli önéletrajz-átalakítás: ami szövegként szerepel a fájlban, az a Markdownba kerül.

A tests/fixtures/photo_cv fájlokat a magyar Microsoft Word készítette (fényképpel, fejléccel,
lábléccel, linkkel, szövegdobozzal, táblázattal); a PDF-ek ugyanezek Wordből exportálva.
A tartalom kitalált (example.com).
"""

from __future__ import annotations

import base64
import io
import re
import zipfile
from pathlib import Path

import pytest

from hired.agents.cv_formatter import _tokens, check_faithful
from hired.cv_parser import extract_text, image_count, lines_to_markdown, pdf_lines

FIXTURES = Path(__file__).parent / "fixtures" / "photo_cv"

# Az A és a B fájlban szereplő összes szövegdarab (a Word-dokumentum forrása alapján).
TEXT_A = [
    "Németh Réka",
    "Telefon: +36 30 555 0142 · E-mail: nemeth.reka@example.com",  # fejléc
    "Hozzájárulok, hogy személyes adataimat a kiválasztási folyamat céljából kezeljék.",  # lábléc
    "Ügyfélszolgálati munkatárs · Budapest",
    "LinkedIn-profilom",
    "https://www.linkedin.com/in/nemethreka-demo",  # a link címe
    "Mobil: 06-30-555-0142",  # nem törhető kötőjelekkel
    "Szakmai tapasztalat",
    "Ügyfélszolgálati munkatárs (angol nyelvű)",
    "Northbridge Services Kft., Budapest · 2023. március – jelenleg",
    "Napi 45–60 angol nyelvű megkeresés kezelése telefonon, e-mailben és chaten.",
    "Ügyfélelégedettség (CSAT): 94%; első kapcsolatfelvételre megoldott ügyek: 81%.",
    "Személyes adatok",
    "Születési idő", "1998. május 12.", "Lakcím", "1117 Budapest, Példa utca 3.",
    "Nyelvtudás",
    "Angol: C1 – felsőfokú komplex nyelvvizsga (2020)",
    "Jogosítvány: B kategória",  # szövegdoboz
]
TEXT_B = [
    "Elérhetőség", "+36 30 555 0142", "nemeth.reka@example.com", "Nyelvek", "Angol – C1", "Német – B1",
    "Németh Réka", "Ügyfélszolgálati munkatárs", "Szakmai tapasztalat",
    "Ügyfélszolgálati munkatárs (angol nyelvű)",
    "Northbridge Services Kft., Budapest · 2023. március – jelenleg",
    "Napi 45–60 angol nyelvű megkeresés kezelése.",
    "Tanulmányok",
    "Kereskedelem és marketing BA – Budapesti Gazdasági Egyetem, 2019–2023",
]


def _squeeze(text: str) -> str:
    """Szóköz és Markdown-jelek nélkül, kisbetűvel: a szövegdarab sorrendben, egyben megvan-e."""
    return re.sub(r"[\s*#_]+", "", text).lower()


@pytest.mark.parametrize("name, expected", [
    ("A_lebego_foto.docx", TEXT_A), ("A_lebego_foto.pdf", TEXT_A),
    ("B_oldalsav_foto.docx", TEXT_B), ("B_oldalsav_foto.pdf", TEXT_B),
])
def test_photo_cv_keeps_every_piece_of_text(name, expected):
    data = (FIXTURES / name).read_bytes()
    markdown = extract_text(name, data)
    missing = [text for text in expected if _squeeze(text) not in _squeeze(markdown)]
    assert not missing, f"{name}: hiányzik {missing}\n\n{markdown}"
    assert markdown.startswith("# Németh Réka\n")
    assert image_count(name, data) == 1  # a fénykép: nem szöveg, de számon tartjuk


def test_word_header_footer_link_and_hungarian_styles():
    markdown = extract_text("cv.docx", (FIXTURES / "A_lebego_foto.docx").read_bytes())
    # a fejléc a név után, a lábléc a végén
    assert markdown.startswith("# Németh Réka\n\nTelefon: +36 30 555 0142 · E-mail: nemeth.reka@example.com\n")
    assert markdown.rstrip().endswith("Hozzájárulok, hogy személyes adataimat a kiválasztási folyamat céljából kezeljék.")
    assert "LinkedIn-profilom (https://www.linkedin.com/in/nemethreka-demo)" in markdown
    assert "Mobil: 06-30-555-0142" in markdown
    # a magyar Word „Cmsor1”, „Cmsor2”, „Felsorols” stílusai
    assert "\n## Szakmai tapasztalat\n" in markdown
    assert "\n### Ügyfélszolgálati munkatárs (angol nyelvű)\n" in markdown
    assert "\n- Napi 45–60 angol nyelvű megkeresés kezelése telefonon, e-mailben és chaten.\n" in markdown


def test_sidebar_pdf_keeps_columns_and_reading_order():
    markdown = extract_text("cv.pdf", (FIXTURES / "B_oldalsav_foto.pdf").read_bytes())
    # a név a fő hasáb tetején: a fő hasáb jön előbb, a név alatti pozíció a név mellett marad
    assert markdown.startswith("# Németh Réka\n\nÜgyfélszolgálati munkatárs\n\n## Szakmai tapasztalat")
    # az azonos magasságban lévő oldalsáv- és főhasáb-szöveg nem olvad egy sorba
    assert "example.com Tanulmányok" not in markdown and "2019–2023 Nyelvek" not in markdown
    assert "Kereskedelem és marketing BA – Budapesti Gazdasági Egyetem, 2019–2023" in markdown
    assert "## Elérhetőség\n\n- +36 30 555 0142\n- nemeth.reka@example.com" in markdown
    # a külön kirajzolt szóköz megmarad: „március – jelenleg”, nem „március –jelenleg”
    assert "2023. március – jelenleg" in markdown


# --- kézzel összerakott fájlok: a ritkább szerkezetek ------------------------------------------

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS = (f'xmlns:w="{W}" xmlns:r="{R}" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" '
      'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"')
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def make_rich_docx() -> bytes:
    """Fejléc, lábléc (oldalszámmal), link (kapcsolattal és mezőkóddal), nem törhető kötőjel,
    lábjegyzet, SmartArt, kép, és a magyar Word stílusazonosítói."""
    body = "".join([
        '<w:p><w:pPr><w:pStyle w:val="Cm"/></w:pPr><w:r><w:t>Teszt Elek</w:t></w:r></w:p>',
        '<w:p><w:hyperlink r:id="rIdLink"><w:r><w:t>GitHub-profilom</w:t></w:r></w:hyperlink></w:p>',
        '<w:p><w:r><w:t>Mobil: 06</w:t><w:noBreakHyphen/><w:t>30</w:t><w:noBreakHyphen/><w:t>1234567</w:t></w:r></w:p>',
        '<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> HYPERLINK '
        '"https://tesztelek.example.com/portfolio" </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        '<w:r><w:t>Portfólió</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>',
        '<w:p><w:pPr><w:pStyle w:val="Cmsor1"/></w:pPr><w:r><w:t>Készségek</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:pStyle w:val="Felsorols"/></w:pPr><w:r><w:t>Python</w:t></w:r>'
        '<w:r><w:footnoteReference w:id="1"/></w:r></w:p>',
        '<w:p><w:r><w:drawing><wp:inline><a:graphic><a:graphicData>'
        '<dgm:relIds r:dm="rIdDgm" r:lo="rIdLo" r:qs="rIdQs" r:cs="rIdCs"/></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>',
        '<w:p><w:r><w:drawing><wp:inline><a:graphic><a:graphicData><pic:pic><pic:blipFill><a:blip r:embed="rIdImg"/>'
        '</pic:blipFill></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>',
        '<w:sectPr><w:headerReference w:type="default" r:id="rIdHdr"/>'
        '<w:footerReference w:type="default" r:id="rIdFtr"/></w:sectPr>',
    ])
    parts = {
        "word/document.xml": f'<w:document {NS}><w:body>{body}</w:body></w:document>',
        "word/_rels/document.xml.rels": (
            f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rIdLink" Type="{REL}/hyperlink" Target="https://github.com/tesztelek" TargetMode="External"/>'
            f'<Relationship Id="rIdHdr" Type="{REL}/header" Target="header1.xml"/>'
            f'<Relationship Id="rIdFtr" Type="{REL}/footer" Target="footer1.xml"/>'
            f'<Relationship Id="rIdDgm" Type="{REL}/diagramData" Target="diagrams/data1.xml"/>'
            f'<Relationship Id="rIdImg" Type="{REL}/image" Target="media/image1.png"/>'
            "</Relationships>"
        ),
        "word/styles.xml": (
            f'<w:styles {NS}>'
            '<w:style w:type="paragraph" w:styleId="Cm"><w:name w:val="Title"/></w:style>'
            '<w:style w:type="paragraph" w:styleId="Cmsor1"><w:name w:val="heading 1"/></w:style>'
            '<w:style w:type="paragraph" w:styleId="Felsorols"><w:name w:val="List Bullet"/></w:style>'
            "</w:styles>"
        ),
        "word/header1.xml": (
            f'<w:hdr {NS}><w:p><w:r><w:t>teszt.elek@example.com · Budapest</w:t></w:r></w:p>'
            "<w:p><w:r><w:t>Teszt Elek</w:t></w:r></w:p></w:hdr>"  # a név ismétlése: nem kell kétszer
        ),
        "word/footer1.xml": (
            f'<w:ftr {NS}><w:p><w:r><w:t>Hozzájárulok az adataim kezeléséhez.</w:t></w:r></w:p>'
            '<w:p><w:fldSimple w:instr=" PAGE "><w:r><w:t>1</w:t></w:r></w:fldSimple></w:p></w:ftr>'
        ),
        "word/footnotes.xml": (
            f'<w:footnotes {NS}><w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
            '<w:footnote w:id="1"><w:p><w:r><w:t>Saját projektekben, 3 éve.</w:t></w:r></w:p></w:footnote></w:footnotes>'
        ),
        "word/diagrams/data1.xml": (
            f'<dgm:dataModel {NS}><dgm:ptLst>'
            '<dgm:pt modelId="0" type="doc"><dgm:t><a:p/></dgm:t></dgm:pt>'
            '<dgm:pt modelId="1"><dgm:t><a:p><a:r><a:t>Csapatmunka</a:t></a:r></a:p></dgm:t></dgm:pt>'
            '<dgm:pt modelId="2" type="parTrans"><dgm:t><a:p/></dgm:t></dgm:pt>'
            '<dgm:pt modelId="3"><dgm:t><a:p><a:r><a:t>Probléma</a:t></a:r><a:r><a:t>megoldás</a:t></a:r></a:p></dgm:t></dgm:pt>'
            "</dgm:ptLst></dgm:dataModel>"
        ),
        "word/media/image1.png": "nem valódi kép",
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def test_docx_reads_header_footer_links_footnotes_and_smartart():
    data = make_rich_docx()
    assert extract_text("cv.docx", data) == (
        "# Teszt Elek\n\n"
        "teszt.elek@example.com · Budapest\n\n"
        "GitHub-profilom (https://github.com/tesztelek)\n\n"
        "Mobil: 06-30-1234567\n\n"
        "Portfólió (https://tesztelek.example.com/portfolio)\n\n"
        "## Készségek\n\n"
        "- Python\n- Csapatmunka\n- Problémamegoldás\n\n"
        "Hozzájárulok az adataim kezeléséhez.\n\n"
        "Saját projektekben, 3 éve."
    )
    assert image_count("cv.docx", data) == 1


def build_pdf(stream: str, annotations: list[bytes] = ()) -> bytes:
    """Egyoldalas PDF Helvetica betűvel, tetszőleges tartalomfolyammal és link-annotációkkal."""
    content = stream.encode("cp1252")
    first_annotation = 6
    annots = " ".join(f"{first_annotation + index} 0 R" for index in range(len(annotations)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> /Annots [" + annots.encode() + b"] >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        *annotations,
    ]
    pdf = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    pdf += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return pdf


def link(rect: str, url: str) -> bytes:
    return f"<< /Type /Annot /Subtype /Link /Rect [{rect}] /A << /S /URI /URI ({url}) >> >>".encode()


def make_tricky_pdf() -> bytes:
    stream = "\n".join([
        "BT /F1 14 Tf 72 790 Td (ÖNÉLETRAJZ) Tj ET",
        "BT /F1 22 Tf 72 760 Td (Teszt Elek) Tj ET",
        # a szóköz külön kirajzolva, ahogy a Word és a böngészők PDF-jében
        "BT /F1 10 Tf 72 720 Td (Budapest, 2023. marcius ) Tj ET",
        "BT /F1 10 Tf 190 720 Td (-) Tj ET",
        "BT /F1 10 Tf 195 720 Td ( ) Tj ET",
        "BT /F1 10 Tf 198 720 Td (jelenleg) Tj ET",
        "BT /F1 10 Tf 72 684 Td (LinkedIn profil) Tj ET",
        "BT /F1 10 Tf 72 660 Td (github.com/tesztelek) Tj ET",
        "BT /F1 10 Tf 72 630 Td (Telefonon, chaten es levelben kezelem az ugyfelek megkereseseit, e-) Tj ET",
        "BT /F1 10 Tf 72 616 Td (mailben is valaszolok a kerdesekre.) Tj ET",
    ])
    return build_pdf(stream, [
        link("72 680 150 694", "https://www.linkedin.com/in/teszt-elek"),
        link("72 656 180 670", "https://github.com/tesztelek"),  # a címe már látszik: nem írjuk ki újra
        link("300 100 400 110", "mailto:teszt.elek@example.com"),  # a lapon nincs alatta szöveg
    ])


def test_pdf_keeps_spaces_links_hyphens_and_the_cv_title():
    markdown = extract_text("cv.pdf", make_tricky_pdf())
    assert markdown.startswith("# Teszt Elek\n\nÖNÉLETRAJZ\n")  # az „Önéletrajz” címsor sem vész el
    assert "Budapest, 2023. marcius - jelenleg" in markdown
    assert "LinkedIn profil (https://www.linkedin.com/in/teszt-elek)" in markdown
    assert "github.com/tesztelek" in markdown and "https://github.com" not in markdown
    assert "teszt.elek@example.com" in markdown  # szöveg nélküli link: külön sorként
    assert "megkereseseit, e-mailben is valaszolok a kerdesekre." in markdown


# --- a modelles formázás ellenőrzése: semmi nem veszhet el és nem íródhat át --------------------

def test_faithfulness_check_has_no_tolerance():
    source = "\n".join([
        "Teszt Elek", "Budapest · teszt.elek@example.com · +36 30 555 0142",
        "Példa Kft. · 2021 – 2023", "Minta Zrt. · 2019 – 2021",
        "Angol: C1", "Német: B1", "CSAT: 94%", "FCR: 81%", "B kategóriás jogosítvány",
    ])
    invented = (
        "# Teszt Elek\n\n- Budapest\n- teszt.elek@example.com\n- +36 30 555 0142\n\n## Tapasztalat\n\n"
    )
    assert "új szavak" in check_faithful(source, invented)  # a „Tapasztalat” szakaszcím kitalált
    fine = (
        "# Teszt Elek\n\nBudapest · teszt.elek@example.com · +36 30 555 0142\n\n"
        "**Példa Kft.** · 2021 – 2023\n\n**Minta Zrt.** · 2019 – 2021\n\n"
        "- Angol: C1\n- Német: B1\n\n- CSAT: 94%\n- FCR: 81%\n\n- B kategóriás jogosítvány"
    )
    assert check_faithful(source, fine) is None
    broken = {
        "e-mail-cím törölve": fine.replace(" · teszt.elek@example.com", ""),
        "telefonszám vége törölve": fine.replace(" 0142", ""),
        "egy sor törölve": fine.replace("\n- B kategóriás jogosítvány", ""),
        "dátumok felcserélve": fine.replace("2021 – 2023", "X").replace("2019 – 2021", "2021 – 2023").replace("X", "2019 – 2021"),
        "nyelvszintek felcserélve": fine.replace("Angol: C1", "Angol: X").replace("Német: B1", "Német: C1").replace("Angol: X", "Angol: B1"),
        "számok felcserélve": fine.replace("94%", "X").replace("81%", "94%").replace("X", "81%"),
        "százalékjel törölve": fine.replace("94%", "94"),
        "e-mail-cím átírva": fine.replace("teszt.elek@example.com", "teszt elek example com"),
    }
    for label, markdown in broken.items():
        assert check_faithful(source, markdown) is not None, label


@pytest.mark.parametrize("name", ["A_lebego_foto.pdf", "B_oldalsav_foto.pdf"])
def test_rule_based_markdown_passes_the_faithfulness_check(name):
    lines = pdf_lines((FIXTURES / name).read_bytes())
    source = "\n".join(line.text for line in lines)
    assert check_faithful(source, lines_to_markdown(lines)) is None
    assert sorted(_tokens(source)) == sorted(_tokens(lines_to_markdown(lines)))


def test_tricky_pdf_rules_pass_the_faithfulness_check():
    lines = pdf_lines(make_tricky_pdf())
    assert check_faithful("\n".join(line.text for line in lines), lines_to_markdown(lines)) is None


# --- a felület szól a képekről ------------------------------------------------------------------

def test_upload_reports_the_photo(monkeypatch):
    from fastapi.testclient import TestClient

    from hired import server
    from hired.mock_llm import MockLLM

    monkeypatch.setattr(server, "llm", MockLLM())
    client = TestClient(server.app)
    for name in ("A_lebego_foto.pdf", "A_lebego_foto.docx"):
        payload = {"filename": name, "content_base64": base64.b64encode((FIXTURES / name).read_bytes()).decode()}
        result = client.post("/api/cv/parse", json=payload).json()
        assert "1 kép" in result["note"] and "írd be kézzel" in result["note"], name
        assert result["text"].startswith("# Németh Réka")
    plain = {"filename": "cv.md", "content_base64": base64.b64encode("# Teszt Elek".encode()).decode()}
    assert "note" not in client.post("/api/cv/parse", json=plain).json()
