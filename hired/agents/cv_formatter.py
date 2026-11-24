"""Önéletrajz-formázó: a PDF-ből kinyert sorokból tiszta Markdown – szó szerint, hozzáadás nélkül.

A modell csak a szerkezetet rakja rendbe (név, szakaszok, tételek, felsorolások, tördelt sorok).
Hogy tényleg semmit nem talált ki és semmit nem hagyott ki, azt kódszinten ellenőrizzük: a
kimenet minden szava szerepel a forrásban, és a forrás szavainak legalább 98%-a a kimenetben.
Ha ez nem teljesül, a szabályalapú átalakítás eredménye marad.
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
- Az eredményt kódszintű ellenőrzés hasonlítja össze a forrással; ha új szó kerül bele vagy szöveg
  marad ki, az eredményedet eldobjuk.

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


def check_faithful(source: str, markdown: str, *, max_missing: float = 0.02) -> str | None:
    """None, ha a markdown hű a forráshoz; különben a hiba rövid leírása."""
    source_tokens = _tokens(source)
    source_set = set(source_tokens)
    # elválasztott szavak összeillesztése megengedett: „fejlesz” + „tés” → „fejlesztés”
    joined = {a + b for a, b in zip(source_tokens, source_tokens[1:])}
    added = [token for token in _tokens(markdown) if token not in source_set and token not in joined]
    if added:
        return f"új szavak: {', '.join(sorted(set(added))[:8])}"
    have = Counter(_tokens(markdown))
    for a, b in zip(source_tokens, source_tokens[1:]):
        if have[a + b]:
            have[a] += 1
            have[b] += 1
    need = Counter(source_tokens)
    missing = sum(max(0, count - have[token]) for token, count in need.items())
    if missing > max(2, len(source_tokens) * max_missing):
        lost = [token for token, count in need.items() if have[token] < count]
        return f"kimaradt szöveg ({missing} szó, pl. {', '.join(lost[:8])})"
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
