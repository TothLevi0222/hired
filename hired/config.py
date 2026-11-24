"""Beállítások – minden a környezeti változókból / a .env fájlból jön."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data" / "demo"
WEB_DIR = ROOT / "web"

MODEL = os.getenv("HIRED_MODEL", "claude-opus-5-5")
MAX_ROUNDS = int(os.getenv("HIRED_MAX_ROUNDS", "3"))
TARGET_SCORE = int(os.getenv("HIRED_TARGET_SCORE", "8"))
TOP_N = int(os.getenv("HIRED_TOP_N", "5"))
# A mock ügynökök mesterséges késleltetése, hogy a felületen látszódjon a folyamat.
MOCK_DELAY = float(os.getenv("HIRED_MOCK_DELAY", "0.8"))

# OmniRoute: OpenAI-kompatibilis AI-gateway, ami több szolgáltató között oszt el és
# tartalékmodellre vált. Ha be van állítva a címe, az ügynökök ezen keresztül futnak.
OMNIROUTE_BASE_URL = os.getenv("OMNIROUTE_BASE_URL", "").strip().rstrip("/")
OMNIROUTE_API_KEY = os.getenv("OMNIROUTE_API_KEY", "").strip()
# A modell vagy combo neve, ahogy az OmniRoute felületén szerepel.
OMNIROUTE_MODEL = os.getenv("OMNIROUTE_MODEL", "").strip() or MODEL
OMNIROUTE_TIMEOUT = float(os.getenv("OMNIROUTE_TIMEOUT", "180"))
# Ha ennyi másodpercig nem jön valódi válaszdarab (csak életjel), a szolgáltató beragadt: újrapróbálás.
OMNIROUTE_STALL_TIMEOUT = float(os.getenv("OMNIROUTE_STALL_TIMEOUT", "45"))
OMNIROUTE_MAX_TOKENS = int(os.getenv("OMNIROUTE_MAX_TOKENS", "8000"))

# A HIRED csak ezeken a host-neveken válaszol (DNS-rebinding ellen). Vesszővel elválasztva.
ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("HIRED_ALLOWED_HOSTS", "localhost,hired.localhost,127.0.0.1,[::1],testserver").split(",")
    if host.strip()
]

# Böngészőügynök: auto (Playwright, ha telepítve van, különben sima HTTP) | playwright | http
BROWSER = os.getenv("HIRED_BROWSER", "auto").strip().lower()
# Legfeljebb ennyi oldalt nyit meg a böngészőügynök egy keresésnél (pl. találati oldalak lapozása).
BROWSER_MAX_PAGES = int(os.getenv("HIRED_BROWSER_MAX_PAGES", "3"))
# Ennyi hirdetésnél abbahagyja a lapozást.
BROWSER_MAX_JOBS = int(os.getenv("HIRED_BROWSER_MAX_JOBS", "25"))
BROWSER_TIMEOUT = float(os.getenv("HIRED_BROWSER_TIMEOUT", "30"))
# Playwright-csatorna: üres = a Playwright saját Chromiuma, vagy msedge / chrome (a gépen lévő böngésző).
BROWSER_CHANNEL = os.getenv("HIRED_BROWSER_CHANNEL", "").strip()


def llm_mode() -> str:
    """'omniroute', 'claude' vagy 'mock'.

    HIRED_LLM=omniroute|claude|mock felülírja. Alapból: ha meg van adva az OmniRoute
    címe, azon keresztül megy; különben ha van Anthropic-hitelesítő, közvetlenül a
    Claude API-n; ha egyik sincs, a mock ügynökök futnak.
    """
    forced = os.getenv("HIRED_LLM", "auto").strip().lower()
    if forced in ("omniroute", "claude", "mock"):
        return forced
    if OMNIROUTE_BASE_URL:
        return "omniroute"
    has_credentials = bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))
    return "claude" if has_credentials else "mock"
