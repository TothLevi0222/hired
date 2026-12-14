# HIRED – működési jegyzet

_Készült: 2026-12-02, a `nyelvi-ellenor` ág alapján (azonos a `main`-nel, `1145126`)._

Ez a jegyzet három kérdésre válaszol: mi van most, hogyan működik, és hol kellene másképp működnie. A részletes leírás a [README](../README.md)-ben, a változások a [VALTOZASNAPLO](VALTOZASNAPLO.md)-ban vannak.

---

## 1. Mi működik most, és hogyan

### Fő folyamat: jelentkezési anyag egy hirdetéshez

`hired/orchestrator.py` → `apply()`

1. **Hirdetéselemző** (`agents/analyzer.py`): kötelező és előnyt jelentő követelmények, kulcsszavak, szint, nyelv.
2. **Illesztő** (`agents/matcher.py`): illesztési tábla (bizonyíték / részleges / hiányzik).
3. **Hurok**, legfeljebb `HIRED_MAX_ROUNDS` (3) kör, +1 javító kör, ha valami kapcsolódó kimaradt:
   - **Író** (`agents/writer.py`): igazított önéletrajz és levél.
   - **Tényellenőr** (`agents/fact_checker.py`) és **HR-kritikus** (`agents/critic.py`) **egyszerre** fut. A kritikus a tényellenőrzés **előtti** tervezetet pontozza.
   - Kódszintű őr: kitalált elérhetőség, kitalált (legalább kétjegyű) szám, hiányzó követelmény kifejezései, szó nélkül kihagyott eredeti sorok (fordításnál: hiányzó szám, elérhetőség, technológianév).
   - Megállás: összpontszám ≥ `HIRED_TARGET_SCORE` (8) **és** nincs kimaradt kapcsolódó elem **és** nincs teendő a levéllel.
4. A **legjobb** kör marad, nem az utolsó. Azonos nyelvnél: a levél teendői, a pontszám, végül a hiányzó sorok száma; fordításnál: elsősorban a legkevesebb hiány, másodsorban a pontszám.
5. **Záró tényellenőrzés** (időkorlát: `HIRED_FINAL_CHECK_TIMEOUT`, 120 mp; ha lejár, csak a kódszintű őr fut).
6. A még hiányzó eredeti sorokat **a kód szó szerint visszaírja** (csak azonos nyelvnél).
7. **Nyelvi ellenőr** (`agents/proofreader.py`, időkorlát 90 mp), utána még egyszer a kódszintű őr.
8. **Végső pontozás:** a kritikus a végleges anyagot is pontozza (időkorlát: `HIRED_FINAL_CHECK_TIMEOUT`); ez a `final_score`. Ha kimarad, a legjobb kör pontszáma marad.

Az összpontszámot a kód számolja a szempontok átlagából (`critic.overall_score`), nem a modell.

### Hirdetések felderítése

- **Értesítő e-mailekből** (`discover`): demó-postafiók (`data/demo/inbox/`) vagy saját postafiók IMAP-on, csak olvasásra (`sources.py`). Gyors pontozás után a legjobb `HIRED_TOP_N` (5).
- **Weboldalakról** (`discover_web`, `agents/browser_scout.py`, `browser.py`): Profession.hu-keresés szűrőkkel (megye, település, munkavégzés, óraszám) vagy tetszőleges karrieroldal. A modell csak sorszámmal hivatkozhat létező linkre. SSRF-védelem, robots.txt, LinkedIn kizárva.

### Önéletrajz

- **Feltöltés** (`cv_parser.py`): PDF (kéthasábos is), Word, Markdown → Markdown, adatvesztés nélkül. Éles módban a modell rendezi (`agents/cv_formatter.py`), de csak akkor fogadjuk el, ha soronként szó szerint egyezik a forrással.
- **Interjú-chatbot** (`agents/cv_interviewer.py`, `POST /api/cv/chat`): témánként kikérdez, élő előnézetet ad, és a kód minden körben ellenőrzi, hogy minden adat a válaszokból jön-e. A kész önéletrajzot jóvá kell hagyni.

### Interjúfigyelő

`interviews.py`, `agents/interview_finder.py`: 15 percenként átnézi a saját postafiókot, a felismert interjúkat naptárba teszi (.ics feed, Google Naptár-link). Csak kifejezett hozzájárulás után olvas. Az időpontot vagy .ics-ből, vagy szó szerinti idézetből veszi, és a kód ellenőrzi.

### Modellréteg

`llm.py`, `providers.py`, `config.py`. Négy mód, ebben a sorrendben választódik: **api** (`HIRED_API_KEY`, bármely OpenAI-kompatibilis szolgáltató) → **omniroute** → **claude** (`ANTHROPIC_API_KEY`) → **mock** (szabályalapú, `mock_llm.py`).

- **Demóbiztosíték** (alapból be): ha egy éles hívás végleg elbukik, az ügynök mockkal fut tovább, és a felület narancssárgán jelzi.
- `HIRED_API_MODEL_FAST` (api mód) és `HIRED_MODEL_FAST` (Claude-mód): gyors modell a mellékes lépésekre.

### Felület és szerver

- `server.py`: FastAPI, élő eseményfolyam (SSE), csak 127.0.0.1-en, Host-ellenőrzéssel. 23 végpont.
- `web/`: sima HTML/CSS/JS, build nélkül. Világos és sötét mód, oldalsáv a lépésekkel.
- Letöltés: Word (.docx), PDF (nyomtatási nézetből), Markdown.

### Tesztek és mérés

- `uv run python -m pytest`: 384 teszt, hálózat és kulcs nélkül; 2026-12-02-én, a 2. rész javításai után mind átment (35 mp).
- `uv run python -m hired.evaluate --injekcio`: 60 mock futás és 3 promptinjekciós támadás (`--elo`: éles modellel).

---

## 2. Hol tér el a működés attól, aminek lennie kellene

A sorrend nagyjából a fontosság sorrendje.

### 2.1 A kiírt végső pontszám nem a végleges anyagra vonatkozik – megvalósult (2026-12-02)

**Most:** a kritikus a kör tényellenőrzés előtti tervezetét pontozza (a párhuzamosítás miatt). Utána még jöhet a tényellenőr törlése, a záró ellenőrzés, a kódszintű visszaírás és a nyelvi ellenőr. A felület végső pontszáma (`final_score`) tehát egy korábbi változatra szól. Ha a tényellenőr egy kitalált, de jól hangzó sort töröl, a pontszám túl magas lehet.

**Kellene:** vagy a végleges anyagot is pontozza egy utolsó kritikushívás (+1 hívás), vagy a felület mondja ki, hogy a pontszám a tényellenőrzés előtti tervezetre vonatkozik.

**Megvalósult (2026-12-02):** a nyelvi ellenőr és a záró kódszintű őr után egy kritikushívás pontozza a végleges anyagot (időkorlát: `HIRED_FINAL_CHECK_TIMEOUT`), ez a `final_score`. Új esemény: `final_review`; a felület pontszámköre és a „Kész” sor ezt mutatja, a körök kártyái maradnak. Ha a hívás lejár vagy hibázik, a legjobb kör pontszáma marad, és a felület kiírja, hogy a végső pontozás kimaradt. A `result` eseményben új mezők: `best_round_score`, `final_review_skipped`.

### 2.2 A „legjobb kör” választása a hiányt a pontszám elé teszi, pedig a hiányt a kód a végén pótolja – megvalósult (2026-12-02)

**Most:** az a kör nyer, amelyikből a legkevesebb kapcsolódó elem hiányzik, és csak utána számít a pontszám. A hiányzó sorokat viszont a 6. lépés úgyis visszaírja (azonos nyelvnél).

**Kellene:** azonos nyelvnél érdemes lehet a pontszámot előre venni, mert a hiány úgyis pótlódik. Fordításnál (ahol nincs visszaírás) maradhat a mostani sorrend.

**Megvalósult (2026-12-02):** azonos nyelvnél a kulcs (levélteendők, −pontszám, hiányzó sorok), fordításnál marad (hiány + levélteendők, −pontszám) (`orchestrator._round_key`). A megállási feltétel nem változott.

### 2.3 Fordításnál (más nyelvű hirdetés) gyengébb a védelem – megvalósult (2026-12-02)

**Most:** ha a hirdetés más nyelvű, mint az önéletrajz, a soronkénti visszakeresés és a kódszintű visszaírás kimarad, csak a tényellenőr modellje véd. A felület „még hiányzik”-ként mutatja a hiányt.

**Kellene:** legalább a nyelvfüggetlen elemek (számok, dátumok, elérhetőségek, technológianevek) kódszintű visszakeresése fordításnál is.

**Megvalósult (2026-12-02):** fordításnál a kód visszakeresi az eredeti sorok nyelvfüggetlen elemeit: számok és évszámok (a hónap, nap írásmódja nem számít, az ezres tagolás sem), e-mail-cím, telefonszám, link, technológianév (`fact_checker.dropped_in_translation`). Ami hiányzik és nem elfogadott kihagyás, az a `must_restore` listán megy az írónak a következő körben; ha a végén is hiányzik, a felület „még hiányzik”-ként mutatja. Eredeti nyelvű sort a kód nem ír vissza. A másik irány: a kódszintű őr eddig csak az új elérhetőséget nézte, most az új, legalább kétjegyű számot is (minden nyelven; az egyjegyű számot és az időtartamot, pl. „8 év”, továbbra is a modell nézi). A szöveges tartalom (pl. egy hobbi) fordításnál továbbra is a tényellenőr modelljén múlik.

### 2.4 A tervdokumentum elavult – megvalósult (2026-12-02)

A `HIRED_tervdokumentum.md` (és a PDF) a november 24-i állapotot írja le:

| Terv | Most |
|---|---|
| 6 ügynök + karmester | 10 ügynök: + böngészőügynök, nyelvi ellenőr, önéletrajz-interjú, interjúfigyelő (és a formázó) |
| 177 teszt | 384 teszt |
| „Nem tárol” | az interjúfigyelő hozzájárulással helyben tárol (`data/local/interjuk.json`) |
| Ütemterv nov. 30-ig | a demónap lezajlott |

**Kellene:** dönteni, hogy a tervdokumentum leadott (befagyasztott) anyag marad, vagy frissül. Ha befagyasztott, egy sor a tetején jelezze.

**Megvalósult (2026-12-02):** befagyasztott marad; a `HIRED_tervdokumentum.md` címe alatt egy sor jelzi, hogy a november 24-i, leadott állapotot írja, és a jelenlegi működés a README-ben és ebben a jegyzetben van. A PDF változatlan.

### 2.5 A README néhány része a demónap előtti állapotot írja

- „Az éles (claude) mód kódja megvan, de … még nem volt kipróbálva”: ellenőrizni kell, igaz-e még.
- „Egy teljes futás akár 11 modellhívás”: a nyelvi ellenőrrel, a záró ellenőrzéssel és a javító körrel több is lehet (elemzés, illesztés, körönként 3, záró ellenőrzés, nyelvi ellenőr). Ki kellene mérni.
- „Javasolt munkamegosztás (3 fő)”: a leadás után már nem aktuális. **Megvalósult (2026-12-13):** a rész kikerült a README-ből.

A README tényadatait a dokumentáló munkamenet tartja karban, ezért ezt neki jeleztem.

### 2.6 `HIRED_API_MODEL_FAST` csak api módban hat – megvalósult (2026-12-02)

**Most:** OmniRoute- és Claude-módban nincs hatása (ott a gateway, illetve a `HIRED_MODEL` dönt).

**Kellene:** Claude-módban egy `HIRED_MODEL_FAST` (pl. Haiku) ugyanígy gyorsíthatná a mellékes lépéseket. Csak akkor érdemes, ha a Claude-módot használjátok.

**Megvalósult (2026-12-02):** új változó: `HIRED_MODEL_FAST`. Claude-módban az `effort="low"` lépések ezt használják, ugyanúgy, mint api módban a `HIRED_API_MODEL_FAST`; üresen nincs változás. Ha a modell nem létezik, a hibaüzenet a megfelelő változót (`HIRED_MODEL` vagy `HIRED_MODEL_FAST`) nevezi meg. Benne van a `.env.example`-ben és a README „Gyorsítás” bekezdésében.

### 2.7 Ismert, szándékos korlátok (nem hibák, de jó tudni)

- Szkennelt (képként mentett) PDF-et nem olvas: nincs OCR.
- A böngészőügynök mock módban csak URL-minta alapján ismeri fel a hirdetéseket; egyedi karrieroldalakon az éles mód kell.
- A LinkedIn-értesítőből csak cím, cég és link jön: a hirdetés szövegét be kell másolni.
- DNS-rebinding: kis maradék kockázat a cím ellenőrzése és a kapcsolat között (lásd az auditot).
- Közvetlen Google Naptár-írás nincs (felhasználónként saját OAuth-alkalmazás kellene).

---

## 3. Repó-állapot

- A `nyelvi-ellenor` ág azonos a `main`-nel, és fel van töltve (`origin/nyelvi-ellenor`). A nyelvi ellenőr már a `main`-ben van, az ág lezárható.
- Van még egy `tesztelesi-javitasok` ág.
- Nem követett fájl: `HIRED_demonap.pptx`. A demónapi anyagok szándékosan nincsenek a repóban (`ca66d58`), ezt is a `.gitignore`-ba lehetne tenni. **Megvalósult (2026-12-02):** a `HIRED_demonap.pptx` a `.gitignore`-ban van.
