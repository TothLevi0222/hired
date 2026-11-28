"""Univerzális API-kulcs: melyik szolgáltatóé, milyen címen és melyik modellel hívjuk.

A tanár által adott kulcsot csak az előadás előtt kapjuk meg, és nem tudjuk előre, melyik
szolgáltatóé (OpenAI, Anthropic, Gemini, OpenRouter, egy egyetemi LiteLLM-gateway…). Szinte
mindegyik ad OpenAI-kompatibilis `/chat/completions` végpontot, ezért a HIRED mindet ugyanazzal
a klienssel hívja (llm.OpenAICompatLLM), és csak ezt kell kitalálni:

- a kulcs elejéből (sk-ant-, AIza, sk-or- …) a szolgáltatót és a címét, ha nincs megadva cím;
- a szolgáltató modellistájából (GET /models) a megfelelő chatmodellt, ha nincs megadva modell.

A kulcsellenőrző (`python -m hired.keycheck`) mindezt élőben ki is próbálja.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlparse


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    base_url: str
    prefixes: tuple[str, ...] = ()
    # Ha a modellista nem érhető el, ezt próbáljuk.
    default_model: str = ""
    headers: dict[str, str] = field(default_factory=dict)


ANTHROPIC = Provider(
    "anthropic",
    "Anthropic (Claude)",
    "https://api.anthropic.com/v1",
    ("sk-ant-",),
    "claude-sonnet-5-5",
    # A modellistához az Anthropic a saját fejléceit kéri; a /chat/completions a Bearer-t is elfogadja.
    {"anthropic-version": "2023-06-01"},
)
OPENROUTER = Provider("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", ("sk-or-",), "openrouter/auto")
GEMINI = Provider(
    "gemini", "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", ("AIza",), "gemini-2.5-flash"
)
GROQ = Provider("groq", "Groq", "https://api.groq.com/openai/v1", ("gsk_",), "llama-3.3-70b-versatile")
XAI = Provider("xai", "xAI (Grok)", "https://api.x.ai/v1", ("xai-",), "grok-4")
OPENAI = Provider(
    "openai", "OpenAI", "https://api.openai.com/v1", ("sk-proj-", "sk-svcacct-", "sk-admin-", "sk-"), "gpt-4.1-mini"
)
# Ezeknek a kulcsa nem árulkodó (sima „sk-…” vagy semmi), csak próbálgatással derül ki.
DEEPSEEK = Provider("deepseek", "DeepSeek", "https://api.deepseek.com/v1", (), "deepseek-chat")
MISTRAL = Provider("mistral", "Mistral", "https://api.mistral.ai/v1", (), "mistral-large-latest")

KNOWN = [ANTHROPIC, OPENROUTER, GEMINI, GROQ, XAI, OPENAI, DEEPSEEK, MISTRAL]


def clean_key(raw: str) -> str:
    """Bemásolt kulcs megtisztítása: szóköz, idézőjel, „Bearer ” előtag, „KULCS=” előtag nélkül."""
    key = raw.strip().strip("'\"").strip()
    if "=" in key and re.match(r"^[A-Z_]+=", key):  # pl. „OPENAI_API_KEY=sk-…” egyben bemásolva
        key = key.split("=", 1)[1].strip().strip("'\"")
    if key.lower().startswith("bearer "):
        key = key[7:].strip()
    return key


def mask(key: str) -> str:
    """A kulcs képernyőre írható alakja (kivetítőn se lássa senki)."""
    if len(key) <= 12:
        return "*" * len(key)
    return f"{key[:6]}…{key[-4:]}"


def custom(base_url: str) -> Provider:
    """Saját cím (pl. egyetemi gateway): a nevét a host adja."""
    base_url = base_url.strip().rstrip("/")
    host = urlparse(base_url).hostname or base_url
    for known in KNOWN:
        if urlparse(known.base_url).hostname == host:
            return Provider(known.id, known.name, base_url, known.prefixes, known.default_model, known.headers)
    return Provider("custom", host, base_url)


def candidates(key: str, base_url: str = "") -> list[Provider]:
    """A lehetséges szolgáltatók valószínűségi sorrendben.

    Megadott címnél csak az. Különben a kulcs eleje szerint: a leghosszabb illeszkedő előtag
    nyer, utána jönnek a nem árulkodó kulcsú szolgáltatók (egy „sk-…” kulcs lehet DeepSeeké is).
    """
    if base_url.strip():
        return [custom(base_url)]
    matches = sorted(
        ((max(len(p) for p in prov.prefixes if key.startswith(p)), prov) for prov in KNOWN
         if any(key.startswith(p) for p in prov.prefixes)),
        key=lambda pair: -pair[0],
    )
    # Egyértelmű előtagnál (sk-ant-, AIza…) csak az a szolgáltató kapja meg a kulcsot.
    ordered = [prov for length, prov in matches if length == matches[0][0]] if matches else []
    if not ordered or (ordered[0] is OPENAI and matches[0][0] == len("sk-")):
        # Sima „sk-…” vagy ismeretlen formátum: OpenAI a legvalószínűbb, de lehet más is.
        # (Egy „sk-proj-…” kulcs biztosan OpenAI-é: azt nem küldjük el máshova.)
        ordered += [prov for prov in (OPENAI, DEEPSEEK, MISTRAL, OPENROUTER) if prov not in ordered]
    return ordered


def resolve(key: str, base_url: str = "") -> Provider:
    """Futásidőben (indításkor): a legvalószínűbb szolgáltató, hálózati próba nélkül."""
    found = candidates(key, base_url)
    return found[0] if found else OPENAI


# --- modellválasztás ---------------------------------------------------------

# Ezek nem chatmodellek (vagy nem szöveges kimenetűek).
_NOT_CHAT = re.compile(
    r"embed|tts|whisper|dall-e|image|imagen|audio|realtime|moderation|transcribe|search|"
    r"speech|vision-preview|guard|veo|aqa|computer-use|codex|turbo-instruct|babbage|davinci|-live|"
    r"rerank|(^|[/-])(e5|bge|gte)-",
    re.IGNORECASE,
)

# Előnyben részesített chatmodellek, sorrendben. Egy mintán belül a legújabb verzió nyer.
_PREFERENCE = [
    r"claude-sonnet",
    r"claude-opus",
    r"claude-haiku",
    r"(^|/)gpt-5(\.\d+)?(-mini)?$",
    r"(^|/)gpt-5",
    r"(^|/)gpt-4\.1(?!-nano)",
    r"(^|/)gpt-4o",
    r"gemini-[\d.]+-pro",
    r"gemini-[\d.]+-flash(?!-lite)",
    r"gemini",
    r"llama-3\.3-70b",
    r"grok-\d",
    r"mistral-large",
    r"deepseek-chat",
    r"qwen",
    r"llama",
    r"instruct",  # HF-stílusú nevek egy egyetemi gatewayen (…-Instruct): chatmodellek
]


def _natural(text: str) -> list:
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", text)]


def normalize_model_id(model_id: str) -> str:
    # A Gemini OpenAI-kompatibilis listája „models/gemini-…” alakban adja vissza.
    return model_id.removeprefix("models/")


def rank_models(model_ids: list[str]) -> list[str]:
    """A modellista sorba rendezve: a legalkalmasabb chatmodellek elöl."""
    ids = [normalize_model_id(m) for m in model_ids if m and not _NOT_CHAT.search(m)]
    ranked: list[str] = []
    for pattern in _PREFERENCE:
        group = [m for m in ids if re.search(pattern, m, re.IGNORECASE) and m not in ranked]
        # A legújabb elöl; az „-preview”/„-exp” változatok a stabilak mögé.
        group.sort(key=lambda m: (bool(re.search(r"preview|exp|beta", m)), [-x if isinstance(x, int) else x for x in _natural(m)]))
        ranked += group
    return ranked + [m for m in ids if m not in ranked]
