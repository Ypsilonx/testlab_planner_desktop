# Vícejazyčnost (CZ / EN / DE) a svátky podle země laboratoře

## Cíl

Aplikaci můžou používat i kolegové v Německu a jinde: každý si zvolí jazyk rozhraní (čeština, angličtina,
němčina) a každá laboratoř (= datová složka) má svou zemi, podle které se zvýrazňují svátky a počítají
pracovní dny ve statistikách.

**Hotovo, když:** po přepnutí jazyka a restartu jsou všechny statické texty (lišta, dialogy, hlášky, menu,
karta, legenda, nápověda, hlavičky exportu Excel/PDF, standardní tlačítka Qt) v EN / DE, datum v hlavičce
a kartách odpovídá jazyku; v Nastavení jde zvolit zemi (a u DE spolkovou zemi) nebo „bez svátků“ a Gantt
i statistiky to respektují. Data zadaná uživateli (zařízení, projekty, druhy, stavy, poznámky) zůstanou, jak jsou.

## Klíčová rozhodnutí

| Rozhodnutí | Volba | Trade-off |
|---|---|---|
| Mechanismus | **Python `gettext`** + soubory `locale/<jazyk>/LC_MESSAGES/lab_scheduler.po` (potvrzeno, varianta A) | jeden systém pro Qt i moduly bez Qt (`models`, `stats`); `.po` upraví kdokoli v Poeditu |
| Zdrojový jazyk textů (`msgid`) | **čeština** – texty v kódu zůstanou, jen se obalí `_("…")` | méně přepisování a kód zůstane čitelný; překladatel do EN/DE vidí český originál (Poedit to zvládá) |
| Volba jazyka | per uživatel: menu „Jazyk“ v liště (CZ / EN / DE), uloženo lokálně (`QSettings`); výchozí podle jazyka Windows, jinak angličtina | **projeví se po restartu** – přepnutí za běhu by znamenalo přestavět všechna okna (mnohem víc kódu, minimum užitku) |
| Standardní texty Qt | načíst `qtbase_<jazyk>.qm` přes `QTranslator` (jsou součástí PySide6) | tlačítka „OK / Cancel“, dialog Uložit jako, kalendář bez vlastní práce |
| Datum a čísla | formát podle jazyka: CZ `13.12.2026`, DE `13.12.2026`, EN `13 Dec 2026` / krátce `13 Dec`; názvy dnů a měsíců v hlavičce Ganttu z překladu; týden CZ a DE „KW“ (jako dosud), EN „W“ | jedna funkce `i18n.fmt_date(d, short)`; procenta v PDF s čárkou jen v CZ/DE |
| Data uživatelů | **nepřekládají se** (potvrzeno). Výchozí číselníky (stavy provozu, účely, druhy nedostupnosti) se při prvním založení laboratoře vytvoří v jazyce toho, kdo ji zakládá | po založení jsou to data – český název u německé laboratoře se přejmenuje v Nastavení |
| Země laboratoře | nový sdílený konfigurační soubor `config/lab.json`: `country` (např. `CZ`, `DE`, `AT`, `""` = bez svátků) a `subdivision` (u DE spolková země, např. `BY`) – v Nastavení nová záložka „Laboratoř“ | patří k datům, ne k uživateli: všichni v jedné laboratoři vidí stejné svátky; výchozí `CZ` (stávající data beze změny) |
| Zdroj svátků | knihovna **`holidays`** (čistý Python, data přibalená, bez internetu; DE včetně spolkových zemí, názvy svátků lokalizované) místo vlastního `holidays.py` | nová závislost (~1 MB); vlastní výpočet pro desítky zemí a 16 spolkových zemí by byl chybový |
| Kontrola úplnosti | test: každý `_("…")` v kódu má překlad v `en` i `de` `.po` (žádný prázdný `msgstr`) | chybějící překlad se pozná v testech, ne u kolegy v Německu |

## Struktura

```
i18n.py                    # bez Qt: setup(lang), _(), ngettext, fmt_date, weekday/month názvy, dostupné jazyky
holidays.py                # přepsáno: HolidayCalendar(country, subdivision) nad knihovnou holidays; name(day), is_holiday(day)
models.py                  # LabConfig(country="CZ", subdivision=""); popisky polí přes _()
storage.py                 # CONFIGS["lab"]
locale/{en,de}/LC_MESSAGES/lab_scheduler.po (+ .mo z nástroje)
tools/translate.py         # extract (Babel → .pot, merge do .po), compile (.po → .mo)
main.py                    # jazyk z QSettings / Windows → i18n.setup + QTranslator(qtbase)
ui/*                       # obalení textů _(); ui/admin_dialog.py + záložka „Laboratoř“; menu „Jazyk“
stats.py, stats_excel.py, ui/stats_pdf.py, ui/help_dialog.py   # texty a formáty přes i18n
tests/test_i18n.py         # úplnost překladů, fmt_date, svátky DE (BY) vs. CZ, „bez svátků“
```

## Body napojení

- **gettext:** `gettext.translation("lab_scheduler", localedir, languages=[lang], fallback=True)`; pro češtinu
  žádný katalog (msgid = text). Texty v konstantách na úrovni modulu (např. `TEST_FIELD_LABELS`) se vyhodnotí
  při importu → `i18n.setup()` musí proběhnout **před importem** UI modulů (v `main.py` hned na začátku), nebo
  konstanty převést na funkce. Pozor na f-stringy: `_(f"…{x}")` nejde přeložit → `_("… {x}").format(x=…)`.
- **Babel (jen dev):** `pybabel extract -k _ -k ngettext:1,2` → `.pot`, `pybabel update`, `pybabel compile`.
  Na Windows bez `xgettext`. `.mo` se generuje nástrojem (gitignore), aplikace bez `.mo` spadne na češtinu.
- **QTranslator:** `QLibraryInfo.path(TranslationsPath)` + `qtbase_de.qm`; v `pyside6-essentials` ověřit, že
  překlady Qt jsou přibalené (jinak standardní tlačítka zůstanou anglicky – přijatelné).
- **holidays:** `holidays.country_holidays("DE", subdiv="BY", years=…, language="de")`; neznámá země / subdivize
  → výjimka při uložení v Nastavení (hranice systému), ne za běhu. PyInstaller (fáze 4): přibalit data knihovny
  (`--collect-data holidays`).

## Rozhodnuto

- Nabídka zemí: **CZ, DE (se spolkovou zemí), SK** + „bez svátků“; další jde kdykoli doplnit.
- Překlady EN/DE připravím já; němčinu před nasazením zkontroluje německý kolega (soubor `locale/de/…/lab_scheduler.po`).
