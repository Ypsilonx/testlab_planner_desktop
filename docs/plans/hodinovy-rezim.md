# Plán – hodinový režim (denní rozvrh)

Spec: `docs/specs/hodinovy-rezim.md`. Po každém tasku zastávka. Nové texty rovnou přes `_()` + `en`/`de`.

## T1 – Data a logika bez Qt

- `models.py`: `Equipment.hourly: bool = False`; `@dataclass TimeRange(start: time, end: time)` (`end > start`);
  `Reservation.day_times: dict[date, TimeRange]`. Model klíče mimo rozsah rezervace **nezamítá** (načtení
  souboru nesmí spadnout), ignoruje je zobrazení a ořízne je zápis.
- `serialization.py`: `time` ⇄ `"HH:MM"`; `dict` s klíčem `date` ⇄ JSON objekt s klíčem `"YYYY-MM-DD"`.
- `day_schedule.py` (nový, bez Qt):
  `day_reservations(snapshot, day) -> dict[str, list[Reservation]]` (hodinová zařízení → nezrušené rezervace dne),
  `time_of(res, day) -> TimeRange | None`, `peak_conflicts(reservations, day, capacity) -> set[str]` (id rezervací
  v okamžiku nad kapacitou; jen rozvržené), `assign_lanes(reservations, day) -> dict[str, int]`
  (podřádky rozvržených podle překryvu časů), `trimmed(day_times, start, end) -> dict` (jen dny v rozsahu).
- `editing.py`: když změna obsahuje `start_date`/`end_date`, přidá ořezané `day_times` (společné pro přetažení,
  menu, dialog i Ctrl+Z).
- Nastavení → Zařízení: sloupec „Po hodinách“ (`bool`). Ukázková data: 1–2 hodinová zařízení s kapacitou 10
  a několika jednodenními měřeními, část s časy.
- Ověřit: testy (serializace kulatě, ořez při posunu, souběh), `make_sample_data` + start aplikace.

## T2 – Pohled Den jen pro čtení

- `config.py`: `DayViewConfig` – hodiny 0–24, širší úsek `FOCUS_START=6`, `FOCUS_END=14`, šířka hodiny v úseku /
  mimo, výška řádku, krok `STEP_MIN=15`, výchozí délka `DEFAULT_MIN=60`.
- `ui/day_view.py`: `DayView(QGraphicsView)`, `set_data(snapshot)`, `set_day(day)`. Mapování času na x po úsecích
  (`x_of(time)`, `time_at(x)` s přichycením), hlavička hodin, řádky hodinových zařízení, bloky s časem
  (vzhled `block_style`), pruh nerozvržených nad osou (rezervace dne bez času, seskupené podle zařízení),
  překrývající se bloky do podřádků (`day_schedule.assign_lanes`), červeně překryv nad kapacitou, čára aktuálního času
  (QTimer po minutě). Hotovo; upraveno na rozvrh **jednoho** zařízení (viz spec): ikona ⏱ v kartě zařízení
  v Ganttu (`GanttView.day_view_requested`) a menu „Rozvrh dne…“, `DayPage` s „← Plán“ / Esc, výběrem zařízení
  a dní, panel `ui/day_details.py` (klik na blok = detaily, jen čtení).
- `ui/main_window.py`: `QStackedWidget` Plán / rozvrh dne, v TV se rozvrh nenabízí.
- Ověřit: screenshot pohledu Den nad ukázkovými daty (dnes, zítra), čára času, nerozvržené v pruhu.

## T3 – Rozvrhování tažením

- `ui/day_view.py`: tažení z pruhu na osu = přidělit čas (výchozí 1 h, jen do řádku svého zařízení);
  tažení bloku = posun, okraje = délka, po 15 min, jen v rámci dne a řádku; `Esc` zruší;
  menu „Zrušit čas“ (vrátí do pruhu), „Upravit test…“; dvojklik = dialog testu.
- Zápis přes `MainWindow.quick_edit` (pole `day_times` = jedna změna → sloučení, Ctrl+Z, hlášky beze změny).
- Ověřit: nad kopií dat přetažení z pruhu, posun, „Zrušit čas“, Ctrl+Z, souběh nad kapacitou červeně.

## T4 – Zakládání v pohledu Den

- Tažení přes prázdné místo řádku = výběr času → stejná volba jako v hlavním plánu (`TestPicker`: nový test /
  přidat k existujícímu) → `TestDialog` s předvyplněným zařízením, dnem (`start = end`) a `day_times`.
- `ui/reservation_table.py`: u hodinového jednodenního řádku zobrazit čas (od–do, krok 15 min) – úprava v dialogu.
- Ověřit: nad kopií dat nový test z pohledu Den → objeví se v hlavním plánu i v rozvrhu.

## T5 – Dokončení

- Karta rezervace v hlavním Ganttu: čas na den pod myší, pokud je přidělený.
- Nápověda F1 (záložka „Den“), překlady `en`/`de`, README (ovládání), `docs/architecture.md`, spec kap. 6
  (`lab-scheduler.md`), STATUS; plán smazat.
- Ověřit: celé testy, screenshot EN/DE pohledu Den.

## Body napojení

- **JSON a `dict` s klíčem `date`:** `to_dict` dnes klíče nepřevádí → `json.dumps` by spadl; `from_dict` musí
  klíč parsovat podle anotace (`dict[date, TimeRange]`). Pořadí klíčů seřadit (stabilní diff, porovnání změn).
- **Porovnání změn a sloučení** (`editing.RecordEdit.changes`, `merge_onto`): `day_times` se porovná jako celek
  (dict s dataclass hodnotami – `==` funguje); souběžná úprava dvou různých dnů téže rezervace = kolize pole
  (hláška jako u jiných polí) – přijatelné, rozvrh dělá typicky jeden člověk.
- **QGraphicsView s nerovnoměrnou osou:** veškeré převody čas ⇄ x jen přes dvě funkce; přichycení k 15 min až
  po převodu na čas. Čára času: `QTimer` 60 s + `viewport().update()`, žádné přestavění scény.
- **Půlnoc:** `TimeRange.end` může být 24:00? `time` max je 23:59 → konec dne reprezentovat `time(23, 59)`
  nebo povolit `end = time(0, 0)` jako „do půlnoci“. Rozhodnout v T1 (návrh: konec max 23:45 + 15 min = 24:00
  jako `time(0, 0)` u konce).
- **TV režim:** pohled Den se v TV neukazuje (F11 přepne na Plán).
