"""Svátky podle země laboratoře (bez Qt) – knihovna `holidays` má data přibalená, za běhu nic nestahuje.

Země patří k datům laboratoře (`config/lab.json`), ne k jazyku uživatele: všichni v jedné laboratoři
vidí stejné svátky. Názvy svátků jsou v jazyce rozhraní, pokud je knihovna pro danou zemi umí.
"""

from __future__ import annotations

import functools
from dataclasses import dataclass
from datetime import date

import holidays

from lab_scheduler import i18n
from lab_scheduler.i18n import _

COUNTRIES = ("CZ", "DE", "SK")  # nabízené v Nastavení; "" = bez svátků
# spolkové země Německa (vlastní jména – stejná ve všech jazycích)
DE_STATES = {
    "BW": "Baden-Württemberg", "BY": "Bayern", "BE": "Berlin", "BB": "Brandenburg", "HB": "Bremen",
    "HH": "Hamburg", "HE": "Hessen", "MV": "Mecklenburg-Vorpommern", "NI": "Niedersachsen",
    "NW": "Nordrhein-Westfalen", "RP": "Rheinland-Pfalz", "SL": "Saarland", "SN": "Sachsen",
    "ST": "Sachsen-Anhalt", "SH": "Schleswig-Holstein", "TH": "Thüringen",
}
# jazyk rozhraní → jazyky názvů v knihovně podle přednosti (slovenština je Čechovi bližší než angličtina)
_NAME_LANGUAGES = {"cs": ("cs", "sk"), "en": ("en_US",), "de": ("de",)}


def country_name(code: str) -> str:
    """Název země pro Nastavení (`""` = bez svátků)."""
    return {"CZ": _("Česko"), "DE": _("Německo"), "SK": _("Slovensko")}.get(code, _("bez svátků"))


def subdivisions(country: str) -> dict[str, str]:
    """Regiony se vlastními svátky (kód → název); u zemí bez nich prázdné."""
    return dict(DE_STATES) if country == "DE" else {}


def normalize(country: str, subdivision: str) -> tuple[str, str]:
    """Platná dvojice země + region: neznámá země → bez svátků, region mimo zemi → jen celostátní svátky.

    `config/lab.json` je sdílený soubor (ruční úprava, sloučení souběžných změn dvou adminů může dát
    např. SK + BY) a knihovna `holidays` na neplatnou kombinaci vyhodí výjimku – při každém překreslení plánu.
    """
    if country not in COUNTRIES:
        return "", ""
    return country, subdivision if subdivision in subdivisions(country) else ""


@dataclass(frozen=True)
class HolidayCalendar:
    """Svátky jedné laboratoře; `country=""` = žádné svátky (jen víkendy). Neplatné hodnoty opraví `normalize`."""

    country: str = "CZ"
    subdivision: str = ""

    def __post_init__(self) -> None:
        """Neplatnou zemi / region nahradí platnou dvojicí (frozen → `object.__setattr__`)."""
        country, subdivision = normalize(self.country, self.subdivision)
        object.__setattr__(self, "country", country)
        object.__setattr__(self, "subdivision", subdivision)

    def name(self, day: date) -> str | None:
        """Název svátku, nebo None, pokud den není státní svátek."""
        return _year(self.country, self.subdivision, day.year, i18n.current()).get(day)

    def is_holiday(self, day: date) -> bool:
        """Je den státní svátek?"""
        return self.name(day) is not None

    def is_working_day(self, day: date) -> bool:
        """Pracovní den = ne víkend a ne svátek."""
        return day.weekday() < 5 and not self.is_holiday(day)


@functools.cache
def _year(country: str, subdivision: str, year: int, language: str) -> dict[date, str]:
    """Svátky jednoho roku (cache – Gantt se ptá při každém překreslení)."""
    if not country:
        return {}
    cls = holidays.country_holidays(country).__class__
    supported = getattr(cls, "supported_languages", ())
    name_language = next((lang for lang in (*_NAME_LANGUAGES.get(language, ()), "en_US") if lang in supported), None)
    found = holidays.country_holidays(country, subdiv=subdivision or None, years=year, language=name_language)
    return dict(found.items())
