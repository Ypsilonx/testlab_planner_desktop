"""Testy kapacity a rozvržení do podřádků."""

from __future__ import annotations

from datetime import date

from factories import make_reservation
from lab_scheduler.capacity import (
    assign_lanes,
    conflict_days,
    daily_load,
    lane_count,
    overbooked_days,
    reservation_days,
)
from lab_scheduler.models import ReservationStatus


def _res(rid, start, end, slots=1, **kw):
    """Rezervace v prosinci 2026 zadaná jen dny v měsíci."""
    return make_reservation(
        id=rid, start_date=date(2026, 12, start), end_date=date(2026, 12, end), slots_used=slots, **kw
    )


def test_days_are_inclusive():
    assert len(reservation_days(_res("a", 14, 22))) == 9
    assert reservation_days(_res("a", 5, 5)) == [date(2026, 12, 5)]


def test_load_ignores_cancelled():
    load = daily_load([_res("a", 1, 2, 2), _res("b", 2, 3, 1), _res("c", 2, 2, 5, status=ReservationStatus.CANCELLED)])
    assert load == {date(2026, 12, 1): 2, date(2026, 12, 2): 3, date(2026, 12, 3): 1}


def test_overbooked_and_conflict_days():
    others = [_res("a", 1, 10, 3)]
    assert overbooked_days([*others, _res("b", 8, 12, 2)], capacity=4) == {date(2026, 12, d) for d in (8, 9, 10)}
    # přetahovaný blok "a" se nepočítá dvakrát
    assert conflict_days(_res("a", 5, 6, 3), others, capacity=4) == set()
    assert conflict_days(_res("b", 10, 11, 2), others, capacity=4) == {date(2026, 12, 10)}


def test_lanes_without_overlap():
    a, b = _res("a", 1, 10, 2), _res("b", 5, 12, 2)
    lanes = assign_lanes([b, a])
    assert lanes == {"a": 0, "b": 2}
    assert lane_count([a, b], lanes, capacity=4) == 4


def test_touching_vs_adjacent_ranges():
    # konec 14. a začátek 14. = souběh (datumy včetně) → různé podřádky
    assert assign_lanes([_res("a", 10, 14), _res("b", 14, 20)]) == {"a": 0, "b": 1}
    # konec 13. a začátek 14. → stejný podřádek
    assert assign_lanes([_res("a", 10, 13), _res("b", 14, 20)]) == {"a": 0, "b": 0}


def test_overflow_lanes_extend_row():
    items = [_res("a", 1, 5, 3), _res("b", 2, 4, 2)]
    lanes = assign_lanes(items)
    assert lanes["b"] == 3  # nevejde se do kapacity 4 → přetéká
    assert lane_count(items, lanes, capacity=4) == 5
    assert lane_count([], {}, capacity=2) == 2
