"""Logika úprav testu bez Qt: kontrola vstupu z dialogu a sloučení se souběžnou cizí změnou.

Dialog si pamatuje stav, který načetl (`loaded`). Uloží jen pole, která uživatel opravdu změnil
(`changed_fields`). Když mezitím test změnil někdo jiný, `merge_onto` přenese moje změny na
aktuální stav z disku – cizí změny jiných polí přežijí, kolize stejného pole se vrátí k rozhodnutí.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from lab_scheduler.models import FIELD_LABELS, REQUIRED_FIELDS, Reservation, missing_fields
from lab_scheduler.serialization import ModelError

# Pole, která edituje dialog testu (komentáře mají vlastní slučitelnou cestu přes `update`)
EDITABLE_FIELDS = tuple(FIELD_LABELS)


def validate(res: Reservation, capacity: int | None) -> list[str]:
    """Chyby bránící uložení (prázdná povinná pole, víc slotů než má zařízení); prázdný seznam = OK.

    Texty má dialog předem oříznuté; pořadí dat (`end_date` ≥ `start_date`) hlídá model.
    """
    errors = [f"Vyplňte: {FIELD_LABELS[name]}" for name in missing_fields(res, REQUIRED_FIELDS)]
    if capacity is not None and res.slots_used > capacity:
        errors.append(f"Zařízení má jen {capacity} slot(y), test chce {res.slots_used}")
    return errors


def changed_fields(before: Reservation, after: Reservation) -> dict[str, Any]:
    """Editovatelná pole, která se v `after` liší od `before` (hodnoty z `after`)."""
    return {
        name: getattr(after, name)
        for name in EDITABLE_FIELDS
        if getattr(after, name) != getattr(before, name)
    }


def merge_onto(current: Reservation, loaded: Reservation, mine: dict[str, Any]) -> tuple[Reservation, list[str]]:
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
