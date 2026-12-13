"""Tabulka rezervací testu v dialogu – jeden řádek = jedna rezervace zařízení.

Řádky jsou widgety v mřížce (ne QTableWidget): testů s víc než pár rezervacemi je málo a
přímé widgety se snáz vyplňují, kontrolují a podbarvují.
"""

from __future__ import annotations

import dataclasses
from datetime import date
from typing import Any

from PySide6.QtCore import QDate, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QGridLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QToolButton,
    QWidget,
)

from lab_scheduler import config
from lab_scheduler.editing import RecordEdit
from lab_scheduler.i18n import _, qt_date_format
from lab_scheduler.models import Reservation, ReservationStatus, new_reservation_id
from lab_scheduler.storage import Snapshot
from lab_scheduler.ui import combos

# Záhlaví sloupců (první = značka řádku otevřeného z Ganttu, poslední = odebrání nového řádku)
_HEADERS = ("", _("Zařízení") + " *", _("Účel") + " *", _("Od") + " *", _("Do") + " *", "", _("Sloty"), _("Stav"),
            _("Stav provozu"), _("Odpovědná osoba"), _("Poznámka"), "")


class ReservationRow:
    """Widgety jednoho řádku a jeho rozpracovaná úprava (`edit`)."""

    def __init__(self, edit: RecordEdit, snapshot: Snapshot) -> None:
        self.edit = edit
        self.snapshot = snapshot
        self.marker = QLabel()
        self.equipment = QComboBox()
        self.purpose = QComboBox()
        self.start = QDateEdit(calendarPopup=True, displayFormat=qt_date_format())
        self.end = QDateEdit(calendarPopup=True, displayFormat=qt_date_format())
        self.days = QLabel()
        self.slots = QSpinBox(minimum=1, maximum=99)
        self.status = QComboBox()
        self.state = QComboBox()
        self.responsible = QComboBox()
        self.note = QLineEdit()
        self.remove = QToolButton(text="✕", toolTip=_("Odebrat (jen dosud neuložený řádek)"))
        self.remove.setVisible(edit.is_new)
        self.equipment.setMinimumWidth(190)
        self.note.setMinimumWidth(140)
        combos.fill_statuses(self.status)
        self.fill(edit.loaded)

    @property
    def widgets(self) -> tuple[QWidget, ...]:
        """Widgety v pořadí sloupců."""
        return (self.marker, self.equipment, self.purpose, self.start, self.end, self.days, self.slots,
                self.status, self.state, self.responsible, self.note, self.remove)

    def fill(self, res: Reservation) -> None:
        """Naplní řádek hodnotami z `res` (i po „Převzít jejich“ při konfliktu)."""
        combos.fill_equipment(self.equipment, self.snapshot, res.equipment_id)
        combos.fill_purposes(self.purpose, self.snapshot, res.purpose_id)
        combos.fill_states(self.state, self.snapshot, res.state_id)
        combos.fill_people(self.responsible, self.snapshot, res.responsible)
        self.start.setDate(QDate(res.start_date))
        self.end.setMinimumDate(QDate(res.start_date))
        self.end.setDate(QDate(res.end_date))
        self.slots.setValue(res.slots_used)
        self.status.setCurrentIndex(max(self.status.findData(res.status), 0))
        self.note.setText(res.note)

    def values(self) -> dict[str, Any]:
        """Hodnoty editovatelných polí řádku."""
        return {
            "equipment_id": self.equipment.currentData(),
            "purpose_id": self.purpose.currentData(),
            "start_date": self.start.date().toPython(),
            "end_date": self.end.date().toPython(),
            "slots_used": self.slots.value(),
            "status": ReservationStatus(self.status.currentData()),  # Qt vrací StrEnum jako holý str
            "state_id": self.state.currentData(),
            "responsible": self.responsible.currentData(),
            "note": self.note.text().strip(),
        }

    def candidate(self, test_id: str) -> Reservation:
        """Rezervace tak, jak by vypadala po uložení (nad posledním známým stavem z disku)."""
        return dataclasses.replace(self.edit.base, **self.values(), test_id=test_id)

    def describe(self) -> str:
        """Krátký popis řádku do hlášek: „Klima · Klimakomora #1“."""
        return " · ".join(t for t in (self.purpose.currentText(), self.equipment.currentText()) if "—" not in t) \
            or _("nový řádek")

    def refresh_marks(self) -> None:
        """Počet dní a žluté podbarvení prázdné odpovědné osoby."""
        days = (self.end.date().toPython() - self.start.date().toPython()).days + 1
        self.days.setText(_("{n} d").format(n=days))
        combos.mark_recommended(self.responsible, not self.responsible.currentData())


class ReservationTable(QWidget):
    """Mřížka řádků rezervací; `changed` = cokoli se změnilo (přepočet kontrol v dialogu)."""

    changed = Signal()

    def __init__(self, snapshot: Snapshot, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.snapshot = snapshot
        self.rows: list[ReservationRow] = []
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(4)
        self._grid.setColumnStretch(len(_HEADERS) - 2, 1)  # poznámka bere zbylou šířku
        for col, text in enumerate(_HEADERS):
            self._grid.addWidget(QLabel(f"<span style='color:{config.CARD_MUTED}'>{text}</span>"), 0, col)
        self._next_grid_row = 1

    def add(self, edit: RecordEdit) -> ReservationRow:
        """Přidá řádek pro úpravu `edit` a napojí jeho signály."""
        row = ReservationRow(edit, self.snapshot)
        for col, widget in enumerate(row.widgets):
            self._grid.addWidget(widget, self._next_grid_row, col)
        self._next_grid_row += 1
        self.rows.append(row)
        for combo in (row.equipment, row.purpose, row.status, row.state, row.responsible):
            combo.currentIndexChanged.connect(self._on_change)
        row.slots.valueChanged.connect(self._on_change)
        row.note.textChanged.connect(self._on_change)
        row.end.dateChanged.connect(self._on_change)
        row.start.dateChanged.connect(lambda value, r=row: self._on_start(r, value))
        row.remove.clicked.connect(lambda _checked=False, r=row: self.remove(r))
        row.refresh_marks()
        self.changed.emit()
        return row

    def remove(self, row: ReservationRow) -> None:
        """Odebere dosud neuložený řádek (uložené rezervace se ruší stavem „Zrušeno“)."""
        for widget in row.widgets:
            widget.setParent(None)
            widget.deleteLater()
        self.rows.remove(row)
        self.changed.emit()

    def mark(self, res_id: str) -> None:
        """Označí řádek rezervace, ze které byl dialog otevřen (dvojklik na blok)."""
        for row in self.rows:
            mine = row.edit.loaded.id == res_id
            row.marker.setText(f"<b style='color:{config.TODAY_LINE}'>▸</b>" if mine else "")
            row.marker.setToolTip(_("Blok, ze kterého byl dialog otevřen") if mine else "")

    def _on_start(self, row: ReservationRow, value: QDate) -> None:
        """Konec nesmí být před začátkem – posune se s ním."""
        row.end.setMinimumDate(value)
        self._on_change()

    def _on_change(self) -> None:
        """Přepočte značky řádků a ohlásí změnu."""
        for row in self.rows:
            row.refresh_marks()
        self.changed.emit()


def new_reservation(test_id: str, equipment_id: str, start: date, end: date, purpose_id: str = "") -> Reservation:
    """Koncept nové rezervace (verze 0) předvyplněný zařízením, termínem a případně účelem."""
    return Reservation(id=new_reservation_id(), test_id=test_id, equipment_id=equipment_id,
                       start_date=start, end_date=end, version=0, purpose_id=purpose_id)
