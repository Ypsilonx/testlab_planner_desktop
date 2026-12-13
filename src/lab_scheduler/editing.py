"""Logika úprav testu a rezervací bez Qt: kontrola vstupu z dialogu a sloučení se souběžnou cizí změnou.

Dialog si pamatuje stav, který načetl (`loaded`). Uloží jen pole, která uživatel opravdu změnil
(`changed_fields`). Když mezitím test změnil někdo jiný, `merge_onto` přenese moje změny na
aktuální stav z disku – cizí změny jiných polí přežijí, kolize stejného pole se vrátí k rozhodnutí.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from lab_scheduler.i18n import _, plural
from lab_scheduler.models import (
    RESERVATION_FIELD_LABELS,
    RESERVATION_REQUIRED,
    TEST_FIELD_LABELS,
    TEST_REQUIRED,
    Reservation,
    Test,
    missing_fields,
)
from lab_scheduler.serialization import ModelError

# Pole, která edituje dialog (komentáře testu mají vlastní slučitelnou cestu přes `update`)
TEST_FIELDS = tuple(TEST_FIELD_LABELS)
RESERVATION_FIELDS = tuple(RESERVATION_FIELD_LABELS)


def validate_test(test: Test) -> list[str]:
    """Chyby testu bránící uložení (prázdná povinná pole); prázdný seznam = OK. Texty má dialog oříznuté."""
    return [_("Vyplňte: {field}").format(field=TEST_FIELD_LABELS[name]) for name in missing_fields(test, TEST_REQUIRED)]


def validate_reservation(res: Reservation, capacity: int | None) -> list[str]:
    """Chyby rezervace bránící uložení (povinná pole, víc slotů než má zařízení); pořadí dat hlídá model."""
    errors = [_("Vyplňte: {field}").format(field=RESERVATION_FIELD_LABELS[name]) for name in missing_fields(res, RESERVATION_REQUIRED)]
    if capacity is not None and res.slots_used > capacity:
        errors.append(plural(capacity, _("Zařízení má jen {n} slot, rezervace chce {wanted}"),
                             _("Zařízení má jen {n} sloty, rezervace chce {wanted}"),
                             _("Zařízení má jen {n} slotů, rezervace chce {wanted}"), wanted=res.slots_used))
    return errors


def changed_fields(before: Any, after: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    """Pole z `fields`, která se v `after` liší od `before` (hodnoty z `after`)."""
    return {name: getattr(after, name) for name in fields if getattr(after, name) != getattr(before, name)}


@dataclasses.dataclass
class RecordEdit:
    """Rozpracovaná úprava jednoho záznamu (test / rezervace) v dialogu.

    `loaded` = stav, ze kterého formulář vyšel (základ pro „co jsem změnil“),
    `base` = poslední známý stav z disku (nese verzi pro uložení), `is_new` = ještě neexistuje.
    """

    kind: str  # "test" / "reservation" – druh záznamu pro `Storage`
    loaded: Any
    is_new: bool = False
    base: Any = None

    def __post_init__(self) -> None:
        """Bez zadaného `base` vychází ukládání z načteného stavu."""
        if self.base is None:
            self.base = self.loaded

    @property
    def fields(self) -> tuple[str, ...]:
        """Pole, která edituje dialog."""
        return TEST_FIELDS if self.kind == "test" else RESERVATION_FIELDS

    def changes(self, candidate: Any) -> dict[str, Any]:
        """Pole, která uživatel ve formuláři změnil (u nového záznamu všechna vyplněná)."""
        return changed_fields(self.loaded, candidate, self.fields)

    def saved(self, obj: Any) -> None:
        """Záznam se uložil: od teď je to výchozí stav (opakované uložení ho nepošle znovu)."""
        self.loaded = self.base = obj
        self.is_new = False


def merge_onto(current: Any, loaded: Any, mine: dict[str, Any]) -> tuple[Any, list[str]]:
    """Přenese moje změny `mine` na aktuální stav `current` (verze z disku).

    Vrací `(sloučený záznam, kolize)`. Kolize = pole, které jsem změnil já a mezitím ho jinak
    změnil i někdo jiný; sloučený záznam v nich obsahuje moji hodnotu (rozhodne uživatel).
    Sloučený záznam nese verzi `current`, takže jde rovnou uložit.
    """
    collisions = [
        name
        for name, value in mine.items()
        if getattr(current, name) != getattr(loaded, name) and getattr(current, name) != value
    ]
    try:
        return dataclasses.replace(current, **mine), collisions
    except ModelError:
        # moje „od“ + jejich „do“ (nebo naopak) dávají nesmyslný termín → termín řeší uživatel
        dates = {"start_date": current.start_date, "end_date": current.end_date}
        merged = dataclasses.replace(current, **{**mine, **dates})
        return merged, sorted(set(collisions) | {"start_date", "end_date"})
