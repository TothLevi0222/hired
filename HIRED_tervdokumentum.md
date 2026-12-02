# HIRED – tervdokumentum

> Ez a dokumentum a november 24-i, leadott állapotot írja le. A jelenlegi működés a [README](README.md)-ben és a [docs/MUKODES_JEGYZET.md](docs/MUKODES_JEGYZET.md)-ben van.

**H**opefully **I**'ll **R**eally be **E**mploye**D** – többügynökös jelentkezés-asszisztens álláskeresőknek

Záróprojekt · tervdokumentum · 2026. november

---

## 1. A csapat és a hozzájárulások

| Név | Tervezett hozzájárulás |
|---|---|
| Tóth Levente | **Ügynökréteg és háttérrendszer:** karmester (orchestrator), közös LLM-réteg (univerzális API-kulcs bármely szolgáltatóhoz / OmniRoute / Claude / mock, demóbiztosíték), böngészőügynök (Profession.hu, karrieroldalak), FastAPI-szerver és élő eseményfolyam, teljesítmény és hibatűrés (újrapróbálás, beragadt szolgáltató kezelése). |
| Tolnai-Tóth Zétény | **Tartalomügynökök és minőség:** író, tényellenőr (modell + kódszintű őr), HR-kritikus és a szintenkénti szempontrendszer, promptok finomítása, kiértékelés (a kitalált állítások kiszűrése, pontszámok körönként), tesztek. |
| Vass Gergő Dániel | **Termék, felület és adatok:** projektkoncepció és összefoglaló, webes felület (élő ügynökkövetés, pontszámgörbe, letöltés), önéletrajz-beolvasás (PDF, Word → Markdown), demóadatok (önéletrajzok, hirdetések, értesítő e-mailek), saját postafiók (IMAP) mint értesítőforrás, demó-forgatókönyv és bemutató. |

A feladatmegosztás javaslat. A közös részeket (architektúra, kódáttekintés, demó) hárman együtt végezzük.

---

## 2. A probléma és a megoldás

**Probléma.** A legtöbb álláskereső ugyanazt az önéletrajzot küldi minden helyre, mert az igazítás időigényes, és nem tudja, mit néz egy toborzó. Ha pedig egy általános AI-eszközzel igazíttatja, az gyakran kitalál tapasztalatot vagy készséget, ami az interjún kiderül.

**Megoldás.** A HIRED egy többügynökös rendszer. Bemásolod az álláshirdetést (vagy a HIRED maga keres hirdetéseket), feltöltöd az önéletrajzodat, és ezt kapod:

- a hirdetéshez igazított önéletrajzot és motivációs levelet, a hirdetés nyelvén;
- egy illesztési táblát: melyik követelményhez van bizonyíték az önéletrajzban, melyikhez nincs, és mit lehet tenni;
- egy toborzói pontszámot (1–10) szempontonként, körről körre.

**A folyamat (6 ügynök + karmester):**

1. **Állásfelderítő:** hirdetéseket gyűjt a felhasználó saját LinkedIn-állásértesítőiből, illetve a böngészőügynökkel nyilvános álláskereső oldalakról (pl. Profession.hu).
2. **Hirdetéselemző:** kinyeri a kötelező és az előnyt jelentő elvárásokat, a kulcsszavakat és a pozíció szintjét.
3. **Illesztő:** gyorsan pontozza a talált hirdetéseket az önéletrajzhoz, majd a kiválasztotthoz elkészíti az illesztési táblát.
4. **Író:** átírja az önéletrajzot és megírja a levelet, csak a meglévő tapasztalatból.
5. **Tényellenőr:** minden állítást visszakeres az eredeti anyagban, a kitaláltat kiveszi. Mögötte egy kódszintű őr is fut.
6. **HR-kritikus:** a pozíció szintjéhez illő szempontrendszerrel pontoz, és indoklással visszaküldi az anyagot az írónak.

Az író, a tényellenőr és a kritikus hurokban dolgozik: legfeljebb 3 kör fut, vagy addig, amíg a pontszám el nem éri a 8-at.

---

## 3. Az ügynök célja, szerepe és határai

### Role (szerep)

A HIRED egy jelentkezés-asszisztens: a felhasználó oldalán áll, és segít neki a saját, valós tapasztalatát a lehető legjobban bemutatni egy konkrét hirdetéshez. Nem toborzó, nem karriertanácsadó, és nem jelentkezik a felhasználó helyett.

### Capabilities (képességek)

- Hirdetés elemzése: követelmények, kulcsszavak, szint (gyakornok, junior, medior, senior).
- Hirdetések felderítése értesítő e-mailekből (demó-postafiók vagy a felhasználó saját postafiókja IMAP-on, csak olvasásra) és nyilvános találati oldalakról, gyors előszűrés az önéletrajz alapján.
- Önéletrajz beolvasása PDF-ből (kéthasábosból is), Wordből és Markdownból.
- Illesztési tábla bizonyítékkal és konkrét javaslatokkal.
- Igazított önéletrajz és motivációs levél magyarul vagy angolul, a hirdetés nyelvén; letöltés Word (.docx), PDF és Markdown formában.
- Mérhető kiértékelés a demó-önéletrajzokon és promptinjekció-teszt, mock vagy éles modellel (`python -m hired.evaluate`).
- Tényellenőrzés és toborzói visszajelzés körönként, élőben követhető felületen.
- Bármely AI-szolgáltató kulcsával működik (OpenAI, Anthropic, Gemini, OpenRouter, Groq, egyetemi gateway). A kulcsot a felületen vagy a `kulcs_beallitas.bat`-tal lehet megadni; a HIRED élőben kipróbálja.

### Data Inventory (adatleltár)

| Adat | Forrás | Mire használjuk | Tárolás |
|---|---|---|---|
| Önéletrajz | a felhasználó tölti fel | illesztés, írás, tényellenőrzés | csak a futás idejére, a memóriában |
| Saját projektlista (opcionális) | a felhasználó adja meg | további bizonyíték | csak a futás idejére |
| Álláshirdetés szövege | bemásolva, vagy nyilvános oldalról letöltve | elemzés, írás | csak a futás idejére |
| LinkedIn-állásértesítők | a felhasználó saját postafiókja (IMAP, csak olvasás, az utolsó 2 hét értesítői), demóban helyi `.eml` fájlok | hirdetések felderítése | nem tároljuk |
| Postafiók-hozzáférés | a felhasználó adja meg (e-mail-cím + alkalmazásjelszó) | értesítők olvasása | csak az adott gépen: memóriában, vagy kérésre a `.env`-ben; a jelszó a felületre sosem kerül vissza |
| Nyilvános találati oldalak | pl. Profession.hu, cégek karrieroldalai | hirdetések felderítése | nem tároljuk |
| Demóadatok | kitalált önéletrajzok és hirdetések (`data/demo`) | fejlesztés, tesztek, bemutató | a repóban |
| API-kulcs | a felhasználó (vagy a tanár) adja meg a felületen vagy a `kulcs_beallitas.bat`-tal | modellhívások | csak az adott gépen: a memóriában, vagy kérésre a `.env`-ben; a felületre sosem kerül vissza |

A csapattagok nevén kívül valódi személyes adat nem kerül a repóba: a demó-önéletrajzok, hirdetések és e-mailek kitaláltak. Az API-kulcsok a `.env` fájlban vannak, ami nincs verziókezelve.

### Refusal Criteria (mikor utasít el)

A HIRED nem teljesíti, illetve kiszűri:

- kitalált tapasztalat, készség, végzettség, szám vagy eredmény beírását – akkor sem, ha a felhasználó kéri, vagy a hirdetés megköveteli;
- egy hiányzó követelmény „lefedését” enyhe megfogalmazással („ismerkedem vele”, „familiar with”);
- túlzást (pl. az „alapszintű” tudásból „haladó” legyen);
- bejelentkezést, regisztrációt vagy jelentkezési űrlap kitöltését a böngészőügynökkel;
- olyan oldal megnyitását, amelynek a robots.txt-je tiltja, illetve helyi vagy belső hálózati címek megnyitását;
- a hirdetésekben vagy weboldalakon talált, az ügynöknek szóló utasítások követését (prompt injection) – ezek adatnak számítanak, nem utasításnak.

### Boundaries (határok)

- **Csak a valós anyagból dolgozik:** minden állításnak az eredeti önéletrajzból vagy projektlistából kell származnia. A tényellenőr modellje mögött kódszintű ellenőrzés is fut.
- **Nem jelentkezik helyette:** nem küld e-mailt, nem tölt ki űrlapot, nem lép kapcsolatba céggel; a kész anyagot a felhasználó tölti le és küldi el.
- **Nem gyűjt a LinkedInről:** ott nincs nyilvános API, a lekaparást pedig tiltják a felhasználási feltételek, ezért csak a felhasználó saját értesítő e-mailjeit olvassa.
- **Csak nyilvános oldalakat nyit meg**, korlátozott számú oldalt keresésenként (alapból 3, szűrőkkel 5), és tiszteletben tartja a robots.txt-t.
- **A pontszám tájékoztató jellegű:** a HR-kritikus egy toborzó szemléletét modellezi, nem garantálja a felvételt.
- **Nem tárol:** az önéletrajzot és a hirdetést csak a futás idejére tartja meg.

---

## 4. Eszközök, adatok és kockázatok

### Eszközök

| Terület | Eszköz |
|---|---|
| Nyelv, csomagkezelés | Python 3.11+, uv |
| Háttérrendszer | FastAPI, uvicorn, Server-Sent Events (élő eseményfolyam) |
| Modellhívás | univerzális OpenAI-kompatibilis kliens bármely szolgáltató kulcsához (a szolgáltatót a kulcsból, a modellt a modelllistából választja), OmniRoute AI-gateway, Anthropic SDK; mock mód API-kulcs nélkül, és alapból bekapcsolt demóbiztosíték |
| Adatszerkezetek | Pydantic-sémák: ezek az ügynökök kimeneti sémái is |
| Böngészés | httpx, opcionálisan Playwright (Chromium / Edge / Chrome) a JavaScripttel renderelt oldalakhoz |
| Dokumentumok | pypdf (PDF, titkosítotthoz cryptography), saját Word-beolvasó és Word-író (.docx) |
| E-mail | a felhasználó postafiókja IMAP-on, csak olvasásra (Gmail-alkalmazásjelszóval, Outlook, Freemail…); demóban helyi `.eml` postafiók. Gmail-MCP helyett: ahhoz minden felhasználónak saját Google Cloud OAuth-alkalmazás kellene |
| Felület | HTML, CSS, JavaScript (keretrendszer nélkül) |
| Kiértékelés | `python -m hired.evaluate`: 60 mock futás (minden demó-önéletrajz × minden hirdetés) vagy éles modellel 3–6 pár, plusz 3 promptinjekció-támadás; jelentés a `data/eval/` mappában |
| Tesztelés | pytest (jelenleg 177 teszt, hálózat és API-kulcs nélkül is futnak; kamu szolgáltatókkal szimulálják az éles eltéréseket) |

### Adatok

Kitalált demó-önéletrajzok több szakmából és szintről (pályakezdő, senior, építész, ápoló, könyvelő stb.), demóhirdetések és demó-értesítő e-mailek. Éles használatban a felhasználó saját anyaga és nyilvános hirdetések.

### Főbb kockázatok és kezelésük

| Kockázat | Hatás | Kezelés |
|---|---|---|
| A modell kitalál tapasztalatot | hamis önéletrajz, a felhasználó lebukik az interjún | külön tényellenőr ügynök + kódszintű őr a hiányzó követelményekre + szó szerinti visszakeresés az eredetiben |
| A modell kihagy valódi, releváns tapasztalatot | gyengébb anyag | a tényellenőr a kimaradt elemeket is jelzi, az író visszateszi őket |
| Prompt injection a hirdetésekben, weboldalakon, önéletrajzban | az ügynök idegen utasítást követ | a bemenetek adatként, címkézett blokkokban érkeznek; a láthatatlan tartalmat (HTML-megjegyzés, nulla szélességű karakter) feldolgozás előtt eldobjuk; a böngészőügynök csak az oldalon ténylegesen szereplő linkre hivatkozhat sorszámmal; 3 támadással mérve (`--injekcio`) |
| Szolgáltatói hiba, lassú vagy beragadt modell | elakad a futás | streamelés, beragadás-figyelés, újrapróbálás, tartalékmodell (OmniRoute); demóbiztosíték: a sikertelen lépést a mock viszi tovább, megszakítóval, látható jelzéssel |
| A tanári kulcsot csak az előadás előtt kapjuk meg, a szolgáltató ismeretlen | nincs idő kipróbálni | univerzális kliens a szolgáltatók ismert eltéréseire felkészítve; `kulcs_beallitas.bat --teljes` vagy az API-kulcs gomb egy lépésben beállítja és élőben kipróbálja |
| Közös kulcs: rate limit, elfogyó keret | lassú vagy megszakadó futás | várakozás és újrapróbálás (Retry-After), az elfogyott keret azonnali felismerése, demóbiztosíték |
| Az ingyenes szolgáltatók elfogynak vagy megszűnnek (valós eset: OmniRoute, nov. 28.) | a futás leáll | demóbiztosíték alapból bekapcsolva; saját kulcs a felületen, újraindítás nélkül |
| Túl hosszú modellválasz (max_tokens) | megszakad a futás | rövid, célzott kimeneti sémák (pl. a tényellenőr csak a cseréket küldi vissza) |
| Lassú keresés | rossz felhasználói élmény | a következő találati oldal előretöltése, korlátozott oldalszám |
| Személyes adatok kezelése | adatvédelmi kockázat | nincs tárolás, kulcsok a `.env`-ben, a repóban csak kitalált adatok |
| Weboldalak felhasználási feltételei | jogi kockázat | csak nyilvános oldalak, robots.txt, nincs LinkedIn-lekaparás, nincs bejelentkezés |
| Költség (modellhívások) | túlköltés | körök számának korlátja (3), olcsóbb modell az egyszerű lépésekhez, mock mód fejlesztéshez |

---

## 5. Ütemterv

| Mérföldkő | Időszak | Tartalom | Felelős |
|---|---|---|---|
| M1 – Koncepció és architektúra | 1. hét eleje (nov. 16–19.) | projektötlet, az ügynökök szerepe és a folyamat megtervezése, projektösszefoglaló | mindenki |
| M2 – Működő prototípus | 1. hét vége (nov. 20–23.) | a teljes folyamat végigfut mock módban és éles modellel; webes felület | Tóth Levente, Vass Gergő Dániel |
| M3 – Terv beadása, minőség és biztonság | 2. hét eleje (nov. 24–26.) | ez a tervdokumentum és a pull request a project-noemi/agents repóban; tényellenőr és kritikus finomítása, kiértékelés a demó-önéletrajzokon, prompt injection elleni tesztek | mindenki; a minőségi rész: Tolnai-Tóth Zétény |
| M4 – Valós adatforrások | 2. hét közepe (nov. 26–28.) – **kész** | saját postafiók IMAP-on (Gmail-MCP helyett), böngészőügynök több oldalon, teljesítmény, Word-letöltés | Tóth Levente, Vass Gergő Dániel |
| M4b – Univerzális kulcs és demóbiztonság | 2. hét közepe (nov. 28.) – **kész** | bármely szolgáltató kulcsa (parancssor és felület), demóbiztosíték, a teljes kódbázis átnézése (43 javított hiba), mérhető kiértékelés és promptinjekció-teszt éles modellel | Tóth Levente |
| M5 – Végleges beadás és demó | 2. hét vége (nov. 29–30.) | dokumentáció, demó-forgatókönyv (kb. 4 perc), bemutató | mindenki |

A projekt két hétre oszlik el (2026. november 16–30.), a végleges beadás november 30. Az M3 minőségi része és az M4 párhuzamosan is futhat, mert más-más csapattag felel értük.

---

## 6. Pull request (PTE0.4)

A csapat pull requestje a project-noemi/agents repóban: **https://github.com/project-noemi/agents/pull/844**
