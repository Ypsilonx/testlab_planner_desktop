"""Volba po výběru prázdného místa v Ganttu: založit nový test, nebo přidat rezervaci k existujícímu."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from lab_scheduler.i18n import _, pgettext
from lab_scheduler.storage import Snapshot

NEW_TEST = ""  # návratová hodnota `choose_test` pro „Nový test“


class TestPicker(QDialog):
    """Seznam aktivních testů s hledáním; nahoře testy s nejpozdější rezervací (ty se doplňují nejčastěji)."""

    __test__ = False  # pytest: není to testovací třída

    def __init__(self, snapshot: Snapshot, what: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(_("Nová rezervace"))
        self.setMinimumSize(520, 420)
        self.chosen: str | None = None

        last_end: dict[str, date] = {}
        count: dict[str, int] = {}
        for res in snapshot.reservations.values():
            last_end[res.test_id] = max(last_end.get(res.test_id, res.end_date), res.end_date)
            count[res.test_id] = count.get(res.test_id, 0) + 1
        projects = {p.id: p.name for p in snapshot.projects.items}
        tests = sorted(snapshot.tests.values(), key=lambda t: last_end.get(t.id, date.min), reverse=True)

        self.search = QLineEdit(placeholderText=_("Hledat název, projekt, zakázku…"), clearButtonEnabled=True)
        self.list = QListWidget()
        for test in tests:
            parts = [test.title, projects.get(test.project_id, ""), test.order_number,
                     _("{n} rez.").format(n=count.get(test.id, 0))]
            item = QListWidgetItem(" · ".join(p for p in parts if p))
            item.setData(Qt.ItemDataRole.UserRole, test.id)
            self.list.addItem(item)

        buttons = QDialogButtonBox()
        self.new_button = buttons.addButton(_("Nový test"), QDialogButtonBox.ButtonRole.AcceptRole)
        self.add_button = buttons.addButton(_("Přidat k vybranému testu"), QDialogButtonBox.ButtonRole.ActionRole)
        buttons.addButton(pgettext("tlačítko", "Zrušit"), QDialogButtonBox.ButtonRole.RejectRole)
        self.new_button.setDefault(True)
        self.add_button.setEnabled(False)
        self.new_button.clicked.connect(self._new)
        self.add_button.clicked.connect(self._add)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"<b>{what}</b><br>"
                                + _("Založit nový test, nebo rezervaci přidat k existujícímu testu?")))
        layout.addWidget(self.search)
        layout.addWidget(self.list, 1)
        layout.addWidget(buttons)

        self.search.textChanged.connect(self._filter)
        self.list.currentItemChanged.connect(lambda item, _previous: self.add_button.setEnabled(item is not None))
        self.list.itemDoubleClicked.connect(lambda _checked: self._add())

    def _filter(self, text: str) -> None:
        """Skryje testy, které neobsahují hledaný text (bez ohledu na velikost písmen)."""
        needle = text.strip().casefold()
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setHidden(needle not in item.text().casefold())

    def _new(self) -> None:
        """Volba „Nový test“."""
        self.chosen = NEW_TEST
        self.accept()

    def _add(self) -> None:
        """Volba „Přidat k vybranému testu“."""
        item = self.list.currentItem()
        if item is not None and not item.isHidden():
            self.chosen = item.data(Qt.ItemDataRole.UserRole)
            self.accept()


def choose_test(snapshot: Snapshot, what: str, parent: QWidget | None = None) -> str | None:
    """Zeptá se uživatele; vrací `NEW_TEST`, id vybraného testu, nebo None (zrušeno)."""
    picker = TestPicker(snapshot, what, parent)
    if not snapshot.tests:
        return NEW_TEST  # není k čemu přidávat
    return picker.chosen if picker.exec() == QDialog.DialogCode.Accepted else None
