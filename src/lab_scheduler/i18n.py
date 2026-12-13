"""Vícejazyčnost (bez Qt): překlad statických textů přes `gettext`, formát data podle jazyka.

Zdrojový jazyk textů v kódu je čeština (`_("Uložit")`); katalogy `locale/<jazyk>/LC_MESSAGES/lab_scheduler.mo`
vyrábí `tools/i18n.py compile`. Bez `setup()` (testy) platí čeština.

Pozor: konstanty na úrovni modulu se překládají při importu → `setup()` musí proběhnout před importem UI.
Uvnitř `_()` nikdy f-string (`_(f"…{x}")` se v katalogu nenajde) → `_("… {x}").format(x=…)`.
"""

from __future__ import annotations

import gettext
from datetime import date
from pathlib import Path

DOMAIN = "lab_scheduler"
LOCALE_DIR = Path(__file__).parent / "locale"
LANGUAGES = {"cs": "Čeština", "en": "English", "de": "Deutsch"}  # názvy v daném jazyce (menu Jazyk)
DEFAULT_LANGUAGE = "en"  # když jazyk Windows není mezi nabízenými

_translation: gettext.NullTranslations = gettext.NullTranslations()
_language = "cs"


def setup(language: str) -> None:
    """Zapne jazyk rozhraní (`cs` / `en` / `de`); chybějící katalog = čeština."""
    global _translation, _language
    _language = language if language in LANGUAGES else DEFAULT_LANGUAGE
    if _language == "cs":
        _translation = gettext.NullTranslations()
    else:
        _translation = gettext.translation(DOMAIN, LOCALE_DIR, languages=[_language], fallback=True)


def current() -> str:
    """Kód aktuálního jazyka (`cs` / `en` / `de`)."""
    return _language


def pick_language(saved: str, system: str) -> str:
    """Jazyk při startu: uložená volba uživatele → jazyk Windows (např. `de_DE`) → angličtina."""
    if saved in LANGUAGES:
        return saved
    system = system.split("_")[0].split("-")[0].lower()
    return system if system in LANGUAGES else DEFAULT_LANGUAGE


def _(text: str) -> str:
    """Přeloží statický text (msgid = česky)."""
    return _translation.gettext(text)


def pgettext(context: str, text: str) -> str:
    """Přeloží krátký text s kontextem – stejné slovo může znamenat různé věci („Ne“ = neděle / ne)."""
    return _translation.pgettext(context, text)


def plural(n: int, one: str, few: str, many: str, **values: object) -> str:
    """Text s počtem podle českých tvarů (1 / 2–4 / ostatní), už přeložené volajícím `_()`.

    Např. `plural(n, _("{n} slot"), _("{n} sloty"), _("{n} slotů"))`. Angličtině a němčině stačí,
    že „one“ padne jen na 1 (few i many přeloží stejně). Místo `ngettext`, protože čeština je
    výchozí jazyk bez katalogu a `NullTranslations` zná jen dva tvary. `values` = další zástupné hodnoty.
    """
    text = one if n == 1 else few if 2 <= n <= 4 else many
    return text.format(n=n, **values)


def _months() -> list[str]:
    return [_("leden"), _("únor"), _("březen"), _("duben"), _("květen"), _("červen"),
            _("červenec"), _("srpen"), _("září"), _("říjen"), _("listopad"), _("prosinec")]


def _months_short() -> list[str]:
    return [pgettext("měsíc", "led"), pgettext("měsíc", "úno"), pgettext("měsíc", "bře"), pgettext("měsíc", "dub"),
            pgettext("měsíc", "kvě"), pgettext("měsíc", "čvn"), pgettext("měsíc", "čvc"), pgettext("měsíc", "srp"),
            pgettext("měsíc", "zář"), pgettext("měsíc", "říj"), pgettext("měsíc", "lis"), pgettext("měsíc", "pro")]


def _weekdays() -> list[str]:
    return [pgettext("den", "Po"), pgettext("den", "Út"), pgettext("den", "St"), pgettext("den", "Čt"),
            pgettext("den", "Pá"), pgettext("den", "So"), pgettext("den", "Ne")]


def month_name(month: int) -> str:
    """Název měsíce (1–12) v aktuálním jazyce."""
    return _months()[month - 1]


def weekday_short(day: date) -> str:
    """Zkratka dne v týdnu (Po / Mon / Mo)."""
    return _weekdays()[day.weekday()]


def week_label(number: int) -> str:
    """Číslo týdne v hlavičce Ganttu (KW 50 / W 50)."""
    return _("KW {n}").format(n=number)


def fmt_date(day: date, style: str = "long") -> str:
    """Datum podle jazyka.

    `long`: 13.12.2026 / 13 Dec 2026; `short` (bez roku): 13.12. / 13 Dec.
    """
    if _language == "en":
        text = f"{day.day} {_months_short()[day.month - 1]}"
        return text if style == "short" else f"{text} {day.year}"
    return f"{day:%d.%m.}" if style == "short" else f"{day:%d.%m.%Y}"


def qt_date_format() -> str:
    """Formát pro `QDateEdit.setDisplayFormat` podle jazyka (měsíc slovem jen v angličtině)."""
    return "d MMM yyyy" if _language == "en" else "dd.MM.yyyy"


def fmt_range(start: date, end: date) -> str:
    """Interval „13.12. – 20.12.2026“ (začátek bez roku, je-li stejný jako u konce)."""
    first = fmt_date(start, "short" if start.year == end.year else "long")
    return f"{first} – {fmt_date(end)}"


def fmt_percent(value: float) -> str:
    """Procenta s jedním desetinným místem; čárka v češtině a němčině (73,5 %), tečka v angličtině (73.5%)."""
    if _language == "en":
        return f"{value * 100:.1f}%"
    return f"{value * 100:.1f} %".replace(".", ",")
