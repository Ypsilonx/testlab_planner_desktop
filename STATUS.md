# Stav projektu

Aktualizováno: 2026-12-11

## Cíl

Fáze 1 – datová vrstva: `models`, `storage`, `capacity`, `holidays` s testy; hotovo = testy simulující 2 souběžné klienty nad dočasnou složkou projdou (žádná ztracená změna, konflikt správně hlášen).

## Hotovo

- Revize původní specifikace, přepis do `docs/specs/lab-scheduler.md` (zámek + verze, retry, sync ve vlákně, archivace, `cancelled`, undo, offline režim, TV jen pro čtení).
- Kostra projektu: git, uv, Python 3.12, `pyside6-essentials` (ověřen import), pytest.
- Task 1: `models.py` + `serialization.py` (schéma jen v dataclasses), továrny `tests/factories.py`, generátor `tools/make_sample_data.py`; 15 testů zelených.

## Rozpracováno

- Fáze 1 podle `docs/plans/faze-1-datova-vrstva.md` – hotový task 1 ze 7.

## Další krok

1. Task 2 plánu – `fsio.py` (atomický zápis, zámek, retry) + testy.
2. Dodat ukázku stávajícího Excelu (pro import ve fázi 4).

## Otevřené otázky / slepé uličky

- Viz spec, kap. 8.
