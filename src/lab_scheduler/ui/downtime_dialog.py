"""Nedostupnost zařízení v UI: dialog přidání / úpravy a ukládání s ošetřením konfliktu, zámku a výpadku."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from PySide6.QtCore import QDate, QObject, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from lab_scheduler import config
from lab_scheduler.i18n import _, fmt_range, pgettext, qt_date_format
from lab_scheduler.models import Downtime, EquipmentStatus, new_downtime_id
from lab_scheduler.storage import Snapshot
from lab_scheduler.ui import data_service as ds
from lab_scheduler.ui.save_errors import ask_overwrite, ask_retry, failure_text, who_when


def describe(snapshot: Snapshot, downtime: Downtime) -> str:
    """Popis do hlášek, např. „Dovolená 23.12.–01.01.2027 (8 zařízení)“."""
    kind = next((k.name for k in snapshot.downtime_kinds.items if k.id == downtime.kind_id), _("Nedostupnost"))
    count = len(downtime.equipment_ids)
    what = next((e.name for e in snapshot.equipment.items if e.id == downtime.equipment_ids[0]), "?") \
        if count == 1 else _("{n} zařízení").format(n=count)
    return f"{kind} {fmt_range(downtime.start_date, downtime.end_date)} ({what})"


@dataclass
class _Op:
    """Rozběhnuté uložení: z čeho změna vychází (None = nová) a výsledný záznam."""

    loaded: Downtime | None
    record: Downtime
    what: str
    done: Callable[[bool], None]


class DowntimeSaver(QObject):
    """Uloží nedostupnost přes `DataService`; konflikt / zámek / výpadek řeší dotazem uživatele."""

    def __init__(self, data: ds.DataService, parent: QWidget) -> None:
        super().__init__(parent)
        self._data = data
        self._parent = parent
        self._ops: dict[str, _Op] = {}
        data.saved.connect(self._on_saved)
        data.save_failed.connect(self._on_failed)

    def save(self, loaded: Downtime | None, record: Downtime, what: str, done: Callable[[bool], None]) -> None:
        """Založí (`loaded` None) nebo uloží záznam; `done(ok)` po konečném výsledku."""
        request_id = self._data.create("downtime", record) if loaded is None else self._data.save("downtime", record)
        self._ops[request_id] = _Op(loaded, record, what, done)

    def _on_saved(self, request_id: str, obj: object) -> None:
        """Uloženo (data se obnoví samy)."""
        if op := self._ops.pop(request_id, None):
            op.done(True)

    def _on_failed(self, request_id: str, kind: str, message: str, current: object) -> None:
        """Neuloženo: při konfliktu přepsat / ponechat cizí, u zámku a výpadku nabídnout opakování."""
        op = self._ops.pop(request_id, None)
        if op is None:
            return
        if kind == ds.CONFLICT:
            if ask_overwrite(self._parent, _("Nedostupnost mezitím změnil někdo jiný"), _(
                    "{what}\n\n{who} ji mezitím upravil.\n\nPřepsat vaší verzí, nebo ponechat jeho?").format(
                    what=op.what, who=who_when(current))):
                self.save(current, dataclasses.replace(op.record, version=current.version), op.what, op.done)
                return
        elif kind == ds.NOT_FOUND:
            QMessageBox.warning(self._parent, _("Neuloženo"), failure_text(kind, message, op.what))
        elif ask_retry(self._parent, _("Neuloženo"), failure_text(kind, message, op.what)):  # LOCKED, IO
            self.save(op.loaded, op.record, op.what, op.done)
            return
        op.done(False)


def confirm_delete(parent: QWidget, what: str) -> bool:
    """Potvrzení smazání nedostupnosti (nejde vrátit Ctrl+Z)."""
    return QMessageBox.question(parent, _("Smazat nedostupnost"), _("Smazat {what}?").format(what=what)) \
        == QMessageBox.StandardButton.Yes


class DowntimeDialog(QDialog):
    """Přidání / úprava nedostupnosti: druh, od–do, zaškrtnutá zařízení, poznámka; u úpravy i Smazat."""

    def __init__(self, data: ds.DataService, snapshot: Snapshot, downtime: Downtime | None,
                 equipment_ids: list[str], start: date, end: date, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._snapshot = snapshot
        self._loaded = downtime
        self._saver = DowntimeSaver(data, self)
        self.setWindowTitle(_("Upravit nedostupnost") if downtime else _("Nová nedostupnost"))
        self.resize(420, 520)
        if downtime:
            equipment_ids, start, end = downtime.equipment_ids, downtime.start_date, downtime.end_date

        self.kind = QComboBox()
        current_kind = downtime.kind_id if downtime else ""
        for k in snapshot.downtime_kinds.items:
            if k.active or k.id == current_kind:
                self.kind.addItem(k.name, k.id)
        if current_kind:
            if self.kind.findData(current_kind) < 0:  # druh zmizel ze seznamu – zachovat, ne tiše změnit
                self.kind.addItem(_("? (neznámý druh)"), current_kind)
            self.kind.setCurrentIndex(self.kind.findData(current_kind))
        self.start = _date_edit(start)
        self.end = _date_edit(end)
        self.note = QLineEdit(downtime.note if downtime else "")
        self.note.setPlaceholderText(_("např. Celozávodní dovolená, kalibrace čidel …"))

        self.equipment = QListWidget()
        chosen = set(equipment_ids)
        for eq in snapshot.equipment.items:
            if eq.status is EquipmentStatus.RETIRED and eq.id not in chosen:
                continue
            item = QListWidgetItem(eq.name)
            item.setData(Qt.ItemDataRole.UserRole, eq.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if eq.id in chosen else Qt.CheckState.Unchecked)
            self.equipment.addItem(item)
        all_btn, none_btn = QPushButton(_("Vybrat vše")), QPushButton(_("Zrušit výběr"))
        all_btn.clicked.connect(lambda: self._check_all(True))
        none_btn.clicked.connect(lambda: self._check_all(False))

        form = QFormLayout()
        form.addRow(_("Druh"), self.kind)
        form.addRow(_("Od"), self.start)
        form.addRow(_("Do (včetně)"), self.end)
        form.addRow(_("Poznámka"), self.note)
        picks = QHBoxLayout()
        picks.addWidget(all_btn)
        picks.addWidget(none_btn)
        picks.addStretch(1)

        self.errors_label = QLabel()
        self.errors_label.setStyleSheet(f"color: {config.OVERLOAD_TEXT};")
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText(_("Uložit"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(pgettext("tlačítko", "Zrušit"))
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)
        if downtime:
            delete = self.buttons.addButton(_("Smazat"), QDialogButtonBox.ButtonRole.DestructiveRole)
            delete.clicked.connect(self._delete)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(QLabel(_("Zařízení")))
        layout.addWidget(self.equipment, 1)
        layout.addLayout(picks)
        layout.addWidget(self.errors_label)
        layout.addWidget(self.buttons)
        for signal in (self.start.dateChanged, self.end.dateChanged, self.equipment.itemChanged,
                       self.kind.currentIndexChanged):
            signal.connect(self._refresh)
        self._refresh()

    def _check_all(self, checked: bool) -> None:
        """Zaškrtne / odškrtne všechna zařízení."""
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for i in range(self.equipment.count()):
            self.equipment.item(i).setCheckState(state)

    def _checked_ids(self) -> list[str]:
        """Id zaškrtnutých zařízení v pořadí seznamu."""
        items = (self.equipment.item(i) for i in range(self.equipment.count()))
        return [it.data(Qt.ItemDataRole.UserRole) for it in items if it.checkState() == Qt.CheckState.Checked]

    def _errors(self) -> list[str]:
        """Chyby vyplnění (hranice systému – uživatelský vstup)."""
        errors = []
        if self.kind.currentData() is None:
            errors.append(_("Nejdřív založte druh nedostupnosti v Nastavení."))
        if self.end.date() < self.start.date():
            errors.append(_("Konec je před začátkem."))
        if not self._checked_ids():
            errors.append(_("Vyberte aspoň jedno zařízení."))
        return errors

    def _refresh(self) -> None:
        """Zobrazí chyby a povolí Uložit jen bez chyb."""
        errors = self._errors()
        self.errors_label.setText("\n".join(errors))
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(not errors)

    def _candidate(self) -> Downtime:
        """Záznam podle aktuálního obsahu dialogu (nový nebo upravený)."""
        values = dict(equipment_ids=self._checked_ids(), start_date=self.start.date().toPython(),
                      end_date=self.end.date().toPython(), kind_id=self.kind.currentData(),
                      note=self.note.text().strip())
        if self._loaded:
            return dataclasses.replace(self._loaded, **values)
        return Downtime(id=new_downtime_id(), **values)

    def _save(self) -> None:
        """Odešle uložení; dialog se zavře až po úspěchu."""
        self._send(self._candidate())

    def _delete(self) -> None:
        """Smazání (příznak `cancelled`) po potvrzení."""
        what = describe(self._snapshot, self._loaded)
        if confirm_delete(self, what):
            self._send(dataclasses.replace(self._loaded, cancelled=True))

    def _send(self, record: Downtime) -> None:
        """Uloží záznam; během ukládání jsou tlačítka zablokovaná."""
        self.buttons.setEnabled(False)
        self._saver.save(self._loaded, record, describe(self._snapshot, record), self._finished)

    def _finished(self, ok: bool) -> None:
        """Výsledek uložení: úspěch zavře dialog, jinak zůstane otevřený k opravě."""
        self.buttons.setEnabled(True)
        if ok:
            self.accept()


def _date_edit(value: date) -> QDateEdit:
    """Pole data s rozbalovacím kalendářem ve formátu podle jazyka."""
    edit = QDateEdit(QDate(value.year, value.month, value.day))
    edit.setCalendarPopup(True)
    edit.setDisplayFormat(qt_date_format())
    return edit
