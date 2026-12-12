# Plán – Fáze 2: Editace, projekty, informace o testu

Navazuje na prototyp (jen čtení). Spec: `docs/specs/lab-scheduler.md`. Zbylé tasky fáze 1 (svátky, úklid
dokumentace) jsou zařazené sem.

**Hotovo** = v pracovním režimu jde test vytvořit, upravit, přetáhnout, změnit mu délku, stav a vrátit změnu
(Ctrl+Z). Bloky mají barvy projektů a u Ganttu je legenda. Po najetí myší se zobrazí karta s detaily.
Zařízení a projekty jde spravovat v aplikaci. Druhá instance změny do ~5 s uvidí a souběžná změna skončí
srozumitelnou hláškou. TV režim zůstává jen pro čtení.

Fáze je velká, proto má **kontrolní body** (⏸), kde se aplikace prakticky vyzkouší a doladí.

## Klíčová rozhodnutí

**A. Barvy a styl bloku (k potvrzení):** každá informace má vlastní vizuální kanál, aby se nepletly.
- **Výplň = barva projektu**, zvolená ve správě projektů.
- **Styl = životní cyklus testu:**
  - `tentative` (předběžně naplánováno): šrafa + čárkovaný okraj,
  - `planned`: plná výplň,
  - `running`: tlustý zelený okraj,
  - `paused`: tlustý oranžový okraj,
  - `done`: ztlumená výplň,
  - `cancelled`: skryté.
- **Aktuální stav provozu** („Měření“, „Porucha“, „Zastaveno“, „Čeká na klimu“ …) = emoji před názvem testu (barva patří jen projektu)
  na bloku a jeho název v textu. Seznam stavů je konfigurovatelný (soubor na sdíleném disku, s barvou),
  takže nový stav nevyžaduje novou verzi aplikace.
- **Text** má automaticky bílou nebo tmavou barvu podle světlosti výplně (projekty můžou mít libovolnou
  barvu, čitelnost musí zůstat).
- **Chybí doporučené pole** → malý odznak „!“ v rohu bloku.
- **Legenda:** vysouvací panel vpravo (desktop i TV; najetí = náhled, klik/📌/F2 = připnout) se seznamem projektů, stylů
  životního cyklu a stavů provozu.

**B. Zápisy mimo GUI vlákno:** `SyncWorker` se rozšíří na `DataService` (QObject ve stejném `QThread`).
Ten zpracovává polling i zápisy postupně jeden po druhém. GUI blok hned zobrazí jako „ukládá se“; při
chybě se blok vrátí zpět a zobrazí se hláška.

**C. Konfigurační seznamy** (`config/equipment.json`, `config/projects.json`, `config/test_states.json`)
mají stejný mechanismus: verze, zámek, audit. Ukládají se obecnou metodou `Storage.save_config(name, cfg)`.

## Tasky

### 1. Svátky ČR ✅
`holidays.py` (výpočet Velikonoc offline), podbarvení v Ganttu, tooltip v hlavičce s datem, KW a názvem svátku.

### 2. Datový model v2 – projekty, stavy provozu, pole testu ✅
- `Project(id, name, color, active=True)`, `ProjectConfig(version, items)`.
- `TestState(id, name, icon)` (emoji místo barvy – barva patří projektu), `TestStateConfig(version, items)`. Výchozí seznam je k potvrzení.
- `Reservation`: `project_id` (povinné), `state_id` (nahrazuje volný text `phase`), nová pole podle
  seznamu povinných a doporučených položek (k potvrzení).
- `FIELD_RULES` v `models.py`: povinná / doporučená pole; `missing_recommended(res) -> list[str]`.
- `Storage.save_config` / `load_config` (obecně pro všechny tři seznamy), generátor ukázkových dat
  vytvoří projekty a stavy.
- Ověření: testy round-trip nových tříd, `missing_recommended`, verze a konflikt u `save_config`.

### 3. Vykreslení v2 + legenda ✅
- Blok podle rozhodnutí A, automatický kontrast textu, odznak „!“.
- `ui/legend.py`: legenda ve vysouvacím panelu `ui/side_panel.py`, barvy z dat.
- Ověření: screenshot desktop + TV, všechny kombinace stylů jsou čitelné.

### 4. Popup karta po najetí myší ✅ (+ tlačítko „Dnes“ v rohu hlavičky v TV)
- `ui/popup_card.py`: vlastní frameless widget po ~300 ms. Zůstane otevřený, když na něj přejedete myší.
  Obsah: název, projekt (barevně), zařízení, termín a délka, sloty, stav + stav provozu, povinná a vyplněná
  doporučená pole, chybějící doporučená pole (šedě), poslední komentář a **klikací odkaz na složku**
  (`os.startfile` ve vlákně).
- Nahradí dočasný tooltip; v TV režimu je karta větší a bez odkazu.
- Ověření: ručně – karta se neblikne při přejetí přes blok, odkaz otevře složku a nedostupná cesta nezamrazí okno.

⏸ **Kontrolní bod 1:** vzhled, legenda, karta, čitelnost na notebooku a TV.

### 5. `DataService` – fronta zápisů ve vlákně ✅
- `ui/data_service.py` nahradí `sync_worker.py`:
  - metody (vrací hned `request_id`): `poll()`, `save(res)`, `create(res)`, `update(res_id, mutate)`
    (funkce měnící čerstvě načtený záznam), `save_config(name, cfg)`, `stop()`,
  - signály: `data_loaded`, `failed`, `saved(request_id, obj)`,
    `save_failed(request_id, kind, message, current)` (`kind` = `conflict | locked | not_found | io`).
- Po úspěšném zápisu se hned spustí `poll()`.
- Ověření: zápis nezablokuje okno ani při ručně vytvořeném cizím `.lock`.

### 6. Dialog testu – nový i úprava ✅
- `ui/test_dialog.py`: formulář se všemi poli, povinná označená `*`. Bez povinných nejde uložit, chybějící
  doporučená se jen žlutě zvýrazní. Projekt, zařízení a stav provozu jsou výběry z konfigurace.
  Komentáře: seznam + přidání nového (přes `update`, slučitelné).
- Vytvoření testu:
  - tlačítko „Nový test“ (`Ctrl+N`),
  - dvojklik do prázdného místa řádku (předvyplní zařízení a den),
  - tažení přes prázdné dny (předvyplní rozsah).
- Úprava: dvojklik na blok.
- Ověření: vytvoření i úprava se uloží a druhá instance je uvidí; bez povinného pole nejde uložit.

### 7. Přetažení bloku (posun v čase a mezi zařízeními) ✅
- Ruční zpracování myši v `GanttView` (jako výběr dnů): přichycení na dny a řádky, `Esc` zruší. Náhled konfliktu
  kapacity (`capacity.conflict_days`) červeně.
- Po puštění: při překročení kapacity a u zařízení `broken`/`maintenance` se zeptá na potvrzení, pak `save`.
- `GanttView.day_at(x)`, `row_at(y)`. Během tažení se překreslení ze syncu odloží.
- Ověření: přesun se uloží (nové datum/zařízení, `version+1`), druhá instance ho uvidí.

### 8. Změna délky tažením za okraj ✅
- `SizeHorCursor` u okraje bloku (~6 px), minimum 1 den, kontrola kapacity jako u přesunu.
- Ověření: prodloužení i zkrácení z obou stran se uloží.

### A1. Test + rezervace: model, úložiště, generátor ✅
- Podle `docs/specs/test-a-rezervace.md`: `Test`, `Purpose`, `Person`, štíhlá `Reservation` (`test_id`, `purpose_id`).
- `storage.py`: obecné operace nad záznamem (rezervace i test), `tests/`, `Snapshot` s testy, účely a osobami,
  archivace testu bez aktivních rezervací. `DataService` skenuje i `tests/`.
- Gantt, karta a legenda minimálně napojené (název a projekt z testu); dialog do A3 vypnutý.
- Ověření: testy souběhu nad testem i rezervací; aplikace načte nová ukázková data, přetahování funguje.

### A2. Zobrazení testu s více rezervacemi ✅
- Text bloku „název · účel“, karta se seznamem rezervací testu, zvýraznění sourozenců po najetí.
- Ověření: screenshot – test se 4 rezervacemi, zvýraznění a karta.

### A3. Dialog testu s tabulkou rezervací ✅
- Test nahoře, tabulka rezervací dole, „+ Přidat zařízení“; nová rezervace z Ganttu → nový test / k existujícímu.
- Ověření: založení testu se 3 rezervacemi, přidání měření k existujícímu testu, souběžná úprava testu.

### 9. Konflikty a chybové stavy v UI ✅
- `conflict` → dialog „Test mezitím změnil {kdo} ({kdy})“ s volbami [Zobrazit aktuální] / [Přepsat mou změnou].
- `locked` → hláška „Test právě ukládá {kdo}“, blok se vrátí. `not_found` → „Test byl mezitím archivován.“
- Ověření: ručně se dvěma instancemi.

### 10. Undo / Redo ✅
- `undo.py` (logika bez Qt) + `ui/history.py`: `UndoEntry` = akce uživatele ze změn záznamů (jen změněná pole
  před/po); vrácení zapíše jen tato pole na aktuální stav přes rychlé ukládání (sloučení, opakování).
  Když stejné pole mezitím změnil někdo jiný, zeptá se. Ctrl+Y opakuje. Založená rezervace se vrací zrušením.
- Ověření: přesun → Ctrl+Z → na disku původní datum; `tests/test_undo.py` (logika bez Qt).

### 11. Kontextové menu bloku ✅
- Otevřít složku, změnit stav provozu (podmenu z konfigurace), změnit životní cyklus, upravit…, zrušit test
  (s potvrzením), kopírovat cestu.
- Ověření: každá položka ručně jednou.

⏸ **Kontrolní bod 2:** práce s plánem jako v provozu (2 instance, souběžné úpravy).

### 12. Správa zařízení, projektů, stavů provozu, účelů a osob ✅
- `ui/admin_dialogs.py`: tabulky s přidáním a úpravou.
  - zařízení: název, kategorie, kapacita, stav (v provozu / údržba / porucha / vyřazeno), pořadí,
  - projekty: název, barva (výběr barvy), aktivní,
  - stavy provozu: název, barva, pořadí.
- Mazání se nahrazuje vyřazením (`retired` / `active=False`), protože testy na položky odkazují.
- Rychlá změna stavu zařízení i z kontextového menu levého sloupce.
- Ověření: změna kapacity a stavu zařízení se projeví v Ganttu obou instancí; souběžná úprava = konflikt.

### 13. Režimy a úklid
- TV režim: myš nic nemění (bez tažení a editace), jen karta.
- Spec (kap. 4–6), `docs/architecture.md`, `STATUS.md`, `CLAUDE.md` podle skutečného stavu; smazat plán fáze 1.
- Ověření: `uv run pytest` zeleně + spuštění v TV režimu.

Mimo tuto fázi (fáze 3): prohlížeč historie (audit), filtry a hledání, CSV export, správa adminů,
**tmavý režim** (výchozí zůstává světlý kvůli čitelnosti; druhá sada barev v `config.py` + přepínač).

## Body napojení – Qt (PySide6 6.12)

| Vstupní bod | Parametry / návrat | Na co si dát pozor |
|---|---|---|
| `QGraphicsItem.mousePress/Move/ReleaseEvent` | `QGraphicsSceneMouseEvent` | Move/release přijde jen po `accept()` pressu. `scene.clear()` ze syncu během tažení smaže položku → překreslení odložit. |
| `hoverEnter/Move/LeaveEvent` | `setAcceptHoverEvents(True)` | Popup: zpoždění `QTimer.singleShot`, zrušit při odchodu; karta nesmí zavřít sama sebe, když na ni přejede myš (leave bloku ≠ zavřít). |
| Frameless popup | `Qt.ToolTip` / `Qt.FramelessWindowHint \| Qt.Tool` | `Qt.ToolTip` okno nebere myš → pro klikací odkaz `Tool` + `WA_ShowWithoutActivating`. |
| Signály mezi vlákny | `Signal(object, …)` | Automaticky queued; posílat kopie (`dataclasses.replace`). |
| `QColorDialog.getColor` | → `QColor` (`isValid()`) | Zrušení vrací neplatnou barvu. |
| `os.startfile(path)` | UNC cesta | Blokuje při nedostupném serveru → mimo GUI vlákno. |
| `QUndoStack` | — | **Nepoužijeme**: undo je asynchronní zápis s možným konfliktem. |

## Potvrzeno

Rozhodnutí A (výplň = projekt), výchozí stavy provozu a pole testu podle návrhu (poznámka je volitelná,
ne doporučená – její absence nemá vyvolat „!“). Úprava podle sloupců Excelu = změna `REQUIRED_FIELDS` /
`RECOMMENDED_FIELDS` / polí `Reservation` v `models.py`.
