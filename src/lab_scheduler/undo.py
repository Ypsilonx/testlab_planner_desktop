"""Zpět / Znovu (Ctrl+Z / Ctrl+Y) pro vlastní úpravy v této relaci – logika bez Qt.

Položka historie (`UndoEntry`) = jedna akce uživatele (přetažení bloku, uložení dialogu) a skládá se
ze změn jednotlivých záznamů (`RecordChange`) – jen změněná pole s hodnotou před a po.
Vrácení nepřepisuje celý záznam: zapíše jen tato pole na aktuální stav z disku, takže cizí změny
jiných polí přežijí. Pokud mezitím někdo změnil i stejné pole, `foreign_fields` ho nahlásí
a GUI se zeptá. Založení rezervace se vrací zrušením (stav „Zrušeno“), záznamy se nemažou.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from typing import Any

from lab_scheduler.models import ReservationStatus


@dataclass(frozen=True)
class RecordChange:
    """Změna jednoho záznamu: hodnoty změněných polí před a po."""

    kind: str  # "test" / "reservation"
    record_id: str
    before: dict[str, Any]
    after: dict[str, Any]


def created(res: Any) -> RecordChange:
    """Změna „rezervace založena“ – vrácení ji zruší, opakování obnoví původní stav životního cyklu."""
    return RecordChange("reservation", res.id, {"status": ReservationStatus.CANCELLED}, {"status": res.status})


def edited(kind: str, loaded: Any, mine: dict[str, Any]) -> RecordChange:
    """Změna existujícího záznamu: `loaded` = stav před úpravou, `mine` = moje nové hodnoty polí."""
    return RecordChange(kind, loaded.id, {name: getattr(loaded, name) for name in mine}, dict(mine))


@dataclass(frozen=True)
class Step:
    """Jeden zápis při vrácení / opakování: na disku čekám `expect`, zapíšu `target`."""

    kind: str
    record_id: str
    expect: dict[str, Any]
    target: dict[str, Any]

    def foreign_fields(self, current: Any) -> list[str]:
        """Pole, která mezitím změnil někdo jiný (není tam ani moje hodnota, ani cílová)."""
        return [
            name for name, value in self.expect.items()
            if getattr(current, name) != value and getattr(current, name) != self.target[name]
        ]

    def changes(self, current: Any) -> dict[str, Any]:
        """Pole, která je potřeba na aktuálním stavu `current` opravdu zapsat (prázdné = už je hotovo)."""
        return {name: value for name, value in self.target.items() if getattr(current, name) != value}

    def apply(self, current: Any) -> Any:
        """Aktuální stav s cílovými hodnotami (nese verzi `current`, jde rovnou uložit)."""
        return dataclasses.replace(current, **self.target)


@dataclass(frozen=True)
class UndoEntry:
    """Jedna akce uživatele v historii."""

    label: str  # popis pro nabídku a stavový řádek, např. „přesun: Test X“
    changes: tuple[RecordChange, ...]

    def undo_steps(self) -> list[Step]:
        """Zápisy pro vrácení (v opačném pořadí, než akce proběhla)."""
        return [Step(c.kind, c.record_id, c.after, c.before) for c in reversed(self.changes)]

    def redo_steps(self) -> list[Step]:
        """Zápisy pro opakování."""
        return [Step(c.kind, c.record_id, c.before, c.after) for c in self.changes]


class UndoStack:
    """Historie vrácení a opakování; nová akce smaže možnost opakování."""

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._undo: list[UndoEntry] = []
        self._redo: list[UndoEntry] = []

    def push(self, entry: UndoEntry) -> None:
        """Nová akce uživatele (nejstarší položky nad limit se zahodí)."""
        if not entry.changes:
            return
        self._undo.append(entry)
        del self._undo[:-self._limit]
        self._redo.clear()

    def next_undo(self) -> UndoEntry | None:
        """Co by vrátilo Ctrl+Z (bez odebrání)."""
        return self._undo[-1] if self._undo else None

    def next_redo(self) -> UndoEntry | None:
        """Co by zopakovalo Ctrl+Y (bez odebrání)."""
        return self._redo[-1] if self._redo else None

    def undone(self) -> None:
        """Vrácení nejnovější akce proběhlo – přesunout ji k opakování."""
        self._redo.append(self._undo.pop())

    def redone(self) -> None:
        """Opakování proběhlo – akce je zase k vrácení."""
        self._undo.append(self._redo.pop())

    def drop_undo(self) -> None:
        """Akci už nejde vrátit (záznam zmizel) – zahodit ji, ať neblokuje starší."""
        self._undo.pop()

    def drop_redo(self) -> None:
        """Akci už nejde zopakovat – zahodit ji."""
        self._redo.pop()
