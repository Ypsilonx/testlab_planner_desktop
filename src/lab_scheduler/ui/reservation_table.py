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
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QToolButton,
    QWidget,
)

from lab_scheduler import config
from lab_scheduler.day_schedule import fmt_time
from lab_scheduler.editing import RecordEdit
from lab_scheduler.i18n import _, qt_date_format
from lab_scheduler.models import MINUTES_PER_DAY, Reservation, ReservationStatus, TimeRange, new_reservation_id
from lab_scheduler.storage import Snapshot
from lab_scheduler.ui import combos

# Záhlaví sloupců (první = značka řádku otevřeného z Ganttu, poslední = odebrání nového řádku)
_HEADERS = ("", _("Zařízení") + " *", _("Účel") + " *", _("Od") + " *", _("Do") + " *", "", _("Čas"), _("Sloty"),
            _("Stav"), _("Stav provozu"), _("Odpovědná osoba"), _("Poznámka"), "")


class TimeSpanEdit(QWidget):
    """Čas od–do po krocích mřížky rozvrhu dne; „—“ v poli Od = bez času (nerozvrženo)."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        step = config.DAY_VIEW.step_min
        self.start = QComboBox()
        self.end = QComboBox()
        for combo in (self.start, self.end):
            # šířka ručně: styl Windows 11 přidává okraje, se kterými výpočet obsahu nepočítá → „09:(“
            combo.setMinimumWidth(combo.fontMetrics().horizontalAdvance("00:00") + config.TIME_COMBO_PADDING)
        self.start.addItem("—", None)
        for minutes in range(0, MINUTES_PER_DAY, step):
            self.start.addItem(fmt_time(minutes), minutes)
        for minutes in range(step, MINUTES_PER_DAY + 1, step):
            self.end.addItem(fmt_time(minutes), minutes)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.start)
        layout.addWidget(QLabel("–"))
        layout.addWidget(self.end)
        self.start.currentIndexChanged.connect(self._on_start)
        self.end.currentIndexChanged.connect(self._on_end)

    def value(self) -> TimeRange | None:
        """Zvolený úsek; None = bez času."""
        start = self.start.currentData()
        return None if start is None else TimeRange(start, self.end.currentData())

    def set_value(self, span: TimeRange | None) -> None:
        """Nastaví úsek (None = „—“) bez ohlášení změny."""
        for combo in (self.start, self.end):
            combo.blockSignals(True)
        if span is None:
            self.start.setCurrentIndex(0)
        else:
            _choose(self.start, span.start)
        _choose(self.end, span.end if span else config.DAY_VIEW.focus_start * 60 + config.DAY_VIEW.default_min)
        self.end.setEnabled(span is not None)
        for combo in (self.start, self.end):
            combo.blockSignals(False)

    def _on_start(self) -> None:
        """Konec musí být po začátku – jinak se posune na začátek + výchozí délku."""
        start = self.start.currentData()
        self.end.setEnabled(start is not None)
        if start is not None and self.end.currentData() <= start:
            _choose(self.end, min(start + config.DAY_VIEW.default_min, MINUTES_PER_DAY))  # ohlásí změnu sám
            return
        self.changed.emit()

    def _on_end(self) -> None:
        """Začátek musí být před koncem – jinak se posune o krok před konec."""
        start, end = self.start.currentData(), self.end.currentData()
        if start is not None and start >= end:
            _choose(self.start, max(end - config.DAY_VIEW.step_min, 0))
            return
        self.changed.emit()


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
        self.time = TimeSpanEdit()
        self.time_touched = False  # čas změnil uživatel – jinak se drží rozvrh z disku (viz `_day_times`)
        self.time.changed.connect(self._on_time_changed)
        self.time.setToolTip(_("Čas v rozvrhu dne – jen u zařízení „Po hodinách“ a jednodenní rezervace; "
                               "„—“ = bez času. Vícedenní rezervaci rozvrhněte v rozvrhu dne."))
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
        return (self.marker, self.equipment, self.purpose, self.start, self.end, self.days, self.time, self.slots,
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
        self.time_touched = False
        self.time.set_value(res.day_times.get(res.start_date) if res.start_date == res.end_date else None)

    def _on_time_changed(self) -> None:
        """Uživatel změnil čas v řádku – od teď platí čas z formuláře."""
        self.time_touched = True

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
            "day_times": self._day_times(),
        }

    def _times_editable(self) -> bool:
        """Čas jde zadat: hodinové zařízení a jednodenní rezervace."""
        eq_id = self.equipment.currentData()
        hourly = any(e.id == eq_id and e.hourly for e in self.snapshot.equipment.items)
        return hourly and self.start.date() == self.end.date()

    def _day_times(self) -> dict:
        """Rozvrh rezervace po úpravě: u editovatelného řádku čas z formuláře, jinak beze změny
        (vícedenní rozvrh se mění v rozvrhu dne; dny mimo nový termín ořízne model). Dokud uživatel čas
        nezměnil, platí rozvrh z disku – zkrácení vícedenní rezervace na jeden den tak čas toho dne zachová."""
        if not self._times_editable() or not self.time_touched:
            return dict(self.edit.base.day_times)
        day = self.start.date().toPython()
        span = self.time.value()
        return {day: span} if span else {}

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
        editable = self._times_editable()
        self.time.setEnabled(editable)
        if not self.time_touched:  # ukázat čas, který se opravdu uloží (po změně dnů / zařízení)
            day = self.start.date().toPython()
            self.time.set_value(self.edit.base.day_times.get(day) if editable else None)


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
        row.time.changed.connect(self._on_change)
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


def _choose(combo: QComboBox, minutes: int) -> None:
    """Vybere v poli času `minutes`; čas mimo mřížku (ruční úprava JSON, změněný krok) do seznamu doplní,
    aby se při uložení neztratil."""
    index = combo.findData(minutes)
    if index < 0:
        index = next((i for i in range(combo.count())
                      if combo.itemData(i) is not None and combo.itemData(i) > minutes), combo.count())
        combo.insertItem(index, fmt_time(minutes), minutes)
    combo.setCurrentIndex(index)


def new_reservation(test_id: str, equipment_id: str, start: date, end: date, purpose_id: str = "",
                    day_times: dict[date, TimeRange] | None = None) -> Reservation:
    """Koncept nové rezervace (verze 0) předvyplněný zařízením, termínem, případně účelem a časem (rozvrh dne)."""
    return Reservation(id=new_reservation_id(), test_id=test_id, equipment_id=equipment_id,
                       start_date=start, end_date=end, version=0, purpose_id=purpose_id,
                       day_times=dict(day_times or {}))
