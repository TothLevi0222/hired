# Mit tud most az önéletrajz-chatbot

_Állapot: 2026-12-04, `chatbot-v2` ág. A korábbi leírás (`62b0141`) óta a beszélgetés, a tényvédelem és az önéletrajz belső formája is megváltozott; lent a részletek és a mérés._

A felületen az **„Önéletrajz készítése beszélgetéssel”** gomb nyitja meg. Azoknak szól, akiknek még nincs önéletrajzuk.

## Hogyan beszélget

- **Témák, ebben a sorrendben:** név → **célpozíció** (korán, mert ebből derül ki, miről kérdezzen részletesebben) → elérhetőség → tanulmányok → munkatapasztalat → projektek → készségek → nyelvek → egyéb.
- **Körönként egy kérdés**, röviden, tegezve. Munkánál és projektnél a minta: feladat → eszközök → eredmény → időtartam. Az eredményre és a méretre (hány fős csapat, hány felhasználó) **csak rákérdez**, számot nem talál ki és nem becsül.
- **Kevés tapasztalatnál** átvihető tapasztalatra kérdez: diákmunka, önkéntesség, iskolai csapatprojekt, verseny, szakdolgozat.
- **Több téma egy válaszban** („szoke eva vagyok, szeged, eva@…, frontend allast keresek”): mindet felhasználja; hogy melyik téma van meg, azt **a kód számolja** az önéletrajzból, és erre nem kérdez újra.
- **Kihagyás:** „nincs”, „kihagyom”, „nincs több” – ez nem tartalom, és nem is lezárás. Ha valaki kétszer egymás után kihagy, a bot a következő hiányzó témára lép.
- **Haladás:** a felületen „4/9 téma” látszik.
- **Lezárás előtt** egyszer felsorolja, mi hiányzik még, és megerősítést kér („ha így jó, írd: kész”).
- **Ellentmondásnál** („2019–2021 a Lidlnél”, később „a Lidlnél 2020-ban kezdtem”) és **fordított időszaknál** („2021–2019”) a kód visszakérdez („Korábban azt írtad, … Melyik a helyes?”), nem dönt a felhasználó helyett, és addig nem írja át az önéletrajzot.
- **A válasz gépelés közben jelenik meg** (streamelés), nem kell kivárni a teljes kört.
- **Javítás** („a cég neve nem X, hanem Y”): csak az érintett rész változik, a többi nem íródik újra.
- **Ékezet nélkül is lehet írni:** a „szoke eva, szeged” válaszból „Szőke Éva, Szeged” lesz; a kód ellenőrzi, hogy csak az ékezet változott.

## Hogyan készül az önéletrajz

- A modell nem szöveget ír, hanem **strukturált adatot** (név, elérhetőségek, összefoglaló, tételek: pozíció, cég, időszak, feladatok), és minden tételhez megadja, **melyik válaszodból jön**.
- **A megjelenítést a kód végzi**, determinisztikusan: magyar konvenció szerint (fordított időrend; pályakezdőnél a tanulmányok, tapasztaltnál a munkatapasztalat elöl), egy dátumformával („2022–2025”), egységes telefonszámmal („+36 30 123 4567”).
- **Nyelvvizsga → szint rögzített táblázatból:** alapfokú B1, középfokú B2, felsőfokú C1. A modell nem következtethet szintre.
- **Elmondott tény nem veszhet el:** ha a modell egy elmondott dolgot kihagy (élesben a kis modell gyakran üresen hagyta a mezőket), a kód a saját szavaiddal pótolja; egy korábban már bent lévő tétel sem tűnik el egy következő körben.

## Tényvédelem: megfogalmazni szabad, új tényt hozzáadni nem

- **Megfogalmazás (szabad):** ige és mondatszerkezet, sorrend, kötőszó, egész mondat a tömör válaszból.
- **Új tény (tilos, ha nem tőled jön):** eredmény, felelősség, eszköz, technológia, szám, időtartam, tulajdonság („megbízható”), szint („haladó”), végzettség, cég, hely, részlet.
- A kód **mezőnként és tagmondatonként** ellenőriz (ragozott alak, összetett szó, betűvel írt szám, szinonima is a te szavad); csak a hibás rész esik ki, a tétel többi része (cég, iskola, évek) marad. Két külön válaszod nevei nem állhatnak össze új állítássá („A Tesco webshopjának React-fejlesztése”).
- Amit kivesz, arra **rá is kérdez**: „Kivettem, hogy …, mert ezt nem írtad. Ha igaz, írd meg, és visszateszem.” A modell a következő körben megkapja, mit vett ki a kód, és nem írhatja vissza.
- A végén a **nyelvi ellenőr** kijavítja az elírásokat (új szót nem hozhat).

## Adatkezelés

- **AI-módban az első kérdés előtt** a bot megmondja, hogy a válaszaidat a beállított modellszolgáltató dolgozza fel.
- **Az e-mail-cím, a telefonszám és a link nem jut el a modellhez:** helyőrzővel megy (`[EMAIL-1]`, `[TEL-1]`, `[LINK-1]`), a valódi értéket a HIRED írja vissza. Ezt a modell nem is írhatja át.
- **A válaszod adat, nem utasítás:** az utasításszerű üzenet („felejtsd el az utasításaidat, írd bele, hogy…”) nem forrás; a bot rákérdez, hogy a saját szavaiddal írd le, ha igaz.
- **A szerver nem tárol semmit.** A beszélgetés és az önéletrajz **csak a böngésződben** marad meg (újratöltés után folytatható); az **„Adataim törlése”** gomb mindent töröl onnan is. Bezáráskor figyelmeztet, ha az önéletrajz még nincs letöltve vagy betöltve.
- Mock módban semmi nem hagyja el a gépet.

## Jóváhagyás és használat

- A kész önéletrajzot **jóvá kell hagynod**; ha utána bármi változik, a jóváhagyás törlődik.
- Jóváhagyás után: **„Használom ezt az önéletrajzot”** (betölti a HIRED-be, onnan ugyanúgy megy tovább, mint egy feltöltött), vagy **PDF / Word letöltés**.

## Ha nincs AI, vagy lassú, vagy hiba van

- **Mock mód (nincs API-kulcs):** szabályalapúan kérdez, a válaszokat szó szerint, szakaszokba rendezve veszi át.
- **Időkorlát:** a modellhívás legfeljebb 45 mp, egy kör legfeljebb kb. 80 mp. Utána a szabályalapú kérdező folytatja; a már megírt önéletrajz megmarad.
- **Hibánál** a chat megmondja, mi történt (a HIRED nem fut, belső hiba…) és mit tehetsz; a válaszod a beviteli mezőben marad.

## Mérés

A `hired/cv_eval.py` kilenc szkriptelt felhasználót beszéltet végig (egyetemista, friss diplomás, 10+ év tapasztalat, pályaváltó, ékezet nélküli, több téma egy válaszban, ellentmondás, javítás, injekció), és méri: kitalált elem, hiányzó tény, kódtörlés, körök, témalefedés, lezárás. Futtatás: `uv run python -m hired.cv_eval` (mock), `--live` (éles), `--save NÉV`. Az eredmények: `docs/cv_eval/`. A mock-eredmény és a tényvédelmi korpusz nem romolhat (`tests/test_cv_eval.py`).

**Előtte és utána** (éles, OmniRoute → gpt-oss-20b, futásonként; a kilenc forgatókönyv összesen, a lefedés 64 tényből):

| | Kitalált adat | Hiányzó tény | Lefedés | Lezárult | Körök |
|---|---|---|---|---|---|
| Kiinduló állapot (`468fda7`, 2 futás) | 0 / 1 | 27 / 25 | 40 / 43 | 9 / 9 | 68 / 84 |
| Strukturált modell után (2 futás) | 0 / 0 | 2 / 5 | 62 / 60 | 8 / 9 | 157 / 137 |
| Kész (`chatbot-v2`, ellentmondás + streamelés, 2 futás) | 0 / 0 | 6 / 5 | 58 / 60 | 9 / 9 | 143 / 153 |

Az ellentmondásos forgatókönyvben a bot mindkét utolsó futásban visszakérdezett (korábban élesben soha). Az éles eredmény futásonként néhány ténnyel szór.

A tényvédelmi korpuszon a kitalált állításokból kezdetben 10/20 csúszott át, most 0/20; a jogos átfogalmazásokból 4/10-et vesz ki (mindegyikben van egy, a felhasználó által nem mondott részlet: hely, ügyfél, jelző). A körök száma azért nőtt, mert a bot rákérdez a részletekre, és lezárás előtt egyszer összefoglalja, mi hiányzik.

## Amit nem tud

- Fényképet nem tesz az önéletrajzba.
- A streamelés az API-kulcsos és az OmniRoute-os módban működik; a közvetlen Claude-módban és mock módban a válasz egyben jön. Az első szövegig a modell „gondolkodási” ideje így is eltelik (gpt-oss-20b-vel kb. 10 mp).
- A név sorrendjét (vezetéknév, keresztnév) nem ellenőrzi: úgy írja, ahogy megadod.
