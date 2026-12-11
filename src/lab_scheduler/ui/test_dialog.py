"""DOČASNĚ NENAPOJENO: psáno pro schéma před rozdělením na test + rezervace; task A3 ho přepíše
(dialog testu s tabulkou rezervací). Nemazat – rozvržení a logika ukládání se převezmou.

Dialog testu – založení nového i úprava existujícího.

Ukládá přes `DataService` (vlákno) a čeká na výsledek signálem; okno mezitím nezamrzne.
U úpravy se ukládají jen pole, která uživatel změnil. Když test mezitím upravil někdo jiný,
změny se sloučí (`editing.merge_onto`) a uživatel rozhoduje jen o kolizích stejného pole.
"""

from __future__ import annotations

import dataclasses
from datetime import date
from html import escape
from typing import Any

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from lab_scheduler import config
from lab_scheduler.capacity import conflict_days
from lab_scheduler.editing import changed_fields, merge_onto, validate
from lab_scheduler.models import (
    FIELD_LABELS,
    RECOMMENDED_FIELDS,
    REQUIRED_FIELDS,
    Comment,
    Equipment,
    EquipmentStatus,
    Reservation,
    ReservationStatus,
    new_reservation_id,
    now_local,
)
from lab_scheduler.storage import Snapshot
from lab_scheduler.ui import data_service as ds
from lab_scheduler.ui.block_style import STATUS_LABELS

_TEXT_FIELDS = ("responsible", "order_number", "samples", "procedure")  # jednořádková textová pole
_EQUIPMENT_MARK = {
    EquipmentStatus.MAINTENANCE: " – údržba",
    EquipmentStatus.BROKEN: " – porucha",
    EquipmentStatus.RETIRED: " – vyřazeno",
}


class TestDialog(QDialog):
    """Formulář testu; `is_new=True` založí `res` jako nový test (předvyplněný koncept)."""

    __test__ = False  # pytest: není to testovací třída

    def __init__(self, data: ds.DataService, snapshot: Snapshot, res: Reservation, is_new: bool,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._data = data
        self._snapshot = snapshot
        self._is_new = is_new
        self._loaded = res  # stav, ze kterého formulář vychází (základ pro „co jsem změnil“)
        self._base = res  # poslední známý stav z disku (nese verzi pro uložení)
        self._pending: str | None = None  # request_id rozběhnutého uložení
        self._comment_request: str | None = None
        self._equipment = {e.id: e for e in snapshot.equipment.items}

        self.setWindowTitle("Nový test" if is_new else f"Test – {res.title}")
        self.setMinimumWidth(560)
        self._build()
        self._fill(res)
        data.saved.connect(self._on_saved)
        data.save_failed.connect(self._on_save_failed)
        self._refresh_checks()
        self.adjustSize()  # skrytá sekce komentářů (nový test) nesmí nechat prázdné místo

    # --- stavba formuláře --------------------------------------------------

    def _build(self) -> None:
        """Vytvoří pole formuláře; povinná mají v popisku hvězdičku."""
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self.title = QLineEdit()
        self.project = QComboBox()
        self.equipment = QComboBox()
        self.start = QDateEdit(calendarPopup=True, displayFormat="dd.MM.yyyy")
        self.end = QDateEdit(calendarPopup=True, displayFormat="dd.MM.yyyy")
        self.slots = QSpinBox(minimum=1, maximum=99)
        self.status = QComboBox()
        for status, label in STATUS_LABELS.items():
            self.status.addItem(label, status)
        self.state = QComboBox()
        self.state.addItem("— bez stavu —", "")
        for s in self._snapshot.test_states.items:
            self.state.addItem(f"{s.icon} {s.name}", s.id)
        self.texts = {name: QLineEdit() for name in _TEXT_FIELDS}
        self.folder = QLineEdit()
        self.note = QPlainTextEdit()
        self.note.setFixedHeight(60)

        dates = QHBoxLayout()
        dates.addWidget(self.start)
        dates.addWidget(QLabel("do"))
        dates.addWidget(self.end)
        self.days_label = QLabel()
        dates.addWidget(self.days_label, 1)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder, 1)
        browse = QPushButton("…")
        browse.setToolTip("Vybrat složku")
        browse.setFixedWidth(30)
        browse.clicked.connect(self._browse_folder)
        folder_row.addWidget(browse)

        def label(name: str) -> str:
            return FIELD_LABELS[name] + (" *" if name in REQUIRED_FIELDS else "")

        form.addRow(label("title"), self.title)
        form.addRow(label("project_id"), self.project)
        form.addRow(label("equipment_id"), self.equipment)
        form.addRow("Termín *", dates)
        form.addRow(label("slots_used"), self.slots)
        form.addRow(label("status"), self.status)
        form.addRow(label("state_id"), self.state)
        form.addRow(label("responsible"), self.texts["responsible"])
        form.addRow(label("data_folder"), folder_row)
        for name in ("order_number", "samples", "procedure"):
            form.addRow(label(name), self.texts[name])
        form.addRow(label("note"), self.note)

        self.capacity_label = QLabel(wordWrap=True)
        self.capacity_label.setStyleSheet(f"color: {config.CARD_WARN};")
        self.errors_label = QLabel(wordWrap=True)
        self.errors_label.setStyleSheet(f"color: {config.OVERLOAD_TEXT};")
        self.progress_label = QLabel()

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText("Uložit")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Zavřít")
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.capacity_label)
        layout.addWidget(self._build_comments())
        layout.addWidget(self.errors_label)
        bottom = QHBoxLayout()
        bottom.addWidget(self.progress_label, 1)
        bottom.addWidget(self.buttons)
        layout.addLayout(bottom)

        for widget in (self.title, self.folder, *self.texts.values()):
            widget.textChanged.connect(self._refresh_checks)
        for combo in (self.project, self.equipment, self.status, self.state):
            combo.currentIndexChanged.connect(self._refresh_checks)
        self.slots.valueChanged.connect(self._refresh_checks)
        self.start.dateChanged.connect(self._on_start_changed)
        self.end.dateChanged.connect(self._refresh_checks)
        self.note.textChanged.connect(self._refresh_checks)

    def _build_comments(self) -> QWidget:
        """Komentáře: historie + přidání nového (ukládá se hned, nezávisle na tlačítku Uložit)."""
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.addWidget(QLabel("<b>Komentáře</b>"))
        self.comments_view = QTextBrowser()
        self.comments_view.setFixedHeight(90)
        layout.addWidget(self.comments_view)
        row = QHBoxLayout()
        self.comment_edit = QLineEdit(placeholderText="Nový komentář…")
        self.comment_button = QPushButton("Přidat")
        self.comment_button.clicked.connect(self._add_comment)
        self.comment_edit.returnPressed.connect(self._add_comment)
        row.addWidget(self.comment_edit, 1)
        row.addWidget(self.comment_button)
        layout.addLayout(row)
        box.setVisible(not self._is_new)  # komentář k testu, který ještě neexistuje, nemá kam
        return box

    # --- naplnění a čtení --------------------------------------------------

    def _fill(self, res: Reservation) -> None:
        """Naplní formulář hodnotami z `res`."""
        self._fill_projects(res.project_id)
        self._fill_equipment(res.equipment_id)
        self.title.setText(res.title)
        self.start.setDate(QDate(res.start_date))
        self.end.setMinimumDate(QDate(res.start_date))
        self.end.setDate(QDate(res.end_date))
        self.slots.setValue(res.slots_used)
        self.status.setCurrentIndex(max(self.status.findData(res.status), 0))
        self.state.setCurrentIndex(max(self.state.findData(res.state_id), 0))
        for name, edit in self.texts.items():
            edit.setText(getattr(res, name))
        self.folder.setText(res.data_folder)
        self.note.setPlainText(res.note)
        self._show_comments(res)

    def _fill_projects(self, current: str) -> None:
        """Aktivní projekty s barevnou ikonou; neaktivní jen pokud ho test už používá."""
        self.project.clear()
        self.project.addItem("— vyberte —", "")
        for p in self._snapshot.projects.items:
            if p.active or p.id == current:
                pixmap = QPixmap(12, 12)
                pixmap.fill(QColor(p.color))
                self.project.addItem(QIcon(pixmap), p.name + ("" if p.active else " (neaktivní)"), p.id)
        self.project.setCurrentIndex(max(self.project.findData(current), 0))

    def _fill_equipment(self, current: str) -> None:
        """Zařízení v pořadí z konfigurace; vyřazená jen pokud je test už používá."""
        self.equipment.clear()
        self.equipment.addItem("— vyberte —", "")
        for e in self._snapshot.equipment.items:
            if e.status is not EquipmentStatus.RETIRED or e.id == current:
                self.equipment.addItem(f"{e.name} ({e.capacity}){_EQUIPMENT_MARK.get(e.status, '')}", e.id)
        self.equipment.setCurrentIndex(max(self.equipment.findData(current), 0))

    def _show_comments(self, res: Reservation) -> None:
        """Vypíše komentáře od nejnovějšího."""
        self.comments_view.setHtml("<br>".join(
            f"<span style='color:{config.CARD_MUTED}'>{c.time:%d.%m.%Y %H:%M} · {escape(c.author)}</span>"
            f"<br>{escape(c.text)}"
            for c in reversed(res.comments)
        ) or f"<span style='color:{config.CARD_MUTED}'>Zatím bez komentářů.</span>")

    def _form_values(self) -> dict[str, Any]:
        """Hodnoty editovatelných polí z formuláře (texty oříznuté)."""
        values: dict[str, Any] = {
            "title": self.title.text().strip(),
            "project_id": self.project.currentData(),
            "equipment_id": self.equipment.currentData(),
            "start_date": self.start.date().toPython(),
            "end_date": self.end.date().toPython(),
            "slots_used": self.slots.value(),
            "status": self.status.currentData(),
            "state_id": self.state.currentData(),
            "data_folder": self.folder.text().strip(),
            "note": self.note.toPlainText().strip(),
        }
        values.update({name: edit.text().strip() for name, edit in self.texts.items()})
        return values

    def _candidate(self) -> Reservation:
        """Test tak, jak by vypadal po uložení formuláře (nad posledním známým stavem)."""
        return dataclasses.replace(self._base, **self._form_values())

    # --- průběžné kontroly -------------------------------------------------

    def _on_start_changed(self, value: QDate) -> None:
        """Konec nesmí být před začátkem – posune se s ním."""
        self.end.setMinimumDate(value)
        self._refresh_checks()

    def _refresh_checks(self) -> None:
        """Povinná pole (blokují uložení), doporučená (žlutě) a varování o kapacitě."""
        res = self._candidate()
        equipment: Equipment | None = self._equipment.get(res.equipment_id)
        errors = validate(res, equipment.capacity if equipment else None)
        self.errors_label.setText("<br>".join(errors))
        self.errors_label.setVisible(bool(errors))
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(not errors and self._pending is None)

        days = (res.end_date - res.start_date).days + 1
        self.days_label.setText(f"{days} d")
        for name in RECOMMENDED_FIELDS:
            widget = self.folder if name == "data_folder" else self.texts[name]
            empty = not widget.text().strip()
            widget.setStyleSheet(f"background: {config.RECOMMENDED_EMPTY_BG};" if empty else "")
            widget.setToolTip("Doporučené pole – vyplňte, pokud to jde" if empty else "")

        warning = ""
        if equipment and res.status is not ReservationStatus.CANCELLED:
            others = [r for r in self._snapshot.reservations.values() if r.equipment_id == equipment.id]
            over = sorted(conflict_days(res, others, equipment.capacity))
            if over:
                shown = ", ".join(f"{d:%d.%m.}" for d in over[:8]) + (" …" if len(over) > 8 else "")
                warning = f"⚠ Překročí kapacitu zařízení ({equipment.capacity}) ve dnech: {shown}"
            if equipment.status in (EquipmentStatus.BROKEN, EquipmentStatus.MAINTENANCE):
                warning += ("<br>" if warning else "") + f"⚠ Zařízení je v režimu{_EQUIPMENT_MARK[equipment.status][2:]}."
        self.capacity_label.setText(warning)
        self.capacity_label.setVisible(bool(warning))

    def _browse_folder(self) -> None:
        """Výběr složky s daty v Průzkumníku."""
        path = QFileDialog.getExistingDirectory(self, "Složka s daty testu", self.folder.text())
        if path:
            self.folder.setText(path.replace("/", "\\"))

    # --- ukládání ----------------------------------------------------------

    def _save(self) -> None:
        """Odešle test k uložení: nový celý, existující jen změněná pole."""
        candidate = self._candidate()
        if self._is_new:
            self._send(self._data.create(candidate))
            return
        mine = changed_fields(self._loaded, candidate)
        if not mine:
            self.accept()
            return
        self._send(self._data.save(dataclasses.replace(self._base, **mine)))

    def _send(self, request_id: str) -> None:
        """Zablokuje tlačítka a čeká na výsledek s `request_id`."""
        self._pending = request_id
        self.progress_label.setText("Ukládám…")
        self.buttons.setEnabled(False)

    def _done_waiting(self, message: str = "") -> None:
        """Uložení skončilo bez zavření dialogu."""
        self._pending = None
        self.progress_label.setText(message)
        self.buttons.setEnabled(True)
        self._refresh_checks()

    def _on_saved(self, request_id: str, obj: object) -> None:
        """Uložení (nebo komentář) prošlo."""
        if request_id == self._comment_request:
            self._comment_request = None
            self._base = obj  # nová verze s komentářem; rozepsané změny polí zůstávají
            self._show_comments(obj)
            self.comment_edit.clear()
            self.comment_button.setEnabled(True)
        elif request_id == self._pending:
            self._pending = None
            self.accept()

    def _on_save_failed(self, request_id: str, kind: str, message: str, current: object) -> None:
        """Uložení selhalo – podle druhu chyby sloučit, zeptat se nebo jen oznámit."""
        if request_id == self._comment_request:
            self._comment_request = None
            self.comment_button.setEnabled(True)
            QMessageBox.warning(self, "Komentář neuložen", message)
            return
        if request_id != self._pending:
            return
        if kind == ds.CONFLICT:
            self._resolve_conflict(current)
        elif kind == ds.NOT_FOUND:
            QMessageBox.warning(self, "Test neexistuje", message)
            self.reject()
        else:  # LOCKED, IO – zkusit znovu později, rozepsané změny zůstávají
            self._done_waiting()
            QMessageBox.warning(self, "Neuloženo", f"{message}\n\nZměny zůstaly ve formuláři, zkuste uložit znovu.")

    def _resolve_conflict(self, current: Reservation) -> None:
        """Test mezitím změnil někdo jiný: bez kolize sloučit a uložit, při kolizi se zeptat."""
        mine = changed_fields(self._loaded, self._candidate())
        merged, collisions = merge_onto(current, self._loaded, mine)
        self._base = current
        if not collisions:
            self.progress_label.setText(f"Slučuji se změnou od {current.updated_by}…")
            self._pending = self._data.save(merged)
            return
        lines = "".join(
            f"<li><b>{FIELD_LABELS[n]}</b>: {escape(_display(n, getattr(current, n), self._snapshot))}"
            f" → vaše: {escape(_display(n, mine.get(n, getattr(merged, n)), self._snapshot))}</li>"
            for n in collisions
        )
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Test mezitím změnil někdo jiný")
        box.setText(f"{escape(current.updated_by or 'Jiný uživatel')} změnil stejná pole:<ul>{lines}</ul>"
                    "Ostatní změny se sloučí automaticky.")
        keep = box.addButton("Uložit moje", QMessageBox.ButtonRole.AcceptRole)
        theirs = box.addButton("Převzít jejich", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Zpět k úpravám", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is keep:
            self.progress_label.setText("Ukládám…")
            self._pending = self._data.save(merged)
        elif box.clickedButton() is theirs:
            self._loaded = current
            self._fill(current)
            self._done_waiting(f"Načtena verze od {current.updated_by}.")
        else:
            self._done_waiting()

    def _add_comment(self) -> None:
        """Přidá komentář slučitelně (`update`) – nekoliduje s cizími změnami ani s rozepsaným formulářem."""
        text = self.comment_edit.text().strip()
        if not text or self._comment_request:
            return
        comment = Comment(self._data.storage.user, now_local(), text)
        self._comment_request = self._data.update(self._base.id, lambda r: r.comments.append(comment))
        self.comment_button.setEnabled(False)

    def done(self, result: int) -> None:
        """Po zavření dialogu už výsledky ukládání neposlouchat."""
        self._data.saved.disconnect(self._on_saved)
        self._data.save_failed.disconnect(self._on_save_failed)
        super().done(result)

    def reject(self) -> None:
        """Zavření: rozepsané změny jen po potvrzení."""
        if self._pending:
            return  # ukládá se – počkat na výsledek
        dirty = self._is_new and bool(self.title.text().strip()) or (
            not self._is_new and changed_fields(self._loaded, self._candidate())
        )
        if dirty and QMessageBox.question(self, "Zahodit změny?", "Formulář obsahuje neuložené změny. Zahodit je?") \
                != QMessageBox.StandardButton.Yes:
            return
        super().reject()


def _display(name: str, value: Any, snapshot: Snapshot) -> str:
    """Hodnota pole pro člověka (jména místo id, datum, popisek stavu)."""
    if isinstance(value, date):
        return f"{value:%d.%m.%Y}"
    if isinstance(value, ReservationStatus):
        return STATUS_LABELS[value]
    lookup = {"project_id": snapshot.projects.items, "equipment_id": snapshot.equipment.items,
              "state_id": snapshot.test_states.items}.get(name)
    if lookup is not None:
        return next((i.name for i in lookup if i.id == value), value or "—")
    return str(value) if value not in ("", None) else "—"


def new_draft(equipment_id: str, start: date, end: date) -> Reservation:
    """Koncept nového testu předvyplněný z místa v Ganttu (nebo prázdný z `Ctrl+N`)."""
    return Reservation(id=new_reservation_id(), equipment_id=equipment_id, title="",
                       start_date=start, end_date=end, version=0)
