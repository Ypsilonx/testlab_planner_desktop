"""Vstupní bod aplikace: argumenty, jazyk, nastavení, start hlavního okna."""

from __future__ import annotations

import argparse
import getpass
import socket
import sys
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QLocale, QSettings, Qt, QTranslator
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

from lab_scheduler import i18n


def main(argv: list[str] | None = None) -> int:
    """Spustí aplikaci; vrací návratový kód procesu."""
    parser = argparse.ArgumentParser(description="Lab Scheduler")
    parser.add_argument("--data-dir", type=Path, help="shared data folder (otherwise from settings.json)")
    parser.add_argument("--tv-mode", action="store_true", help="kiosk mode for a portrait TV")
    parser.add_argument("--lang", choices=sorted(i18n.LANGUAGES), help="UI language (otherwise saved choice / Windows)")
    args = parser.parse_args(argv)

    app = QApplication(sys.argv[:1])
    # Gantt má světlou paletu (config.py) – tmavý režim Windows by obarvil jen lišty okolo
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setFont(QFont("Segoe UI", 9))

    # jazyk před importem modulů s texty: konstanty (popisky polí …) se překládají při importu
    saved = QSettings("LabScheduler", "LabScheduler").value("language", "", type=str)
    language = args.lang or i18n.pick_language(saved, QLocale.system().name())
    i18n.setup(language)
    QLocale.setDefault(QLocale(language))  # kalendář v QDateEdit, formát čísel ve widgetech
    qt_translator = QTranslator(app)  # standardní tlačítka a dialogy Qt; musí žít po celou dobu běhu
    if qt_translator.load(f"qtbase_{language}", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(qt_translator)

    from lab_scheduler.config import SETTINGS_PATH, load_settings
    from lab_scheduler.storage import Storage
    from lab_scheduler.ui.main_window import MainWindow

    data_dir = args.data_dir or load_settings().get("data_dir")
    if not data_dir:
        QMessageBox.critical(
            None,
            i18n._("Plánovač zkušebny"),
            i18n._("Není nastavena datová složka.\nZadejte --data-dir nebo \"data_dir\" v souboru\n{path}")
            .format(path=SETTINGS_PATH),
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
