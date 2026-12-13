# Stav projektu

Aktualizováno: 2026-12-13

## Cíl

Prototyp hotový (fáze 1, 2, doladění, statistiky, vícejazyčnost). Další: hodinový režim pro vybraná zařízení; potom fáze 3 a 4 (migrace, `.exe`, pilot) – viz spec kap. 7.

## Hotovo

- **Fáze 1 – data:** schéma v dataclasses, atomický zápis, zámky, verze a konflikty, archivace, audit, sync, kapacity; Gantt jen pro čtení.
- **Fáze 2 – editace:** test s více rezervacemi, dialogy, přetažení a změna délky, konflikty/zámky/výpadek v UI, Ctrl+Z/Y, menu, Nastavení, TV režim, svátky ČR.
- **Doladění:** karty zařízení, víkendy, nedostupnost zařízení (`docs/specs/nedostupnost.md`), nápověda F1, posun v TV, stavový řádek „Aktuální k …“ + F5.
- **Statistiky** (`docs/specs/statistiky.md`): okno „Statistiky…“, výpočet ve vlákně i z archivu, Excel (`openpyxl`) a PDF (Qt).
- **Vícejazyčnost** (`docs/specs/vicejazycnost.md`): rozhraní CZ / EN / DE (gettext, `tools/translate.py`, menu „Jazyk“), svátky podle země laboratoře (CZ, DE + spolková země, SK; knihovna `holidays`). 85 testů (logika bez Qt).

## Rozpracováno

- **Hodinový režim** (`docs/plans/hodinovy-rezim.md`): T1 hotovo (`Equipment.hourly`, `TimeRange` v minutách, `Reservation.day_times` – ořez dnů v modelu, `day_schedule.py`, sloupec „Po hodinách“, ukázková data). T2 hotovo (rozvrh dne jednoho zařízení jen pro čtení – ikona ⏱ v kartě zařízení, panel s detaily). Mimo plán hotové přiblížení v TV (12 dní výchozí, kroky `TV_ZOOM_DAYS`, tlačítka −/+ u „Dnes“). T3 hotovo (tažení z pruhu / posun / délka po 15 min, „Zrušit čas“, Ctrl+Z, dvojklik = dialog). T4 hotovo (nový test tažením / dvojklikem v rozvrhu, sloupec Čas v dialogu, varování kapacity podle souběhu v čase). Další: T5 dokončení (čas v kartě Ganttu, nápověda, dokumentace).

## Další krok

1. Nezávislá revize kódu vícejazyčnosti; předat `src/lab_scheduler/locale/de/LC_MESSAGES/lab_scheduler.po` ke kontrole německému kolegovi (upravit v Poeditu → `tools/translate.py compile`).
1b. Doladit statistiky podle zkoušení v reálném okně.
2. **Hodinový režim (varianta A)** – po vícejazyčnosti (nové texty rovnou přes `_()`): v Nastavení příznak zařízení „plánovat po hodinách“; jeho rezervace dostanou volitelný čas od–do (výchozí celý den); pohled „Den“ s osou po 15 min pro dnešek a další dny, tažení po čtvrthodinách, konflikty podle překryvu časů; ostatní zařízení beze změny. Předtím spec (otázky: pracovní doba osy, krok rastru, zobrazení v Ganttu po dnech a v TV, nedostupnost po hodinách, statistiky v hodinách?).
3. Přejmenování popisků pro ostrý provoz (TMA apod.) – jen texty v `models.py` (viz CLAUDE.md); natvrdo navíc jen placeholder `ui/test_picker.py`.
4. Vyzkoušet prototyp jako v provozu (2 instance, souběh); dodat ukázku Excelu pro import (fáze 4).

## Otevřené otázky / slepé uličky

- Build (fáze 4): přibalit `locale/**/*.mo` (zkompilovat před buildem) a data knihovny `holidays`.
- Viz spec, kap. 8 (Excel, distribuce `.exe` – aplikace poběží jako složka na sdíleném disku, oprávnění pro Nastavení).
- Pilot (SMB): stačí retry ~2–3 s? Případně čtení s `FILE_SHARE_DELETE` (přes SMB neověřené).
- Změny číselníků a nedostupností nejdou vrátit Ctrl+Z – záměrně. Posun tažením jen v TV – záměrně.
- ❌ Hodinový režim pro celou aplikaci (varianta B) – přepis kapacit, konfliktů, Ganttu i statistik; klimakomorám nic nepřináší.
- ❌ `ngettext` pro české tvary – bez katalogu (čeština = výchozí) zná jen 1 / víc → `i18n.plural`.
- ❌ Retry 5× s pevným backoffem – trefoval se do rytmu čtenáře; nahrazeno jitterem a 10 pokusy.
- ❌ `resizeColumnToContents` v Nastavení – styl Windows 11 text usekne; šířky se počítají ručně.
