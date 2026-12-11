# Plán – Fáze 2: Editace v Ganttu

Navazuje na prototyp (jen čtení). Spec: `docs/specs/lab-scheduler.md`, kap. 5. Zbylé tasky fáze 1
(svátky, úklid dokumentace) jsou zařazené sem a plán fáze 1 se maže.

**Hotovo** = v pracovním režimu jde test přetáhnout, změnit mu délku, stav a vrátit změnu (Ctrl+Z).
Druhá instance aplikace změnu do ~5 s uvidí. Souběžná změna téhož testu skončí srozumitelnou hláškou,
ne tichým přepsáním. TV režim zůstává jen pro čtení.

## Klíčové rozhodnutí: zápisy mimo GUI vlákno

Zápis na SMB může trvat sekundy: čekání na zámek až 3 s a retry až ~3 s. Proto se `SyncWorker` rozšíří
na **`DataService`** (QObject ve stejném `QThread`). Ten zpracovává polling i zápisy **postupně jeden
po druhém**, takže zápis a čtení se nikdy nepřekrývají.

GUI pošle požadavek signálem a blok hned zobrazí v nové poloze, ztlumeně jako „ukládá se“. Výsledek
přijde signálem:
- při úspěchu se blok zobrazí normálně,
- při chybě se vrátí do původní polohy a zobrazí se hláška.

## Tasky

### 1. Svátky ČR (`holidays.py`)
- `czech_holidays(year) -> dict[date, str]` (pevné svátky + Velký pátek a Velikonoční pondělí podle výpočtu
  Velikonoc, offline). Funkce používá `functools.cache`.
- Gantt podbarví svátky jako víkend a v hlavičce ukáže tooltip s názvem.
- Ověření: `tests/test_holidays.py` – rok 2026 má 13 svátků, Velký pátek 3. 4., Velikonoční pondělí 6. 4.;
  svátek je v prototypu podbarvený (25. 12.).

### 2. `DataService` – fronta zápisů ve vlákně
- `ui/data_service.py` nahradí `sync_worker.py`. Sloty: `poll()`, `save(res: Reservation, request_id: int)`,
  `update(res_id, changes: dict, request_id)`. Signály: `data_loaded(...)`, `failed(str)`,
  `saved(request_id, Reservation)`, `save_failed(request_id, kind, message, current)`, kde `kind` je
  `conflict | locked | not_found | io`.
- Po úspěšném zápisu se hned spustí `poll()`, takže uživatel nečeká 5 s na vlastní změnu.
- Ověření: aplikace běží, změna z jiné instance se dál propisuje a zápis nezablokuje okno ani při zámku
  drženém jiným klientem (ruční test: zámek vytvořený ručně jako soubor `.lock`).

### 3. Výběr a přetažení bloku (posun v čase a mezi zařízeními)
- `ReservationItem` zpracovává myš ručně (ne `ItemIsMovable`) kvůli přichycení:
  - vodorovně se posouvá po celých dnech, svisle na řádek zařízení pod kurzorem,
  - `Esc` během tažení akci zruší.
- Během tažení se nová poloha ukazuje přes `capacity.conflict_days`: blok se při překročení kapacity
  podbarví červeně.
- Po puštění:
  - při překročení kapacity se zeptá na potvrzení,
  - pak zavolá `DataService.save`,
  - přesun na zařízení ve stavu `broken`/`maintenance` vyžaduje potvrzení.
- `GanttView` dostane převody `day_at(x) -> date` a `row_at(y) -> RowLayout | None`.
- Ověření: přetažení se uloží (soubor na disku má nové datum/zařízení a `version+1`) a druhá instance
  změnu uvidí.

### 4. Změna délky tažením za okraj
- Kurzor `SizeHorCursor` u levého a pravého okraje bloku (~6 px). Tažení mění `start_date`/`end_date`,
  minimum je 1 den. Kontrola kapacity stejně jako u přesunu.
- Ověření: prodloužení i zkrácení z obou stran se uloží; test nejde zkrátit pod 1 den.

### 5. Konflikty a chybové stavy v UI
- `conflict` → dialog „Test mezitím změnil {kdo} ({kdy}). Vaše změna nebyla uložena.“ s volbami
  [Zobrazit aktuální stav] / [Přepsat mou změnou]. Přepsání = nový `save` nad aktuální verzí.
- `locked` → hláška ve stavovém řádku „Test právě ukládá {kdo}, zkuste to znovu“ a blok se vrátí.
- `not_found` → „Test byl mezitím archivován.“
- Ověření: ručně se dvěma instancemi (stejný test přetažen v obou bez obnovení) se zobrazí dialog
  konfliktu a obě volby fungují.

### 6. Undo / Redo vlastních akcí
- `ui/undo.py`: zásobník `UndoEntry(res_id, before: dict, after: dict)` – jen změněná pole.
- Ctrl+Z vrátí pole přes `DataService.update`. Pokud mezitím test změnil někdo jiný (verze na disku
  ≠ verze po naší akci), zeptá se, zda vrátit jen naše pole.
- Ctrl+Y opakuje vrácenou akci. Zásobník se nemaže syncem, jen restartem aplikace.
- Ověření: přesun → Ctrl+Z → blok je zpět a na disku je původní datum (nová verze); test logiky zásobníku
  v `tests/test_undo.py` (bez Qt).

### 7. Kontextové menu bloku
- Otevřít složku s daty: `os.startfile` v samostatném vlákně, protože nedostupná UNC cesta blokuje;
  chyba se zobrazí hláškou.
- Změnit stav (podmenu se stavy).
- Zrušit test (`cancelled`, s potvrzením).
- Kopírovat cestu ke složce.
- Ověření: každá položka ručně jednou; nedostupná cesta `\\neexistuje\x` nezamrazí okno.

### 8. Režimy a úklid
- TV režim: myš nic nemění (žádné tažení ani kontextové menu se zápisem), jen tooltip.
- Spec kap. 3, 6, 7 doplnit o skutečný stav (fsio/audit, DataService, modul `ui/layout.py`).
- Smazat `docs/plans/faze-1-datova-vrstva.md`, aktualizovat `STATUS.md` a `CLAUDE.md`.
- Ověření: `uv run pytest` celé zeleně + jedno spuštění v TV režimu (tažení nic neudělá).

Mimo tuto fázi (fáze 3): dialog pro nový test a úpravu všech polí, komentáře, popup karta s klikacím
odkazem, správa zařízení, prohlížeč historie, CSV export.

## Body napojení – Qt (PySide6 6.12)

| Vstupní bod | Parametry / návrat | Na co si dát pozor |
|---|---|---|
| `QGraphicsItem.mousePressEvent / mouseMoveEvent / mouseReleaseEvent` | `QGraphicsSceneMouseEvent` (`scenePos()`, `button()`) | Položka dostane move/release jen tehdy, když přijala press (`event.accept()`). Při `scene.clear()` během tažení (sync!) se položka smaže pod rukama → během tažení se překreslení ze syncu **odloží**. |
| `hoverMoveEvent` + `setCursor` | `setAcceptHoverEvents(True)` | Kurzor u okraje vs. uprostřed; hover nefunguje během stisknutého tlačítka. |
| Signály mezi vlákny | `Signal(object, …)` → slot v jiném vlákně | Automaticky queued; posílat neměnné kopie (`dataclasses.replace`), ne sdílené objekty. |
| `QThread` + `moveToThread` | — | Objekt v cílovém vlákně nesmí mít rodiče; ukončení `quit()` + `wait()` v `closeEvent`. |
| `os.startfile(path)` | UNC cesta | Blokuje při nedostupném serveru → vždy mimo GUI vlákno; výjimku předat zpět signálem. |
| `QUndoStack` (Qt) | — | **Nepoužijeme**: undo je asynchronní zápis s možným konfliktem, Qt zásobník počítá se synchronním `undo()`. |
