# Návrh: test s více rezervacemi zařízení (varianta A)

## Cíl

Jeden test (např. DT životnost) potřebuje víc zařízení v různých termínech: hlavní test na A, měření na B
před, během a po testu, klima na C. Každé zařízení má v Ganttu svůj blok s vlastním termínem, stavem a osobou;
s bloky se hýbe jednotlivě. Společné údaje testu jsou na jednom místě.

Příklad: „Pouzdro P4 – životnost“ → A 1.–30. 3. (Hlavní, ⏳ Čeká na klimu), B 25.–26. 2. (Měření před),
B 31. 3. (Měření po), C 10.–14. 3. (Klima, 🔧 Příprava).

## Klíčová rozhodnutí

| Rozhodnutí | Důvod / trade-off |
|---|---|
| **Test** = nový soubor `tests/test_<id>.json` se společnými údaji; **rezervace** (`res_*.json`) odkazuje `test_id` | Údaje jednou; kapacita, zámky a konflikty dál po zařízeních (ověřený mechanismus beze změny). Cena: zápis testu + rezervací nejsou jedna atomická operace. |
| Rozdělení polí: **test** = název, projekt, **žadatel**, **zpracovatel**, zakázka, vzorky, norma, složka, poznámka, komentáře; **rezervace** = zařízení, účel, termín, sloty, životní cyklus, stav provozu, odpovědná osoba, poznámka | Stav i osoba se liší po rezervacích (měření dělá někdo jiný). Rezervace nemá vlastní název – stačí účel + poznámka. |
| **Osoby** = konfigurovatelný seznam (`config/people.json`); žadatel, zpracovatel i odpovědná osoba se vybírají z něj (ukládá se id, přejmenování se propíše) | Jednotná jména, později filtr „moje testy“. |
| **Účel** rezervace = konfigurovatelný seznam (`config/purposes.json`, jako stavy provozu): Hlavní test, Měření před, Měření během, Měření po, Klima, Kondicionování, Vizuální kontrola | Text bloku „název testu · účel“. Účely i osoby edituje admin (task 12), do té doby JSON. |
| Nový test v dialogu = test + 1..n rezervací najednou; pořadí zápisu **test → rezervace** | Selže-li zápis rezervace, test existuje a dialog zůstane otevřený s chybou; opakované uložení doplní chybějící (id se nemění). |
| Nová rezervace z Ganttu (tažení / dvojklik na prázdné místo) se ptá „Nový test / přidat k existujícímu“ (výběr s hledáním) | Dodatečné měření se jen přidá k testu. |
| Přetahování, změna délky, potvrzení přetížení – beze změny, vždy jedna rezervace | Individuální manipulace dle zadání. „Posunout celý test“ až při potřebě. |
| Zrušení rezervace = stav `cancelled` (nemaže se); test se archivuje, až jsou archivované všechny jeho rezervace | Konzistentní s dnešní archivací. |

## Zobrazení

- Blok: barva projektu, text `{emoji stavu} {název testu} · {účel}`, odznak „!“ u všech bloků testu podle doporučených polí testu i dané rezervace.
- Najetí na blok: ostatní bloky téhož testu se zvýrazní (obrys), karta ukáže test a seznam jeho rezervací
  (zařízení, účel, termín, stav, osoba).
- Dialog (dvojklik na blok): nahoře test (společná pole + komentáře), dole tabulka rezervací
  (zařízení, účel, od–do, sloty, stav, stav provozu, osoba) s „+ Přidat zařízení“; řádek s klikem otevřeného
  bloku je zvýrazněný. Ukládá jen změněné záznamy, každý se svou verzí a slučováním (`editing.py` zobecněné
  na libovolný dataclass + seznam polí).
- Rezervace bez existujícího testu („sirotek“): blok šedý „(neznámý test)“, počet ve stavovém řádku.

## Moduly

- `models.py`: `Test`, `Purpose` + `PurposeConfig`, `Person` + `PeopleConfig`, `Reservation` (bez sdílených polí, + `test_id`, `purpose_id`),
  pole povinná/doporučená zvlášť pro test a rezervaci.
- `storage.py`: `tests/` – `load_test`, `create_test`, `save_test`, `update_test`; `Snapshot.tests`; archivace testů.
- `editing.py`: `changed_fields` / `merge_onto` pro libovolný záznam.
- UI: `test_dialog.py` (test + tabulka rezervací, ukládání), `reservation_table.py` (řádky rezervací),
  `test_picker.py` (nový test / přidat k existujícímu), `combos.py` (výběry z konfigurace), `block_info.py`,
  `popup_card.py`, `reservation_item.py`,
  `gantt_view.py` (zvýraznění sourozenců), `legend.py` beze změny.
- `tools/make_sample_data.py`: testy s 1–4 rezervacemi (hlavní + měření před/po + klima).

## Rozdělení do tasků (vloží se před task 9)

- **A1** model + úložiště + generátor + testy (souběh nad testem i rezervacemi); Gantt a karta minimálně napojené, dialog do A3 dočasně vypnutý.
- **A2** zobrazení: text bloku, karta s rezervacemi testu, zvýraznění sourozenců.
- **A3** dialog: test + tabulka rezervací, nová rezervace k existujícímu testu.

## Rozhodnuto (dříve otevřené)

- Rezervace bez vlastního názvu, jen účel + poznámka.
- Odznak „!“ u všech bloků testu.
- Výchozí účely včetně Kondicionování a Vizuální kontroly; seznamy účelů a osob editovatelné.
