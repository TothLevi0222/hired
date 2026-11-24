"""Önéletrajz beolvasása: PDF és Word (DOCX) → Markdown, a Markdown/szöveg marad.

PDF: a fájlban nincs „címsor” vagy „felsorolás”, csak szövegdarabok pozícióval, betűmérettel
és betűtípussal. Ezekből először sorokat rakunk össze, a kéthasábos (oldalsávos) elrendezést
hasábonként bontjuk szét, majd szabályok alapján Markdownt készítünk: nagyobb vagy félkövér
rövid sor, ismert szakasznév → címsor, felsorolásjel → listaelem, a legfelső nagy betűs sor(ok)
→ név. Ha van nyelvi modell, a format_with_llm ebből rendez szép Markdownt – de csak akkor
fogadjuk el, ha kódszinten igazolható, hogy semmit nem tett hozzá és semmit nem hagyott ki.

DOCX: a Word stílusaiból (Cím, Címsor 1–3, felsorolás) és táblázataiból közvetlenül.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections import Counter
from dataclasses import dataclass
from xml.etree import ElementTree


class CvParseError(ValueError):
    pass


_BULLET = re.compile(r"^\s*[•▪●◦‣∙·■□➢➤►✓✔*–—-]\s*(.*\S)\s*$")
_SECTION = re.compile(
    r"^(tanulmányok|végzettség|képzettség|iskolai végzettség|szakmai tapasztalat|tapasztalat|munkatapasztalat|"
    r"munkahelyek|projektek|ismeretek|készségek|képességek|kompetenciák|nyelvtudás|nyelvek|összefoglaló|"
    r"szakmai összefoglaló|bemutatkozás|rólam|elérhetőség|elérhetőségek|kapcsolat|személyes adatok|"
    r"érdeklődés|érdeklődési kör|hobbi|hobbik|tanúsítványok|képesítések|egyéb|referenciák|"
    r"education|experience|work experience|professional experience|employment|projects|skills|"
    r"technical skills|languages|summary|profile|about me|contact|certifications|interests|references)\s*:?$",
    re.IGNORECASE,
)
_DATE_RANGE = re.compile(r"((19|20)\d{2}|jelenleg|present|now|napjainkig)", re.IGNORECASE)


@dataclass
class Line:
    text: str
    size: float = 0.0
    bold: bool = False


# --- PDF: szövegdarabok → sorok, hasábok szerint ---------------------------------------------

@dataclass
class _Frag:
    x: float
    y: float
    text: str
    size: float
    bold: bool

    @property
    def end(self) -> float:  # becsült jobb szél (a pontos szélességet a pypdf nem adja meg)
        return self.x + len(self.text) * self.size * 0.5


def _is_bold(font) -> bool:
    name = str((font or {}).get("/BaseFont", "")) if hasattr(font, "get") else ""
    return bool(re.search(r"bold|black|heavy|semibold|demi|-b\b|,b\b", name, re.IGNORECASE))


def _page_fragments(page) -> list[_Frag]:
    fragments: list[_Frag] = []

    def visit(text, cm, tm, font, size):
        if not text or not text.strip():
            return
        # A tényleges pozíció a szövegmátrix és az aktuális transzformáció szorzata.
        x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
        y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
        scale = abs((tm[3] or 1) * (cm[3] or 1))
        for offset, piece in enumerate(text.split("\n")):
            if piece.strip():
                fragments.append(_Frag(x, y - offset * size * scale * 1.2, piece, abs(size * scale), _is_bold(font)))

    page.extract_text(visitor_text=visit)
    return fragments


def _group_lines(fragments: list[_Frag]) -> list[list[_Frag]]:
    """Azonos magasságú, egymás mellett lévő darabok egy sort alkotnak; nagy vízszintes rés → külön sor."""
    bands: list[list[_Frag]] = []
    for frag in sorted(fragments, key=lambda f: -f.y):
        if bands and abs(bands[-1][0].y - frag.y) <= max(2.0, frag.size * 0.3):
            bands[-1].append(frag)
        else:
            bands.append([frag])
    rows: list[list[_Frag]] = []
    for band in bands:
        start = len(rows)
        for frag in sorted(band, key=lambda f: f.x):
            if len(rows) > start and frag.x - rows[-1][-1].end < frag.size * 3:
                rows[-1].append(frag)
            else:
                rows.append([frag])
    return rows


def _split_columns(rows: list[list[_Frag]], page_width: float) -> list[list[_Frag]]:
    """Kéthasábos elrendezésnél előbb a bal, aztán a jobb hasáb sorai (a fejléc elöl marad)."""
    if len(rows) < 8:
        return rows
    best = None
    starts = sorted({round(row[0].x) for row in rows})
    for boundary in starts[1:]:
        if not page_width * 0.2 <= boundary <= page_width * 0.8:
            continue
        left = [row for row in rows if row[-1].end <= boundary + 2]
        right = [row for row in rows if row[0].x >= boundary - 2]
        crossing = len(rows) - len(left) - len(right)
        if min(len(left), len(right)) >= len(rows) * 0.2 and crossing <= len(rows) * 0.1:
            score = min(len(left), len(right)) - crossing * 3
            if best is None or score > best[0]:
                best = (score, boundary)
    if best is None:
        return rows
    boundary = best[1]
    header, left, right = [], [], []
    for row in rows:
        if row[-1].end <= boundary + 2:
            left.append(row)
        elif row[0].x >= boundary - 2:
            right.append(row)
        else:
            header.append(row)  # mindkét hasábon átnyúló sor (pl. fejléc a név alatt)
    return header + left + right


def _join(row: list[_Frag]) -> str:
    text = ""
    for frag in row:
        if text and not text.endswith(" ") and not frag.text.startswith(" ") and frag.x - _prev_end(row, frag) > frag.size * 0.6:
            text += " "
        text += frag.text
    return re.sub(r"\s+", " ", text).strip()


def _prev_end(row: list[_Frag], frag: _Frag) -> float:
    index = row.index(frag)
    return row[index - 1].end if index else frag.x


def _pdf_lines(data: bytes) -> list[Line]:
    """A PDF sorai olvasási sorrendben (hasábonként), betűmérettel és félkövér jelzéssel."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        lines: list[Line] = []
        for page in reader.pages:
            fragments = _page_fragments(page)
            if not fragments:
                plain = page.extract_text() or ""
                lines.extend(Line(piece.strip()) for piece in plain.splitlines() if piece.strip())
                continue
            width = float(page.mediabox.width or 595)
            for row in _split_columns(_group_lines(fragments), width):
                text = _join(row)
                if text:
                    lines.append(Line(text, max(f.size for f in row), all(f.bold for f in row)))
    except (PdfReadError, ValueError, KeyError) as exc:
        raise CvParseError("Nem sikerült beolvasni a PDF-et.") from exc
    return lines


# --- sorok → Markdown (szabályok) -------------------------------------------------------------

def lines_to_markdown(lines: list) -> str:
    """Sorokból Markdown: név, szakaszcímek, tétel-címek (félkövér), felsorolások, bekezdések.

    A sorok Line objektumok vagy (szöveg, betűméret[, félkövér]) párok.
    """
    lines = [line if isinstance(line, Line) else Line(*line) for line in lines]
    lines = [line for line in lines if line.text.strip()]
    if not lines:
        return ""
    sizes = Counter()
    for line in lines:
        if line.size:
            sizes[round(line.size, 1)] += len(line.text)
    body_size = sizes.most_common(1)[0][0] if sizes else 0.0

    def is_heading(line: Line) -> bool:
        text = line.text
        if _BULLET.match(text) or len(text) > 60 or text.endswith((".", ",", ";")):
            return False
        if _SECTION.match(text):
            return True
        if re.search(r"[\d(),@/]", text):  # „AWS (EC2, S3)”, dátum, e-mail: nem szakaszcím
            return False
        letters = [char for char in text if char.isalpha()]
        caps = len(letters) >= 4 and all(char.isupper() for char in letters)
        if body_size and line.size >= body_size * 1.25:
            return True
        return caps and len(text) <= 40 and (line.bold or not body_size or line.size >= body_size)

    def is_item_title(line: Line) -> bool:
        # Félkövér, rövid, nem mondat: munkahely / pozíció / végzettség megnevezése.
        return line.bold and len(line.text) <= 90 and not line.text.endswith((".", ";")) and not _BULLET.match(line.text)

    # Név: a legelső sor, és a közvetlenül alatta lévő, ugyanolyan nagy betűs sor(ok).
    name_parts = [lines[0].text.lstrip("# ").strip()]
    index = 1
    while (
        index < len(lines)
        and lines[0].size
        and abs(lines[index].size - lines[0].size) < 0.5
        and len(" ".join(name_parts + [lines[index].text])) <= 40
        and not _SECTION.match(lines[index].text)
    ):
        name_parts.append(lines[index].text)
        index += 1
    out: list[str] = [f"# {' '.join(name_parts)}"]
    previous = "heading"  # heading | bullet | text | title

    for line in lines[index:]:
        text = line.text
        bullet = _BULLET.match(text)
        if bullet and not (text.startswith(("-", "–", "—")) and _DATE_RANGE.search(text[:12]) and len(text) < 30):
            if previous != "bullet":
                out.append("")
            out.append(f"- {bullet.group(1)}")
            previous = "bullet"
        elif is_heading(line):
            title = text.rstrip(":").strip()
            if title.isupper():
                title = title.capitalize()
            out.extend(["", f"## {title}"])
            previous = "heading"
        elif is_item_title(line):
            out.extend(["", f"**{text}**"])
            previous = "title"
        elif previous == "title" and (len(text) <= 60 and not text.endswith(".")):
            out[-1] = f"{out[-1]} · {text}"  # cég, helyszín, dátum a tétel-cím mellé
        elif previous == "bullet" and text[0].islower():
            out[-1] = f"{out[-1]} {text}"  # tördelt listaelem folytatása
        elif previous == "text" and len(out[-1]) > 50 and not out[-1].endswith((".", "!", "?", ":")) and text[0].islower():
            out[-1] = f"{out[-1]} {text}"  # tördelt bekezdés folytatása
        else:
            out.extend(["", text])
            previous = "text"
    return _short_runs_to_bullets(out)


def _short_runs_to_bullets(out: list[str]) -> str:
    """Egymás utáni rövid, egysoros bekezdések (oldalsáv: készségek, nyelvek) → felsorolás."""
    blocks = "\n".join(out).strip().split("\n\n")

    def short(block: str) -> bool:
        return "\n" not in block and len(block) <= 50 and not block.startswith(("#", "-", "**")) and not block.endswith(".")

    result: list[str] = []
    index = 0
    while index < len(blocks):
        run_end = index
        while run_end < len(blocks) and short(blocks[run_end]):
            run_end += 1
        if run_end - index >= 2:
            result.append("\n".join(f"- {block}" for block in blocks[index:run_end]))
            index = run_end
        else:
            result.append(blocks[index])
            index += 1
    return "\n\n".join(result) + "\n"


def pdf_lines(data: bytes) -> list[Line]:
    lines = _pdf_lines(data)
    if not lines:
        raise CvParseError(
            "A PDF-ben nincs kinyerhető szöveg (valószínűleg szkennelt kép). Markdown, Word vagy szöveges PDF kell."
        )
    return lines


def pdf_to_markdown(data: bytes) -> str:
    return lines_to_markdown(pdf_lines(data))


# --- DOCX → Markdown ---------------------------------------------------------------------------

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx_paragraph(paragraph) -> tuple[str, str]:
    text = "".join(
        node.text or ("\t" if node.tag == f"{_W}tab" else "")
        for node in paragraph.iter()
        if node.tag in (f"{_W}t", f"{_W}tab")
    )
    text = re.sub(r"\s+", " ", text).strip()
    props = paragraph.find(f"{_W}pPr")
    style = ""
    is_list = False
    if props is not None:
        style_node = props.find(f"{_W}pStyle")
        style = (style_node.get(f"{_W}val") or "") if style_node is not None else ""
        is_list = props.find(f"{_W}numPr") is not None
    lowered = style.lower()
    if lowered in ("title", "cim", "cím"):
        return "title", text
    match = re.search(r"(heading|címsor|cimsor)\s*(\d)", lowered)
    if match:
        return f"h{match.group(2)}", text
    if is_list or "list" in lowered or "lista" in lowered:
        return "bullet", text
    return "text", text


MAX_DOCX_XML_BYTES = 20 * 1024 * 1024


def docx_to_markdown(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            # Tömörítési bomba ellen: a kicsomagolt méretet olvasás előtt ellenőrizzük.
            if archive.getinfo("word/document.xml").file_size > MAX_DOCX_XML_BYTES:
                raise CvParseError("A Word-fájl túl nagy.")
            root = ElementTree.fromstring(archive.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as exc:
        raise CvParseError("Nem sikerült beolvasni a Word-fájlt (.docx).") from exc
    body = root.find(f"{_W}body")
    out: list[str] = []
    previous = ""

    def emit(kind: str, text: str) -> None:
        nonlocal previous
        if not text:
            return
        if kind == "title" or (kind == "h1" and not out):
            out.extend(["", f"# {text}"])
        elif kind.startswith("h"):
            level = min(int(kind[1]) + 1, 4)
            out.extend(["", f"{'#' * level} {text}"])
        elif kind == "bullet":
            bullet = _BULLET.match(text)
            out.extend(([""] if previous != "bullet" else []) + [f"- {bullet.group(1) if bullet else text}"])
        else:
            bullet = _BULLET.match(text)
            if bullet:
                out.extend(([""] if previous != "bullet" else []) + [f"- {bullet.group(1)}"])
                kind = "bullet"
            else:
                out.extend(["", text])
        previous = kind

    for block in list(body) if body is not None else []:
        if block.tag == f"{_W}p":
            emit(*_docx_paragraph(block))
        elif block.tag == f"{_W}tbl":
            # Táblázat (gyakori kéthasábos Word-sablonokban): soronként, a cellák egymás után.
            for row in block.iter(f"{_W}tr"):
                cells = []
                for cell in row.iter(f"{_W}tc"):
                    parts = [text for kind, text in (_docx_paragraph(p) for p in cell.iter(f"{_W}p")) if text]
                    if parts:
                        cells.append(" ".join(parts))
                if len(cells) == 2 and len(cells[0]) <= 40:
                    emit("bullet", f"{cells[0]}: {cells[1]}")
                else:
                    for text in cells:
                        emit("text", text)
    markdown = "\n".join(out).strip()
    if not markdown:
        raise CvParseError("A Word-fájlban nem találtam szöveget.")
    if not markdown.startswith("# "):
        first, _, rest = markdown.partition("\n")
        markdown = f"# {first.lstrip('- ')}\n{rest}"
    return markdown + "\n"


# --- motivációs levél: sima bekezdések, címsorok nélkül ------------------------------------------

def letter_text(filename: str, data: bytes) -> str:
    """Feltöltött motivációs levél szövege bekezdésekre bontva (önéletrajz-formázás nélkül)."""
    name = filename.lower()
    if name.endswith(".pdf"):
        paragraphs: list[str] = []
        for line in pdf_lines(data):
            text = line.text.strip()
            # Egy bekezdés folytatása, ha az előző sor nem mondatvégi írásjellel ér véget.
            if paragraphs and paragraphs[-1] and not paragraphs[-1].endswith((".", "!", "?", ":", ",")):
                paragraphs[-1] = f"{paragraphs[-1]} {text}"
            else:
                paragraphs.append(text)
        return "\n\n".join(paragraphs).strip()
    if name.endswith(".docx"):
        markdown = docx_to_markdown(data)
        return re.sub(r"^#+\s*", "", markdown, flags=re.MULTILINE).strip()
    return extract_text(filename, data)


# --- belépési pont -----------------------------------------------------------------------------

def extract_text(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        return pdf_to_markdown(data).strip()
    if name.endswith(".docx"):
        return docx_to_markdown(data).strip()
    if name.endswith((".md", ".markdown", ".txt")):
        try:
            return data.decode("utf-8-sig").strip()
        except UnicodeDecodeError:
            try:
                return data.decode("cp1250").strip()  # régebbi magyar Windows-os szövegfájl
            except UnicodeDecodeError as exc:
                raise CvParseError("A fájl kódolását nem tudtam felismerni.") from exc
    if name.endswith(".doc"):
        raise CvParseError("A régi .doc formátumot nem tudom olvasni – mentsd el Wordben .docx-ként vagy PDF-ként.")
    raise CvParseError("PDF, Word (.docx), Markdown (.md) vagy .txt önéletrajzot tudok beolvasni.")
