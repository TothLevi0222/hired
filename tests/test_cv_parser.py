"""PDF → Markdown átalakítás: név, szakaszcímek, felsorolások."""

from __future__ import annotations

import pytest

from hired.cv_parser import CvParseError, extract_text, lines_to_markdown


def make_pdf(lines: list[tuple[str, int]]) -> bytes:
    """Egyoldalas, szöveges PDF kézzel összerakva: (szöveg, betűméret) soronként."""
    y = 780
    content = []
    for text, size in lines:
        escaped = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        content.append(f"BT /F1 {size} Tf 72 {y} Td ({escaped}) Tj ET")
        y -= size + 8
    stream = "\n".join(content).encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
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


def test_pdf_becomes_structured_markdown():
    pdf = make_pdf(
        [
            ("Teszt Elek", 22),
            ("Budapest - teszt.elek@example.com", 11),
            ("Experience", 15),
            ("- Built a FastAPI service used by 1,200 customers", 11),
            ("and cut response time by half.", 11),
            ("- Mentored two junior developers.", 11),
            ("SKILLS", 11),
            ("Python, SQL, Docker", 11),
        ]
    )
    markdown = extract_text("cv.pdf", pdf)
    assert markdown.splitlines()[0] == "# Teszt Elek"
    assert "## Experience" in markdown           # nagyobb betű → címsor
    assert "## Skills" in markdown               # csupa nagybetű → címsor
    # A tördelt listaelem egy sorba kerül.
    assert "- Built a FastAPI service used by 1,200 customers and cut response time by half." in markdown
    assert "- Mentored two junior developers." in markdown
    assert "\nPython, SQL, Docker" in markdown


def test_known_section_names_and_bullet_characters_without_font_sizes():
    markdown = lines_to_markdown(
        [
            ("Szabó Lili", 0),
            ("Tanulmányok", 0),
            ("• Programtervező informatikus BSc", 0),
            ("▪ Emelt szintű érettségi", 0),
            ("Ez egy sima bekezdés, ami nem címsor.", 0),
        ]
    )
    assert markdown.startswith("# Szabó Lili\n\n## Tanulmányok\n\n- Programtervező informatikus BSc\n- Emelt szintű érettségi")
    assert "## Ez egy" not in markdown


def test_markdown_passes_through_and_bad_input_is_rejected():
    assert extract_text("cv.md", "# Név\n\n- pont".encode()) == "# Név\n\n- pont"
    with pytest.raises(CvParseError):
        extract_text("cv.docx", b"x")
    with pytest.raises(CvParseError):
        extract_text("cv.pdf", b"ez nem pdf")


# --- valós elrendezések: kéthasábos PDF, Word ------------------------------------------------

def make_two_column_pdf() -> bytes:
    """Kéthasábos (oldalsávos) önéletrajz: bal sávban a név és a készségek, jobbra a tapasztalat.

    A két hasáb sorai azonos magasságban vannak – ez keverte össze a régi átalakítót.
    """
    rows = [
        # (x, y, betűtípus, méret, szöveg)
        (24, 780, "F2", 22, "Kovacs"), (24, 754, "F2", 22, "Peter"),
        (24, 700, "F2", 11, "SKILLS"), (225, 700, "F2", 13, "EXPERIENCE"),
        (24, 682, "F1", 9, "Python, Django"), (225, 682, "F2", 10.5, "Senior Backend Developer"),
        (24, 668, "F1", 9, "AWS (EC2, S3, RDS)"), (500, 682, "F1", 9, "2022 - 2024"),
        (24, 654, "F1", 9, "Docker, Git"), (225, 668, "F1", 9.5, "Example Fintech Ltd, Budapest"),
        (24, 640, "F2", 11, "LANGUAGES"), (225, 654, "F1", 9.5, "- Built payment services in Python and"),
        (24, 622, "F1", 9, "Hungarian - native"), (235, 640, "F1", 9.5, "processed 2 million transactions a day"),
        (24, 608, "F1", 9, "English - C1"), (225, 626, "F1", 9.5, "- Mentored two junior developers"),
        (225, 600, "F2", 10.5, "Backend Developer"), (500, 600, "F1", 9, "2019 - 2022"),
        (225, 586, "F1", 9.5, "Webshop Ltd, Szeged"),
    ]
    stream = "\n".join(
        f"BT /{font} {size} Tf {x} {y} Td ({text}) Tj ET" for x, y, font, size, text in rows
    ).encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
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


def test_two_column_pdf_keeps_columns_apart():
    markdown = extract_text("cv.pdf", make_two_column_pdf())
    assert markdown.startswith("# Kovacs Peter\n")  # a két sorra tördelt név egyben
    assert "## Skills\n\n- Python, Django\n- AWS (EC2, S3, RDS)\n- Docker, Git" in markdown
    assert "## Aws" not in markdown  # csupa nagybetűs, de zárójeles/számos sor nem szakaszcím
    assert "- Hungarian - native\n- English - C1" in markdown
    assert "**Senior Backend Developer** · 2022 - 2024 · Example Fintech Ltd, Budapest" in markdown
    assert "- Built payment services in Python and processed 2 million transactions a day" in markdown
    assert "- Mentored two junior developers\n\n**Backend Developer** · 2019 - 2022 · Webshop Ltd, Szeged" in markdown
    # a bal és a jobb hasáb egyetlen sora sem olvadt össze
    assert "Python, DjangoSenior" not in markdown and "Django Senior" not in markdown


def make_docx() -> bytes:
    import io
    import zipfile

    def p(text, style=None, bullet=False):
        props = ""
        if style or bullet:
            props = "<w:pPr>" + (f'<w:pStyle w:val="{style}"/>' if style else "") + (
                '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>' if bullet else "") + "</w:pPr>"
        return f"<w:p>{props}<w:r><w:t>{text}</w:t></w:r></w:p>"

    cell = lambda text: f"<w:tc>{p(text)}</w:tc>"  # noqa: E731
    body = "".join([
        p("Kovács Péter", "Title"),
        p("kovacs.peter@example.com · Budapest"),
        p("Szakmai tapasztalat", "Heading1"),
        p("Senior Backend Developer – Példa Kft.", "Heading2"),
        p("Fizetési szolgáltatások Pythonban", bullet=True),
        p("Készségek", "Címsor1"),
        f"<w:tbl><w:tr>{cell('Nyelvek')}{cell('Python, SQL')}</w:tr><w:tr>{cell('Eszközök')}{cell('Docker, Git')}</w:tr></w:tbl>",
    ])
    xml = ('<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
           f'wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return buffer.getvalue()


def test_docx_is_converted_from_styles_and_tables():
    assert extract_text("cv.docx", make_docx()) == (
        "# Kovács Péter\n\nkovacs.peter@example.com · Budapest\n\n## Szakmai tapasztalat\n\n"
        "### Senior Backend Developer – Példa Kft.\n\n- Fizetési szolgáltatások Pythonban\n\n## Készségek\n\n"
        "- Nyelvek: Python, SQL\n- Eszközök: Docker, Git"
    )


# --- modelles formázás: csak szó szerint hű eredményt fogadunk el ------------------------------

def test_faithfulness_check_rejects_added_or_dropped_text():
    from hired.agents.cv_formatter import check_faithful

    source = "Kovács Péter\nPython fejlesz-\ntés 6 év\nAngol C1\nNémet B1"
    assert check_faithful(source, "# Kovács Péter\n\n- Python fejlesztés 6 év\n- Angol C1\n- Német B1") is None
    assert "új szavak" in check_faithful(source, "# Kovács Péter\n\n- Python fejlesztés 6 év, Kubernetes\n- Angol C1\n- Német B1")
    assert "kimaradt" in check_faithful(source + "\nFutás túrázás horgászat", "# Kovács Péter\n\n- Python fejlesztés 6 év")


def test_upload_uses_model_only_when_faithful(monkeypatch):
    import base64

    from fastapi.testclient import TestClient

    from hired import server
    from hired.agents.cv_formatter import CvMarkdown

    class Formatter:
        mode, model = "test", "test"
        reply = ""

        async def structured(self, *, agent, system, inputs, schema, effort="medium"):
            assert agent == "cv_formatter" and "[22, félkövér] Kovacs" in inputs["cv_lines"]
            return CvMarkdown(markdown=Formatter.reply)

    monkeypatch.setattr(server, "llm", Formatter())
    client = TestClient(server.app)
    payload = {"filename": "cv.pdf", "content_base64": base64.b64encode(make_two_column_pdf()).decode()}

    rules = extract_text("cv.pdf", make_two_column_pdf())
    Formatter.reply = rules.replace("**Senior Backend Developer** · ", "### Senior Backend Developer\n\n")
    good = client.post("/api/cv/parse", json=payload).json()
    assert good["method"] == "ai" and "### Senior Backend Developer" in good["text"]

    Formatter.reply = rules + "\n- Kubernetes expert"  # kitalált tudás → elutasítva
    bad = client.post("/api/cv/parse", json=payload).json()
    assert bad["method"] == "rules" and "Kubernetes" not in bad["text"] and "új szavak" in bad["note"]
