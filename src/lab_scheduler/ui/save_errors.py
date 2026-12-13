"""Srozumitelné hlášky a volby při neúspěšném uložení (konflikt, zámek, zmizelý záznam, výpadek disku).

Společné pro rychlé úpravy v Ganttu (`main_window`) i dialog testu, ať uživatel vidí všude stejné texty.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QMessageBox, QWidget

from lab_scheduler.i18n import _, fmt_date, pgettext
from lab_scheduler.ui import data_service as ds


def who_when(record: Any) -> str:
    """Kdo a kdy záznam naposledy změnil, např. „novak (11.12. 14:05)“."""
    who = record.updated_by or record.owner or _("jiný uživatel")
    return f"{who} ({fmt_date(record.updated_at, 'short')} {record.updated_at:%H:%M})" if record.updated_at else who


def failure_text(kind: str, message: str, what: str) -> str:
    """Hláška k chybě LOCKED / NOT_FOUND / IO; `what` = o jaký záznam jde („Test …“, „Rezervace …“)."""
    if kind == ds.LOCKED:
        return _("{what}: právě ukládá {who} – zkuste to za chvíli znovu.").format(what=what, who=message)
    if kind == ds.NOT_FOUND:
        return _("{what}: mezitím archivováno nebo smazáno jinde.").format(what=what)
    return _("{what}: zápis na sdílený disk selhal ({error}).").format(what=what, error=message)  # IO: výpadek sítě, chyba disku, neplatná data


def ask_retry(parent: QWidget, title: str, text: str) -> bool:
    """Zeptá se „Zkusit znovu / Zrušit“; True = zkusit znovu."""
    box = QMessageBox(QMessageBox.Icon.Warning, title, text, parent=parent)
    retry = box.addButton(_("Zkusit znovu"), QMessageBox.ButtonRole.AcceptRole)
    box.addButton(pgettext("tlačítko", "Zrušit"), QMessageBox.ButtonRole.RejectRole)
    box.exec()
    return box.clickedButton() is retry


def ask_overwrite(parent: QWidget, title: str, text: str) -> bool:
    """Kolize stejného pole: „Přepsat mou změnou / Ponechat jejich“; True = přepsat."""
    box = QMessageBox(QMessageBox.Icon.Warning, title, text, parent=parent)
    mine = box.addButton(_("Přepsat mou změnou"), QMessageBox.ButtonRole.AcceptRole)
    box.addButton(_("Ponechat jejich"), QMessageBox.ButtonRole.RejectRole)
    box.exec()
    return box.clickedButton() is mine
