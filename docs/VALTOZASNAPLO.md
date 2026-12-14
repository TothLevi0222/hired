# HIRED – változásnapló

Mi változott és mikor, a legújabb felül. A „Folyamatban” rész a még nem commitolt munkát mutatja, a dátumos részek a git-előzményekből készülnek (zárójelben a commit).

_Utolsó frissítés: 2026-12-14_

## Folyamatban

Nincs.

## 2026-12-14

A GitHubon:

- **README: kikerült a „Javasolt munkamegosztás (3 fő)” rész** – a leadás után már nem aktuális. A `docs/MUKODES_JEGYZET.md` megvalósultnak jelöli. Fájlok: `README.md`, `docs/MUKODES_JEGYZET.md`.
- **Elmondott tény a végleges önéletrajzból sem eshet ki** (`7ab26d8`): lezárás után a kész önéletrajzon még egyszer lefut a pótlás (a harmadik éles futáson a lezáró körben kétszer kiesett a Tanulmányok rész). A mérés a telefonszámot soronként ellenőrzi.
- **A tartalék kör is visszakérdez ellentmondásnál** (`ba588da`): ha a modell nem válaszol időben, a chat ellentmondó évszámnál ilyenkor is rákérdez. A mérés új kapcsolója: `--parallel` (egyszerre futó forgatókönyvek; szűk éles kerethez 1). Tesztek: 429 → 432.
- **Negyedik éles futás** (`docs/cv_eval/fix-live-4`, a `ba588da` állapotán, groq/openai/gpt-oss-120b modellel, a harmadikkal azonos feltételekkel): kitalált adat 0, ismétlődő, nyers, elérhetőségi, időszak- és összemosási hiba 0, lefedés 62/64, lezárás 9/9, téves riasztás 1/10, átcsúszás 0/20; az ellentmondásra visszakérdezett. **Hiányzó tény 6**: az ékezet nélkül begépelt névből és tételekből (Szabó Péter, Szőke Éva, raktáros, hegesztő) 5, mellé a SAP és az Opera. Sebesség 21–56 mp/kör (a szolgáltató percenkénti kerete miatt lassú). A GitHubon lévő változat kisebb modellel mért eredményéhez (hiányzó 5–6, lefedés 58–60/64, ismétlődő sor 17–33, nyers sor 11–22) képest a hiányzó tények száma nem rosszabb, a minőséghibák megszűntek. A modellek különbözősége miatt a két mérés nem egyenlő feltételű.
- **Harmadik éles futás** (`docs/cv_eval/fix-live-3`, a `c1b3ebc` állapotán, groq/openai/gpt-oss-120b modellel – az eddigiek kisebb modellel futottak, így nem egyenlő feltételek): kitalált adat 0, hiányzó tény 3, ismétlődő és nyers sor 0, lefedés 62/64, lezárás 9/9, téves riasztás 1/10, átcsúszás 0/20; 25–39 mp/kör (a szolgáltató percenkénti kerete miatt). A `7ab26d8` és a `ba588da` változaton még nem volt éles futás.
- **A tartalék út is pótolja az elmondott tényeket** (`c1b3ebc`): ha a modell nem válaszol időben, és a chat a tartalék úton megy tovább, a kód akkor is pótolja a felhasználó elmondott tényeit (eddig ilyenkor a régi önéletrajz maradt). Ok: a második éles futáson (`docs/cv_eval/fix-live-2`, a `46b184e` állapotán) a modell körönként 45–60 mp alatt sem válaszolt: kitalált adat 0, minőséghiba 1, lezárás 9/9, de hiányzó tény 25, lefedés 45/64. A javított változaton még nem volt éles futás. Tesztek: 428 → 429.
- **Javítások kódátnézés után** (`77471d9`): a nyelveket csak akkor rakja össze a kód a felhasználó szavaiból, ha minden szint tartalmas; a nyelv előtti szintet is látja („anyanyelvem magyar” → Magyar – anyanyelvem), különben a modell változata marad (eddig pl. „Angolul – és” sor kerülhetett be). A pótolt mondat csak a teljes cégnév egyezésekor lesz egy meglévő tétel pontja, így két hasonló nevű intézmény (pl. Szegedi Tudományegyetem és egy szegedi gimnázium) nem olvad össze. A felhasználó saját készségcsoport-címe megmarad, ha minden szavát ő mondta. Az ismételt lezáró kérdés a saját válaszát nézi. Tesztek: 426 → 428.
- **Önéletrajz-interjú: ellenőrzött készségcsoport, nyelvek a te szavaiddal, lezárás hurok helyett** (`46b184e`): kitalált vagy elírt csoportcím (pl. „Irodái késznevek:”) nem kerülhet az önéletrajzba, csak egy rögzített lista elemei. A nyelvek nyelvenként a felhasználó szavaival állnak, a KER-szint a rögzített táblázatból (pl. „középfokú nyelvvizsga (B2)”). Ha minden téma megvan, két „nincs több” után a chat lezár. Ha az első válasz több témát mond egyszerre, a célpozíció is bekerül. A mérés a kitalált csoportcímet nyers sornak számolja. Tesztek: 423 → 426.
- **Elmondott tény nem vész el a pótlásnál** (`b82ad72`, 12-13): a fejezetcím és az elérhetőség már nem számít „meglévő” ténynek; a mondat eleji név és a mondatból hiányzó szám hiányzónak számít; a „kb.” nem vág ketté mondatot. Ha a pótolt mondat egy meglévő munkahely cégét említi, annak a pontja lesz; a lezáró kérdésre adott nyelvi válasz a Nyelvek alá kerül. Első éles futás a javítások után (`docs/cv_eval/fix-live-1`): minőséghiba 0 minden forgatókönyvben, kitalált adat 0, téves riasztás 1/10, átcsúszás 0/20; de 17 tény hiányzott, lefedés 51/64, lezárás 8/9; a további éles futások még hátravannak. Tesztek: 420 → 423.

## 2026-12-13

A GitHubon:

- **Tisztább kész önéletrajz az önéletrajz-interjúból** (`8fa85cd`, `3bf5556`, `7ec2200`): nincs ismétlődő sor, és nem kerül be mellékes vagy nyers mondat („Bocsi, hanem …”, „Most jut eszembe …”, „– nincs”). A „nem X, hanem Y” javítás a korábbi válaszokra is érvényes. Az e-mail-cím és a többi elérhetőség betűre pontosan úgy áll, ahogy beírtad. A „2018 óta” időszakból „2018–jelenleg” lesz. Egy másik munkahelyről szóló mondat a saját tételéhez kerül, és két munkahely nem olvad össze egy pontba. Ellentmondásnál a visszakérdezés a teljes cég- vagy iskolanevet írja ki.
- **A tényvédelem kevesebb jogos sort vesz ki** (`b778b9c`): téves riasztás 4/10 → 1/10, átcsúszás továbbra is 0/20.
  Mock mérés: kitalált 0, hiányzó tény 6 → 4, ismétlődő és nyers sor 0, lefedés 64/64, lezárás 9/9; az éles mérés még hátravan. Új végpont, környezeti változó és függőség nincs. Tesztek: 412 → 420.
- **A chatbot-mérés a kész önéletrajz minőséghibáit is számolja** (`80f785e`; fejlesztői eszköz, a felhasználói működés nem változott): a `hired/cv_eval.py` méri az ismétlődő sort, a nyers vagy mellékes sort (pl. „Bocsi, hanem …”, „most jut eszembe”, „– nincs”, túl hosszú vagy több mondatot összefűző pont), a betűre nem egyező elérhetőséget, a tételen belül ellentmondó időszakot és az összemosott tételt. Új kapcsoló: `--rescore NÉV`, egy elmentett futás újrapontozása modellhívás nélkül. A legutóbbi éles futás újrapontozva: ismétlődő sor 33, nyers sor 22, elérhetőség 2, ellentmondó időszak 2, összemosott tétel 4 (`docs/cv_eval/complete-live-*-rescored`); ezek javítása következik. Új teszt a `tests/test_cv_eval.py`-ban: a mock mérés ezekben sem romolhat. Tesztek: 411 → 412.

## 2026-12-08

A GitHubon:

- **Nyelvi ellenőr: azonos javítás egyszer, teljes szöveggel** (`f4ac061`): ha egy sor kétszer szerepel, a „Nyelvi ellenőr” kártyán a javítása csak egyszer jelenik meg. A javítás teljes szövege megmarad, a 140 karakteres levágás már csak a kiírásnál történik; így a hosszú, csak nyelvileg javított sor sincs kiemelve az összehasonlításban, és az önéletrajz-chatbot is beírja az adatba. Fájlok: `hired/agents/proofreader.py`, `hired/agents/cv_interviewer.py`, `web/app.js`. Új teszt: `test_repeated_line_is_reported_once_and_in_full`. Tesztek: 410 → 411.

## 2026-12-07

A GitHubon:

- **A csak nyelvi javítás nincs kiemelve az összehasonlításban** (`4af36b7`): az „Eredeti és igazított önéletrajz” nézetben az a sor, amely csak a nyelvi ellenőr javításától (elírás, írásjel) tér el, már nem zöld és nem áthúzott; a számláló végén: „N sorban csak nyelvi javítás (nincs kiemelve)”. Fájl: `web/app.js`. Új végpont, környezeti változó és teszt nincs.

## 2026-12-05

A GitHubon (`a4acb1f`…`e226b59`, 4 commit):

- **Új felület: lépésről lépésre varázsló** (`e226b59`): az oldalsávos elrendezés helyett felül fejléc (HIRED, módjelző, Interjúk, Postafiók, API-kulcs), alatta lépéssor: Önéletrajz → Álláshirdetés → Készítés → Kész anyag. Egyszerre egy lépés van nyitva; a kész lépések összefoglaló sorok „Módosítás” gombbal, a későbbiek zárolva. Alul rögzített sáv: Vissza / Tovább / „Tovább: anyag készítése”, mellette a kiválasztott hirdetés. A futás a 3. lépésben látszik, az eredménnyel magától megnyílik a 4. Világos, petrolkék paletta, Inter betűtípus; a rendszer szerinti sötét mód megszűnt. Fájlok: `web/index.html`, `web/style.css`, `web/app.js`. Új végpont, környezeti változó és teszt nincs.
- **Visszakérdezés ellentmondásnál** (`a4acb1f`): ha egy korábban évszámmal említett cégről vagy iskoláról később más évszámot mondasz, a chat visszakérdez („Korábban azt írtad … Melyik a helyes?”), és addig nem írja át az önéletrajzot. Ezt már a kód ellenőrzi, nem a modellre bízza.
- **A bot válasza gépelés közben jelenik meg** (`211c290`): nem kell kivárni a teljes kört. Új végpont: `POST /api/cv/chat/stream` (NDJSON: közben `reply` sorok, a végén a teljes kör `turn` sorban); a `/api/cv/chat` változatlanul megmarad. API-kulcsos és OmniRoute-os módban streamel, Claude- és mock módban a válasz egyben jön.
- **Bármelyik válaszban megadott elérhetőség bekerül** (`ebee609`): ha az e-mail-címet, a telefonszámot vagy a linket nem az elérhetőségre vonatkozó kérdésre adod meg, és az önéletrajzból még hiányzik, akkor is bekerül.
- **Végső éles mérés** (`ebee609`, gpt-oss-20b, két futás): kitalált adat 0/0, hiányzó tény 6/5, témalefedés 58–60/64, lezárás 9/9 (a munka kezdetén: hiányzó tény 25–27, lefedés 40–43). Az eredmények a `docs/cv_eval/` mappában (`complete-*`).
  Új környezeti változó és függőség nincs. Tesztek: 405 → 410.
- **Új leírás: mit tud most az önéletrajz-chatbot** (`docs/CHATBOT_TUDASA.md`): hogyan beszélget, hogyan védi a tényeket, mi a forma, és a mérési eredmények a munka előtt és után.

## 2026-12-04

A GitHubon (`e21f6b5`…`43850af`, 12 commit):

- **Az önéletrajz-interjú megmarad a böngészőben** (`0a7760e`): a beszélgetés helyben, a böngészőben mentődik, így újratöltés után folytatható; új „Adataim törlése” gomb, figyelmeztetés az oldal bezárásakor, és érthető hibaüzenet a chatben. A szerver továbbra sem tárol semmit.
- **Adatkezelés az önéletrajz-interjúban** (`a86dfa8`, `4d045b7`): AI-módban az első kérdés előtt adatkezelési tájékoztató jelenik meg. Az e-mail-cím, a telefonszám és a link helyőrzővel megy a modellhez, bármilyen formában írták; a végleges önéletrajzba a kód teszi vissza. Az utasításszerű üzenet nem számít forrásnak, így promptinjekcióval nem kerülhet adat az önéletrajzba.
- **Rövidebb időkorlát** (`ee68a3b`): egy modellhívásra legfeljebb 45, egy körre 80 mp-et vár.
- **Éles mérés a változások előtt és után** (`43850af`, gpt-oss-20b modellel): hiányzó tény 25–27 → 2–5, témalefedés 40–43 → 60–62/64, kitalált adat 0, lezárás 8–9/9; a körök száma nagyjából kétszeres lett.

- **Önéletrajz-interjú strukturált adatmodellel** (`7103b40`, `80c077d`, `6342ea1`): a modell már nem kész Markdownt ír, hanem strukturált önéletrajzot (`CvData`): tételeket és mezőket, mindegyikhez megjelölve, a felhasználó melyik üzenetéből származik. A sorrendet, a dátumformát, a fordított időrendet, a nyelvvizsga-szintet és a telefonszámot a kód adja, és a kód is jeleníti meg. A tényvédelem mezőnként a megjelölt forrásüzenetek alapján ellenőriz; csak a hibás mező vagy tagmondat esik ki, a tétel többi része (cég, iskola, évek) marad, és egy már ellenőrzött tétel nem veszhet el, ha a modell egy körben kihagyja. A régi, Markdownos válasz is működik (a kód visszaolvassa). Javítva: a felsorolás nélküli tételcím (pl. „BSc – SZTE (2021–2024)”) eddig kieshetett, így élesben tanulmányok vesztek el. Új rendszerprompt.
- **Elmondott tény nem veszhet el** (`9707c42`): ha a modell egy elmondott témához nem ad tételt, a felhasználó saját szavai pótolják; az összefésülés a telefonszámot és a készségeket duplikáció nélkül kezeli. Új éles mérési eredmény a `docs/cv_eval/` mappában.
  Új fájlok: `hired/agents/cv_data.py`, `tests/test_cv_data.py`. Új végpont és környezeti változó nincs; a szerver és a böngésző a `cv_data`-t is küldi (a szerver továbbra sem tárol). Tesztek: 396 → 405.

- **Önéletrajz-interjú: nincs hurok** (`0853061`): ha a felhasználó kétszer egymás után azt írja, „nincs” vagy „nincs több”, a kód az első hiányzó téma alapkérdését teszi fel. Éles mérésen a korábbi változat 9 beszélgetésből 5-nél nem zárt le, mert a modell hurokba ment; ezzel 9/9.
- **Önéletrajz-interjú: ritkább rákérdezés, kivett állítás nem jön vissza** (`e21f6b5`): a kivett állításra legfeljebb háromkörönként kérdez rá a chat; a modell bemenetként megkapja a már kivett állításokat, így nem teszi vissza őket. Nincs javítókör: egy kör egy modellhívás. A `/api/cv/chat` válaszában új mező: `progress` (pl. „4/9”). A mérés az átiratot is elmenti; új éles mérési eredmények a `docs/cv_eval/` mappában (`677f2b2`).
  Tesztek: 395 → 396.

A GitHubon:

- **Önéletrajz-interjú, okosabb kérdezés** (`113ccd7`, `13b236a`, `6647e0d`, `1432615`): a lefedett témákat a kód számolja, a felület „x/9 téma” haladást mutat; a „nincs több” csak az adott kérdést hagyja ki, nem zárja le az interjút; lezárás előtt a bot felsorolja a hiányzó témákat. Körönként egy kérdés, ellentmondásnál és fordított időszaknál („2021–2019”) visszakérdez. A „nem X, hanem Y” javítás csak az érintett részt cseréli. Egységes dátumforma, fordított időrend; nyelvvizsga → KER-szint rögzített táblázatból (alapfok B1, középfok B2, felsőfok C1).
- **Tényvédelem tagmondatonként** (`2e1c463`): a megfogalmazás szabad, minden más tartalmas szó csak a felhasználótól jöhet; csak a hibás tagmondat kerül ki, és a chat rá is kérdez („Kivettem, hogy …”). A visszavont adat nem maradhat bent. Tényvédelmi korpusz: átcsúszás 10/20 → 0/20.
  Tesztek: 389 → 395.

- **Mérőkészlet az önéletrajz-interjúhoz** (`25f161c`, `dac5e20`; fejlesztői eszköz, a felhasználói működés nem változott): a `hired/cv_eval.py` kilenc szkriptelt felhasználótípust beszéltet végig a valódi `/api/cv/chat` végponton (egyetemista, friss diplomás, tapasztalt, pályaváltó, ékezet nélküli, több téma egy válaszban, ellentmondás, javítás, promptinjekció). Méri a kitalált elemeket, a hiányzó tényeket, a kódszintű törléseket, a körök számát, a témalefedést, a lezárást, az újra- és visszakérdezést, és egy tényvédelmi korpuszon a téves riasztást és az átcsúszást. Futtatás: `uv run python -m hired.cv_eval` (mock), `--live` (éles), `--save NÉV`. Az alapvonalak a `docs/cv_eval/` mappában vannak (egy mock és két éles).
  Új teszt: `tests/test_cv_eval.py` (4 teszt: a mock eredménye és a korpusz nem romolhat az alapvonalhoz képest). Új végpont, környezeti változó és függőség nincs. Tesztek: 385 → 389.

## 2026-12-02

- **A végső pontszám a végleges anyagra szól** (`f3e0d10`): a nyelvi ellenőr és a záró kódszintű őr után még egy kritikushívás pontozza a kész anyagot (+1 modellhívás, időkorlát: `HIRED_FINAL_CHECK_TIMEOUT`). Ha lejár vagy hibázik, a legjobb kör pontszáma marad, és a felület kiírja, hogy a végső pontozás kimaradt. A felület pontszámköre és a „Kész” sor a végleges pontszámot mutatja, a körönkénti kártyák maradnak. Új esemény: `final_review`; a `result` eseményben új mezők: `best_round_score`, `final_review_skipped`.
- **A legjobb kör kiválasztása**: azonos nyelvnél előbb a levélteendők, aztán a pontszám, végül a hiányzó sorok döntenek, mert a hiányzó sorokat a kód a végén úgyis visszaírja. Fordításnál marad a régi sorrend. A megállási feltétel nem változott.
- **Tényvédelem fordításnál és kitalált számok ellen**: ha a hirdetés más nyelvű, a kód a számokat, évszámokat, e-mail-címeket, telefonszámokat, linkeket és technológianeveket keresi vissza; a hiányt az író kapja meg pótlásra, és a végén „még hiányzik”-ként látszik. Minden nyelven új őr: a kitalált, legalább kétjegyű számot (pl. „1200 ügyfél”, „24/7”) a kód törli. Az önéletrajzban a sort, a levélben csak az érintett mondatot, így a bekezdés többi, valós mondata megmarad; a dátum („2021. 09. 15.”) nem esik szét. Az egyjegyű számot és az időtartamot („8 év”) nem nézi.
- **Gyors modell Claude-módban is**: új környezeti változó: `HIRED_MODEL_FAST`. Claude-módban a mellékes lépések ezt használják; üresen nincs változás. Ha a megadott modell nem létezik, a hibaüzenet megnevezi, melyik változót kell javítani.
- **Működési jegyzet**: új dokumentum, `docs/MUKODES_JEGYZET.md`. Mi működik most és hogyan, hol tért el a működés attól, aminek lennie kellene (a fenti javítások ebből készültek), és melyek az ismert, szándékos korlátok.
- **Egyéb:** a tervdokumentum elején jelzés, hogy a november 24-i, leadott állapotot írja, és hogy a jelenlegi működés a README-ben és a működési jegyzetben van; a `.gitignore` kizárja a `HIRED_demonap.pptx`-et.
  Fájlok: `hired/orchestrator.py`, `hired/agents/fact_checker.py`, `hired/llm.py`, `hired/config.py`, `web/app.js`, `.env.example`, `.gitignore`, `README.md`, `HIRED_tervdokumentum.md`, `docs/MUKODES_JEGYZET.md` és négy tesztfájl. Tesztek: 373 → 385.

## 2026-12-01

- **Kitalált tesztszemély** (`c42620c`): a tesztekben, a mintafájlokban (`tests/fixtures/photo_cv/`) és az önéletrajz-interjú prompt-példáiban használt személy neve, e-mail-címe, telefonszáma és cégneve új, kitalált adatokra cserélve. Működésbeli változás nincs.
- **Javítás: a bemutatkozás nem tűnhet el az igazított önéletrajzból** (`ae8e354`): valós hiba volt: ha az író a bemutatkozó bekezdést teljesen kihagyta, az igazított önéletrajzban (és a PDF-jében) üres „Bemutatkozás” cím maradt, mert a kimaradt sorok ellenőrzése az átírható bemutatkozást mindig átugrotta. Most ha az igazított önéletrajzban nincs bemutatkozó szakasz, az eredeti bemutatkozás szó szerint visszakerül a saját címével, a név és az elérhetőség után, akkor is, ha az író kihagyásként jelezte. Az átírt bemutatkozás továbbra is megengedett.
  Fájl: `hired/agents/fact_checker.py`.
- **Önéletrajz-tesztkorpusz** (`ae8e354`): új `tests/cv_korpusz/` mappa 20 kitalált önéletrajzzal (eltérő bemutatkozás-címek, bemutatkozás nélküli, angol, gondolatjeles, C#/C++, rövid és hosszú stb.) és egy kitalált adatokkal generált PDF-fel. A `tests/test_cv_korpusz.py` minden tesztet végigfuttat ezeken és a `data/demo/` önéletrajzain (31 önéletrajz); új teszt-önéletrajzhoz elég a mappába tenni egy fájlt.
- Tesztek: 280 → 373.
- **Gyorsabb futás** (`67b1093`): a tényellenőr és a HR-kritikus egyszerre fut, így körönként egy modellhívásnyival rövidebb a futás. A kritikus ezért a tényellenőrzés előtti tervezetet pontozza; a tényellenőr törléseit a következő kör és a záró ellenőrzés kezeli. Új környezeti változó: `HIRED_API_MODEL_FAST` (csak API módban): a mellékes lépések (hirdetéselemzés, gyorspontozás, nyelvi ellenőr, böngészőügynök, formázó, interjúfigyelő, önéletrajz-interjú) ezt a gyorsabb modellt használják; az író, az illesztő, a tényellenőr és a kritikus marad a `HIRED_API_MODEL`-en. Üresen nincs változás; OmniRoute- és Claude-módban nincs hatása.
  Fájlok: `hired/orchestrator.py`, `hired/llm.py`, `hired/config.py`, `.env.example`, `README.md`, `tests/test_universal_key.py` (1 új teszt). Tesztek: 280.
- **A HIRED telepíthető csomag** (`952f005`): a `pyproject.toml` build-rendszert kapott (hatchling), így a HIRED függőségként is telepíthető; ilyenkor csak a `hired` csomag települ, a `web/`, `data/`, `tests/` és `beadas/` nem. A `uv.lock` ehhez igazodott.
- **Körönkénti pontszám gyűrűn** (`c35a9b9`): a Körök kártyán minden kör pontszáma ugyanazon a gyűrűs kijelzőn látszik, mint a futás összpontszáma: futás közben üres, utána a pontszám színével telik (piros, narancs vagy zöld). A nyomtatási (PDF) nézet változatlanul rendben van. Fájlok: `web/app.js`, `web/style.css`. Új végpont, környezeti változó és teszt nincs.

- **Apple-stílusú felület, világos és sötét móddal** (`d5e76a8`): a felület a rendszer beállítását követi (világos vagy sötét), eddig csak sötét volt. Kék kiemelés, zöld, narancs és piros állapotszínek. Betű: Inter (helyben, a `web/assets/fonts/` mappából, SIL OFL 1.1 licenccel); Macen az SF Pro jelenik meg. Kapszula alakú gombok, szegmentált vezérlő, kapcsolók (Automatikus görgetés, Változások kiemelése) és lenyíló menük. Lebegő, áttetsző oldalsáv és elmosott felső sáv. A pontszám gyűrűs kijelzőn látszik, a futó ügynök körül forgó folyamatjelző. A csevegés buborékos, a dokumentumok fehér lapon jelennek meg. Új alkalmazásikon: kék alap, fehér lap, zöld pipa.
  Fájlok: `web/style.css` (újraírva), `web/index.html`, `web/assets/` (ikonok újragenerálva), új `web/assets/fonts/InterVariable.woff2` és `Inter-LICENSE.txt`. Új végpont, környezeti változó és teszt nincs.
- **Új, sötét felület („sötét munkaasztal”)** (`2c74612`, az Apple-stílusú felület váltotta fel): éjkék alap, korall kiemelés; az önéletrajz és a levél előnézete világos „papíron” jelenik meg. A fejléc helyett bal oldalsáv: a lépések (Önéletrajz, Álláshirdetés, Ügynökök, Kész anyag) állapottal (kész / most ez jön / zárolva), alatta az eszközök (Interjúk, Postafiók, API-kulcs) és a módjelző. Ragadós felső sáv a kiválasztott hirdetés címével, a kör állapotával és a Megszakítás gombbal. Az Ügynökök kártya idővonal lett (a körök vonallal összekötve, a hurok kerettel), alatta pontszám-kör a HR-kritikus utolsó pontszámával és a céllal. A saját projektek és a saját motivációs levél összecsukható „Kiegészítők” részbe került. Telefonon az oldalsáv felülre kerül.
  Fájlok: `web/index.html`, `web/style.css`, `web/app.js`, `README.md`. Új végpont, környezeti változó és teszt nincs.
- **Új logó a sötét felülethez** (`2c74612`, az Apple-stílusú ikon váltotta fel): éjkék csempe, papírszínű lap, korall pipa. Új ikon a böngészőfülön (SVG, kis méretre egyszerűsítve, PNG tartalékkal), a logó az oldalsávon a „HIRED” felirat mellett, és új asztali ikon (`hired.ico`, 16–256 px). Egy már meglévő asztali parancsikonon a Windows ikon-gyorsítótára miatt lehet, hogy csak az `asztali_ikon.bat` újrafuttatása után látszik.
  Fájlok: új `web/assets/hired_logo.svg` és `web/assets/favicon.svg`; újragenerálva `web/assets/hired_logo.png`, `favicon.png`, `hired.ico`; módosult `web/index.html`, `web/style.css`.
- **Interjúfigyelő: hozzájárulás az adatkezeléshez** (`2c74612`): a saját postafiókot az interjúfigyelő csak kifejezett megerősítés után olvassa. Az Interjúk ablakban az első lépés egy tájékoztató: mit olvas, mi marad a gépen, mi kerül ki és kihez (a modellszolgáltató neve és címe; mock módban semmi), mit tárol és hol, és hogyan lehet visszavonni. Jelölőnégyzettel és a „Megerősítés” gombbal kell elfogadni, utána azonnal indul egy átnézés. Megerősítés nélkül sem a háttérfigyelő, sem a kézi átnézés nem olvas (a szerver 409-cel válaszol).
  - A hozzájárulás egy postafiókra és egy modellszolgáltatóra szól. Ha bármelyik változik, vagy a tájékoztató új változata jelenik meg, újra meg kell erősíteni.
  - Ha még nincs beállítva postafiók, előbb a megerősítés jön: ez 30 percig függőben marad (csak a memóriában), és arra a postafiókra érvényes, amelyet közvetlenül utána beállítanak.
  - Visszavonáskor a figyelés azonnal leáll, egy már elindult átnézés sem olvas tovább, és kérésre a tárolt interjúk is törlődnek.
  - A demó-postafiókhoz nem kell hozzájárulás.
  - Új végpont: `POST /api/interviews/consent` (`grant`, `delete_data`), csak a HIRED saját felületéről (Origin-ellenőrzés); a `GET /api/interviews` válasza új `consent` mezőt kapott. A hozzájárulás helyben tárolódik (`data/local/interjufigyelo_hozzajarulas.json`, a `.gitignore` kizárja). Új környezeti változó nincs.
  Fájlok: `hired/interviews.py`, `hired/config.py`, `hired/server.py`, `web/` (az interjúablak és a postafiók-ablak szövege), `README.md`, `tests/test_interviews.py` (4 új teszt).
- Tesztek: 275 → 279.

## 2026-11-30

- **Interjúfigyelő: állásinterjúk a naptárba** (`5352d57`): a HIRED a postafiókból felismeri az állásinterjú-meghívókat, és naptárba (.ics) teszi őket.
  - **Felület:** új „Interjúk” gomb a fejlécben, mellette a közelgő interjúk száma. A listában látszik az állapot (naptárban / ellenőrizendő / időpontot kell választani / lemondva), az időpont, a helyszín, az online link és az idézet a levélből. Interjúnként Google Naptár-link és .ics-letöltés; az ellenőrizendőknél „Felvétel a naptárba”, mindegyiknél „Elvetés”. „Átnézés most” gomb, saját vagy demó-postafiók, és a feliratkozható naptárfeed címe.
  - **Háttérfigyelés:** ha be van állítva a saját postafiók, a HIRED, amíg fut, 15 percenként átnézi az utolsó 14 nap leveleit (IMAP, csak olvasás). A meghívó bárkitől jöhet, nem csak a LinkedIntől. A modell csak a helyi kulcsszavas előszűrésen átjutott leveleket látja, és mindegyiket csak egyszer.
  - **Tényvédelem:** ha a levélhez naptármeghívó (.ics) tartozik, abból jön az időpont. Különben a modellnek szó szerint idéznie kell a mondatot, és a kód ellenőrzi, hogy az idézet a levélben van, és a dátum (a napnév is) meg az óra abból jön. Ha nem, az interjú „ellenőrizendő” marad, és nem kerül magától a naptárba.
  - **Átütemezés és lemondás:** átütemezésnél ugyanaz a naptáresemény frissül; a lemondott interjú „LEMONDVA” előtaggal, lemondott állapotban marad a naptárban. Az időpontválasztást kérő levél csak a listában jelenik meg; az elutasítás, a hírlevél és a LinkedIn-értesítő kimarad.
  - **Naptárak:** a feedre az Apple Naptárban, a klasszikus Outlookban és a Thunderbirdben fel lehet iratkozni, és magától frissül. A Google Naptár nem éri el a saját gépen futó HIRED-et, oda a link vagy az .ics-letöltés visz.
  - **Végpontok:** `GET /api/interviews?source=mailbox|demo`, `POST /api/interviews/scan`, `POST /api/interviews/{id}/confirm` és `/dismiss`, `GET /api/interviews.ics`, `GET /api/interviews/{id}.ics`.
  - **Környezeti változók:** `HIRED_INTERVIEW_POLL_MINUTES` (alapból 15; 0 = csak gombnyomásra) és `HIRED_INTERVIEW_DAYS` (alapból 14). A felismert interjúk helyben, a `data/local/interjuk.json`-ban vannak; ez személyes adat, a `.gitignore` kizárja.
  Fájlok: új `hired/agents/interview_finder.py`, `hired/interviews.py`, `tests/test_interviews.py` (12 teszt), `data/demo/interview_inbox/` (6 kitalált demólevél); módosult `hired/sources.py`, `hired/models.py`, `hired/mock_llm.py`, `hired/config.py`, `hired/server.py`, `web/`, `.gitignore`, `.env.example`, `README.md`.
- **Önéletrajz-interjú: ékezet nélkül beírt válaszok** (`62b0141`): ha a felhasználó ékezet nélkül válaszol („szoke eva, szeged”), egy rövid modellhívás ékezetesíti a választ, mielőtt az interjúhoz kerülne („Szőke Éva, Szeged”). A kód ellenőrzi, hogy csak ékezet és kis-nagybetű változott, az e-mail-cím, a link és a számok pedig betűre azonosak maradtak; ha nem, az eredeti válasz marad. A `POST /api/cv/chat` válasza új, nem kötelező mezőt kapott (`accented_user_text`); a böngésző az ékezetes változatot tárolja tovább a beszélgetésben. A jóváhagyó jelölőnégyzet szövege a nevek helyes (ékezetes) írását is kéri.
- **Önéletrajz-interjú: szigorúbb tényvédelem és lezárás** (`62b0141`): a nyelvlista egy tételének szavai egy tagmondatból jönnek (így a „német alapfok” mellé nem csúszhat át egy máshonnan vett „nyelvvizsga”); a folyó szöveg mondatszűrője szigorúbb, és nem vág rövidítésnél („Zrt.-nél”). Kétszeri „kész” után, vagy ha minden témán végigértek, a bot lezárja az interjút. Ha a modell tartósan nem érhető el, a szabályalapú tartalék-önéletrajz minden körben bővül (korábban az első állapotban megállt).
  Fájlok: `hired/agents/cv_interviewer.py`, `hired/server.py`, `web/app.js`, `web/index.html`, `tests/test_cv_interview.py`.
- **Demónapi anyagok le a GitHubról** (`ca66d58`): a demónap lezajlott, ezért a `beadas/3_demonap` mappa (diasor, demónapi README, előadás előtti útmutató) kikerült a repóból. Helyben megmarad, a `.gitignore` kizárja, a korábbi változatok a git-előzményekben elérhetők.
- **Önéletrajz-interjú (chatbot)** (`622d097`): akinek még nincs önéletrajza, az „Önéletrajz készítése beszélgetéssel” gombbal témánként végigkérdezi a HIRED (név, elérhetőség, cél, tanulmányok, tapasztalat, projektek, készségek, nyelvek), a részletekre is rákérdez (feladatok, eszközök, időszak), és minden válasz után élő előnézetben frissíti az önéletrajzot. A válaszokat nem másolja be, hanem igényesen, kicsit bővebben megfogalmazza. Új adatot nem tehet hozzá: a kód körönként ellenőrzi, hogy a számok, elérhetőségek, nevek, technológiák, tulajdonság- és szintszavak, a tételek címsorai, a készség- és nyelvlista és a folyó szöveg mondatai a felhasználó válaszaiból jönnek-e. Ha nem, a modell egyszer visszakapja javításra, utána a kód kiveszi, és a chat megmutatja, mit. A kész önéletrajzot a felületen jóvá kell hagyni, mielőtt a HIRED használná vagy letölthetné. A telefonszámot magyar szabvány szerint formázza (06301234567 → +36 30 123 4567). Egy interjúkörre legfeljebb 130 mp-et vár; modellhiba vagy időtúllépés esetén szabályalapú kérdező folytatja. A beszélgetést a böngésző tartja, a szerver nem tárol semmit.
  Fájlok: `hired/agents/cv_interviewer.py`, `hired/models.py` (`CvChatTurn`), `hired/mock_llm.py`, `hired/server.py` (új végpont: `POST /api/cv/chat`), `web/` (chatablak és jóváhagyás), `tests/test_cv_interview.py` (29 teszt).
- **Nyelvi ellenőr** (`622d097`): minden futás végén átnézi a végleges önéletrajzot és levelet: helyesírás, nyelvtan, központozás, fordítás. A modell javítását a kód csak akkor írja be, ha a hibás rész szó szerint megvan, és a javítás nem változtat számot vagy elérhetőséget, és nem hoz új tartalmat. A biztonságos javításokat szabályok végzik, így mock módban is lefutnak. A tartalom nélküli szakaszcímek kimaradnak, a Word-letöltésből is. Az önéletrajz-interjúnál csak elírást javíthat. Időkorlát: `HIRED_PROOFREAD_TIMEOUT` (90 mp).
  Fájlok: `hired/agents/proofreader.py`, `hired/orchestrator.py`, `hired/config.py`, `tests/test_proofreader.py`.
- **Önéletrajz-beolvasás adatvesztés nélkül** (`622d097`): ami a feltöltött fájlban szövegként szerepel, az a Markdownba kerül: a Word fejléce, lábléce, lábjegyzetei, szövegdobozai és SmartArt-szövege is. A linkek címe (URL) a link szövege mellé kerül zárójelben, Wordből és PDF-ből is. A nem törhető kötőjel megmarad (06-30-…), és az „Önéletrajz” címsor sem vész el. A magyar Word stílusai (Cím, Címsor 1, Felsorolás) címsorként, illetve felsorolásként jönnek át. Az oldalsávos PDF hasábjai nem csúsznak össze, és a külön kirajzolt szóközök is megmaradnak („március – jelenleg”). Az AI-formázás ellenőrzése tűrés nélküli lett: eddig a szavak 2%-a hiányozhatott, és átírásokat is átengedett, most soronként kell szó szerint egyeznie a forrással (a tördelés, a felsorolásjel és a címsorjel szabadon változhat). Képet (fényképet) nem olvas be, de feltöltés után a felület szól, ha a fájlban kép van.
  Fájlok: `hired/cv_parser.py` (új függvény: `image_count`), `hired/agents/cv_formatter.py` (a `check_faithful` `max_missing` paramétere megszűnt), `hired/server.py` (a `/api/cv/parse` válaszában „note” a képekről; új végpont nincs), `web/app.js`, `tests/test_cv_lossless.py` (új, 13 teszt), `tests/fixtures/photo_cv/` (4 magyar Worddel készült teszt-önéletrajz és PDF-exportjuk, kitalált adatokkal).
- **Mock módú fejlesztői indítás** (`622d097`): új `hired-mock` indítási beállítás (8002-es port, gyors mock ügynökök) a `.claude/launch.json`-ban.
- **Változásnapló** (`4a0ebd3`): új `docs/VALTOZASNAPLO.md`, amelyet a dokumentáló munkamenet vezet; a `.env.example` leírja a `HIRED_PROOFREAD_TIMEOUT`-ot.
- **Rokon keresőszavak** (`3c9936b`): ha a keresőszót nem a felhasználó írta be (üres maradt, vagy az önéletrajzból töltődött ki), a fő keresőszó mellett legfeljebb két rokon keresőszóval is keres; a duplák kiesnek. A kézzel beírt keresőszóra pontosan arra keres, mint eddig.
- **Pontosabb elérhetőség- és elírás-felismerés** (`3c9936b`): a pénzösszeg („+1 500 000 000 Ft”, HUF, EUR, %) nem telefonszám; a városrész („Kőbánya” → Budapest) és az elöl álló megye nem számít elírásnak.
- **Tisztább levél törlések után** (`c8579d5`): ha a záró ellenőrzés sok kitalált állítást töröl, legfeljebb egy üres sor marad.
- **Leadandó dokumentumok** (`421cf62`, `f261100`, `903a728`, `62b3365`, `c092e0b`, `816982c`): az audit használati része és a demónapi változáslista naprakész; a nyilvános repó miatt a csapattagok e-mail-címe kikerült; a PR-hivatkozás kitöltve (project-noemi/agents#844); PDF-export a projektmag szövegéből, az auditból, a demónapi README-ből, a diákból és a tervdokumentumból.
- Tesztek: 191 → 275.

## 2026-11-29

- **Levél: kitalált részlet törlésekor az egész mondat megy ki** (`28127fb`), így nem marad csonka mondat a levélben. Az önéletrajzban marad az elemszintű törlés.
- **Módjelző: melyik modell válaszolt ténylegesen** (`81b71c9`): ha a gateway csendben más modellel válaszol, mint amit kértünk, a felület narancssárgán kiírja; a súgóban minden válaszoló modell látszik darabszámmal.
- **Település → megye** (`aeeca7c`, `43cd03e`): kereséskor a település a saját megyéjére állítja a megyét; elírt településnévnél a megye „Mindegy”, és településre sem szűr; modellhiba esetén a felhasználó választása marad.
- **Kitalált elérhetőség elleni kódszintű őr** (`0fed395`, `196f908`): telefonszám, e-mail-cím és link csak akkor maradhat, ha az eredetiben is szerepel. A törlés csak a talált egyezést veszi ki, a mondat közbeni puszta domain nem számít elérhetőségnek, a nemzetközi telefonszám-alakot is felismeri.
- **Biztonsági javítások egy AI-review után** (`0fed395`): a Playwright-ág robots.txt-kérése is átmegy az SSRF-ellenőrzésen; a `.env`-be írt értékekből a vezérlőkaraktereket kiszűri; a felület kiírja, hogy éles módban az anyag a modellszolgáltatóhoz kerül.
- **Záró tényellenőrzés időkorláttal** (`0fc649b`): legfeljebb `HIRED_FINAL_CHECK_TIMEOUT` (120) mp; a futó ügynök dobozán élő időkijelzés, 45 mp után figyelmeztetés a lassú modellre.
- **Településre szűrés a megyén át** (`083845b`): a helyi hirdetések előre kerülnek; a Profession.hu „nincs találat” válasza (404) üres lista, nem hiba.
- **Keresőszó az önéletrajzból** (`59755a6`): feltöltéskor a keresőmezőbe a szakmához illő keresőszó kerül; új végpont: `POST /api/cv/keyword`.
- **Tesztelői visszajelzések** (`4b4156c`): Megszakítás gomb (`POST /api/runs/{id}/cancel`), üres keresőszónál önéletrajz-alapú keresés, helyszínszűrés (távmunkás hirdetés jelölve marad), érthetőbb böngészési napló, külön fül a webes keresésnek és a LinkedIn-értesítőknek.
- **Indító** (`104e55f`, `d2cbeb8`): a meglévő `.venv`-hez nem nyúl, a Microsoft Store-os Pythont kerüli; első indításkor asztali HIRED ikon (`asztali_ikon.bat` újrakészíti).
- **Leadandók** (`401fb04`, `f7c57ef`, `bfc29f2`): a demónapi változáslista kitöltve, a belső emlékeztetők törölve, a demónapi diák végleges exportja.
- Tesztek: 177 → 191.

## 2026-11-28

- **Univerzális API-kulcs** (`e076c88`): bármely OpenAI-kompatibilis szolgáltató kulcsa (OpenAI, Anthropic, Gemini, OpenRouter, Groq, xAI, DeepSeek, Mistral, egyetemi gateway); a szolgáltatót a kulcsból ismeri fel. API-kulcs gomb a felületen, újraindítás nélküli átváltással; `kulcs_beallitas.bat` élő próbával.
- **Demóbiztosíték** (`e076c88`): ha egy éles hívás elbukik, a mock viszi tovább, látható jelzéssel. A teljes kódbázis átnézése utáni javítások (PDF/Word-beolvasás, rate limit, időtúllépések, párhuzamos futások).
- **Saját postafiók (IMAP)** (`fab73fa`): LinkedIn-állásértesítők a saját postafiókból, csak olvasásra.
- **Word-letöltés** (`fab73fa`) az igazított önéletrajzhoz és a levélhez.
- **Mérhető kiértékelés és promptinjekció-teszt** (`fab73fa`): `python -m hired.evaluate`; a láthatatlan tartalmat (HTML-megjegyzés, nulla szélességű karakter) a feldolgozás előtt eldobja.
- Tesztek: 92 → 177.

## 2026-11-24

- **Első verzió** (`14c4dd3`): hat ügynök (állásfelderítő, hirdetéselemző, illesztő, író, tényellenőr, HR-kritikus) és karmester, FastAPI-szerver élő eseményfolyammal, webes felület, böngészőügynök (Profession.hu, karrieroldalak), mock / OmniRoute / Claude mód, 92 teszt.
- **Alkalmazásablak** (`0536aa9`): a felület címsor nélküli Edge/Chrome-ablakban nyílik, `hired.localhost` címen.
- **Leadási mappák** (`2813460`): a `beadas/` mappa leadásonként, a README új Biztonság szakasza.
