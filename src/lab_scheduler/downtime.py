"""Nedostupnost zařízení (dovolená, kalibrace, servis): výpočty nad záznamy `Downtime` bez Qt."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta

from lab_scheduler.i18n import _, fmt_date
from lab_scheduler.models import Downtime


def downtime_days(downtimes: Iterable[Downtime], equipment_id: str,
                  window: tuple[date, date] | None = None) -> dict[date, Downtime]:
    """Vrátí nedostupné dny zařízení → nedostupnost, která je pokrývá (smazané se ignorují).

    Překrývají-li se dvě nedostupnosti, den patří té s dřívějším začátkem (stabilní barva v Ganttu).
    `window` = (první, poslední den) časové osy – dny mimo se nepočítají (překlep v roce = tisíce dní).
    """
    days: dict[date, Downtime] = {}
    mine = [d for d in downtimes if not d.cancelled and equipment_id in d.equipment_ids]
    for dt in sorted(mine, key=lambda d: (d.start_date, d.id)):
        day, last = dt.start_date, dt.end_date
        if window:
            day, last = max(day, window[0]), min(last, window[1])
        while day <= last:
            days.setdefault(day, dt)
            day += timedelta(days=1)
    return days


def overlapping(downtimes: Iterable[Downtime], equipment_id: str, start: date, end: date) -> list[Downtime]:
    """Nedostupnosti zařízení, které zasahují do intervalu `start`–`end` (včetně), seřazené podle začátku."""
    hits = [d for d in downtimes
            if not d.cancelled and equipment_id in d.equipment_ids
            and d.start_date <= end and d.end_date >= start]
    return sorted(hits, key=lambda d: (d.start_date, d.id))


def overlap_text(hits: Iterable[Downtime], kind_names: dict[str, str]) -> str:
    """Popis zasažených nedostupností do upozornění, např. „Dovolená 23.12.–01.01., Servis 05.01.–06.01.“."""
    return ", ".join(f"{kind_names.get(d.kind_id, _('Nedostupnost'))} "
                     f"{fmt_date(d.start_date, 'short')}–{fmt_date(d.end_date, 'short')}" for d in hits)
