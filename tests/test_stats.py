"""Statistiky: kategorie dnů, vytížení (pracovní dny, svátky, nedostupnost), tabulky přehledu."""

from __future__ import annotations

from datetime import date, datetime

from factories import make_downtime, make_equipment, make_reservation, make_test

from lab_scheduler.lab_calendar import HolidayCalendar
from lab_scheduler.models import DowntimeKind, EquipmentStatus, Person, Project, ReservationStatus
from lab_scheduler.stats import (
    DayKind,
    StatsData,
    StatsFilter,
    archive_years,
    compute,
    day_kinds,
    merge,
    utilization,
)

S = ReservationStatus


def _res(rid: str, start: date, end: date, status: ReservationStatus, **kw):
    return make_reservation(id=rid, start_date=start, end_date=end, status=status, **kw)


def test_day_kinds_priority_and_utilization():
    # týden Po 30.11. – Ne 6.12.2026, dnes = neděle 6.12.
    reservations = [
        _res("r1", date(2026, 11, 30), date(2026, 12, 1), S.RUNNING),
        _res("r2", date(2026, 12, 2), date(2026, 12, 3), S.PLANNED),  # 2.12. neběželo, 3.12. nedostupné
        _res("r3", date(2026, 12, 4), date(2026, 12, 4), S.DONE),  # běh během nedostupnosti = Jelo
        _res("r4", date(2026, 12, 5), date(2026, 12, 5), S.CANCELLED),
        _res("r5", date(2026, 12, 6), date(2026, 12, 9), S.PLANNED),  # dnes = Plánováno
    ]
    down = {date(2026, 12, 3), date(2026, 12, 4)}
    kinds = day_kinds(reservations, down, date(2026, 11, 30), date(2026, 12, 6), today=date(2026, 12, 6))
    assert list(kinds.values()) == [DayKind.RUN, DayKind.RUN, DayKind.IDLE, DayKind.DOWN,
                                    DayKind.RUN, DayKind.IDLE, DayKind.PLANNED]
    # Jelo 30.11., 1.12., 4.12. / hodnocené dny bez Nedostupné a Plánováno: 30.11., 1., 2., 4., 5.12.
    assert utilization(kinds, date(2026, 12, 6)) == 3 / 5
    assert utilization(kinds, date(2026, 12, 6), HolidayCalendar()) == 3 / 4  # bez soboty 5.12.


def test_running_reservation_counts_as_run_only_until_today():
    kinds = day_kinds([_res("r1", date(2026, 12, 12), date(2026, 12, 15), S.RUNNING)], set(),
                      date(2026, 12, 12), date(2026, 12, 15), today=date(2026, 12, 13))
    assert list(kinds.values()) == [DayKind.RUN, DayKind.RUN, DayKind.PLANNED, DayKind.PLANNED]
    assert utilization(kinds, date(2026, 12, 13)) == 1.0


def test_future_cancelled_is_free_and_nothing_to_rate_is_none():
    kinds = day_kinds([_res("r1", date(2026, 12, 10), date(2026, 12, 11), S.CANCELLED)], set(),
                      date(2026, 12, 10), date(2026, 12, 11), today=date(2026, 12, 1))
    assert set(kinds.values()) == {DayKind.FREE}
    assert utilization(kinds, date(2026, 12, 1)) is None  # celé období v budoucnu


def test_utilization_skips_holidays_on_working_days():
    # 21.–27.12.2026: Štědrý den a 1. svátek vánoční (Čt, Pá) jsou svátky, 26.–27. víkend
    kinds = day_kinds([_res("r1", date(2026, 12, 24), date(2026, 12, 26), S.RUNNING)], set(),
                      date(2026, 12, 21), date(2026, 12, 27), today=date(2026, 12, 27))
    assert utilization(kinds, date(2026, 12, 27)) == 3 / 7
    assert utilization(kinds, date(2026, 12, 27), HolidayCalendar()) == 0.0  # Po–St bez běhu


def test_archive_years_include_following_year_but_not_future():
    flt = StatsFilter(date(2025, 12, 1), date(2025, 12, 31), frozenset())
    assert list(archive_years(flt, date(2026, 3, 1))) == [2025, 2026]
    assert list(archive_years(flt, date(2025, 12, 15))) == [2025]


def _data() -> StatsData:
    equipment = [make_equipment(), make_equipment(id="eq_vib_01", name="Vibrační stůl", category="Mechanika"),
                 make_equipment(id="eq_old", name="Starý", status=EquipmentStatus.RETIRED)]
    tests = {
        "t1": make_test(id="t1", title="Cyklování", project_id="prj_x", order_number="TMA-1",
                        requester="os_novak"),
        "t2": make_test(id="t2", title="Vibrace", project_id="prj_y", order_number="TMA-2", requester=""),
    }
    archived = {"r_old": _res("r_old", date(2026, 11, 2), date(2026, 11, 4), S.DONE, test_id="t1"),
                "r1": _res("r1", date(2026, 11, 1), date(2026, 11, 1), S.PLANNED, test_id="t1")}
    current = {
        "r1": _res("r1", date(2026, 11, 9), date(2026, 11, 10), S.RUNNING, test_id="t1"),  # vrácen z archivu
        "r2": _res("r2", date(2026, 11, 9), date(2026, 11, 12), S.PLANNED, test_id="t2",
                   equipment_id="eq_vib_01"),
        "r_out": _res("r_out", date(2026, 12, 9), date(2026, 12, 10), S.RUNNING, test_id="t2"),  # mimo období
    }
    downtimes = {"d1": make_downtime(id="d1", start_date=date(2026, 11, 20), end_date=date(2026, 12, 3)),
                 "d2": make_downtime(id="d2", cancelled=True)}
    return StatsData(
        equipment=equipment,
        projects=[Project("prj_x", "Projekt X"), Project("prj_y", "Projekt Y")],
        people=[Person("os_novak", "Jan Novák")],
        downtime_kinds=[DowntimeKind("dk_dovolena", "Dovolená")],
        tests=tests,
        reservations=merge(current, archived),
        downtimes=downtimes,
    )


def test_compute_tables():
    flt = StatsFilter(date(2026, 11, 1), date(2026, 11, 30), frozenset({"eq_klima_01", "eq_vib_01"}))
    report = compute(_data(), flt, today=date(2026, 12, 13), user="novak", created=datetime(2026, 12, 13, 9, 0))

    tests = report.table("Testy")
    assert tests.headers[0] == "Číslo zakázky"
    assert [row[:5] for row in tests.rows] == [["TMA-1", "Cyklování", "Projekt X", "Jan Novák", ""],
                                               ["TMA-2", "Vibrace", "Projekt Y", "", ""]]
    assert tests.rows[0][6:] == [date(2026, 11, 2), date(2026, 11, 10), "Běží"]  # starý r1 z archivu přepsán

    klima, vib = report.table("Zařízení").rows
    # klima: Jelo 2.–4.11. + 9.–10.11. = 5, Nedostupné 20.–30.11. = 11, Volno zbytek 14 (listopad = 30 dní)
    # (r_out „Běží“ v prosinci leží mimo období)
    assert klima[2:7] == [5, 11, 0, 0, 14]
    assert klima[7] == 5 / 19
    assert vib[2:7] == [0, 11, 4, 0, 15]

    assert report.table("Projekty").rows == [["Projekt X", 1, 2, 5], ["Projekt Y", 1, 1, 0]]
    assert report.table("Nedostupnost – dny").rows == [["Klimakomora #1", "Dovolená", 11],
                                                       ["Vibrační stůl", "Dovolená", 11]]
    assert [row[0] for row in report.table("Nedostupnosti").rows] == ["Dovolená"]  # zrušená chybí
    summary = dict(report.table("Souhrn").rows)
    assert summary["Zařízení"] == "všechna" and summary["Testy"] == 2 and summary["Rezervace"] == 3


def test_compute_project_filter_limits_everything():
    flt = StatsFilter(date(2026, 11, 1), date(2026, 11, 30), frozenset({"eq_klima_01", "eq_vib_01"}),
                      project_ids=frozenset({"prj_y"}))
    report = compute(_data(), flt, today=date(2026, 12, 13), user="novak")
    assert [row[0] for row in report.table("Testy").rows] == ["TMA-2"]
    assert report.table("Zařízení").rows[0][2] == 0  # běh projektu X se nepočítá
    assert dict(report.table("Souhrn").rows)["Projekty"] == "Projekt Y"


def test_excel_export_has_sheet_per_table_with_formats():
    from io import BytesIO

    from openpyxl import load_workbook

    from lab_scheduler.stats_excel import xlsx_bytes

    flt = StatsFilter(date(2026, 11, 1), date(2026, 11, 30), frozenset({"eq_klima_01", "eq_vib_01"}))
    report = compute(_data(), flt, today=date(2026, 12, 13), user="novak")
    workbook = load_workbook(BytesIO(xlsx_bytes(report)))
    assert workbook.sheetnames == [t.title for t in report.tables]
    sheet = workbook["Zařízení"]
    assert [c.value for c in sheet[1]][:3] == ["Zařízení", "Kategorie", "Jelo"]
    assert sheet["H2"].value == 5 / 19 and sheet["H2"].number_format == "0.0 %"
    assert sheet.freeze_panes == "A2" and sheet.auto_filter.ref == "A1:I3"
    tests = workbook["Testy"]
    assert tests["G2"].value.date() == date(2026, 11, 2) and tests["G2"].number_format == "dd.mm.yyyy"


def test_load_data_merges_archive_and_export_name(tmp_path):
    from lab_scheduler.stats import export_name, load_data
    from lab_scheduler.storage import Storage

    storage = Storage(tmp_path, "novák", "PC1")
    storage.ensure_layout()
    storage.create("test", make_test(id="test_old", version=0))
    storage.create_reservation(_res("res_old", date(2025, 12, 1), date(2025, 12, 3), S.DONE, test_id="test_old",
                                    version=0))
    storage.create_reservation(_res("res_new", date(2026, 1, 5), date(2026, 1, 6), S.PLANNED, version=0))
    assert "res_old" in storage.archive_finished(today=date(2026, 1, 20))

    flt = StatsFilter(date(2025, 12, 1), date(2026, 1, 31), frozenset({"eq_klima_01"}))
    data, errors = load_data(storage, flt, today=date(2026, 1, 20))
    assert set(data.reservations) == {"res_old", "res_new"} and "test_old" in data.tests and errors == []

    name = export_name(flt, "novák", datetime(2026, 1, 20, 8, 5, 9), ".xlsx")
    assert name == "statistiky_2025-12-01_2026-01-31_nov-k_20260120-080509.xlsx"


def test_load_data_finds_test_archived_in_earlier_year(tmp_path):
    from lab_scheduler.stats import load_data
    from lab_scheduler.storage import Storage

    storage = Storage(tmp_path, "novak", "PC1")
    storage.ensure_layout()
    storage.create_reservation(_res("res_1", date(2026, 1, 5), date(2026, 1, 6), S.DONE, test_id="test_old", version=0))
    for kind, record_id, year in (("test", "test_old", 2025), ("reservation", "res_1", 2026)):
        target = storage.archive_dir / str(year)
        target.mkdir(parents=True, exist_ok=True)
        if kind == "test":  # test naposledy upravený v roce 2025 leží v jeho složce
            storage.create("test", make_test(id="test_old", version=0))
        storage._path(kind, record_id).rename(target / f"{record_id}.json")
    flt = StatsFilter(date(2026, 1, 1), date(2026, 1, 31), frozenset({"eq_klima_01"}))
    data, _ = load_data(storage, flt, today=date(2026, 3, 1))
    assert "test_old" in data.tests and "res_1" in data.reservations


def test_excel_keeps_user_text_as_text():
    from io import BytesIO

    from openpyxl import load_workbook

    from lab_scheduler.stats import StatsReport, Table
    from lab_scheduler.stats_excel import xlsx_bytes

    report = StatsReport("x", [Table("Testy", ["Název"], [['=HYPERLINK("http://x")'], ["Vlhko\x0bteplo"]])])
    sheet = load_workbook(BytesIO(xlsx_bytes(report)))["Testy"]
    assert sheet["A2"].data_type == "s" and sheet["A2"].value == '=HYPERLINK("http://x")'
    assert sheet["A3"].value == "Vlhkoteplo"
