"""Dialog testu: nahoře společné údaje testu, pod nimi tabulka jeho rezervací zařízení.

Ukládá přes `DataService` (vlákno) a čeká na výsledky signálem; okno mezitím nezamrzne.
Pořadí zápisu: nejdřív test, potom rezervace (rezervace nesmí odkazovat na neexistující test).
Ukládají se jen záznamy a pole, která uživatel změnil. Když záznam mezitím upravil někdo jiný,
změny se sloučí (`editing.merge_onto`) a uživatel rozhoduje jen o kolizích stejného pole.
Selže-li část zápisů, dialog zůstane otevřený; další „Uložit“ pošle jen to, co ještě chybí.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from datetime import date, timedelta
from html import escape
from typing import Any

from PySide6.QtWidgets import (
    QComboBox,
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
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from lab_scheduler import config, undo
from lab_scheduler.capacity import conflict_days
from lab_scheduler.day_schedule import time_conflict_days
from lab_scheduler.downtime import overlap_text, overlapping
from lab_scheduler.editing import RecordEdit, merge_onto, validate_reservation, validate_test
from lab_scheduler.i18n import _, fmt_date
from lab_scheduler.models import (
    RESERVATION_FIELD_LABELS,
    TEST_FIELD_LABELS,
    TEST_RECOMMENDED,
    TEST_REQUIRED,
    Comment,
    EquipmentStatus,
    Reservation,
    ReservationStatus,
    Test,
    TimeRange,
    new_test_id,
    now_local,
)
from lab_scheduler.storage import Snapshot
from lab_scheduler.ui import combos
from lab_scheduler.ui import data_service as ds
from lab_scheduler.ui.block_style import STATUS_LABELS
from lab_scheduler.ui.reservation_table import ReservationRow, ReservationTable, new_reservation
from lab_scheduler.ui.save_errors import failure_text, who_when

_TEST_TEXTS = ("order_number", "samples", "procedure")  # jednořádková textová pole testu
_PEOPLE_FIELDS = ("requester", "processor")


@dataclass
class _Op:
    """Rozběhnutý zápis jednoho záznamu."""

    edit: RecordEdit
    row: ReservationRow | None  # None = test


class TestDialog(QDialog):
    """Formulář testu a jeho rezervací; vytváří se funkcemi `edit_dialog`, `new_test_dialog`, `add_to_test_dialog`."""

    __test__ = False  # pytest: není to testovací třída

    def __init__(self, data: ds.DataService, snapshot: Snapshot, test: RecordEdit, reservations: list[RecordEdit],
                 focus_res_id: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._data = data
        self._snapshot = snapshot
        self._test = test
        self._ops: dict[str, _Op] = {}  # request_id → rozběhnutý zápis
        self.history: list[undo.RecordChange] = []  # co se uložilo – hlavní okno z toho udělá položku Zpět
        self._phase = ""  # "test" = čeká se na test, "reservations" = na rezervace
        self._failures: list[str] = []
        self._resolving = 0  # otevřené otázky na kolizi (vnořená smyčka událostí – mezitím doběhnou jiné zápisy)
        self._comment_request: str | None = None
        self._equipment = {e.id: e for e in snapshot.equipment.items}

        self.setWindowTitle(_("Nový test") if test.is_new else _("Test – {title}").format(title=test.loaded.title))
        self.setMinimumWidth(1150)
        self.setStyleSheet(combos.RECOMMENDED_STYLE)
        self._build()
        self._fill_test(test.loaded)
        for edit in reservations:
            self.table.add(edit)
        self.table.mark(focus_res_id)
        self.table.changed.connect(self._refresh_checks)
        data.saved.connect(self._on_saved)
        data.save_failed.connect(self._on_save_failed)
        self._refresh_checks()
        self.adjustSize()  # skrytá sekce komentářů (nový test) nesmí nechat prázdné místo

    # --- stavba formuláře --------------------------------------------------

    def _build(self) -> None:
        """Vytvoří pole testu, tabulku rezervací, komentáře a tlačítka."""
        self.title = QLineEdit()
        self.project = QComboBox()
        self.people = {name: QComboBox() for name in _PEOPLE_FIELDS}
        self.texts = {name: QLineEdit() for name in _TEST_TEXTS}
        self.folder = QLineEdit()
        self.note = QPlainTextEdit()
        self.note.setFixedHeight(48)

        def label(name: str) -> str:
            return TEST_FIELD_LABELS[name] + (" *" if name in TEST_REQUIRED else "")

        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder, 1)
        browse = QPushButton("…", toolTip=_("Vybrat složku"))
        browse.setFixedWidth(30)
        browse.clicked.connect(self._browse_folder)
        folder_row.addWidget(browse)

        left, right = QFormLayout(), QFormLayout()
        left.addRow(label("title"), self.title)
        left.addRow(label("project_id"), self.project)
        left.addRow(label("requester"), self.people["requester"])
        left.addRow(label("processor"), self.people["processor"])
        for name in _TEST_TEXTS:
            right.addRow(label(name), self.texts[name])
        right.addRow(label("data_folder"), folder_row)
        columns = QHBoxLayout()
        columns.addLayout(left, 1)
        columns.addSpacing(16)
        columns.addLayout(right, 1)
        note_form = QFormLayout()
        note_form.addRow(label("note"), self.note)

        self.table = ReservationTable(self._snapshot)
        add = QPushButton(_("+ Přidat zařízení"))
        add.clicked.connect(self._add_row)
        table_head = QHBoxLayout()
        table_head.addWidget(QLabel("<b>" + _("Rezervace zařízení") + "</b>"))
        table_head.addStretch(1)
        table_head.addWidget(add)

        self.capacity_label = QLabel(wordWrap=True)
        self.capacity_label.setStyleSheet(f"color: {config.CARD_WARN};")
        self.errors_label = QLabel(wordWrap=True)
        self.errors_label.setStyleSheet(f"color: {config.OVERLOAD_TEXT};")
        self.progress_label = QLabel(wordWrap=True)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText(_("Uložit"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(_("Zavřít"))
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(columns)
        layout.addLayout(note_form)
        layout.addSpacing(6)
        layout.addLayout(table_head)
        layout.addWidget(self.table)
        layout.addWidget(self.capacity_label)
        layout.addWidget(self._build_comments())
        layout.addWidget(self.errors_label)
        bottom = QHBoxLayout()
        bottom.addWidget(self.progress_label, 1)
        bottom.addWidget(self.buttons)
        layout.addLayout(bottom)

        for widget in (self.title, self.folder, *self.texts.values()):
            widget.textChanged.connect(self._refresh_checks)
        for combo in (self.project, *self.people.values()):
            combo.currentIndexChanged.connect(self._refresh_checks)
        self.note.textChanged.connect(self._refresh_checks)

    def _build_comments(self) -> QWidget:
        """Komentáře k testu: historie + přidání nového (ukládá se hned, nezávisle na tlačítku Uložit)."""
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.addWidget(QLabel("<b>" + _("Komentáře") + "</b>"))
        self.comments_view = QTextBrowser()
        self.comments_view.setFixedHeight(80)
        layout.addWidget(self.comments_view)
        row = QHBoxLayout()
        self.comment_edit = QLineEdit(placeholderText=_("Nový komentář…"))
        self.comment_button = QPushButton(_("Přidat"))
        self.comment_button.clicked.connect(self._add_comment)
        self.comment_edit.returnPressed.connect(self._add_comment)
        row.addWidget(self.comment_edit, 1)
        row.addWidget(self.comment_button)
        layout.addLayout(row)
        box.setVisible(not self._test.is_new)  # komentář k testu, který ještě neexistuje, nemá kam
        self._comments_box = box
        return box

    # --- naplnění a čtení --------------------------------------------------

    def _fill_test(self, test: Test) -> None:
        """Naplní pole testu hodnotami z `test`."""
        combos.fill_projects(self.project, self._snapshot, test.project_id)
        for name, combo in self.people.items():
            combos.fill_people(combo, self._snapshot, getattr(test, name))
        self.title.setText(test.title)
        for name, edit in self.texts.items():
            edit.setText(getattr(test, name))
        self.folder.setText(test.data_folder)
        self.note.setPlainText(test.note)
        self._show_comments(test)

    def _show_comments(self, test: Test) -> None:
        """Vypíše komentáře od nejnovějšího."""
        self.comments_view.setHtml("<br>".join(
            f"<span style='color:{config.CARD_MUTED}'>{fmt_date(c.time)} {c.time:%H:%M} · {escape(c.author)}</span>"
            f"<br>{escape(c.text)}"
            for c in reversed(test.comments)
        ) or f"<span style='color:{config.CARD_MUTED}'>{_('Zatím bez komentářů.')}</span>")

    def _test_candidate(self) -> Test:
        """Test tak, jak by vypadal po uložení formuláře (nad posledním známým stavem)."""
        values: dict[str, Any] = {
            "title": self.title.text().strip(),
            "project_id": self.project.currentData(),
            "data_folder": self.folder.text().strip(),
            "note": self.note.toPlainText().strip(),
        }
        values.update({name: combo.currentData() for name, combo in self.people.items()})
        values.update({name: edit.text().strip() for name, edit in self.texts.items()})
        return dataclasses.replace(self._test.base, **values)

    def _add_row(self) -> None:
        """Nový prázdný řádek rezervace; termín převezme z prvního řádku (typicky hlavní test)."""
        first = self.table.rows[0].candidate(self._test.loaded.id) if self.table.rows else None
        start, end = (first.start_date, first.end_date) if first else (date.today(), date.today() + timedelta(days=6))
        self.table.add(RecordEdit("reservation", new_reservation(self._test.loaded.id, "", start, end), is_new=True))
        self.adjustSize()

    # --- průběžné kontroly -------------------------------------------------

    def _refresh_checks(self) -> None:
        """Povinná pole (blokují uložení), doporučená (žlutě) a varování o kapacitě a stavu zařízení."""
        test = self._test_candidate()
        errors = validate_test(test)
        rows = self.table.rows
        if not rows:
            errors.append(_("Přidejte aspoň jedno zařízení"))
        candidates = [row.candidate(test.id) for row in rows]
        for i, (row, res) in enumerate(zip(rows, candidates, strict=True), 1):
            equipment = self._equipment.get(res.equipment_id)
            errors += [_("Řádek {n}: {error}").format(n=i, error=e) for e in validate_reservation(res, equipment.capacity if equipment else None)]
        self.errors_label.setText("<br>".join(errors))
        self.errors_label.setVisible(bool(errors))
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(not errors and not self._ops)

        for name in TEST_RECOMMENDED:
            widget = self.people.get(name) or self.texts.get(name) or self.folder
            combos.mark_recommended(widget, not getattr(test, name))

        self.capacity_label.setText("<br>".join(self._warnings(candidates)))
        self.capacity_label.setVisible(bool(self.capacity_label.text()))

    def _warnings(self, candidates: list[Reservation]) -> list[str]:
        """Přetížení zařízení (počítá i s ostatními řádky dialogu), porucha / údržba a nedostupnost zařízení."""
        in_dialog = {r.id for r in candidates}
        active = [r for r in candidates if r.status is not ReservationStatus.CANCELLED]
        others = [r for r in self._snapshot.reservations.values()
                  if r.id not in in_dialog and r.status is not ReservationStatus.CANCELLED] + active
        warnings = []
        for i, res in enumerate(candidates, 1):
            equipment = self._equipment.get(res.equipment_id)
            if equipment is None or res.status is ReservationStatus.CANCELLED:
                continue
            same = [r for r in others if r.equipment_id == equipment.id]
            # hodinové zařízení: rozhoduje souběh v čase, ne součet slotů za den
            check = time_conflict_days if equipment.hourly else conflict_days
            if over := sorted(check(res, same, equipment.capacity)):
                shown = ", ".join(fmt_date(d, "short") for d in over[:8]) + (" …" if len(over) > 8 else "")
                warnings.append("⚠ " + _("Řádek {n}: překročí kapacitu {equipment} ({capacity}) ve dnech {days}").format(
                    n=i, equipment=equipment.name, capacity=equipment.capacity, days=shown))
            if equipment.status in (EquipmentStatus.BROKEN, EquipmentStatus.MAINTENANCE):
                warnings.append("⚠ " + _("Řádek {n}: {equipment} je v režimu {status}").format(
                    n=i, equipment=equipment.name, status=combos.EQUIPMENT_STATUS_LABELS[equipment.status].lower()))
            if hits := overlapping(self._snapshot.downtimes.values(), equipment.id, res.start_date, res.end_date):
                kinds = {k.id: k.name for k in self._snapshot.downtime_kinds.items}
                warnings.append("⚠ " + _("Řádek {n}: nedostupnost zařízení {equipment} – {list}").format(
                    n=i, equipment=equipment.name, list=overlap_text(hits, kinds)))
        return warnings

    def _browse_folder(self) -> None:
        """Výběr složky s daty v Průzkumníku."""
        path = QFileDialog.getExistingDirectory(self, _("Složka s daty testu"), self.folder.text())
        if path:
            self.folder.setText(path.replace("/", "\\"))

    # --- ukládání ----------------------------------------------------------

    def _save(self) -> None:
        """Nejdřív test (nový celý, existující jen změněná pole), po jeho uložení rezervace."""
        self._failures = []
        test = self._test_candidate()
        if self._test.is_new:
            self._send(self._data.create("test", test), _Op(self._test, None))
        elif mine := self._test.changes(test):
            self._send(self._data.save("test", dataclasses.replace(self._test.base, **mine)), _Op(self._test, None))
        if self._ops:
            self._phase = "test"
        else:
            self._send_reservations()

    def _send_reservations(self) -> None:
        """Odešle nové a změněné rezervace; když není co ukládat, dialog se zavře."""
        self._phase = "reservations"
        test_id = self._test.loaded.id
        for row in self.table.rows:
            res = row.candidate(test_id)
            if row.edit.is_new:
                self._send(self._data.create("reservation", res), _Op(row.edit, row))
            elif mine := row.edit.changes(res):
                self._send(self._data.save("reservation", dataclasses.replace(row.edit.base, **mine)),
                           _Op(row.edit, row))
        self._check_finished()

    def _send(self, request_id: str, op: _Op) -> None:
        """Zapamatuje rozběhnutý zápis a zablokuje tlačítka."""
        self._ops[request_id] = op
        self.progress_label.setText(_("Ukládám…"))
        self.buttons.setEnabled(False)

    def _check_finished(self) -> None:
        """Všechny zápisy doběhly: bez chyb zavřít, jinak ukázat, co zůstalo neuložené."""
        if self._ops or self._resolving:
            return
        if not self._failures:
            self.accept()
            return
        self.progress_label.setText("")
        self.buttons.setEnabled(True)
        self._refresh_checks()
        QMessageBox.warning(self, _("Neuloženo vše"), "<br>".join(self._failures) + "<br><br>"
                            + _("Ostatní se uložilo. Změny zůstaly ve formuláři, zkuste uložit znovu."))

    def _on_saved(self, request_id: str, obj: object) -> None:
        """Zápis (nebo komentář) prošel."""
        if request_id == self._comment_request:
            self._comment_request = None
            self._test.base = obj  # nová verze s komentářem; rozepsané změny polí zůstávají
            self._show_comments(obj)
            self.comment_edit.clear()
            self.comment_button.setEnabled(True)
            return
        op = self._ops.pop(request_id, None)
        if op is None:
            return
        self._record_history(op, obj)
        op.edit.saved(obj)
        if op.row is not None:
            op.row.remove.setVisible(False)  # uložená rezervace se už jen ruší stavem
        if op.row is None and self._phase == "test":
            self.setWindowTitle(_("Test – {title}").format(title=obj.title))
            self._comments_box.setVisible(True)
            self._send_reservations()
        else:
            self._check_finished()

    def _record_history(self, op: _Op, obj: Any) -> None:
        """Uložený záznam do historie: nová rezervace (vrácení ji zruší), u existujícího jen moje pole."""
        edit = op.edit
        if edit.is_new:
            if op.row is not None:
                self.history.append(undo.created(obj))
            return  # nový test se nevrací – bez rezervací nepřekáží a časem se archivuje
        candidate = self._test_candidate() if op.row is None else op.row.candidate(self._test.loaded.id)
        if mine := edit.changes(candidate):  # cizí sloučené změny sem nepatří, jen to, co změnil uživatel
            self.history.append(undo.edited(edit.kind, edit.loaded, mine))

    def title_for_history(self) -> str:
        """Název testu pro popisek v historii Zpět."""
        return self._test.loaded.title or self.title.text()

    def _on_save_failed(self, request_id: str, kind: str, message: str, current: object) -> None:
        """Zápis selhal – podle druhu chyby sloučit, zeptat se nebo zapsat mezi neuložené."""
        if request_id == self._comment_request:
            self._comment_request = None
            self.comment_button.setEnabled(True)
            QMessageBox.warning(self, _("Komentář neuložen"), failure_text(kind, message, _("Komentář")))
            return
        op = self._ops.pop(request_id, None)
        if op is None:
            return
        what = _("Test") if op.row is None else _("Rezervace {name}").format(name=op.row.describe())
        if kind == ds.CONFLICT:
            self._resolve_conflict(op, current, what)
        else:  # LOCKED, IO – zkusit znovu později; NOT_FOUND – uživatel rozhodne (zrušit / upravit)
            self._failures.append(escape(failure_text(kind, message, what)))
        if op.row is None and self._phase == "test" and not self._ops and self._failures:
            self._phase = ""  # bez testu nemá smysl posílat rezervace
        elif op.row is None and self._phase == "test" and not self._ops:
            self._send_reservations()
            return
        self._check_finished()

    def _resolve_conflict(self, op: _Op, current: Any, what: str) -> None:
        """Záznam mezitím změnil někdo jiný: bez kolize sloučit a uložit, při kolizi se zeptat."""
        edit = op.edit
        candidate = self._test_candidate() if op.row is None else op.row.candidate(self._test.loaded.id)
        mine = edit.changes(candidate)
        merged, collisions = merge_onto(current, edit.loaded, mine)
        edit.base = current
        if not collisions:
            self.progress_label.setText(_("Slučuji se změnou od {who}…").format(who=current.updated_by))
            self._send(self._data.save(edit.kind, merged), op)
            return
        labels = TEST_FIELD_LABELS if op.row is None else RESERVATION_FIELD_LABELS
        lines = "".join(
            f"<li><b>{labels[n]}</b>: {escape(_display(n, getattr(current, n), self._snapshot))}"
            f" → {_('vaše')}: {escape(_display(n, mine.get(n, getattr(merged, n)), self._snapshot))}</li>"
            for n in collisions
        )
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(_("{what} – mezitím změnil někdo jiný").format(what=what))
        box.setText(f"<b>{escape(what)}</b><br>"
                    + escape(_("{who} změnil stejná pole:").format(who=who_when(current)))
                    + f"<ul>{lines}</ul>" + _("Ostatní změny se sloučí automaticky."))
        keep = box.addButton(_("Uložit moje"), QMessageBox.ButtonRole.AcceptRole)
        theirs = box.addButton(_("Převzít jejich"), QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(_("Zpět k úpravám"), QMessageBox.ButtonRole.RejectRole)
        self._resolving += 1  # jinak by dokončení ostatních zápisů zavřelo dialog pod otevřenou otázkou
        try:
            box.exec()
        finally:
            self._resolving -= 1
        if box.clickedButton() is keep:
            self._send(self._data.save(edit.kind, merged), op)
        elif box.clickedButton() is theirs:
            edit.saved(current)
            if op.row is None:
                self._fill_test(current)
            else:
                op.row.fill(current)
        else:
            self._failures.append(escape(_("{what}: vráceno k úpravám.").format(what=what)))

    def _add_comment(self) -> None:
        """Přidá komentář slučitelně (`update`) – nekoliduje s cizími změnami ani s rozepsaným formulářem."""
        text = self.comment_edit.text().strip()
        if not text or self._comment_request or self._test.is_new:
            return
        comment = Comment(self._data.storage.user, now_local(), text)
        self._comment_request = self._data.update("test", self._test.loaded.id, lambda t: t.comments.append(comment))
        self.comment_button.setEnabled(False)

    def _dirty(self) -> bool:
        """Obsahuje formulář neuložené změny? (nedotčený předvyplněný koncept se nepočítá)."""
        test_id = self._test.loaded.id
        return bool(self._test.changes(self._test_candidate())) or any(
            row.edit.changes(row.candidate(test_id)) for row in self.table.rows)

    def done(self, result: int) -> None:
        """Po zavření dialogu už výsledky ukládání neposlouchat."""
        self._data.saved.disconnect(self._on_saved)
        self._data.save_failed.disconnect(self._on_save_failed)
        super().done(result)

    def reject(self) -> None:
        """Zavření: rozepsané změny jen po potvrzení."""
        if self._ops:
            return  # ukládá se – počkat na výsledek
        if self._dirty() and QMessageBox.question(
                self, _("Zahodit změny?"), _("Formulář obsahuje neuložené změny. Zahodit je?")) \
                != QMessageBox.StandardButton.Yes:
            return
        super().reject()


def _display(name: str, value: Any, snapshot: Snapshot) -> str:
    """Hodnota pole pro člověka (jména místo id, datum, popisek stavu)."""
    if isinstance(value, date):
        return fmt_date(value)
    if isinstance(value, ReservationStatus):
        return STATUS_LABELS[value]
    lookup = {
        "project_id": snapshot.projects.items,
        "equipment_id": snapshot.equipment.items,
        "state_id": snapshot.test_states.items,
        "purpose_id": snapshot.purposes.items,
        "requester": snapshot.people.items,
        "processor": snapshot.people.items,
        "responsible": snapshot.people.items,
    }.get(name)
    if lookup is not None:
        return next((i.name for i in lookup if i.id == value), value or "—")
    return str(value) if value not in ("", None) else "—"


# --- otevření dialogu z hlavního okna ---------------------------------------


def _test_reservations(snapshot: Snapshot, test_id: str) -> list[RecordEdit]:
    """Úpravy všech aktivních rezervací testu (včetně zrušených) podle termínu."""
    found = sorted((r for r in snapshot.reservations.values() if r.test_id == test_id),
                   key=lambda r: (r.start_date, r.end_date))
    return [RecordEdit("reservation", r) for r in found]


def edit_dialog(data: ds.DataService, snapshot: Snapshot, res_id: str, parent: QWidget) -> TestDialog | None:
    """Dialog testu, ke kterému patří rezervace `res_id` (dvojklik na blok).

    Rezervace bez existujícího testu („sirotek“) dostane nový test se stejným id – uložením se odkaz opraví.
    """
    res = snapshot.reservations.get(res_id)
    if res is None:
        return None
    test = snapshot.tests.get(res.test_id)
    edit = RecordEdit("test", test) if test else RecordEdit("test", Test(id=res.test_id, title=""), is_new=True)
    return TestDialog(data, snapshot, edit, _test_reservations(snapshot, res.test_id), res_id, parent)


def new_test_dialog(data: ds.DataService, snapshot: Snapshot, equipment_id: str, start: date, end: date,
                    parent: QWidget, day_times: dict[date, TimeRange] | None = None) -> TestDialog:
    """Nový test s jednou rezervací předvyplněnou z místa v Ganttu / rozvrhu dne (účel = první z konfigurace).

    `day_times` = čas v rozvrhu dne (test založený tažením v rozvrhu hodinového zařízení).
    """
    test = Test(id=new_test_id(), title="")
    purpose = snapshot.purposes.items[0].id if snapshot.purposes.items else ""
    res = new_reservation(test.id, equipment_id, start, end, purpose, day_times)
    return TestDialog(data, snapshot, RecordEdit("test", test, is_new=True),
                      [RecordEdit("reservation", res, is_new=True)], res.id, parent)


def add_to_test_dialog(data: ds.DataService, snapshot: Snapshot, test_id: str, equipment_id: str, start: date,
                       end: date, parent: QWidget, day_times: dict[date, TimeRange] | None = None) -> TestDialog:
    """Existující test s novou rezervací (dodatečné měření); účel musí uživatel vybrat. `day_times` jako u nového."""
    res = new_reservation(test_id, equipment_id, start, end, day_times=day_times)
    edits = [*_test_reservations(snapshot, test_id), RecordEdit("reservation", res, is_new=True)]
    return TestDialog(data, snapshot, RecordEdit("test", snapshot.tests[test_id]), edits, res.id, parent)
