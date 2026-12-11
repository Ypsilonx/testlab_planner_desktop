# Architektura – tok dat a záruky

Krátký přehled pro toho, kdo bude aplikaci opravovat nebo rozšiřovat. Detailní požadavky jsou ve specifikaci
(`docs/specs/lab-scheduler.md`), obecná pravidla vzoru „sdílená složka jako databáze“ ve skillu `shared-folder-storage`.

## Vrstvy

```
GUI vlákno                     pracovní vlákno (QThread)          sdílená složka (SMB)
──────────────────────         ───────────────────────────        ─────────────────────
MainWindow ── QTimer 5 s ──▶   DataService → _Worker.poll()
  │                              DirectoryScanner.scan()  ──▶     reservations\res_*.json
  │                              Storage.load_all_…()     ──▶     config\*.json
GanttView ◀── data_loaded ──   (při změně načte vše)
  layout.build_rows()
  capacity.*
dialogy ── save/create/update ─▶ _Worker.run() (fronta, po jednom; po úspěchu hned poll)
        ◀── saved / save_failed(kind: conflict|locked|not_found|io)
                                 Storage.save_reservation()
                                   fsio.file_lock()       ──▶     res_<id>.lock
                                   fsio.atomic_write_json ──▶     .tmp → os.replace
                                   AuditLog.append()      ──▶     audit_logs\YYYY-MM_<user>_<pc>.jsonl
```

- **Bez Qt** (testovatelné, `tests/`): `models`, `serialization`, `fsio`, `audit`, `storage`, `sync`, `capacity`,
  `ui/layout.py`.
- **S Qt:** `main.py`, `ui/*` kromě `layout.py`. GUI nikdy nesahá na disk přímo, jen přes signály workeru.

## Záruky a co se stane, když…

| Situace | Chování | Kde |
|---|---|---|
| Dva lidé uloží stejný test současně | Druhý dostane `ConflictError` s aktuálním stavem (kdo a co změnil); nic se tiše nepřepíše | `storage.save_reservation` |
| Dva lidé přidají komentář současně | Oba komentáře přežijí (automatické opakování nad čerstvými daty) | `storage.update_reservation` |
| Dva lidé přidají různé testy na plnou komoru | Uloží se obě (různé soubory); Gantt přetížené dny trvale označí červeně | `capacity.overbooked_days` |
| Klient spadne uprostřed zápisu | Cílový soubor je buď starý, nebo nový, nikdy rozepsaný; osiřelý zámek převezme jiný klient po 30 s (čas serveru) | `fsio.atomic_write_json`, `fsio.file_lock` |
| Soubor má zrovna otevřený jiný klient | Opakování s náhodným rozptylem, celkem ~2–3 s | `fsio.retry_io` |
| Někdo ručně rozbije JSON | Soubor se přeskočí, ostatní se načtou; počet chyb ve stavovém řádku | `storage.load_all_reservations` |
| Výpadek sítě | Zůstane poslední načtený stav, stavový řádek červeně „Offline“; po obnovení se pokračuje | `ui/data_service.py` |
| Zámek drží jiný klient (dlouhý zápis, zaseknutý PC) | Zápis po 3 s vzdá → `save_failed` „locked“ s identitou držitele; okno nezamrzne | `ui/data_service.py`, `fsio.LOCK_TIMEOUT` |
| Hodiny PC se rozcházejí | Nevadí zámkům (měří se časem serveru); audit používá lokální čas klienta | `fsio.server_now` |

## Laditelné parametry

| Co | Kde |
|---|---|
| Rozměry, písma, barvy, interval syncu, rozsah osy | `src/lab_scheduler/config.py` |
| Retry, timeout a stáří zámku | `src/lab_scheduler/fsio.py` (konstanty nahoře) |
| Po kolika dnech archivovat hotové testy | `Storage.archive_finished(after_days=14)` |
| Ukázková zařízení a data | `tools/make_sample_data.py` (konstanty nahoře) |

## Známá omezení

- Změny od ostatních se kvůli cache SMB klienta projeví až za ~10–15 s.
- Rozvržení do podřádků je jednoduché (podle začátku): test může „přetéct“ pod řádek, i když se součtem slotů
  vejde (fragmentace). Červeně se značí jen skutečné přetížení.
- Skutečné chování na síťovém disku (zpoždění, retry, zámky po pádu) se ověří až v pilotu (fáze 4).
