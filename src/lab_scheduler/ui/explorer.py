"""Otevření složky s daty testu v Průzkumníku Windows (z karty i z kontextového menu)."""

from __future__ import annotations

import os
import threading

from PySide6.QtCore import QObject, Signal


class FolderOpener(QObject):
    """Otevírá složky mimo GUI vlákno – `os.startfile` na nedostupné UNC cestě blokuje i desítky sekund."""

    failed = Signal(str)  # text chyby pro stavový řádek (Qt ho doručí do GUI vlákna)

    def open(self, path: str) -> None:
        """Spustí otevření složky na pozadí; chyba přijde signálem `failed`."""
        threading.Thread(target=self._open, args=(path,), daemon=True).start()

    def _open(self, path: str) -> None:
        """Běží v pomocném vlákně."""
        try:
            os.startfile(path)  # noqa: S606 – otevření složky v Průzkumníku je účel
        except OSError as exc:
            self.failed.emit(f"Složku nelze otevřít: {path} ({exc.strerror or exc})")
