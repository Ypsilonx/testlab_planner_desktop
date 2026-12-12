# Stav projektu

Aktualizováno: 2026-12-12

## Cíl

Fáze 2 – editace (`docs/plans/faze-2-editace.md`, vložené tasky A1–A3 = test s více rezervacemi podle `docs/specs/test-a-rezervace.md`): hotovo = testy jde v Ganttu založit, upravit, přetáhnout, vrátit (Ctrl+Z) a admin spravuje zařízení/projekty/stavy, vše bezpečně při souběhu více klientů.

## Hotovo

- Revize původní specifikace, přepis do `docs/specs/lab-scheduler.md` (zámek + verze, retry, sync ve vlákně, archivace, `cancelled`, undo, offline režim, TV jen pro čtení).
- Kostra projektu: git, uv, Python 3.12, `pyside6-essentials` (ověřen import), pytest.
- Task 1: `models.py` + `serialization.py` (schéma jen v dataclasses), továrny `tests/factories.py`, generátor `tools/make_sample_data.py`.
- Task 2: `fsio.py` – atomický zápis, retry s jitterem, souborový zámek s TTL podle času serveru; souběžný test 2 zapisovatelé + agresivní čtenář stabilní (5× za sebou). 
- Task 3: `audit.py` (JSONL po klientech, rozbité řádky přeskočí) + `storage.py` (rezervace s verzí a zámkem, `update_reservation` se slučováním, archivace, zařízení s verzí). Testy 2 klientů vč. 2 vláken × 50 zápisů stabilní. 
- Task 4: `sync.py` – `DirectoryScanner` (přidané/změněné/zmizelé podle mtime+size, výpadek složky nemění stav). 
- Task 5: `capacity.py` – denní vytížení, přetížené dny, náhled konfliktu při přetahování, greedy rozvržení do podřádků s přetečením. Celkem 39 testů.
- Prototyp Ganttu (jen čtení): `config.py`, `main.py`, `ui/` (gantt_view, reservation_item, layout, main_window). Ověřeno screenshoty (desktop, zoom, TV) a živým syncem změny od jiného klienta.

- Dokumentace: `docs/architecture.md`, README (spuštění, ovládání), spec srovnaná se stavem. Nový L1 skill `shared-folder-storage` + sekce PySide6 v `python-uv/references/desktop-gui.md`.

- Fáze 2 / task 1: svátky ČR (`holidays.py`) v Ganttu + tooltip hlavičky.
- Fáze 2 / task 2: datový model v2 – projekty, stavy provozu, nová pole testu, povinná/doporučená pole; obecné `load_config`/`save_config` + `Snapshot`. 48 testů.
- Fáze 2 / task 3: vykreslení v2 (`ui/block_style.py`: výplň = projekt, styl = životní cyklus, emoji = stav provozu, auto kontrast, „!“) + legenda ve vysouvacím panelu vpravo (`ui/legend.py`, `ui/side_panel.py`: najetí = náhled, klik/📌/F2 = připnout, pamatuje se; desktop i TV).
- Fáze 2 / task 4: karta s detaily po najetí myší (`ui/popup_card.py`, odkaz na složku ve vlákně, chyba do stavového řádku) + tlačítko „Dnes“ v rohu hlavičky v TV.
- Fáze 2 / task 5: `ui/data_service.py` nahradil `sync_worker.py` – synchronizace i zápisy ve vlákně, výsledek signály `saved` / `save_failed(kind)`; ověřeno: cizí zámek → „locked“ po 3 s bez zamrznutí GUI (max. 32 ms), konflikt, slučitelný komentář, zmizelý záznam.
- Fáze 2 / task 6: dialog testu (`ui/test_dialog.py`; nový: Ctrl+N, dvojklik, tažení přes prázdné dny; úprava: dvojklik na blok). Ukládá jen změněná pole; při souběžné cizí změně sloučí (`editing.py`, testy), o kolizi stejného pole rozhodne uživatel. Komentáře slučitelně. TV needituje (rozhodnuto: TV jen pro čtení).
- Fáze 2 / task 7: přetažení bloku v čase i mezi zařízeními (přichycení na dny, Esc zruší, náhled termínu a přetížených dnů červeně, sync během tažení se odloží). Při přetížení / poruše zařízení potvrzení; uložení jen změněných polí se sloučením cizí změny (`MainWindow._quick_save`).
- Fáze 2 / task 8: změna délky tažením za levý/pravý okraj bloku (kurzor ↔, min. 1 den, stejný náhled, potvrzení i ukládání jako přesun).
- Fáze 2 / task A1: test + rezervace – `Test` (společné údaje, žadatel, zpracovatel, komentáře) v `tests/`, štíhlá `Reservation` (`test_id`, `purpose_id`, vlastní stav a odpovědná osoba); konfigurovatelné `purposes.json` a `people.json`; storage obecně podle druhu záznamu (`load/create/save/update(kind, …)`), archivace testu bez aktivních rezervací; generátor s 1–5 rezervacemi na test. Gantt/karta přes `ui/block_info.py`. 54 testů.
- Fáze 2 / task A2: po najetí na blok obrys všech bloků téhož testu, karta se seznamem rezervací testu (zrušené přeškrtnuté), počet rezervací bez testu ve stavovém řádku; oprava varování `setGeometry` karty, čitelné tlačítko „Dnes“ v TV.
- Fáze 2 / task A3: nový dialog testu (`ui/test_dialog.py`: test nahoře, tabulka rezervací `ui/reservation_table.py`, „+ Přidat zařízení“); z Ganttu volba nový test / přidat k existujícímu (`ui/test_picker.py`); ukládá test → rezervace, jen změněné záznamy, sloučení/kolize po záznamech, při částečném selhání dialog zůstane a opakované uložení pošle jen zbytek; sirotek dostane test se stejným id. Ověřeno E2E (7 scénářů se 2 klienty).
- Revize A1–A3: opraveno zavření dialogu pod otevřenou otázkou na kolizi; archivace testu se pod zámkem znovu ujistí, že k němu nepřibyla rezervace (při poškozené rezervaci testy nearchivuje); rezervace musí mít `test_id`.
- Fáze 2 / task 9: `ui/save_errors.py` – jednotné hlášky (kdo a kdy změnil, kdo drží zámek, zmizelý záznam, chyba disku); přetažení v Ganttu: kolize „Přepsat mou změnou / Ponechat jejich“, zámek / výpadek „Zkusit znovu“; offline ve stavovém řádku s časem posledních dat. Ověřeno skriptem se 2 klienty.
- Fáze 2 / task 10: Zpět / Znovu (`Ctrl+Z` / `Ctrl+Y`, tlačítka v liště) – `undo.py` (logika, 4 testy) + `ui/history.py`; přetažení i uložený dialog jako jedna akce, vrací jen moje pole (cizí změny jiných polí přežijí), u kolize stejného pole se zeptá, nová rezervace se vrací zrušením. Historie jen v paměti relace (`UNDO_LIMIT` v `config.py`). Ověřeno skriptem se 2 klienty.
- Fáze 2 / task 11: kontextové menu bloku (`ui/block_menu.py`, pravé tlačítko): upravit, stav provozu, životní cyklus, otevřít / kopírovat cestu ke složce (`ui/explorer.py`), zrušit rezervaci / celý test s potvrzením; vše přes `quick_edit` → sloučení, opakování a Ctrl+Z jako jedna akce. Ověřeno skriptem (každá položka, zrušení testu + Ctrl+Z).
- Fáze 2 / task 12: dialog Číselníky (`ui/admin_dialog.py`, tlačítko v liště): zařízení, projekty (výběr barvy), stavy provozu, účely, osoby – přidání, úprava, řazení, vyřazení místo mazání (`active` doplněno i stavům a účelům). Souběžné úpravy seznamu se slučují po položkách a polích (`config_edit.py`, 4 testy; `ui/config_lists.py` `ConfigSaver`). Pravé tlačítko na názvu zařízení: rychlá změna stavu, „Upravit zařízení…“. Ověřeno skriptem se 2 klienty.

## Rozpracováno

- Fáze 2: tasky 1–12 a A1–A3 hotové, zbývá 13. Plán fáze 1 (`docs/plans/faze-1-datova-vrstva.md`) se smaže v tasku 13.

## Další krok

1. ⏸ Kontrolní bod 2 (plán): vyzkoušet práci s plánem jako v provozu – 2 instance, souběžné úpravy.
2. Fáze 2 / task 13: TV režim jen pro čtení, úklid dokumentace.
3. Zpětná vazba k prototypu (vzhled, čitelnost, TV) průběžně.
4. Dodat ukázku stávajícího Excelu (pro import ve fázi 4).

## Otevřené otázky / slepé uličky

- Viz spec, kap. 8.
- Pilot (SMB): změřit, zda retry (~2–3 s) stačí; případné zlepšení = čtení přes `CreateFileW` s `FILE_SHARE_DELETE`, aby čtenáři neblokovali `os.replace` (chování přes SMB neověřené).
- ❌ Retry 5× s pevným backoffem (~0,75 s) – při souběžném čtení se pokusy trefovaly do rytmu čtenáře a zápis selhal. Nahrazeno jitterem a 10 pokusy.
