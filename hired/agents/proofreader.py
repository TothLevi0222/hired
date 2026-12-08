"""Nyelvi ellenőr: helyesírás, nyelvtan, központozás és fordítás minden végleges anyagon.

Általános ellenőr, nem egy-egy önéletrajzra szabott: minden futás végén átnézi az igazított
önéletrajzot és a motivációs levelet, és az önéletrajz-interjúval készült önéletrajzot is.

Két rétegben dolgozik:
1. Szabályalapú javítások (modell nélkül, mock módban is): dupla szó („a a”), dupla szóköz,
   szóköz az írásjel előtt, hiányzó szóköz a vessző után, „e- mail”, a szakaszcímek és a
   „jelenleg/present” a dokumentum nyelvén. A más nyelvűnek tűnő (lefordítatlan) sorokat jelzi.
2. A modell minden helyesírási, nyelvtani, központozási és fordítási hibát megkeres, és mindegyikhez
   a hibás szövegrészt és a javítást adja vissza. A kód csak akkor írja be, ha a hibás rész szó szerint
   megvan, és a javítás nem visz be új tényt: a számok és az elérhetőségek nem változnak, és a javítás
   nem lesz jóval hosszabb. `strict` módban (önéletrajz-interjú: ott csak a felhasználó szavai
   szerepelhetnek) a javítás csak elírást javíthat: minden szava a hibás rész egy szavának
   helyesírási változata (ékezet, egy betű), átfogalmazni nem lehet.

Végül `drop_empty_headings`: a kész önéletrajzban nem maradhat olyan cím, ami alatt nincs tartalom.
"""

from __future__ import annotations

import asyncio
import re
import unicodedata
from collections import Counter
from typing import Literal

from pydantic import BaseModel

from ..llm import LLM

Kind = Literal["helyesiras", "nyelvtan", "kozpontozas", "forditas"]


class Correction(BaseModel):
    where: Literal["cv", "level"]
    original: str  # a hibás szövegrész, szó szerint
    corrected: str  # a javított változat
    kind: Kind
    reason: str  # magyarul, röviden


class Proofread(BaseModel):
    corrections: list[Correction]


class ProofreadReport(BaseModel):
    applied: list[Correction] = []  # beírt javítások (modell + szabályok)
    rejected: list[Correction] = []  # a modell javaslata, amit a kód nem írt be (az ok a reason-ben)
    warnings: list[str] = []  # amit a kód jelez, de nem javít (pl. lefordítatlannak tűnő sor)
    skipped: bool = False  # a modell nem válaszolt / hibát adott: csak a szabályok futottak

    def summary(self) -> str:
        parts = [f"{len(self.applied)} javítás" if self.applied else "nem talált hibát"]
        if self.rejected:
            parts.append(f"{len(self.rejected)} javaslat elvetve")
        if self.warnings:
            parts.append(f"{len(self.warnings)} figyelmeztetés")
        if self.skipped:
            parts.append("a modell nem válaszolt, csak a szabályok futottak")
        return ", ".join(parts)


SYSTEM = """\
Te a HIRED nyelvi ellenőre vagy: tapasztalt korrektor és fordításlektor. Egy álláspályázat végleges
önéletrajzát (cv) és – ha van – motivációs levelét (level) kapod Markdownban, és mindkettőhöz azt,
hogy milyen nyelven van (cv_language, level_language: "hu" = magyar, "en" = angol). Ezen a nyelven
ellenőrizd; a szöveget ne fordítsd le egészében más nyelvre.

Keress meg MINDEN nyelvi hibát, az elejétől a végéig, minden sorban:
- helyesiras: elírás, ékezethiba, egybe- és különírás, kötőjel, kis- és nagybetű (magyarban pl. a
  hónapok, napok, nyelvek és a nemzetiségek kisbetűsek; a mondat eleje nagybetűs);
- nyelvtan: rossz rag vagy jel, egyeztetés, szórend, hiányzó vagy fölösleges névelő, rossz igeidő;
- kozpontozas: hiányzó vagy fölösleges vessző, írásjel előtti szóköz, rossz idézőjel (magyarban „…”),
  rossz gondolatjel vagy kötőjel;
- forditas: a dokumentum nyelvétől eltérő nyelvű szó vagy sor, ami nem tulajdonnév, terméknév vagy
  bevett szakkifejezés (pl. angol szövegben „jelenleg”, „Tanulmányok”; magyar szövegben „present”,
  „Skills”, „responsible for”), tükörfordítás, természetellenes vagy félreérthető fordítás, rossz
  szakkifejezés, rossz nyelvi szint megnevezés (pl. „középfokú” ↔ „intermediate”).

Szabályok:
- original: a hibás rész SZÓ SZERINT, karakterre pontosan úgy, ahogy a szövegben áll (ékezettel,
  írásjellel), és a lehető legrövidebb, de egyértelmű (egy-hat szó). corrected: ugyanez a rész javítva.
  Ha ugyanaz a hiba többször előfordul, elég egyszer felsorolni.
- Csak hibát javíts, stílust ne: ami helyes, maradjon, akkor is, ha másképp fogalmaznál.
- Tényt ne változtass: nevet, cégnevet, intézménynevet, terméknevet (pl. Salesforce, Excel), számot,
  dátumot, e-mail-címet, telefonszámot, linket ne írj át, és semmit ne tegyél hozzá. Új állítást,
  új szót a tartalomhoz nem írhatsz. A javítást kód ellenőrzi: ha számot, elérhetőséget változtat
  vagy új tartalmat hoz, eldobjuk.
- A Markdown-jeleket (#, -, **) hagyd békén.
- reason: magyarul, egy rövid mondatban, mi volt a hiba.
- Ha nincs hiba, üres listát adj vissza."""


# --- segédek ------------------------------------------------------------------------

_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
_NUMBER = re.compile(r"\d+")
_CONTACT = re.compile(
    r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|https?://\S+|www\.\S+|(?:linkedin|github)\.com/\S+", re.IGNORECASE
)
# Szavak, amelyeket a kötött (strict) módban a javítás hozzáadhat: névelő, kötőszó.
FUNCTION_WORDS = {"a", "az", "és"}


def _plain(word: str) -> str:
    """Kisbetűs, ékezet nélküli alak (az ékezethiba nem számít más szónak)."""
    return "".join(c for c in unicodedata.normalize("NFD", word.lower()) if unicodedata.category(c) != "Mn")


def _edit_distance(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y)))
        previous = current
    return previous[-1]


def spelling_variant(word: str, candidates: set[str]) -> bool:
    """Igaz, ha a szó a jelöltek egyikének helyesírási változata: ékezetben, kis-nagybetűben vagy
    (legalább 5 betűs, azonos kezdőbetűs szónál) egyetlen betűben tér el („jogositvany” ↔
    „jogosítvány”, „tapasztalatt” ↔ „tapasztalat”). Más szóvá nem válhat: „junior” ≠ „senior”."""
    plain = _plain(word)
    for other in candidates:
        other_plain = _plain(other)
        if plain == other_plain:
            return True
        if (
            len(plain) >= 5
            and plain[0] == other_plain[:1]
            and abs(len(plain) - len(other_plain)) <= 1
            and _edit_distance(plain, other_plain) <= 1
        ):
            return True
    return False


def _boundary_pattern(fragment: str) -> re.Pattern[str]:
    """A szövegrész keresése szóhatárokkal: a „ma” javítása ne írja át a „magyar” elejét."""
    head = r"(?<!\w)" if fragment[:1].isalnum() else ""
    tail = r"(?!\w)" if fragment[-1:].isalnum() else ""
    return re.compile(head + re.escape(fragment) + tail)


def _clip(text: str, limit: int = 140) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


# --- szabályalapú javítások -------------------------------------------------------

# Szakaszcímek mindkét nyelven: a rossz nyelvű cím a dokumentum nyelvére fordul.
HEADINGS = [
    ("Bemutatkozás", "Summary"),
    ("Szakmai összefoglaló", "Professional summary"),
    ("Szakmai tapasztalat", "Professional experience"),
    ("Munkatapasztalat", "Work experience"),
    ("Tapasztalat", "Experience"),
    ("Tanulmányok", "Education"),
    ("Végzettség", "Education"),
    ("Nyelvtudás", "Languages"),
    ("Nyelvek", "Languages"),
    ("Készségek", "Skills"),
    ("Ismeretek", "Skills"),
    ("Projektek", "Projects"),
    ("Tanúsítványok", "Certifications"),
    ("Egyéb", "Other"),
    ("Érdeklődési kör", "Interests"),
]
_EN_TO_HU: dict[str, str] = {}
for _hu, _en in HEADINGS:
    _EN_TO_HU.setdefault(_en.lower(), _hu)
_HU_TO_EN = {hu.lower(): en for hu, en in HEADINGS}

# Angolban nyelvtanilag helyes ismétlés („I had had…”, „that that”): ezeket nem vonjuk össze.
_DOUBLE_OK = {"had", "that"}


def _rules(language: str, translate: bool = True) -> list[tuple[re.Pattern[str], str, str, str]]:
    rules = [
        (re.compile(r"(?<=\S) {2,}(?=\S)"), " ", "kozpontozas", "Dupla szóköz."),
        (re.compile(r"(?<=[\w)\]”]) +(?=[,.;:!?](?:\s|$))"), "", "kozpontozas", "Az írásjel elé nem kell szóköz."),
        (re.compile(r"(?<=[^\W\d_])([,;])(?=[^\W\d_])"), r"\1 ", "kozpontozas", "Az írásjel után szóköz kell."),
        (re.compile(r"(?<=\s)–(?=[^\W_])"), "– ", "kozpontozas", "A gondolatjel után is szóköz kell."),
        (re.compile(r"\b([eE])- (mail)"), r"\1-\2", "helyesiras", "Az „e-mail” kötőjellel, szóköz nélkül írandó."),
        (
            re.compile(r"(?<!\w)([^\W\d_]{1,})\s+\1(?!\w)", re.IGNORECASE),
            r"\1",
            "helyesiras",
            "Ugyanaz a szó kétszer egymás után.",
        ),
    ]
    if not translate:
        return rules
    if language == "hu":
        rules.append(
            (re.compile(r"(?<=[\d\s.)][–-])(\s*)[Pp]resent\b"), r"\1jelenleg", "forditas", "Angol szó a magyar szövegben.")
        )
    else:
        rules.append(
            (re.compile(r"(?<=[\d\s.)][–-])(\s*)[Jj]elenleg\b"), r"\1present", "forditas", "Magyar szó az angol szövegben.")
        )
    return rules


def _fix_line(line: str, language: str, where: str, translate: bool = True) -> tuple[str, list[Correction]]:
    fixes: list[Correction] = []
    heading = re.match(r"^(#{2,6})\s+(.*?)\s*$", line)
    if heading and translate:
        title = heading.group(2)
        translated = (_EN_TO_HU if language == "hu" else _HU_TO_EN).get(title.lower())
        if translated and translated != title:
            fixes.append(Correction(
                where=where, original=title, corrected=translated, kind="forditas",
                reason="A szakaszcím a dokumentum nyelvén legyen.",
            ))
            return f"{heading.group(1)} {translated}", fixes
    if line.lstrip().startswith("#"):
        return line, fixes
    prefix = re.match(r"^\s*(?:[-*•]\s+|\d+[.)]\s+)?", line).group(0)
    body = line[len(prefix):]
    # Az elérhetőségek (e-mail, link) belsejéhez nem nyúlunk: a szabályok csak a köztük lévő szövegen futnak.
    pieces = _CONTACT.split(body)
    contacts = _CONTACT.findall(body)
    found: list[tuple[str, str]] = []  # (fajta, indok) a sorban talált hibákhoz
    for index, piece in enumerate(pieces):
        for pattern, replacement, kind, reason in _rules(language, translate):
            def fix(match: re.Match[str]) -> str:
                if kind == "helyesiras" and "kétszer" in reason and match.group(1).lower() in _DOUBLE_OK:
                    return match.group(0)
                fixed = match.expand(replacement)
                if fixed != match.group(0) and (kind, reason) not in found:
                    found.append((kind, reason))
                return fixed

            piece = pattern.sub(fix, piece)
        pieces[index] = piece
    rebuilt = pieces[0]
    for contact, piece in zip(contacts, pieces[1:]):
        rebuilt += contact + piece
    if rebuilt != body:
        # Soronként egy bejegyzés: a megváltozott rész, két oldalán egy kis környezettel.
        start = 0
        while start < min(len(body), len(rebuilt)) and body[start] == rebuilt[start]:
            start += 1
        tail = 0
        while tail < min(len(body), len(rebuilt)) - start and body[-1 - tail] == rebuilt[-1 - tail]:
            tail += 1
        left = max(0, start - 15)
        kinds = [kind for kind, _ in found]
        fixes.append(Correction(
            where=where,
            original=body[left:len(body) - tail + 15].strip(),
            corrected=rebuilt[left:len(rebuilt) - tail + 15].strip(),
            kind=next((k for k in ("helyesiras", "forditas", "nyelvtan") if k in kinds), "kozpontozas"),
            reason=" ".join(reason for _, reason in found),
        ))
    return prefix + rebuilt, fixes


def rule_fixes(
    text: str, language: str, where: Literal["cv", "level"], *, translate: bool = True
) -> tuple[str, list[Correction]]:
    """Szabályalapú, biztonságos javítások: írásjel, szóköz, ismétlődő szó, és (translate=True esetén)
    a szakaszcímek és a „jelenleg/present” a dokumentum nyelvén. Tényt nem érintenek, ezért mock
    módban is futnak. Az interjúnál (strict) nem fordítunk: ott csak a felhasználó szavai lehetnek."""
    lines, applied = [], []
    for line in text.split("\n"):
        new, fixes = _fix_line(line, language, where, translate)
        lines.append(new)
        applied += fixes
    return "\n".join(lines), applied


# Funkciószavak: ezekből látszik, hogy egy sor magyar vagy angol (a tulajdonnevek nem számítanak).
_HU_FUNCTION = re.compile(
    r"(?<!\w)(?:és|vagy|valamint|illetve|között|jelenleg|óta|alatt|során|mint|hogy|nem|van|volt|"
    r"voltam|vagyok|ahol|amely|amelyet|számára|részére|keresztül|egy|egyik|több|minden|ezen|azon)(?!\w)",
    re.IGNORECASE,
)
_EN_FUNCTION = re.compile(
    r"(?<!\w)(?:the|and|with|for|of|to|in|at|as|by|from|on|my|was|were|have|has|been|present|"
    r"responsible|including|which|where|while|into|over)(?!\w)",
    re.IGNORECASE,
)


LANGUAGE_NAME = {"hu": "magyar", "en": "angol"}


def document_language(text: str, expected: str) -> str:
    """A szöveg tényleges nyelve. Ha a szöveg nagyrészt a másik nyelven íródott (pl. a hirdetés angol,
    de az író nem fordított, vagy az elemző tévedett), akkor azon a nyelven kell ellenőrizni – különben
    a címek „javítása” félig lefordított, kevert szöveget adna."""
    hu, en = len(_HU_FUNCTION.findall(text)), len(_EN_FUNCTION.findall(text))
    own, other = (hu, en) if expected == "hu" else (en, hu)
    if other >= 5 and other > 2 * own:
        return "en" if expected == "hu" else "hu"
    return expected


def language_warnings(text: str, language: str, where: str) -> list[str]:
    """A dokumentum nyelvétől eltérő nyelvűnek tűnő sorok (a kód nem fordít, csak jelez)."""
    label = "az önéletrajzban" if where == "cv" else "a levélben"
    other = "magyar" if language == "en" else "angol"
    warnings = []
    for line in text.splitlines():
        plain = _CONTACT.sub("", line).strip(" #-*•\t")
        if len(_WORD.findall(plain)) < 4:
            continue
        foreign = (_HU_FUNCTION if language == "en" else _EN_FUNCTION).findall(plain)
        own = (_EN_FUNCTION if language == "en" else _HU_FUNCTION).findall(plain)
        if len(foreign) >= 2 and len(foreign) > len(own):
            warnings.append(f"Lefordítatlannak tűnő ({other} nyelvű) sor {label}: „{_clip(plain, 120)}”")
    return warnings


# --- a modell javításainak ellenőrzése ---------------------------------------------


def check_correction(correction: Correction, text: str, *, strict: bool = False) -> str | None:
    """None, ha a javítás beírható; különben az elutasítás oka."""
    original, corrected = correction.original, correction.corrected
    if not original.strip() or original == corrected:
        return "üres vagy változatlan javítás"
    if len(original) > 300:
        return "túl hosszú szövegrész – csak a hibás szavakat lehet javítani"
    if not _boundary_pattern(original).search(text):
        return "a hibás rész nem található szó szerint a szövegben"
    if Counter(_NUMBER.findall(original)) != Counter(_NUMBER.findall(corrected)):
        return "a javítás számot változtatna"
    if {c.lower() for c in _CONTACT.findall(original)} != {c.lower() for c in _CONTACT.findall(corrected)}:
        return "a javítás elérhetőséget változtatna"
    if len(corrected) > 1.6 * len(original) + 15:
        return "a javítás jóval hosszabb az eredetinél – új tartalom lenne"
    if strict:
        said = set(_WORD.findall(original))
        new = [
            word for word in _WORD.findall(corrected)
            if word.lower() not in FUNCTION_WORDS and not spelling_variant(word, said)
        ]
        if new:
            return f"új szót hozna („{new[0]}”) – itt csak elírást lehet javítani, átfogalmazni nem"
    return None


async def proofread(
    llm: LLM,
    *,
    cv_markdown: str,
    letter_markdown: str = "",
    language: str = "hu",
    strict: bool = False,
    timeout: float = 90.0,
) -> tuple[str, str, ProofreadReport]:
    """(javított önéletrajz, javított levél, jelentés).

    Ha a modell hibát ad vagy nem válaszol időben, a szabályalapú javítás így is lefut. A végén az
    önéletrajzból kikerülnek a tartalom nélküli címek."""
    report = ProofreadReport()
    texts = {"cv": cv_markdown, "level": letter_markdown}
    languages = {where: document_language(text, language) for where, text in texts.items()}
    for where, actual in languages.items():
        if texts[where].strip() and actual != language:
            label = "Az önéletrajz" if where == "cv" else "A levél"
            report.warnings.append(
                f"{label} nagyrészt {LANGUAGE_NAME[actual]} nyelvű, a hirdetés viszont {LANGUAGE_NAME[language]}: "
                f"a nyelvi ellenőr {LANGUAGE_NAME[actual]} szövegként nézte át, nem fordította le."
            )
    corrections: list[Correction] = []
    if cv_markdown.strip() or letter_markdown.strip():
        inputs = {"cv_language": languages["cv"], "cv": cv_markdown or "(nincs)"}
        if letter_markdown.strip():
            inputs["level_language"] = languages["level"]
            inputs["level"] = letter_markdown
        try:
            answer = await asyncio.wait_for(
                llm.structured(agent="proofreader", system=SYSTEM, inputs=inputs, schema=Proofread, effort="low"),
                timeout=timeout,
            )
            corrections = answer.corrections
        except Exception:  # időtúllépés, modellhiba: a szabályalapú javítás így is lefut
            report.skipped = True
    for correction in corrections:
        where = correction.where if texts.get(correction.where, "").strip() else "cv"
        correction = correction.model_copy(update={"where": where})
        problem = check_correction(correction, texts[where], strict=strict)
        if problem and correction.corrected.strip() and correction.corrected in texts[where] and (
            correction.original not in texts[where]
        ):
            continue  # egy korábbi javítás már elvégezte (ugyanaz a hiba kétszer felsorolva)
        if problem:
            report.rejected.append(correction.model_copy(update={"reason": f"Nem írtam be: {problem}."}))
            continue
        texts[where] = _boundary_pattern(correction.original).sub(lambda _m: correction.corrected, texts[where])
        report.applied.append(correction)
    for where in ("cv", "level"):
        if not texts[where].strip():
            continue
        texts[where], fixes = rule_fixes(texts[where], languages[where], where, translate=not strict)
        report.applied += fixes
        report.warnings += language_warnings(texts[where], languages[where], where)
    report.warnings = list(dict.fromkeys(report.warnings))
    # Ugyanaz a javítás egyszer: ha a szöveg egy sora kétszer szerepel, a szabály kétszer találja meg.
    report.applied = list({(c.where, c.original, c.corrected): c for c in reversed(report.applied)}.values())[::-1]
    texts["cv"] = drop_empty_headings(texts["cv"])
    return texts["cv"], texts["level"], report


# --- üres címek -------------------------------------------------------------------

_HEADING = re.compile(r"^\s{0,3}(#{1,6})(?:\s+|$)")
# Ezek a sorok nem tartalom: üres sor, magányos felsorolásjel, vízszintes vonal, üres félkövér.
_NO_CONTENT = re.compile(r"^\s*(?:[-*•+]|\d+[.)])?\s*(?:-{3,}|\*{3,}|_{3,}|\*\*\s*\*\*|__\s*__)?\s*$")


def drop_empty_headings(markdown: str) -> str:
    """Kiveszi azokat a szakaszcímeket (##, ### …), amelyek alatt nincs tartalom: a következő azonos
    vagy magasabb szintű címig nincs se szöveg, se tartalmas alcím. Ha az üres alcímek kiesése után a
    szülő is üres lett, az is kiesik. A `# Név` marad. Az egymás utáni üres sorokból legfeljebb egy marad."""
    if not markdown.strip():
        return markdown
    lines = markdown.split("\n")
    while True:
        levels = [len(m.group(1)) if (m := _HEADING.match(line)) else 0 for line in lines]
        drop = None
        for index, level in enumerate(levels):
            if level < 2:  # a `# Név` a dokumentum címe: az interjú elején még nincs alatta semmi
                continue
            empty = True
            for after in range(index + 1, len(lines)):
                if levels[after]:
                    # Alcím következik: ha az üres, egy későbbi kör veszi ki, és akkor újra eldől a szülő sorsa.
                    empty = levels[after] <= level
                    break
                if not _NO_CONTENT.match(lines[after]):
                    empty = False
                    break
            if empty:
                drop = index
                break
        if drop is None:
            break
        # A cím alatti tartalom nélküli sorok (magányos felsorolásjel, vonal) is kimennek vele.
        end = drop + 1
        while end < len(lines) and not levels[end] and _NO_CONTENT.match(lines[end]):
            end += 1
        del lines[drop:end]
    text = re.sub(r"\n[ \t]*(?:\n[ \t]*){2,}", "\n\n", "\n".join(lines)).strip("\n")
    return text + "\n" if text and markdown.endswith("\n") else text
