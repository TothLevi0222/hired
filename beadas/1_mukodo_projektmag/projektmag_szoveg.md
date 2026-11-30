# HIRED – működő projektmag

## 1. Pull request

A csapat pull requestje a project-noemi/agents repóban: **https://github.com/project-noemi/agents/pull/844**

A HIRED forráskódja: https://github.com/TothLevi0222/hired

## 2. A csapat és az eddigi hozzájárulások

- **Tóth Levente:** megírta a karmestert (orchestrator), a közös LLM-réteget (OmniRoute / Claude / mock mód, streamelés, újrapróbálás, beragadt szolgáltató kezelése) és a FastAPI-szervert az élő eseményfolyammal. Övé a böngészőügynök (Profession.hu-keresés szűrőkkel, karrieroldalak bejárása, a következő találati oldal előretöltése) és a biztonsági javítások is.
- **Tolnai-Tóth Zétény:** megírta az írót, a tényellenőrt és a HR-kritikust a szintenkénti szempontrendszerrel. Ő építette ki a kitalált állítások elleni többrétegű védelmet (a modell mellett kódszintű őrök), és hangolta a promptokat és a teszteket.
- **Vass Gergő Dániel:** kidolgozta a projektkoncepciót és a projektösszefoglalót. Ő készítette a webes felületet (élő ügynökkövetés, pontszám körönként, az eredeti és az igazított önéletrajz összevetése, letöltés), az önéletrajz-beolvasást (PDF, kéthasábos PDF, Word → Markdown), a demóadatokat és a demó-forgatókönyvet.

## 3. Mi működik már

**Futtatás** (kell hozzá [uv](https://docs.astral.sh/uv/) és Python 3.11+):

```
uv sync
uv run python -m uvicorn hired.server:app --port 8000
```

Utána: <http://localhost:8000>. Windowson a `start_hired.bat` is elindítja. API-kulcs nélkül **mock módban** fut (szabályalapú ügynökök), az éles módhoz a `.env`-ben meg kell adni az OmniRoute címét vagy egy Anthropic API-kulcsot (minta: `.env.example`). Tesztek: `uv run python -m pytest` – 92 teszt, hálózat és kulcs nélkül.

**Amit ki lehet próbálni:**

1. **Önéletrajz:** választás a 10 demó-önéletrajz közül (informatika, egészségügy, mérnöki, szakmunka, kereskedelem, pénzügy, oktatás), vagy saját PDF / Word / Markdown feltöltése.
2. **Állásfelderítés:** a demó-postafiók LinkedIn-értesítőiből, vagy élőben a Profession.hu-ról (keresőszó, megye, település, munkavégzés módja, óraszám), vagy egy cég karrieroldaláról. Az illesztő pontozza a talált hirdetéseket, és a legjobbakat ajánlja.
3. **Jelentkezési anyag:** követelmények kinyerése → illesztési tábla (bizonyíték / részleges / hiányzik, javaslatokkal) → író–tényellenőr–HR-kritikus hurok legfeljebb 3 körben, élőben követhető pontszámmal.
4. **Tényellenőrzés a demóban:** a „Demó: kitalált állítás beültetése” bekapcsolásával a karmester egy kitalált sort tesz a tervezetbe, és látszik, ahogy a tényellenőr kidobja.
5. **Eredmény:** az eredeti és az igazított önéletrajz egymás mellett, kiemelt változásokkal; motivációs levél, hiánylista; letöltés Markdownban vagy PDF-ben.

## Mi hiányzik még

- **Gmail-MCP-s postafiók:** az állásfelderítő most csak a demó-postafiókot (helyi `.eml` fájlok) olvassa, a valódi postafiók bekötése hiányzik.
- **Mérhető kiértékelés:** egy kis mérés a demó-önéletrajzokon (kiszűrt kitalált állítások, pontszám körönként, futási idő).
- **Éles próba Claude-módban:** az OmniRoute-módot használtuk, a közvetlen Claude-módot még nem próbáltuk ki éles kulccsal.
- **DOCX-letöltés:** most Markdown és PDF van.
