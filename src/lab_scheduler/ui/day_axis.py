"""Časová osa pohledu Den s nerovnoměrnou šířkou hodin – převody čas ⇄ x (bez Qt, testovatelné).

Veškeré převody v pohledu Den jdou jen přes `TimeAxis.x_of` a `TimeAxis.minutes_at`;
přichycení k mřížce se dělá až po převodu na čas.
"""

from __future__ import annotations

from dataclasses import dataclass

from lab_scheduler.models import MINUTES_PER_DAY


@dataclass(frozen=True)
class TimeAxis:
    """Osa 0–24 h od x = `left`; úsek `focus_start`–`focus_end` (minuty) má hodinu širokou `focus_hour`."""

    left: float
    focus_start: int
    focus_end: int
    focus_hour: float  # px na hodinu v pracovní době
    other_hour: float  # px na hodinu mimo ni

    @classmethod
    def fit(cls, left: float, width: float, focus_start_h: int, focus_end_h: int, ratio: float,
            min_hour: float) -> TimeAxis:
        """Osa roztažená na `width` px (užší hodina aspoň `min_hour`, pak osa přesáhne šířku)."""
        focus_hours = focus_end_h - focus_start_h
        units = focus_hours * ratio + (24 - focus_hours)
        other = max(width / units, min_hour)
        return cls(left, focus_start_h * 60, focus_end_h * 60, other * ratio, other)

    @property
    def right(self) -> float:
        """x konce dne (24:00)."""
        return self.x_of(MINUTES_PER_DAY)

    def x_of(self, minutes: float) -> float:
        """x-souřadnice času `minutes` od půlnoci."""
        before = min(minutes, self.focus_start)
        inside = min(max(minutes - self.focus_start, 0), self.focus_end - self.focus_start)
        after = max(minutes - self.focus_end, 0)
        return self.left + (before + after) * self.other_hour / 60 + inside * self.focus_hour / 60

    def minutes_at(self, x: float, step: int = 1) -> int:
        """Čas pod x, zaokrouhlený na `step` minut a oříznutý na 0–24:00."""
        start_x, end_x = self.x_of(self.focus_start), self.x_of(self.focus_end)
        if x <= start_x:
            minutes = (x - self.left) * 60 / self.other_hour
        elif x <= end_x:
            minutes = self.focus_start + (x - start_x) * 60 / self.focus_hour
        else:
            minutes = self.focus_end + (x - end_x) * 60 / self.other_hour
        snapped = round(minutes / step) * step
        return min(max(snapped, 0), MINUTES_PER_DAY)
