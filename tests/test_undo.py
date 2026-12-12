"""Testy historie Zpět / Znovu (logika bez Qt)."""

from __future__ import annotations

import dataclasses
from datetime import date

from factories import make_reservation
from lab_scheduler.models import ReservationStatus
from lab_scheduler.undo import UndoEntry, UndoStack, created, edited


def test_undo_restores_only_my_fields_and_keeps_foreign_change():
    loaded = make_reservation(start_date=date(2026, 12, 1), end_date=date(2026, 12, 3), note="")
    moved = {"start_date": date(2026, 12, 8), "end_date": date(2026, 12, 10)}
    entry = UndoEntry("přesun", (edited("reservation", loaded, moved),))
    # na disku: můj přesun + cizí poznámka
    current = dataclasses.replace(loaded, **moved, note="kolega", version=loaded.version + 2)

    [step] = entry.undo_steps()
    assert step.foreign_fields(current) == []
    undone = step.apply(current)
    assert (undone.start_date, undone.note, undone.version) == (date(2026, 12, 1), "kolega", current.version)


def test_foreign_change_of_same_field_is_reported():
    loaded = make_reservation(slots_used=1)
    entry = UndoEntry("sloty", (edited("reservation", loaded, {"slots_used": 2}),))
    [step] = entry.undo_steps()
    assert step.foreign_fields(dataclasses.replace(loaded, slots_used=3)) == ["slots_used"]
    assert step.foreign_fields(dataclasses.replace(loaded, slots_used=1)) == []  # už vráceno jinde
    assert step.changes(dataclasses.replace(loaded, slots_used=1)) == {}


def test_created_reservation_is_undone_by_cancelling_and_redone_back():
    res = make_reservation(status=ReservationStatus.PLANNED)
    entry = UndoEntry("nový test", (created(res),))
    [undo] = entry.undo_steps()
    assert undo.apply(res).status is ReservationStatus.CANCELLED
    [redo] = entry.redo_steps()
    assert redo.apply(undo.apply(res)).status is ReservationStatus.PLANNED


def test_stack_order_redo_cleared_and_limit():
    stack = UndoStack(limit=2)
    entries = [UndoEntry(str(i), (created(make_reservation(id=f"res_{i}")),)) for i in range(3)]
    for entry in entries:
        stack.push(entry)
    assert stack.next_undo() is entries[2]
    stack.undone()
    stack.undone()
    assert stack.next_undo() is None  # nejstarší zahodil limit
    assert stack.next_redo() is entries[1]
    stack.redone()
    assert stack.next_undo() is entries[1]
    stack.push(UndoEntry("nová", (created(make_reservation()),)))
    assert stack.next_redo() is None
    stack.push(UndoEntry("prázdná", ()))  # akce bez změn se neukládá
    assert stack.next_undo().label == "nová"
