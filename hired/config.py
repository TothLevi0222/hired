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
# Claude-módban (ANTHROPIC_API_KEY) gyors modell a mellékes lépésekre (effort="low"), ugyanúgy, mint
# api módban a HIRED_API_MODEL_FAST. Üresen: minden ügynök a HIRED_MODEL-t használja.
MODEL_FAST = os.getenv("HIRED_MODEL_FAST", "").strip()
MAX_ROUNDS = int(os.getenv("HIRED_MAX_ROUNDS", "3"))
TARGET_SCORE = int(os.getenv("HIRED_TARGET_SCORE", "8"))
# A záró tényellenőrzésre legfeljebb ennyit várunk (mp). Az anyagot a körben már ellenőriztük:
# ha a modell (pl. egy beragadt OmniRoute-szolgáltató) nem válaszol, a kódszintű őr még lefut,
# és a körben ellenőrzött változat marad – a futás nem áll percekig a végén. Ugyanennyit várunk a
# végső pontozásra (kritikus a végleges anyagon); ha az kimarad, a legjobb kör pontszáma marad.
FINAL_CHECK_TIMEOUT = float(os.getenv("HIRED_FINAL_CHECK_TIMEOUT", "120"))
# A nyelvi ellenőrre (helyesírás, nyelvtan, fordítás) legfeljebb ennyit várunk (mp); utána csak a
# szabályalapú javítások futnak le.
PROOFREAD_TIMEOUT = float(os.getenv("HIRED_PROOFREAD_TIMEOUT", "90"))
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

# Univerzális API-kulcs (pl. a tanártól): bármely OpenAI-kompatibilis szolgáltató vagy gateway.
# A cím és a modell elhagyható: a cím a kulcs elejéből, a modell a szolgáltató listájából jön
# (lásd providers.py). Beállítani és kipróbálni: kulcs_beallitas.bat / python -m hired.keycheck
API_KEY = os.getenv("HIRED_API_KEY", "").strip()
API_BASE_URL = os.getenv("HIRED_API_BASE_URL", "").strip().rstrip("/")
API_MODEL = os.getenv("HIRED_API_MODEL", "").strip()
# Gyors, olcsó modell a mellékes lépésekre (effort="low": hirdetéselemzés, gyorspontozás, nyelvi
# ellenőrzés, böngészés, formázás). Az író, a tényellenőr és a kritikus marad a HIRED_API_MODEL-en.
# Üresen: minden ügynök a HIRED_API_MODEL-t használja.
API_MODEL_FAST = os.getenv("HIRED_API_MODEL_FAST", "").strip()
# Ennyi másodpercet várunk az első válaszdarabra (gondolkodó modellek sokáig hallgatnak előtte).
API_FIRST_TOKEN_TIMEOUT = float(os.getenv("HIRED_API_FIRST_TOKEN_TIMEOUT", "150"))
# Demóbiztosíték, alapból BEKAPCSOLVA: ha egy éles hívás végleg elbukik (elfogyott ingyenes keret,
# megszűnt modell, nincs hálózat), az adott ügynök szabályalapúan fut tovább, és a felület ezt jelzi.
# Kikapcsolás: HIRED_FALLBACK=off (ekkor egy ilyen hiba leállítja a futást).
FALLBACK = "off" if os.getenv("HIRED_FALLBACK", "").strip().lower() in ("off", "ki", "none", "0", "false") else "mock"

# Saját postafiók (IMAP, csak olvasás) az állásértesítőkhöz. Beállítható a felületen is.
MAIL_ADDRESS = os.getenv("HIRED_MAIL_ADDRESS", "").strip()
MAIL_PASSWORD = os.getenv("HIRED_MAIL_PASSWORD", "").strip()  # Gmailnél alkalmazásjelszó
MAIL_HOST = os.getenv("HIRED_MAIL_HOST", "").strip()  # üresen: az e-mail-cím domainje alapján
MAIL_SENDERS = [
    s.strip()
    for s in os.getenv("HIRED_MAIL_SENDERS", "jobalerts-noreply@linkedin.com,jobs-noreply@linkedin.com").split(",")
    if s.strip()
]
MAIL_DAYS = int(os.getenv("HIRED_MAIL_DAYS", "14"))

# Interjúfigyelő: ennyi percenként nézi át a saját postafiókot (amíg a HIRED fut); 0 = csak gombnyomásra.
INTERVIEW_POLL_MINUTES = float(os.getenv("HIRED_INTERVIEW_POLL_MINUTES", "15"))
# Az utolsó ennyi nap leveleit nézi (feladótól függetlenül, csak olvasásra).
INTERVIEW_DAYS = int(os.getenv("HIRED_INTERVIEW_DAYS", "14"))
# A felismert interjúk helye ezen a gépen (személyes adat: nincs verziókezelve).
INTERVIEW_STORE = ROOT / "data" / "local" / "interjuk.json"
# Az adatkezelési hozzájárulás (melyik postafiókra és melyik modellszolgáltatóra, mikor).
INTERVIEW_CONSENT = ROOT / "data" / "local" / "interjufigyelo_hozzajarulas.json"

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
    """'api', 'omniroute', 'claude' vagy 'mock'.

    HIRED_LLM=api|omniroute|claude|mock felülírja. Alapból: ha van univerzális kulcs
    (HIRED_API_KEY), azzal megy; különben ha meg van adva az OmniRoute címe, azon keresztül;
    különben ha van Anthropic-hitelesítő, közvetlenül a Claude API-n; ha egyik sincs, mock.
    """
    forced = os.getenv("HIRED_LLM", "auto").strip().lower()
    if forced in ("api", "omniroute", "claude", "mock"):
        return forced
    if API_KEY:
        return "api"
    if OMNIROUTE_BASE_URL:
        return "omniroute"
    has_credentials = bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))
    return "claude" if has_credentials else "mock"
