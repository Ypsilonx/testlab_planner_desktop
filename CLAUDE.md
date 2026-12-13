# Lab Scheduler (Plánovač zkušebny)

Desktopová aplikace (PySide6) pro rezervace zkušebních zařízení – Gantt nad sdílenou SMB složkou, ~20 uživatelů, bez serveru. Velikost: M (+ `docs/`).

Doména: python-uv (desktop-gui) + shared-folder-storage – obecná pravidla jsou ve skillech, tady se neopakují.

## Spuštění a ověření

- Spustit: `uv run lab-scheduler --data-dir .devdata` (`--tv-mode` pro kiosk; jinak `data_dir` z `%APPDATA%\LabScheduler\settings.json`)
- Testy: `$env:PYTHONUTF8=1; uv run pytest tests/<soubor>` (továrny dat: `tests/factories.py`)
- Ukázková data: `uv run python tools/make_sample_data.py` → `.devdata/` (po změně schématu vygenerovat znovu)
- GUI po změně: screenshot skriptem v `.tmp/` (postup v desktop-gui referenci) nad `.devdata`, desktop i TV režim.
  Skript, který něco ukládá (dialog, přetažení), pouštět nad kopií (`.tmp/<x>data`) – jinak změní ukázková data.

## Mapa projektu

- `docs/specs/lab-scheduler.md` – specifikace (požadavky, datový model, struktura modulů kap. 6, otevřené otázky)
- `docs/specs/test-a-rezervace.md` – návrh test + více rezervací (osoby, účely)
- `docs/specs/nedostupnost.md` – nedostupnost zařízení (dovolená, kalibrace, servis), nápověda F1
- `docs/architecture.md` – tok dat mezi vlákny, záruky při souběhu/výpadku, laditelné parametry
- `docs/plans/` – plán aktuální fáze (po dokončení se maže; po fázi 2 prázdné)
- `src/lab_scheduler/` – aplikace; `ui/` jediné místo s Qt (kromě `main.py`)
- `tools/` – generátor ukázkových dat, později import z Excelu

## Rozhodnutí a pravidla tohoto projektu

- **Cílová síť je bez internetu:** za běhu žádné online služby. Internet jen na vývojovém stroji (`uv sync`, build).
- Odchylka od L1 (desktop-gui): **PySide6** místo customtkinter – `QGraphicsView` je potřeba pro Gantt s drag & drop.
- Python zamčený na 3.12 (`requires-python = ">=3.12,<3.13"`).
- Schéma JSON = jen dataclasses v `models.py`; do fáze 4 se volně mění (bez migrací), data se generují znovu.
- Moduly mimo `ui/` a `main.py` nesmí importovat Qt.
- Každý zápis na sdílený disk jde přes `storage.py` → `fsio.py` – nikdy přímý `open(..., "w")` (výjimka: generátor ukázkových dat do vlastní složky).
- GUI nesahá na disk přímo, jen přes `DataService` (`ui/data_service.py`, pracovní vlákno + signály).
- Plánuje se po celých dnech, `end_date` je včetně.

## Body napojení

- Windows Průzkumník – `os.startfile(unc_path)` – pozor: na nedostupné cestě blokuje, volat mimo GUI vlákno.
- SMB – viz skill `shared-folder-storage`; parametry retry/zámků v `fsio.py`, ověří se v pilotu (fáze 4).

Stav práce: viz `STATUS.md`.
