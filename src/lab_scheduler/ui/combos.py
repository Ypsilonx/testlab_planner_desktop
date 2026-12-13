"""Plnění výběrových polí (projekty, zařízení, účely, stavy, osoby) z konfiguračních seznamů.

Neaktivní / vyřazené položky se nenabízejí, ale zůstanou vidět, pokud je záznam už používá;
neznámé id (položka smazaná z konfigurace) se ukáže tak, jak je uložené, ať se tiše neztratí.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QComboBox, QWidget

from lab_scheduler import config
from lab_scheduler.i18n import _
from lab_scheduler.models import EquipmentStatus
from lab_scheduler.storage import Snapshot
from lab_scheduler.ui.block_style import STATUS_LABELS

EQUIPMENT_STATUS_LABELS = {
    EquipmentStatus.ACTIVE: _("V provozu"),
    EquipmentStatus.MAINTENANCE: _("Údržba"),
    EquipmentStatus.BROKEN: _("Porucha"),
    EquipmentStatus.RETIRED: _("Vyřazeno"),
}

EQUIPMENT_MARK = {status: f" – {label.lower()}" for status, label in EQUIPMENT_STATUS_LABELS.items()
                  if status is not EquipmentStatus.ACTIVE}


# Styl dialogu: žluté podbarvení prázdného doporučeného pole (tmavý text – čitelný i v tmavém motivu).
# Přepíná se vlastností widgetu, ne setStyleSheet(""): po smazání stylu by QComboBox ve stylu
# Windows nechal žlutou paletu viset.
RECOMMENDED_STYLE = (
    f"QLineEdit[recommendedEmpty=\"true\"], QComboBox[recommendedEmpty=\"true\"] "
    f"{{ background: {config.RECOMMENDED_EMPTY_BG}; color: {config.LABEL_TEXT}; }}"
)


def mark_recommended(widget: QWidget, empty: bool) -> None:
    """Označí prázdné doporučené pole (vzhled určuje `RECOMMENDED_STYLE` nastavený na dialogu)."""
    if widget.property("recommendedEmpty") == empty:
        return
    widget.setProperty("recommendedEmpty", empty)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.setToolTip(_("Doporučené pole – vyplňte, pokud to jde") if empty else "")


def _finish(combo: QComboBox, current: str) -> None:
    """Doplní neznámé aktuální id a vybere ho."""
    if current and combo.findData(current) < 0:
        combo.addItem(_("{id} (neznámé)").format(id=current), current)
    combo.setCurrentIndex(max(combo.findData(current), 0))


def fill_projects(combo: QComboBox, snapshot: Snapshot, current: str) -> None:
    """Aktivní projekty s barevnou ikonou; neaktivní jen pokud ho záznam už používá."""
    combo.clear()
    combo.addItem(_("— vyberte —"), "")
    for p in snapshot.projects.items:
        if p.active or p.id == current:
            pixmap = QPixmap(12, 12)
            pixmap.fill(QColor(p.color))
            combo.addItem(QIcon(pixmap), p.name + ("" if p.active else _(" (neaktivní)")), p.id)
    _finish(combo, current)


def fill_equipment(combo: QComboBox, snapshot: Snapshot, current: str) -> None:
    """Zařízení v pořadí z konfigurace s kapacitou a stavem; vyřazená jen pokud je rezervace používá."""
    combo.clear()
    combo.addItem(_("— vyberte —"), "")
    for e in snapshot.equipment.items:
        if e.status is not EquipmentStatus.RETIRED or e.id == current:
            combo.addItem(f"{e.name} ({e.capacity}){EQUIPMENT_MARK.get(e.status, '')}", e.id)
    _finish(combo, current)


def fill_purposes(combo: QComboBox, snapshot: Snapshot, current: str) -> None:
    """Účely rezervace v pořadí z konfigurace."""
    combo.clear()
    combo.addItem(_("— vyberte —"), "")
    for p in snapshot.purposes.items:
        if p.active or p.id == current:
            combo.addItem(p.name + ("" if p.active else _(" (neaktivní)")), p.id)
    _finish(combo, current)


def fill_states(combo: QComboBox, snapshot: Snapshot, current: str) -> None:
    """Stavy provozu s emoji; první volba = bez stavu."""
    combo.clear()
    combo.addItem(_("— bez stavu —"), "")
    for s in snapshot.test_states.items:
        if s.active or s.id == current:
            combo.addItem(f"{s.icon} {s.name}" + ("" if s.active else _(" (neaktivní)")), s.id)
    _finish(combo, current)


def fill_people(combo: QComboBox, snapshot: Snapshot, current: str) -> None:
    """Aktivní osoby; neaktivní jen pokud ji záznam už používá."""
    combo.clear()
    combo.addItem("—", "")
    for p in snapshot.people.items:
        if p.active or p.id == current:
            combo.addItem(p.name + ("" if p.active else _(" (neaktivní)")), p.id)
    _finish(combo, current)


def fill_statuses(combo: QComboBox) -> None:
    """Životní cyklus rezervace (Předběžně … Zrušeno)."""
    combo.clear()
    for status, label in STATUS_LABELS.items():
        combo.addItem(label, status)
