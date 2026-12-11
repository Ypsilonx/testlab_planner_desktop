"""Kapacita zařízení: denní vytížení, přetížené dny a rozvržení testů do podřádků (slotů).

Datumy jsou včetně (`end_date` patří do rezervace). Zrušené rezervace kapacitu nečerpají.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import date, timedelta

from lab_scheduler.models import Reservation, ReservationStatus


def reservation_days(res: Reservation) -> list[date]:
    """Vrátí všechny dny rezervace včetně začátku i konce."""
    span = (res.end_date - res.start_date).days
    return [res.start_date + timedelta(days=i) for i in range(span + 1)]


def daily_load(reservations: Iterable[Reservation]) -> dict[date, int]:
    """Součet obsazených slotů po dnech (bez zrušených rezervací)."""
    load: dict[date, int] = defaultdict(int)
    for res in reservations:
        if res.status is ReservationStatus.CANCELLED:
            continue
        for day in reservation_days(res):
            load[day] += res.slots_used
    return dict(load)


def overbooked_days(reservations: Iterable[Reservation], capacity: int) -> set[date]:
    """Dny, kdy součet slotů překračuje kapacitu zařízení."""
    return {day for day, used in daily_load(reservations).items() if used > capacity}


def conflict_days(candidate: Reservation, others: Iterable[Reservation], capacity: int) -> set[date]:
    """Dny, kdy by `candidate` (např. během přetahování) překročil kapacitu.

    Původní verze kandidáta (stejné id) se mezi `others` ignoruje.
    """
    rest = [r for r in others if r.id != candidate.id]
    return overbooked_days([*rest, candidate], capacity) & set(reservation_days(candidate))


def assign_lanes(reservations: Iterable[Reservation]) -> dict[str, int]:
    """Přiřadí každé rezervaci první podřádek; blok zabírá podřádky `[lane, lane + slots_used)`.

    Greedy: řazení podle začátku, delší dřív; každý blok dostane nejnižší souvislý volný úsek
    podřádků. Co se do kapacity nevejde (přetížení nebo fragmentace), dostane podřádek ≥ kapacita
    – vykreslí se pod řádkem zařízení, nic nezmizí. Rezervace k zobrazení vybírá volající.
    """
    ordered = sorted(reservations, key=lambda r: (r.start_date, -(r.end_date - r.start_date).days, r.id))
    busy: dict[int, list[tuple[date, date]]] = defaultdict(list)  # podřádek → obsazené intervaly
    lanes: dict[str, int] = {}

    def free(lane: int, res: Reservation) -> bool:
        return all(res.end_date < start or res.start_date > end for start, end in busy[lane])

    for res in ordered:
        lane = 0
        while not all(free(lane + k, res) for k in range(res.slots_used)):
            lane += 1
        for k in range(res.slots_used):
            busy[lane + k].append((res.start_date, res.end_date))
        lanes[res.id] = lane
    return lanes


def lane_count(reservations: Iterable[Reservation], lanes: dict[str, int], capacity: int) -> int:
    """Počet podřádků potřebných pro řádek zařízení (aspoň kapacita, víc při přetečení)."""
    used = (lanes[r.id] + r.slots_used for r in reservations if r.id in lanes)
    return max(capacity, *used, 0)
