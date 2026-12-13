"""Konfigurační seznamy v UI: popis sloupců pro editor a ukládání se sloučením souběžné změny.

`ConfigSaver` používá dialog Nastavení i rychlá změna stavu zařízení z levého sloupce Ganttu.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QWidget

from lab_scheduler.config_edit import merge_items, take_theirs
from lab_scheduler.i18n import _, pgettext
from lab_scheduler.ui import data_service as ds
from lab_scheduler.ui.save_errors import ask_overwrite, ask_retry, failure_text


@dataclass(frozen=True)
class Column:
    """Sloupec editoru: pole položky, popisek a druh editoru."""

    field: str
    label: str
    kind: str = "text"  # text / int / bool / color / equipment_status


@dataclass(frozen=True)
class ListSpec:
    """Jeden konfigurační seznam (záložka dialogu Nastavení)."""

    name: str  # klíč pro `Storage.load_config` / `Snapshot`
    title: str
    columns: tuple[Column, ...]
    retire_hint: str  # jak se položka „maže“ (vyřazuje)


LISTS = (
    ListSpec("equipment", pgettext("množné", "Zařízení"), (
        Column("name", _("Název")), Column("category", _("Kategorie")),
        Column("capacity", _("Sloty"), "int"), Column("status", _("Stav"), "equipment_status"),
        Column("hourly", _("Po hodinách"), "bool"),
    ), _("Zařízení se nemaže – nastavte stav „Vyřazeno“ (zmizí z plánu, staré rezervace zůstanou).")),
    ListSpec("projects", _("Projekty"), (
        Column("name", _("Název")), Column("color", _("Barva"), "color"), Column("active", _("Aktivní"), "bool"),
    ), _("Projekt se nemaže – zrušte „Aktivní“ (nenabízí se pro nové testy, staré ho dál ukazují).")),
    ListSpec("test_states", _("Stavy provozu"), (
        Column("icon", _("Ikona (emoji)")), Column("name", _("Název")), Column("active", _("Aktivní"), "bool"),
    ), _("Stav se nemaže – zrušte „Aktivní“.")),
    ListSpec("purposes", _("Účely"), (
        Column("name", _("Název")), Column("active", _("Aktivní"), "bool"),
    ), _("Účel se nemaže – zrušte „Aktivní“. První aktivní účel je výchozí pro nový test.")),
    ListSpec("people", _("Osoby"), (
        Column("name", _("Jméno")), Column("active", _("Aktivní"), "bool"),
    ), _("Osoba se nemaže – zrušte „Aktivní“.")),
    ListSpec("downtime_kinds", _("Druhy nedostupnosti"), (
        Column("name", _("Název")), Column("color", _("Barva"), "color"), Column("active", _("Aktivní"), "bool"),
    ), _("Druh se nemaže – zrušte „Aktivní“ (nenabízí se pro nové nedostupnosti, staré ho dál ukazují).")),
)
# nastavení laboratoře: vlastní záložka (`ui/lab_settings.py`), ukládá se ale stejně jako seznamy
LAB_SPEC = ListSpec("lab", _("Laboratoř"), (Column("country", _("Země")), Column("subdivision", _("Spolková země"))), "")
SPECS = {spec.name: spec for spec in (*LISTS, LAB_SPEC)}


def field_label(list_name: str, field: str) -> str:
    """Popisek pole položky seznamu (pro hlášky o kolizi)."""
    return next((c.label for c in SPECS[list_name].columns if c.field == field), field)


@dataclass
class _Op:
    """Rozběhnuté uložení seznamu."""

    name: str
    loaded: Any  # konfigurace (s verzí), ze které změny vychází
    mine: list[Any]
    done: Callable[[bool, Any], None]  # (uloženo?, uložená konfigurace)


class ConfigSaver(QObject):
    """Uloží seznam; při souběžné změně sloučí po položkách a o kolizi stejného pole se zeptá."""

    def __init__(self, data: ds.DataService, parent: QWidget) -> None:
        super().__init__(parent)
        self._data = data
        self._parent = parent
        self._ops: dict[str, _Op] = {}
        data.saved.connect(self._on_saved)
        data.save_failed.connect(self._on_failed)

    def save(self, name: str, loaded: Any, mine: list[Any], done: Callable[[bool, Any], None]) -> None:
        """Uloží `mine` jako novou podobu seznamu `name` načteného ve verzi `loaded.version`."""
        request_id = self._data.save_config(name, dataclasses.replace(loaded, items=mine))
        self._ops[request_id] = _Op(name, loaded, mine, done)

    def busy(self) -> bool:
        """Probíhá nějaké ukládání?"""
        return bool(self._ops)

    def _on_saved(self, request_id: str, obj: object) -> None:
        """Seznam uložen."""
        if (op := self._ops.pop(request_id, None)) is not None:
            op.done(True, obj)

    def _on_failed(self, request_id: str, kind: str, message: str, current: Any) -> None:
        """Konflikt → sloučit (kolize se zeptá), zámek / výpadek → nabídnout opakování."""
        if (op := self._ops.pop(request_id, None)) is None:
            return
        what = _("Seznam „{name}“").format(name=SPECS[op.name].title)
        if kind == ds.CONFLICT:
            merged, collisions = merge_items(current.items, op.loaded.items, op.mine)
            if collisions:
                names = {i.id: getattr(i, "name", i.id) for i in merged}
                lines = "\n".join(f"• {names[i]}: {field_label(op.name, f)}" for i, f in collisions)
                if not ask_overwrite(self._parent, _("Seznam mezitím změnil někdo jiný"), _(
                        "{what}\n\nStejná pole mezitím změnil někdo jiný:\n{list}\n\n"
                        "Přepsat vaší změnou, nebo ponechat jeho verzi?").format(what=what, list=lines)):
                    merged = take_theirs(merged, current.items, collisions)
            self.save(op.name, current, merged, op.done)
        elif ask_retry(self._parent, _("Neuloženo"), failure_text(kind, message, what)):
            self.save(op.name, op.loaded, op.mine, op.done)
        else:
            op.done(False, None)
