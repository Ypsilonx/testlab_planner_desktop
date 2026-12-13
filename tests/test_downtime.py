"""Testy výpočtů nad nedostupnostmi zařízení (dny v Ganttu, překryv s plánovaným testem)."""

from __future__ import annotations

from datetime import date

from factories import make_downtime
from lab_scheduler.downtime import downtime_days, overlap_text, overlapping


def test_days_cover_whole_interval_only_for_listed_equipment():
    dt = make_downtime(start_date=date(2026, 12, 30), end_date=date(2027, 1, 2))
    days = downtime_days([dt], "eq_vib_01")
    assert sorted(days) == [date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 2)]
    assert downtime_days([dt], "eq_solna_01") == {}


def test_cancelled_is_ignored_and_earlier_start_wins_on_overlap():
    early = make_downtime(id="dt_a", start_date=date(2026, 12, 1), end_date=date(2026, 12, 5))
    late = make_downtime(id="dt_b", start_date=date(2026, 12, 4), end_date=date(2026, 12, 8), kind_id="dk_servis")
    gone = make_downtime(id="dt_c", start_date=date(2026, 12, 1), end_date=date(2026, 12, 31), cancelled=True)
    days = downtime_days([late, gone, early], "eq_klima_01")
    assert days[date(2026, 12, 5)].id == "dt_a" and days[date(2026, 12, 6)].id == "dt_b"
    assert date(2026, 12, 20) not in days


def test_overlapping_includes_touching_edges():
    dt = make_downtime(start_date=date(2026, 12, 23), end_date=date(2027, 1, 1))
    assert overlapping([dt], "eq_klima_01", date(2026, 12, 14), date(2026, 12, 23)) == [dt]
    assert overlapping([dt], "eq_klima_01", date(2027, 1, 1), date(2027, 1, 9)) == [dt]
    assert overlapping([dt], "eq_klima_01", date(2026, 12, 14), date(2026, 12, 22)) == []
    assert overlapping([dt], "eq_solna_01", date(2026, 12, 20), date(2026, 12, 30)) == []


def test_overlap_text_names_kinds_and_falls_back_for_unknown():
    a = make_downtime(start_date=date(2026, 12, 23), end_date=date(2027, 1, 1))
    b = make_downtime(id="dt_b", kind_id="dk_smazany", start_date=date(2027, 1, 5), end_date=date(2027, 1, 6))
    assert overlap_text([a, b], {"dk_dovolena": "Dovolená"}) == "Dovolená 23.12.–01.01., Nedostupnost 05.01.–06.01."


def test_days_are_clipped_to_timeline_window():
    """Regrese: překlep v roce (2062) nesmí vyrobit tisíce dní v Ganttu."""
    typo = make_downtime(start_date=date(2026, 12, 23), end_date=date(2062, 1, 1))
    days = downtime_days([typo], "eq_klima_01", (date(2026, 12, 1), date(2026, 12, 31)))
    assert min(days) == date(2026, 12, 23) and max(days) == date(2026, 12, 31) and len(days) == 9
