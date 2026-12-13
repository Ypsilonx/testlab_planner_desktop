"""Záložka „Nedostupnost“ v Nastavení: přehled všech nedostupností, přidání, úprava a smazání.

Každá změna se ukládá hned přes `DowntimeDialog` / `DowntimeSaver`; tlačítko Uložit dialogu
Nastavení se jí netýká. Tabulka se obnovuje z každého nového snapshotu (i po cizí změně).
"""

from __future__ import annotations

import dataclasses
from datetime import date

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from lab_scheduler import config
from lab_scheduler.i18n import _, fmt_date
from lab_scheduler.models import Downtime, EquipmentStatus
from lab_scheduler.storage import Snapshot
from lab_scheduler.ui import data_service as ds
from lab_scheduler.ui.block_style import text_color
from lab_scheduler.ui.downtime_dialog import DowntimeDialog, DowntimeSaver, confirm_delete, describe

_COLUMNS = (_("Druh"), _("Od"), _("Do"), _("Zařízení"), _("Poznámka"), _("Zadal"))
_EQUIPMENT_COLUMN = 3  # roztažený sloupec se seznamem zařízení


class DowntimeList(QWidget):
    """Tabulka nedostupností s filtrem „jen aktuální a budoucí“ a tlačítky Přidat / Upravit / Smazat."""

    def __init__(self, data: ds.DataService, snapshot: Snapshot, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._data = data
        self._snapshot = snapshot
        self._rows: list[Downtime] = []
        self._saver = DowntimeSaver(data, self)

        hint = QLabel(_("Změny nedostupností se ukládají hned – tlačítko Uložit se jich netýká. "
                        "Rychleji: tažení přes víc řádků plánu nebo Shift+tažení."))
        hint.setWordWrap(True)
        self.only_current = QCheckBox(_("Jen aktuální a budoucí"))
        self.only_current.setChecked(True)
        self.only_current.toggled.connect(self._fill)

        self.table = QTableWidget(0, len(_COLUMNS))
        self.table.setHorizontalHeaderLabels(_COLUMNS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        # ResizeToContents ve stylu Windows 11 nepočítá s okraji buňky a text usekne → šířky v `_fit_columns`
        self.table.horizontalHeader().setSectionResizeMode(_EQUIPMENT_COLUMN, QHeaderView.ResizeMode.Stretch)
        self.table.cellDoubleClicked.connect(lambda row, _col: self._edit())
        self.table.itemSelectionChanged.connect(self._update_buttons)

        add, self.edit_btn, self.delete_btn = QPushButton(_("+ Přidat…")), QPushButton(_("Upravit…")), QPushButton(_("Smazat"))
        add.clicked.connect(self._add)
        self.edit_btn.clicked.connect(self._edit)
        self.delete_btn.clicked.connect(self._delete)
        buttons = QHBoxLayout()
        for button in (add, self.edit_btn, self.delete_btn):
            buttons.addWidget(button)
        buttons.addStretch(1)
        buttons.addWidget(self.only_current)

        layout = QVBoxLayout(self)
        layout.addWidget(hint)
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)
        data.data_loaded.connect(self.set_snapshot)
        self._fill()

    def set_snapshot(self, snapshot: Snapshot) -> None:
        """Nová data ze synchronizace → překreslit tabulku (výběr zůstane na stejném záznamu)."""
        self._snapshot = snapshot
        self._fill()

    def _fill(self) -> None:
        """Naplní tabulku nesmazanými nedostupnostmi seřazenými podle začátku."""
        selected = self._selected()
        self.table.clearSelection()  # Qt drží výběr podle čísla řádku – po syncu by ukazoval na jiný záznam
        today = date.today()
        self._rows = sorted(
            (d for d in self._snapshot.downtimes.values()
             if not d.cancelled and (not self.only_current.isChecked() or d.end_date >= today)),
            key=lambda d: (d.start_date, d.end_date, d.id),
        )
        kinds = {k.id: k for k in self._snapshot.downtime_kinds.items}
        names = {e.id: e.name for e in self._snapshot.equipment.items}
        in_use = {e.id for e in self._snapshot.equipment.items if e.status is not EquipmentStatus.RETIRED}
        self.table.setRowCount(len(self._rows))
        for row, dt in enumerate(self._rows):
            kind = kinds.get(dt.kind_id)
            color = kind.color if kind else config.DOWNTIME_UNKNOWN
            cells = (kind.name if kind else "?", fmt_date(dt.start_date), fmt_date(dt.end_date),
                     _("Všechna zařízení") if in_use <= set(dt.equipment_ids)
                     else ", ".join(names.get(i, i) for i in dt.equipment_ids),
                     dt.note, dt.updated_by or dt.owner)
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if col == 0:
                    item.setBackground(QColor(color))
                    item.setForeground(text_color(QColor(color)))
                if col == _EQUIPMENT_COLUMN:
                    item.setToolTip("\n".join(names.get(i, i) for i in dt.equipment_ids))
                self.table.setItem(row, col, item)
            if selected and dt.id == selected.id:
                self.table.selectRow(row)
        self._fit_columns()
        self._update_buttons()

    def _fit_columns(self) -> None:
        """Šířky sloupců (kromě roztaženého „Zařízení“) podle nejdelšího textu + rezerva na okraje stylu."""
        metrics = self.table.fontMetrics()
        for col, title in enumerate(_COLUMNS):
            if col == _EQUIPMENT_COLUMN:
                continue
            texts = [title] + [self.table.item(r, col).text() for r in range(self.table.rowCount())]
            width = max(metrics.horizontalAdvance(t) for t in texts) + config.ADMIN_CELL_PADDING
            self.table.setColumnWidth(col, min(width, config.ADMIN_TEXT_COLUMN_MAX))

    def _selected(self) -> Downtime | None:
        """Vybraná nedostupnost (nebo None)."""
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        return self._rows[rows[0].row()] if rows and rows[0].row() < len(self._rows) else None

    def _update_buttons(self) -> None:
        """Upravit / Smazat jen s vybraným řádkem."""
        has = self._selected() is not None
        self.edit_btn.setEnabled(has)
        self.delete_btn.setEnabled(has)

    def _add(self) -> None:
        """Nová nedostupnost od dneška, bez předvybraných zařízení."""
        today = date.today()
        self._run(DowntimeDialog(self._data, self._snapshot, None, [], today, today, self))

    def _edit(self) -> None:
        """Úprava vybrané nedostupnosti."""
        if dt := self._selected():
            self._run(DowntimeDialog(self._data, self._snapshot, dt, [], dt.start_date, dt.end_date, self))

    @staticmethod
    def _run(dialog: DowntimeDialog) -> None:
        """Otevře dialog a po zavření ho smaže (jeho `DowntimeSaver` jinak dál poslouchá signály)."""
        dialog.exec()
        dialog.deleteLater()

    def _delete(self) -> None:
        """Smazání vybrané nedostupnosti po potvrzení."""
        if (dt := self._selected()) and confirm_delete(self, what := describe(self._snapshot, dt)):
            self._saver.save(dt, dataclasses.replace(dt, cancelled=True), what, lambda ok: None)
