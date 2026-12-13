# Lab Scheduler (Plánovač zkušebny)

Desktopová aplikace (PySide6) pro rezervace zkušebních zařízení – Gantt nad sdílenou SMB složkou, ~20 uživatelů, bez serveru. Velikost: M (+ `docs/`).

Doména: python-uv (desktop-gui) + shared-folder-storage – obecná pravidla jsou ve skillech, tady se neopakují.

## Spuštění a ověření

- Spustit: `uv run lab-scheduler --data-dir .devdata` (`--tv-mode` pro kiosk; jinak `data_dir` z `%APPDATA%\LabScheduler\settings.json`)
- Testy: `uv run pytest tests/<soubor>` (továrny dat: `tests/factories.py`; `$env:PYTHONUTF8=1` = čitelná diakritika ve výpisu chyb)
- Ukázková data: `uv run python tools/make_sample_data.py` → `.devdata/` (po změně schématu vygenerovat znovu)
- GUI po změně: screenshot skriptem v `.tmp/` (postup v desktop-gui referenci) nad `.devdata`, desktop i TV režim (`$env:PYTHONUTF8=1` kvůli výpisu diakritiky).
  Skript, který něco ukládá (dialog, přetažení), pouštět nad kopií (`.tmp/<x>data`) – jinak změní ukázková data.

- Vydání verze (jen na pokyn): `version` v `pyproject.toml` = tag `vX.Y.Z`, sekce v `CHANGELOG.md` (z „Nevydáno“), `gh release create vX.Y.Z --prerelease --notes-file <sekce>`; před 1.0 vždy `--prerelease`. Screenshoty README v `docs/img/` (skript nad `.devdata`, po větší změně UI obnovit).

## Mapa projektu

- `docs/specs/lab-scheduler.md` – specifikace (požadavky, datový model, struktura modulů kap. 6, otevřené otázky)
- `docs/specs/test-a-rezervace.md` – návrh test + více rezervací (osoby, účely)
- `docs/specs/nedostupnost.md` – nedostupnost zařízení (dovolená, kalibrace, servis), nápověda F1
- `docs/specs/statistiky.md` – statistiky a export (kategorie dnů, vytížení, Excel / PDF)
- `docs/specs/vicejazycnost.md` – jazyk rozhraní CZ / EN / DE (gettext), svátky podle země laboratoře
- `docs/specs/hodinovy-rezim.md` – rozvrh dne po čtvrthodinách pro zařízení „Po hodinách“ (`Reservation.day_times`)
- `docs/architecture.md` – tok dat mezi vlákny, záruky při souběhu/výpadku, laditelné parametry
- `docs/plans/` – plán aktuální fáze (vzniká s plánem, po dokončení se maže i se složkou)
- `src/lab_scheduler/` – aplikace; `ui/` jediné místo s Qt (kromě `main.py`)
- `tools/` – generátor ukázkových dat, `translate.py` (překlady), později import z Excelu

## Rozhodnutí a pravidla tohoto projektu

- **Cílová síť je bez internetu:** za běhu žádné online služby. Internet jen na vývojovém stroji (`uv sync`, build).
- Odchylka od L1 (desktop-gui): **PySide6** místo customtkinter – `QGraphicsView` je potřeba pro Gantt s drag & drop.
- Python zamčený na 3.12 (`requires-python = ">=3.12,<3.13"`).
- Schéma JSON = jen dataclasses v `models.py`; do fáze 4 se volně mění (bez migrací), data se generují znovu.
- Moduly mimo `ui/` a `main.py` nesmí importovat Qt.
- Každý zápis na sdílený disk jde přes `storage.py` → `fsio.py` – nikdy přímý `open(..., "w")` (výjimka: generátor ukázkových dat do vlastní složky).
- GUI nesahá na disk přímo, jen přes `DataService` (`ui/data_service.py`, pracovní vlákno + signály).
- Plánuje se po celých dnech, `end_date` je včetně.
- Popisky polí (např. „Číslo zakázky“ → TMA) mění se jen v `models.py` (`TEST_FIELD_LABELS`, `RESERVATION_FIELD_LABELS`), měnit pouze texty – klíče jsou názvy polí v JSON. Změněný český text = nový msgid → `extract` a doplnit EN/DE.
- **Texty rozhraní jen přes `i18n`:** `_("…")` (msgid = čeština), `pgettext(kontext, …)` u víceznačných, `i18n.plural` pro počty, `_("… {x}").format(x=…)` – nikdy `_(f"…")`. Data a procenta přes `fmt_date` / `fmt_range` / `fmt_percent`. Lokální proměnná / parametr lambdy nesmí být `_`. Po změně textů `uv run python tools/translate.py extract` a doplnit `en` + `de` (`tests/test_i18n.py` hlídá úplnost). Moduly s přeloženými konstantami se importují až po `i18n.setup()` (`main.py`). Technické texty výjimek (`ModelError` …) se nepřekládají.

## Body napojení

- Windows Průzkumník – `os.startfile(unc_path)` v `ui/explorer.py` (pasti viz `shared-folder-storage`).
- SMB – viz skill `shared-folder-storage`; parametry retry/zámků v `fsio.py`, ověří se v pilotu (fáze 4).

Stav práce: viz `STATUS.md`.
