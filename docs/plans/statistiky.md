# Plán: statistiky a export (Excel, PDF)

Spec: `docs/specs/statistiky.md`. Po každém tasku zastávka (ukázat výsledek, návrh commitu).

## T1 – Archiv a zápis bajtů (datová vrstva)

- `fsio.py`: `atomic_write_bytes(path, payload: bytes, tag)`; `atomic_write_json` ji použije (beze změny chování).
- `storage.py`: `load_archived(kind, years: Iterable[int]) -> tuple[dict[str, Any], list[str]]` – čte
  `archive/<rok>/<prefix>*.json` podle `_RECORDS` (chybějící rok = nic, poškozený soubor → chyby jako `load_all`).
- Ověřit: test v `tests/test_storage.py` – archivovaná rezervace a nedostupnost se načtou, chybějící rok nevadí.

## T2 – Výpočet `stats.py` (bez Qt) – jádro

- `StatsFilter(start, end, equipment_ids: set[str], project_ids: set[str] | None)` (None = všechny projekty).
- `DayKind` (`RUN`, `IDLE`, `DOWN`, `FREE`, `PLANNED`) a `day_kinds(reservations, downtimes, equipment_id, start, end, today) -> dict[date, DayKind]` – přednost podle spec.
- `compute(data: StatsData, flt, today, user) -> StatsReport`; `StatsData` = konfigurace + testy + rezervace
  + nedostupnosti (aktuální i archivní, sloučené podle id – aktuální vyhrává).
- `StatsReport`: `summary` (filtry, kdo/kdy, počty), `projects`, `tests`, `equipment`, `downtime_totals`
  (zařízení × druh), `downtimes` – seznamy dataclass řádků; `HEADERS` sloupců per list (popisky polí testu
  z `TEST_FIELD_LABELS`).
- Vytížení: `RUN / (dny − DOWN)` a totéž pro pracovní dny (`holidays.czech_holidays` + víkend); jmenovatel 0 → `None` („–“).
  Budoucí dny (`PLANNED`) se do jmenovatele nepočítají.
- Stav testu v listu Testy = nejvyšší ze stavů jeho rezervací v období (Běží > Pozastaveno > Hotovo > Plánováno > Předběžně > Zrušeno).
- Roky archivu: `archive_years(flt, today) = range(start.year, min(end.year + 1, today.year) + 1)` (rezervace končící
  v následujícím roce leží v jeho složce).
- Ověřit: `tests/test_stats.py` – přednosti kategorií (běh během nedostupnosti = RUN, zrušená v minulosti = IDLE,
  budoucnost = PLANNED), vytížení s víkendem a svátkem, odečet nedostupnosti, filtr projektů/zařízení, archiv + aktuální bez duplicit.

## T3 – Excel `stats_excel.py` (bez Qt)

- `pyproject.toml`: závislost `openpyxl` (`uv add openpyxl`).
- `xlsx_bytes(report: StatsReport) -> bytes` – listy Souhrn, Projekty, Testy, Zařízení, Nedostupnosti; tučná
  ukotvená hlavička (`freeze_panes="A2"`), `auto_filter`, šířky sloupců podle obsahu, data jako `date`, % jako číslo s formátem `0.0 %`.
- Ověřit: test – `openpyxl.load_workbook(BytesIO(...))` má 5 listů, hlavičky a jedno číslo vytížení sedí s reportem.

## T4 – PDF `ui/stats_pdf.py`

- `pdf_bytes(report) -> bytes` – HTML (nadpis, filtry, tabulky jako v Excelu) → `QTextDocument` → `QPdfWriter(QBuffer)`, A4 na šířku.
- Ověřit: skript v `.tmp/` uloží PDF z ukázkových dat; otevřít a prohlédnout (uživatel), kontrola stránkování dlouhé tabulky.

## T5 – Výpočet a zápis ve vlákně, složka exportů

- `config.py`: `export_dir()` – `settings.json` `export_dir` → složka `.exe` + `Statistiky` (frozen) → `<projekt>/.devexports`; `.gitignore` + `.devexports/`.
- `ui/data_service.py`: `compute_stats(flt) -> request_id` (snapshot + `load_archived` → `stats.compute`), výsledek
  signálem `stats_ready(request_id, report)` / `stats_failed(request_id, msg)`; `write_file(path, payload) -> request_id`
  přes `fsio.atomic_write_bytes` (vytvoří složku), výsledek přes `saved` / `save_failed` (IO).
- Ověřit: skript – výpočet nad kopií `.devdata` vrátí report, zápis vytvoří soubor ve `.tmp/`.

## T6 – Okno „Statistiky…“, lišta, nápověda, dokumentace

- `ui/stats_dialog.py`: `StatsDialog(data, snapshot, parent)` – období (od–do + rychlé volby), zaškrtávací seznam
  zařízení a projektů (Vybrat vše / nic), tlačítka „Uložit Excel…“ / „Uložit PDF…“ → výpočet → `QFileDialog.getSaveFileName`
  (výchozí `export_dir()/statistiky_…`, poslední složka v `QSettings`) → `write_file` → hláška s cestou + „Otevřít složku“ (`FolderOpener`).
- `ui/main_window.py`: akce „Statistiky…“ v liště (exec + `deleteLater`); `help_dialog.py`: řádek v Ovládání.
- Dokumentace: README (ovládání), spec kap. 6 (moduly), `CLAUDE.md` (mapa: spec statistik), `docs/architecture.md`
  (export mimo sdílená data, výpočet ve vlákně), STATUS; plán smazat.
- Ověřit: skript – otevře dialog nad kopií dat, spustí oba exporty do `.tmp/`, screenshot dialogu; F1 v reálném okně uživatel.

## Body napojení

- **openpyxl:** `Workbook()`, `ws.append(row)`, `wb.save(BytesIO)`; buňka `date` → nastavit `number_format="dd.mm.yyyy"`
  (jinak datum s časem); šířky sloupců se neurčí samy (`ws.column_dimensions[letter].width`). Závisí na `et_xmlfile` –
  PyInstaller ve fázi 4 musí přibalit obojí (běžně funguje bez hooků). Čistý Python, offline OK.
- **QPdfWriter + QTextDocument:** `QPdfWriter(QBuffer)` → `setPageSize(QPageSize.A4)`, `setPageOrientation(Landscape)`,
  `setResolution(…)`; `doc.setPageSize(writer.pageLayout().paintRectPixels(res).size())` a `doc.print_(writer)` – stránkuje
  sám. Pozor: Qt HTML umí jen podmnožinu CSS (tabulky `border`/`cellpadding` atributy, žádné flex); volat v GUI vlákně
  (QTextDocument potřebuje fonty z QGuiApplication). Dostupné v `pyside6-essentials` (QtGui), nová závislost netřeba.
- **QFileDialog.getSaveFileName:** výchozí cesta na UNC může dialog na chvíli zpomalit (nativní dialog listuje složku);
  neexistující výchozí složku nejdřív založit (jinak dialog skočí jinam) – zakládá se v T5 při zápisu, pro dialog
  `mkdir(exist_ok=True)` mimo GUI vlákno nebo fallback na Dokumenty, když složka neexistuje.
- **Frozen build:** `getattr(sys, "frozen", False)` → `Path(sys.executable).parent`; v `uv run` je `sys.executable` python z `.venv`
  (proto fallback `.devexports`).
