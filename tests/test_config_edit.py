"""Testy slučování konfiguračních seznamů při souběžné úpravě."""

from __future__ import annotations

import dataclasses

from factories import make_equipment
from lab_scheduler.config_edit import merge_items, new_item_id, take_theirs
from lab_scheduler.models import EquipmentStatus


def _eq(id_, **kw):
    return make_equipment(id=id_, name=id_.upper(), **kw)


def test_foreign_changes_of_other_fields_and_new_items_survive():
    loaded = [_eq("a"), _eq("b")]
    mine = [dataclasses.replace(loaded[0], capacity=4), loaded[1], _eq("moje")]
    current = [loaded[0], dataclasses.replace(loaded[1], name="B nový"), _eq("cizi")]
    merged, collisions = merge_items(current, loaded, mine)
    assert collisions == []
    assert [i.id for i in merged] == ["a", "b", "cizi", "moje"]
    assert merged[0].capacity == 4 and merged[1].name == "B nový"


def test_same_field_collision_and_take_theirs():
    loaded = [_eq("a")]
    mine = [dataclasses.replace(loaded[0], status=EquipmentStatus.BROKEN)]
    current = [dataclasses.replace(loaded[0], status=EquipmentStatus.MAINTENANCE, capacity=3)]
    merged, collisions = merge_items(current, loaded, mine)
    assert collisions == [("a", "status")]
    assert merged[0].status is EquipmentStatus.BROKEN and merged[0].capacity == 3
    theirs = take_theirs(merged, current, collisions)
    assert theirs[0].status is EquipmentStatus.MAINTENANCE and theirs[0].capacity == 3


def test_my_reorder_wins_and_foreign_new_item_goes_last():
    loaded = [_eq("a"), _eq("b"), _eq("c")]
    mine = [loaded[2], loaded[0], loaded[1]]
    current = loaded + [_eq("cizi")]
    merged, _ = merge_items(current, loaded, mine)
    assert [i.id for i in merged] == ["c", "a", "b", "cizi"]


def test_new_item_id_has_list_prefix():
    assert new_item_id("people").startswith("os_") and new_item_id("people") != new_item_id("people")
