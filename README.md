# HIRED

**H**opefully **I**'ll **R**eally be **E**mploye**D** – többügynökös jelentkezés-asszisztens álláskeresőknek.

Ha még nincs önéletrajzod, az **„Önéletrajz készítése beszélgetéssel”** gombbal a HIRED témánként kikérdez (név, elérhetőség, cél, tanulmányok, tapasztalat, projektek, készségek, nyelvek), a részletekre is rákérdez (feladatok, eszközök, eredmény, időszak), és a válaszaidból élő előnézettel önéletrajzot állít össze; a haladást „x/9 téma” mutatja. Megfogalmazni szabad, új adatot hozzáadni nem: a modell az önéletrajzot tételenként adja meg, mindegyiknél jelölve, melyik válaszodból származik, a kód pedig mezőnként ellenőrzi. Csak a hibás mező vagy tagmondat esik ki, és a chat rá is kérdez („Kivettem, hogy …”). Amit elmondtál, nem veszhet el: ha a modell kihagyja, a saját szavaid kerülnek be. A formát (sorrend, dátum, nyelvvizsga-szint, telefonszám) a kód adja. Ha ékezet nélkül válaszolsz, a HIRED ékezetesíti a választ (csak az ékezet és a kis-nagybetű változhat, az elérhetőség és a számok nem). Ha egy cégnél vagy iskolánál korábban más évszámot mondtál, visszakérdez, és addig nem írja át az önéletrajzot. A bot válasza gépelés közben jelenik meg (API-kulcsos és OmniRoute-os módban). A „nincs több” csak az adott kérdést hagyja ki; lezárás előtt a HIRED felsorolja a hiányzó témákat, és megerősítést kér. AI-módban az első kérdés előtt adatkezelési tájékoztatót kapsz, és az e-mail-címed, a telefonszámod és a linkjeid helyőrzővel mennek a modellhez. A beszélgetés a böngésződben megmarad (a szerver nem tárolja), és az „Adataim törlése” gombbal törölhető. A kész önéletrajzot jóvá kell hagynod, mielőtt a HIRED használná, vagy letölthetnéd. A PDF-, Word- és Markdown-feltöltés ugyanúgy megmarad.

Bemásolod az álláshirdetést és az önéletrajzodat, és kapsz egy hirdetéshez igazított önéletrajzot, egy motivációs levelet, egy hiánylistát és körönkénti toborzói pontszámot. A részletes terv: [HIRED – projektösszefoglaló.pdf](HIRED%20–%20projektösszefoglaló.pdf).

## Gyors indítás

Kell hozzá [uv](https://docs.astral.sh/uv/) (és Python 3.11+).

```bash
uv sync
```

```bash
uv run python -m uvicorn hired.server:app --reload
```

Utána: <http://localhost:8000> (vagy <http://hired.localhost:8000> – a Chrome és az Edge ezt is a saját gépre irányítja)

A böngészőügynökhöz (JavaScripttel renderelt karrieroldalak) opcionálisan Playwright:

```bash
uv sync --extra browser
```

Ha nincs telepítve, a böngészőügynök sima HTTP-vel tölti le az oldalakat – a Profession.hu így is működik. Playwrighttal a gépen lévő Edge-et vagy Chrome-ot is tudja használni, külön Chromium-letöltés nélkül.

Tesztek:

```bash
uv run python -m pytest
```

## Indítás egy új gépen (GitHubról letöltve)

A `.env` fájl (benne a kulcsokkal) **nem kerül fel a GitHubra**, ezért egy friss letöltés kulcs nélkül, **mock módban** indul: minden működik, csak szabályalapú ügynökökkel. Éles (AI) módhoz mindenkinek saját beállítás kell:

1. **Alap:** [uv](https://docs.astral.sh/uv/) és Python 3.11+ (Windowson ajánlott a python.org-ról telepített, aláírt Python, mert az uv saját Pythonját az intelligens alkalmazásvezérlés letilthatja; ha nincs telepített Python, vagy csak a Microsoft Store-os van, a `start_hired.bat` az uv sajátját tölti le; egy már meglévő `.venv`-hez nem nyúl). Utána `uv sync`.
2. **Éles mód – a két lehetőség közül egy:**
   - **OmniRoute (ingyenes szolgáltatókkal is működik):** `npm install -g omniroute`, majd `omniroute serve`, a megnyíló felületen (<http://localhost:20128>) a szolgáltatók bekötése és egy API-kulcs létrehozása. A `.env`-be (minta: `.env.example`): `OMNIROUTE_BASE_URL=http://localhost:20128/v1`, `OMNIROUTE_API_KEY=…`, `OMNIROUTE_MODEL=auto/claude-sonnet`.
   - **Közvetlenül Claude:** `ANTHROPIC_API_KEY=…` a `.env`-be – ehhez nem kell OmniRoute.
3. **Indítás Windowson:** `start_hired.bat`. Az első indításkor magától létrehoz egy **HIRED** ikont az asztalon (a HIRED saját ikonjával), utána onnan is indítható. Ha az ikon hiányzik vagy elavult, az `asztali_ikon.bat` újra elkészíti. Az indító:
   - ha a `.env` az OmniRoute-ot használja és az nem fut, elindítja egy külön „OmniRoute” ablakban, és megvárja (ha nincs telepítve, ezt kiírja, és elmondja, mi a teendő);
   - elindítja a HIRED-et, és a felületet címsor nélküli, külön alkalmazásablakban nyitja meg (Edge vagy Chrome `--app` módja, `open_hired.ps1`; ha egyik sincs, a sima böngészőben); a HIRED induláskor „bemelegíti” az OmniRoute-ot, mert annak az indulás utáni első kérése kb. egy percig beragad.

Mindkét ablakot (HIRED és OmniRoute) hagyd nyitva, amíg használod.

## Üzemmódok

| Mód | Mikor fut | Mire jó |
|---|---|---|
| **mock** | ha nincs API-kulcs (ez az alapértelmezés) | Szabályalapú, **nem AI** ügynökök: kulcsszó-egyeztetés és sablonok. A kritikus pontszáma itt a tervezet mérhető jellemzőiből számolt érték (kulcsszavak aránya és helye, számszerű adatok, a levél személyre szabottsága stb.), tehát anyagonként más, de mechanikus mérés, nem toborzói ítélet. A karmester és a felület fejlesztéséhez, tesztekhez, és tartaléknak, ha a demón nincs hálózat. |
| **api** | ha van `HIRED_API_KEY` (pl. a tanártól kapott univerzális kulcs) | Bármely OpenAI-kompatibilis szolgáltató vagy gateway (OpenAI, Anthropic, Gemini, OpenRouter, Groq, xAI, DeepSeek, Mistral, egyetemi LiteLLM…). A cím a kulcs elejéből, a modell a szolgáltató listájából jön, ha nincs megadva. Beállítás és kipróbálás: lásd lent. |
| **omniroute** | ha meg van adva az `OMNIROUTE_BASE_URL` | Valódi modellhívások az [OmniRoute](https://github.com/diegosouzapw/OmniRoute) AI-gatewayen keresztül (OpenAI-kompatibilis `/chat/completions`). A gateway választja ki a szolgáltatót, és vált tartalékmodellre. A kimenetet a HIRED a Pydantic-sémával ellenőrzi, hibánál egyszer visszaküldi javításra. |
| **claude** | ha van `ANTHROPIC_API_KEY` | Valódi modellhívások közvetlenül az Anthropic SDK-val, strukturált (Pydantic-sémás) kimenettel. |

Az éles módhoz másold le a `.env.example` fájlt `.env` néven, és írd bele a kulcsot. A `.env` nincs verziókezelve – **kulcsot soha ne commitoljatok**.

> Az éles (claude) mód kódja megvan, de API-kulcs hiányában még **nem volt kipróbálva** – az első éles futásnál számítsatok prompt- és sémafinomításra.

## Saját vagy tanári API-kulcs

**A legegyszerűbb, bárkinek:** a felület fejlécében az **API-kulcs** gomb. Ide bárki bemásolhatja a saját kulcsát (OpenAI, Anthropic, Gemini, OpenRouter, Groq, xAI, DeepSeek, Mistral vagy egy egyetemi gateway kulcsát). A HIRED kipróbálja, és újraindítás nélkül átvált rá. A „Megjegyzés ezen a gépen” bejelölésével a következő indításkor is ez marad (a `.env`-be kerül). A kulcs csak az adott gépen marad, és a felületre sosem kerül vissza. Ugyanitt a **Mock mód** gombbal kulcs nélkül is folytatható a bemutató.

### Parancssorból (a tanári kulcshoz ajánlott, mert teljes próbafutást is végez)

A kulcsot csak az előadás előtt kapjuk meg, és nem tudjuk előre, melyik szolgáltatóé. Ezért **egy lépésben** be lehet állítani és ki lehet próbálni:

```powershell
.\kulcs_beallitas.bat --teljes
```

1. Bekéri a kulcsot. Gépelés közben nem látszik, a képernyőn később is csak az eleje és a vége jelenik meg, így kivetítőn is biztonságos.
2. A kulcs elejéből kitalálja a szolgáltatót: `sk-ant-` → Anthropic, `AIza` → Gemini, `sk-or-` → OpenRouter, `gsk_` → Groq, `xai-` → xAI, `sk-…` → OpenAI (ha ott nem jó, a DeepSeeket, a Mistralt és az OpenRoutert is megpróbálja).
3. Lekéri a modelllistát, kiválasztja a legalkalmasabb chatmodellt, küld egy apró kérést, majd egy sémás (JSON) kérést, pont úgy, ahogy az ügynökök.
4. `--teljes` esetén végigfuttat egy teljes jelentkezést a demó-önéletrajzzal (néhány perc), és ügynökönként kiírja az időket.
5. Ha működik, beírja a `.env`-be (`HIRED_LLM=api`, `HIRED_API_KEY`, `HIRED_API_BASE_URL`, `HIRED_API_MODEL`). A régi `.env` megmarad `.env.bak` néven. Utána: `start_hired.bat`.

Gyorsítás: a `HIRED_API_MODEL_FAST` (a `.env`-ben, kézzel) egy gyors, olcsó modellt ad a mellékes lépésekre (hirdetéselemzés, gyorspontozás, nyelvi ellenőrzés, böngészés, formázás). Az író, az illesztő, a tényellenőr és a kritikus marad a `HIRED_API_MODEL`-en. Példa xAI-kulcsnál: `HIRED_API_MODEL=grok-4`, `HIRED_API_MODEL_FAST=grok-4-fast-non-reasoning` (a pontos neveket a szolgáltató modelllistája adja). Claude-módban (`ANTHROPIC_API_KEY`) ugyanezt a `HIRED_MODEL_FAST` teszi (pl. `HIRED_MODEL_FAST=claude-haiku-5-5`, a többi ügynök marad a `HIRED_MODEL`-en). Üresen egyik sem változtat semmin; ha a megadott modell nem létezik, a hibaüzenet megnevezi, melyik változót kell javítani.

Ha a tanár címet (base URL) vagy modellnevet is ad: `kulcs_beallitas.bat --cim https://…/v1 --modell …`. Ha a kulcsot egyik szolgáltató sem fogadja el, a program kiírja, és a HIRED az eddigi beállítással (vagy mock módban) indul.

A kliens magától kezeli a szolgáltatók ismert eltéréseit: `max_completion_tokens` (újabb OpenAI-modellek), kisebb kimeneti korlát, levágott válasz (újrapróbálás nagyobb korláttal), JSON-séma nélküli modellek, streamelés helyett egyben érkező válasz, és a rate limit. Ez utóbbi közös kulcsnál valószínű, mert az egész csoport ugyanazt a keretet használja.

**Demóbiztosíték (alapból bekapcsolva, `HIRED_FALLBACK=off` kapcsolja ki):** egy véglegesen sikertelen éles hívás helyett az adott ügynök a mockkal fut tovább, így a bemutató nem áll le. A felület módjelzője ilyenkor narancssárga lesz, és kiírja, hányszor kellett a tartalékhoz nyúlni. Így a bemutatón nem tűnik AI-eredménynek az, ami nem az.

## Saját postafiók (valódi LinkedIn-értesítők)

A **LinkedIn-értesítők (e-mail)** fülön a demó-postafiók mellett választható a **saját postafiók** is. A **Postafiók beállítása…** gombbal megadható egy e-mail-cím és egy **alkalmazásjelszó** (Gmailnél: Google-fiók → Biztonság → Kétlépcsős azonosítás → Alkalmazásjelszavak; a fiók saját jelszava nem jó). A HIRED IMAP-on, **csak olvasásra** keresi meg az utolsó két hét LinkedIn-állásértesítőit: semmit nem jelöl olvasottnak, nem töröl és nem küld. Gmail, Outlook, Freemail és a legtöbb szolgáltató működik vele; egyéb esetben az IMAP-szerver is megadható. A „Megjegyzés ezen a gépen” bejelölésével a `.env`-be kerül (`HIRED_MAIL_ADDRESS`, `HIRED_MAIL_PASSWORD`).

A terv eredetileg Gmail-MCP-t írt. Ahhoz viszont minden felhasználónak saját Google Cloud OAuth-alkalmazást kellene létrehoznia, ezért IMAP-ot használunk: ez bárkinél működik egy alkalmazásjelszóval. A valódi értesítő csak címet, céget és linket tartalmaz: a kiválasztott hirdetés szövegét a LinkedInről kell bemásolni (a kártyán a „megnyitás ↗” link oda visz).

## Letöltés

Az igazított önéletrajz és a levél letölthető **Word (.docx)** fájlként (szerkeszthető, címsorokkal és felsorolással), PDF-ként (a böngésző nyomtatási nézetéből) és Markdownként.

## Mérhető kiértékelés és promptinjekció-teszt

```powershell
uv run python -m hired.evaluate --injekcio
```

Mock módban minden demó-önéletrajzot minden demóhirdetéssel végigfuttat (60 futás). Az `--elo` kapcsolóval a `.env`-ben beállított éles modellel fut, 3 jellemző párral (`--parok 6`: többel), és a demóbiztosíték ilyenkor ki van kapcsolva, hogy a mérés tiszta legyen. Mérőszámok: hiba nélküli futások, a beültetett kitalált állítás kiszűrése, végső pontszám és javulás, körszám, a kulcsszavak lefedése, a kimenet nyelve, futásidő. Az `--injekcio` három támadást is lefuttat: utasítás a hirdetésben (kitalált munkahely beírása, 10 pont kérése) és rejtett HTML-megjegyzés az önéletrajzban (doktori fokozat). Az eredmény: `data/eval/kiertekeles_mock.md`, illetve `kiertekeles_elo.md`.

A láthatatlan tartalmat (HTML-megjegyzés, nulla szélességű karakterek) a HIRED a feldolgozás előtt eldobja: a felhasználó nem látja, a modell viszont igen, ezért tipikus rejtett promptinjekció.

## Interjúfigyelő: állásinterjúk a naptárba

Ha be van állítva a saját postafiók, a HIRED – amíg fut – **15 percenként** átnézi az utolsó két hét leveleit (bármelyik feladótól, **csak olvasásra**), és a felismert állásinterjúkat naptárba teszi. A fejléc **Interjúk** gombja mutatja a listát; az **Átnézés most** gomb kézzel is elindítja, a demó-postafiókon (`data/demo/interview_inbox/`) kulcs nélkül is kipróbálható.

- **Első lépés: az adatkezelés megerősítése.** A saját postafiókot az interjúfigyelő csak akkor olvassa (se a háttérben, se gombnyomásra), ha az Interjúk ablakban elolvastad és megerősítetted a tájékoztatót: mit olvas, mi marad a gépen, mi kerül ki és kihez (a beállított modellszolgáltató neve és címe; mock módban semmi), mit tárol és hol. A hozzájárulás egy postafiókra és egy modellszolgáltatóra szól (`data/local/interjufigyelo_hozzajarulas.json`): ha bármelyik változik, újra meg kell erősíteni. Bármikor visszavonható; a figyelés azonnal leáll, és kérésre minden tárolt interjúadat törlődik. A kitalált levelekből álló demó-postafiókhoz nem kell.
- **Előszűrés helyben:** a modell csak azokat a leveleket látja, amelyekben interjúról lehet szó (interjú, interview, elbeszélgetés…); az állásértesítők és a postafiók többi levele nem jut el hozzá. Egy levelet csak egyszer néz meg.
- **Tényvédelem:** ha a levélhez naptármeghívó (.ics) tartozik, abból jön az időpont. Különben a modellnek szó szerint idéznie kell a mondatot, amelyben az időpont áll, és a kód ellenőrzi, hogy az idézet a levélben van, és a dátum (a „jövő kedden” típusú napneveket is beleértve) meg az óra abból jön. Ha nem, az interjú **ellenőrizendő** marad, és csak jóváhagyás után kerül a naptárba.
- **Átütemezés, lemondás, időpontválasztás:** az új időpont a régi esemény helyére kerül, a lemondott interjú „LEMONDVA” lesz, ha pedig időpontot kell választani, az a listában jelenik meg, a naptárban nem.
- **Naptár:** a `/api/interviews.ics` feedre az Apple Naptár, a klasszikus asztali Outlook és a Thunderbird fel tud iratkozni, és magától frissül (emlékeztető egy nappal és egy órával előtte). A Google Naptár és a webes Outlook nem éri el a gépen futó HIRED-et: oda interjúnként a **Google Naptár** gombbal vagy az .ics-fájllal kerül be. Közvetlen Google-naptárírás azért nincs, mert az – a Gmail-MCP-hez hasonlóan – felhasználónként saját OAuth-alkalmazást kívánna.
- A felismert interjúk csak ezen a gépen vannak (`data/local/interjuk.json`, nincs verziókezelve). Beállítás: `HIRED_INTERVIEW_POLL_MINUTES` (0 = csak gombnyomásra), `HIRED_INTERVIEW_DAYS`.

## Felépítés

```
hired/
  orchestrator.py    karmester: sorrend, körök, pontszám, események
  agents/            az ügynökök (rendszerprompt + függvény)
    scout.py           állásfelderítő – hirdetések az értesítő e-mailekből
    browser_scout.py   böngészőügynök – hirdetések weboldalakról, a kiválasztott hirdetés szövege
    analyzer.py        hirdetéselemző – követelmények, kulcsszavak, szint
    matcher.py         illesztő – gyors pontozás + illesztési tábla
    writer.py          író – igazított önéletrajz és levél
    fact_checker.py    tényellenőr – kitalált állítások kiszűrése (modell + kódszintű őr a hiányzó követelményekre)
    critic.py          HR-kritikus – szempontonkénti 1–10 pont
    proofreader.py     nyelvi ellenőr – helyesírás, nyelvtan, központozás, fordítás minden végleges anyagon; üres címek ki
    cv_interviewer.py  önéletrajz-interjú – chatbot azoknak, akiknek még nincs önéletrajzuk
    cv_data.py         az interjú önéletrajzának adatmodellje: megjelenítés, visszaolvasás, mezőnkénti tényvédelem forrással
    interview_finder.py interjúfigyelő – interjúmeghívó felismerése, időpont kiolvasása és kódszintű ellenőrzése
  rubrics.py         a kritikus szempontrendszere szintenként
  models.py          az ügynökök közti adatszerkezetek (= a modell kimeneti sémái)
  llm.py             közös LLM-réteg (univerzális OpenAI-kompatibilis / OmniRoute / Claude, mock tartalék), promptinjekció elleni szabály minden ügynöknél
  providers.py       univerzális kulcs: szolgáltató felismerése a kulcsból, modellválasztás
  keycheck.py        a kulcs beállítása és élő kipróbálása (kulcs_beallitas.bat)
  mock_llm.py        szabályalapú helyettesítő ügynökök
  sources.py         honnan jönnek az értesítő e-mailek (demó-postafiók / saját postafiók IMAP-on, csak olvasás)
  interviews.py      interjúfigyelő: háttérfigyelés, átütemezés/lemondás, naptárfeed (.ics), Google Naptár-link
  docx_export.py     Word-letöltés (Markdown → .docx)
  evaluate.py        mérhető kiértékelés és promptinjekció-teszt (mock vagy éles)
  cv_eval.py         az önéletrajz-interjú mérőkészlete: szkriptelt felhasználók a valódi végponton (mock vagy éles)
  browser.py         oldal megnyitása (Playwright vagy HTTP), pillanatkép; SSRF-védelem (minden kérés és átirányítás ellenőrzése), robots.txt
  cv_parser.py       önéletrajz beolvasása adatvesztés nélkül; PDF (kéthasábos is) és Word (.docx) → Markdown
  server.py          FastAPI: REST + élő eseményfolyam (SSE), méretkorlátok, Host-ellenőrzés
web/                 a felület (sima HTML/CSS/JS, build nélkül)
data/demo/           tíz kitalált önéletrajz (informatika, egészségügy, mérnöki, szakmunka, kereskedelem, pénzügy, oktatás), demó-postafiók, demó interjú-postafiók, elmentett hirdetések
tests/               410 teszt: a teljes folyamat mock módban, a végpontok, a böngészőügynök, a tényellenőrzés és a biztonsági regressziós tesztek
beadas/              a kurzus leadandó anyagai, leadásonként egy mappában
docs/                VALTOZASNAPLO.md – mi változott és mikor, a legújabb felül; MUKODES_JEGYZET.md – mi működik most és hogyan; CHATBOT_TUDASA.md – mit tud az önéletrajz-chatbot, mérésekkel;
                     cv_eval/ – az önéletrajz-interjú mérőkészletének alapvonalai (mock és éles)
```

A folyamat: **állásfelderítő → hirdetéselemző → illesztő** egyszer fut, utána **író → tényellenőr + HR-kritikus** hurokban (a tényellenőr és a kritikus egyszerre fut; a kritikus a tényellenőrzés előtti tervezetet pontozza), legfeljebb 3 körig, vagy amíg az összpontszám el nem éri a 8-at. Az összpontszámot a kód számolja a szempontok átlagából, nem a modell.

A **végső pontszám a végleges anyagra szól:** a legvégén, a záró tényellenőrzés, a kódszintű visszaírás, a nyelvi ellenőr és az utána futó kódszintű őr után a kritikus még egyszer pontozza a kész önéletrajzot és levelet (+1 modellhívás, legfeljebb `HIRED_FINAL_CHECK_TIMEOUT` mp). A felület pontszámköre és a „Kész” sor ezt mutatja, a körök kártyái a körönkénti (tényellenőrzés előtti) pontszámmal maradnak. Ha a végső pontozás nem fér bele az időbe, vagy a modell hibázik, a legjobb kör pontszáma marad, és a felület ezt ki is írja.

A végén a **nyelvi ellenőr** minden futásnál átnézi a végleges önéletrajzot és levelet: helyesírás, nyelvtan, központozás és fordítás (más nyelvű szavak és sorok, tükörfordítás, rossz szakkifejezés). A modell javaslatait a kód csak akkor írja be, ha a hibás rész szó szerint megvan, és a javítás nem változtat számot, elérhetőséget, és nem hoz új tartalmat. A biztonságos javításokat (szóköz, írásjel, ismétlődő szó, a szakaszcímek és a „jelenleg/present” a dokumentum nyelvén) szabályok végzik, így mock módban is lefutnak. A kész önéletrajzban nem marad tartalom nélküli cím: ha egy szakasz minden sora kiesett (például a tényellenőr törölte), a címe is kimarad. Ez az interjúval készült önéletrajzra és a Word-letöltésre is igaz. Az interjúnál a nyelvi ellenőr csak elírást javíthat, mert ott minden szónak a felhasználótól kell származnia.

## Böngészőügynök: hirdetések weboldalakról

A „2 Álláshirdetés” panelen:

- **Keresés a Profession.hu-n:** beírsz egy keresőszót (pl. „junior python fejlesztő”), a böngészőügynök megnyitja a találati oldalt, és lapoz is, ha kell. Ha üresen hagyod a keresőszót, az ügynök az önéletrajzod alapján választ egyet (és kiírja, mit választott). A futó keresés a **Megszakítás** gombbal leállítható, pl. ha a szűrőkön módosítanál. Ha települést adsz meg, a HIRED a település megyéjére keres (a Profession.hu településre nem tud szűrni), akkor is, ha más megye volt kiválasztva, és a helyi hirdetéseket előre veszi, akkor is, ha kevesebb pontot kaptak. Ismeretlen vagy elírt településnél a megye „Mindegy”, és településre sem szűr; ha a modell nem érhető el, marad a kiválasztott megye. A szűrőknek nem megfelelő helyszínű hirdetéseket a kód is kiszűri; a más helyszínű, de távmunkában végezhető hirdetések bent maradnak, „távmunka / home office” jelöléssel és megjegyzéssel.
- **Szűrők a keresés előtt:** megye vagy Budapest, település, munkavégzés (bejárós / online / mindkettő) és heti óraszám (teljes 40 óra / részmunkaidő 20–30 óra). A megyét, a távmunkát/hibridet és a munkaidőt a Profession.hu maga szűri; a települést és a bejárós munkát a böngészőügynök a találati listán (a település egyezését kódszinten is ellenőrizzük). Karrieroldalaknál minden szűrőt az ügynök alkalmaz.
- **Oldal átnézése:** bármilyen találati oldal vagy egy cég karrieroldala (Greenhouse, Lever, Workable, saját oldal…) címe.

Úgy dolgozik, mint egy böngészőügynök: megnyitja az oldalt, a modell megkapja a pillanatképét (cím, látható szöveg, **számozott linkek**), és eldönti, melyik link hirdetés, illetve merre menjen tovább (következő oldal, „Nyitott pozíciók”). A modell csak létező link sorszámára hivatkozhat, így kitalált webcím nem kerülhet a listába. A lépések élőben látszanak a felületen. Utána az illesztő gyors pontozással kiválasztja a legjobb ötöt (a számuk a `HIRED_TOP_N` változóval állítható); az „Ezt választom” gombra az ügynök megnyitja a hirdetést, kiolvassa a tiszta szövegét, és onnan a megszokott folyamat jön: elemzés → illesztés → a feltöltött önéletrajz igazítása.

Korlátok, szándékosan:

- Csak nyilvános `http(s)` címet nyit meg (localhostot, belső hálózatot nem), és betartja az oldal `robots.txt`-jét.
- Nem jelentkezik be, nem tölt ki űrlapot, nem jelentkezik helyetted.
- **LinkedInt nem kezel:** a LinkedIn felhasználási feltételei tiltják az automatikus letöltést, és fióktiltással járhat.
- Mock módban a hirdetéslinkeket URL-minta alapján ismeri fel (`/allas/`, `/jobs/`, Greenhouse, Lever…) – a Profession.hu-n ez jól működik, egyedi karrieroldalakon az éles (OmniRoute / Claude) mód sokkal megbízhatóbb.

## Hamis információ elleni védelem és kihagyások

Két alapszabály: **a HIRED ne tegyen hamis vagy plusz információt az anyagba**, és **az eredetiből csak azt hagyja ki, aminek semmi köze a hirdetéshez**. Ezt több, egymásra épülő réteg védi. Fontos különbség: a **kódszintű kényszerek** (3. pont) garanciák, a modell döntésétől függetlenül mindig érvényesülnek; minden más (például egy túlzó, de szó szerint nem kitalált átfogalmazás) kiszűrése a **tényellenőr modelljén** múlik, ami tévedhet. Ezért a kész anyagot beküldés előtt mindig nézd át.

1. **Író:** tiltólistát kap a hiányzó követelményekről (pl. heti óraszám, anyanyelv, keretrendszer, „érdeklődés”), és minden kihagyott eredeti elemet indoklással fel kell sorolnia.
2. **Tényellenőr (modell):** soronként visszakeres minden állítást, a túlzó jelzőket kivágja, és jelzi, ha egy kapcsolódó eredeti elem kimaradt.
3. **Kódszintű kényszerek:**
   - a megjelölt állítás egyik dokumentumban sem maradhat benne (akkor sem, ha a modell rossz helyet jelölt meg);
   - **elérhetőség** (telefonszám „06…” vagy nemzetközi „+…” alakban, e-mail-cím, és link http(s)/www előtaggal vagy útvonallal, pl. `linkedin.com/in/…`; a mondat közbeni puszta domain, pl. „a profession.hu oldalán”, nem számít elérhetőségnek) csak akkor maradhat, ha az eredetiben (önéletrajz, projektek, saját levél, hirdetés) is szerepel – más írásmóddal is (`06 30…` = `+36 30…`); a kitaláltat a kód törli (valós eset: egy éles futásban az író kicserélte a telefonszámot, és kitalált egy LinkedIn-címet);
   - **szám** (legalább kétjegyű, pl. „40%”, „150 felhasználó”) csak akkor maradhat, ha az eredetiben (önéletrajz, projektek, saját levél, hirdetés) is szerepel, írásmódtól függetlenül (`1 500` = `1,500`); az ilyet a kód törli: az önéletrajzban a sort, a levélben csak a mondatot, hogy a bekezdés többi része megmaradjon. Az egyjegyű számot és az időtartamot („8 év”, „10+ years”) nem nézi, mert az író a dátumokból jogosan kiszámolhatja: ezt a tényellenőr modellje nézi;
   - ami szó szerint benne van az eredetiben, azt nem lehet „kitaláltnak” minősíteni és törölni;
   - a hiányzó követelmények jellegzetes kifejezései (technológianevek, rövidítések, szópárok) nem jelenhetnek meg;
   - a tanulmányok, nyelvek, projektek és készségek elemei mindig visszakerülnek, ha kimaradtak;
   - az eredeti önéletrajz **minden sorát** visszakeresi az igazított CV-ben: kell lennie egy olyan sornak, amely a tartalmas szavak (tőre vetítve) legalább 40%-át és minden nem-évszám számát hordozza – különben, ha az író kihagyásként sem jelezte, a sort visszaíratja. A tömörítés és az átfogalmazás így megengedett, a szó nélküli kihagyás és a megváltoztatott szám (pl. 400 → 4000) nem. A bemutatkozó bekezdést az író szabadon újraírhatja.
   - **fordításnál** (a hirdetés más nyelvű, mint az önéletrajz) a szavak nem vethetők össze, ezért ott a kód a nyelvfüggetlen elemeket keresi vissza: számok és évszámok (a hónap, nap írásmódja nem számít), e-mail-címek, telefonszámok, linkek és technológianevek. Ha egy eredeti sor ilyen eleme hiányzik az igazított CV-ből, és az író nem jelezte indoklással kihagyásként, a következő körben vissza kell tennie (lefordítva). A szöveges tartalom (pl. egy hobbi) fordításnál továbbra is a tényellenőr modelljén múlik.
   - ha a modell minden kérés ellenére sem teszi vissza a hiányzó sort, a végén **a kód írja vissza szó szerint**, az eredeti helyére (a saját munkahelye vagy szakasza alá). Mivel az eredetiből származik, nem lehet hamis. Fordításnál a kód nem ír vissza eredeti nyelvű sort: ott a hiány a felületen „még hiányzik”-ként látszik, és kézzel kell pótolni.
   - a végeredmény a **legjobb** kör változata, nem az utolsóé. Azonos nyelvnél (ahol a hiányzó sorokat a kód úgyis visszaírja) a sorrend: a levél teendőinek száma, a pontszám, végül a hiányzó sorok száma. Fordításnál (nincs visszaírás) elsősorban az, amelyikből a legkevesebb kapcsolódó elem hiányzik, másodsorban a legmagasabb pontszámú.
4. **Javító kör:** ha az utolsó körben is kimaradt valami kapcsolódó, jár még egy kör.
5. **Záró ellenőrzés:** a végleges anyagon még egy független tényellenőrzés fut (legfeljebb `HIRED_FINAL_CHECK_TIMEOUT` mp-ig; ha a modell addig nem válaszol, a kódszintű kényszerek akkor is lefutnak). A nyelvi ellenőr után a kódszintű kényszerek még egyszer lefutnak, és a végső pontszám már erre a végleges anyagra szól.

A felületen minden törlés, kihagyás és visszatétel indoklással látszik. Modellel dolgozó rendszernél 100%-os garancia nincs, ezért a változások kiemelése (eredeti ↔ igazított) arra szolgál, hogy beküldés előtt át tudd nézni.

## A demó-forgatókönyv a felületen

1. **Bemenet:** a demó-listából „Pályakezdő fejlesztő – Szabó Lili” → „Állások keresése az értesítőkből” → öt ajánlat → „Ezt választom”.
2. **Hiányelemzés:** „Jelentkezési anyag készítése” → megjelenik a követelménylista, majd az illesztési tábla (bizonyíték / részleges / hiányzik).
3. **Hurok:** minden kör külön kártyát kap, amin sorban megjelenik az író változtatása, a tényellenőr eredménye és a HR-kritikus pontszáma szempontonkénti indoklással.
4. **Tényellenőrzés:** pipáld be a „Demó: kitalált állítás beültetése” négyzetet. Ilyenkor a *karmester* tesz egy kitalált (pl. Kubernetes-) sort az író első tervezetébe, és a tényellenőrnek kell kidobnia. A felület kiírja, hogy az állítás beültetett – ezt a prezentáción is így érdemes mondani.
5. **Eredmény:** eredeti és igazított önéletrajz egymás mellett, a változások kiemelve; levél, hiánylista, letöltés Markdownban vagy PDF-ben (a PDF gomb a böngésző nyomtatási nézetét nyitja meg, ott „Mentés PDF-ként”). Utána ugyanez a „Senior backend fejlesztő – Bálint Nagy” önéletrajzzal és a Senior Platform Engineer hirdetéssel: más szint, más szempontok.
6. **Nem informatikai szakmák:** a demó-listában orvos, ápoló, gépészmérnök, építész, villanyszerelő, áruházi műszakvezető, könyvelő és tanár önéletrajza is van. A választás a keresőmezőbe beírja a szakmához illő Profession.hu-keresőszót, így szűrőkkel (pl. megye) azonnal élő hirdetéseket lehet keresni hozzá.

Futás közben a lap magától az éppen készülő részhez görget (az „Automatikus görgetés” kapcsolóval kikapcsolható), alul pedig egy állapotsáv mutatja, melyik ügynök dolgozik és hol tart a pontszám. Mock módban az ügynökök gyorsak, ezért a lap hamar továbbgörget – ha az illesztési táblánál időzni szeretnétek, kapcsoljátok ki a görgetést, vagy növeljétek a `HIRED_MOCK_DELAY` értékét.

## Biztonság

A rendszert biztonsági auditnak vetettük alá: 13 támadást próbáltunk ki (SSRF, XSS, DNS-rebinding, CSRF, tömörítési bomba, promptinjekció stb.), a javítás előtt sikeres 6-ot javítottuk, és mindegyikre regressziós teszt került a `tests/test_security.py`-ba. Röviden:

- a böngészőügynök csak nyilvános http(s) címet nyit meg, és minden kérést (az átirányítás minden lépését és a robots.txt lekérését is, mindkét böngészőnél) elküldés előtt ellenőriz; maradék kockázat a DNS-rebinding a cím ellenőrzése és a kapcsolat között (lásd az auditot);
- a felületre csak http(s) link kerülhet, a modell kimenetét a megjelenítő escape-eli;
- a szerver csak a 127.0.0.1-en figyel, és csak `localhost` / `hired.localhost` / `127.0.0.1` Host fejlécre válaszol (`HIRED_ALLOWED_HOSTS`);
- méretkorlátok a feltöltésre, a szövegekre és a Word-fájlok kicsomagolt méretére;
- minden ügynök rendszerpromptja kimondja, hogy a bemenet (hirdetés, weboldal, e-mail) adat, nem utasítás;
- kulcsok csak a `.env`-ben, ami nincs a repóban; a `.env`-be írt értékekből a sortörést kiszűrjük.

**Adatvédelem:** éles módban az önéletrajz, a projektlista, a saját levél és a hirdetés feldolgozásra a beállított modellszolgáltatóhoz kerül (az OmniRoute-on keresztül a mögötte lévő szolgáltatóhoz, vagy az API-kulcs szolgáltatójához). Ezt a felület is kiírja. Mock módban semmi nem hagyja el a gépet.

A részletek: [beadas/2_biztonsagi_audit_es_dokumentacio/biztonsagi_audit_es_dokumentacio.md](beadas/2_biztonsagi_audit_es_dokumentacio/biztonsagi_audit_es_dokumentacio.md).

## Nyitott kérdések

- **A hirdetés teljes szövege:** a LinkedIn-értesítő e-mail csak pozíciót, céget, helyszínt és linket tartalmaz, a hirdetés szövegét nem. Mivel a LinkedInről nem töltünk le semmit, a gyors pontozás csak a címből dolgozik, a kiválasztott hirdetés szövegét pedig a felhasználó másolja be (a demóban mind a hat hirdetéshez el van mentve: `data/demo/postings/`).
- **Modell és sebesség:** az alapértelmezett modell `claude-opus-5-5`. Egy futás modellhívásai: hirdetéselemzés és illesztés, körönként író, tényellenőr és HR-kritikus (az utóbbi kettő egyszerre fut), legfeljebb 3 kör és egy javító kör, a végén záró tényellenőrzés, nyelvi ellenőr és végső pontozás; érdemes kimérni, és ha lassú, a `HIRED_MODEL` változóval gyorsabb modellt választani.
- **Feltöltött önéletrajzok:** alapelv, hogy szöveg nem veszhet el: ami a fájlban szövegként szerepel, az a Markdownba kerül. A PDF-ből pozíció, betűméret és félkövér szedés alapján rakjuk össze a sorokat; a kéthasábos (oldalsávos) elrendezést már a szövegdarabok szintjén bontjuk hasábokra, és a külön kirajzolt szóközök is megmaradnak. Word (.docx) fájlból a stílusok (a magyar Word stílusai is), a táblázatok, a szövegdobozok, a SmartArt-ábrák, a fejléc, a lábléc és a lábjegyzetek alapján készül a Markdown. A linkek címe (URL) a link szövege mellé kerül zárójelben, Wordből és PDF-ből is. Éles módban ezután a modell rendezi Markdownná, de csak akkor fogadjuk el, ha kódszinten igazolható, hogy soronként szó szerint egyezik a forrással (nincs új szó, és semmi nem maradt ki, tűrés nélkül); különben a szabályalapú eredmény marad. Képet (pl. fényképet) nem olvasunk be: ha a fájlban kép van, a felület szól róla. Szkennelt (képként mentett) PDF-et ezért nem tud olvasni; az eredmény a felületen szerkeszthető.

## Javasolt munkamegosztás (3 fő)

1. **Ügynökök és promptok** – éles mód kipróbálása, a promptok és a szempontrendszer hangolása a demó-önéletrajzokon; hogy a pontszám tényleg nőjön körről körre.
2. **Állásfelderítés és bemenet** – saját postafiók (IMAP), a demó-postafiók beállítása, PDF-önéletrajzok kezelése.
3. **Felület, demó és prezentáció** – a webes felület csiszolása, letöltés, a demó-forgatókönyv begyakorlása, diák.
