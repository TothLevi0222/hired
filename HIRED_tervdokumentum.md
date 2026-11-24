# HIRED – tervdokumentum

**H**opefully **I**'ll **R**eally be **E**mploye**D** – többügynökös jelentkezés-asszisztens álláskeresőknek

Záróprojekt · tervdokumentum · 2026. november

---

## 1. A csapat és a hozzájárulások

| Név | E-mail | Tervezett hozzájárulás |
|---|---|---|
| Tóth Levente | (e-mail eltávolítva) | **Ügynökréteg és háttérrendszer:** karmester (orchestrator), közös LLM-réteg (OmniRoute / Claude / mock), böngészőügynök (Profession.hu, karrieroldalak), FastAPI-szerver és élő eseményfolyam, teljesítmény és hibatűrés (újrapróbálás, beragadt szolgáltató kezelése). |
| Tolnai-Tóth Zétény | (e-mail eltávolítva) | **Tartalomügynökök és minőség:** író, tényellenőr (modell + kódszintű őr), HR-kritikus és a szintenkénti szempontrendszer, promptok finomítása, kiértékelés (a kitalált állítások kiszűrése, pontszámok körönként), tesztek. |
| Vass Gergő Dániel | (e-mail eltávolítva) | **Termék, felület és adatok:** projektkoncepció és összefoglaló, webes felület (élő ügynökkövetés, pontszámgörbe, letöltés), önéletrajz-beolvasás (PDF, Word → Markdown), demóadatok (önéletrajzok, hirdetések, értesítő e-mailek), Gmail-MCP-s értesítőforrás, demó-forgatókönyv és bemutató. |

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
- Hirdetések felderítése értesítő e-mailekből és nyilvános találati oldalakról, gyors előszűrés az önéletrajz alapján.
- Önéletrajz beolvasása PDF-ből (kéthasábosból is), Wordből és Markdownból.
- Illesztési tábla bizonyítékkal és konkrét javaslatokkal.
- Igazított önéletrajz és motivációs levél magyarul vagy angolul, a hirdetés nyelvén.
- Tényellenőrzés és toborzói visszajelzés körönként, élőben követhető felületen.

### Data Inventory (adatleltár)

| Adat | Forrás | Mire használjuk | Tárolás |
|---|---|---|---|
| Önéletrajz | a felhasználó tölti fel | illesztés, írás, tényellenőrzés | csak a futás idejére, a memóriában |
| Saját projektlista (opcionális) | a felhasználó adja meg | további bizonyíték | csak a futás idejére |
| Álláshirdetés szövege | bemásolva, vagy nyilvános oldalról letöltve | elemzés, írás | csak a futás idejére |
| LinkedIn-állásértesítők | a felhasználó saját postafiókja (MCP), demóban helyi `.eml` fájlok | hirdetések felderítése | nem tároljuk |
| Nyilvános találati oldalak | pl. Profession.hu, cégek karrieroldalai | hirdetések felderítése | nem tároljuk |
| Demóadatok | kitalált önéletrajzok és hirdetések (`data/demo`) | fejlesztés, tesztek, bemutató | a repóban |

Valódi személyes adat nem kerül a repóba. Az API-kulcsok a `.env` fájlban vannak, ami nincs verziókezelve.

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
| Modellhívás | Anthropic SDK (Claude, strukturált kimenet) vagy OmniRoute AI-gateway (OpenAI-kompatibilis, több szolgáltató, tartalékmodell); mock mód API-kulcs nélkül |
| Adatszerkezetek | Pydantic-sémák: ezek az ügynökök kimeneti sémái is |
| Böngészés | httpx, opcionálisan Playwright (Chromium / Edge / Chrome) a JavaScripttel renderelt oldalakhoz |
| Dokumentumok | pypdf (PDF), saját Word-beolvasó (.docx) |
| E-mail | Gmail MCP (tervezett), demóban helyi `.eml` postafiók |
| Felület | HTML, CSS, JavaScript (keretrendszer nélkül) |
| Tesztelés | pytest (jelenleg 92 teszt, hálózat és API-kulcs nélkül is futnak) |

### Adatok

Kitalált demó-önéletrajzok több szakmából és szintről (pályakezdő, senior, építész, ápoló, könyvelő stb.), demóhirdetések és demó-értesítő e-mailek. Éles használatban a felhasználó saját anyaga és nyilvános hirdetések.

### Főbb kockázatok és kezelésük

| Kockázat | Hatás | Kezelés |
|---|---|---|
| A modell kitalál tapasztalatot | hamis önéletrajz, a felhasználó lebukik az interjún | külön tényellenőr ügynök + kódszintű őr a hiányzó követelményekre + szó szerinti visszakeresés az eredetiben |
| A modell kihagy valódi, releváns tapasztalatot | gyengébb anyag | a tényellenőr a kimaradt elemeket is jelzi, az író visszateszi őket |
| Prompt injection a hirdetésekben, weboldalakon | az ügynök idegen utasítást követ | a bemenetek adatként, címkézett blokkokban érkeznek; a böngészőügynök csak az oldalon ténylegesen szereplő linkre hivatkozhat sorszámmal |
| Szolgáltatói hiba, lassú vagy beragadt modell | elakad a futás | streamelés, beragadás-figyelés, újrapróbálás, tartalékmodell (OmniRoute), mock mód tartaléknak |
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
| M4 – Valós adatforrások | 2. hét közepe (nov. 26–28.) | Gmail-MCP-s értesítőforrás, böngészőügynök több oldalon, teljesítmény | Tóth Levente, Vass Gergő Dániel |
| M5 – Végleges beadás és demó | 2. hét vége (nov. 29–30.) | dokumentáció, demó-forgatókönyv (kb. 4 perc), bemutató | mindenki |

A projekt két hétre oszlik el (2026. november 16–30.), a végleges beadás november 30. Az M3 minőségi része és az M4 párhuzamosan is futhat, mert más-más csapattag felel értük.

---

## 6. Pull request (PTE0.4)

A csapat pull requestje a project-noemi/agents repóban: **[PR-hivatkozás – még nincs elkészítve]**
