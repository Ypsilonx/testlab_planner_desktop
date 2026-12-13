# Lab Scheduler – Plánovač zkušebny

[![Release](https://img.shields.io/github/v/release/Ypsilonx/testlab_planner_desktop?include_prereleases)](https://github.com/Ypsilonx/testlab_planner_desktop/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/downloads/)
[![PySide6 / Qt 6](https://img.shields.io/badge/GUI-PySide6%20(Qt%206)-41cd52.svg)](https://doc.qt.io/qtforpython-6/)
[![Platform: Windows](https://img.shields.io/badge/platform-Windows-0078d6.svg)](#spuštění-ze-zdrojáků)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)

Desktopová aplikace pro plánování testů a rezervace zkušebních zařízení. Nahrazuje sdílený Excel: Ganttův diagram, kontrola kapacit, historie změn a souběžná práce více uživatelů nad sdílenou síťovou složkou, bez serveru a bez internetu.

Stav: ve vývoji – funkční prototyp (editace, souběžná práce, nedostupnost zařízení, rozvrh dne po hodinách, statistiky, TV režim, rozhraní CZ / EN / DE); před pilotem.

![Plán zkušebny – Gantt rezervací po dnech](docs/img/plan.png)

## Funkce

- **Ganttův plán** zařízení po dnech: test s více rezervacemi (různá zařízení a účely), tažení, změna délky,
  kontrola kapacity (sloty) a přetížení, svátky a víkendy, karta s detaily po najetí myší.
- **Souběžná práce ~20 lidí bez serveru:** data jako JSON soubory ve sdílené složce (SMB), atomický zápis,
  zámky, verze a slučování souběžných změn, audit log, Ctrl+Z / Ctrl+Y; při výpadku sítě režim offline.
- **Nedostupnost zařízení** (dovolená, kalibrace, servis) a stavy zařízení (porucha, údržba).
- **Rozvrh dne po čtvrthodinách** pro vybraná zařízení (např. měřicí pracoviště s krátkými měřeními).
- **Statistiky** za období (vytížení, provoz zařízení, testy) s exportem do Excelu a PDF.
- **TV režim** – kiosk pro televizi ve zkušebně, jen pro čtení, automatické obnovování.
- **Rozhraní česky, anglicky a německy**, svátky podle země laboratoře (CZ, DE, SK).

## Ukázky

**Rozvrh dne** – měřicí pracoviště po čtvrthodinách; nahoře nerozvržená měření, vpravo detaily vybraného testu:

![Rozvrh dne – měřicí pracoviště po čtvrthodinách s panelem detailů](docs/img/rozvrh-dne.png)

**Dialog testu** – jeden test s více rezervacemi zařízení, upozornění na přetížení a nedostupnost, komentáře:

![Dialog testu s rezervacemi více zařízení](docs/img/dialog.png)

<table>
<tr>
<td width="50%"><b>TV režim</b> – kiosk pro televizi ve zkušebně, velké písmo, jen pro čtení</td>
<td width="50%"><b>Statistiky</b> – období, zařízení a projekty; export do Excelu a PDF<br><br>
<b>Nastavení</b> – zařízení, projekty, stavy, osoby, nedostupnosti, země laboratoře</td>
</tr>
<tr>
<td valign="top"><img src="docs/img/tv.png" alt="TV režim"></td>
<td valign="top"><img src="docs/img/stats.png" alt="Statistiky"><br><br><img src="docs/img/settings.png" alt="Nastavení – zařízení"></td>
</tr>
</table>

## Instalace pro uživatele

Hotový balíček (`.exe` na sdíleném disku) zatím není – vznikne ve fázi pilotu a bude ke stažení
v [Releases](https://github.com/Ypsilonx/testlab_planner_desktop/releases). Do té doby se aplikace spouští
ze zdrojáků (viz níže). Uživatelé potřebují jen přístup ke sdílené datové složce; internet za běhu není potřeba.

Verze se číslují podle [SemVer](https://semver.org/lang/cs/), přehled změn je v [CHANGELOG.md](CHANGELOG.md).

## Spuštění ze zdrojáků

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
- [Test a rezervace](docs/specs/test-a-rezervace.md) – test s více rezervacemi, osoby, účely
- [Nedostupnost zařízení](docs/specs/nedostupnost.md) – dovolená, kalibrace, servis
- [Rozvrh dne](docs/specs/hodinovy-rezim.md) – hodinový režim vybraných zařízení
- [Statistiky](docs/specs/statistiky.md) – kategorie dnů, vytížení, export
- [Vícejazyčnost](docs/specs/vicejazycnost.md) – jazyky, překlady, svátky podle země
- [Architektura](docs/architecture.md) – tok dat, záruky při souběhu a výpadcích, laditelné parametry
- Vzhled (rozměry, písma, barvy) se ladí v `src/lab_scheduler/config.py`

## Licence

[MIT](LICENSE). Použité knihovny mají vlastní licence:
[PySide6 / Qt for Python](https://doc.qt.io/qtforpython-6/licenses.html) (LGPLv3, dynamicky linkované),
[openpyxl](https://foss.heptapod.net/openpyxl/openpyxl) (MIT), [holidays](https://github.com/vacanza/holidays) (MIT).
