"""Údaje o rezervaci dohledané z dat (test, projekt, účel, osoby) – podklad pro blok v Ganttu i kartu."""

from __future__ import annotations

from dataclasses import dataclass, field

from lab_scheduler.models import (
    RESERVATION_FIELD_LABELS,
    RESERVATION_RECOMMENDED,
    TEST_FIELD_LABELS,
    TEST_RECOMMENDED,
    Project,
    Reservation,
    ReservationStatus,
    Test,
    TestState,
    missing_fields,
)
from lab_scheduler.storage import Snapshot

# U hotových a zrušených rezervací už chybějící údaje nikoho nezajímají
_NO_BADGE = {ReservationStatus.DONE, ReservationStatus.CANCELLED}
UNKNOWN_TEST = "(neznámý test)"


@dataclass
class BlockInfo:
    """Vše, co blok a karta potřebují vědět o jedné rezervaci."""

    res: Reservation
    test: Test | None  # None = rezervace odkazuje na neexistující test („sirotek“)
    equipment_name: str
    project: Project | None
    state: TestState | None
    purpose: str  # název účelu (prázdný, když účel chybí v konfiguraci)
    people: dict[str, str] = field(default_factory=dict)  # Person.id → jméno

    @property
    def title(self) -> str:
        """Název testu, ke kterému rezervace patří."""
        return self.test.title if self.test else UNKNOWN_TEST

    @property
    def label(self) -> str:
        """Text bloku: emoji stavu provozu, název testu a účel."""
        icon = f"{self.state.icon} " if self.state and self.state.icon else ""
        return f"{icon}{self.title}" + (f" · {self.purpose}" if self.purpose else "")

    @property
    def missing(self) -> list[str]:
        """Popisky chybějících doporučených polí testu i této rezervace (odznak „!“ na všech blocích testu)."""
        if self.res.status in _NO_BADGE:
            return []
        test_missing = missing_fields(self.test, TEST_RECOMMENDED) if self.test else []
        return [TEST_FIELD_LABELS[f] for f in test_missing] + [
            RESERVATION_FIELD_LABELS[f] for f in missing_fields(self.res, RESERVATION_RECOMMENDED)
        ]

    def person(self, person_id: str) -> str:
        """Jméno osoby podle id (neznámé id se ukáže tak, jak je uložené)."""
        return self.people.get(person_id, person_id)


def build_info(res: Reservation, snapshot: Snapshot, equipment_name: str) -> BlockInfo:
    """Sestaví `BlockInfo` pro rezervaci z načtených dat."""
    test = snapshot.tests.get(res.test_id)
    return BlockInfo(
        res=res,
        test=test,
        equipment_name=equipment_name,
        project=next((p for p in snapshot.projects.items if test and p.id == test.project_id), None),
        state=next((s for s in snapshot.test_states.items if s.id == res.state_id), None),
        purpose=next((p.name for p in snapshot.purposes.items if p.id == res.purpose_id), ""),
        people={p.id: p.name for p in snapshot.people.items},
    )
