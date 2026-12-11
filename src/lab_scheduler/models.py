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
class Project:
    """Projekt; `color` je výplň bloků jeho testů v Ganttu (#rrggbb)."""

    id: str
    name: str
    color: str = "#5b8fd1"
    active: bool = True  # neaktivní se nenabízí pro nové testy, staré testy ho dál ukazují


@dataclass
class ProjectConfig:
    """Obsah `config/projects.json`."""

    version: int = 0
    items: list[Project] = field(default_factory=list)


@dataclass
class TestState:
    """Aktuální stav provozu testu (Měření, Porucha, Čeká na klimu …) – konfigurovatelný seznam."""

    __test__ = False  # pytest: není to testovací třída, i když začíná na „Test“

    id: str
    name: str
    color: str = "#888888"


@dataclass
class TestStateConfig:
    """Obsah `config/test_states.json`."""

    __test__ = False

    version: int = 0
    items: list[TestState] = field(default_factory=list)


# Výchozí stavy provozu, dokud admin neuloží vlastní seznam
DEFAULT_TEST_STATES = [
    TestState("st_priprava", "Příprava", "#8b5cf6"),
    TestState("st_mereni", "Měření", "#16a34a"),
    TestState("st_vzorky", "Čeká na vzorky", "#0ea5e9"),
    TestState("st_klima", "Čeká na klimu", "#06b6d4"),
    TestState("st_porucha", "Porucha", "#dc2626"),
    TestState("st_zastaveno", "Zastaveno", "#f59e0b"),
    TestState("st_vyhodnoceni", "Vyhodnocení", "#64748b"),
]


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
    project_id: str = ""
    slots_used: int = 1
    status: ReservationStatus = ReservationStatus.PLANNED
    state_id: str = ""  # aktuální stav provozu (TestState.id), prázdné = bez stavu
    responsible: str = ""  # odpovědná osoba (owner = kdo test založil)
    data_folder: str = ""
    order_number: str = ""
    samples: str = ""
    procedure: str = ""  # norma / zkušební postup
    note: str = ""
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


# Pravidla vyplnění polí testu – kontroluje je dialog (hranice systému), ne načítání ze souboru.
# Pořadí určuje i pořadí v dialogu a popup kartě.
FIELD_LABELS = {
    "title": "Název",
    "project_id": "Projekt",
    "equipment_id": "Zařízení",
    "start_date": "Od",
    "end_date": "Do",
    "slots_used": "Sloty",
    "status": "Stav",
    "state_id": "Stav provozu",
    "responsible": "Odpovědná osoba",
    "data_folder": "Složka s daty",
    "order_number": "Číslo zakázky",
    "samples": "Vzorky",
    "procedure": "Norma / postup",
    "note": "Poznámka",
}
REQUIRED_FIELDS = ("title", "project_id", "equipment_id", "start_date", "end_date", "slots_used", "status")
RECOMMENDED_FIELDS = ("responsible", "data_folder", "order_number", "samples", "procedure")


def missing_fields(res: Reservation, fields: tuple[str, ...]) -> list[str]:
    """Vrátí názvy polí z `fields`, která jsou v rezervaci prázdná."""
    return [name for name in fields if getattr(res, name) in ("", None)]


def new_reservation_id() -> str:
    """Vygeneruje nové unikátní id rezervace (zároveň základ názvu souboru)."""
    return f"res_{uuid.uuid4().hex[:12]}"


def now_local() -> datetime:
    """Aktuální lokální čas s offsetem, zaokrouhlený na sekundy (pro `updated_at`, komentáře, audit)."""
    return datetime.now().astimezone().replace(microsecond=0)
