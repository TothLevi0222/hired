"""Önéletrajz-formázó: a PDF-ből kinyert sorokból tiszta Markdown – szó szerint, hozzáadás nélkül.

A modell csak a szerkezetet rakja rendbe (név, szakaszok, tételek, felsorolások, tördelt sorok).
Hogy tényleg semmit nem talált ki, semmit nem hagyott ki és semmit nem írt át, azt kódszinten
ellenőrizzük (check_faithful): a szavak pontosan ugyanazok, és a forrás minden sora változatlan
szórendben megtalálható a kimenetben. Ha bármelyik nem teljesül, a szabályalapú átalakítás
eredménye marad – adatvesztés nélkül.
"""

from __future__ import annotations

import re
from collections import Counter

from pydantic import BaseModel

from ..cv_parser import Line
from ..llm import LLM, LLMError

SYSTEM = """\
Te a HIRED önéletrajz-formázója vagy. Egy PDF-ből kinyert önéletrajz sorait kapod, olvasási
sorrendben; minden sor elején [betűméret, félkövér] jelzés áll. Készíts belőle tiszta Markdownt.

Szigorú szabályok:
- SZÓ SZERINT dolgozz: egyetlen szót, számot, dátumot, nevet se adj hozzá, se hagyj ki, se írj át,
  se fordíts le. Helyesírást se javíts. Csak a sorrendet, a tördelést és a Markdown-jeleket alakíthatod.
- Egy forrássor szövegét ne bontsd szét és ne rendezd át: a sorokat egészben mozgathatod, a soron
  belüli szórend és írásjelek (pont, @, +, %, /) maradjanak. A zárójeles linkcímeket is hagyd meg.
- Az eredményt kódszintű ellenőrzés hasonlítja össze a forrással; ha új szó kerül bele, szöveg
  marad ki, vagy egy sor szövege megváltozik, az eredményedet eldobjuk.

Szerkezet:
- `# Név` legfelül, alatta az elérhetőségek egy sorban vagy felsorolásként.
- `## Szakasz` minden szakasznak (Tapasztalat, Tanulmányok, Készségek, Nyelvek stb. – az eredeti
  szakaszcímmel, az eredeti nyelven).
- Munkahelyek, végzettségek: `### Pozíció – Cég (dátum)` vagy hasonló, a forrásban szereplő elemekből.
- A felsorolásokat `- ` jellel; a sorvégen eltört mondatokat egyesítsd; az elválasztott szavakat
  („fejlesz-” + „tés”) illeszd össze.
- Ha a sorok kéthasábos elrendezés miatt összekeveredtek, rendezd őket a logikus szakaszukba."""


class CvMarkdown(BaseModel):
    markdown: str


_TOKEN = re.compile(r"\w+", re.UNICODE)


def _tokens(text: str) -> list[str]:
    return [token.lower() for token in _TOKEN.findall(text)]


# Soronkénti összevetéshez: betűk, számok és a jelentést hordozó jelek (e-mail-cím, telefonszám,
# százalék, URL, C#, C++). A Markdown-jelek, a szóköz, a kötőjel és a többi írásjel nem számít,
# így a tördelés, a felsorolásjel és a címsorjel szabadon változhat.
_NOT_FLAT = re.compile(r"[^\w%+@/.&€$£#]+")
_MD_HEADING = re.compile(r"(?m)^\s{0,3}#{1,6}\s+")


def _flat(text: str) -> str:
    return _NOT_FLAT.sub("", _MD_HEADING.sub("", text).lower())


def check_faithful(source: str, markdown: str) -> str | None:
    """None, ha a markdown szó szerint hű a forráshoz; különben a hiba rövid leírása.

    Mindhárom feltétel kötelező, tűréshatár nincs:
    - nincs új szó, és egyik szó sem szerepel többször, mint a forrásban;
    - egyetlen szó sem maradt ki (az elválasztott szó összeillesztése – „fejlesz-” + „tés” →
      „fejlesztés” – megengedett);
    - a forrás minden sorának szövege változatlan szórendben megvan a kimenetben. A modell sorokat
      egészben mozgathat és tördelhet, de soron belül nem írhat át semmit: két munkahely dátuma nem
      cserélődhet fel, és a C1-ből sem lehet B1, akkor sem, ha a „B1” máshol szerepel a forrásban.
    """
    source_tokens = _tokens(source)
    need = Counter(source_tokens)
    joined = Counter(a + b for a, b in zip(source_tokens, source_tokens[1:]))
    have = Counter(_tokens(markdown))
    added = sorted(token for token, count in have.items() if count > need[token] + joined[token])
    if added:
        return f"új szavak: {', '.join(added[:8])}"
    surplus = Counter({token: count - need[token] for token, count in have.items() if count > need[token]})
    for a, b in zip(source_tokens, source_tokens[1:]):
        if surplus[a + b] > 0:  # a kimenet „fejlesztés”-e a forrás „fejlesz” + „tés” párját fedi
            surplus[a + b] -= 1
            have[a] += 1
            have[b] += 1
    lost = [token for token, count in need.items() if have[token] < count]
    if lost:
        missing = sum(need[token] - have[token] for token in lost)
        return f"kimaradt szöveg ({missing} szó, pl. {', '.join(lost[:8])})"
    flat = _flat(markdown)
    for line in source.splitlines():
        if _flat(line) not in flat:
            return f"átírt sor: „{line.strip()[:80]}”"
    return None


def render_lines(lines: list[Line]) -> str:
    return "\n".join(
        f"[{round(line.size) if line.size else '?'}{', félkövér' if line.bold else ''}] {line.text}" for line in lines
    )


async def format_cv(llm: LLM, lines: list[Line]) -> tuple[str | None, str]:
    """(markdown, megjegyzés). markdown=None, ha a modell eredménye nem hű a forráshoz."""
    source = "\n".join(line.text for line in lines)
    try:
        result = await llm.structured(
            agent="cv_formatter",
            system=SYSTEM,
            inputs={"cv_lines": render_lines(lines)},
            schema=CvMarkdown,
            effort="low",
        )
    except LLMError as exc:
        return None, str(exc)
    markdown = result.markdown.strip()
    problem = check_faithful(source, markdown)
    if problem:
        return None, problem
    return markdown + "\n", ""
