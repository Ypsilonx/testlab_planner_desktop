"""Testy logiky úprav: kontrola vstupu a sloučení se souběžnou cizí změnou."""

from __future__ import annotations

import dataclasses
from datetime import date

from factories import make_reservation, make_test

from lab_scheduler.editing import (
    RESERVATION_FIELDS,
    TEST_FIELDS,
    changed_fields,
    merge_onto,
    validate_reservation,
    validate_test,
)


def test_validate_required_and_capacity():
    assert validate_test(make_test(title="", project_id="")) == ["Vyplňte: Název", "Vyplňte: Projekt"]
    errors = validate_reservation(make_reservation(purpose_id="", slots_used=3), capacity=2)
    assert "Vyplňte: Účel" in errors and any("jen 2 slot" in e for e in errors)
    assert validate_test(make_test()) == [] and validate_reservation(make_reservation(), capacity=4) == []


def test_changed_fields_only_edited():
    loaded = make_test()
    edited = dataclasses.replace(loaded, title="Nový název", note="pozn.")
    assert changed_fields(loaded, edited, TEST_FIELDS) == {"title": "Nový název", "note": "pozn."}
    res = make_reservation()
    assert changed_fields(res, dataclasses.replace(res, slots_used=1), RESERVATION_FIELDS) == {"slots_used": 1}


def test_merge_keeps_their_other_fields():
    loaded = make_test(version=1)
    theirs = dataclasses.replace(loaded, version=2, samples="10 ks")  # někdo jiný změnil vzorky
    merged, collisions = merge_onto(theirs, loaded, {"title": "Můj název"})
    assert collisions == []
    assert merged.title == "Můj název" and merged.samples == "10 ks" and merged.version == 2


def test_merge_reports_collision_but_not_same_value():
    loaded = make_test(version=1, note="")
    theirs = dataclasses.replace(loaded, version=2, note="jejich", title="Stejně")
    merged, collisions = merge_onto(theirs, loaded, {"note": "moje", "title": "Stejně"})
    assert collisions == ["note"]  # stejnou hodnotu u title nepovažovat za kolizi
    assert merged.note == "moje"


def test_merge_impossible_dates_become_collision():
    loaded = make_reservation(start_date=date(2026, 12, 14), end_date=date(2026, 12, 22))
    theirs = dataclasses.replace(loaded, version=2, end_date=date(2026, 12, 16))  # zkrátili test
    merged, collisions = merge_onto(theirs, loaded, {"start_date": date(2026, 12, 20)})  # já posunul začátek
    assert {"start_date", "end_date"} <= set(collisions)
    assert merged.start_date <= merged.end_date
