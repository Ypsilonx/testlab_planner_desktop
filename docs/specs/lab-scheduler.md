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

- Python **3.12** (uv, `.python-version`), GUI **PySide6-Essentials** (Qt6, `QGraphicsView`) a **openpyxl**
  (export statistik do Excelu, později i import ze stávajícího Excelu), **holidays** (svátky podle země) – vše bez
  internetu za běhu. Rozhraní česky / anglicky / německy (`gettext`, `docs/specs/vicejazycnost.md`).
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
└── audit_logs\YYYY-MM_<user>_<pc>.jsonl  # append-only, každý klient (uživatel + PC) jen svůj soubor
```

Obecná pravidla tohoto vzoru jsou ve skillu `shared-folder-storage`. Tok dat a záruky: `docs/architecture.md`.

1. **Atomický zápis:** zápis do `<cíl>.<user>_<pc>-<pid>.tmp`, `fsync`, poté `os.replace` na cíl. Nikdy přímý přepis.
2. **Zámek + verze (řeší TOCTOU):** sekvence „vytvoř `.lock` (`os.open(O_CREAT|O_EXCL)`) → načti verzi z disku
   → porovnej s očekávanou → zapiš `version+1` → smaž `.lock`“. Zámek drží jen milisekundy při zápisu, **ne**
   po dobu otevřeného dialogu. Zámek starší než 30 s se považuje za opuštěný (pád klienta) a smí se přebrat.
   Stáří zámku se počítá vůči času serveru, ne vůči hodinám klienta, protože v offline síti se hodiny PC můžou
   rozcházet: porovná se `mtime` zámku s `mtime` čerstvě zapsaného referenčního souboru na téže složce.
   Nesouhlasí-li verze → konflikt → uživateli se nabídne načtení aktuálního stavu.
3. **Retry:** každá I/O operace na SMB opakuje `PermissionError` (sdílení souboru jiným klientem)
   s exponenciálním backoffem s náhodným rozptylem (až 10 pokusů, celkem ~2–3 s), teprve pak hlásí chybu.
4. **Slučitelné změny bez konfliktu:** přidání komentáře se při změně verze automaticky zopakuje nad čerstvými
   daty (načti → připoj → zapiš), uživatel nic neřeší.
5. **Sync:** pracovní vlákno (ne GUI vlákno – SMB umí zamrznout) každých 5 s projde `reservations/`, `tests/`,
   `downtimes/` přes `os.scandir()` a porovná `(mtime_ns, size)` s minulým během; sleduje i `config/*.json`.
   Při jakékoli změně načte všechna aktivní data znovu (desítky až stovky souborů = ms) a pošle je signálem
   do GUI. Kvůli cache metadat SMB klienta (`DirectoryCacheLifetime`, výchozí 10 s) je reálné zpoždění změn
   mezi klienty až ~10–15 s – akceptováno.
6. **Mazání:** fyzicky se nemaže; zrušený test má stav `cancelled` (sync i audit zůstávají jednoduché).
7. **Archivace:** test ve stavu `done`/`cancelled` s `end_date` starším než N dní (výchozí 14, konfigurovatelné)
   přesune do `archive/YYYY/` ten klient, který to zjistí první (pod zámkem přes `os.rename` – cíl nesmí
   existovat, takže archivuje právě jeden). Hotové testy tak zůstanou nějakou dobu vidět v Ganttu (šedě).
8. **Audit log:** událost = 1 řádek JSONL (čas s offsetem a mikrosekundami, uživatel, PC, akce, id, změněná
   pole `[před, po]`; u komentářů jen nově přidané). Identita z `getpass.getuser()` a `socket.gethostname()`.
9. **Výpadek sítě:** při nedostupné složce banner „Offline – jen pro čtení“, poslední načtený stav zůstává
   zobrazen, po obnovení se pokračuje syncem.

## 4. Datový model

**Zařízení** (`equipment.json`: `{"version": n, "items": [...]}`): `id`, `name`, `category`, `capacity`,
`status` ∈ `active | maintenance | broken | retired`. Zařízení se nemaže (rezervace na něj odkazují) – `retired`
ho skryje z Ganttu.

**Projekty** (`projects.json`): `id`, `name`, `color` (výplň bloků), `active`. **Stavy provozu**
(`test_states.json`): `id`, `name`, `icon` (emoji) – konfigurovatelný seznam (Příprava, Měření, Čeká na vzorky,
Čeká na klimu, Porucha, Zastaveno, Vyhodnocení); chybí-li soubor, platí výchozí seznam z kódu. **Účely**
(`purposes.json`: Hlavní test, Měření před/během/po, Klima, Kondicionování, Vizuální kontrola) a **osoby**
(`people.json`: `id`, `name`, `active`) stejně. Všechny konfigurační seznamy mají verzi, zámek a audit
(`Storage.save_config`).

**Nedostupnost** (`downtimes/dt_<id>.json`, návrh v `docs/specs/nedostupnost.md`): `id`, `version`,
`equipment_ids[]`, `start_date`, `end_date` (včetně), `kind_id`, `note`, `cancelled` (smazání z UI), `owner`,
`updated_at`, `updated_by`. **Druhy nedostupnosti** (`downtime_kinds.json`): `id`, `name`, `color`, `active`
(výchozí Dovolená, Kalibrace, Servis). Test do nedostupnosti jde naplánovat – jen upozornění.

**Test** (`tests/test_<id>.json`, návrh v `docs/specs/test-a-rezervace.md`): `id`, `version`, `title`, `project_id`,
`requester` (žadatel), `processor` (zpracovatel), `order_number`, `samples`, `procedure`, `data_folder` (UNC), `note`,
`owner`, `updated_at`, `updated_by`, `comments[] {author, time, text}`.

**Rezervace** (`reservations/res_<id>.json`, jedno zařízení pro test): `id`, `version`, `test_id`, `equipment_id`,
`purpose_id`, `start_date`, `end_date`, `slots_used`, `status` (životní cyklus), `state_id` (stav provozu),
`responsible` (osoba), `note`, `owner` (kdo založil), `updated_at`, `updated_by`.
`status` ∈ `tentative | planned | running | paused | done | cancelled`.
Časy ISO 8601 s lokálním offsetem (`datetime.now().astimezone()`).

**Povinná pole:** test – název, projekt; rezervace – zařízení, účel, od, do, sloty, stav. **Doporučená:** žadatel,
zpracovatel, číslo zakázky, vzorky, norma/postup, složka s daty, odpovědná osoba rezervace (chybějící → odznak „!“).
Pravidla a české popisky jsou v `models.py` (`TEST_*`, `RESERVATION_*`); kontroluje je dialog, ne načítání souborů.

**Kapacita:** v každém dni musí platit Σ `slots_used` ≤ `capacity`. Protože různí uživatelé píšou různé soubory,
překročení **může vzniknout i v uložených datech** (dva souběžné zápisy) → Gantt dny s překročením trvale
zvýrazní červeně. Při drag & drop / uložení s překročením: varování + potvrzení (záměrný overbooking zůstává možný).

## 5. Zobrazení

| | Pracovní režim (notebook/monitor) | TV režim (kiosk na výšku) |
|---|---|---|
| Ovládání | lišta s akcemi (filtry a hledání – fáze 3) | skrytá lišta, tlačítko „Dnes“ v hlavičce |
| Osa X | 4–6 týdnů, scroll, `Ctrl+kolečko` zoom | aktuální + 2–3 týdny |
| Osa Y | řádky ~36 px na slot | roztažení, aby se vešla všechna zařízení |
| Písmo | 10–11 pt | 14–18 pt tučně, vysoký kontrast |
| Interakce | plná editace | **trvale jen pro čtení** (změny pod účtem kiosku by rozbily audit) |

Přepnutí: `F11`, argument `--tv-mode`, auto při výška > šířka. Rozměry, písma a barvy v `config.py`
(`ViewConfig` `DESKTOP` / `TV`); TV dopočítá šířku dne na 4 týdny a výšku slotů na výšku obrazovky.

**Gantt:** připnutý levý sloupec (název, tečka stavu zařízení, vytížení dnes `2/4`), připnutá hlavička (KW, dny,
víkendy a státní svátky země laboratoře podbarvené, červená čára „dnes“). Stavy testů: `tentative` šrafa + čárkovaný okraj,
`planned` plná barva, `running` zelený okraj + fáze, `paused` oranžová, `done` šedá, `cancelled` skryté
(zobrazitelné filtrem).

**Interakce (stav po fázi 2):**
- Najetí na blok: karta s detaily testu a seznamem jeho rezervací (zpoždění `CARD_SHOW_DELAY_MS`, odkaz na složku
  otevírá `os.startfile` mimo GUI vlákno), obrys všech bloků téhož testu.
- Tažení bloku = posun termínu (přichycení na dny) / jiné zařízení, tažení okraje = délka, `Esc` zruší;
  při přetížení nebo poruše zařízení potvrzení.
- Dvojklik na blok = dialog testu (údaje testu + tabulka rezervací, komentáře); dvojklik / tažení přes prázdné
  dny nebo `Ctrl+N` = nový test nebo doplnění rezervace k existujícímu testu.
- Pravé tlačítko: na bloku stav provozu, životní cyklus, složka, zrušení rezervace / testu; na názvu zařízení
  jeho stav. „Nastavení…“ = zařízení, projekty, stavy provozu, účely, osoby (vyřazení místo mazání).
- **Ctrl+Z / Ctrl+Y** vrací / opakuje vlastní akce relace – nový zápis jen změněných polí přes zámek a verzi.
- Souběžná změna: různá pole se sloučí, o kolizi stejného pole rozhodne uživatel; zámek / výpadek → „Zkusit znovu“.
- **Nedostupnost zařízení:** podbarvení dnů barvou druhu + pruh nahoře řádku (jako přetížení; to má přednost).
  Zadání tažením přes víc řádků, `Shift`+tažením, z menu zařízení nebo v Nastavení → Nedostupnost.
- Dvojklik na zařízení = jeho úprava v Nastavení; `F1` = nápověda; TV: posun plánu tažením kdekoli.
- Fáze 3: prohlížeč historie (audit), filtry a hledání, export do CSV, tmavý režim.

## 6. Struktura

```
src/lab_scheduler/
├── main.py              # vstup, argumenty (--tv-mode, --data-dir), světlé schéma
├── config.py            # ViewConfig (DESKTOP/TV), barvy, interval syncu, settings.json
├── models.py            # dataclasses = jediná definice schématu JSON
├── serialization.py     # obecný převod dataclass ⇄ JSON podle typových anotací
├── fsio.py              # atomický zápis, retry s jitterem, souborový zámek, čas serveru
├── audit.py             # audit log (JSONL po klientech)
├── storage.py           # testy, rezervace, konfigurace: verze, konflikty, slučování, archivace
├── sync.py              # DirectoryScanner – detekce změn (bez Qt)
├── capacity.py          # vytížení po dnech, přetížení, rozvržení do podřádků (lanes)
├── i18n.py              # jazyk rozhraní (gettext): _(), pgettext, plural, formáty data / procent
├── lab_calendar.py      # svátky podle země laboratoře (knihovna holidays)
├── locale/{en,de}/LC_MESSAGES/lab_scheduler.po   # překlady (msgid = čeština); .mo z tools/translate.py
├── editing.py           # změněná pole, sloučení se souběžnou změnou, validace dialogu
├── undo.py              # historie Zpět / Znovu (jen změněná pole před/po)
├── config_edit.py       # slučování konfiguračních seznamů po položkách
├── downtime.py          # nedostupné dny zařízení, překryv s plánovaným testem
├── day_schedule.py      # rozvrh dne hodinových zařízení: rezervace dne, souběh v čase, podřádky
├── stats.py             # statistiky: kategorie dnů, vytížení, tabulky přehledu (+ archiv)
├── stats_excel.py       # export statistik do Excelu (openpyxl)
└── ui/
    ├── main_window.py   # okno, lišta, stavový řádek, rychlé zápisy (přetažení, menu)
    ├── data_service.py  # synchronizace i zápisy ve vlákně, výsledky signály
    ├── layout.py        # rozvržení řádků Ganttu (bez Qt)
    ├── gantt_view.py    # QGraphicsView: mřížka, hlavička a sloupec, zoom, tažení, menu
    ├── equipment_card.py                                   # karta zařízení v levém sloupci (+ tlačítko ⏱ Rozvrh dne)
    ├── day_view.py, day_axis.py, day_details.py            # rozvrh dne po čtvrthodinách: pohled, nerovnoměrná osa, panel detailů
    ├── reservation_item.py, block_style.py, block_info.py  # blok rezervace: vzhled, údaje testu
    ├── popup_card.py, legend.py, side_panel.py             # karta po najetí, legenda ve vysouvacím panelu
    ├── test_dialog.py, reservation_table.py, test_picker.py, combos.py  # dialog testu a jeho části
    ├── block_menu.py, explorer.py                          # kontextové menu bloku, otevření složky
    ├── admin_dialog.py, config_lists.py, lab_settings.py   # Nastavení (číselníky, země laboratoře), ukládání se sloučením
    ├── downtime_dialog.py, downtime_list.py                # nedostupnost: dialog, ukládání, záložka v Nastavení
    ├── help_dialog.py                                      # nápověda F1
    ├── stats_dialog.py, stats_pdf.py                       # okno Statistiky, export do PDF
    └── history.py, save_errors.py                          # Ctrl+Z / Ctrl+Y, hlášky při neúspěšném uložení
tools/make_sample_data.py  # ukázková data do .devdata/
tools/translate.py         # extract (texty z kódu → .po en/de), compile (.po → .mo)
tools/import_excel.py      # jednorázový import ze stávajícího Excelu (fáze 4)
tests/                     # logika bez Qt (storage se 2 klienty, editing, undo, config_edit …); továrny v factories.py
```

Vše mimo `ui/` a `main.py` neimportuje Qt → testovatelné bez GUI.

## 7. Milníky

1. **Datová vrstva:** models, storage (zámek, verze, retry, archiv, audit), capacity + testy. ✅
   Prototyp Ganttu jen pro čtení (zobrazení, sync, zoom, Desktop/TV režim). ✅
2. **Editace a správa:** svátky, zápisy ve vlákně, test s více rezervacemi, karta, dialogy, komentáře, drag & drop,
   resize, konflikty v UI, Ctrl+Z, kontextová menu, Nastavení, TV jen pro čtení. ✅
   Doladění: nedostupnost zařízení, karty zařízení, nápověda F1, posun v TV. ✅
   Statistiky a export do Excelu / PDF (`docs/specs/statistiky.md`). ✅
   Další: hodinový režim pro vybraná zařízení (měření).
3. **Přehled a pohodlí:** prohlížeč historie (audit), filtry a hledání, CSV export, správa adminů, tmavý režim.
4. **Migrace a nasazení:** kompatibilita schématu mezi verzemi `.exe` (`schema_version` + migrace, zachování
   neznámých polí při uložení, starší klient nad novějšími daty jen čte), import z Excelu, `.exe`, pilotní
   provoz na síťovém disku se 2–3 lidmi, kiosk na TV.

Schéma JSON se do fáze 4 volně mění: je definované jen dataclasses v `models.py`, serializace se odvozuje
z typů a testovací data se generují nástrojem `tools/make_sample_data.py`.

## 8. Otevřené otázky

Rozhodnuto: plánuje se po **celých dnech**, `end_date` je **včetně**, blok je vysoký **`slots_used` slotů**
(řádek zařízení = kapacita × výška slotu, při přetečení vyšší).

4. **Struktura stávajícího Excelu** – potřeba ukázka (sloupce, jak jsou zapsaná zařízení a data) pro import.
5. **Distribuce `.exe`:** spouštět ze sdílené složky (snadné aktualizace, ale běžící exe nejde přepsat → launcher
   kopírující do lokálu), nebo instalace na každý PC? Rozhodne se ve fázi 4.
6. **Oprávnění:** správu zařízení smí kdokoli, nebo seznam adminů v `config/`? *Návrh: seznam adminů (měkká
   kontrola v UI, ne bezpečnost).*
