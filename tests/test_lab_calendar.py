"""Svátky podle země laboratoře: CZ, DE se spolkovou zemí, SK, bez svátků; názvy podle jazyka."""

from __future__ import annotations

from datetime import date

from lab_scheduler import i18n
from lab_scheduler.lab_calendar import HolidayCalendar, subdivisions


def test_czech_holidays_including_easter():
    cz = HolidayCalendar("CZ")
    assert cz.name(date(2026, 12, 24)) == "Štědrý den"
    assert cz.is_holiday(date(2026, 4, 3)) and cz.is_holiday(date(2026, 4, 6))  # Velký pátek, Velikonoční pondělí
    assert not cz.is_holiday(date(2026, 12, 23))
    assert not cz.is_working_day(date(2026, 12, 26)) and cz.is_working_day(date(2026, 12, 23))


def test_german_holidays_depend_on_state():
    epiphany = date(2027, 1, 6)
    assert HolidayCalendar("DE", "BY").is_holiday(epiphany)  # Tři králové v Bavorsku
    assert not HolidayCalendar("DE", "BE").is_holiday(epiphany)  # v Berlíně ne
    assert not HolidayCalendar("DE", "BY").is_holiday(date(2026, 12, 24))  # Štědrý den v DE není svátek
    assert "BY" in subdivisions("DE") and subdivisions("CZ") == {}


def test_slovak_and_no_holidays():
    assert HolidayCalendar("SK").is_holiday(date(2026, 8, 29))  # SNP
    none = HolidayCalendar("")
    assert not none.is_holiday(date(2026, 12, 25)) and none.is_working_day(date(2026, 12, 25))


def test_holiday_names_follow_ui_language():
    try:
        i18n.setup("en")
        assert HolidayCalendar("CZ").name(date(2026, 12, 24)) == "Christmas Eve"
        i18n.setup("de")
        assert HolidayCalendar("DE", "BY").name(date(2027, 1, 6)) == "Heilige Drei Könige"
    finally:
        i18n.setup("cs")


def test_lab_config_default_czech_and_saved_country(tmp_path):
    import dataclasses

    from lab_scheduler.storage import Storage

    storage = Storage(tmp_path, "novak", "PC1")
    storage.ensure_layout()
    lab = storage.load_config("lab")
    assert lab.version == 0 and (lab.settings.country, lab.settings.subdivision) == ("CZ", "")
    saved = storage.save_config("lab", dataclasses.replace(
        lab, items=[dataclasses.replace(lab.settings, country="DE", subdivision="BY")]))
    snapshot = storage.load_snapshot()
    assert saved.version == 1 and snapshot.lab.settings.country == "DE" and snapshot.lab.settings.subdivision == "BY"


def test_invalid_country_or_state_from_shared_file_does_not_crash():
    # regrese: SK + BY (sloučení dvou adminů) nebo neznámá země → holidays vyhodí výjimku při kreslení
    assert HolidayCalendar("SK", "BY") == HolidayCalendar("SK")
    assert HolidayCalendar("SK", "BY").is_holiday(date(2026, 8, 29))
    unknown = HolidayCalendar("XX", "BY")
    assert (unknown.country, unknown.subdivision) == ("", "")
    assert not unknown.is_holiday(date(2026, 12, 25))


def test_slovak_holiday_names_in_czech_ui_are_slovak_not_english():
    assert HolidayCalendar("SK").name(date(2026, 12, 24)) == "Štedrý deň"
