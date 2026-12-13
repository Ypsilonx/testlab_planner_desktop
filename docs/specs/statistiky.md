# Statistiky a export (Excel, PDF)

## Cíl

Tlačítko „Statistiky…“ v liště (pro kohokoli): zvolím období a filtry, aplikace spočítá přehled
a uloží ho jako Excel nebo PDF – výchozí je složka `Statistiky/` vedle aplikace, jde vybrat jiná.

**Hotovo, když:** pro zvolené období, zařízení a projekty vznikne `.xlsx` i `.pdf` se stejnými čísly:
testy po projektech, seznam testů s čísly TMA, provoz zařízení po dnech (jelo / nejelo / nedostupné / volno),
vytížení v % ze všech i z pracovních dní a dny nedostupnosti podle druhu. Započítají se i archivované
záznamy.

## Klíčová rozhodnutí

| Rozhodnutí | Volba | Trade-off |
|---|---|---|
| Výpočet | na vyžádání při exportu, ve vlákně `DataService` (čte aktuální data + `archive/YYYY/` za roky období) | nic se neukládá ani neudržuje; u let historie může trvat sekundy – okno ukáže „Počítám…“ |
| Granularita | **dny** (jako celé plánování); kalendářní den zařízení = jedna kategorie | hodinový režim později doplní hodiny jen u svých zařízení |
| Kategorie dne zařízení (přednost shora) | **Jelo** = aspoň 1 rezervace ve stavu Běží / Pozastaveno / Hotovo; **Nedostupné** = nedostupnost (jakýkoli druh); **Nejelo** = jen rezervace Předběžně / Naplánováno / Zrušeno a den už proběhl (< dnes); **Plánováno** = dnes a budoucnost s nezrušeným plánem; **Volno** = nic | jeden den = jedna kategorie → součet sedí na počet dní; běh během nedostupnosti = Jelo (komory jedou i přes dovolenou); plán, který neběžel kvůli nedostupnosti, = Nedostupné (neviní zařízení); filtr projektů platí pro všechny listy (Volno = nic z vybraných projektů) |
| Vytížení | z **dostupného času do dneška**: `Jelo / (Jelo + Nejelo + Volno)` za dny ≤ dnes, a totéž jen pro pracovní dny (bez víkendů a svátků ČR) – obojí potvrzeno | Nedostupné a budoucí dny se nepočítají; kapacita > 1 = „jelo, když běží aspoň jeden test“, ne po slotech; nic k hodnocení → „–“ |
| Poruchy a servis | jen z **nedostupností** (druh „Porucha“ si přidá admin v Nastavení); dny podle druhu | historie stavu zařízení z auditu se nepoužívá (pracné, začíná až nasazením) – potvrzeno 2A |
| Excel | `openpyxl` (čistý Python, offline OK, malý) – listy níže, tabulky s filtrem a ukotvenou hlavičkou | nová závislost; grafy si uživatel v Excelu vloží sám (3A) |
| PDF | Qt: HTML → `QTextDocument` → `QPdfWriter` (A4 na šířku), stejné tabulky jako Excel | bez nové závislosti; vzhled jednoduchý, grafy až později |
| Uložení | dialog „Uložit jako“ (`QFileDialog`) – **výchozí** složka `<složka aplikace>/Statistiky/` a jméno `statistiky_<od>_<do>_<uživatel>_<YYYYMMDD-HHMMSS>.xlsx/.pdf`; uživatel může zvolit jinou cestu, aplikace si poslední složku pamatuje (`QSettings`). Složka aplikace = složka `.exe` (frozen build), z `uv run` → `.devexports/` (gitignore), přepíše `export_dir` v `settings.json`. Soubor se vyrobí v paměti (`openpyxl` → `BytesIO`, `QPdfWriter` → `QBuffer`) a zapíše atomicky přes `fsio` ve vlákně; po uložení hláška s cestou + „Otevřít složku“ | jméno s uživatelem a časem → souběžné exporty nekolidují; cíl bývá sdílený disk → zápis přes `fsio` |
| Popisky | sloupce z `TEST_FIELD_LABELS` / `RESERVATION_FIELD_LABELS` → přejmenování na „TMA“ se projeví i v exportu | – |

## Filtry

Období od–do (rychlé volby: minulý měsíc, tento rok, minulý rok), zařízení (zaškrtávací seznam, výchozí vše
mimo vyřazená), projekty (výchozí vše). Test patří do výsledku, když má aspoň jednu rezervaci v období
na vybraném zařízení a je ve vybraném projektu.

## Obsah (listy Excelu = oddíly PDF)

1. **Souhrn** – filtry, kdo a kdy vytvořil, celkové počty (testy, projekty, průměrné vytížení).
2. **Projekty** – projekt, počet testů, počet rezervací, dny provozu (Jelo) celkem.
3. **Testy** – TMA (`order_number`), název, projekt, žadatel, zpracovatel, zařízení, od–do (v období), stav.
4. **Zařízení** – zařízení, kategorie, dny Jelo / Nejelo / Nedostupné / Volno / Plánováno, vytížení % (všechny dny), % (pracovní dny).
5. **Nedostupnosti** – souhrn dní podle zařízení × druh + seznam záznamů (druh, od–do, zařízení, poznámka).

## Moduly

```
stats.py              # bez Qt: StatsFilter, výpočet → StatsReport (dataclasses řádků listů)
stats_excel.py        # bez Qt: xlsx_bytes(report) přes openpyxl
storage.py            # + load_archived(kind, years) – záznamy z archive/YYYY/
ui/data_service.py    # + požadavek „spočítej statistiky“ → signál s reportem / chybou
ui/stats_pdf.py       # pdf_bytes(report) – HTML → QTextDocument → QPdfWriter(QBuffer)
ui/stats_dialog.py    # filtry, „Uložit Excel…“, „Uložit PDF…“, stav výpočtu, „Otevřít složku“
main.py               # + export_dir (settings.json / složka exe / .devexports)
ui/main_window.py     # tlačítko „Statistiky…“ v liště, nápověda F1
tests/test_stats.py   # kategorie dnů, přednosti, vytížení (pracovní dny, svátky), filtr, archiv
```

## Otevřené otázky

- Distribuce (spec kap. 8, ot. 5): aplikace poběží jako složka na sdíleném disku – potvrzeno uživatelem.
  Aktualizace běžícího `.exe` (nejde přepsat) se řeší ve fázi 4.
