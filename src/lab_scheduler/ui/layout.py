"""Rozvržení řádků Ganttu (bez Qt): které rezervace patří ke kterému zařízení a v jaké výšce."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

from lab_scheduler.capacity import assign_lanes, daily_load, lane_count, overbooked_days
from lab_scheduler.downtime import downtime_days
from lab_scheduler.models import Downtime, Equipment, EquipmentStatus, Reservation, ReservationStatus


@dataclass
class RowLayout:
    """Jeden řádek zařízení; `top` je relativně k začátku obsahu (pod hlavičkou)."""

    equipment: Equipment
    top: float
    height: float
    lane_count: int
    lanes: dict[str, int] = field(default_factory=dict)
    reservations: list[Reservation] = field(default_factory=list)
    overbooked: set[date] = field(default_factory=set)
    downtime: dict[date, Downtime] = field(default_factory=dict)  # nedostupné dny zařízení
    load_today: int = 0


def build_rows(
    equipment: Iterable[Equipment],
    reservations: Iterable[Reservation],
    today: date,
    slot_height: float,
    row_padding: float,
    downtimes: Iterable[Downtime] = (),
    window: tuple[date, date] | None = None,
) -> tuple[list[RowLayout], list[Reservation]]:
    """Sestaví řádky zařízení v pořadí z konfigurace (bez vyřazených) a rezervace bez zařízení.

    Zrušené rezervace a smazané nedostupnosti se nezobrazují; nedostupné dny jen v `window` (rozsah osy).
    """
    downtimes = list(downtimes)
    by_equipment: dict[str, list[Reservation]] = defaultdict(list)
    for res in reservations:
        if res.status is not ReservationStatus.CANCELLED:
            by_equipment[res.equipment_id].append(res)

    rows = []
    top = 0.0
    visible_ids = set()
    for eq in equipment:
        if eq.status is EquipmentStatus.RETIRED:
            continue
        visible_ids.add(eq.id)
        items = by_equipment.get(eq.id, [])
        lanes = assign_lanes(items)
        count = lane_count(items, lanes, eq.capacity)
        height = count * slot_height + 2 * row_padding
        rows.append(
            RowLayout(
                equipment=eq,
                top=top,
                height=height,
                lane_count=count,
                lanes=lanes,
                reservations=items,
                overbooked=overbooked_days(items, eq.capacity),
                load_today=daily_load(items).get(today, 0),
                downtime=downtime_days(downtimes, eq.id, window),
            )
        )
        top += height
    orphans = [r for eq_id, items in by_equipment.items() if eq_id not in visible_ids for r in items]
    return rows, orphans


def total_lanes(equipment: Iterable[Equipment], reservations: Iterable[Reservation]) -> tuple[int, int]:
    """Vrátí (počet viditelných řádků, součet podřádků) – pro dopočet výšky slotu v TV režimu."""
    rows, _ = build_rows(equipment, reservations, date.today(), 1.0, 0.0)
    return len(rows), sum(r.lane_count for r in rows)
