# A tanári API-kulcs: teendők az előadás előtt

A kulcsot csak közvetlenül az előadás előtt kapjuk meg. Ezért minden előre elő van készítve, a helyszínen kb. 5 perc az egész.

## Előtte (otthon, kulcs nélkül)

- [ ] `uv sync`, és fusson le hiba nélkül a `uv run python -m pytest`. A `tests/test_universal_key.py` és a `tests/test_demo_robustness.py` kamu szolgáltatókkal szimulálja, amibe élesben belefuthatunk: más kulcsformátum, `max_completion_tokens`, rate limit, elfogyott keret, sémát nem ismerő modell, levágott válasz, rossz kulcs, akadozó vagy halott kapcsolat. Emellett minden demó-önéletrajzot minden demóhirdetéssel végigfuttatnak mock és demóbiztosítékos módban is.
- [ ] A demóbiztosíték alapból be van kapcsolva (csak ne legyen `HIRED_FALLBACK=off` a `.env`-ben). Ha a helyszínen egy hívás elbukik, a bemutató akkor is végigmegy, a módjelző pedig jelzi. Ha a szolgáltató elérhetetlen (nincs hálózat, rate limit, rossz kulcs), a HIRED egy percig meg sem próbálja, így nem kell minden lépésnél percekig várni.
- [ ] A mock mód működik (a `HIRED_LLM=mock` sorral). Ez a végső tartalék, ha nincs hálózat.

## A helyszínen (amikor megvan a kulcs)

1. Kérdezzétek meg a tanártól: **melyik szolgáltatóé a kulcs, van-e hozzá cím (base URL), és melyik modellt érdemes használni?** Ha csak a kulcsot adja meg, az is elég.
2. Futtassátok:
   ```powershell
   .\kulcs_beallitas.bat --teljes
   ```
   Ha a tanár címet vagy modellt is adott: `.\kulcs_beallitas.bat --teljes --cim https://…/v1 --modell …`
3. Akkor jó, ha a kiírásban ez szerepel: `MŰKÖDIK: <szolgáltató> · <modell>`, és utána `A teljes folyamat végigfutott.`. Az `I`-re (vagy Enterre) beírja a `.env`-be. Figyeljétek az időket is: ha a teljes futás 4-5 percnél tovább tart, a bemutatón hosszú lesz a csend. Ilyenkor válasszatok gyorsabb modellt (`--modell`, pl. egy „mini”/„flash” változatot), vagy a bemutatón csak az 1-2 kört mutassátok.
4. Ha a HIRED már fut (pl. kipróbáltátok a kivetítőt), zárjátok be a „HIRED” ablakot: a futó szerver nem olvassa újra a `.env`-et. Aztán `start_hired.bat`. A felület jobb felső sarkában a módjelzőn ennek kell állnia: `Élő · <szolgáltató> · <modell>`.

Gyorsabb út, ha nincs idő a teljes próbára: a felületen az **API-kulcs** gomb. Ide bemásolva a HIRED kipróbálja a kulcsot, és azonnal átvált rá, újraindítás nélkül. Ha a bemutató közben elfogy a kulcs kerete, ugyanott a **Mock mód** gombbal lehet folytatni.

## Ha nem megy

| Kiírás | Teendő |
|---|---|
| `a kulcsot nem fogadja el (401)` mindenhol | Rossz a kulcs, vagy egy saját gatewayé: kérjétek el a címet, és adjátok meg `--cim`-mel. |
| `nem érhető el: ConnectError` | Nincs internet, vagy elírtátok a címet. |
| `<modell>: nem megy (404)` | A program magától a következő modellt próbálja. Ha a tanár megmondja a modellt: `--modell`. |
| `A kulcs … érvényes, de most nem sikerült a próba (túl sok kérés…)` | Jó a kulcs, csak a csoport most egyszerre használja. A program már várt és újrapróbált; 1–2 perc múlva futtassátok újra. |
| `Ehhez a címhez nem kérhető le a modelllista` | Kérdezzétek meg a modell nevét, és adjátok meg: `--modell <név>`. |
| `Elfogyott a kulcs kerete` (a felületen) | A kulcs keretét a csoport elhasználta: szóljatok a tanárnak. A demóbiztosíték addig mockkal viszi végig. |
| A teljes futás elakad | Próbáljatok másik modellt (`--modell`), a demóbiztosíték addig mockkal viszi végig. |
| Semmi nem megy | `HIRED_LLM=mock` a `.env`-be. A bemutató így is végigmegy, csak szabályalapú ügynökökkel. |

A kulcs a `.env`-be kerül, a régi beállítás pedig a `.env.bak`-ba. Egyik sincs verziókezelve, ezért a kulcs nem kerülhet fel a GitHubra. Az előadás után érdemes a `HIRED_API_KEY` sort törölni.
