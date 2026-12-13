"""Přístup GUI k datům: synchronizace i zápisy běží v pracovním vlákně (SMB umí zamrznout).

GUI volá metody `DataService` (vrací se hned s `request_id`); výsledek přijde signálem
`saved` nebo `save_failed`. Požadavky se ve vlákně zpracují postupně v pořadí volání –
zápisy jednoho klienta se tak nikdy nepředbíhají. Po každém úspěšném zápisu proběhne `poll`,
takže Gantt ukáže uložený stav bez čekání na časovač.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QThread, Signal, Slot

from lab_scheduler import stats
from lab_scheduler.fsio import LockTimeoutError
from lab_scheduler.i18n import _
from lab_scheduler.storage import ConflictError, NotFoundError, Storage
from lab_scheduler.sync import DirectoryScanner

# Druhy chyb zápisu (`save_failed.kind`) – GUI podle nich volí reakci
CONFLICT = "conflict"  # záznam mezitím změnil někdo jiný; `current` = stav na disku
LOCKED = "locked"  # zámek drží jiný klient déle než `fsio.LOCK_TIMEOUT`
NOT_FOUND = "not_found"  # záznam mezitím zmizel (archivace)
IO = "io"  # nedostupná složka, chyba disku, neplatná data


class _Worker(QObject):
    """Část, která žije v pracovním vlákně; sloty volá Qt frontou ve vlákně workeru."""

    data_loaded = Signal(object)  # storage.Snapshot
    checked = Signal()  # průchod synchronizace proběhl bez chyby (i bez změn)
    failed = Signal(str)
    saved = Signal(str, object)  # request_id, uložený objekt
    # request_id, kind, zpráva (LOCKED: kdo drží zámek, IO: popis chyby), aktuální stav (u konfliktu)
    save_failed = Signal(str, str, str, object)
    stats_ready = Signal(str, object, object)  # request_id, StatsReport, poškozené soubory (list[str])
    stats_failed = Signal(str, str)  # request_id, zpráva

    def __init__(self, storage: Storage) -> None:
        super().__init__()
        self.storage = storage
        self._scanners = [
            DirectoryScanner(storage.reservations_dir),
            DirectoryScanner(storage.tests_dir, pattern="test_*.json"),
            DirectoryScanner(storage.config_dir, pattern="*.json"),
            DirectoryScanner(storage.downtimes_dir, pattern="dt_*.json"),
        ]
        self._dirty = True  # první průchod vždy načte vše
        self._layout_ok = False  # podsložka downtimes/ ověřena / založena

    @Slot()
    def poll(self) -> None:
        """Jeden průchod synchronizace; při změně (nebo po výpadku) znovu načte všechna data.

        Načítá se vše najednou – při desítkách až stovkách aktivních souborů je to v řádu ms
        a je to odolnější než skládat jednotlivé změny. Optimalizace jen při skutečné potřebě.
        """
        try:
            if not self._layout_ok:
                # starší datová složka nemá downtimes/; bez `parents` – špatná cesta / výpadek nic nezaloží
                self.storage.downtimes_dir.mkdir(exist_ok=True)
                self._layout_ok = True
            # všechny průchody vždy, aby si každý skener zapamatoval aktuální stav
            changed = [bool(scanner.scan()) for scanner in self._scanners]
            if any(changed):
                self._dirty = True
            if not self._dirty:
                self.checked.emit()
                return
            snapshot = self.storage.load_snapshot()
        except Exception as exc:  # noqa: BLE001 – jakákoli chyba = zobrazit stav, ne spadnout
            self._dirty = True
            self.failed.emit(f"{type(exc).__name__}: {exc}")
            return
        self._dirty = False
        self.data_loaded.emit(snapshot)
        self.checked.emit()

    @Slot()
    def reload(self) -> None:
        """Načte všechna data hned, i když skenery žádnou změnu nehlásí (F5)."""
        self._dirty = True
        self.poll()

    @Slot(str, object)
    def compute_stats(self, request_id: str, flt: stats.StatsFilter) -> None:
        """Načte aktuální data + archiv za období a spočítá statistiky (čtení archivu může trvat sekundy)."""
        today = date.today()
        try:
            data, errors = stats.load_data(self.storage, flt, today)
            report = stats.compute(data, flt, today, self.storage.user)
        except Exception as exc:  # noqa: BLE001 – nedostupná složka, poškozená konfigurace …
            self.stats_failed.emit(request_id, f"{type(exc).__name__}: {exc}")
            return
        self.stats_ready.emit(request_id, report, errors)

    @Slot(str, object)
    def run(self, request_id: str, action: Callable[[Storage], Any]) -> None:
        """Provede jeden zápis `action(storage)` a ohlásí výsledek; po úspěchu hned obnoví data."""
        try:
            result = action(self.storage)
        except ConflictError as exc:
            self.save_failed.emit(request_id, CONFLICT, str(exc), exc.current)
            self._dirty = True  # na disku je novější stav – načíst ho
            self.poll()
            return
        except LockTimeoutError as exc:
            self.save_failed.emit(request_id, LOCKED, exc.owner or _("jiný uživatel"), None)  # zpráva = kdo drží zámek
            return
        except NotFoundError:
            self.save_failed.emit(request_id, NOT_FOUND, _("Záznam mezitím zmizel (archivován nebo smazán)"), None)
            self._dirty = True
            self.poll()
            return
        except Exception as exc:  # noqa: BLE001 – chyba disku/sítě nesmí shodit vlákno
            detail = exc.strerror if isinstance(exc, OSError) and exc.strerror else f"{type(exc).__name__}: {exc}"
            self.save_failed.emit(request_id, IO, detail, None)
            return
        self.saved.emit(request_id, result)
        self._dirty = True
        self.poll()


class DataService(QObject):
    """Fasáda pro GUI vlákno: vlastní pracovní vlákno a přeposílá do něj požadavky."""

    data_loaded = Signal(object)  # storage.Snapshot
    checked = Signal()  # kontrola složky proběhla bez chyby (i bez změn)
    failed = Signal(str)  # synchronizace selhala (složka nedostupná …)
    saved = Signal(str, object)  # request_id, uložený objekt
    save_failed = Signal(str, str, str, object)  # request_id, kind (CONFLICT/LOCKED/…), zpráva, current
    stats_ready = Signal(str, object, object)  # request_id, StatsReport, poškozené soubory
    stats_failed = Signal(str, str)  # request_id, zpráva

    _poll_requested = Signal()
    _reload_requested = Signal()
    _run_requested = Signal(str, object)
    _stats_requested = Signal(str, object)

    def __init__(self, storage: Storage, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.storage = storage
        self._ids = itertools.count(1)
        self._thread = QThread(self)
        self._worker = _Worker(storage)
        self._worker.moveToThread(self._thread)
        self._poll_requested.connect(self._worker.poll)
        self._reload_requested.connect(self._worker.reload)
        self._run_requested.connect(self._worker.run)
        self._stats_requested.connect(self._worker.compute_stats)
        self._worker.data_loaded.connect(self.data_loaded)
        self._worker.checked.connect(self.checked)
        self._worker.failed.connect(self.failed)
        self._worker.saved.connect(self.saved)
        self._worker.save_failed.connect(self.save_failed)
        self._worker.stats_ready.connect(self.stats_ready)
        self._worker.stats_failed.connect(self.stats_failed)
        self._thread.start()

    # --- veřejné API (volá se z GUI vlákna, vrací hned) ---------------------

    def poll(self) -> None:
        """Požádá o kontrolu změn na disku."""
        self._poll_requested.emit()

    def reload(self) -> None:
        """Požádá o okamžité načtení všech dat (zpoždění cache SMB klienta tím ale neobejde)."""
        self._reload_requested.emit()

    def create(self, kind: str, record: Any) -> str:
        """Založí nový záznam (`kind` = "test" / "reservation")."""
        return self._submit(lambda s: s.create(kind, record))

    def save(self, kind: str, record: Any) -> str:
        """Uloží záznam načtený ve verzi `record.version` (konflikt → `save_failed` CONFLICT)."""
        return self._submit(lambda s: s.save(kind, record))

    def update(self, kind: str, record_id: str, mutate: Callable[[Any], None]) -> str:
        """Slučitelná změna (komentář, jedno pole): načte čerstvý stav, aplikuje `mutate`, uloží."""
        return self._submit(lambda s: s.update(kind, record_id, mutate))

    def save_config(self, name: str, cfg: Any) -> str:
        """Uloží konfigurační seznam (klíč `storage.CONFIGS`: equipment, projects, test_states, purposes, people)."""
        return self._submit(lambda s: s.save_config(name, cfg))

    def compute_stats(self, flt: stats.StatsFilter) -> str:
        """Spočítá statistiky ve vlákně; výsledek přijde signálem `stats_ready` / `stats_failed`."""
        request_id = f"r{next(self._ids)}"
        self._stats_requested.emit(request_id, flt)
        return request_id

    def write_file(self, path: Path, payload: bytes) -> str:
        """Zapíše export (Excel, PDF) atomicky; výsledek `saved` (cesta) / `save_failed` (IO)."""
        return self._submit(lambda s: s.write_export(path, payload))

    def stop(self) -> None:
        """Ukončí pracovní vlákno (rozběhnutý zápis se nejdřív dokončí)."""
        self._thread.quit()
        self._thread.wait(5000)

    def _submit(self, action: Callable[[Storage], Any]) -> str:
        """Zařadí zápis do fronty vlákna a vrátí jeho `request_id`."""
        request_id = f"r{next(self._ids)}"
        self._run_requested.emit(request_id, action)
        return request_id
