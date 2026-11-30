"""Önéletrajz beolvasása: PDF és Word (DOCX) → Markdown, a Markdown/szöveg marad.

Alapelv: szöveg nem veszhet el. Ami a fájlban szövegként szerepel (fejléc, lábléc, szövegdoboz,
táblázat, link címe), az a Markdownba kerül; amit nem tudunk szövegként olvasni (kép, fénykép),
azt megszámoljuk (image_count), hogy a felület szólhasson róla.

PDF: a fájlban nincs „címsor” vagy „felsorolás”, csak szövegdarabok pozícióval, betűmérettel
és betűtípussal. A kéthasábos (oldalsávos) elrendezést még a sorok összerakása előtt, a
szövegdarabok szintjén bontjuk hasábokra, aztán hasábonként rakunk össze sorokat, majd szabályok
alapján Markdownt készítünk: nagyobb vagy félkövér rövid sor, ismert szakasznév → címsor,
felsorolásjel → listaelem, a legfelső nagy betűs sor(ok) → név. A linkek címét (URL) a PDF
link-annotációiból vesszük. Ha van nyelvi modell, a cv_formatter ebből rendez szép Markdownt – de
csak akkor fogadjuk el, ha kódszinten igazolható, hogy semmit nem tett hozzá, semmit nem hagyott
ki, és egyetlen sor szövegét sem írta át.

DOCX: a Word stílusaiból (Cím, Címsor 1–3, felsorolás – a magyar Word „Cm”, „Cmsor1” stb.
azonosítóit a styles.xml-beli nevükön ismerjük fel), táblázataiból, szövegdobozaiból,
SmartArt-ábráiból, fejlécéből, láblécéből és lábjegyzeteiből.
"""

from __future__ import annotations

import io
import posixpath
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
_GENERIC_TITLE = re.compile(r"^(szakmai\s+)?(önéletrajz|életrajz|curriculum vitae|cv|resume|résumé)$", re.IGNORECASE)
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


def _page_fragments(page) -> tuple[list[_Frag], list[tuple[float, float]]]:
    """A lap szövegdarabjai, és a külön kirajzolt szóközök helye (x, y).

    A Word és a böngészők PDF-jében a szóköz gyakran önálló szövegdarab („–”, „ ”, „jelenleg”).
    Ezeket nem dobjuk el: a helyükből tudjuk, hogy két darab közé szóköz kell (lásd _join).
    """
    fragments: list[_Frag] = []
    spaces: list[tuple[float, float]] = []

    def visit(text, cm, tm, font, size):
        if not text:
            return
        # A tényleges pozíció a szövegmátrix és az aktuális transzformáció szorzata.
        x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
        y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
        if not text.strip():
            if text.strip("\r\n"):  # szóköz (a puszta sortörés nem az)
                spaces.append((x, y))
            return
        scale = abs((tm[3] or 1) * (cm[3] or 1))
        for offset, piece in enumerate(text.split("\n")):
            if piece.strip():
                fragments.append(_Frag(x, y - offset * size * scale * 1.2, piece, abs(size * scale), _is_bold(font)))

    page.extract_text(visitor_text=visit)
    return fragments, spaces


def _bands(fragments: list[_Frag]) -> list[list[_Frag]]:
    """Azonos magasságban lévő darabok csoportjai fentről lefelé, csoporton belül balról jobbra."""
    bands: list[list[_Frag]] = []
    for frag in sorted(fragments, key=lambda f: -f.y):
        if bands and abs(bands[-1][0].y - frag.y) <= max(2.0, frag.size * 0.3):
            bands[-1].append(frag)
        else:
            bands.append([frag])
    return [sorted(band, key=lambda f: f.x) for band in bands]


def _rows(frags: list[_Frag]) -> list[list[_Frag]]:
    """Egy magasságban (és egy hasábban) lévő darabokból sorok: nagy vízszintes rés → külön sor."""
    rows: list[list[_Frag]] = []
    for frag in frags:
        if rows and frag.x - rows[-1][-1].end < frag.size * 3:
            rows[-1].append(frag)
        else:
            rows.append([frag])
    return rows


def _split_band(band: list[_Frag], boundary: float) -> tuple[list[_Frag], list[_Frag], bool]:
    """(bal hasáb darabjai, jobb hasáb darabjai, átnyúlik-e a bal rész a jobb hasábba)."""
    left = [frag for frag in band if frag.x < boundary - 2]
    right = [frag for frag in band if frag.x >= boundary - 2]
    crossing = bool(left) and max(frag.end for frag in left) > boundary + 2
    return left, right, crossing


def _column_boundary(bands: list[list[_Frag]], page_width: float) -> float | None:
    """A kéthasábos elrendezés határa (a jobb hasáb bal széle), vagy None, ha egyhasábos a lap.

    A szövegdarabok szintjén döntünk, nem a már összerakott sorokén: így az azonos magasságban
    lévő bal és jobb hasábbeli szöveg (pl. „e-mail-cím” és „Tanulmányok”) nem olvad egy sorba.
    """
    if sum(len(_rows(band)) for band in bands) < 8:
        return None
    best = None
    for boundary in sorted({round(frag.x) for band in bands for frag in band}):
        if not page_width * 0.2 <= boundary <= page_width * 0.8:
            continue
        left = right = crossing = 0
        for band in bands:
            band_left, band_right, crosses = _split_band(band, boundary)
            if crosses:
                crossing += 1
            else:
                left += bool(band_left)
                right += bool(band_right)
        if min(left, right) >= len(bands) * 0.2 and crossing <= len(bands) * 0.1:
            score = min(left, right) - crossing * 3
            if best is None or score > best[0]:
                best = (score, boundary)
    return None if best is None else best[1]


def _layout(fragments: list[_Frag], page_width: float) -> list[list[_Frag]]:
    """A lap sorai olvasási sorrendben.

    Kéthasábos lapon: a hasábos rész fölötti sorok (fejléc) a helyükön, aztán a két hasáb egymás
    után – elöl az, amelyikben a név (a legnagyobb betű) áll, különben a bal –, végül a hasábos
    rész alatti teljes szélességű szöveg.
    """
    bands = _bands(fragments)
    boundary = _column_boundary(bands, page_width)
    if boundary is None:
        return [row for band in bands for row in _rows(band)]
    split = [_split_band(band, boundary) for band in bands]
    with_right = [index for index, (_, right, crosses) in enumerate(split) if right and not crosses]
    first, last = with_right[0], with_right[-1]
    header: list[list[_Frag]] = []
    left_rows: list[list[_Frag]] = []
    right_rows: list[list[_Frag]] = []
    tail: list[list[_Frag]] = []
    for index, (band, (left, right, crosses)) in enumerate(zip(bands, split)):
        if index < first:
            header.extend(_rows(band))
        elif tail or (index > last and crosses):
            tail.extend(_rows(band))
        else:
            left_rows.extend(_rows(left))
            right_rows.extend(_rows(right))
    biggest = max(frag.size for frag in fragments) - 0.5
    has_name = lambda rows: any(frag.size >= biggest for row in rows for frag in row)  # noqa: E731
    if has_name(right_rows) and not has_name(header + left_rows):
        return header + right_rows + left_rows + tail  # oldalsáv balra, a név a fő hasáb tetején
    return header + left_rows + right_rows + tail


def _join(row: list[_Frag], spaces: list[tuple[float, float]] = ()) -> str:
    text = ""
    for index, frag in enumerate(row):
        if text and not text.endswith(" ") and not frag.text.startswith(" "):
            prev = row[index - 1]
            tolerance = max(1.0, frag.size * 0.3)
            spaced = any(prev.x < sx <= frag.x + 0.5 and abs(sy - frag.y) <= tolerance for sx, sy in spaces)
            if spaced or frag.x - prev.end > frag.size * 0.6:
                text += " "
        text += frag.text
    return re.sub(r"\s+", " ", text).strip()


# --- linkek: a látható szöveg mellé a cím is --------------------------------------------------

def link_label(url: str) -> str:
    """A link címe olvasható alakban: mailto:/tel: nélkül."""
    url = url.strip()
    lowered = url.lower()
    if lowered.startswith("mailto:"):
        return url[7:].split("?")[0]
    if lowered.startswith("tel:"):
        return url[4:]
    return url


def link_shown(url: str, text: str) -> bool:
    """Szerepel-e már a link címe a látható szövegben (pl. „linkedin.com/in/x” a https:// nélkül)."""
    label = link_label(url)
    core = re.sub(r"^(https?://)?(www\.)?", "", label, flags=re.IGNORECASE).rstrip("/")
    squeeze = lambda value: re.sub(r"\s+", "", value).lower()  # noqa: E731
    if core and squeeze(core) in squeeze(text):
        return True
    if url.lower().startswith("tel:"):
        digits = re.sub(r"\D", "", label)
        return bool(digits) and digits in re.sub(r"\D", "", text)
    return False


def _page_links(page) -> list[tuple[float, float, float, float, str]]:
    """A lap link-annotációi: (x1, y1, x2, y2, cím)."""
    links = []
    try:
        annotations = page.get("/Annots")
        annotations = annotations.get_object() if annotations is not None else []
        for ref in annotations or []:
            try:
                annotation = ref.get_object()
                if annotation.get("/Subtype") != "/Link":
                    continue
                action = annotation.get("/A")
                action = action.get_object() if action is not None else None
                url = action.get("/URI") if action is not None else None
                if isinstance(url, bytes):
                    url = url.decode("latin-1")
                if not url or not str(url).strip():
                    continue
                rect = [float(value) for value in annotation.get("/Rect")]
                x1, x2 = sorted(rect[0::2])
                y1, y2 = sorted(rect[1::2])
                links.append((x1, y1, x2, y2, str(url).strip()))
            except Exception:  # egy hibás annotáció ne vigye el a többit
                continue
    except Exception:
        return []
    return links


def _attach_links(page, rows: list[list[_Frag]], texts: list[str]) -> list[str]:
    """A link címét a link szövegét tartalmazó sor végére írja (zárójelben), ha nem látszik."""
    texts = list(texts)
    added: set[str] = set()
    orphans: list[str] = []
    for x1, y1, x2, y2, url in _page_links(page):
        label = link_label(url)
        if label in added:
            continue
        target = next(
            (
                index for index, row in enumerate(rows)
                if any(y1 - 3 <= frag.y <= y2 + 3 and frag.x < x2 + 1 and frag.end > x1 - 1 for frag in row)
            ),
            None,
        )
        if link_shown(url, texts[target] if target is not None else " ".join(texts)):
            continue
        added.add(label)
        if target is None:
            orphans.append(label)
        else:
            texts[target] = f"{texts[target]} ({label})"
    return texts + orphans


# --- képek: szövegként nem olvashatók, de számon tartjuk ---------------------------------------

def _pdf_image_count(data: bytes) -> int:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        reader.decrypt("")
    seen: set = set()

    def count(resources, depth: int = 0) -> int:
        resources = resources.get_object() if resources is not None else None
        xobjects = resources.get("/XObject") if resources is not None and depth < 10 else None
        if xobjects is None:
            return 0
        total = 0
        for ref in xobjects.get_object().values():
            key = getattr(ref, "idnum", None) or id(ref)
            if key in seen:
                continue
            seen.add(key)
            obj = ref.get_object()
            if obj.get("/Subtype") == "/Image":
                total += 1
            elif obj.get("/Subtype") == "/Form":
                total += count(obj.get("/Resources"), depth + 1)
        return total

    return sum(count(page.get("/Resources")) for page in reader.pages)


def _pdf_lines(data: bytes) -> list[Line]:
    """A PDF sorai olvasási sorrendben (hasábonként), betűmérettel és félkövér jelzéssel."""
    from pypdf import PdfReader
    from pypdf.errors import DependencyError, FileNotDecryptedError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            reader.decrypt("")  # „szerkesztés/nyomtatás tiltva” PDF: üres jelszóval nyitható
        lines: list[Line] = []
        for page in reader.pages:
            fragments, spaces = _page_fragments(page)
            if not fragments:
                plain = page.extract_text() or ""
                lines.extend(Line(piece.strip()) for piece in plain.splitlines() if piece.strip())
                continue
            width = float(page.mediabox.width or 595)
            rows = _layout(fragments, width)
            texts = _attach_links(page, rows, [_join(row, spaces) for row in rows])
            for index, text in enumerate(texts):
                if not text:
                    continue
                if index < len(rows):
                    lines.append(Line(text, max(f.size for f in rows[index]), all(f.bold for f in rows[index])))
                else:
                    lines.append(Line(text))  # link, amelynek a szövegét nem találtuk a lapon
    except (FileNotDecryptedError, DependencyError) as exc:
        raise CvParseError(
            "A PDF védett (titkosított). Mentsd el védelem nélkül, vagy töltsd fel Word/Markdown formában."
        ) from exc
    except Exception as exc:  # bármilyen pypdf-hiba: olvasható üzenet, ne 500-as szerverhiba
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

    # Az „ÖNÉLETRAJZ” / „Curriculum Vitae” címsor nem a név: a név alá kerül, de nem vész el.
    generic_title = ""
    if len(lines) > 1 and _GENERIC_TITLE.match(lines[0].text.strip(" :#")):
        generic_title, lines = lines[0].text.strip(), lines[1:]
    # A név a lap tetején a legnagyobb betűs sor. Oldalsávos elrendezésnél nem mindig az első
    # (a bal hasáb „KAPCSOLAT” sora megelőzheti a jobb hasáb tetején lévő nevet): előre tesszük.
    candidates = [
        i for i, line in enumerate(lines[:10])
        if line.size and len(line.text) <= 40 and not _SECTION.match(line.text)
        and not _BULLET.match(line.text) and not re.search(r"[\d@/]", line.text)
    ]
    if candidates:
        top = max(candidates, key=lambda i: (lines[i].size, -i))
        if top and lines[top].size > lines[0].size + 0.5:
            end = top + 1
            while end < len(lines) and abs(lines[end].size - lines[top].size) < 0.5 and end - top < 3:
                end += 1
            lines = lines[top:end] + lines[:top] + lines[end:]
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
    if generic_title:
        out.extend(["", generic_title])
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
        elif previous == "bullet" and (text[0].islower() or out[-1].endswith(",")):
            out[-1] = _continue_line(out[-1], text)  # tördelt listaelem folytatása
        elif previous == "text" and (
            out[-1].endswith(",")
            or (len(out[-1]) > 50 and not out[-1].endswith((".", "!", "?", ":")) and text[0].islower())
        ):
            out[-1] = _continue_line(out[-1], text)  # tördelt bekezdés folytatása (vessző után mindig)
        else:
            out.extend(["", text])
            previous = "text"
    return _short_runs_to_bullets(out)


def _continue_line(previous: str, text: str) -> str:
    """Tördelt sor folytatása. Sorvégi kötőjel után nincs szóköz, a kötőjel marad: „e-” + „mailben”
    → „e-mailben” (az elválasztó kötőjelet nem tudjuk biztosan megkülönböztetni, ezért nem töröljük)."""
    if re.search(r"\w-$", previous):
        return previous + text
    return f"{previous} {text}"


def _short_runs_to_bullets(out: list[str]) -> str:
    """Egymás utáni rövid, egysoros bekezdések (oldalsáv: készségek, nyelvek) → felsorolás."""
    blocks = "\n".join(out).strip().split("\n\n")

    def short(block: str) -> bool:
        return (
            "\n" not in block and len(block) <= 50 and not block.startswith(("#", "-", "**"))
            and not block.endswith(".") and not _GENERIC_TITLE.match(block.strip(" :"))
        )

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
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_DGM = "{http://schemas.openxmlformats.org/drawingml/2006/diagram}"
_V = "{urn:schemas-microsoft-com:vml}"
# Ezek alá nem megyünk le egy bekezdés szövegénél: a szövegdoboz külön bekezdésekként jön (lásd
# _textboxes), a Fallback pedig ugyanannak a szövegdoboznak a régi (VML) másolata.
_SKIP_IN_PARAGRAPH = (f"{_MC}Fallback", f"{_W}txbxContent")
_HYPERLINK_FIELD = re.compile(r'HYPERLINK\s+"([^"]+)"', re.IGNORECASE)
# Fejlécben, láblécben az oldalszám („1”, „1. oldal”, „Page 1 of 2”) nem az önéletrajz része.
_PAGE_NUMBER = re.compile(r"^(\d+|oldal|page|of|/|-|–|\.|\s)+$", re.IGNORECASE)

MAX_DOCX_XML_BYTES = 20 * 1024 * 1024


def _runs(node, links: dict[str, str]):
    for child in node:
        tag = child.tag
        if tag in _SKIP_IN_PARAGRAPH:
            continue
        if tag == f"{_W}t":
            yield child.text or ""
        elif tag in (f"{_W}tab", f"{_W}ptab"):
            yield "\t"
        elif tag in (f"{_W}br", f"{_W}cr"):
            yield "\n"  # Shift+Enter: sortörés a bekezdésen belül
        elif tag == f"{_W}noBreakHyphen":
            yield "-"  # nem törhető kötőjel, pl. telefonszámban: 06-30-…
        elif tag == f"{_W}hyperlink":
            # A link címe a látható szöveg mögött van (word/_rels): ha nem látszik, mellé írjuk.
            text = "".join(_runs(child, links))
            yield text
            url = links.get(child.get(f"{_R}id") or "")
            if url and not link_shown(url, text):
                yield f" ({link_label(url)})"
        elif tag == f"{_W}fldSimple":
            text = "".join(_runs(child, links))
            yield text
            match = _HYPERLINK_FIELD.search(child.get(f"{_W}instr") or "")
            if match and not link_shown(match.group(1), text):
                yield f" ({link_label(match.group(1))})"
        else:
            yield from _runs(child, links)


def _own(node, tag: str):
    """A bekezdés saját (nem szövegdobozbeli) adott elemei."""
    for child in node:
        if child.tag in _SKIP_IN_PARAGRAPH:
            continue
        if child.tag == tag:
            yield child
        yield from _own(child, tag)


def _textboxes(node):
    """A bekezdésbe ágyazott szövegdobozok tartalma (a Fallback-másolat nélkül)."""
    for child in node:
        if child.tag == f"{_MC}Fallback":
            continue
        if child.tag == f"{_W}txbxContent":
            yield child
        else:
            yield from _textboxes(child)


def _blocks(parent):
    """A tartalom blokkjai; a tartalomvezérlők (w:sdt) és egyéb burkolók kibontva."""
    for block in parent:
        if block.tag == f"{_W}sdt":
            content = block.find(f"{_W}sdtContent")
            if content is not None:
                yield from _blocks(content)
        elif block.tag in (f"{_W}customXml", f"{_W}smartTag"):
            yield from _blocks(block)
        else:
            yield block


def _style_table(root) -> dict[str, tuple[str, str, bool]]:
    """styleId → (név, basedOn, számozott-e) a word/styles.xml-ből."""
    styles: dict[str, tuple[str, str, bool]] = {}
    for style in root.findall(f"{_W}style"):
        name = style.find(f"{_W}name")
        based = style.find(f"{_W}basedOn")
        props = style.find(f"{_W}pPr")
        styles[style.get(f"{_W}styleId") or ""] = (
            (name.get(f"{_W}val") or "") if name is not None else "",
            (based.get(f"{_W}val") or "") if based is not None else "",
            props is not None and props.find(f"{_W}numPr") is not None,
        )
    return styles


def _style_kind(style_id: str, styles: dict[str, tuple[str, str, bool]]) -> str:
    """title | h1…h9 | bullet | "" – az azonosító és a név alapján, a basedOn láncot követve.

    A magyar Word a beépített stílusokat ékezet nélküli azonosítóval menti („Cm”, „Cmsor1”,
    „Felsorols”), a nevük a styles.xml-ben viszont angol („Title”, „heading 1”, „List Bullet”).
    """
    seen: set[str] = set()
    while style_id and style_id not in seen and len(seen) < 10:
        seen.add(style_id)
        name, based, numbered = styles.get(style_id, ("", "", False))
        for label in (style_id, name):
            lowered = label.lower()
            if lowered in ("title", "cim", "cím"):
                return "title"
            match = re.search(r"(heading|címsor|cimsor)\s*(\d)", lowered)
            if match:
                return f"h{match.group(2)}"
            if "list" in lowered or "lista" in lowered or "felsorol" in lowered:
                return "bullet"
        if numbered:
            return "bullet"
        style_id = based
    return ""


def _paragraph_style(paragraph) -> str:
    style = paragraph.find(f"{_W}pPr/{_W}pStyle")
    return (style.get(f"{_W}val") or "") if style is not None else ""


def _docx_paragraph(paragraph, links: dict[str, str], styles: dict) -> tuple[str, str]:
    pieces = "".join(_runs(paragraph, links)).split("\n")
    text = "\n".join(piece for piece in (re.sub(r"\s+", " ", piece).strip() for piece in pieces) if piece)
    # Mezőkóddal beszúrt link ({ HYPERLINK "…" }): a címe a bekezdés végére, ha nem látszik.
    instructions = " ".join(node.text or "" for node in _own(paragraph, f"{_W}instrText"))
    for url in _HYPERLINK_FIELD.findall(instructions):
        if not link_shown(url, text):
            text = f"{text} ({link_label(url)})".strip()
    kind = _style_kind(_paragraph_style(paragraph), styles)
    if kind:
        return kind, text
    if paragraph.find(f"{_W}pPr/{_W}numPr") is not None:
        return "bullet", text
    return "text", text


def _count_images(node) -> int:
    total = 0
    for child in node:
        if child.tag == f"{_MC}Fallback":  # ugyanannak a képnek a régi (VML) másolata
            continue
        if child.tag in (f"{_A}blip", f"{_V}imagedata"):
            total += 1
        else:
            total += _count_images(child)
    return total


def _plain_block(block: str) -> str:
    return re.sub(r"(?m)^(#+|-)\s+", "", block).strip().lower()


class _Docx:
    """Egy .docx részei: XML-ek (méretkorláttal), kapcsolatok (linkek, fejléc, lábléc), stílusok."""

    def __init__(self, archive: zipfile.ZipFile):
        self.archive = archive
        try:
            self.styles = _style_table(self.xml("word/styles.xml"))
        except KeyError:
            self.styles = {}

    def xml(self, part: str):
        # Tömörítési bomba ellen: a kicsomagolt méretet olvasás előtt ellenőrizzük.
        if self.archive.getinfo(part).file_size > MAX_DOCX_XML_BYTES:
            raise CvParseError("A Word-fájl túl nagy.")
        return ElementTree.fromstring(self.archive.read(part))

    def rels(self, part: str) -> dict[str, tuple[str, str]]:
        """rId → (kapcsolat típusa, cél) – a cél külső címnél URL, különben a rész neve a zipben."""
        folder, _, name = part.rpartition("/")
        try:
            root = self.xml(f"{folder}/_rels/{name}.rels")
        except KeyError:
            return {}
        out: dict[str, tuple[str, str]] = {}
        for rel in root:
            target = rel.get("Target") or ""
            if rel.get("TargetMode") != "External":
                target = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))
            out[rel.get("Id") or ""] = ((rel.get("Type") or "").rsplit("/", 1)[-1], target)
        return out

    def diagram_texts(self, part: str) -> list[str]:
        """SmartArt-ábra csomópontjainak szövege (word/diagrams/data*.xml)."""
        try:
            root = self.xml(part)
        except KeyError:
            return []
        texts = []
        for point in root.iter(f"{_DGM}pt"):
            if point.get("type", "node") not in ("node", "asst"):
                continue
            body = point.find(f"{_DGM}t")
            if body is None:
                continue
            for para in body.iter(f"{_A}p"):
                text = re.sub(r"\s+", " ", "".join(node.text or "" for node in para.iter(f"{_A}t"))).strip()
                if text:
                    texts.append(text)
        return texts

    def convert(self, roots, part: str, *, title_from_h1: bool = False, furniture: bool = False) -> str:
        """Egy rész (törzs, fejléc, lábléc, lábjegyzetek) Markdownja."""
        rels = self.rels(part)
        links = {rid: target for rid, (kind, target) in rels.items() if kind == "hyperlink"}
        out: list[str] = []
        previous = ""

        def emit(kind: str, text: str) -> None:
            nonlocal previous
            if not text or (furniture and _PAGE_NUMBER.match(text)):
                return
            if kind == "title" or (kind == "h1" and title_from_h1 and not out):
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

        def emit_paragraph(kind: str, text: str) -> None:
            # Sortörés (Shift+Enter): címsorban és listaelemben szóköz, sima szövegben külön sor.
            if kind == "text":
                for piece in text.split("\n"):
                    emit("text", piece)
            else:
                emit(kind, text.replace("\n", " "))

        def simple_cell(cell) -> str | None:
            """Egybekezdéses, sima szövegű cella szövege; különben None (azt blokkonként dolgozzuk fel)."""
            blocks = list(_blocks(cell))
            if any(block.tag == f"{_W}tbl" for block in blocks):
                return None
            if any(True for block in blocks for _ in _textboxes(block)) or any(
                True for block in blocks for _ in block.iter(f"{_DGM}relIds")
            ):
                return None
            parts = [_docx_paragraph(block, links, self.styles) for block in blocks if block.tag == f"{_W}p"]
            parts = [(kind, text) for kind, text in parts if text]
            if len(parts) == 1 and parts[0][0] in ("text", "bullet") and "\n" not in parts[0][1]:
                return parts[0][1]
            return "" if not parts else None

        def walk(parent) -> None:
            for block in _blocks(parent):
                if block.tag == f"{_W}p":
                    for box in _textboxes(block):
                        walk(box)
                    emit_paragraph(*_docx_paragraph(block, links, self.styles))
                    diagrams = {rels.get(node.get(f"{_R}dm") or "", ("", ""))[1] for node in block.iter(f"{_DGM}relIds")}
                    for target in sorted(filter(None, diagrams)):
                        for text in self.diagram_texts(target):
                            emit("bullet", text)
                elif block.tag == f"{_W}tbl":
                    # Táblázat: a „címke | érték” sorok felsorolássá válnak; az elrendezési táblázat
                    # (kéthasábos Word-sablon: oldalsáv + fő hasáb) celláit blokkonként dolgozzuk fel,
                    # hogy a címsorok és felsorolások megmaradjanak.
                    for row in block.findall(f"{_W}tr"):
                        cells = row.findall(f"{_W}tc")
                        texts = [simple_cell(cell) for cell in cells]
                        if all(text is not None for text in texts):
                            filled = [text for text in texts if text]
                            if len(filled) == 2 and len(filled[0]) <= 40:
                                emit("bullet", f"{filled[0]}: {filled[1]}")
                            else:
                                for text in filled:
                                    emit("text", text)
                        else:
                            for cell in cells:
                                walk(cell)

        for root in roots:
            walk(root)
        return "\n".join(out).strip()

    def markdown(self) -> str:
        part = "word/document.xml"
        root = self.xml(part)
        body = root.find(f"{_W}body")
        rels = self.rels(part)
        has_title = body is not None and any(
            _style_kind(_paragraph_style(paragraph), self.styles) == "title" for paragraph in body.iter(f"{_W}p")
        )
        main = self.convert([body] if body is not None else [], part, title_from_h1=not has_title)

        # Fejléc és lábléc: a Word-sablonok gyakran ide teszik a nevet és az elérhetőségeket.
        headers: list[str] = []
        footers: list[str] = []
        seen: set[str] = set()
        for ref in root.iter():
            if ref.tag not in (f"{_W}headerReference", f"{_W}footerReference"):
                continue
            target = rels.get(ref.get(f"{_R}id") or "", ("", ""))[1]
            if not target or target in seen:
                continue
            seen.add(target)
            try:
                text = self.convert([self.xml(target)], target, furniture=True)
            except KeyError:
                continue
            (headers if ref.tag == f"{_W}headerReference" else footers).append(text)

        notes: list[str] = []
        for notes_part, tag in (("word/footnotes.xml", "footnote"), ("word/endnotes.xml", "endnote")):
            try:
                notes_root = self.xml(notes_part)
            except KeyError:
                continue
            items = [note for note in notes_root.findall(f"{_W}{tag}") if note.get(f"{_W}type") in (None, "normal")]
            notes.append(self.convert(items, notes_part))

        # Ami a törzsben is szerepel (pl. a név a fejlécben), azt nem írjuk ki kétszer.
        body_blocks = {_plain_block(block) for block in main.split("\n\n")}

        def fresh(text: str) -> str:
            return "\n\n".join(block for block in text.split("\n\n") if _plain_block(block) not in body_blocks)

        # A dokumentum címe (a név) mindig elöl: oldalsávos sablonban nem az első bekezdés.
        title = re.search(r"(?m)^# .*$", main)
        first, rest = (title.group(0), main[: title.start()] + main[title.end():]) if title else ("", main)
        parts = [first, *map(fresh, headers), rest, *map(fresh, footers), *notes]
        markdown = re.sub(r"\n{3,}", "\n\n", "\n\n".join(part.strip() for part in parts if part.strip()))
        if not markdown:
            raise CvParseError("A Word-fájlban nem találtam szöveget.")
        if not markdown.startswith("# "):
            first, _, rest = markdown.partition("\n")
            markdown = f"# {first.lstrip('#- ').strip()}\n{rest}"
        return markdown + "\n"


def docx_to_markdown(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return _Docx(archive).markdown()
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as exc:
        raise CvParseError("Nem sikerült beolvasni a Word-fájlt (.docx).") from exc


def _docx_image_count(data: bytes) -> int:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        doc = _Docx(archive)
        parts = [
            name for name in archive.namelist()
            if name == "word/document.xml" or re.fullmatch(r"word/(header|footer)\d*\.xml", name)
        ]
        return sum(_count_images(doc.xml(name)) for name in parts)


# --- motivációs levél: sima bekezdések, címsorok nélkül ------------------------------------------

_LETTER_FRAME = re.compile(
    r"^(tisztelt|kedves|dear|hello|hi|szia|üdvözlettel|udvozlettel|tisztelettel|köszönettel|koszonettel|baráti üdvözlettel|"
    r"best regards|kind regards|regards|sincerely|yours)\b",
    re.IGNORECASE,
)


def letter_text(filename: str, data: bytes) -> str:
    """Feltöltött motivációs levél szövege bekezdésekre bontva (önéletrajz-formázás nélkül)."""
    name = filename.lower()
    if name.endswith(".pdf"):
        paragraphs: list[str] = []
        for line in pdf_lines(data):
            text = line.text.strip()
            # Egy bekezdés folytatása, ha az előző sor nem mondatvégi írásjellel ér véget. Vessző
            # csak a megszólítás („Tisztelt …,”) és az elköszönés („Üdvözlettel,”) után zár bekezdést;
            # a sorkizárt szövegben sok sor vesszővel törik.
            last = paragraphs[-1] if paragraphs else ""
            ends = last.endswith((".", "!", "?", ":")) or (last.endswith(",") and _LETTER_FRAME.match(last))
            if last and not ends:
                paragraphs[-1] = f"{paragraphs[-1]} {text}"
            else:
                paragraphs.append(text)
        return "\n\n".join(paragraphs).strip()
    if name.endswith(".docx"):
        markdown = docx_to_markdown(data)
        return re.sub(r"^#+\s*", "", markdown, flags=re.MULTILINE).strip()
    return extract_text(filename, data)


# --- belépési pont -----------------------------------------------------------------------------

def image_count(filename: str, data: bytes) -> int:
    """A fájlban lévő képek (fénykép, ikon, grafika) száma: ezekből szöveget nem olvasunk ki (nincs
    OCR), ezért a felület szól róluk – ha egy képen szöveg is volt, azt a felhasználó írja be."""
    name = filename.lower()
    try:
        if name.endswith(".pdf"):
            return _pdf_image_count(data)
        if name.endswith(".docx"):
            return _docx_image_count(data)
    except Exception:  # a számolás csak tájékoztatás: hibás fájlnál a beolvasás ad üzenetet
        return 0
    return 0


def extract_text(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        return pdf_to_markdown(data).strip()
    if name.endswith(".docx"):
        return docx_to_markdown(data).strip()
    if name.endswith((".md", ".markdown", ".txt")):
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):  # Jegyzettömb „Unicode” (UTF-16) mentése
            try:
                return data.decode("utf-16").strip()
            except UnicodeDecodeError as exc:
                raise CvParseError("A fájl kódolását nem tudtam felismerni.") from exc
        try:
            return data.decode("utf-8-sig").strip()
        except UnicodeDecodeError:
            text = data.decode("cp1250", errors="replace").strip()  # régebbi magyar Windows-os fájl
            if "\x00" in text:
                raise CvParseError("A fájl kódolását nem tudtam felismerni. Mentsd el UTF-8 kódolással.")
            return text
    if name.endswith(".doc"):
        raise CvParseError("A régi .doc formátumot nem tudom olvasni – mentsd el Wordben .docx-ként vagy PDF-ként.")
    raise CvParseError("PDF, Word (.docx), Markdown (.md) vagy .txt önéletrajzot tudok beolvasni.")
