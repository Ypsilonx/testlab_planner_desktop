"""Státní svátky ČR – počítané lokálně (aplikace běží v síti bez internetu)."""

from __future__ import annotations

import functools
from datetime import date, timedelta

# Svátky s pevným datem: (měsíc, den, název)
_FIXED = [
    (1, 1, "Den obnovy samostatného českého státu, Nový rok"),
    (5, 1, "Svátek práce"),
    (5, 8, "Den vítězství"),
    (7, 5, "Den slovanských věrozvěstů Cyrila a Metoděje"),
    (7, 6, "Den upálení mistra Jana Husa"),
    (9, 28, "Den české státnosti"),
    (10, 28, "Den vzniku samostatného československého státu"),
    (11, 17, "Den boje za svobodu a demokracii"),
    (12, 24, "Štědrý den"),
    (12, 25, "1. svátek vánoční"),
    (12, 26, "2. svátek vánoční"),
]


def easter_sunday(year: int) -> date:
    """Velikonoční neděle podle gregoriánského kalendáře (anonymní algoritmus Meeus/Jones/Butcher)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741 – názvy podle algoritmu
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


@functools.cache
def czech_holidays(year: int) -> dict[date, str]:
    """Všechny státní svátky ČR v daném roce: {datum: název}."""
    result = {date(year, m, d): name for m, d, name in _FIXED}
    easter = easter_sunday(year)
    result[easter - timedelta(days=2)] = "Velký pátek"
    result[easter + timedelta(days=1)] = "Velikonoční pondělí"
    return result


def holiday_name(day: date) -> str | None:
    """Název svátku, nebo None, pokud den není státní svátek."""
    return czech_holidays(day.year).get(day)
