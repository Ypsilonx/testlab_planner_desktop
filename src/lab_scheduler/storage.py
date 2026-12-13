"""Doménové operace nad sdílenou datovou složkou: testy, rezervace, konfigurační seznamy, archivace, audit.

Každý zápis běží pod krátkodobým zámkem daného souboru a porovnává verzi (optimistické
zamykání): klient ukládá změnu objektu, který načetl ve verzi N; pokud je na disku už jiná
verze, dostane `ConflictError` s aktuálním stavem místo tichého přepsání cizí změny.
"""

from __future__ import annotations

import dataclasses
import os
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from lab_scheduler.audit import AuditLog
from lab_scheduler.fsio import atomic_write_bytes, atomic_write_json, file_lock, read_json, retry_io, safe_tag
from lab_scheduler.models import (
    DEFAULT_DOWNTIME_KINDS,
    DEFAULT_PURPOSES,
    DEFAULT_TEST_STATES,
    AuditEntry,
    Downtime,
    DowntimeKindConfig,
    EquipmentConfig,
    LabConfig,
    LabSettings,
    PeopleConfig,
    ProjectConfig,
    PurposeConfig,
    Reservation,
    ReservationStatus,
    Test,
    TestStateConfig,
    now_local,
)
from lab_scheduler.serialization import ModelError, from_dict, to_dict

# Pole, která se mění při každém zápisu – do auditu nepatří
_BOOKKEEPING = {"version", "updated_at", "updated_by"}
_FINISHED = {ReservationStatus.DONE, ReservationStatus.CANCELLED}

# Konfigurační seznamy v `config/<název>.json`: (třída, výchozí položky, když soubor chybí)
CONFIGS: dict[str, tuple[type, list[Any]]] = {
    "equipment": (EquipmentConfig, []),
    "projects": (ProjectConfig, []),
    "test_states": (TestStateConfig, DEFAULT_TEST_STATES),
    "purposes": (PurposeConfig, DEFAULT_PURPOSES),
    "people": (PeopleConfig, []),
    "downtime_kinds": (DowntimeKindConfig, DEFAULT_DOWNTIME_KINDS),
    "lab": (LabConfig, [LabSettings()]),  # země laboratoře (svátky); výchozí ČR
}

# Záznamy „1 záznam = 1 soubor“: druh → (třída, podsložka, předpona souboru)
_RECORDS: dict[str, tuple[type, str, str]] = {
    "reservation": (Reservation, "reservations", "res_"),
    "test": (Test, "tests", "test_"),
    "downtime": (Downtime, "downtimes", "dt_"),
}


@dataclasses.dataclass
class Snapshot:
    """Kompletní stav dat pro zobrazení (posílá se z pracovního vlákna do GUI)."""

    equipment: EquipmentConfig
    projects: ProjectConfig
    test_states: TestStateConfig
    purposes: PurposeConfig
    people: PeopleConfig
    downtime_kinds: DowntimeKindConfig
    lab: LabConfig
    tests: dict[str, Test]
    reservations: dict[str, Reservation]
    downtimes: dict[str, Downtime]
    errors: list[str]


class StorageError(Exception):
    """Obecná chyba datové vrstvy."""


class NotFoundError(StorageError):
    """Záznam neexistuje (např. byl mezitím archivován)."""


class ConflictError(StorageError):
    """Záznam mezitím změnil jiný uživatel; `current` je aktuální stav na disku."""

    def __init__(self, current: Any) -> None:
        super().__init__(f"Záznam změnil {getattr(current, 'updated_by', '') or 'jiný uživatel'}")
        self.current = current


class Storage:
    """Přístup k datové složce `root` za klienta `user` na počítači `pc`."""

    def __init__(self, root: Path, user: str, pc: str) -> None:
        self.root = root
        self.user = user
        self.pc = pc
        self.owner = f"{user}@{pc}"
        self.tag = safe_tag(user, pc)
        self.config_dir = root / "config"
        self.reservations_dir = root / "reservations"
        self.tests_dir = root / "tests"
        self.downtimes_dir = root / "downtimes"
        self.archive_dir = root / "archive"
        self.audit = AuditLog(root / "audit_logs", user, pc)

    def ensure_layout(self) -> None:
        """Vytvoří chybějící podsložky datové struktury."""
        for directory in (self.config_dir, self.reservations_dir, self.tests_dir, self.downtimes_dir,
                          self.archive_dir, self.audit.directory):
            directory.mkdir(parents=True, exist_ok=True)

    # --- konfigurační seznamy (zařízení, projekty, stavy provozu) ----------

    def load_config(self, name: str) -> Any:
        """Načte seznam `name` (klíč `CONFIGS`); chybí-li soubor, vrátí výchozí obsah ve verzi 0."""
        cls, default_items = CONFIGS[name]
        path = self.config_dir / f"{name}.json"
        if not path.exists():
            return cls(version=0, items=[dataclasses.replace(i) for i in default_items])
        return from_dict(cls, read_json(path))

    def save_config(self, name: str, cfg: Any) -> Any:
        """Uloží seznam načtený ve verzi `cfg.version`; vyhodí `ConflictError` s aktuálním stavem."""
        with file_lock(self.config_dir / f"{name}.lock", self.owner):
            current = self.load_config(name)
            if current.version != cfg.version:
                raise ConflictError(current)
            changes = _diff_items(current.items, cfg.items)
            if not changes and current.version > 0:
                return current
            saved = dataclasses.replace(cfg, version=current.version + 1)
            atomic_write_json(self.config_dir / f"{name}.json", to_dict(saved), self.tag)
        self._log("update", f"config:{name}", changes)
        return saved

    def load_snapshot(self) -> Snapshot:
        """Načte vše, co potřebuje zobrazení: konfigurační seznamy, aktivní testy, rezervace a nedostupnosti."""
        tests, test_errors = self.load_all("test")
        reservations, res_errors = self.load_all("reservation")
        downtimes, dt_errors = self.load_all("downtime")
        return Snapshot(
            equipment=self.load_config("equipment"),
            projects=self.load_config("projects"),
            test_states=self.load_config("test_states"),
            purposes=self.load_config("purposes"),
            people=self.load_config("people"),
            downtime_kinds=self.load_config("downtime_kinds"),
            lab=self.load_config("lab"),
            tests=tests,
            reservations=reservations,
            downtimes=downtimes,
            errors=test_errors + res_errors + dt_errors,
        )

    # --- záznamy (testy, rezervace): 1 záznam = 1 soubor s verzí --------------

    def _dir(self, kind: str) -> Path:
        return self.root / _RECORDS[kind][1]

    def _path(self, kind: str, record_id: str) -> Path:
        return self._dir(kind) / f"{record_id}.json"

    def _lock(self, kind: str, record_id: str) -> Path:
        return self._dir(kind) / f"{record_id}.lock"

    def load(self, kind: str, record_id: str) -> Any:
        """Načte jeden záznam druhu `kind` ("test" / "reservation" / "downtime"); vyhodí `NotFoundError`."""
        try:
            return from_dict(_RECORDS[kind][0], read_json(self._path(kind, record_id)))
        except FileNotFoundError:
            raise NotFoundError(record_id) from None

    def load_all(self, kind: str) -> tuple[dict[str, Any], list[str]]:
        """Načte všechny aktivní záznamy druhu `kind`.

        Vrací `(záznamy podle id, chyby)`; poškozený soubor se přeskočí a nahlásí,
        nezablokuje načtení ostatních.
        """
        return _read_records(kind, self._dir(kind))

    def write_export(self, path: Path, payload: bytes) -> Path:
        """Zapíše soubor exportu (Excel, PDF) atomicky – cíl bývá sdílený disk; chybějící složky založí."""
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(path, payload, self.tag)
        return path

    def archived_years(self) -> list[int]:
        """Roky, pro které existuje složka `archive/<rok>/` (vzestupně)."""
        if not self.archive_dir.is_dir():
            return []
        return sorted(int(p.name) for p in self.archive_dir.iterdir() if p.is_dir() and p.name.isdigit())

    def load_archived(self, kind: str, years: Iterable[int]) -> tuple[dict[str, Any], list[str]]:
        """Načte archivované záznamy druhu `kind` ze složek `archive/<rok>/` (pro statistiky).

        Chybějící rok nevadí (prázdný výsledek); chyby jako u `load_all`.
        """
        result: dict[str, Any] = {}
        errors: list[str] = []
        for year in years:
            directory = self.archive_dir / str(year)
            if directory.is_dir():
                records, errs = _read_records(kind, directory)
                result.update(records)
                errors += [f"archive/{year}/{e}" for e in errs]
        return result, errors

    def create(self, kind: str, record: Any) -> Any:
        """Uloží nový záznam (verze 1); vlastníkem je aktuální uživatel, pokud není zadán."""
        with file_lock(self._lock(kind, record.id), self.owner):
            if self._path(kind, record.id).exists():
                raise StorageError(f"Záznam {record.id} už existuje")
            saved = dataclasses.replace(
                record, version=1, owner=record.owner or self.user, updated_at=now_local(), updated_by=self.user
            )
            atomic_write_json(self._path(kind, record.id), to_dict(saved), self.tag)
        self._log("create", record.id, _diff({}, to_dict(saved)))
        return saved

    def save(self, kind: str, record: Any) -> Any:
        """Uloží změněný záznam načtený ve verzi `record.version`.

        Vyhodí `ConflictError` (na disku je jiná verze) nebo `NotFoundError` (mezitím archivováno).
        Bez věcné změny se nic nezapisuje a vrátí se stav z disku.
        """
        with file_lock(self._lock(kind, record.id), self.owner):
            current = self.load(kind, record.id)
            if current.version != record.version:
                raise ConflictError(current)
            changes = _diff(to_dict(current), to_dict(record))
            if not changes:
                return current
            saved = dataclasses.replace(
                record, version=current.version + 1, updated_at=now_local(), updated_by=self.user
            )
            atomic_write_json(self._path(kind, record.id), to_dict(saved), self.tag)
        self._log("update", record.id, changes)
        return saved

    def update(self, kind: str, record_id: str, mutate: Callable[[Any], None], retries: int = 5) -> Any:
        """Načte čerstvý stav, aplikuje `mutate` a uloží; při konfliktu to zopakuje.

        Pro změny, které jdou bezpečně sloučit s cizími (přidání komentáře, undo jednoho pole).
        """
        for attempt in range(retries):
            record = self.load(kind, record_id)
            mutate(record)
            try:
                return self.save(kind, record)
            except ConflictError:
                if attempt == retries - 1:
                    raise
        raise AssertionError("nedosažitelné")

    # Pojmenované zkratky – čitelnější volání a stávající testy
    def load_reservation(self, res_id: str) -> Reservation:
        """Načte jednu rezervaci."""
        return self.load("reservation", res_id)

    def load_all_reservations(self) -> tuple[dict[str, Reservation], list[str]]:
        """Načte všechny aktivní rezervace."""
        return self.load_all("reservation")

    def create_reservation(self, res: Reservation) -> Reservation:
        """Uloží novou rezervaci."""
        return self.create("reservation", res)

    def save_reservation(self, res: Reservation) -> Reservation:
        """Uloží změněnou rezervaci (optimisticky podle verze)."""
        return self.save("reservation", res)

    def update_reservation(self, res_id: str, mutate: Callable[[Reservation], None], retries: int = 5) -> Reservation:
        """Slučitelná změna rezervace."""
        return self.update("reservation", res_id, mutate, retries)

    def archive_finished(self, today: date, after_days: int = 14) -> list[str]:
        """Přesune do `archive/YYYY/` hotové/zrušené rezervace s `end_date` starším než `after_days`,
        potom testy, které už nemají žádnou aktivní rezervaci a `after_days` se neměnily,
        a nedostupnosti skončené (nebo smazané) před víc než `after_days` dny.

        Může běžet u více klientů současně: přesun je pod zámkem a přes `os.rename`
        (cíl nesmí existovat), takže každý záznam archivuje právě jeden klient.
        """
        cutoff = today - timedelta(days=after_days)
        archived = self._archive_downtimes(cutoff)
        reservations, _ = self.load_all("reservation")
        for res in reservations.values():
            if res.status not in _FINISHED or res.end_date >= cutoff:
                continue
            if self._archive("reservation", res.id, lambda r: r.status in _FINISHED and r.end_date < cutoff,
                             res.end_date.year):
                archived.append(res.id)

        # test bez aktivních rezervací; čerstvě založený (rezervace se ještě zapisuje) chrání stáří změny
        active_tests = self._referenced_tests()
        if active_tests is None:
            return archived  # poškozená rezervace může patřit kterémukoli testu → testy tentokrát ne
        tests, _ = self.load_all("test")
        for test in tests.values():
            if test.id in active_tests or (test.updated_at and test.updated_at.date() >= cutoff):
                continue
            year = (test.updated_at or datetime.now()).year

            def still_ok(t: Test) -> bool:
                """Pod zámkem znovu: test se neměnil a mezitím k němu nikdo nepřidal rezervaci."""
                refs = self._referenced_tests()
                return (not t.updated_at or t.updated_at.date() < cutoff) and refs is not None and t.id not in refs

            if self._archive("test", test.id, still_ok, year):
                archived.append(test.id)
        return archived

    def _archive_downtimes(self, cutoff: date) -> list[str]:
        """Archivuje nedostupnosti skončené před `cutoff` a smazané, které se od `cutoff` neměnily."""

        def old(d: Downtime) -> bool:
            """Nedostupnost už do plánu nepatří (skončila / byla dávno smazána)."""
            changed = d.updated_at.date() if d.updated_at else date.min
            return d.end_date < cutoff or (d.cancelled and changed < cutoff)

        downtimes, _ = self.load_all("downtime")
        return [d.id for d in downtimes.values()
                if old(d) and self._archive("downtime", d.id, old, d.end_date.year)]

    def _referenced_tests(self) -> set[str] | None:
        """Id testů, na které odkazuje některá aktivní rezervace; `None`, když nejde načíst všechny."""
        reservations, errors = self.load_all("reservation")
        return None if errors else {r.test_id for r in reservations.values()}

    def _archive(self, kind: str, record_id: str, still_ok: Callable[[Any], bool], year: int) -> bool:
        """Pod zámkem ověří `still_ok` na čerstvém stavu a přesune záznam do archivu."""
        with file_lock(self._lock(kind, record_id), self.owner):
            try:
                current = self.load(kind, record_id)
            except NotFoundError:
                return False
            if not still_ok(current):
                return False  # mezitím ho někdo vrátil do hry
            target_dir = self.archive_dir / str(year)
            target_dir.mkdir(parents=True, exist_ok=True)
            retry_io(os.rename, self._path(kind, record_id), target_dir / f"{record_id}.json")
        self._log("archive", record_id, {})
        return True

    # --- audit ------------------------------------------------------------

    def _log(self, action: str, target_id: str, changes: dict[str, Any]) -> None:
        """Zapíše událost do audit logu aktuálního klienta."""
        self.audit.append(
            AuditEntry(
                # plná přesnost (ne now_local) – události v téže sekundě se musí dát seřadit
                time=datetime.now().astimezone(),
                user=self.user,
                pc=self.pc,
                action=action,
                target_id=target_id,
                changes=changes,
            )
        )


def _read_records(kind: str, directory: Path) -> tuple[dict[str, Any], list[str]]:
    """Načte záznamy druhu `kind` ze složky; poškozený soubor přeskočí a nahlásí v chybách."""
    cls, _, prefix = _RECORDS[kind]
    result: dict[str, Any] = {}
    errors: list[str] = []
    for path in directory.glob(f"{prefix}*.json"):
        try:
            record = from_dict(cls, read_json(path))
        except FileNotFoundError:
            continue  # mezitím archivováno
        except (ValueError, ModelError) as exc:
            errors.append(f"{path.name}: {exc}")
            continue
        result[record.id] = record
    return result, errors


def _diff(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """Vrátí změněná pole jako `{pole: [stará, nová]}` (bez technických polí).

    U komentářů se místo celých seznamů ukládají jen nově přidané, ať audit nebobtná.
    """
    changes = {}
    for key in new.keys() | old.keys():
        if key in _BOOKKEEPING or old.get(key) == new.get(key):
            continue
        before, after = old.get(key), new.get(key)
        if key == "comments" and before is not None and after[: len(before)] == before:
            changes[key] = [None, after[len(before) :]]
        else:
            changes[key] = [before, after]
    return changes


def _diff_items(old: list[Any], new: list[Any]) -> dict[str, Any]:
    """Rozdíl seznamů položek s `id` po položkách a polích (`{"id.pole": [stará, nová]}`).

    Změna pořadí (určuje pořadí v Ganttu a nabídkách) se zapíše jako `_order`.
    """
    before = {i.id: to_dict(i) for i in old}
    after = {i.id: to_dict(i) for i in new}
    changes: dict[str, Any] = {}
    for item_id in before.keys() | after.keys():
        if item_id not in before or item_id not in after:
            changes[item_id] = [before.get(item_id), after.get(item_id)]
            continue
        for key, value in _diff(before[item_id], after[item_id]).items():
            changes[f"{item_id}.{key}"] = value
    old_order, new_order = [i.id for i in old], [i.id for i in new]
    if before.keys() == after.keys() and old_order != new_order:
        changes["_order"] = [old_order, new_order]
    return changes
