"""Vícejazyčnost: úplnost překladů EN/DE, výběr jazyka, formát data a procent."""

from __future__ import annotations

from datetime import date

import pytest
import translate

from lab_scheduler import i18n


@pytest.fixture(scope="module", autouse=True)
def _compiled():
    translate.compile_all()  # .mo nejsou v gitu – vyrobit z .po


@pytest.fixture(autouse=True)
def _czech_after_test():
    yield
    i18n.setup("cs")  # ostatní testy počítají s češtinou


@pytest.mark.parametrize("language", translate.TARGET_LANGUAGES)
def test_every_text_in_code_is_translated(language):
    catalog = translate.read_catalog(language)
    missing = []
    for message in translate.extract_template():
        entry = catalog.get(message.id, context=message.context) if message.id else None
        if message.id and (entry is None or not entry.string):
            missing.append((message.context, message.id))
    assert missing == [], f"{language}: chybí překlad – spusť tools/translate.py extract a doplň .po"


def test_placeholders_match_original():
    for language in translate.TARGET_LANGUAGES:
        for m in translate.read_catalog(language):
            if m.id and isinstance(m.id, str):
                assert set(_fields(m.id)) == set(_fields(m.string)), (language, m.id)


def _fields(text: str) -> list[str]:
    import string
    return [name for _, name, _, _ in string.Formatter().parse(text) if name]


def test_pick_language():
    assert i18n.pick_language("de", "cs_CZ") == "de"  # uložená volba má přednost
    assert i18n.pick_language("", "de_AT") == "de"
    assert i18n.pick_language("", "fr_FR") == "en"


def test_formats_per_language():
    day = date(2026, 12, 13)
    assert (i18n.fmt_date(day), i18n.fmt_range(date(2026, 12, 1), day), i18n.fmt_percent(0.735)) == \
        ("13.12.2026", "01.12. – 13.12.2026", "73,5 %")
    i18n.setup("en")
    assert (i18n.fmt_date(day), i18n.weekday_short(day), i18n.week_label(50), i18n.fmt_percent(0.735)) == \
        ("13 Dec 2026", "Sun", "W 50", "73.5%")
    i18n.setup("de")
    assert (i18n.weekday_short(day), i18n._("Nový test"), i18n.month_name(3)) == ("So", "Neuer Test", "März")
