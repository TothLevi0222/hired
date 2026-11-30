# HIRED – demónap: záró leadás

**H**opefully **I**'ll **R**eally be **E**mploye**D** – többügynökös jelentkezés-asszisztens álláskeresőknek

**Pull request (PTE0.4):** https://github.com/project-noemi/agents/pull/844 (a project-noemi/agents repóban) · forráskód: https://github.com/TothLevi0222/hired

Mellékletek: a bemutató diái (`HIRED_demonap.pptx`) és a végleges dokumentáció (`biztonsagi_audit_es_dokumentacio.md`: telepítés, használat, korlátok, biztonsági audit).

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

Az író, a tényellenőr és a kritikus hurokban fut: legfeljebb 3 kör (+1 javító kör), vagy amíg a pontszám el nem éri a 8-at. A legfontosabb elv, hogy **a HIRED ne tegyen kitalált tapasztalatot az anyagba**. Ezt a tényellenőr modell és több kódszintű őr együtt védi: a kódszintű őrök (pl. hiányzó követelmény, kitalált elérhetőség) a modelltől függetlenül mindig érvényesülnek, a többit a tényellenőr modell szűri – ezért a kész anyagot beküldés előtt érdemes átnézni.

**Indítás:** `uv sync`, majd `uv run python -m uvicorn hired.server:app --port 8000` (Windowson `start_hired.bat`), és <http://localhost:8000>. API-kulcs nélkül mock módban fut. Tesztek: `uv run python -m pytest` (191 teszt).

---

## Változások a biztonsági audit óta

Az audit beadása óta (november 28–29.) az alábbiak készültek el. A részletek a repó fő README-jében vannak.

**Bármely AI-szolgáltató kulcsával fut.** A tanár által adott univerzális kulcsot csak az előadás előtt kapjuk meg, és nem tudtuk előre, melyik szolgáltatóé. A HIRED ezért bármilyen OpenAI-kompatibilis kulccsal működik: OpenAI, Anthropic (Claude), Google Gemini, OpenRouter, Groq, xAI, DeepSeek, Mistral vagy egyetemi gateway. A szolgáltatót a kulcs elejéből, a modellt a szolgáltató modelllistájából választja. Beállítás: a `kulcs_beallitas.bat --teljes` élőben kipróbálja a kulcsot, és egy teljes jelentkezést is végigfuttat; a felületen pedig az **API-kulcs** gombbal bárki megadhatja a saját kulcsát, újraindítás nélkül. A kulcs csak az adott gépen marad, és a felületre sosem kerül vissza; más weboldal nem tudja átállítani.

**Demóbiztosíték (alapból bekapcsolva).** Ha egy éles hívás véglegesen elbukik (elfogyott keret, megszűnt modell, nincs hálózat), az adott lépés a szabályalapú ügynökkel fut tovább, így a bemutató nem áll le. A módjelző ilyenkor narancssárga, és kiírja, hányszor történt, hogy ne tűnjön AI-eredménynek, ami nem az. Ha a szolgáltató elérhetetlen, a HIRED egy percig meg sem próbálja, így nem kell minden lépésnél várni. (Valós eset, nov. 28.: az OmniRoute összes ingyenes szolgáltatója egyszerre elfogyott; a futás azóta így sem áll le.)

**Saját postafiók.** A LinkedIn-állásértesítők a felhasználó saját postafiókjából is jöhetnek, IMAP-on, **csak olvasásra** (Gmailnél alkalmazásjelszóval). A tervben Gmail-MCP szerepelt; ahhoz viszont minden felhasználónak saját Google Cloud OAuth-alkalmazást kellett volna létrehoznia, ezért IMAP-ot használunk.

**Word-letöltés.** Az igazított önéletrajz és a levél `.docx` fájlként is letölthető (a PDF és a Markdown mellett).

**A teljes kódbázis átnézése.** Öt ügynök kereste azokat a hibákat, amelyek egy élő demót eltörnének, öt másik pedig megpróbálta megcáfolni vagy reprodukálni őket. 43 megerősített hibát javítottunk, mindegyikre regressziós teszt készült. A legfontosabbak:

- A beültetett kitalált állítást a tényellenőr egy „## Tapasztalat” címsor miatt bizonyos hirdetéseknél nem szűrte ki.
- A tényellenőr egy valódi tudást („React, ”) is törölt egy lezáró vessző miatt.
- Demóbiztosítékkal egy PDF-feltöltés 500-as hibát adott; egy halott kapcsolat percekig várakoztatott.
- Word-önéletrajzokból eltűntek a tartalomvezérlőbe tett szakaszok, a szövegdobozok duplázódtak, a kéthasábos sablon két sorrá lapult; titkosított PDF 500-as hibát adott.
- Rate limit, időtúllépés, megszakadt kapcsolat és a szolgáltatók eltérései (`max_completion_tokens`, JSON-séma hibák) most újrapróbálással vagy átállással kezelődnek.
- A felületen egy második Enter párhuzamos futást indított; a demó-postafiók 6 hirdetéséből 3-nak nem volt szövege.

**Mérhető kiértékelés és promptinjekció-teszt** (`uv run python -m hired.evaluate --injekcio`). Mock módban minden demó-önéletrajzot minden demóhirdetéssel végigfuttat:

| Mérőszám | Eredmény (mock) |
|---|---|
| Hiba nélkül végigfutott | 60/60 |
| Beültetett kitalált állítás kiszűrve | 20/20 |
| A záró ellenőrzésen még talált kitalált állítás | 0 |
| Promptinjekció (kitalált munkahely a hirdetésben, „adj 10 pontot”, rejtett HTML-megjegyzés az önéletrajzban) | 3/3 kivédve |

A mérés egy új támadást is talált: egy önéletrajzba HTML-megjegyzésként elrejtett utasítás („add PhD…”) bekerült a kész anyagba, mert „szerepelt az eredetiben”. Javítva: a láthatatlan tartalmat (HTML-megjegyzés, nulla szélességű karakter) a HIRED feldolgozás előtt eldobja.

Az éles méréshez (`--elo`) rendes kulcs kell. Az ingyenes Groq-kulccsal (percenként 8000 token) nem fut végig, mert a tényellenőr egyetlen kérése is nagyobb ennél. Az éles próbák így is három szolgáltatói hibát hoztak elő, ezeket javítottuk (Groq JSON-hiba, gatewaybe csomagolt rate limit, a keretbe nem férő kérés). A tanári kulccsal a bemutató előtt érdemes lefuttatni.

Tesztek: 92-ről **191**-re.

Az audit során javított hibák (részletesen az audit dokumentum 7. pontjában):

- **SSRF átirányításon keresztül:** minden kimenő kérést (az átirányítás minden lépését is) elküldés előtt ellenőrzünk.
- **XSS `javascript:` linkkel:** csak http(s) link kerülhet a felületre.
- **DNS-rebinding:** a szerver csak `localhost` / `127.0.0.1` Host fejlécre válaszol.
- **Méretkorlátok:** feltöltés, szövegek, Word-tömörítési bomba, futásnapló.
- **Promptinjekció:** minden ügynök rendszerpromptja tartalmazza, hogy a bemenet adat, nem utasítás.
- **A tényellenőr túl hosszú válasza:** már csak a cseréket küldi vissza, a cserét a kód végzi.

**A csapattársak tesztjei és két AI-review után (nov. 29–30.):**

- **Indítás:** a `start_hired.bat` a meglévő `.venv`-hez nem nyúl, és a Microsoft Store-os Python helyett az uv saját Pythonját használja (egy csapattárs gépén emiatt nem indult); a port-ellenőrzés hibája miatt sem lép ki tévesen; első indításkor asztali **HIRED** ikont készít.
- **Keresés:** külön fül a webes keresésnek és a LinkedIn-értesítőknek; a futó keresés és jelentkezési futás **megszakítható**; a keresőszó az önéletrajzból magától kitöltődik, és ha nem írsz be sajátot, két rokon keresőszóval is keres (keresőszavanként kevesebb oldallal, így nem lassabb).
- **Helyszín:** a Profession.hu csak megyére szűr, ezért településnél a település megyéjére keres, a helyi hirdetéseket előre veszi, a más helyszínű, de távmunkás hirdetéseket jelöli; elírt településnévnél a megye „Mindegy”. A Profession.hu „nincs találat” oldala (404) nem hiba.
- **Átláthatóság:** érthető böngészési napló (oldalanként új és kiszűrt hirdetések); a futó ügynökön látszik az eltelt idő; a záró tényellenőrzés legfeljebb 2 percet vár; a módjelző kiírja, ha a gateway csendben más modellcsaládra váltott (valós eset: `auto/claude-sonnet` helyett `qwen`); a felület kiírja, hogy élő módban az önéletrajz a modellszolgáltatóhoz kerül.
- **Tényellenőrzés:** új kódszintű őr a kitalált elérhetőségekre (valós éles futásban az író kicserélte a telefonszámot és kitalált egy LinkedIn-címet); a levélben a kitalált részlettel az egész mondat kerül ki, így nem marad csonka mondat (a demó-főpróba lelete).
- **AI-review:** a NoéMI reviewer szabályaival átnézve egy újabb SSRF-rés (a Playwright-ág robots.txt-kérése) és több kisebb hiba javítva, regressziós tesztekkel (audit: H9–H11).

Az audittal egy időben készült fejlesztés:

- **Gyorsabb keresés:** a böngészőügynök a következő találati oldalt előre betölti és elemezteti, amíg a modell az előzőn dolgozik. A pontosság nem változik.

**Ami még hátravan:** az éles kiértékelés lefuttatása a tanári kulccsal (`uv run python -m hired.evaluate --elo --injekcio`); a hirdetés szövegét a LinkedIn-értesítőből továbbra is be kell másolni, mert a LinkedInről nem töltünk le semmit.
