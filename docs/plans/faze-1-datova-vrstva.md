# Plán – Fáze 1: Datová vrstva

Spec: `docs/specs/lab-scheduler.md`. Pro otevřené otázky 1–3 platí návrhy ze specu: celé dny, `end_date` včetně,
výška bloku ∝ `slots_used`.

**Hotovo** = `uv run pytest` projde včetně testu, kde 2 „klienti“ (dvě instance `Storage`, různí uživatelé)
souběžně ve vláknech zapisují do stejné tmp složky a žádná změna se neztratí.

Žádný modul v této fázi neimportuje Qt.

## Úprava struktury proti specu

`storage.py` by byl příliš velký, proto ho rozdělím na tři moduly:
- `fsio.py` – nízkoúrovňové primitivy (atomický zápis, zámek, retry, čas serveru) bez znalosti domény,
- `audit.py` – audit log,
- `storage.py` – doménové operace nad rezervacemi a zařízeními.

Audit soubor se jmenuje `YYYY-MM_<user>_<pc>.jsonl`. Stejný uživatel tak může být přihlášený na dvou PC
a řádky se mu v souboru neprolnou. Spec kap. 3 a 6 se upraví v tasku 7.

## Tasky

### 1. `models.py` + `serialization.py` – datové třídy a (de)serializace
Schéma se během vývoje ještě bude měnit, proto je definované **jen v dataclasses**. Převod do JSON a zpět
se odvozuje z typových anotací, takže přidat, přejmenovat nebo smazat pole znamená změnit jeden řádek.
- `serialization.py` (obecné, bez domény): `to_dict(obj) -> dict`, `from_dict(cls, data, path="") -> T`.
  Podporuje `str/int/float/bool`, `date`, `datetime`, `StrEnum`, `X | None`, `list[X]`, `dict[str, X]`,
  vnořené dataclasses a `Any`. Chybějící pole bez defaultu nebo špatný typ vyhodí `ModelError` s cestou
  (např. `comments[0].time`). Neznámé klíče se ve vývoji ignorují.
- `models.py`: `EquipmentStatus`, `ReservationStatus` (`StrEnum`), `Equipment`, `EquipmentConfig(version, items)`,
  `Comment`, `Reservation`, `AuditEntry`. Doménové invarianty se kontrolují v `__post_init__`
  (`capacity ≥ 1`, `slots_used ≥ 1`, `end_date ≥ start_date`). Dále `new_reservation_id()`, `now_local()`.
- `tests/factories.py`: továrny `make_equipment(**overrides)`, `make_reservation(**overrides)`. Jsou to jediná
  místa, kde testy skládají data.
- `tools/make_sample_data.py`: vygeneruje ukázkovou datovou složku (výchozí `.devdata/`, gitignore)
  se zařízeními a rezervacemi kolem dnešního data. Po změně schématu se data vygenerují znovu místo
  ručních úprav JSON. Odmítne zapsat do složky, kterou sám nevytvořil (ochrana sdíleného disku).
- Ověření: `tests/test_models.py` – round-trip objekt → JSON → objekt je shodný, chybné vstupy vyhodí
  `ModelError` se správnou cestou, defaulty se doplní; generátor jednou proběhne a jeho výstup jde načíst.

Kompatibilita schématu mezi verzemi `.exe` (`schema_version`, migrace, zachování neznámých polí) **až ve fázi 4
před pilotem**. Do té doby nejsou ostrá data a testovací se prostě vygenerují znovu.

### 2. `fsio.py` – atomický zápis, zámek, retry
- `retry_io(fn, *args, attempts=5, base_delay=0.05)` – opakuje `PermissionError` s exponenciálním backoffem.
- `atomic_write_json(path, data)` – zápis do `<name>.<user>-<pid>.tmp`, `fsync`, `os.replace`; vše přes `retry_io`.
- `read_json(path) -> Any` – načte celý soubor a hned ho zavře (otevřený soubor blokuje `os.replace` ostatním).
- `server_now(dir) -> float` – zapíše vlastní `.clock_<user>_<pc>` do `dir` a vrátí jeho `mtime` (čas serveru).
- `file_lock(path, owner, timeout=3.0, stale_after=30.0)` (context manager) → `LockTimeoutError(owner_info)`.
  Zámek vzniká přes `os.open(O_CREAT|O_EXCL)` a obsahuje owner, PC a náhodný token. Opuštěný zámek se přebírá
  přes `os.rename` na unikátní jméno (projde jen jeden klient). Kdo rename vyhraje, zkontroluje token, jestli
  nepřejmenoval cizí čerstvý zámek.
- Ověření: `tests/test_fsio.py` – po zápisu nezbude `.tmp`; druhý zámek čeká a vyprší; zámek se starým
  `mtime` (nastaveným přes `os.utime`) se převezme; `retry_io` přežije 2× `PermissionError`.

### 3. `audit.py` + `storage.py` – doménové operace
- `AuditLog(dir, user, pc)`: `append(entry)` (jeden `write` celého řádku + flush), `read_month(year, month) -> list[AuditEntry]`
  (slije soubory všech uživatelů, seřadí podle času, rozbité řádky přeskočí).
- `Storage(root, user, pc)`:
  - `ensure_layout()`, `load_equipment() -> EquipmentConfig`, `save_equipment(cfg) -> EquipmentConfig`.
  - `load_all_reservations() -> tuple[dict[str, Reservation], list[str]]` – vrací rezervace a chyby
    (rozbité soubory se přeskočí, nespadne celé načtení).
  - `create_reservation(res) -> Reservation`.
  - `save_reservation(res) -> Reservation` – pod zámkem porovná `res.version` s diskem →
    `ConflictError(current)`, `NotFoundError` (mezitím archivováno).
  - `update_reservation(id, mutate: Callable[[Reservation], None], retries=3) -> Reservation` – načti, uprav,
    ulož; při konfliktu zopakuje (použije se pro komentáře a undo).
  - `archive_finished(today, after_days=14) -> list[str]` – přesun pod zámkem přes `os.rename`
    (ne `replace` – cíl nesmí existovat).
  - Každý úspěšný zápis zapíše `AuditEntry` se změněnými poli (před/po).
- Ověření: `tests/test_storage.py`:
  - dva klienti, druhý dostane `ConflictError`;
  - komentáře přidané od obou přes `update_reservation` přežijí oba;
  - 2 vlákna × 50 inkrementů přes `update_reservation` dají výsledek 100;
  - archivace přesune správné soubory;
  - audit obsahuje záznamy obou uživatelů.

### 4. `sync.py` – detekce změn (logika bez Qt)
- `DirectoryScanner(dir, pattern="res_*.json")`, `scan() -> ScanDiff(added, changed, removed)`. Porovnává
  `(mtime_ns, size)` z `os.scandir` s minulým během. Qt worker, který ho bude volat ve vlákně, přijde ve fázi 2.
- Ověření: `tests/test_sync.py` – přidání, změna a smazání souboru se objeví ve správné množině; druhý `scan()` beze změn vrátí prázdný diff.

### 5. `capacity.py` – kapacita a podřádky
- `reservation_days(res) -> list[date]` (`end_date` včetně).
- `daily_load(reservations) -> dict[date, int]` – bez `cancelled`.
- `overbooked_days(reservations, capacity) -> set[date]`.
- `assign_lanes(reservations) -> dict[str, int]`, `lane_count(reservations, lanes, capacity) -> int` – první slot bloku; blok zabírá
  `[lane, lane + slots_used)`. Greedy algoritmus: řazení podle startu, delší napřed. Co se nevejde,
  dostane slot ≥ `capacity` (přetečení se vykreslí pod řádkem, nic nezmizí).
- `conflict_days(candidate, others, capacity) -> set[date]` – náhled překročení během drag & drop.
- Ověření: `tests/test_capacity.py` – hraniční dny (konec = začátek dalšího), 2+2 sloty v kapacitě 4 bez
  překryvu podřádků, přetečení se nahlásí.

### 6. `holidays.py` – svátky ČR
- `czech_holidays(year) -> dict[date, str]` – pevné svátky + Velký pátek a Velikonoční pondělí (výpočet
  Velikonoc, offline). Funkce používá `functools.cache`.
- Ověření: `tests/test_holidays.py` – rok 2026 má 13 svátků, Velký pátek 3. 4., Velikonoční pondělí 6. 4.

### 7. Úklid dokumentace
- Spec kap. 3 a 6 (fsio/audit, název audit souboru), `STATUS.md`, `CLAUDE.md` (příkaz pro testy).
- Ověření: `uv run pytest` celé zeleně.

## Body napojení – Windows / SMB (stdlib `os`)

| Vstupní bod | Chování | Na co si dát pozor |
|---|---|---|
| `os.replace(src, dst)` | atomický přepis | selže `PermissionError`, když má `dst` otevřený jiný klient → `retry_io`; čtenáři soubor drží co nejkratší dobu |
| `os.rename(src, dst)` | na Windows selže, když `dst` existuje | využito záměrně pro archivaci a převzetí zámku (vyhraje jen jeden) |
| `os.open(p, O_CREAT\|O_EXCL\|O_WRONLY)` | atomické „vytvoř, jen pokud neexistuje“ | na SMB2+ spolehlivé; po pádu klienta zůstane zámek → TTL podle času serveru |
| `os.stat().st_mtime` | čas nastavený serverem | hodiny klientů se můžou rozcházet → nikdy neporovnávat s `time.time()` |
| `os.scandir` | rychlý výpis s `stat` | SMB cache metadat (~10 s) → změny se projeví se zpožděním; testy na lokálním disku to neodhalí |
| `getpass.getuser()`, `socket.gethostname()` | identita uživatele a PC | jen pro audit, nejde o bezpečnost |

Skutečné SMB chování (cache, sharing violation, čas serveru) se ověří až pilotem ve fázi 4. Lokální testy
ověřují logiku.
