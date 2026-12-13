# Plán: nedostupnost zařízení + nápověda

Spec: `docs/specs/nedostupnost.md`. Jeden task = jedna zastávka (výsledek + ověření, pak stop).

## Body napojení

- **Sdílená složka / sync** – `DataService` sleduje složky přes `DirectoryScanner(dir, pattern)`
  (`ui/data_service.py:41`). Pozor: bez nového scanneru pro `downtimes/` ostatní klienti změnu
  neuvidí až do restartu. Zápis jen přes `Storage` → `fsio` (zámek, verze, audit).
- **Konfigurační seznamy** – `storage.CONFIGS[name] = (třída, výchozí položky)`; soubor chybí →
  verze 0 s výchozími. Ukládání přes `ConfigSaver` (slučování souběžných změn, `config_edit.merge_items`).
- **Qt myš** – modifikátor Shift číst ve `mousePressEvent` (`event.modifiers()`), ne při puštění
  (uživatel ho mezitím pustí). Esc během výběru už ruší (`keyPressEvent`).
- **Qt barvy** – `QColorDialog` (offline, nic nestahuje); projekty už barvu vybírají – použít totéž.

## Tasky

**T1 – Datová vrstva**
- `models.py`: `DowntimeKind`, `DowntimeKindConfig`, `Downtime` (+ výchozí druhy dovolená / kalibrace / servis).
- `storage.py`: `CONFIGS["downtime_kinds"]`, `_RECORDS["downtime"] = (Downtime, "downtimes", "dt_")`,
  `ensure_layout`, `Snapshot.downtimes`, archivace ukončených (+14 dní).
- `downtime.py` (bez Qt): `downtime_days(downtimes, equipment_id) -> dict[date, Downtime]`,
  `overlapping(downtimes, equipment_id, start, end) -> list[Downtime]` (zrušené ignoruje).
- `tests/test_downtime.py` + uložení/načtení v `test_storage.py`; `tools/make_sample_data.py` – 2–3 ukázky.
- Ověřit: `pytest tests/test_downtime.py tests/test_storage.py` a přegenerovaná `.devdata`.

**T2 – Zobrazení v Ganttu (desktop i TV)**
- `ui/data_service.py`: scanner pro `downtimes/`.
- `ui/layout.py`: `RowLayout.downtime_days`; `ui/gantt_view.py` `drawBackground`: podbarvení barvou
  druhu + pruh nahoře řádku (konflikt má přednost); tooltip na podbarveném dni (druh, od–do, poznámka, kdo).
- `config.py`: `DOWNTIME_ALPHA`, `DOWNTIME_BAR_HEIGHT`.
- Ověřit: screenshot desktop + TV nad `.devdata`.

**T3 – Druhy nedostupnosti v Nastavení**
- `ui/config_lists.py`: `ListSpec` „Druhy nedostupnosti“ (název, barva, aktivní) – jako projekty.
- Ověřit: v Nastavení přidat druh, změnit barvu, uložit → Gantt se přebarví.

**T4 – Dialog nedostupnosti + menu**
- `ui/downtime_dialog.py`: `DowntimeDialog(snapshot, downtime | None, preselected_ids, start, end)` –
  druh, od–do, zaškrtávací seznam zařízení, poznámka; vrací `Downtime`.
- `ui/data_service.py`: create / save / cancel nedostupnosti (vlákno, chyby jako u rezervací).
- `ui/main_window.py`: menu zařízení „Přidat nedostupnost…“; pravé tlačítko na podbarveném dni →
  „Upravit… / Smazat nedostupnost“. V TV nic z toho.
- Ověřit: skriptem / ručně vytvořit, upravit, smazat; druhá instance to po sync uvidí.

**T5 – Výběr tažením**
- `ui/gantt_view.py`: `_selection` rozšířit na rozsah řádků (obdélník); ≥ 2 řádky nebo Shift při
  stisku → signál `downtime_requested(list[str], date, date)`; 1 řádek bez Shiftu = nový test beze změny.
  Kreslení výběru přes víc řádků (jiná barva při Shiftu / víc řádcích).
- Ověřit: tažení přes 3 řádky → dialog s předvybranými; Shift v jednom řádku → dialog; bez Shiftu → test.

**T6 – Seznam nedostupností v Nastavení**
- `ui/admin_dialog.py`: záložka „Nedostupnost“ – tabulka (druh, od, do, zařízení, poznámka), filtr
  „jen budoucí“, dvojklik = `DowntimeDialog`, tlačítko Smazat.
- Ověřit: úprava z tabulky se projeví v Ganttu.

**T7 – Upozornění při plánování testu**
- `ui/main_window.py` (nový test, přetažení, dialog testu): `downtime.overlapping(...)` → dotaz
  „Zařízení je v tom termínu nedostupné (Dovolená 23.12.–1.1.). Přesto uložit?“
- Ověřit: přetažení bloku do dovolené → dotaz; Ano uloží, Ne vrátí.

**T8 – Nápověda (F1)**
- `ui/help_dialog.py`: `HelpDialog(actions: list[QAction])` – záložky Ovládání myší, Klávesové
  zkratky (z `QAction.shortcuts()`), Barvy a značky, TV režim.
- `ui/main_window.py`: akce „Nápověda“ (F1) v liště, i v TV (jen pro čtení).
- Ověřit: F1 v desktopu i TV, zkratky odpovídají skutečným.

Po T8: jedna nezávislá revize kódu, aktualizace README / spec kap. 6 / STATUS, smazat tento plán.
