"""Testy státních svátků ČR."""

from __future__ import annotations

from datetime import date

import pytest

from lab_scheduler.holidays import czech_holidays, easter_sunday, holiday_name


@pytest.mark.parametrize(
    ("year", "expected"),
    [(2024, date(2024, 3, 31)), (2025, date(2025, 4, 20)), (2026, date(2026, 4, 5)), (2027, date(2027, 3, 28))],
)
def test_easter_sunday(year, expected):
    assert easter_sunday(year) == expected


def test_holidays_2026():
    holidays = czech_holidays(2026)
    assert len(holidays) == 13
    assert holidays[date(2026, 4, 3)] == "Velký pátek"
    assert holidays[date(2026, 4, 6)] == "Velikonoční pondělí"
    assert holiday_name(date(2026, 12, 25)) == "1. svátek vánoční"
    assert holiday_name(date(2026, 12, 23)) is None
