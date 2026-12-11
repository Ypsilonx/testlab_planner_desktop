"""Synchronizace se sdílenou složkou v pracovním vlákně (SMB umí zamrznout – nesmí blokovat GUI)."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal, Slot

from lab_scheduler.storage import Storage
from lab_scheduler.sync import DirectoryScanner


class SyncWorker(QObject):
    """Při každém `poll()` zjistí změny a při nějaké změně načte data znovu.

    Běží v `QThread`; výsledky posílá signály, které Qt doručí do GUI vlákna.
    """

    data_loaded = Signal(object, object, object)  # EquipmentConfig, dict[id, Reservation], list[str] chyb
    failed = Signal(str)  # složka nedostupná nebo nečitelná konfigurace

    def __init__(self, storage: Storage) -> None:
        super().__init__()
        self.storage = storage
        self._scanner = DirectoryScanner(storage.reservations_dir)
        self._equipment_stamp: tuple[int, int] | None = None
        self._dirty = True  # první průchod vždy načte vše

    @Slot()
    def poll(self) -> None:
        """Jeden průchod synchronizace; při změně (nebo po výpadku) znovu načte všechna data.

        Načítá se vše najednou – při desítkách až stovkách aktivních souborů je to v řádu ms
        a je to odolnější než skládat jednotlivé změny. Optimalizace jen při skutečné potřebě.
        """
        try:
            if self._scanner.scan():
                self._dirty = True
            stamp = self._equipment_file_stamp()
            if stamp != self._equipment_stamp:
                self._dirty = True
            if not self._dirty:
                return
            equipment = self.storage.load_equipment()
            reservations, errors = self.storage.load_all_reservations()
        except Exception as exc:  # noqa: BLE001 – jakákoli chyba = zobrazit stav, ne spadnout
            self._dirty = True
            self.failed.emit(f"{type(exc).__name__}: {exc}")
            return
        self._equipment_stamp = stamp
        self._dirty = False
        self.data_loaded.emit(equipment, reservations, errors)

    def _equipment_file_stamp(self) -> tuple[int, int] | None:
        """(mtime_ns, size) souboru se zařízeními, nebo None, pokud neexistuje."""
        path = self.storage.config_dir / "equipment.json"
        try:
            st = path.stat()
        except FileNotFoundError:
            return None
        return st.st_mtime_ns, st.st_size
