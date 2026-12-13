"""Dialog Nastavení: správa zařízení, projektů, stavů provozu, účelů, osob a druhů nedostupnosti (záložky).

Každá záložka seznamu edituje kopii seznamu; „Uložit“ pošle jen změněné seznamy přes `ConfigSaver`
(souběžná cizí změna se sloučí po položkách). Položky se nemažou, jen vyřazují.
Poslední záložka „Nedostupnost“ (`DowntimeList`) ukládá každou změnu hned, mimo tlačítko Uložit.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from lab_scheduler import config
from lab_scheduler.config_edit import new_item_id
from lab_scheduler.i18n import _
from lab_scheduler.models import DowntimeKind, Equipment, EquipmentStatus, Person, Project, Purpose, TestState
from lab_scheduler.storage import Snapshot
from lab_scheduler.ui import data_service as ds
from lab_scheduler.ui.block_style import text_color
from lab_scheduler.ui.combos import EQUIPMENT_STATUS_LABELS
from lab_scheduler.ui.config_lists import LAB_SPEC, LISTS, ConfigSaver, ListSpec
from lab_scheduler.ui.downtime_list import DowntimeList
from lab_scheduler.ui.lab_settings import LabSettingsEditor

_ITEM_CLASSES = {"equipment": Equipment, "projects": Project, "test_states": TestState, "purposes": Purpose,
                 "people": Person, "downtime_kinds": DowntimeKind}


class ListEditor(QWidget):
    """Tabulka jednoho seznamu s přidáním a řazením; textová pole se editují přímo v buňce."""

    def __init__(self, spec: ListSpec, loaded: Any, on_change) -> None:
        super().__init__()
        self.spec = spec
        self.loaded = loaded  # konfigurace s verzí, ze které úpravy vycházejí
        self.items: list[Any] = list(loaded.items)
        self._on_change = on_change
        self._filling = False

        hint = QLabel(f"<span style='color:{config.CARD_MUTED}'>{spec.retire_hint}</span>")
        hint.setWordWrap(True)
        self.table = QTableWidget(0, len(spec.columns))
        self.table.setHorizontalHeaderLabels([c.label for c in spec.columns])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(
            [c.field for c in spec.columns].index("name"), QHeaderView.ResizeMode.Stretch)
        self.table.itemChanged.connect(self._text_changed)

        add = QPushButton(_("+ Přidat"))
        add.clicked.connect(self._add)
        up = QPushButton(_("↑ Nahoru"))
        up.clicked.connect(lambda: self._move(-1))
        down = QPushButton(_("↓ Dolů"))
        down.clicked.connect(lambda: self._move(1))
        buttons = QHBoxLayout()
        for button in (add, up, down):
            buttons.addWidget(button)
        buttons.addStretch(1)

        layout = QVBoxLayout(self)
        layout.addWidget(hint)
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)
        self._fill()

    # --- stav -------------------------------------------------------------

    def changed(self) -> bool:
        """Liší se seznam od načteného (obsah nebo pořadí)?"""
        return self.items != list(self.loaded.items)

    def errors(self) -> list[str]:
        """Chyby bránící uložení (prázdný název)."""
        return [_("{list}, řádek {n}: vyplňte název").format(list=self.spec.title, n=n) for n, item in enumerate(self.items, 1)
                if not item.name.strip()]

    def set_saved(self, cfg: Any) -> None:
        """Seznam se uložil (případně sloučený s cizí změnou) – od teď je to výchozí stav."""
        self.loaded = cfg
        self.items = list(cfg.items)
        self._fill()

    def select(self, item_id: str) -> None:
        """Označí položku podle id (otevření z menu zařízení)."""
        for row, item in enumerate(self.items):
            if item.id == item_id:
                self.table.selectRow(row)
                self.table.scrollToItem(self.table.item(row, 0) or QTableWidgetItem())

    # --- tabulka ----------------------------------------------------------

    def _fill(self) -> None:
        """Znovu sestaví tabulku z `self.items` (po přidání, přesunu nebo uložení)."""
        self._filling = True
        self.table.setRowCount(len(self.items))
        for row, item in enumerate(self.items):
            for col, column in enumerate(self.spec.columns):
                self.table.removeCellWidget(row, col)
                value = getattr(item, column.field)
                if column.kind == "text":
                    self.table.setItem(row, col, QTableWidgetItem(value))
                else:
                    self.table.setItem(row, col, _readonly_item())
                    self.table.setCellWidget(row, col, self._editor(row, column.field, column.kind, value))
        self._filling = False
        self._fit_columns()

    def showEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Šířky znovu po zobrazení – před ním ještě není použitý styl a písmo (texty by se usekly)."""
        super().showEvent(event)
        self._fit_columns()

    def _fit_columns(self) -> None:
        """Šířky sloupců podle obsahu i widgetů v buňkách (ResizeToContents widgety nezapočítá)."""
        for col, column in enumerate(self.spec.columns):
            if column.field == "name":
                continue  # roztahuje se do zbytku šířky
            self.table.resizeColumnToContents(col)
            widgets = [self.table.cellWidget(row, col) for row in range(self.table.rowCount())]
            widest = max((w.sizeHint().width() for w in widgets if w), default=0)
            # pevné minimum u textu: styl Windows 11 přidává buňce okraje, se kterými výpočet obsahu nepočítá
            minimum = config.ADMIN_TEXT_COLUMN_MIN if column.kind == "text" else 0
            self.table.setColumnWidth(col, max(self.table.columnWidth(col), widest + 8, minimum))

    def _editor(self, row: int, field: str, kind: str, value: Any) -> QWidget:
        """Widget buňky pro netextová pole; změna se hned propíše do položky."""
        if kind == "int":
            spin = QSpinBox(minimum=1, maximum=99, value=value)
            spin.valueChanged.connect(lambda v: self._set(row, field, v))
            return spin
        if kind == "bool":
            box = QCheckBox(checked=value)
            box.toggled.connect(lambda v: self._set(row, field, v))
            return _centered(box)
        if kind == "color":
            button = QPushButton(value)
            button.setStyleSheet(f"background: {value}; color: {_contrast(value)};")
            button.clicked.connect(lambda: self._pick_color(row, field, button))
            return button
        combo = QComboBox()  # equipment_status
        for status, label in EQUIPMENT_STATUS_LABELS.items():
            combo.addItem(label, status)
        combo.setCurrentIndex(combo.findData(value))
        combo.currentIndexChanged.connect(lambda _checked: self._set(row, field, EquipmentStatus(combo.currentData())))
        return combo

    def _pick_color(self, row: int, field: str, button: QPushButton) -> None:
        """Výběr barvy projektu (zrušení dialogu nic nemění)."""
        color = QColorDialog.getColor(QColor(getattr(self.items[row], field)), self, _("Barva"))
        if color.isValid():
            value = color.name()
            button.setText(value)
            button.setStyleSheet(f"background: {value}; color: {_contrast(value)};")
            self._set(row, field, value)

    def _text_changed(self, cell: QTableWidgetItem) -> None:
        """Úprava textové buňky."""
        column = self.spec.columns[cell.column()]
        if not self._filling and column.kind == "text":
            self._set(cell.row(), column.field, cell.text().strip())

    def _set(self, row: int, field: str, value: Any) -> None:
        """Změní pole položky (kopií – načtený seznam zůstává beze změny pro porovnání)."""
        self.items[row] = dataclasses.replace(self.items[row], **{field: value})
        self._on_change()

    def _add(self) -> None:
        """Nová položka na konci; rovnou se edituje její název."""
        self.items.append(_ITEM_CLASSES[self.spec.name](id=new_item_id(self.spec.name), name=""))
        self._fill()
        row = len(self.items) - 1
        name_col = [c.field for c in self.spec.columns].index("name")
        self.table.setCurrentCell(row, name_col)
        self.table.editItem(self.table.item(row, name_col))
        self._on_change()

    def _move(self, step: int) -> None:
        """Posune označenou položku nahoru / dolů (pořadí = pořadí řádků v Ganttu a v nabídkách)."""
        row = self.table.currentRow()
        target = row + step
        if row < 0 or not 0 <= target < len(self.items):
            return
        self.items[row], self.items[target] = self.items[target], self.items[row]
        self._fill()
        self.table.selectRow(target)
        self._on_change()


class AdminDialog(QDialog):
    """Nastavení: záložka na každý seznam (uložení změněných najednou) + seznam nedostupností.

    `tab` = název seznamu (`LISTS`) nebo "downtimes"; `select_id` = položka seznamu k vybrání.
    """

    def __init__(self, data: ds.DataService, snapshot: Snapshot, tab: str = "equipment", select_id: str = "",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(_("Nastavení"))
        self.resize(760, 520)
        self._saver = ConfigSaver(data, self)
        self._pending = 0
        self._failures: list[str] = []

        self.tabs = QTabWidget()
        self.editors: dict[str, ListEditor | LabSettingsEditor] = {}
        for spec in LISTS:
            editor = ListEditor(spec, getattr(snapshot, spec.name), self._refresh)
            self.editors[spec.name] = editor
            self.tabs.addTab(editor, spec.title)
        self.downtimes = DowntimeList(data, snapshot)
        self.tabs.addTab(self.downtimes, _("Nedostupnost"))
        self.editors["lab"] = LabSettingsEditor(snapshot.lab, self._refresh)
        self.tabs.addTab(self.editors["lab"], LAB_SPEC.title)
        self.tabs.setCurrentWidget(self.editors.get(tab, self.downtimes))
        if select_id and isinstance(self.editors.get(tab), ListEditor):
            self.editors[tab].select(select_id)

        self.errors_label = QLabel()
        self.errors_label.setStyleSheet(f"color: {config.CARD_WARN};")
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Close)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText(_("Uložit"))
        self.buttons.button(QDialogButtonBox.StandardButton.Close).setText(_("Zavřít"))
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(self.errors_label)
        layout.addWidget(self.buttons)
        self._refresh()

    def _refresh(self) -> None:
        """Chyby a dostupnost Uložit (aspoň jedna změna, žádná chyba, nic se zrovna neukládá)."""
        errors = [e for editor in self.editors.values() for e in editor.errors()]
        self.errors_label.setText("\n".join(errors))
        changed = any(editor.changed() for editor in self.editors.values())
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(
            changed and not errors and not self._pending)

    def _save(self) -> None:
        """Uloží změněné seznamy; dialog se zavře, až všechny projdou."""
        self._failures = []
        for name, editor in self.editors.items():
            if editor.changed():
                self._pending += 1
                self._saver.save(name, editor.loaded, list(editor.items), self._done_for(editor))
        self._refresh()

    def _done_for(self, editor: ListEditor):
        """Výsledek uložení jednoho seznamu."""
        def done(ok: bool, cfg: Any) -> None:
            self._pending -= 1
            if ok:
                editor.set_saved(cfg)
            else:
                self._failures.append(editor.spec.title)
            if self._pending == 0:
                if self._failures:
                    QMessageBox.warning(self, _("Neuloženo vše"), _(
                        "Neuložené seznamy: {list}\n\nZměny zůstaly v dialogu, zkuste uložit znovu.").format(
                        list=", ".join(self._failures)))
                elif not any(e.changed() for e in self.editors.values()):
                    self.accept()
            self._refresh()
        return done

    def reject(self) -> None:
        """Zavření: rozepsané změny jen po potvrzení; během ukládání počkat."""
        if self._pending:
            return
        if any(e.changed() for e in self.editors.values()) and QMessageBox.question(
                self, _("Zahodit změny?"), _("Nastavení obsahuje neuložené změny. Zahodit je?")) \
                != QMessageBox.StandardButton.Yes:
            return
        super().reject()


def _readonly_item() -> QTableWidgetItem:
    """Prázdná needitovatelná buňka pod widgetem (klik na ni vybere řádek)."""
    item = QTableWidgetItem()
    item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
    return item


def _centered(widget: QWidget) -> QWidget:
    """Zarovná widget (zaškrtávátko) na střed buňky."""
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(widget, alignment=Qt.AlignmentFlag.AlignCenter)
    return holder


def _contrast(color: str) -> str:
    """Čitelná barva textu na tlačítku s barvou projektu (stejné pravidlo jako bloky v Ganttu)."""
    return text_color(QColor(color)).name()
