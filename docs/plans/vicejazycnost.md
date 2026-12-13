# Plán: vícejazyčnost (CZ / EN / DE) a svátky podle země laboratoře

Spec: `docs/specs/vicejazycnost.md`. Po každém tasku zastávka. Pravidlo pro všechny tasky: každý nově obalený
text dostane v tomtéž tasku překlad EN i DE (test úplnosti musí projít), ověření screenshotem v EN a DE.

## T1 – Základ: `i18n`, nástroj, volba jazyka (vzor na hlavním okně)

- `pyproject.toml`: dev závislost `babel`; `.gitignore`: `*.mo`.
- `i18n.py` (bez Qt): `LANGUAGES = {"cs": "Čeština", "en": "English", "de": "Deutsch"}`, `setup(lang)`, `current()`,
  `_(text)`, `ngettext(s, p, n)`, `fmt_date(d, style="long"|"short"|"weekday")`, `week_label(n)`, `month_name(m)`,
  `fmt_percent(x)`; bez `setup` = čeština (testy beze změny).
- `tools/translate.py`: `extract` (pybabel extract → `locale/lab_scheduler.pot` → update `en`/`de` `.po`), `compile` (→ `.mo`).
- `main.py`: jazyk z `QSettings` / jazyka Windows → `i18n.setup` **před importem UI** (import `MainWindow` uvnitř
  `main()`), `QTranslator` s `qtbase_<lang>.qm`.
- `ui/main_window.py`: texty lišty, stavového řádku a hlášek přes `_()`; menu „Jazyk“ (zaškrtnutý aktuální, změna
  → uložit do `QSettings` + hláška „projeví se po restartu“).
- `tests/test_i18n.py`: úplnost `.po` (každý msgid z `.pot` má neprázdný msgstr v en/de), `fmt_date` pro 3 jazyky.
- Ověřit: start s `en` a `de` → screenshot lišty a stavového řádku; standardní tlačítka Qt (dialog „Smazat?“) přeložena.

## T2 – Země laboratoře a svátky

- `pyproject.toml`: závislost `holidays`.
- `models.py`: `LabConfig(version=0, country="CZ", subdivision="")`; `storage.py`: `CONFIGS["lab"]` (výchozí CZ → stávající data beze změny).
- `holidays.py` přepsat: `HolidayCalendar(country, subdivision)` s `name(day) -> str | None` (jazyk z `i18n.current()`),
  `is_holiday(day)`; `""` = bez svátků; `COUNTRIES = {"CZ", "DE", "SK"}` + `subdivisions("DE")`.
- Napojit: `ui/gantt_view.py` (podbarvení, hlavička, tooltip) a `stats.is_working_day` dostanou kalendář ze snapshotu
  (`Snapshot.lab`); `ui/legend.py` beze změny chování.
- `ui/admin_dialog.py`: záložka „Laboratoř“ – země (CZ / DE / SK / bez svátků), u DE spolková země; ukládá přes `ConfigSaver`.
- Ověřit: `tests/test_holidays.py` (CZ Štědrý den, DE-BY Tři králové, DE-BE ne, SK, bez svátků), stávající testy
  statistik beze změny; screenshot Ganttu s DE-BY kolem 6. 1.

## T3 – Plán a jeho okolí

- Obalit texty: `ui/gantt_view.py` (dny/měsíce/týden přes `i18n`, tooltipy, výběr), `legend.py`, `popup_card.py`,
  `block_info.py`, `block_menu.py`, `block_style.py` (jen popisky), `side_panel.py`, `history.py`, `save_errors.py`,
  `explorer.py`, `data_service.py` (zprávy chyb pro UI); datumy přes `fmt_date`.
- Ověřit: screenshot desktop + TV v EN a DE (hlavička, karta, legenda, kontextové menu).

## T4 – Dialogy

- `ui/test_dialog.py`, `reservation_table.py`, `test_picker.py`, `combos.py`, `admin_dialog.py`, `config_lists.py`,
  `downtime_dialog.py`, `downtime_list.py`.
- `models.py`: `TEST_FIELD_LABELS`, `RESERVATION_FIELD_LABELS`, `RESERVATION_STATUS_LABELS`, výchozí číselníky
  (`DEFAULT_*` – názvy přes `_()`, vytvoří se v jazyce zakladatele); `editing.py` / `downtime.py` – texty chyb a upozornění.
- Ověřit: screenshot dialogu testu, Nastavení a nedostupnosti v DE; testy `editing` beze změny (čeština).

## T5 – Statistiky a nápověda

- `stats.py` (názvy listů, hlavičky, kategorie dnů – `DayKind` hodnoty přes funkci popisku), `stats_excel.py`,
  `ui/stats_pdf.py` (procenta a data podle jazyka), `ui/stats_dialog.py`, `ui/help_dialog.py` (HTML bloky celé jako
  jeden překládaný text).
- Ověřit: export Excel + PDF v EN a DE, nápověda F1 v DE; testy statistik beze změny.

## T6 – Dokončení

- Projít celé UI v EN a DE (screenshoty všech oken), doladit délky textů (němčina bývá o 30 % delší → lišta, sloupce).
- Dokumentace: README (jazyk, země laboratoře, jak upravit překlad v Poeditu + `uv run python tools/translate.py compile`),
  `CLAUDE.md` (pravidlo: nové texty jen přes `_()`, f-string uvnitř `_()` ne; po změně textů `tools/translate.py extract`),
  `docs/architecture.md`, spec kap. 6, STATUS; plán smazat. Předat `de` `.po` ke kontrole německému kolegovi.

## Body napojení

- **gettext:** `gettext.translation("lab_scheduler", localedir=<balíček>/locale, languages=[lang], fallback=True)`;
  `.mo` musí ležet v balíčku (`src/lab_scheduler/locale/…`), aby ho našel i build. Konstanty na úrovni modulu
  se překládají při importu → `setup()` před importem UI; v testech bez `setup` platí čeština.
  `_(f"…")` nefunguje (msgid se liší) → `_("… {name}").format(name=…)`; množné číslo přes `ngettext` (čeština má 3 tvary – v `.po` hlavička `Plural-Forms` pro cs/de/en).
- **Babel:** `pybabel extract -F babel.cfg -k _ -k ngettext:1,2 -o …pot src`; `pybabel update -i …pot -d src/lab_scheduler/locale -D lab_scheduler -l de`;
  `pybabel compile -d … -D lab_scheduler`. Spouštět přes `uv run`. Vynechat docstringy (extrahuje jen volání `_`).
- **QTranslator:** `QTranslator().load(f"qtbase_{lang}", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath))`
  + `app.installTranslator` (translator musí žít po celou dobu běhu – držet referenci). Ověřit, že `pyside6-essentials`
  `.qm` obsahuje; když ne, standardní tlačítka zůstanou anglicky (EN uživatel nepozná, DE ano → zmínit).
- **holidays:** `holidays.country_holidays(country, subdiv=…, years=y, language=…)` – jazyk názvů: `cs`/`de`/`en_US`
  podle dostupnosti (`supported_languages`); cache po letech (Gantt se kreslí často). Subdivize DE: `subdivisions`
  atribut třídy `holidays.DE`. PyInstaller (fáze 4): `--collect-data holidays` + `--collect-submodules holidays`.
- **Datum v Qt widgetech** (`QDateEdit`, kalendář): `QLocale.setDefault(QLocale(lang))` v `main.py`, jinak zůstane podle Windows.
