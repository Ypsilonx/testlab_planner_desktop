"""Údaje o rezervaci dohledané z dat (test, projekt, účel, osoby, ostatní rezervace testu).

Podklad pro blok v Ganttu i kartu. `InfoIndex` se sestaví jednou za načtení dat, aby se
pro každý blok nemusely znovu procházet všechny seznamy.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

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
from lab_scheduler.i18n import _
from lab_scheduler.storage import Snapshot

# U hotových a zrušených rezervací už chybějící údaje nikoho nezajímají
_NO_BADGE = {ReservationStatus.DONE, ReservationStatus.CANCELLED}
UNKNOWN_TEST = _("(neznámý test)")


class InfoIndex:
    """Vyhledávací tabulky nad jedním `Snapshot` (id → objekt / název, rezervace podle testu)."""

    def __init__(self, snapshot: Snapshot) -> None:
        self.tests = snapshot.tests
        self.projects = {p.id: p for p in snapshot.projects.items}
        self.states = {s.id: s for s in snapshot.test_states.items}
        self.purposes = {p.id: p.name for p in snapshot.purposes.items}
        self.people = {p.id: p.name for p in snapshot.people.items}
        self.equipment = {e.id: e.name for e in snapshot.equipment.items}
        by_test: dict[str, list[Reservation]] = defaultdict(list)
        for res in snapshot.reservations.values():
            by_test[res.test_id].append(res)
        for group in by_test.values():
            group.sort(key=lambda r: (r.start_date, r.end_date))
        self.by_test = dict(by_test)

    def info(self, res: Reservation) -> BlockInfo:
        """Sestaví `BlockInfo` pro rezervaci."""
        return BlockInfo(res, self.tests.get(res.test_id), self)

    def person(self, person_id: str) -> str:
        """Jméno osoby podle id (neznámé id se ukáže tak, jak je uložené)."""
        return self.people.get(person_id, person_id)


@dataclass
class BlockInfo:
    """Vše, co blok a karta potřebují vědět o jedné rezervaci."""

    res: Reservation
    test: Test | None  # None = rezervace odkazuje na neexistující test („sirotek“)
    index: InfoIndex

    @property
    def title(self) -> str:
        """Název testu, ke kterému rezervace patří."""
        return self.test.title if self.test else UNKNOWN_TEST

    @property
    def project(self) -> Project | None:
        """Projekt testu (určuje barvu bloku); sirotek je bez projektu → šedý."""
        return self.index.projects.get(self.test.project_id) if self.test else None

    @property
    def state(self) -> TestState | None:
        """Stav provozu této rezervace."""
        return self.index.states.get(self.res.state_id)

    @property
    def purpose(self) -> str:
        """Název účelu (prázdný, když účel v konfiguraci chybí)."""
        return self.index.purposes.get(self.res.purpose_id, "")

    @property
    def equipment_name(self) -> str:
        """Název zařízení rezervace."""
        return self.index.equipment.get(self.res.equipment_id, self.res.equipment_id)

    @property
    def label(self) -> str:
        """Text bloku: emoji stavu provozu, název testu a účel."""
        state = self.state
        icon = f"{state.icon} " if state and state.icon else ""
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

    @property
    def siblings(self) -> list[Reservation]:
        """Všechny aktivní rezervace téhož testu včetně této, seřazené podle termínu."""
        return self.index.by_test.get(self.res.test_id, [self.res])

    def person(self, person_id: str) -> str:
        """Jméno osoby podle id."""
        return self.index.person(person_id)
