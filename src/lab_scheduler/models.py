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

from lab_scheduler.i18n import _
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
    hourly: bool = False  # „Plánovat po hodinách“ – zařízení má v pohledu Den rozvrh po čtvrthodinách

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
    icon: str = ""  # emoji zobrazené před názvem testu v Ganttu
    active: bool = True  # neaktivní se nenabízí, staré záznamy ho dál ukazují


@dataclass
class TestStateConfig:
    """Obsah `config/test_states.json`."""

    __test__ = False

    version: int = 0
    items: list[TestState] = field(default_factory=list)


# Výchozí stavy provozu, dokud admin neuloží vlastní seznam
DEFAULT_TEST_STATES = [
    TestState("st_priprava", _("Příprava"), "🔧"),
    TestState("st_mereni", _("Měření"), "📈"),
    TestState("st_vzorky", _("Čeká na vzorky"), "📦"),
    TestState("st_klima", _("Čeká na klimu"), "❄️"),
    TestState("st_porucha", _("Porucha"), "⚠️"),
    TestState("st_zastaveno", _("Zastaveno"), "⛔"),
    TestState("st_vyhodnoceni", _("Vyhodnocení"), "📊"),
]


@dataclass
class Purpose:
    """Účel rezervace v rámci testu (Hlavní test, Měření před, Klima …) – konfigurovatelný seznam."""

    id: str
    name: str
    active: bool = True  # neaktivní se nenabízí, staré záznamy ho dál ukazují


@dataclass
class PurposeConfig:
    """Obsah `config/purposes.json`."""

    version: int = 0
    items: list[Purpose] = field(default_factory=list)


# Výchozí účely, dokud admin neuloží vlastní seznam
DEFAULT_PURPOSES = [
    Purpose("pu_hlavni", _("Hlavní test")),
    Purpose("pu_pred", _("Měření před")),
    Purpose("pu_behem", _("Měření během")),
    Purpose("pu_po", _("Měření po")),
    Purpose("pu_klima", _("Klima")),
    Purpose("pu_kond", _("Kondicionování")),
    Purpose("pu_vizual", _("Vizuální kontrola")),
]


@dataclass
class Person:
    """Osoba (žadatel, zpracovatel, odpovědná osoba rezervace); v záznamech se ukládá `id`."""

    id: str
    name: str
    active: bool = True  # neaktivní se nenabízí, staré záznamy ho dál ukazují


@dataclass
class PeopleConfig:
    """Obsah `config/people.json`."""

    version: int = 0
    items: list[Person] = field(default_factory=list)


@dataclass
class Comment:
    """Komentář k testu."""

    author: str
    time: datetime
    text: str


@dataclass
class Test:
    """Test (zkouška) se společnými údaji; jeho rezervace zařízení jsou samostatné soubory s `test_id`."""

    __test__ = False  # pytest: není to testovací třída

    id: str
    title: str
    version: int = 0
    project_id: str = ""
    requester: str = ""  # žadatel testu (Person.id)
    processor: str = ""  # zpracovatel testu (Person.id)
    order_number: str = ""
    samples: str = ""
    procedure: str = ""  # norma / zkušební postup
    data_folder: str = ""
    note: str = ""
    owner: str = ""  # kdo test založil
    updated_at: datetime | None = None
    updated_by: str = ""
    comments: list[Comment] = field(default_factory=list)

    def __post_init__(self) -> None:
        """Kontrola invariantů testu."""
        if not self.id:
            raise ModelError("id nesmí být prázdné")


MINUTES_PER_DAY = 24 * 60


@dataclass(frozen=True)
class TimeRange:
    """Časový úsek v rámci jednoho dne v minutách od půlnoci; `end` je bez (1440 = do půlnoci).

    Minuty místo `datetime.time`, protože konec dne 24:00 typ `time` neumí vyjádřit.
    """

    start: int
    end: int

    def __post_init__(self) -> None:
        """Kontrola invariantů úseku (0 ≤ začátek < konec ≤ 24:00)."""
        if not 0 <= self.start < self.end <= MINUTES_PER_DAY:
            raise ModelError(f"neplatný časový úsek {self.start}–{self.end} min")

    @property
    def minutes(self) -> int:
        """Délka úseku v minutách."""
        return self.end - self.start


@dataclass
class Reservation:
    """Rezervace jednoho zařízení pro test (1 rezervace = 1 JSON soubor, 1 blok v Ganttu).

    `start_date` i `end_date` jsou včetně – rezervace 14.–22. obsazuje i 22. den.
    `day_times` = přidělený čas v jednotlivých dnech (pohled Den u hodinových zařízení);
    den bez záznamu je nerozvržený. Dny mimo rozsah rezervace se zahodí už při vytvoření
    (posun termínu tak sám ořízne rozvrh – přetažení, dialog, sloučení i Zpět).
    """

    id: str
    test_id: str
    equipment_id: str
    start_date: date
    end_date: date
    version: int = 0
    purpose_id: str = ""
    slots_used: int = 1
    status: ReservationStatus = ReservationStatus.PLANNED
    state_id: str = ""  # aktuální stav provozu (TestState.id), prázdné = bez stavu
    responsible: str = ""  # odpovědná osoba této rezervace (Person.id)
    note: str = ""
    day_times: dict[date, TimeRange] = field(default_factory=dict)
    owner: str = ""
    updated_at: datetime | None = None
    updated_by: str = ""

    def __post_init__(self) -> None:
        """Kontrola invariantů rezervace; `day_times` ořízne na dny rezervace a seřadí."""
        if not self.id:
            raise ModelError("id nesmí být prázdné")
        if not self.test_id:
            raise ModelError("test_id nesmí být prázdné")  # každá rezervace patří k testu (sirotek = neznámé id)
        if self.end_date < self.start_date:
            raise ModelError(f"end_date {self.end_date} je před start_date {self.start_date}")
        if self.slots_used < 1:
            raise ModelError(f"slots_used musí být ≥ 1, je {self.slots_used}")
        # nový dict – `dataclasses.replace` předává původní objekt, ten se nesmí změnit
        self.day_times = {
            day: span for day, span in sorted(self.day_times.items()) if self.start_date <= day <= self.end_date
        }


@dataclass
class DowntimeKind:
    """Druh nedostupnosti zařízení (Dovolená, Kalibrace, Servis …) – konfigurovatelný seznam s barvou."""

    id: str
    name: str
    color: str = "#64748b"  # podbarvení dnů a pruh v Ganttu (#rrggbb)
    active: bool = True  # neaktivní se nenabízí, staré záznamy ho dál ukazují


@dataclass
class DowntimeKindConfig:
    """Obsah `config/downtime_kinds.json`."""

    version: int = 0
    items: list[DowntimeKind] = field(default_factory=list)


@dataclass
class LabSettings:
    """Nastavení laboratoře (jedna položka): země pro svátky a pracovní dny, u DE i spolková země."""

    id: str = "lab"
    country: str = "CZ"  # "" = bez svátků
    subdivision: str = ""


@dataclass
class LabConfig:
    """Obsah `config/lab.json` – seznam s jedinou položkou, aby fungovaly verze a slučování jako u ostatních."""

    version: int = 0
    items: list[LabSettings] = field(default_factory=list)

    @property
    def settings(self) -> LabSettings:
        """Jediná položka (chybí-li, výchozí ČR)."""
        return self.items[0] if self.items else LabSettings()


# Výchozí druhy nedostupnosti, dokud admin neuloží vlastní seznam
DEFAULT_DOWNTIME_KINDS = [
    DowntimeKind("dk_dovolena", _("Dovolená"), "#0ea5e9"),
    DowntimeKind("dk_kalibrace", _("Kalibrace"), "#a855f7"),
    DowntimeKind("dk_servis", _("Servis"), "#f59e0b"),
]


@dataclass
class Downtime:
    """Nedostupnost jednoho nebo více zařízení v intervalu (1 záznam = 1 JSON soubor).

    `end_date` je včetně. Smazání z UI nastaví `cancelled` (soubor zůstane kvůli auditu, později se archivuje).
    """

    id: str
    equipment_ids: list[str]
    start_date: date
    end_date: date
    kind_id: str = ""
    note: str = ""
    cancelled: bool = False
    version: int = 0
    owner: str = ""
    updated_at: datetime | None = None
    updated_by: str = ""

    def __post_init__(self) -> None:
        """Kontrola invariantů nedostupnosti."""
        if not self.id:
            raise ModelError("id nesmí být prázdné")
        if self.end_date < self.start_date:
            raise ModelError(f"end_date {self.end_date} je před start_date {self.start_date}")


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


# Pravidla vyplnění polí – kontroluje je dialog (hranice systému), ne načítání ze souboru.
# Pořadí určuje i pořadí v dialogu a popup kartě.
TEST_FIELD_LABELS = {
    "title": _("Název"),
    "project_id": _("Projekt"),
    "requester": _("Žadatel"),
    "processor": _("Zpracovatel"),
    "order_number": _("Číslo zakázky"),
    "samples": _("Vzorky"),
    "procedure": _("Norma / postup"),
    "data_folder": _("Složka s daty"),
    "note": _("Poznámka"),
}
RESERVATION_FIELD_LABELS = {
    "equipment_id": _("Zařízení"),
    "purpose_id": _("Účel"),
    "start_date": _("Od"),
    "end_date": _("Do"),
    "slots_used": _("Sloty"),
    "status": _("Stav"),
    "state_id": _("Stav provozu"),
    "responsible": _("Odpovědná osoba"),
    "note": _("Poznámka"),
    "day_times": _("Čas v rozvrhu dne"),
}
RESERVATION_STATUS_LABELS = {
    ReservationStatus.TENTATIVE: _("Předběžně"),
    ReservationStatus.PLANNED: _("Naplánováno"),
    ReservationStatus.RUNNING: _("Běží"),
    ReservationStatus.PAUSED: _("Pozastaveno"),
    ReservationStatus.DONE: _("Hotovo"),
    ReservationStatus.CANCELLED: _("Zrušeno"),
}
TEST_REQUIRED = ("title", "project_id")
TEST_RECOMMENDED = ("requester", "processor", "order_number", "samples", "procedure", "data_folder")
RESERVATION_REQUIRED = ("equipment_id", "purpose_id", "start_date", "end_date", "slots_used", "status")
RESERVATION_RECOMMENDED = ("responsible",)


def missing_fields(record: Any, fields: tuple[str, ...]) -> list[str]:
    """Vrátí názvy polí z `fields`, která jsou v záznamu (test / rezervace) prázdná."""
    return [name for name in fields if getattr(record, name) in ("", None)]


def new_test_id() -> str:
    """Vygeneruje nové unikátní id testu (zároveň základ názvu souboru)."""
    return f"test_{uuid.uuid4().hex[:12]}"


def new_reservation_id() -> str:
    """Vygeneruje nové unikátní id rezervace (zároveň základ názvu souboru)."""
    return f"res_{uuid.uuid4().hex[:12]}"


def new_downtime_id() -> str:
    """Vygeneruje nové unikátní id nedostupnosti (zároveň základ názvu souboru)."""
    return f"dt_{uuid.uuid4().hex[:12]}"


def now_local() -> datetime:
    """Aktuální lokální čas s offsetem, zaokrouhlený na sekundy (pro `updated_at`, komentáře, audit)."""
    return datetime.now().astimezone().replace(microsecond=0)
