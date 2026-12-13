# Lab Scheduler – Plánovač zkušebny

Desktopová aplikace pro plánování testů a rezervace zkušebních zařízení. Nahrazuje sdílený Excel: Ganttův diagram, kontrola kapacit, historie změn a souběžná práce více uživatelů nad sdílenou síťovou složkou, bez serveru a bez internetu.

Stav: ve vývoji – funkční prototyp (editace, souběžná práce, nedostupnost zařízení, statistiky, TV režim); před pilotem.

## Spuštění (vývoj)

Požadavky: [uv](https://docs.astral.sh/uv/), Windows.

```powershell
uv sync                                         # stáhne Python 3.12 a závislosti
uv run python tools/make_sample_data.py         # ukázková data do .devdata/
uv run lab-scheduler --data-dir .devdata        # spuštění
uv run lab-scheduler --data-dir .devdata --tv-mode   # kiosk režim pro TV
uv run pytest                                   # testy
```

Bez `--data-dir` se cesta ke sdílené složce bere z `%APPDATA%\LabScheduler\settings.json`:

```json
{ "data_dir": "\\\\server\\lab_planovac" }
```

## Ovládání

| Akce | Ovládání |
|---|---|
| Posun v čase | vodorovný posuvník, `Shift` + kolečko |
| Zoom časové osy | `Ctrl` + kolečko, `Ctrl` + `+` / `-` |
| Skok na dnešek | `Home` |
| Načíst data hned (jinak se kontroluje každých 5 s; čas poslední kontroly ve stavovém řádku) | `F5` |
| TV režim (celá obrazovka, velké písmo, jen pro čtení) | `F11`; posun plánu tažením myší kdekoli |
| Detail testu | najetí myší na blok |
| Nový test / rezervace | `Ctrl+N`, dvojklik nebo tažení přes prázdné dny v řádku zařízení |
| Úprava testu | dvojklik na blok |
| Stav provozu, životní cyklus, složka s daty, zrušení | pravé tlačítko na bloku |
| Přesun / změna délky | tažení bloku / jeho okraje (`Esc` zruší) |
| Zpět / Znovu (vlastní úpravy této relace) | `Ctrl+Z` / `Ctrl+Y` |
| Legenda | `F2` (připnout), najetí na pravý okraj (náhled) |
| Nedostupnost zařízení (dovolená, kalibrace, servis …) | tažení přes víc řádků, `Shift` + tažení v jednom řádku, pravé tlačítko na zařízení; úprava / smazání pravým tlačítkem na podbarveném dni |
| Zařízení, projekty, stavy, účely, osoby, druhy nedostupnosti | tlačítko „Nastavení…“, dvojklik na zařízení; stav zařízení i pravým tlačítkem na jeho názvu |
| Statistiky za období do Excelu / PDF (testy, čísla testů, provoz a vytížení zařízení, nedostupnosti) | tlačítko „Statistiky…“ |
| Nápověda (ovládání, zkratky, barvy, význam statistik) | `F1` |

## Dokumentace

- [Specifikace](docs/specs/lab-scheduler.md) – požadavky, datový model, milníky, otevřené otázky
- [Statistiky](docs/specs/statistiky.md) – kategorie dnů, vytížení, export
- [Architektura](docs/architecture.md) – tok dat, záruky při souběhu a výpadcích, laditelné parametry
- Vzhled (rozměry, písma, barvy) se ladí v `src/lab_scheduler/config.py`
