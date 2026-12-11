"""Doménové operace nad sdílenou datovou složkou: rezervace, zařízení, archivace, audit.

Každý zápis běží pod krátkodobým zámkem daného souboru a porovnává verzi (optimistické
zamykání): klient ukládá změnu objektu, který načetl ve verzi N; pokud je na disku už jiná
verze, dostane `ConflictError` s aktuálním stavem místo tichého přepsání cizí změny.
"""

from __future__ import annotations

import dataclasses
import os
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from lab_scheduler.audit import AuditLog
from lab_scheduler.fsio import atomic_write_json, file_lock, read_json, retry_io, safe_tag
from lab_scheduler.models import (
    AuditEntry,
    EquipmentConfig,
    Reservation,
    ReservationStatus,
    now_local,
)
from lab_scheduler.serialization import ModelError, from_dict, to_dict

# Pole, která se mění při každém zápisu – do auditu nepatří
_BOOKKEEPING = {"version", "updated_at", "updated_by"}
_FINISHED = {ReservationStatus.DONE, ReservationStatus.CANCELLED}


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
        self.archive_dir = root / "archive"
        self.audit = AuditLog(root / "audit_logs", user, pc)

    def ensure_layout(self) -> None:
        """Vytvoří chybějící podsložky datové struktury."""
        for directory in (self.config_dir, self.reservations_dir, self.archive_dir, self.audit.directory):
            directory.mkdir(parents=True, exist_ok=True)

    # --- zařízení ---------------------------------------------------------

    @property
    def _equipment_path(self) -> Path:
        return self.config_dir / "equipment.json"

    def load_equipment(self) -> EquipmentConfig:
        """Načte konfiguraci zařízení; chybí-li soubor, vrátí prázdnou konfiguraci (verze 0)."""
        if not self._equipment_path.exists():
            return EquipmentConfig()
        return from_dict(EquipmentConfig, read_json(self._equipment_path))

    def save_equipment(self, cfg: EquipmentConfig) -> EquipmentConfig:
        """Uloží konfiguraci zařízení načtenou ve verzi `cfg.version`; vyhodí `ConflictError`."""
        with file_lock(self.config_dir / "equipment.lock", self.owner):
            current = self.load_equipment()
            if current.version != cfg.version:
                raise ConflictError(current)
            changes = _diff_equipment(current, cfg)
            if not changes:
                return current
            saved = dataclasses.replace(cfg, version=current.version + 1)
            atomic_write_json(self._equipment_path, to_dict(saved), self.tag)
        self._log("update", "equipment", changes)
        return saved

    # --- rezervace --------------------------------------------------------

    def _path(self, res_id: str) -> Path:
        return self.reservations_dir / f"{res_id}.json"

    def _lock(self, res_id: str) -> Path:
        return self.reservations_dir / f"{res_id}.lock"

    def load_reservation(self, res_id: str) -> Reservation:
        """Načte jednu rezervaci; vyhodí `NotFoundError`."""
        try:
            return from_dict(Reservation, read_json(self._path(res_id)))
        except FileNotFoundError:
            raise NotFoundError(res_id) from None

    def load_all_reservations(self) -> tuple[dict[str, Reservation], list[str]]:
        """Načte všechny aktivní rezervace.

        Vrací `(rezervace podle id, chyby)`; poškozený soubor se přeskočí a nahlásí,
        nezablokuje načtení ostatních.
        """
        result: dict[str, Reservation] = {}
        errors: list[str] = []
        for path in self.reservations_dir.glob("res_*.json"):
            try:
                res = from_dict(Reservation, read_json(path))
            except FileNotFoundError:
                continue  # mezitím archivováno
            except (ValueError, ModelError) as exc:
                errors.append(f"{path.name}: {exc}")
                continue
            result[res.id] = res
        return result, errors

    def create_reservation(self, res: Reservation) -> Reservation:
        """Uloží novou rezervaci (verze 1); vlastníkem je aktuální uživatel, pokud není zadán."""
        with file_lock(self._lock(res.id), self.owner):
            if self._path(res.id).exists():
                raise StorageError(f"Rezervace {res.id} už existuje")
            saved = dataclasses.replace(
                res, version=1, owner=res.owner or self.user, updated_at=now_local(), updated_by=self.user
            )
            atomic_write_json(self._path(res.id), to_dict(saved), self.tag)
        self._log("create", res.id, _diff({}, to_dict(saved)))
        return saved

    def save_reservation(self, res: Reservation) -> Reservation:
        """Uloží změněnou rezervaci načtenou ve verzi `res.version`.

        Vyhodí `ConflictError` (na disku je jiná verze) nebo `NotFoundError` (mezitím archivováno).
        Bez věcné změny se nic nezapisuje a vrátí se stav z disku.
        """
        with file_lock(self._lock(res.id), self.owner):
            current = self.load_reservation(res.id)
            if current.version != res.version:
                raise ConflictError(current)
            changes = _diff(to_dict(current), to_dict(res))
            if not changes:
                return current
            saved = dataclasses.replace(
                res, version=current.version + 1, updated_at=now_local(), updated_by=self.user
            )
            atomic_write_json(self._path(res.id), to_dict(saved), self.tag)
        self._log("update", res.id, changes)
        return saved

    def update_reservation(
        self, res_id: str, mutate: Callable[[Reservation], None], retries: int = 5
    ) -> Reservation:
        """Načte čerstvý stav, aplikuje `mutate` a uloží; při konfliktu to zopakuje.

        Pro změny, které jdou bezpečně sloučit s cizími (přidání komentáře, undo jednoho pole).
        """
        for attempt in range(retries):
            res = self.load_reservation(res_id)
            mutate(res)
            try:
                return self.save_reservation(res)
            except ConflictError:
                if attempt == retries - 1:
                    raise
        raise AssertionError("nedosažitelné")

    def archive_finished(self, today: date, after_days: int = 14) -> list[str]:
        """Přesune hotové/zrušené rezervace s `end_date` starším než `after_days` do `archive/YYYY/`.

        Může běžet u více klientů současně: přesun je pod zámkem a přes `os.rename`
        (cíl nesmí existovat), takže každou rezervaci archivuje právě jeden klient.
        """
        cutoff = today - timedelta(days=after_days)
        reservations, _ = self.load_all_reservations()
        archived = []
        for res in reservations.values():
            if res.status not in _FINISHED or res.end_date >= cutoff:
                continue
            with file_lock(self._lock(res.id), self.owner):
                try:
                    current = self.load_reservation(res.id)
                except NotFoundError:
                    continue
                if current.status not in _FINISHED or current.end_date >= cutoff:
                    continue  # mezitím ji někdo vrátil do hry
                target_dir = self.archive_dir / str(current.end_date.year)
                target_dir.mkdir(parents=True, exist_ok=True)
                retry_io(os.rename, self._path(res.id), target_dir / f"{res.id}.json")
            self._log("archive", res.id, {})
            archived.append(res.id)
        return archived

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


def _diff_equipment(old: EquipmentConfig, new: EquipmentConfig) -> dict[str, Any]:
    """Rozdíl konfigurací zařízení po jednotlivých zařízeních a polích (`{"eq_id.pole": [stará, nová]}`)."""
    before = {e.id: to_dict(e) for e in old.items}
    after = {e.id: to_dict(e) for e in new.items}
    changes: dict[str, Any] = {}
    for eq_id in before.keys() | after.keys():
        if eq_id not in before or eq_id not in after:
            changes[eq_id] = [before.get(eq_id), after.get(eq_id)]
            continue
        for key, value in _diff(before[eq_id], after[eq_id]).items():
            changes[f"{eq_id}.{key}"] = value
    return changes
