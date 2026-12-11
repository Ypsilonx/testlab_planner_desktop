"""Synchronizace se sdílenou složkou v pracovním vlákně (SMB umí zamrznout – nesmí blokovat GUI)."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal, Slot

from lab_scheduler.storage import Storage
from lab_scheduler.sync import DirectoryScanner


class SyncWorker(QObject):
    """Při každém `poll()` zjistí změny a při nějaké změně načte data znovu.

    Běží v `QThread`; výsledky posílá signály, které Qt doručí do GUI vlákna.
    """

    data_loaded = Signal(object)  # storage.Snapshot
    failed = Signal(str)  # složka nedostupná nebo nečitelná konfigurace

    def __init__(self, storage: Storage) -> None:
        super().__init__()
        self.storage = storage
        self._reservations = DirectoryScanner(storage.reservations_dir)
        self._configs = DirectoryScanner(storage.config_dir, pattern="*.json")
        self._dirty = True  # první průchod vždy načte vše

    @Slot()
    def poll(self) -> None:
        """Jeden průchod synchronizace; při změně (nebo po výpadku) znovu načte všechna data.

        Načítá se vše najednou – při desítkách až stovkách aktivních souborů je to v řádu ms
        a je to odolnější než skládat jednotlivé změny. Optimalizace jen při skutečné potřebě.
        """
        try:
            # oba průchody vždy, aby si každý skener zapamatoval aktuální stav
            changed = [bool(self._reservations.scan()), bool(self._configs.scan())]
            if any(changed):
                self._dirty = True
            if not self._dirty:
                return
            snapshot = self.storage.load_snapshot()
        except Exception as exc:  # noqa: BLE001 – jakákoli chyba = zobrazit stav, ne spadnout
            self._dirty = True
            self.failed.emit(f"{type(exc).__name__}: {exc}")
            return
        self._dirty = False
        self.data_loaded.emit(snapshot)
