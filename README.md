# Lab Scheduler – Plánovač zkušebny

Desktopová aplikace pro plánování testů a rezervace zkušebních zařízení. Nahrazuje sdílený Excel: Ganttův diagram, kontrola kapacit, historie změn a souběžná práce více uživatelů nad sdílenou síťovou složkou, bez serveru a bez internetu.

Stav: ve vývoji – funkční prototyp (editace, souběžná práce, nedostupnost zařízení, statistiky, TV režim, rozhraní CZ / EN / DE); před pilotem.

## Spuštění (vývoj)

Požadavky: [uv](https://docs.astral.sh/uv/), Windows.

```powershell
uv sync                                         # stáhne Python 3.12 a závislosti
uv run python tools/translate.py compile        # překlady EN/DE (.po → .mo), jinak je rozhraní česky
uv run python tools/make_sample_data.py         # ukázková data do .devdata/
uv run lab-scheduler --data-dir .devdata        # spuštění
uv run lab-scheduler --data-dir .devdata --tv-mode   # kiosk režim pro TV
uv run lab-scheduler --data-dir .devdata --lang de   # jazyk jen pro toto spuštění (cs / en / de)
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
| TV režim (celá obrazovka, velké písmo, jen pro čtení) | `F11`; posun plánu tažením myší kdekoli; víc / méně dní tlačítky `−` / `+` vlevo nahoře nebo `Ctrl` + kolečko |
| Detail testu | najetí myší na blok |
| Nový test / rezervace | `Ctrl+N`, dvojklik nebo tažení přes prázdné dny v řádku zařízení |
| Úprava testu | dvojklik na blok |
| Stav provozu, životní cyklus, složka s daty, zrušení | pravé tlačítko na bloku |
| Přesun / změna délky | tažení bloku / jeho okraje (`Esc` zruší) |
| Zpět / Znovu (vlastní úpravy této relace) | `Ctrl+Z` / `Ctrl+Y` |
| Rozvrh dne po čtvrthodinách (zařízení s volbou „Po hodinách“, např. měřicí pracoviště) | tlačítko „⏱ Rozvrh dne“ v kartě zařízení; čas přidělit tažením z pruhu „Nerozvrženo“, posun / délka tažením, nový test tažením nebo dvojklikem do prázdna; `Esc` / „← Plán“ zpět |
| Legenda | `F2` (připnout), najetí na pravý okraj (náhled) |
| Nedostupnost zařízení (dovolená, kalibrace, servis …) | tažení přes víc řádků, `Shift` + tažení v jednom řádku, pravé tlačítko na zařízení; úprava / smazání pravým tlačítkem na podbarveném dni |
| Zařízení, projekty, stavy, účely, osoby, druhy nedostupnosti | tlačítko „Nastavení…“, dvojklik na zařízení; stav zařízení i pravým tlačítkem na jeho názvu |
| Statistiky za období do Excelu / PDF (testy, čísla testů, provoz a vytížení zařízení, nedostupnosti) | tlačítko „Statistiky…“ |
| Nápověda (ovládání, zkratky, barvy, rozvrh dne, TV, význam statistik) | `F1` |

## Jazyk a svátky

- **Jazyk rozhraní** (čeština, angličtina, němčina) si volí každý sám: tlačítko „Jazyk“ na konci lišty, projeví se
  po restartu. Výchozí podle jazyka Windows, jinak angličtina. Data zadaná uživateli se nepřekládají.
- **Země laboratoře** (Nastavení → Laboratoř): CZ, DE (se spolkovou zemí), SK nebo bez svátků. Platí pro všechny
  uživatele datové složky – svátky v plánu a pracovní dny ve statistikách.
- **Úprava překladu:** soubor `src/lab_scheduler/locale/<en|de>/LC_MESSAGES/lab_scheduler.po` otevřít
  v [Poeditu](https://poedit.net/) (nebo textovém editoru), upravit a spustit `uv run python tools/translate.py compile`.
  Po změně textů v kódu: `uv run python tools/translate.py extract` (doplní nové texty do `.po`; test hlídá, že nic nechybí).

## Dokumentace

- [Specifikace](docs/specs/lab-scheduler.md) – požadavky, datový model, milníky, otevřené otázky
- [Statistiky](docs/specs/statistiky.md) – kategorie dnů, vytížení, export
- [Vícejazyčnost](docs/specs/vicejazycnost.md) – jazyky, překlady, svátky podle země
- [Architektura](docs/architecture.md) – tok dat, záruky při souběhu a výpadcích, laditelné parametry
- Vzhled (rozměry, písma, barvy) se ladí v `src/lab_scheduler/config.py`
