"""Srozumitelné hlášky a volby při neúspěšném uložení (konflikt, zámek, zmizelý záznam, výpadek disku).

Společné pro rychlé úpravy v Ganttu (`main_window`) i dialog testu, ať uživatel vidí všude stejné texty.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QMessageBox, QWidget

from lab_scheduler.ui import data_service as ds


def who_when(record: Any) -> str:
    """Kdo a kdy záznam naposledy změnil, např. „novak (11.12. 14:05)“."""
    who = record.updated_by or record.owner or "jiný uživatel"
    return f"{who} ({record.updated_at:%d.%m. %H:%M})" if record.updated_at else who


def failure_text(kind: str, message: str, what: str) -> str:
    """Hláška k chybě LOCKED / NOT_FOUND / IO; `what` = o jaký záznam jde („Test …“, „Rezervace …“)."""
    if kind == ds.LOCKED:
        return f"{what}: právě ukládá {message} – zkuste to za chvíli znovu."
    if kind == ds.NOT_FOUND:
        return f"{what}: mezitím archivováno nebo smazáno jinde."
    return f"{what}: zápis na sdílený disk selhal ({message})."  # IO: výpadek sítě, chyba disku, neplatná data


def ask_retry(parent: QWidget, title: str, text: str) -> bool:
    """Zeptá se „Zkusit znovu / Zrušit“; True = zkusit znovu."""
    box = QMessageBox(QMessageBox.Icon.Warning, title, text, parent=parent)
    retry = box.addButton("Zkusit znovu", QMessageBox.ButtonRole.AcceptRole)
    box.addButton("Zrušit", QMessageBox.ButtonRole.RejectRole)
    box.exec()
    return box.clickedButton() is retry


def ask_overwrite(parent: QWidget, title: str, text: str) -> bool:
    """Kolize stejného pole: „Přepsat mou změnou / Ponechat jejich“; True = přepsat."""
    box = QMessageBox(QMessageBox.Icon.Warning, title, text, parent=parent)
    mine = box.addButton("Přepsat mou změnou", QMessageBox.ButtonRole.AcceptRole)
    box.addButton("Ponechat jejich", QMessageBox.ButtonRole.RejectRole)
    box.exec()
    return box.clickedButton() is mine
