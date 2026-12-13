# Architektura – tok dat a záruky

Krátký přehled pro toho, kdo bude aplikaci opravovat nebo rozšiřovat. Detailní požadavky jsou ve specifikaci
(`docs/specs/lab-scheduler.md`), obecná pravidla vzoru „sdílená složka jako databáze“ ve skillu `shared-folder-storage`.

## Vrstvy

```
GUI vlákno                     pracovní vlákno (QThread)          sdílená složka (SMB)
──────────────────────         ───────────────────────────        ─────────────────────
MainWindow ── QTimer 5 s ──▶   DataService → _Worker.poll()
  │                              DirectoryScanner.scan()  ──▶     reservations\res_*.json, tests\test_*.json,
  │                                                               downtimes\dt_*.json
  │                              Storage.load_snapshot()  ──▶     config\*.json
GanttView ◀── data_loaded ──   (při změně načte vše)
  layout.build_rows()
  capacity.*
dialogy, quick_save,  ─────▶    _Worker.run() (fronta, po jednom; po úspěchu hned poll)
ConfigSaver (save/create/update/save_config)
        ◀── saved / save_failed(kind: conflict|locked|not_found|io)
                                 Storage.save(kind, …)
                                   fsio.file_lock()       ──▶     res_<id>.lock
                                   fsio.atomic_write_json ──▶     .tmp → os.replace
                                   AuditLog.append()      ──▶     audit_logs\YYYY-MM_<user>_<pc>.jsonl
```

- **Bez Qt** (testovatelné, `tests/`): `models`, `serialization`, `fsio`, `audit`, `storage`, `sync`, `capacity`,
  `i18n`, `lab_calendar`, `editing`, `undo`, `config_edit`, `downtime`, `stats`, `stats_excel`, `day_schedule`,
  `ui/layout.py`, `ui/day_axis.py`.
- **Statistiky** (`ui/stats_dialog.py`): cesta z `QFileDialog` → `DataService.compute_stats` (worker načte snapshot
  + `archive/<rok>/` a spočítá `stats.compute`) → `stats_ready` → soubor v paměti (`stats_excel.xlsx_bytes`,
  PDF `ui/stats_pdf.pdf_bytes` – v GUI vlákně kvůli fontům) → `DataService.write_file` → `Storage.write_export`
  (`fsio.atomic_write_bytes`, i na sdílený disk) → `saved` / `save_failed`.
- **Nedostupnosti** se ukládají hned po jedné přes `ui/downtime_dialog.DowntimeSaver` (ne přes Ctrl+Z);
  starší datová složka bez `downtimes/` si ji worker při prvním syncu založí (bez `parents` – špatná cesta nic nevytvoří).
- **Zápisy mimo dialog** (přetažení, kontextové menu, Ctrl+Z) jdou přes `MainWindow.quick_save` / `quick_edit`:
  jen změněná pole nad načtenou verzí, při konfliktu `editing.merge_onto`, výsledek do historie `ui/history.py`.
- **Rozvrh dne** (`ui/day_view.py`, jen zařízení `hourly`) nic neukládá sám: `time_requested` → `MainWindow._set_day_time`
  → `quick_edit` s celým polem `Reservation.day_times`; `create_requested` → stejný dialog nového testu jako z Ganttu.
  Nová data během tažení se odloží a použijí až po puštění (blok neuskočí pod rukou).
- **S Qt:** `main.py`, `ui/*` kromě `layout.py`. GUI nikdy nesahá na disk přímo, jen přes signály workeru.

## Záruky a co se stane, když…

| Situace | Chování | Kde |
|---|---|---|
| Dva lidé uloží stejný test současně | Druhý dostane `ConflictError` s aktuálním stavem (kdo a co změnil); nic se tiše nepřepíše | `storage.save` (test i rezervace zvlášť) |
| Dva lidé upraví různá pole téhož testu / rezervace | Druhému se změna sloučí s cizí (`merge_onto`); o kolizi stejného pole rozhodne v dialogu | `editing.py`, `ui/test_dialog.py`, `MainWindow._on_quick_failed` |
| Dva lidé upraví stejný číselník (zařízení, osoby …) | Sloučení po položkách a polích, cizí nové položky přežijí; kolize stejného pole → dotaz | `config_edit.merge_items`, `ui/config_lists.ConfigSaver` |
| Ctrl+Z po cizí změně | Vrátí jen moje pole; když stejné pole mezitím změnil jiný, zeptá se | `undo.Step.foreign_fields`, `ui/history.py` |
| Dva lidé přidají komentář současně | Oba komentáře přežijí (automatické opakování nad čerstvými daty) | `storage.update` |
| Dva lidé přidají různé testy na plnou komoru | Uloží se obě (různé soubory); Gantt přetížené dny trvale označí červeně | `capacity.overbooked_days` |
| Klient spadne uprostřed zápisu | Cílový soubor je buď starý, nebo nový, nikdy rozepsaný; osiřelý zámek převezme jiný klient po 30 s (čas serveru) | `fsio.atomic_write_json`, `fsio.file_lock` |
| Soubor má zrovna otevřený jiný klient | Opakování s náhodným rozptylem, celkem ~2–3 s | `fsio.retry_io` |
| Někdo ručně rozbije JSON | Soubor se přeskočí, ostatní se načtou; počet chyb ve stavovém řádku. Archivace testů se v takovém běhu vynechá | `storage.load_all` |
| Výpadek sítě | Zůstane poslední načtený stav, stavový řádek červeně „Offline“; po obnovení se pokračuje | `ui/data_service.py` |
| Zámek drží jiný klient (dlouhý zápis, zaseknutý PC) | Zápis po 3 s vzdá → hláška „právě ukládá {kdo}“ s volbou „Zkusit znovu“; okno nezamrzne | `ui/data_service.py`, `ui/save_errors.py`, `fsio.LOCK_TIMEOUT` |
| Hodiny PC se rozcházejí | Nevadí zámkům (měří se časem serveru); audit používá lokální čas klienta | `fsio.server_now` |

## Laditelné parametry

| Co | Kde |
|---|---|
| Rozměry, písma, barvy, interval syncu, rozsah osy, zpoždění karty, počet kroků Ctrl+Z | `src/lab_scheduler/config.py` |
| Rozvrh dne: širší pracovní doba (6–14), krok a výchozí délka, šířky; přiblížení v TV | `config.py` → `DAY_VIEW`, `TV_ZOOM_DAYS`, `TV.fit_days` / `days_before` |
| Retry, timeout a stáří zámku | `src/lab_scheduler/fsio.py` (konstanty nahoře) |
| Po kolika dnech archivovat hotové testy a skončené / smazané nedostupnosti | `Storage.archive_finished(after_days=14)` |
| Ukázková zařízení a data | `tools/make_sample_data.py` (konstanty nahoře) |
| Výchozí složka exportů statistik | `settings.json` → `export_dir`; jinak `config.EXPORT_FOLDER` vedle `.exe` |
| Vzhled exportu (barva hlavičky, formáty, písmo PDF) | `stats_excel.py`, `ui/stats_pdf.py` (konstanty nahoře) |
| Jazyky rozhraní, formát data a procent | `i18n.py` (`LANGUAGES`, `fmt_date`, `fmt_percent`, `qt_date_format`); texty v `locale/*/…/lab_scheduler.po` |
| Nabízené země laboratoře | `lab_calendar.py` (`COUNTRIES`) |

## Známá omezení

- Změny od ostatních se kvůli cache SMB klienta projeví až za ~10–15 s.
- Rozvržení do podřádků je jednoduché (podle začátku): test může „přetéct“ pod řádek, i když se součtem slotů
  vejde (fragmentace). Červeně se značí jen skutečné přetížení.
- Hlavní Gantt počítá obsazení hodinových zařízení po dnech (součet slotů), souběh v čase hlídá jen rozvrh dne
  a dialog testu – kapacitu měřicích zařízení je proto potřeba nastavit podle počtu měření za den.
- Souběžná úprava času dvou různých dnů téže vícedenní rezervace = kolize pole `day_times` (dotaz jako u jiných polí).
- Skutečné chování na síťovém disku (zpoždění, retry, zámky po pádu) se ověří až v pilotu (fáze 4).
