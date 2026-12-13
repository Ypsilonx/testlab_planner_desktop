"""Statistiky provozu (bez Qt): kategorie dnů zařízení, vytížení, přehledy pro export do Excelu a PDF.

Výsledek je `StatsReport` = seznam obecných tabulek (`Table`); Excel i PDF je jen vypíšou,
takže obě podoby mají vždy stejná čísla. Granularita je den (jako celé plánování).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from lab_scheduler.downtime import downtime_days
from lab_scheduler.fsio import safe_tag
from lab_scheduler.i18n import _, fmt_date, fmt_range, pgettext
from lab_scheduler.lab_calendar import HolidayCalendar
from lab_scheduler.models import (
    RESERVATION_STATUS_LABELS,
    TEST_FIELD_LABELS,
    Downtime,
    DowntimeKind,
    Equipment,
    EquipmentStatus,
    Person,
    Project,
    Reservation,
    ReservationStatus,
    Test,
)

if TYPE_CHECKING:
    from lab_scheduler.storage import Storage


class DayKind(StrEnum):
    """Kategorie jednoho dne zařízení (popisek sloupce v `DAY_KIND_LABELS`)."""

    RUN = "run"
    DOWN = "down"
    IDLE = "idle"
    PLANNED = "planned"
    FREE = "free"


DAY_KIND_LABELS = {
    DayKind.RUN: _("Jelo"),
    DayKind.DOWN: _("Nedostupné"),
    DayKind.IDLE: _("Nejelo"),
    DayKind.PLANNED: _("Plánováno"),
    DayKind.FREE: _("Volno"),
}


RUN_STATUSES = frozenset({ReservationStatus.RUNNING, ReservationStatus.PAUSED, ReservationStatus.DONE})

# pořadí „nejdál dotaženého“ stavu testu v listu Testy (vyšší vyhrává)
_STATUS_RANK = {
    ReservationStatus.CANCELLED: 0,
    ReservationStatus.TENTATIVE: 1,
    ReservationStatus.PLANNED: 2,
    ReservationStatus.DONE: 3,
    ReservationStatus.PAUSED: 4,
    ReservationStatus.RUNNING: 5,
}


@dataclass(frozen=True)
class StatsFilter:
    """Výběr pro statistiky; `project_ids=None` = všechny projekty (i testy bez projektu)."""

    start: date
    end: date
    equipment_ids: frozenset[str]
    project_ids: frozenset[str] | None = None


@dataclass
class StatsData:
    """Vstup výpočtu: číselníky + aktuální i archivní záznamy (sloučené, aktuální vyhrává)."""

    equipment: list[Equipment]
    projects: list[Project]
    people: list[Person]
    downtime_kinds: list[DowntimeKind]
    tests: dict[str, Test]
    reservations: dict[str, Reservation]
    downtimes: dict[str, Downtime]
    calendar: HolidayCalendar = field(default_factory=HolidayCalendar)  # svátky země laboratoře


class Percent(float):
    """Podíl 0–1, který se má zobrazit jako procenta (Excel formát `0.0 %`, PDF „73,5 %“)."""


@dataclass
class Table:
    """Jedna tabulka výstupu = list Excelu / oddíl PDF.

    Hodnoty buněk: `str`, `int`, `date`, `Percent` nebo `None` (= „–“, nebylo co počítat).
    """

    title: str
    headers: list[str]
    rows: list[list[Any]] = field(default_factory=list)


@dataclass
class StatsReport:
    """Hotový přehled: tabulky v pořadí listů (Souhrn, Projekty, Testy, Zařízení, Nedostupnost …)."""

    title: str
    tables: list[Table]

    def table(self, title: str) -> Table:
        """Tabulka podle názvu listu."""
        return next(t for t in self.tables if t.title == title)


def load_data(storage: Storage, flt: StatsFilter, today: date) -> tuple[StatsData, list[str]]:
    """Načte vstup výpočtu: aktuální data + archiv za roky období. Vrací (data, poškozené soubory)."""
    snapshot = storage.load_snapshot()
    errors = list(snapshot.errors)
    archived = {}
    for kind in ("test", "reservation", "downtime"):
        # test se archivuje podle roku poslední úpravy, ne konce rezervací → číst ho ze všech let
        years = storage.archived_years() if kind == "test" else archive_years(flt, today)
        archived[kind], errs = storage.load_archived(kind, years)
        errors += errs
    data = StatsData(
        equipment=snapshot.equipment.items,
        projects=snapshot.projects.items,
        people=snapshot.people.items,
        downtime_kinds=snapshot.downtime_kinds.items,
        tests=merge(snapshot.tests, archived["test"]),
        reservations=merge(snapshot.reservations, archived["reservation"]),
        downtimes=merge(snapshot.downtimes, archived["downtime"]),
        calendar=HolidayCalendar(snapshot.lab.settings.country, snapshot.lab.settings.subdivision),
    )
    return data, errors


def export_name(flt: StatsFilter, user: str, now: datetime, suffix: str) -> str:
    """Výchozí jméno souboru, např. `statistiky_2026-12-01_2026-12-31_novak_20261213-1345.xlsx`.

    Uživatel a čas v názvu → souběžné exporty do sdílené složky se nepřepíšou.
    """
    return f"{safe_tag(_('statistiky'))}_{flt.start:%Y-%m-%d}_{flt.end:%Y-%m-%d}_{safe_tag(user)}_{now:%Y%m%d-%H%M%S}{suffix}"


def merge(current: dict[str, Any], archived: dict[str, Any]) -> dict[str, Any]:
    """Sloučí archivní a aktuální záznamy podle id; aktuální verze vyhrává (vrácený z archivu)."""
    return {**archived, **current}


def archive_years(flt: StatsFilter, today: date) -> range:
    """Roky složek `archive/<rok>/`, které mohou obsahovat záznamy z období.

    Archivuje se podle roku konce záznamu, takže rezervace přesahující do dalšího roku leží v jeho složce.
    """
    return range(flt.start.year, min(flt.end.year + 1, today.year) + 1)


def _days(start: date, end: date) -> list[date]:
    """Všechny dny intervalu včetně konců."""
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def day_kinds(reservations: Iterable[Reservation], down: set[date], start: date, end: date,
              today: date) -> dict[date, DayKind]:
    """Kategorie každého dne `start`–`end` jednoho zařízení.

    Přednost: Jelo (běží / pozastaveno / hotovo, nejpozději dnes) > Nedostupné > Nejelo (jen plán
    nebo zrušeno, den už proběhl) > Plánováno (dnes a budoucnost s nezrušeným plánem) > Volno.
    Budoucí den nikdy není Jelo – rezervace „Běží“ do příštího týdne tam ještě neběžela.
    `reservations` = rezervace daného zařízení, `down` = jeho nedostupné dny.
    """
    statuses: dict[date, set[ReservationStatus]] = defaultdict(set)
    for res in reservations:
        for day in _days(max(res.start_date, start), min(res.end_date, end)):
            statuses[day].add(res.status)
    result: dict[date, DayKind] = {}
    for day in _days(start, end):
        here = statuses.get(day, set())
        if here & RUN_STATUSES and day <= today:
            kind = DayKind.RUN
        elif day in down:
            kind = DayKind.DOWN  # nedostupnost vysvětluje, proč plán neběžel
        elif here and day < today:
            kind = DayKind.IDLE
        elif here - {ReservationStatus.CANCELLED}:
            kind = DayKind.PLANNED
        else:
            kind = DayKind.FREE
        result[day] = kind
    return result


def utilization(kinds: dict[date, DayKind], today: date, working: HolidayCalendar | None = None) -> Percent | None:
    """Vytížení z dostupného času = Jelo / (Jelo + Nejelo + Volno) za dny do dneška včetně.

    Nedostupné a budoucí dny se nepočítají; nic k hodnocení → None („–“).
    `working` = kalendář laboratoře → počítat jen pracovní dny (bez víkendů a svátků její země).
    """
    counted = [k for d, k in kinds.items()
               if d <= today and k in (DayKind.RUN, DayKind.IDLE, DayKind.FREE)
               and (working is None or working.is_working_day(d))]
    if not counted:
        return None
    return Percent(sum(k is DayKind.RUN for k in counted) / len(counted))


def compute(data: StatsData, flt: StatsFilter, today: date, user: str,
            created: datetime | None = None) -> StatsReport:
    """Spočítá všechny tabulky přehledu pro filtr `flt`."""
    names = _Names(data)
    in_period = [r for r in data.reservations.values()
                 if r.equipment_id in flt.equipment_ids
                 and r.start_date <= flt.end and r.end_date >= flt.start
                 and (flt.project_ids is None or names.project_of(r) in flt.project_ids)]
    equipment = [e for e in data.equipment if e.id in flt.equipment_ids]
    downtimes = [d for d in data.downtimes.values() if not d.cancelled]
    window = (flt.start, flt.end)

    kinds_by_eq = {}
    for eq in equipment:
        down = set(downtime_days(downtimes, eq.id, window))
        kinds_by_eq[eq.id] = day_kinds([r for r in in_period if r.equipment_id == eq.id], down,
                                       flt.start, flt.end, today)

    equipment_table = _equipment_table(equipment, kinds_by_eq, today, data.calendar)
    tests_table = _tests_table(in_period, data, names, flt)
    projects_table = _projects_table(in_period, names, flt, today)
    down_totals, down_list = _downtime_tables(equipment, downtimes, names, flt)
    summary = _summary(flt, data, names, user, created or datetime.now(), tests_table, in_period, equipment_table)
    title = _("Statistiky {period}").format(period=fmt_range(flt.start, flt.end))
    return StatsReport(title, [summary, projects_table, tests_table, equipment_table, down_totals, down_list])


class _Names:
    """Převod id → čitelný název (neznámé id zůstane, jak je)."""

    def __init__(self, data: StatsData) -> None:
        self.data = data
        self.equipment = {e.id: e.name for e in data.equipment}
        self.projects = {p.id: p.name for p in data.projects}
        self.people = {p.id: p.name for p in data.people}
        self.kinds = {k.id: k.name for k in data.downtime_kinds}

    def project_of(self, res: Reservation) -> str:
        """Projekt testu, ke kterému rezervace patří ("" = test chybí nebo nemá projekt)."""
        test = self.data.tests.get(res.test_id)
        return test.project_id if test else ""


def _equipment_table(equipment: list[Equipment], kinds_by_eq: dict[str, dict[date, DayKind]], today: date,
                     calendar: HolidayCalendar) -> Table:
    """List Zařízení: dny podle kategorií a vytížení."""
    table = Table(pgettext("množné", "Zařízení"), [_("Zařízení"), _("Kategorie"), *DAY_KIND_LABELS.values(),
                                  _("Vytížení (všechny dny)"), _("Vytížení (pracovní dny)")])
    for eq in equipment:
        kinds = kinds_by_eq[eq.id]
        counts = [sum(v is k for v in kinds.values()) for k in DayKind]
        table.rows.append([eq.name, eq.category, *counts,
                           utilization(kinds, today), utilization(kinds, today, calendar)])
    return table


def _tests_table(in_period: list[Reservation], data: StatsData, names: _Names, flt: StatsFilter) -> Table:
    """List Testy: jeden řádek na test s rezervací v období (číslo testu = `order_number`)."""
    labels = TEST_FIELD_LABELS
    table = Table(_("Testy"), [labels["order_number"], labels["title"], labels["project_id"], labels["requester"],
                               labels["processor"], _("Zařízení"), _("Od"), _("Do"), _("Stav")])
    by_test: dict[str, list[Reservation]] = defaultdict(list)
    for res in in_period:
        by_test[res.test_id].append(res)
    rows = []
    for test_id, reservations in by_test.items():
        test = data.tests.get(test_id)
        status = max((r.status for r in reservations), key=_STATUS_RANK.__getitem__)
        equipment = sorted({names.equipment.get(r.equipment_id, r.equipment_id) for r in reservations})
        rows.append([
            test.order_number if test else "",
            test.title if test else _("(chybí test {id})").format(id=test_id),
            names.projects.get(test.project_id, test.project_id) if test else "",
            names.people.get(test.requester, test.requester) if test else "",
            names.people.get(test.processor, test.processor) if test else "",
            ", ".join(equipment),
            max(min(r.start_date for r in reservations), flt.start),
            min(max(r.end_date for r in reservations), flt.end),
            RESERVATION_STATUS_LABELS[status],
        ])
    table.rows = sorted(rows, key=lambda r: (r[6], r[0], r[1]))
    return table


def _projects_table(in_period: list[Reservation], names: _Names, flt: StatsFilter, today: date) -> Table:
    """List Projekty: počet testů, rezervací a dnů provozu (zařízení × den, kdy běžel test projektu)."""
    table = Table(_("Projekty"), [_("Projekt"), _("Testy"), _("Rezervace"), _("Dny provozu")])
    tests: dict[str, set[str]] = defaultdict(set)
    counts: dict[str, int] = defaultdict(int)
    run_days: dict[str, set[tuple[str, date]]] = defaultdict(set)
    for res in in_period:
        project = names.project_of(res)
        tests[project].add(res.test_id)
        counts[project] += 1
        if res.status in RUN_STATUSES:
            last = min(res.end_date, flt.end, today)
            run_days[project].update((res.equipment_id, d) for d in _days(max(res.start_date, flt.start), last))
    rows = [[names.projects.get(p, p) or _("(bez projektu)"), len(tests[p]), counts[p], len(run_days[p])]
            for p in tests]
    table.rows = sorted(rows, key=lambda r: (-r[1], r[0]))
    return table


def _downtime_tables(equipment: list[Equipment], downtimes: list[Downtime], names: _Names,
                     flt: StatsFilter) -> tuple[Table, Table]:
    """Listy nedostupnosti: dny podle zařízení × druh a seznam záznamů zasahujících do období."""
    totals = Table(_("Nedostupnost – dny"), [_("Zařízení"), _("Druh"), _("Dny")])
    window = (flt.start, flt.end)
    for eq in equipment:
        per_kind: dict[str, int] = defaultdict(int)
        for dt in downtime_days(downtimes, eq.id, window).values():
            per_kind[names.kinds.get(dt.kind_id, _("Nedostupnost"))] += 1
        totals.rows += [[eq.name, kind, days] for kind, days in sorted(per_kind.items())]

    listing = Table(_("Nedostupnosti"), [_("Druh"), _("Od"), _("Do"), _("Zařízení"), _("Poznámka")])
    selected = {e.id for e in equipment}
    hits = [d for d in downtimes
            if selected & set(d.equipment_ids) and d.start_date <= flt.end and d.end_date >= flt.start]
    for dt in sorted(hits, key=lambda d: (d.start_date, d.id)):
        eq_names = ", ".join(names.equipment.get(e, e) for e in dt.equipment_ids if e in selected)
        listing.rows.append([names.kinds.get(dt.kind_id, _("Nedostupnost")), dt.start_date, dt.end_date,
                             eq_names, dt.note])
    return totals, listing


def _summary(flt: StatsFilter, data: StatsData, names: _Names, user: str, created: datetime,
             tests: Table, in_period: list[Reservation], equipment: Table) -> Table:
    """List Souhrn: použité filtry, kdo a kdy přehled vytvořil, celkové počty."""
    all_active = {e.id for e in data.equipment if e.status is not EquipmentStatus.RETIRED}
    eq_text = _("všechna") if flt.equipment_ids == all_active else ", ".join(
        names.equipment.get(e, e) for e in sorted(flt.equipment_ids, key=lambda i: names.equipment.get(i, i)))
    prj_text = _("všechny") if flt.project_ids is None else ", ".join(
        sorted(names.projects.get(p, p) or _("(bez projektu)") for p in flt.project_ids))
    values = [u for u in (row[7] for row in equipment.rows) if u is not None]
    table = Table(_("Souhrn"), [_("Údaj"), _("Hodnota")])
    table.rows = [
        [_("Období"), fmt_range(flt.start, flt.end)],
        [pgettext("množné", "Zařízení"), eq_text],
        [_("Projekty"), prj_text],
        [_("Testy"), len(tests.rows)],
        [_("Rezervace"), len(in_period)],
        [_("Průměrné vytížení (všechny dny)"), Percent(sum(values) / len(values)) if values else None],
        [_("Vytvořil"), user],
        [_("Vytvořeno"), f"{fmt_date(created)} {created:%H:%M}"],
    ]
    return table
