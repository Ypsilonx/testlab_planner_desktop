# Stav projektu

Aktualizováno: 2026-12-13

## Cíl

Prototyp hotový (fáze 1 + 2). Další: zpětná vazba a doladění prototypu, pak fáze 3 (přehled a pohodlí) a fáze 4 (migrace, `.exe`, pilot) – viz spec kap. 7.

## Hotovo

- **Fáze 1 – datová vrstva:** `models`/`serialization` (schéma jen v dataclasses), `fsio` (atomický zápis, retry s jitterem, zámek s TTL podle času serveru), `storage` (verze, konflikty, slučování, archivace, audit), `sync`, `capacity`; prototyp Ganttu jen pro čtení. Dokumentace: spec, `docs/architecture.md`, README, L1 skill `shared-folder-storage`.
- **Fáze 2 – editace a správa:** svátky ČR; projekty, stavy provozu, povinná/doporučená pole; vzhled bloků + legenda; karta po najetí; zápisy ve vlákně (`DataService`); **test s více rezervacemi** (osoby, účely, zvýraznění sourozenců, dialog s tabulkou rezervací, nový test / přidat k existujícímu); přetažení a změna délky; hlášky a volby při konfliktu / zámku / výpadku; Ctrl+Z / Ctrl+Y; kontextové menu bloku i zařízení; dialog Nastavení; TV režim jen pro čtení (i F11 uprostřed tažení nic neuloží).
- Revize A1–A3 provedena, nálezy opraveny. 63 testů (logika bez Qt); GUI ověřováno skripty se 2 klienty nad kopií dat.

## Rozpracováno

- Doladění prototypu: hotovo přejmenování Číselníky → Nastavení, karty zařízení v levém sloupci, výraznější víkendy.
- **Nedostupnost zařízení (dovolená, kalibrace, servis) + nápověda F1** – spec `docs/specs/nedostupnost.md`, plán `docs/plans/nedostupnost.md` (T1–T8), zatím nic neimplementováno.

## Další krok

1. Plán nedostupnosti: T1 – datová vrstva.
2. Vyzkoušet prototyp jako v provozu: 2 instance (`uv run lab-scheduler --data-dir .devdata`), souběžné úpravy; sepsat, co upravit / doplnit.
3. Z toho připravit plán doladění (případně fáze 3: historie, filtry a hledání, CSV, správa adminů, tmavý režim).
4. Dodat ukázku stávajícího Excelu (pro import ve fázi 4).

## Otevřené otázky / slepé uličky

- Viz spec, kap. 8 (Excel, distribuce `.exe`, oprávnění pro Nastavení).
- `.tmp/puvodni_specifikace.md` – ponechat, nebo smazat? (původní zadání, obsah je převzatý ve spec)
- Pilot (SMB): změřit, zda retry (~2–3 s) stačí; případné zlepšení = čtení přes `CreateFileW` s `FILE_SHARE_DELETE`, aby čtenáři neblokovali `os.replace` (chování přes SMB neověřené).
- Změny číselníků nejdou vrátit Ctrl+Z (historie sleduje jen testy a rezervace).
- ❌ Retry 5× s pevným backoffem (~0,75 s) – při souběžném čtení se pokusy trefovaly do rytmu čtenáře a zápis selhal. Nahrazeno jitterem a 10 pokusy.
- ❌ Šířka textových sloupců v Nastavení podle obsahu (`resizeColumnToContents`, i po zobrazení) – styl Windows 11 přidává okraje, text se usekl. Řešeno pevným minimem `ADMIN_TEXT_COLUMN_MIN`.
