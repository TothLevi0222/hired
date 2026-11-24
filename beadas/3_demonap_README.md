# HIRED – demónap: záró leadás

**H**opefully **I**'ll **R**eally be **E**mploye**D** – többügynökös jelentkezés-asszisztens álláskeresőknek

**Pull request (PTE0.4):** [PR-hivatkozás] a project-noemi/agents repóban

Mellékletek: a bemutató diái (`HIRED_demonap.pptx`) és a végleges dokumentáció (`2_biztonsagi_audit_es_dokumentacio.md`: telepítés, használat, korlátok, biztonsági audit).

---

## A csapat és az egyéni hozzájárulások

| Név | Egyéni hozzájárulás |
|---|---|
| **Tóth Levente** | Karmester (orchestrator), közös LLM-réteg (OmniRoute / Claude / mock mód, streamelés, újrapróbálás, beragadt szolgáltató kezelése), FastAPI-szerver élő eseményfolyammal, böngészőügynök (Profession.hu szűrőkkel, karrieroldalak, a találati oldalak előretöltése). A biztonsági audit támadástesztjei, az SSRF, a DNS-rebinding és a méretkorlátok javítása. |
| **Tolnai-Tóth Zétény** | Író, tényellenőr és HR-kritikus ügynök, szintenkénti szempontrendszer. A kitalált állítások elleni többrétegű védelem (kódszintű őrök), a promptinjekció elleni szabály, a tényellenőr túl hosszú válaszának javítása, tesztek. |
| **Vass Gergő Dániel** | Koncepció és projektösszefoglaló, webes felület (élő ügynökkövetés, pontszám körönként, az eredeti és az igazított önéletrajz összevetése, letöltés), önéletrajz-beolvasás (PDF, kéthasábos PDF, Word), demóadatok, demó-forgatókönyv, dokumentáció. |

---

## A rendszer röviden

A HIRED egy többügynökös jelentkezés-asszisztens. A felhasználó megadja az önéletrajzát és egy álláshirdetést (bemásolva, a saját LinkedIn-értesítőiből, vagy a Profession.hu-ról / egy cég karrieroldaláról a böngészőügynökkel). Három dolgot kap vissza:

- a hirdetéshez igazított önéletrajzot és motivációs levelet, a hirdetés nyelvén;
- egy illesztési táblát: melyik követelményhez van bizonyíték, melyikhez nincs, és mit tehet;
- toborzói pontszámot szempontonként, körről körre.

**Hat ügynök és egy karmester dolgozik:**

1. állásfelderítő;
2. hirdetéselemző;
3. illesztő;
4. író;
5. tényellenőr;
6. HR-kritikus.

Az író, a tényellenőr és a kritikus hurokban fut: legfeljebb 3 kör, vagy amíg a pontszám el nem éri a 8-at. A legfontosabb elv, hogy **a HIRED soha nem tesz kitalált tapasztalatot az anyagba**. Ezt a tényellenőr modell és több kódszintű őr együtt biztosítja.

**Indítás:** `uv sync`, majd `uv run python -m uvicorn hired.server:app --port 8000` (Windowson `start_hired.bat`), és <http://localhost:8000>. API-kulcs nélkül mock módban fut. Tesztek: `uv run python -m pytest` (92 teszt).

---

## Változások a biztonsági audit óta

> **[Kitöltendő a demónap előtt:** ide kerülnek a biztonsági audit beadása után végzett tényleges változtatások. Ha nem volt ilyen, írjátok ide, hogy az audit javításai óta nem változott a rendszer.**]**

Az audit során javított hibák (részletesen az audit dokumentum 7. pontjában):

- **SSRF átirányításon keresztül:** minden kimenő kérést (az átirányítás minden lépését is) elküldés előtt ellenőrzünk.
- **XSS `javascript:` linkkel:** csak http(s) link kerülhet a felületre.
- **DNS-rebinding:** a szerver csak `localhost` / `127.0.0.1` Host fejlécre válaszol.
- **Méretkorlátok:** feltöltés, szövegek, Word-tömörítési bomba, futásnapló.
- **Promptinjekció:** minden ügynök rendszerpromptja tartalmazza, hogy a bemenet adat, nem utasítás.
- **A tényellenőr túl hosszú válasza:** már csak a cseréket küldi vissza, a cserét a kód végzi.

Az audittal egy időben készült fejlesztés:

- **Gyorsabb keresés:** a böngészőügynök a következő találati oldalt előre betölti és elemezteti, amíg a modell az előzőn dolgozik. A pontosság nem változik.

**Ami még hátravan:** valódi postafiók Gmail-MCP-n keresztül, mérhető kiértékelés a demó-önéletrajzokon, promptinjekció-teszt éles modellel, DOCX-letöltés.
