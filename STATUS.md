# Stav projektu

Aktualizováno: 2026-12-11

## Cíl

Fáze 1 – datová vrstva: `models`, `storage`, `capacity`, `holidays` s testy; hotovo = testy simulující 2 souběžné klienty nad dočasnou složkou projdou (žádná ztracená změna, konflikt správně hlášen).

## Hotovo

- Revize původní specifikace, přepis do `docs/specs/lab-scheduler.md` (zámek + verze, retry, sync ve vlákně, archivace, `cancelled`, undo, offline režim, TV jen pro čtení).
- Kostra projektu: git, uv, Python 3.12, `pyside6-essentials` (ověřen import), pytest.

## Rozpracováno

- —

## Další krok

1. Rozhodnout otevřené otázky 1–3 ve specu (granularita, `end_date` včetně, výška podřádků) a dodat ukázku Excelu.
2. Plán fáze 1 do `docs/plans/`.

## Otevřené otázky / slepé uličky

- Viz spec, kap. 8.
