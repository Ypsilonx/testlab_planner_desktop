"""Testy hodinového režimu: rozvrh dne v rezervaci (serializace, ořez při posunu) a souběh v čase."""

from __future__ import annotations

import dataclasses
import json
from datetime import date

import pytest

from factories import make_equipment, make_reservation
from lab_scheduler.day_schedule import assign_lanes, day_reservations, peak_conflicts
from lab_scheduler.editing import RESERVATION_FIELDS, changed_fields
from lab_scheduler.models import EquipmentStatus, Reservation, ReservationStatus, TimeRange
from lab_scheduler.serialization import ModelError, from_dict, to_dict

DAY = date(2026, 12, 15)


def _h(hours: float) -> int:
    """Hodiny → minuty od půlnoci (čitelnější zápis časů v testech)."""
    return int(hours * 60)


def _timed(res_id: str, start: float, end: float, slots: int = 1, **overrides) -> Reservation:
    """Jednodenní rezervace dne DAY s přiděleným časem `start`–`end` (v hodinách)."""
    return make_reservation(id=res_id, start_date=DAY, end_date=DAY, slots_used=slots,
                            day_times={DAY: TimeRange(_h(start), _h(end))}, **overrides)


def test_day_times_json_round_trip_and_sorted_keys():
    res = make_reservation(day_times={date(2026, 12, 16): TimeRange(600, 1440), date(2026, 12, 14): TimeRange(0, 60)})
    data = json.loads(json.dumps(to_dict(res)))
    assert list(data["day_times"]) == ["2026-12-14", "2026-12-16"]  # stabilní pořadí → čitelný diff
    assert data["day_times"]["2026-12-16"] == {"start": 600, "end": 1440}
    assert from_dict(Reservation, data) == res


def test_old_file_without_day_times_loads():
    data = to_dict(make_reservation())
    del data["day_times"]
    assert from_dict(Reservation, data).day_times == {}


@pytest.mark.parametrize("start, end", [(60, 60), (120, 60), (-15, 60), (0, 1455)])
def test_invalid_time_range(start, end):
    with pytest.raises(ModelError):
        TimeRange(start, end)


def test_invalid_day_key_reports_path():
    data = to_dict(make_reservation())
    data["day_times"] = {"15.12.": {"start": 0, "end": 60}}
    with pytest.raises(ModelError, match="day_times"):
        from_dict(Reservation, data)


def test_moving_reservation_trims_day_times_and_is_one_change():
    res = make_reservation(day_times={date(2026, 12, 14): TimeRange(0, 60), date(2026, 12, 20): TimeRange(60, 120)})
    moved = dataclasses.replace(res, start_date=date(2026, 12, 18), end_date=date(2026, 12, 25))
    assert moved.day_times == {date(2026, 12, 20): TimeRange(60, 120)}
    assert res.day_times[date(2026, 12, 14)] == TimeRange(0, 60)  # původní záznam se nezměnil
    # posun se uloží i se zahozeným rozvrhem → Zpět vrátí obojí
    assert changed_fields(res, moved, RESERVATION_FIELDS).keys() == {"start_date", "end_date", "day_times"}


def test_day_reservations_only_hourly_active_equipment():
    equipment = [
        make_equipment(id="eq_a", hourly=True),
        make_equipment(id="eq_b"),
        make_equipment(id="eq_c", hourly=True, status=EquipmentStatus.RETIRED),
        make_equipment(id="eq_d", hourly=True),
    ]
    reservations = [
        make_reservation(id="r1", equipment_id="eq_a", start_date=date(2026, 12, 14), end_date=DAY),
        make_reservation(id="r2", equipment_id="eq_a", start_date=date(2026, 12, 16), end_date=date(2026, 12, 17)),
        make_reservation(id="r3", equipment_id="eq_a", start_date=DAY, end_date=DAY, status=ReservationStatus.CANCELLED),
        make_reservation(id="r4", equipment_id="eq_b", start_date=DAY, end_date=DAY),
        make_reservation(id="r5", equipment_id="eq_c", start_date=DAY, end_date=DAY),
    ]
    result = day_reservations(equipment, reservations, DAY)
    assert list(result) == ["eq_a", "eq_d"]
    assert [r.id for r in result["eq_a"]] == ["r1"]
    assert result["eq_d"] == []


def test_peak_conflicts_by_time_overlap():
    reservations = [
        _timed("a", 8, 10, slots=2),
        _timed("b", 9, 11),         # 9–10: a + b = 3 > 2
        _timed("c", 10, 12),        # 10–11: b + c = 2 → v pořádku (konec je bez)
        make_reservation(id="u", start_date=DAY, end_date=DAY, slots_used=2),  # nerozvržená se nepočítá
    ]
    assert peak_conflicts(reservations, DAY, capacity=2) == {"a", "b"}
    assert peak_conflicts(reservations, DAY, capacity=3) == set()


def test_assign_lanes_puts_overlaps_below():
    reservations = [
        _timed("a", 8, 10),
        _timed("b", 9, 11),
        _timed("c", 10, 12),   # navazuje na a → podřádek 0
        _timed("d", 9.5, 9.75),
        make_reservation(id="u", start_date=DAY, end_date=DAY),
    ]
    assert assign_lanes(reservations, DAY) == {"a": 0, "b": 1, "d": 2, "c": 0}


def test_time_axis_non_uniform_round_trip():
    from lab_scheduler.ui.day_axis import TimeAxis

    axis = TimeAxis.fit(left=100, width=1600, focus_start_h=6, focus_end_h=14, ratio=3, min_hour=10)
    assert (axis.other_hour, axis.focus_hour) == (40, 120)  # 8 h × 3 + 16 h = 40 jednotek po 40 px
    assert axis.x_of(6 * 60) == 100 + 6 * 40
    assert axis.x_of(14 * 60) == 100 + 6 * 40 + 8 * 120
    assert axis.right == 1700
    for minutes in (0, 5 * 60 + 45, 6 * 60, 9 * 60 + 15, 14 * 60, 23 * 60 + 45, 24 * 60):
        assert axis.minutes_at(axis.x_of(minutes), 15) == minutes
    assert axis.minutes_at(axis.x_of(9 * 60 + 7), 15) == 9 * 60      # přichycení k nejbližší čtvrthodině
    assert axis.minutes_at(axis.x_of(9 * 60 + 8), 15) == 9 * 60 + 15
    assert axis.minutes_at(0, 15) == 0 and axis.minutes_at(5000, 15) == 24 * 60  # mimo osu → okraj dne


def test_peak_load_and_time_format():
    from lab_scheduler.day_schedule import fmt_time, peak_load

    assert peak_load([_timed("a", 8, 10, slots=2), _timed("b", 9, 11), _timed("c", 10, 12)], DAY) == 3
    assert peak_load([], DAY) == 0
    assert (fmt_time(0), fmt_time(9 * 60 + 5), fmt_time(1440)) == ("00:00", "09:05", "24:00")


def test_time_conflict_days_for_dialog_warning():
    from lab_scheduler.day_schedule import time_conflict_days

    others = [_timed("a", 8, 10), _timed("b", 9, 11), make_reservation(id="u", start_date=DAY, end_date=DAY)]
    assert time_conflict_days(_timed("new", 9.5, 10), others, capacity=2) == {DAY}  # 9:30–10: a + b + new = 3
    assert time_conflict_days(_timed("new", 11, 12), others, capacity=2) == set()   # po b, nerozvržená se nepočítá
    untimed = make_reservation(id="new", start_date=DAY, end_date=DAY)
    assert time_conflict_days(untimed, others, capacity=1) == set()                  # bez času nelze posoudit
