"""Úpravy konfiguračních seznamů (zařízení, projekty, stavy, účely, osoby, druhy nedostupnosti) – logika bez Qt.

Seznam se ukládá jako celek s verzí (`Storage.save_config`). Když ho mezitím uložil někdo jiný,
`merge_items` přenese moje změny na aktuální stav po položkách a polích: cizí změny jiných polí
a cizí nové položky přežijí, kolize stejného pole se vrátí k rozhodnutí. Položky se nemažou
(odkazují na ně testy) – místo smazání se vyřazují (`active=False`, u zařízení stav „vyřazeno“).
"""

from __future__ import annotations

import dataclasses
import secrets
from typing import Any

ID_PREFIX = {"equipment": "eq", "projects": "pr", "test_states": "st", "purposes": "pu", "people": "os",
             "downtime_kinds": "dk"}


def new_item_id(list_name: str) -> str:
    """Nové id položky seznamu, např. `eq_3f9a1c2b` (náhodné – dva klienti nevytvoří stejné)."""
    return f"{ID_PREFIX[list_name]}_{secrets.token_hex(4)}"


def _fields(item: Any) -> list[str]:
    """Editovatelná pole položky (vše kromě id)."""
    return [f.name for f in dataclasses.fields(item) if f.name != "id"]


def item_changes(old: Any, new: Any) -> dict[str, Any]:
    """Pole položky, která se v `new` liší od `old`."""
    return {name: getattr(new, name) for name in _fields(new) if getattr(new, name) != getattr(old, name)}


def merge_items(current: list[Any], loaded: list[Any], mine: list[Any]) -> tuple[list[Any], list[tuple[str, str]]]:
    """Přenese moje změny seznamu (`mine` oproti `loaded`) na aktuální stav `current`.

    Vrací `(sloučený seznam, kolize)`; kolize = (id položky, pole), které jsem změnil já
    a mezitím jinak i někdo jiný – sloučený seznam v nich má moji hodnotu.
    Pořadí: když jsem seznam přeřadil, platí moje pořadí (cizí nové položky na konec),
    jinak pořadí z `current` a moje nové položky na konec.
    """
    loaded_by = {i.id: i for i in loaded}
    result = {i.id: i for i in current}
    collisions = []
    for item in mine:
        old = loaded_by.get(item.id)
        if old is None:
            result[item.id] = item  # moje nová položka
            continue
        if not (changes := item_changes(old, item)):
            continue
        base = result.get(item.id, old)  # chybí-li v aktuálním (ruční zásah do souboru), vrátit ji
        collisions += [(item.id, name) for name, value in changes.items()
                       if getattr(base, name) != getattr(old, name) and getattr(base, name) != value]
        result[item.id] = dataclasses.replace(base, **changes)

    my_order = [i.id for i in mine if i.id in loaded_by]
    if my_order != [i.id for i in loaded]:
        order = [i.id for i in mine] + [i.id for i in current if i.id not in {m.id for m in mine}]
    else:
        order = [i.id for i in current] + [i.id for i in mine if i.id not in loaded_by]
    order += [i for i in result if i not in order]
    return [result[i] for i in order], collisions


def take_theirs(merged: list[Any], current: list[Any], collisions: list[tuple[str, str]]) -> list[Any]:
    """Ve sloučeném seznamu vrátí kolizní pole na hodnoty z `current` („převzít jejich“)."""
    current_by = {i.id: i for i in current}
    fix: dict[str, dict[str, Any]] = {}
    for item_id, name in collisions:
        fix.setdefault(item_id, {})[name] = getattr(current_by[item_id], name)
    return [dataclasses.replace(i, **fix[i.id]) if i.id in fix else i for i in merged]
