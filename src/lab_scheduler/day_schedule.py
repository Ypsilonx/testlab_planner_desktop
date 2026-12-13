"""Denní rozvrh hodinových zařízení (pohled Den) – logika bez Qt.

Zdroj pravdy zůstává rezervace a její dny; rozvrh jen čte `Reservation.day_times` (čas v daném dni).
Ořez rozvrhu po změně termínu dělá sám model (`Reservation.__post_init__`).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from lab_scheduler.models import Equipment, EquipmentStatus, Reservation, ReservationStatus, TimeRange


def day_reservations(equipment: Iterable[Equipment], reservations: Iterable[Reservation],
                     day: date) -> dict[str, list[Reservation]]:
    """Hodinová zařízení → jejich nezrušené rezervace, které zasahují do dne `day`.

    Klíče jsou všechna hodinová zařízení kromě vyřazených, v pořadí z konfigurace
    (i bez rezervací – pohled Den ukáže prázdný řádek). Volá se se `snapshot.equipment.items`
    a `snapshot.reservations.values()`.
    """
    result: dict[str, list[Reservation]] = {
        e.id: [] for e in equipment if e.hourly and e.status is not EquipmentStatus.RETIRED
    }
    for res in reservations:
        if (
            res.equipment_id in result
            and res.status is not ReservationStatus.CANCELLED
            and res.start_date <= day <= res.end_date
        ):
            result[res.equipment_id].append(res)
    for items in result.values():
        items.sort(key=lambda r: r.id)
    return result


def time_of(res: Reservation, day: date) -> TimeRange | None:
    """Přidělený čas rezervace ve dni `day`; `None` = nerozvrženo."""
    return res.day_times.get(day)


def peak_conflicts(reservations: Iterable[Reservation], day: date, capacity: int) -> set[str]:
    """Id rozvržených rezervací, které se ve dni `day` účastní okamžiku se součtem slotů nad kapacitou.

    Nerozvržené rezervace se nepočítají – jejich čas ještě není známý.
    """
    timed = [(span, res) for res in reservations if (span := time_of(res, day))]
    # souběh se mění jen na začátcích úseků → stačí zkontrolovat okamžiky začátků
    hits: set[str] = set()
    for moment in {span.start for span, _res in timed}:
        running = [res for span, res in timed if span.start <= moment < span.end]
        if sum(res.slots_used for res in running) > capacity:
            hits.update(res.id for res in running)
    return hits


def assign_lanes(reservations: Iterable[Reservation], day: date) -> dict[str, int]:
    """Podřádky rozvržených rezervací dne: překrývající se úseky jdou pod sebe (každý blok 1 podřádek).

    Greedy podle začátku (delší dřív); nerozvržené rezervace ve výsledku nejsou.
    """
    timed = [(span, res.id) for res in reservations if (span := time_of(res, day))]
    timed.sort(key=lambda item: (item[0].start, -item[0].minutes, item[1]))
    lane_ends: list[int] = []  # podřádek → konec posledního úseku v něm
    lanes: dict[str, int] = {}
    for span, res_id in timed:
        lane = next((i for i, end in enumerate(lane_ends) if end <= span.start), len(lane_ends))
        if lane == len(lane_ends):
            lane_ends.append(span.end)
        else:
            lane_ends[lane] = span.end
        lanes[res_id] = lane
    return lanes


def peak_load(reservations: Iterable[Reservation], day: date) -> int:
    """Nejvyšší součet slotů rozvržených rezervací v jednom okamžiku dne `day` (0 = nic rozvrženého)."""
    timed = [(span, res.slots_used) for res in reservations if (span := time_of(res, day))]
    return max((sum(slots for other, slots in timed if other.start <= span.start < other.end)
                for span, _slots in timed), default=0)


def fmt_time(minutes: int) -> str:
    """Minuty od půlnoci jako „HH:MM“ (1440 → „24:00“); stejný zápis ve všech jazycích rozhraní."""
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def time_conflict_days(candidate: Reservation, others: Iterable[Reservation], capacity: int) -> set[date]:
    """Dny, kdy by `candidate` se svým časem překročil kapacitu hodinového zařízení (souběh v čase).

    Obdoba `capacity.conflict_days` pro hodinová zařízení: dny bez přiděleného času se nepočítají,
    původní verze kandidáta (stejné id) se mezi `others` ignoruje.
    """
    rest = [r for r in others if r.id != candidate.id]
    return {
        day for day in candidate.day_times
        if candidate.id in peak_conflicts([*(r for r in rest if r.start_date <= day <= r.end_date), candidate],
                                          day, capacity)
    }
