"""Univerzális API-kulcs beállítása és kipróbálása egy lépésben.

    uv run python -m hired.keycheck                  # bekéri a kulcsot (rejtve), kipróbálja, .env-be írja
    uv run python -m hired.keycheck --teljes         # + egy teljes próbafutás a demóadatokkal
    uv run python -m hired.keycheck --cim https://gateway.egyetem.hu/v1 --modell gpt-4o

Mit csinál:
1. a kulcs elejéből kitalálja a szolgáltatót (vagy a megadott címet használja),
2. lekéri a modelllistát, és kiválasztja a legalkalmasabb chatmodellt,
3. küld egy apró kérést, majd egy sémás (JSON) kérést – pont úgy, ahogy az ügynökök –,
4. ha működik, beírja a .env-be (a régit .env.bak-ként megtartja),
5. --teljes esetén végigfuttat egy teljes jelentkezést a demó-önéletrajzzal.

A kulcs sosem jelenik meg a képernyőn (kivetítő!), csak az eleje és a vége.
"""

from __future__ import annotations

import argparse
import asyncio
import contextvars
import getpass
import re
import shutil
import sys
import time
from pathlib import Path

from pydantic import BaseModel

from . import config, providers
from .llm import LLMError, OpenAICompatLLM, _retry_after


class _Ping(BaseModel):
    ok: bool
    nyelv: str
    osszeg: int


ENV_KEYS = ("HIRED_LLM", "HIRED_API_KEY", "HIRED_API_BASE_URL", "HIRED_API_MODEL")


# A felületről indított próbánál (server.py) a kiírásokat összegyűjtjük, nem a konzolra írjuk.
_sink: contextvars.ContextVar[list[str] | None] = contextvars.ContextVar("keycheck_sink", default=None)


def _say(text: str = "") -> None:
    sink = _sink.get()
    if sink is not None:
        sink.append(text)
        return
    print(text, flush=True)


async def find_working(key: str, base_url: str = "", model: str = "", transport=None):
    """A kulcshoz tartozó működő (szolgáltató, modell), vagy None. _StopSearch-öt dobhat."""
    for provider in providers.candidates(key, base_url):
        found = await _try_provider(key, provider, model, transport)
        if found:
            return provider, found[0]
    return None


async def probe(key: str, base_url: str = "", model: str = "", transport=None) -> dict:
    """Ugyanaz a próba, mint a kulcs_beallitas.bat-é, a felületnek: eredmény + a próba naplója."""
    log: list[str] = []
    token = _sink.set(log)
    try:
        key = providers.clean_key(key)
        base_url = providers.clean_key(base_url) if base_url else ""
        if not key:
            return {"ok": False, "log": ["Nem adtál meg kulcsot."]}
        _say(f"Kulcs: {providers.mask(key)}  ({len(key)} karakter)")
        try:
            found = await find_working(key, base_url, model.strip(), transport)
        except _StopSearch as stop:
            _say(str(stop).split("\n")[0])
            if stop.code == 5:
                _say("Írd be a modell nevét a Modell mezőbe (kérdezd meg, aki a kulcsot adta).")
            elif stop.code == 4:
                _say("Próbáld újra 1-2 perc múlva, vagy írd be a modell nevét a Modell mezőbe.")
            return {"ok": False, "log": [line.strip() for line in log if line.strip()]}
        if not found:
            _say("Egyik próbált szolgáltatóval sem működött. Ha a kulcshoz saját cím (base URL) tartozik, add meg a Cím mezőben.")
            return {"ok": False, "log": [line.strip() for line in log if line.strip()]}
        provider, chosen = found
        return {"ok": True, "provider": provider, "model": chosen, "key": key,
                "log": [line.strip() for line in log if line.strip()]}
    finally:
        _sink.reset(token)


class _StopSearch(Exception):
    """A kulcs ennél a szolgáltatónál érvényes, de most nem próbálható tovább: ne küldjük máshova."""

    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


async def _ping_with_patience(llm: OpenAICompatLLM) -> tuple[int, str]:
    """Apró próbakérés; rate limitnél (közös kulcs, az egész csoport most próbálja) kivárjuk."""
    status, text = 0, ""
    for attempt in range(4):
        status, text = await llm.ping()
        if status != 429:
            break
        pause = _retry_after(llm._last_headers, attempt)
        _say(f"   {llm.model}: túl sok kérés (429), {pause:.0f} mp múlva újra…")
        await asyncio.sleep(pause)
    return status, text


async def _try_provider(key: str, provider: providers.Provider, model: str, transport=None) -> tuple[str, list[str]] | None:
    """(működő modell, modelllista) vagy None, ha ezzel a szolgáltatóval nem megy."""
    probe = OpenAICompatLLM(api_key=key, base_url=provider.base_url, model=model or provider.default_model or "x",
                            provider=provider, transport=transport)
    _say(f"\n→ {provider.name}  ({provider.base_url})")
    try:
        status, models = await probe.list_models()
    except Exception as exc:  # hálózati hiba, rossz cím
        _say(f"   nem érhető el: {type(exc).__name__}: {exc}")
        return None
    if status in (401, 403):
        _say(f"   a kulcsot nem fogadja el ({status}).")
        return None
    key_accepted = bool(models)
    if models:
        _say(f"   kulcs elfogadva, {len(models)} modell érhető el.")
    else:
        _say(f"   a modelllista nem kérhető le ({status}) – a megadott/alapértelmezett modellel próbálkozom.")

    if model:
        order = [model]
    else:
        order = [m for m in providers.rank_models(models)[:4] or [provider.default_model] if m]
    if not order:
        raise _StopSearch(
            "Ehhez a címhez nem kérhető le a modelllista. Kérdezd meg a tanárt, melyik modellt használjátok, és add meg:\n"
            "   kulcs_beallitas.bat --modell <modellnév>" + (f" --cim {provider.base_url}" if provider.id == "custom" else ""),
            5,
        )
    rate_limited = False
    for candidate in order:
        llm = OpenAICompatLLM(api_key=key, base_url=provider.base_url, model=candidate, provider=provider, transport=transport)
        started = time.perf_counter()
        try:
            status, text = await _ping_with_patience(llm)
        except Exception as exc:
            _say(f"   {candidate}: hiba – {type(exc).__name__}: {exc}")
            continue
        if status in (401, 403):
            _say(f"   {candidate}: a kulcsot nem fogadja el ({status}).")
            return None
        if status == 429:
            rate_limited = True
            _say(f"   {candidate}: most is túl sok kérés (429).")
            continue
        if status >= 400:
            _say(f"   {candidate}: nem megy ({status}) – {text[:160].strip()}")
            continue
        key_accepted = True
        _say(f"   {candidate}: válaszol ({time.perf_counter() - started:.1f} mp).")
        started = time.perf_counter()
        try:
            result = await llm.structured(
                agent="kulcsteszt",
                system="Tesztkérés. A nyelv mező legyen 'magyar', az osszeg a két szám összege, az ok legyen true.",
                inputs={"szamok": "17 és 25"},
                schema=_Ping,
            )
        except LLMError as exc:
            _say(f"   {candidate}: a sémás (JSON) válasz nem sikerült – {exc}")
            continue
        sema = "natív JSON-séma" if llm._json_schema_supported else "séma a promptban"
        helyes = "helyes" if result.osszeg == 42 else f"HIBÁS ({result.osszeg})"
        _say(f"   {candidate}: sémás válasz rendben ({sema}, összeg {helyes}, {time.perf_counter() - started:.1f} mp).")
        return candidate, models
    if rate_limited or key_accepted:
        # A kulcs itt érvényes: nem küldjük el más szolgáltatóknak, és nem mondjuk, hogy rossz.
        raise _StopSearch(
            f"A kulcs a(z) {provider.name} szolgáltatónál érvényes, de most nem sikerült a próba"
            + (" (túl sok kérés – az egész csoport ugyanazt a kulcsot használja)." if rate_limited else ".")
            + "\nPróbáld újra 1-2 perc múlva, vagy add meg a modellt: kulcs_beallitas.bat --modell <név>",
            4,
        )
    return None


def write_env(values: dict[str, str], env_path: Path) -> Path | None:
    """A megadott kulcsokat átírja / hozzáírja a .env-ben; a régit .env.bak-ként menti.

    Egy kulcs többször is szerepelhet (pl. egy próbához hozzáírt HIRED_LLM=mock sor): a python-dotenv
    az utolsót veszi, ezért az elsőt átírjuk, a többit kikommentezzük.
    """
    # Sortörés (vagy más vezérlőkarakter) egy értékben új sort csempészhetne a .env-be (pl. a
    # postafiók-mezőkből egy HIRED_LLM=... sort): kiszűrjük.
    values = {name: re.sub(r"[\x00-\x1f\x7f]", "", value) for name, value in values.items()}
    backup = None
    lines: list[str] = []
    if env_path.exists():
        backup = env_path.with_name(".env.bak")
        shutil.copyfile(env_path, backup)
        lines = env_path.read_text(encoding="utf-8-sig").splitlines()
    remaining = dict(values)
    written: set[str] = set()
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        name = ""
        if "=" in stripped and not stripped.startswith("#"):
            name = stripped.split("=", 1)[0].strip().removeprefix("export ").strip()
        if name in remaining:
            out.append(f"{name}={remaining.pop(name)}")
            written.add(name)
        elif name in written:
            out.append(f"# {line}  (felülírta a hired.keycheck)")
        else:
            out.append(line)
    if remaining:
        out += ["", "# --- Univerzális API-kulcs (a hired.keycheck írta) ---"]
        out += [f"{name}={value}" for name, value in remaining.items()]
    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return backup


def _server_running(port: int = 8000) -> bool:
    import socket

    with socket.socket() as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


async def _full_run(llm) -> bool:
    from . import orchestrator
    from .sources import saved_posting

    cv = (config.DATA_DIR / "cv_palyakezdo.md").read_text(encoding="utf-8")
    _say("\nTeljes próbafutás (pályakezdő önéletrajz + junior Python hirdetés)…")
    run = orchestrator.Run()
    orchestrator.start(run, orchestrator.apply(run, llm, cv_text=cv, projects="", posting_text=saved_posting("4000000001")))
    started = time.perf_counter()
    ok = False
    async for event in run.stream():
        elapsed = f"{time.perf_counter() - started:6.1f} mp"
        if event["type"] == "agent_done":
            _say(f"   {elapsed}  {event.get('agent')}: {event.get('detail', '')}")
        elif event["type"] == "result":
            _say(f"   {elapsed}  pontszámok körönként: {event.get('scores')}")
        elif event["type"] == "error":
            _say(f"   {elapsed}  HIBA: {event.get('message')}")
        elif event["type"] == "run_done":
            ok = True
    _say("   A teljes folyamat végigfutott." if ok else "   A teljes folyamat NEM futott végig.")
    return ok


async def main(argv: list[str] | None = None, *, transport=None, env_path: Path | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m hired.keycheck", description="Univerzális API-kulcs beállítása")
    parser.add_argument("--kulcs", help="a kulcs (ha nincs megadva: HIRED_API_KEY, vagy rejtett bekérés)")
    parser.add_argument("--cim", default="", help="saját végpont, pl. https://gateway.pelda.hu/v1 (nem kötelező)")
    parser.add_argument("--modell", default="", help="modellnév (nem kötelező; alapból a lista alapján választ)")
    parser.add_argument("--teljes", action="store_true", help="teljes próbafutás a demóadatokkal")
    parser.add_argument("--nem-ir", action="store_true", help="ne írja a .env-be")
    parser.add_argument("--igen", action="store_true", help="ne kérdezzen rá a .env írására")
    args = parser.parse_args(argv)
    env_path = env_path or (config.ROOT / ".env")

    # Mindig kérjük (a .env-ben lehet egy régi, próbakulcs); üres Enter: a meglévő marad.
    raw = args.kulcs
    if not raw:
        keep = f" (Enter: a .env-ben lévő {providers.mask(config.API_KEY)} marad)" if config.API_KEY else ""
        raw = getpass.getpass(f"Másold be a kulcsot (nem látszik gépelés közben){keep}, majd Enter: ") or config.API_KEY
    key = providers.clean_key(raw)
    if not key:
        _say("Nem adtál meg kulcsot.")
        return 2
    base_url = providers.clean_key(args.cim) if args.cim else ""
    _say(f"Kulcs: {providers.mask(key)}  ({len(key)} karakter)")

    found = None
    try:
        result = await find_working(key, base_url, args.modell, transport)
        if result:
            provider, found = result[0], (result[1], [])
    except _StopSearch as stop:
        _say(f"\n{stop}")
        _say("A .env-be nem írtam semmit; a HIRED addig az eddigi beállítással (vagy mock módban) indul.")
        return stop.code
    if not found:
        _say("\nEgyik próbált szolgáltatóval sem működött.")
        _say("Kérdezd meg a tanárt, milyen CÍMHEZ (base URL) tartozik a kulcs, és add meg így:")
        _say("   kulcs_beallitas.bat --cim https://…/v1")
        _say("A HIRED addig is működik mock módban (vagy az eddigi beállítással).")
        return 1

    model, _ = found
    values = {
        "HIRED_LLM": "api",
        "HIRED_API_KEY": key,
        "HIRED_API_BASE_URL": provider.base_url,
        "HIRED_API_MODEL": model,
    }
    _say(f"\nMŰKÖDIK: {provider.name} · {model}")

    full_ok = True
    if args.teljes:
        llm = OpenAICompatLLM(api_key=key, base_url=provider.base_url, model=model, provider=provider, transport=transport)
        full_ok = await _full_run(llm)
        if not full_ok:
            _say("   A kulcs működik, de a teljes futás elakadt. Tipp: másik modell (--modell …), vagy a")
            _say("   hagyjátok bekapcsolva a demóbiztosítékot (ne legyen HIRED_FALLBACK=off a .env-ben).")

    if args.nem_ir:
        return 0 if full_ok else 3
    if not args.igen:
        answer = input(f"\nBeírjam a {env_path.name} fájlba (a régit {env_path.name}.bak-ként megtartom)? [I/n] ")
        if answer.strip().lower() not in ("", "i", "igen", "y", "yes"):
            _say("Nem írtam semmit.")
            return 0
    backup = write_env(values, env_path)
    _say(f"Beírva: {env_path}" + (f" (régi: {backup.name})" if backup else ""))
    if _server_running():
        _say("A HIRED már fut, és a régi beállítással megy: zárd be a „HIRED” ablakot, majd indítsd: start_hired.bat")
    else:
        _say("Indítsd a HIRED-et: start_hired.bat")
    return 0 if full_ok else 3


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        sys.exit(130)
