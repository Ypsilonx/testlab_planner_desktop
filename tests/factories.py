"""Společné továrny testovacích dat – jediné místo, kde testy skládají doménové objekty.

Po změně schématu v `models.py` se upravují jen výchozí hodnoty tady.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from lab_scheduler.models import Comment, Downtime, Equipment, Reservation, ReservationStatus, Test

FIXED_TIME = datetime(2026, 12, 10, 18, 15, tzinfo=timezone(timedelta(hours=1)))


def make_equipment(**overrides) -> Equipment:
    """Vytvoří zařízení s rozumnými výchozími hodnotami; libovolné pole lze přepsat."""
    values = dict(id="eq_klima_01", name="Klimakomora #1", category="Klima", capacity=4)
    values.update(overrides)
    return Equipment(**values)


def make_test(**overrides) -> Test:
    """Vytvoří test s rozumnými výchozími hodnotami; libovolné pole lze přepsat."""
    values = dict(
        id="test_000000000001",
        title="Projekt X – cyklování",
        version=1,
        project_id="prj_x",
        requester="os_novak",
        owner="novak",
        updated_at=FIXED_TIME,
        updated_by="novak",
        comments=[Comment(author="novak", time=FIXED_TIME, text="Vzorky v pátek.")],
    )
    values.update(overrides)
    return Test(**values)


def make_reservation(**overrides) -> Reservation:
    """Vytvoří rezervaci s rozumnými výchozími hodnotami; libovolné pole lze přepsat."""
    values = dict(
        id="res_test000001",
        test_id="test_000000000001",
        equipment_id="eq_klima_01",
        start_date=date(2026, 12, 14),
        end_date=date(2026, 12, 22),
        version=1,
        purpose_id="pu_hlavni",
        slots_used=2,
        status=ReservationStatus.TENTATIVE,
        owner="novak",
        updated_at=FIXED_TIME,
        updated_by="novak",
    )
    values.update(overrides)
    return Reservation(**values)


def make_downtime(**overrides) -> Downtime:
    """Vytvoří nedostupnost (dovolená dvou zařízení) s rozumnými výchozími hodnotami."""
    values = dict(
        id="dt_test00000001",
        equipment_ids=["eq_klima_01", "eq_vib_01"],
        start_date=date(2026, 12, 23),
        end_date=date(2027, 1, 1),
        kind_id="dk_dovolena",
        version=1,
        owner="novak",
        updated_at=FIXED_TIME,
        updated_by="novak",
    )
    values.update(overrides)
    return Downtime(**values)
