"""Doménové datové třídy – jediná definice schématu JSON souborů.

Pole se přidávají/mění přímo tady; převod z/do JSON zajišťuje `serialization.py`
podle typových anotací. Nové pole by mělo mít výchozí hodnotu, aby šly načíst starší soubory.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from lab_scheduler.serialization import ModelError


class EquipmentStatus(StrEnum):
    """Provozní stav zařízení."""

    ACTIVE = "active"
    MAINTENANCE = "maintenance"
    BROKEN = "broken"
    RETIRED = "retired"  # vyřazené – skryté z Ganttu, nemaže se kvůli odkazům z rezervací


class ReservationStatus(StrEnum):
    """Stav testu / rezervace."""

    TENTATIVE = "tentative"
    PLANNED = "planned"
    RUNNING = "running"
    PAUSED = "paused"
    DONE = "done"
    CANCELLED = "cancelled"  # místo fyzického smazání souboru


@dataclass
class Equipment:
    """Zkušební zařízení; `capacity` = počet slotů, které lze souběžně obsadit."""

    id: str
    name: str
    category: str = ""
    capacity: int = 1
    status: EquipmentStatus = EquipmentStatus.ACTIVE

    def __post_init__(self) -> None:
        """Kontrola invariantů zařízení."""
        if not self.id:
            raise ModelError("id nesmí být prázdné")
        if self.capacity < 1:
            raise ModelError(f"capacity musí být ≥ 1, je {self.capacity}")


@dataclass
class EquipmentConfig:
    """Obsah `config/equipment.json`: seznam zařízení s verzí pro optimistické zamykání."""

    version: int = 0
    items: list[Equipment] = field(default_factory=list)


@dataclass
class Comment:
    """Komentář k testu."""

    author: str
    time: datetime
    text: str


@dataclass
class Reservation:
    """Rezervace zařízení pro jeden test (1 rezervace = 1 JSON soubor).

    `start_date` i `end_date` jsou včetně – test 14.–22. obsazuje i 22. den.
    """

    id: str
    equipment_id: str
    title: str
    start_date: date
    end_date: date
    version: int = 0
    slots_used: int = 1
    status: ReservationStatus = ReservationStatus.PLANNED
    phase: str = ""
    data_folder: str = ""
    owner: str = ""
    updated_at: datetime | None = None
    updated_by: str = ""
    comments: list[Comment] = field(default_factory=list)

    def __post_init__(self) -> None:
        """Kontrola invariantů rezervace."""
        if not self.id:
            raise ModelError("id nesmí být prázdné")
        if self.end_date < self.start_date:
            raise ModelError(f"end_date {self.end_date} je před start_date {self.start_date}")
        if self.slots_used < 1:
            raise ModelError(f"slots_used musí být ≥ 1, je {self.slots_used}")


@dataclass
class AuditEntry:
    """Jeden řádek audit logu.

    `changes` mapuje název pole na dvojici `[stará, nová]` hodnota (už ve tvaru pro JSON).
    """

    time: datetime
    user: str
    pc: str
    action: str
    target_id: str
    changes: dict[str, Any] = field(default_factory=dict)


def new_reservation_id() -> str:
    """Vygeneruje nové unikátní id rezervace (zároveň základ názvu souboru)."""
    return f"res_{uuid.uuid4().hex[:12]}"


def now_local() -> datetime:
    """Aktuální lokální čas s offsetem, zaokrouhlený na sekundy (pro `updated_at`, komentáře, audit)."""
    return datetime.now().astimezone().replace(microsecond=0)
