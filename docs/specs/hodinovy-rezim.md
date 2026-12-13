# Hodinový režim – denní rozvrh vybraných zařízení

## Cíl

U měřicích zařízení se během jednoho dne vystřídá víc krátkých testů. V Ganttu po dnech je dnes vidět jen
„5 testů v jednom dni“. Plánovač měření si je chce **v daném dni rozmístit po hodinách**. Hlavní kalendář
zůstává zdrojem pravdy (co a kdy se testuje). Denní rozvrh jen přidává, **v kolik hodin** to v ten den poběží.

**Hotovo, když:** v Nastavení jde u zařízení zapnout „Plánovat po hodinách“. Ikona **⏱** u hodinového zařízení
v levém sloupci plánu (nebo pravé menu „Rozvrh dne…“) otevře **rozvrh dne** tohoto zařízení (jen na počítači, ne v TV)
s jeho rezervacemi z hlavního kalendáře a vpravo panelem s detaily vybraného testu. Rezervace bez přiděleného času čekají v **pruhu nerozvržených nad osou** – odtud si je pracovník
přetáhne na konkrétní hodinu (po 15 min); rozvržený blok jde posunout nebo změnit jeho délku. Tažením přes prázdné místo jde rovnou založit test (jen na měření) i s časem, který se sám
promítne do hlavního plánu. Na ose je čára aktuálního času. Hlavní Gantt, TV režim, nedostupnosti a statistiky se nemění.

## Klíčová rozhodnutí

| Rozhodnutí | Volba | Trade-off |
|---|---|---|
| Rozsah | příznak `Equipment.hourly`; ostatní zařízení beze změny (varianta A) | celoaplikační hodinový režim zamítnut |
| Vztah k hlavnímu kalendáři | jeden zdroj pravdy = rezervace. Pohled Den přiděluje čas rezervacím, které na ten den v kalendáři jsou, a **umí založit novou jednodenní rezervaci s časem** (nový test nebo přidání k existujícímu – stejný dialog jako v hlavním plánu). Dny existujících rezervací nemění | test jen na měření se zadá jednou; v hlavním plánu se objeví sám jako blok v daném dni |
| Data | u `Reservation` pole `day_times: dict[date, TimeRange]` (začátek–konec pro jednotlivé dny); den bez záznamu = nerozvrženo | vícedenní rezervace může mít každý den jiný čas; 1 soubor, sloučení, Ctrl+Z i audit fungují (celé pole = jedna změna) |
| Posun rezervace v hlavním plánu | časy dnů, které vypadnou z nového rozsahu, se zahodí | rozvrh nezůstane viset na dnech, kdy rezervace už neběží |
| Osa | celý den 0–24 h, **6–14 h širší** (pracovní doba), zbytek užší; mřížka a přichytávání po 15 min; čára aktuálního času se posouvá sama | hlavní pracovní doba je čitelná, noc je vidět bez posouvání; rozsah a šířky v `config.py` |
| Výběr dne | výchozí **dnešek**; přepínač Včera / Dnes / Zítra / Pozítří | pokrývá kontrolu včerejška i přípravu na další dny |
| Kapacita | rozhoduje kapacita zařízení (admin u měřicích nastaví např. 10). V pohledu Den se hlídá **souběh v čase** (součet slotů v jednom okamžiku > kapacita = červeně) | hlavní Gantt dál počítá po dnech: 5 testů v jednom dni při kapacitě 10 je v pořádku |
| Ovládání pohledu Den | rezervace bez času = v pruhu nerozvržených nad osou (seskupené podle zařízení); tažení z pruhu na osu = přidělí čas (výchozí délka 1 h); tažení bloku / okraje = posun nebo délka po 15 min; tažení přes prázdné místo = nový test / rezervace s časem; menu „Zrušit čas“ vrátí blok do pruhu; dvojklik = dialog testu; karta po najetí jako v Ganttu. Překrývající se bloky jdou pod sebe do podřádků | obě cesty platí: test z hlavního plánu čeká v pruhu na rozvržení (v hlavním plánu dál přes celý den); test z pohledu Den je v hlavním plánu v daném dni |
| Jeden blok na den | rezervace má v jednom dni nejvýš jeden časový úsek | víc úseků (dopoledne + odpoledne) až při skutečné potřebě |
| Která zařízení | jen zařízení s příznakem „Plánovat po hodinách“; rozvrh vždy **jednoho** zařízení (přepínač zařízení v liště rozvrhu) | víc místa pro bloky a panel s detaily; dvě zařízení nejsou vidět vedle sebe |
| Vstup do rozvrhu | ikona ⏱ v kartě zařízení v plánu + pravé menu „Rozvrh dne…“; zpět „← Plán“ / Esc (místo tlačítka „Den“ v liště) | rozvrh je u zařízení, kde ho člověk hledá |
| Panel s detaily | vpravo obsah karty vybraného testu (klik na blok), jen čtení – úprava dvojklikem v dialogu; editovatelná poznámka přímo v panelu až podle potřeby (varianta B) | žádná nová cesta úprav mimo dialog |
| Hlavní Gantt | beze změny; karta rezervace navíc ukáže čas na zvolený den, pokud je přidělený | žádné přepočty rozvržení podřádků |

## Struktura modulů

```
models.py              # Equipment.hourly; TimeRange(start, end) + Reservation.day_times; kontrola (konec > začátek, den v rozsahu rezervace)
serialization.py       # typ time ("HH:MM") a dict s klíčem date
day_schedule.py        # bez Qt: rezervace dne pro hodinová zařízení, souběh v čase (peak), ořez day_times po změně dnů
config.py              # osa pohledu Den: hodiny 0–24, širší úsek 6–14, šířky, krok 15 min, výchozí délka 1 h
ui/day_axis.py         # převody čas ⇄ x na nerovnoměrné ose (bez Qt)
ui/day_view.py         # rozvrh jednoho zařízení: pruh nerozvržených, podřádky, tažení, čára času; DayPage s lištou
ui/day_details.py      # panel s detaily vybraného testu
ui/equipment_card.py   # karta zařízení (Gantt i rozvrh) s ikonou ⏱
ui/main_window.py      # QStackedWidget Plán / rozvrh dne, otevření z ikony / menu zařízení
editing.py             # při změně dnů rezervace ořezat day_times (společné pro přetažení, menu, dialog, Ctrl+Z)
ui/test_dialog.py, ui/reservation_table.py   # předvyplnění dne a času z pohledu Den; čas dne u hodinového řádku
ui/config_lists.py     # sloupec „Po hodinách“ v Nastavení → Zařízení
tools/make_sample_data.py   # 1–2 hodinová zařízení s kapacitou 10 a několika měřeními na den
tests/                 # day_times (serializace, validace, ořez), souběh v čase
```

## Otevřené otázky

- Žádné – rozhodnuto (jeden blok na den, jen hodinová zařízení, zakládání testů i v pohledu Den).
