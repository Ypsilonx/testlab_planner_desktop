"""Společné továrny testovacích dat – jediné místo, kde testy skládají doménové objekty.

Po změně schématu v `models.py` se upravují jen výchozí hodnoty tady.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from lab_scheduler.models import Comment, Equipment, Reservation, ReservationStatus

FIXED_TIME = datetime(2026, 12, 10, 18, 15, tzinfo=timezone(timedelta(hours=1)))


def make_equipment(**overrides) -> Equipment:
    """Vytvoří zařízení s rozumnými výchozími hodnotami; libovolné pole lze přepsat."""
    values = dict(id="eq_klima_01", name="Klimakomora #1", category="Klima", capacity=4)
    values.update(overrides)
    return Equipment(**values)


def make_reservation(**overrides) -> Reservation:
    """Vytvoří rezervaci s rozumnými výchozími hodnotami; libovolné pole lze přepsat."""
    values = dict(
        id="res_test000001",
        equipment_id="eq_klima_01",
        title="Projekt X – cyklování",
        start_date=date(2026, 12, 14),
        end_date=date(2026, 12, 22),
        version=1,
        project_id="prj_x",
        slots_used=2,
        status=ReservationStatus.TENTATIVE,
        owner="novak",
        updated_at=FIXED_TIME,
        updated_by="novak",
        comments=[Comment(author="novak", time=FIXED_TIME, text="Vzorky v pátek.")],
    )
    values.update(overrides)
    return Reservation(**values)
