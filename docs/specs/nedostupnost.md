# Nedostupnost zařízení (dovolená, kalibrace, servis)

## Cíl

Řízeně označit, že jedno nebo více zařízení je v daném intervalu nedostupné (dovolená, kalibrace,
servis …). V Ganttu se to zvýrazní **stejnou formou jako konflikt** (podbarvené dny v řádku + pruh
nahoře), jen jinou barvou podle druhu – ať se nedostupnost nezamění s přetížením.

**Hotovo, když:** tažením přes buňky plánu (obdélník přes 1+ řádků), pravým tlačítkem na zařízení
nebo v Nastavení zadám druh, interval a 1+ zařízení; po uložení to všichni klienti do intervalu sync uvidí podbarvené, karta po najetí
ukáže druh a poznámku a nedostupnost jde upravit / zrušit.

## Klíčová rozhodnutí

| Rozhodnutí | Volba | Trade-off |
|---|---|---|
| Uložení | vlastní záznamy `downtimes/<id>.json` (jako rezervace: verze, zámek, audit) | víc souborů než jeden seznam v `config/`, ale souběžné úpravy různých nedostupností nekolidují a celé API `Storage.create/save/update` už existuje |
| Více zařízení | jeden záznam = `equipment_ids: list[str]` + interval | „celozávodní dovolená“ je jeden záznam, ne 15; úprava zařízení v seznamu = úprava jednoho záznamu |
| Druh | **konfigurovatelný seznam** `config/downtime_kinds.json` (název, barva, aktivní) – správa v Nastavení jako projekty; výchozí dovolená, kalibrace, servis | stejný mechanismus jako stavy provozu / projekty (`ConfigSaver`, slučování), barvu vybírá uživatel |
| Vztah k testům | **zvýraznění + upozornění** při uložení testu do nedostupného intervalu (uložit půjde – potvrzeno) | komory často jedou i přes dovolenou – tvrdý zákaz by překážel |
| Smazání | v UI tlačítko „Smazat“ (bez Ctrl+Z – potvrzeno); uvnitř příznak `cancelled` jako u testů | uživatel vidí prosté smazání, audit si pamatuje kdo a kdy |
| Zadávání | 1) **tažení v plánu** jako výběr buněk v Excelu: obdélník přes ≥ 2 řádky → dialog nedostupnosti; v 1 řádku zůstává nový test, **Shift+tažení = nedostupnost** (potvrzeno); 2) pravé tlačítko na zařízení → „Přidat nedostupnost…“; 3) záložka „Nedostupnost“ v Nastavení = tabulka všech, úprava dvojklikem. Dialog: druh, od–do, zaškrtávací seznam zařízení (předvybrané z výběru), poznámka | výběr je souvislý obdélník; nesousední zařízení se doklikají v dialogu |
| Vykreslení | `drawBackground`: podbarvení dnů v řádku barvou druhu (pod bloky), pruh nahoře řádku; přednost má konflikt (červená) | překryv konfliktu a nedostupnosti ukáže konflikt, nedostupnost je v kartě/tooltipu |

## Datový model (`models.py`)

```
DowntimeKind: id, name, color="#…", active=True        # config/downtime_kinds.json (DowntimeKindConfig)
Downtime: id, equipment_ids: list[str], start_date, end_date (včetně), kind_id, note="",
          cancelled: bool=False, version, created_by, updated_by, updated_at   # jako Reservation
Snapshot.downtimes: dict[str, Downtime]
```

## Struktura modulů

- `models.py`, `serialization.py` – nové dataclasses + (de)serializace.
- `storage.py` – kind `downtimes` v `ensure_layout` a `load_snapshot`; archivace starých (po skončení + 14 dní) jako u rezervací.
- `downtime.py` (bez Qt) – `downtimes_by_day(equipment_id, …)`, `overlapping(downtimes, equipment_id, start, end)` pro upozornění. Unit testy.
- `ui/layout.py` – `RowLayout.downtime_days: dict[date, DowntimeKind]`.
- `ui/gantt_view.py` – podbarvení + pruh (i v TV, jen pro čtení); tooltip po najetí na podbarvený den; výběr obdélníkem přes víc řádků → signál `downtime_requested(equipment_ids, od, do)`.
- `ui/downtime_dialog.py` – dialog přidání/úpravy; `ui/admin_dialog.py` + `ui/config_lists.py` – záložka „Druhy nedostupnosti“ (název, barva) a záložka se seznamem nedostupností.
- `ui/main_window.py` – položka v menu zařízení; upozornění při uložení testu.
- `config.py` – průhlednost podbarvení (`DOWNTIME_ALPHA`), výška pruhu; barva je z druhu.
- `tools/make_sample_data.py` – pár ukázkových nedostupností.

## Nápověda (F1)

Shift+tažení je skrytá zkratka → přibude klasická nápověda: tlačítko **„Nápověda“ (F1)** v liště
otevře okno se záložkami *Ovládání myší* (tažení, Shift+tažení, dvojklik, pravé tlačítko, kolečko),
*Klávesové zkratky* (generuje se z akcí okna, ať nezastará), *Barvy a značky* (odkaz na legendu,
konflikt vs. nedostupnost) a *TV režim*. Text v `ui/help_dialog.py` (HTML), bez online zdrojů.

## Otevřené otázky

- Žádné.
