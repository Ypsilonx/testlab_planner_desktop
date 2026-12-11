# Stav projektu

Aktualizováno: 2026-12-11

## Cíl

Fáze 1 – datová vrstva: `models`, `storage`, `capacity`, `holidays` s testy; hotovo = testy simulující 2 souběžné klienty nad dočasnou složkou projdou (žádná ztracená změna, konflikt správně hlášen).

## Hotovo

- Revize původní specifikace, přepis do `docs/specs/lab-scheduler.md` (zámek + verze, retry, sync ve vlákně, archivace, `cancelled`, undo, offline režim, TV jen pro čtení).
- Kostra projektu: git, uv, Python 3.12, `pyside6-essentials` (ověřen import), pytest.
- Task 1: `models.py` + `serialization.py` (schéma jen v dataclasses), továrny `tests/factories.py`, generátor `tools/make_sample_data.py`.
- Task 2: `fsio.py` – atomický zápis, retry s jitterem, souborový zámek s TTL podle času serveru; souběžný test 2 zapisovatelé + agresivní čtenář stabilní (5× za sebou). 
- Task 3: `audit.py` (JSONL po klientech, rozbité řádky přeskočí) + `storage.py` (rezervace s verzí a zámkem, `update_reservation` se slučováním, archivace, zařízení s verzí). Testy 2 klientů vč. 2 vláken × 50 zápisů stabilní. 
- Task 4: `sync.py` – `DirectoryScanner` (přidané/změněné/zmizelé podle mtime+size, výpadek složky nemění stav). 
- Task 5: `capacity.py` – denní vytížení, přetížené dny, náhled konfliktu při přetahování, greedy rozvržení do podřádků s přetečením. Celkem 39 testů.

## Rozpracováno

- Fáze 1 podle `docs/plans/faze-1-datova-vrstva.md` – hotové tasky 1–5 ze 7; tasky 6 (svátky) a 7 (úklid dokumentace) odloženy za prototyp.

## Další krok

1. Prototyp Ganttu jen pro čtení nad `.devdata` (zařízení, časová osa, bloky podle stavu, přetížení, sync, zoom).
2. Dodat ukázku stávajícího Excelu (pro import ve fázi 4).

## Otevřené otázky / slepé uličky

- Viz spec, kap. 8.
- Pilot (SMB): změřit, zda retry (~2–3 s) stačí; případné zlepšení = čtení přes `CreateFileW` s `FILE_SHARE_DELETE`, aby čtenáři neblokovali `os.replace` (chování přes SMB neověřené).
- ❌ Retry 5× s pevným backoffem (~0,75 s) – při souběžném čtení se pokusy trefovaly do rytmu čtenáře a zápis selhal. Nahrazeno jitterem a 10 pokusy.
