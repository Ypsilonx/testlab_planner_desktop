# Plánovač zkušebny (Lab Scheduler) – specifikace

## 1. Cíl

Desktopová aplikace pro rezervace zkušebních zařízení a plánování testů pro cca 20 uživatelů. Nahrazuje sdílený
Excel na OneDrivu: Gantt diagram, kontrola kapacit, historie změn, otevírání síťových složek s daty, souběžná
práce více lidí **bez serveru** (jen sdílená SMB složka). Jedna instance běží jako kiosk na TV ve zkušebně.

**Hotovo (MVP)** = lidé plánují v aplikaci místo v Excelu: data z Excelu jsou naimportovaná, 2+ uživatelé
současně editují bez ztráty dat a TV zobrazuje aktuální plán.

**Provoz offline:** cílová síť nemá internet. Aplikace nesmí za běhu používat žádnou online službu (žádné API,
CDN, kontrolu aktualizací, telemetrii, online fonty ani svátky). Jediný síťový prostředek je SMB složka.
`.exe` obsahuje vše potřebné (interpret, Qt pluginy, QSS); fonty se berou systémové (Segoe UI).

## 2. Stack

- Python **3.12** (uv, `.python-version`), GUI **PySide6-Essentials** (Qt6, `QGraphicsView`). Jediná runtime
  závislost. `openpyxl` jen ve vývojové skupině pro jednorázový import z Excelu.
- Data: sdílená složka na SMB, „1 záznam = 1 JSON soubor“ (SQLite přes SMB riskuje poškození databáze).
- Distribuce: `.exe` (PyInstaller / Nuitka), lokální nastavení `%APPDATA%\LabScheduler\settings.json`
  (cesta ke sdílené složce, režim zobrazení).

## 3. Úložiště a integrita dat

```
\\server\lab_planovac\
├── config\equipment.json      # zařízení (s version), editace adminem
├── reservations\res_<id>.json # aktivní a plánované testy, 1 soubor = 1 test
├── reservations\res_<id>.lock # krátkodobý zámek při zápisu (viz 3.2)
├── archive\YYYY\              # archivované testy
└── audit_logs\YYYY-MM_<user>.jsonl  # append-only, každý uživatel jen svůj soubor
```

1. **Atomický zápis:** zápis do `res_<id>.<user>.tmp`, poté `os.replace` na cíl. Nikdy přímý přepis.
2. **Zámek + verze (řeší TOCTOU):** sekvence „vytvoř `.lock` (`os.open(O_CREAT|O_EXCL)`) → načti verzi z disku
   → porovnej s očekávanou → zapiš `version+1` → smaž `.lock`“. Zámek drží jen milisekundy při zápisu, **ne**
   po dobu otevřeného dialogu. Zámek starší než 30 s se považuje za opuštěný (pád klienta) a smí se přebrat.
   Stáří zámku se počítá vůči času serveru, ne vůči hodinám klienta, protože v offline síti se hodiny PC můžou
   rozcházet: porovná se `mtime` zámku s `mtime` čerstvě zapsaného referenčního souboru na téže složce.
   Nesouhlasí-li verze → konflikt → uživateli se nabídne načtení aktuálního stavu.
3. **Retry:** každá I/O operace na SMB opakuje `PermissionError` (sdílení souboru jiným klientem)
   s backoffem (např. 5× 50–800 ms), teprve pak hlásí chybu.
4. **Slučitelné změny bez konfliktu:** přidání komentáře se při změně verze automaticky zopakuje nad čerstvými
   daty (načti → připoj → zapiš), uživatel nic neřeší.
5. **Sync:** pracovní vlákno (ne GUI vlákno – SMB umí zamrznout) každých 5 s projde `reservations/`
   přes `os.scandir()`, porovná `(mtime, size)` s minulým během a hlásí **nové, změněné i zmizelé** soubory
   signálem do GUI. Kvůli cache metadat SMB klienta (`DirectoryCacheLifetime`, výchozí 10 s) je reálné
   zpoždění změn mezi klienty až ~10–15 s – akceptováno.
6. **Mazání:** fyzicky se nemaže; zrušený test má stav `cancelled` (sync i audit zůstávají jednoduché).
7. **Archivace:** test ve stavu `done`/`cancelled` s `end_date` starším než N dní (výchozí 14, konfigurovatelné)
   přesune do `archive/YYYY/` ten klient, který to zjistí první (`os.replace`; neúspěch druhého klienta je
   neškodný). Hotové testy tak zůstanou nějakou dobu vidět v Ganttu (šedě).
8. **Audit log:** událost = 1 řádek JSONL (čas s offsetem, uživatel, akce, id, změněná pole před/po).
   Identita z `getpass.getuser()`.
9. **Výpadek sítě:** při nedostupné složce banner „Offline – jen pro čtení“, poslední načtený stav zůstává
   zobrazen, po obnovení se pokračuje syncem.

## 4. Datový model

**Zařízení** (`equipment.json`: `{"version": n, "items": [...]}`): `id`, `name`, `category`, `capacity`,
`status` ∈ `active | maintenance | broken | retired`. Zařízení se nemaže (rezervace na něj odkazují) – `retired`
ho skryje z Ganttu.

**Rezervace:** `id`, `version`, `equipment_id`, `title`, `start_date`, `end_date`, `slots_used`, `status`,
`phase`, `data_folder` (UNC), `owner`, `updated_at`, `updated_by`, `comments[] {author, time, text}`.
`status` ∈ `tentative | planned | running | paused | done | cancelled`.
Časy ISO 8601 s lokálním offsetem (`datetime.now().astimezone()`).

**Kapacita:** v každém dni musí platit Σ `slots_used` ≤ `capacity`. Protože různí uživatelé píšou různé soubory,
překročení **může vzniknout i v uložených datech** (dva souběžné zápisy) → Gantt dny s překročením trvale
zvýrazní červeně. Při drag & drop / uložení s překročením: varování + potvrzení (záměrný overbooking zůstává možný).

## 5. Zobrazení

| | Pracovní režim (notebook/monitor) | TV režim (kiosk na výšku) |
|---|---|---|
| Ovládání | lišta s filtry, hledáním, akcemi | skryté, jen datum/čas a stav syncu |
| Osa X | 4–6 týdnů, scroll, `Ctrl+kolečko` zoom | aktuální + 2–3 týdny |
| Osa Y | řádky ~36 px na slot | roztažení, aby se vešla všechna zařízení |
| Písmo | 10–11 pt | 14–18 pt tučně, vysoký kontrast |
| Interakce | plná editace | **trvale jen pro čtení** (změny pod účtem kiosku by rozbily audit) |

Přepnutí: `F11`, argument `--tv-mode`, auto při výška > šířka. Rozměry a písma v `ViewConfig` + QSS.

**Gantt:** připnutý levý sloupec (název, tečka stavu zařízení, vytížení dnes `2/4`), připnutá hlavička (KW, dny,
víkendy a státní svátky ČR podbarvené, červená čára „dnes“). Stavy testů: `tentative` šrafa + čárkovaný okraj,
`planned` plná barva, `running` zelený okraj + fáze, `paused` oranžová, `done` šedá, `cancelled` skryté
(zobrazitelné filtrem).

**Interakce:** hover karta (~300 ms, vlastní frameless widget – musí jít na něj najet myší a kliknout
na odkaz složky; existence UNC cesty se ověřuje asynchronně nebo vůbec), otevření složky `os.startfile`,
drag vodorovně = posun data (přichycení na dny), svisle = jiné zařízení, tažení okraje = délka. **Ctrl+Z** vrací
poslední vlastní akce (undo = nový zápis přes zámek a verzi). Dialogy: editace testu a komentáře, správa
zařízení, prohlížeč historie. Export viditelného plánu do CSV (stdlib, otevře Excel).

## 6. Struktura

```
src/lab_scheduler/
├── main.py              # vstup, argumenty (--tv-mode, --data-dir)
├── config.py            # settings.json, ViewConfig
├── models.py            # dataclasses + (de)serializace JSON
├── storage.py           # atomický zápis, zámek, verze, retry, archivace, audit log
├── sync.py              # scandir polling ve vlákně → signály změn
├── capacity.py          # součty slotů po dnech, přiřazení do podřádků (lanes)
├── holidays.py          # státní svátky ČR (vč. Velikonoc)
├── styles/              # desktop.qss, tv_portrait.qss
└── ui/                  # main_window, gantt_view, reservation_item, popup_card, dialogs
tools/import_excel.py    # jednorázový import ze stávajícího Excelu (openpyxl)
tests/                   # storage (2 „klienti“ nad tmp složkou), capacity, models, holidays
```

`models`, `storage`, `sync` (logika), `capacity`, `holidays` neimportují Qt widgety → testovatelné bez GUI.

## 7. Milníky

1. **Datová vrstva:** models, storage (zámek, verze, retry, archiv, audit), capacity, holidays + testy.
2. **Gantt jádro:** zobrazení, sync, drag & drop, resize, undo, Desktop/TV režim.
3. **Interakce a správa:** popup, dialogy, komentáře, správa zařízení, historie, CSV export.
4. **Migrace a nasazení:** kompatibilita schématu mezi verzemi `.exe` (`schema_version` + migrace, zachování
   neznámých polí při uložení, starší klient nad novějšími daty jen čte), import z Excelu, `.exe`, pilotní
   provoz na síťovém disku se 2–3 lidmi, kiosk na TV.

Schéma JSON se do fáze 4 volně mění: je definované jen dataclasses v `models.py`, serializace se odvozuje
z typů a testovací data se generují nástrojem `tools/make_sample_data.py`.

## 8. Otevřené otázky

1. **Granularita:** stačí celé dny? *Návrh: ano.*
2. **`end_date` včetně?** *Návrh: ano (test 14.–22. zabírá i 22.), jak to lidé píšou v Excelu.*
3. **Podřádky:** blok s `slots_used: 2` je vysoký 2 sloty (řádek zařízení = `capacity` × výška slotu, u velké
   kapacity strop)? *Návrh: ano, výška ∝ slotům.*
4. **Struktura stávajícího Excelu** – potřeba ukázka (sloupce, jak jsou zapsaná zařízení a data) pro import.
5. **Distribuce `.exe`:** spouštět ze sdílené složky (snadné aktualizace, ale běžící exe nejde přepsat → launcher
   kopírující do lokálu), nebo instalace na každý PC? Rozhodne se ve fázi 4.
6. **Oprávnění:** správu zařízení smí kdokoli, nebo seznam adminů v `config/`? *Návrh: seznam adminů (měkká
   kontrola v UI, ne bezpečnost).*
