# Lab Scheduler (Plánovač zkušebny)

Desktopová aplikace (PySide6) pro rezervace zkušebních zařízení – Gantt nad sdílenou SMB složkou, ~20 uživatelů, bez serveru. Velikost: M (+ `docs/specs/`).

Doména: python-uv (desktop-gui) – obecná pravidla jsou ve skillu, tady se neopakují.

## Spuštění a ověření

- Spustit: `uv run lab-scheduler --data-dir .devdata` (`--tv-mode` pro kiosk; jinak `data_dir` z `%APPDATA%\LabScheduler\settings.json`)
- Vizuální parametry a barvy: `src/lab_scheduler/config.py`
- Testy: `$env:PYTHONUTF8=1; uv run pytest tests/<soubor>` (továrny dat: `tests/factories.py`)
- Ukázková data: `uv run python tools/make_sample_data.py` → `.devdata/` (po změně schématu vygenerovat znovu)

## Mapa projektu

- `docs/specs/lab-scheduler.md` – specifikace (zdroj pravdy pro architekturu a otevřené otázky)
- `src/lab_scheduler/` – aplikace; struktura modulů viz spec, kap. 6
- `tools/` – jednorázové nástroje (import z Excelu)

## Rozhodnutí a pravidla tohoto projektu

- **Cílová síť je bez internetu:** za běhu žádné online služby (API, CDN, update check, telemetrie, stahované fonty). Jediný síťový prostředek je SMB složka. Internet je potřeba jen na vývojovém stroji (`uv sync`, build).
- Odchylka od L1 (desktop-gui): **PySide6** místo customtkinter – `QGraphicsView` je potřeba pro Gantt s drag & drop.
- Závislost `pyside6-essentials`, ne plné `PySide6` (WebEngine/addons by nafoukly `.exe` o stovky MB).
- Python zamčený na 3.12 (`requires-python = ">=3.12,<3.13"`).
- Datová vrstva (`models`, `storage`, `capacity`, `holidays`, logika `sync`) nesmí importovat Qt widgety.
- Každý zápis na sdílený disk jde přes `storage.py` (atomický zápis + zámek + verze + retry) – nikdy přímý `open(..., "w")`.
- Testy storage simulují víc klientů nad `tmp_path`; skutečné SMB chování (cache, sharing violation) se ověřuje až v pilotu.

## Body napojení

- SMB sdílená složka – `os.replace`, `os.scandir`, `os.open(O_CREAT|O_EXCL)` – pozor: cache metadat klienta (~10 s), `PermissionError` při souběžném přístupu (retry), zámky po pádu klienta (TTL 30 s).
- Windows Průzkumník – `os.startfile(unc_path)` – pozor: na nedostupné cestě blokuje, volat mimo GUI vlákno.

Stav práce: viz `STATUS.md`.
