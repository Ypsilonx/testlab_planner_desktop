# Stav projektu

Aktualizováno: 2026-12-13

## Cíl

Prototyp hotový (fáze 1, 2 a doladění). Teď statistiky, pak hodinový režim pro vybraná zařízení; potom fáze 3 a 4 (migrace, `.exe`, pilot) – viz spec kap. 7.

## Hotovo

- **Fáze 1 – data:** schéma v dataclasses, atomický zápis, zámky, verze a konflikty, archivace, audit, sync, kapacity; Gantt jen pro čtení.
- **Fáze 2 – editace:** test s více rezervacemi, dialogy, přetažení a změna délky, konflikty/zámky/výpadek v UI, Ctrl+Z/Y, menu, Nastavení, TV režim, svátky ČR.
- **Doladění:** karty zařízení, výraznější víkendy, nedostupnost zařízení (`docs/specs/nedostupnost.md`), nápověda F1, posun v TV tažením. Revize provedeny, 69 testů (logika bez Qt).

## Rozpracováno

- **Statistiky** – rozhodnuto: tlačítko „Statistiky…“ pro kohokoli, výpočet na vyžádání (vč. archivu); filtry období / zařízení / projekty; výstup Excel (`openpyxl`) i PDF (Qt `QPdfWriter`); obsah: testy po projektech, seznam čísel testů (TMA = `order_number`), provoz zařízení jen ze stavů Běží / Pozastaveno / Hotovo, vytížení ze všech i z pracovních dní, časy servisu/kalibrací (nedostupnosti). Doladit (pak spec `docs/specs/statistiky.md` + plán): co je „nejelo“ (plánováno a neběželo, nebo volné dny?), poruchy ze stavu zařízení v auditu ano/ne, grafy hned nebo později.

## Další krok

1. Doklepnout statistiky (otázky výše) → spec → plán → realizace.
2. **Hodinový režim (varianta A)** – samostatná fáze po statistikách: v Nastavení příznak zařízení „plánovat po hodinách“; jeho rezervace dostanou volitelný čas od–do (výchozí celý den); pohled „Den“ s osou po 15 min pro dnešek a další dny, tažení po čtvrthodinách, konflikty podle překryvu časů; ostatní zařízení beze změny. Předtím spec (otázky: pracovní doba osy, krok rastru, zobrazení v Ganttu po dnech a v TV, nedostupnost po hodinách?).
3. Přejmenování popisků pro ostrý provoz (TMA apod.) – jen texty v `models.py` (viz CLAUDE.md); natvrdo navíc jen placeholder `ui/test_picker.py`.
4. Vyzkoušet prototyp jako v provozu (2 instance, souběh, nedostupnosti, F1); dodat ukázku Excelu pro import (fáze 4).

## Otevřené otázky / slepé uličky

- Viz spec, kap. 8 (Excel, distribuce `.exe`, oprávnění pro Nastavení).
- Pilot (SMB): stačí retry ~2–3 s? Případně čtení s `FILE_SHARE_DELETE` (přes SMB neověřené).
- Změny číselníků a nedostupností nejdou vrátit Ctrl+Z – záměrně. Posun tažením jen v TV – záměrně.
- ❌ Hodinový režim pro celou aplikaci (varianta B) – přepis kapacit, konfliktů, Ganttu i statistik; klimakomorám nic nepřináší.
- ❌ Retry 5× s pevným backoffem – trefoval se do rytmu čtenáře; nahrazeno jitterem a 10 pokusy.
- ❌ `resizeColumnToContents` v Nastavení – styl Windows 11 text usekne; šířky se počítají ručně.
