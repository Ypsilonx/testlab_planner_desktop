# Stav projektu

Aktualizováno: 2026-12-13

## Cíl

Prototyp hotový (fáze 1, 2, doladění, statistiky, vícejazyčnost, hodinový režim). Další: fáze 3 a 4 (migrace, `.exe`, pilot) – viz spec kap. 7.

## Hotovo

- **Fáze 1 – data:** schéma v dataclasses, atomický zápis, zámky, verze a konflikty, archivace, audit, sync, kapacity; Gantt jen pro čtení.
- **Fáze 2 – editace:** test s více rezervacemi, dialogy, přetažení a změna délky, konflikty/zámky/výpadek v UI, Ctrl+Z/Y, menu, Nastavení, TV režim, svátky ČR.
- **Doladění:** karty zařízení, víkendy, nedostupnost zařízení (`docs/specs/nedostupnost.md`), nápověda F1, posun v TV, stavový řádek „Aktuální k …“ + F5.
- **Statistiky** (`docs/specs/statistiky.md`): okno „Statistiky…“, výpočet ve vlákně i z archivu, Excel (`openpyxl`) a PDF (Qt).
- **Vícejazyčnost** (`docs/specs/vicejazycnost.md`): rozhraní CZ / EN / DE (gettext, `tools/translate.py`, menu „Jazyk“), svátky podle země laboratoře (CZ, DE + spolková země, SK; knihovna `holidays`).
- **Hodinový režim** (`docs/specs/hodinovy-rezim.md`): zařízení „Po hodinách“ → tlačítko ⏱ Rozvrh dne v kartě; rozvrh jednoho zařízení po čtvrthodinách (pruh nerozvržených, tažení, nový test, souběh v čase červeně, panel detailů); `Reservation.day_times`; sloupec Čas v dialogu; čas v kartě Ganttu; nápověda F1. TV: přiblížení −/+ (7–42 dní), 2 dny před dneškem. 101 testů (logika bez Qt).
- **Publikace:** veřejné repo `Ypsilonx/testlab_planner_desktop` (MIT), pre-release `v0.1.0` bez příloh; verze v `CHANGELOG.md`.

## Rozpracováno

- Nic.

## Další krok

1. Revize vícejazyčnosti a hodinového režimu hotová (opravy commitnuté). Předat `src/lab_scheduler/locale/de/LC_MESSAGES/lab_scheduler.po` ke kontrole německému kolegovi (upravit v Poeditu → `tools/translate.py compile`).
1b. Doladit statistiky podle zkoušení v reálném okně.
2. Hodinový režim vyzkoušet s plánovačem měření (kapacity měřicích zařízení nastavit podle počtu měření za den – hlavní Gantt počítá po dnech, rozhodnuto: varianta A).
3. Přejmenování popisků pro ostrý provoz (TMA apod.) – jen texty v `models.py` (viz CLAUDE.md); natvrdo navíc jen placeholder `ui/test_picker.py`.
4. Vyzkoušet prototyp jako v provozu (2 instance, souběh); dodat ukázku Excelu pro import (fáze 4).

## Otevřené otázky / slepé uličky

- Build (fáze 4): přibalit `locale/**/*.mo` (zkompilovat před buildem) a data knihovny `holidays`.
- Viz spec, kap. 8 (Excel, distribuce `.exe` – aplikace poběží jako složka na sdíleném disku, oprávnění pro Nastavení).
- Pilot (SMB): stačí retry ~2–3 s? Případně čtení s `FILE_SHARE_DELETE` (přes SMB neověřené).
- Změny číselníků a nedostupností nejdou vrátit Ctrl+Z – záměrně. Posun tažením jen v TV – záměrně.
- ❌ Hodinový režim pro celou aplikaci – přepis kapacit, konfliktů, Ganttu i statistik; klimakomorám nic nepřináší.
- ❌ Gantt u hodinových zařízení počítat podle souběhu v čase (varianta B v T4) – přetížení by odhalil až rozvrh; nechán součet za den.
- ❌ `ngettext` pro české tvary – bez katalogu (čeština = výchozí) zná jen 1 / víc → `i18n.plural`.
- ❌ Retry 5× s pevným backoffem – trefoval se do rytmu čtenáře; nahrazeno jitterem a 10 pokusy.
- ❌ `resizeColumnToContents` v Nastavení – styl Windows 11 text usekne; šířky se počítají ručně.
