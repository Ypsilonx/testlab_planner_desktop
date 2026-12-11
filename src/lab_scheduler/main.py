"""Vstupní bod aplikace: argumenty, nastavení, start hlavního okna."""

from __future__ import annotations

import argparse
import getpass
import socket
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

from lab_scheduler.config import SETTINGS_PATH, load_settings
from lab_scheduler.storage import Storage
from lab_scheduler.ui.main_window import MainWindow


def main(argv: list[str] | None = None) -> int:
    """Spustí aplikaci; vrací návratový kód procesu."""
    parser = argparse.ArgumentParser(description="Plánovač zkušebny")
    parser.add_argument("--data-dir", type=Path, help="sdílená datová složka (jinak z settings.json)")
    parser.add_argument("--tv-mode", action="store_true", help="kiosk režim pro TV na výšku")
    args = parser.parse_args(argv)

    app = QApplication(sys.argv[:1])
    # Gantt má světlou paletu (config.py) – tmavý režim Windows by obarvil jen lišty okolo
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setFont(QFont("Segoe UI", 9))

    data_dir = args.data_dir or load_settings().get("data_dir")
    if not data_dir:
        QMessageBox.critical(
            None,
            "Plánovač zkušebny",
            f"Není nastavena datová složka.\nZadejte --data-dir nebo \"data_dir\" v souboru\n{SETTINGS_PATH}",
        )
        return 1

    storage = Storage(Path(data_dir), getpass.getuser(), socket.gethostname())
    screen = QGuiApplication.primaryScreen().geometry()
    tv_mode = args.tv_mode or screen.height() > screen.width()
    window = MainWindow(storage, tv_mode)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
