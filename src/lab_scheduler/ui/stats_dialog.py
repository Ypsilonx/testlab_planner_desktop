"""Okno „Statistiky…“: filtry (období, zařízení, projekty) → výpočet ve vlákně → uložení Excelu / PDF.

Postup: výběr cesty (`QFileDialog`, výchozí složka vedle aplikace) → `DataService.compute_stats` →
vyrobení souboru v paměti (Excel / PDF) → `DataService.write_file` (atomicky přes `fsio`).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QDate, QSettings, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from lab_scheduler import config
from lab_scheduler import stats
from lab_scheduler.i18n import _, qt_date_format
from lab_scheduler.models import EquipmentStatus
from lab_scheduler.storage import Snapshot
from lab_scheduler.stats_excel import xlsx_bytes
from lab_scheduler.ui import data_service as ds
from lab_scheduler.ui.explorer import FolderOpener
from lab_scheduler.ui.stats_pdf import pdf_bytes

NO_PROJECT = ""  # položka „(bez projektu)“ v seznamu projektů
_FORMATS = {".xlsx": ("Excel", _("Sešit Excelu (*.xlsx)")), ".pdf": ("PDF", _("Dokument PDF (*.pdf)"))}
CUSTOM = _("Vlastní")  # rychlá volba období, když data od–do neodpovídají žádné z `quick_ranges`


def quick_ranges(today: date) -> dict[str, tuple[date, date]]:
    """Rychlé volby období (přeložený název → od, do); první je výchozí."""
    month_start = today.replace(day=1)
    prev_end = month_start - timedelta(days=1)
    return {
        _("Minulý měsíc"): (prev_end.replace(day=1), prev_end),
        _("Tento měsíc"): (month_start, (month_start + timedelta(days=32)).replace(day=1) - timedelta(days=1)),
        _("Tento rok"): (date(today.year, 1, 1), date(today.year, 12, 31)),
        _("Minulý rok"): (date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)),
    }


class StatsDialog(QDialog):
    """Filtry statistik a tlačítka „Uložit Excel…“ / „Uložit PDF…“."""

    def __init__(self, data: ds.DataService, snapshot: Snapshot, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._data = data
        self._settings = QSettings("LabScheduler", "LabScheduler")
        self._pending: tuple[str, Path, str] | None = None  # (request_id, cílová cesta, přípona)
        self._saved_path: Path | None = None
        self._errors: list[str] = []  # poškozené soubory vynechané při posledním výpočtu
        self._opener = FolderOpener(self)
        self.setWindowTitle(_("Statistiky"))
        self.resize(640, 520)

        today = date.today()
        self.quick = QComboBox()
        self._ranges = quick_ranges(today)
        self.quick.addItems([*self._ranges, CUSTOM])
        default_start, default_end = next(iter(self._ranges.values()))
        self.start = _date_edit(default_start)
        self.end = _date_edit(default_end)
        self.quick.currentTextChanged.connect(self._apply_quick)
        self.start.dateChanged.connect(self._sync_quick)
        self.end.dateChanged.connect(self._sync_quick)

        self.equipment = _check_list([(e.id, e.name, e.status is not EquipmentStatus.RETIRED)
                                      for e in snapshot.equipment.items])
        projects = [(p.id, p.name, True) for p in snapshot.projects.items] + [(NO_PROJECT, _("(bez projektu)"), True)]
        self.projects = _check_list(projects)

        period = QHBoxLayout()
        for widget in (QLabel(_("Období")), self.quick, QLabel(_("od")), self.start, QLabel(_("do")), self.end):
            period.addWidget(widget)
        period.addStretch(1)
        lists = QGridLayout()
        lists.addWidget(QLabel(_("Zařízení")), 0, 0)
        lists.addWidget(QLabel(_("Projekty")), 0, 1)
        lists.addWidget(self.equipment, 1, 0)
        lists.addWidget(self.projects, 1, 1)
        lists.addLayout(_pick_buttons(self.equipment), 2, 0)
        lists.addLayout(_pick_buttons(self.projects), 2, 1)

        self.status = QLabel(_("Vyberte období a co do přehledu patří, pak uložte Excel nebo PDF."))
        self.status.setWordWrap(True)
        self.excel_btn = QPushButton(_("Uložit Excel…"))
        self.pdf_btn = QPushButton(_("Uložit PDF…"))
        self.open_btn = QPushButton(_("Otevřít složku"))
        self.open_btn.setEnabled(False)
        close_btn = QPushButton(_("Zavřít"))
        self.excel_btn.clicked.connect(lambda: self._export(".xlsx"))
        self.pdf_btn.clicked.connect(lambda: self._export(".pdf"))
        self.open_btn.clicked.connect(lambda: self._saved_path and self._opener.open(str(self._saved_path.parent)))
        self._opener.failed.connect(self.status.setText)
        close_btn.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        for button in (self.excel_btn, self.pdf_btn, self.open_btn):
            buttons.addWidget(button)
        buttons.addStretch(1)
        buttons.addWidget(close_btn)

        layout = QVBoxLayout(self)
        layout.addLayout(period)
        layout.addLayout(lists, 1)
        layout.addWidget(self.status)
        layout.addLayout(buttons)

        data.stats_ready.connect(self._on_report)
        data.stats_failed.connect(self._on_failed)
        data.saved.connect(self._on_saved)
        data.save_failed.connect(self._on_save_failed)

    # --- filtry ------------------------------------------------------------------

    def _apply_quick(self, name: str) -> None:
        """Rychlá volba přepíše data od–do (`CUSTOM` je nechá)."""
        if name in self._ranges:
            start, end = self._ranges[name]
            self.start.setDate(QDate(start.year, start.month, start.day))
            self.end.setDate(QDate(end.year, end.month, end.day))

    def _sync_quick(self) -> None:
        """Ruční změna data → v rychlé volbě ukázat odpovídající období, jinak „Vlastní“."""
        current = (self.start.date().toPython(), self.end.date().toPython())
        name = next((n for n, r in self._ranges.items() if r == current), CUSTOM)
        self.quick.blockSignals(True)
        self.quick.setCurrentText(name)
        self.quick.blockSignals(False)

    def stats_filter(self) -> stats.StatsFilter | None:
        """Filtr z formuláře; chybí-li něco, napíše proč a vrátí None (hranice systému – vstup uživatele)."""
        start, end = self.start.date().toPython(), self.end.date().toPython()
        equipment, projects = _checked(self.equipment), _checked(self.projects)
        problem = (_("Začátek období je po jeho konci.") if start > end
                   else _("Vyberte aspoň jedno zařízení.") if not equipment
                   else _("Vyberte aspoň jeden projekt.") if not projects else "")
        if problem:
            self.status.setText(f"⚠ {problem}")
            return None
        all_projects = len(projects) == self.projects.count()
        return stats.StatsFilter(start, end, frozenset(equipment), None if all_projects else frozenset(projects))

    # --- export ------------------------------------------------------------------

    def _export(self, suffix: str) -> None:
        """Zeptá se na cestu a spustí výpočet; soubor se uloží, až výpočet doběhne."""
        if (flt := self.stats_filter()) is None:
            return
        name = stats.export_name(flt, self._data.storage.user, datetime.now(), suffix)
        label, file_filter = _FORMATS[suffix]
        chosen, _filter = QFileDialog.getSaveFileName(self, _("Uložit statistiky – {format}").format(format=label),
                                                      str(self._start_folder() / name), file_filter)
        if not chosen:
            return
        path = Path(chosen)
        if path.suffix.lower() != suffix:
            path = path.with_name(path.name + suffix)
        self._settings.setValue("stats_dir", str(path.parent))
        self._set_busy(True, _("Počítám statistiky…"))
        self._pending = (self._data.compute_stats(flt), path, suffix)

    def _start_folder(self) -> Path:
        """Kde se dialog otevře: naposledy použitá složka, jinak `config.export_dir()` (založí ji)."""
        last = self._settings.value("stats_dir", "", type=str)
        if last and Path(last).is_dir():
            return Path(last)
        folder = config.export_dir()
        try:
            folder.mkdir(parents=True, exist_ok=True)  # neexistující složku by dialog přeskočil
        except OSError:
            return Path.home() / "Documents"
        return folder

    def _on_report(self, request_id: str, report: stats.StatsReport, errors: list[str]) -> None:
        """Výpočet hotový → vyrobit soubor (PDF musí v GUI vlákně) a poslat k zápisu."""
        if self._pending is None or self._pending[0] != request_id:
            return
        path, suffix = self._pending[1:]
        try:
            payload = xlsx_bytes(report) if suffix == ".xlsx" else pdf_bytes(report)
        except Exception as exc:  # noqa: BLE001 – nečekaný obsah dat nesmí okno zaseknout
            self._pending = None
            self._set_busy(False, "⚠ " + _("Soubor nejde vytvořit: {error}").format(error=f"{type(exc).__name__}: {exc}"))
            return
        self._errors = errors
        self.status.setText(_("Ukládám…"))
        self._pending = (self._data.write_file(path, payload), path, suffix)

    def _on_saved(self, request_id: str, path: object) -> None:
        """Soubor zapsán."""
        if self._pending is None or self._pending[0] != request_id:
            return
        self._pending = None
        self._saved_path = Path(path)
        warning = ("\n⚠ " + _("Vynecháno poškozených souborů: {n} ({list} …)").format(
            n=len(self._errors), list=", ".join(self._errors[:3])) if self._errors else "")
        self._set_busy(False, _("Uloženo: {path}").format(path=self._saved_path) + warning)
        self.open_btn.setEnabled(True)

    def _on_failed(self, request_id: str, message: str) -> None:
        """Výpočet selhal (nedostupná složka …)."""
        if self._pending is not None and self._pending[0] == request_id:
            self._pending = None
            self._set_busy(False, "⚠ " + _("Statistiky nejde spočítat: {error}").format(error=message))

    def _on_save_failed(self, request_id: str, _kind: str, message: str, _current: object) -> None:
        """Zápis souboru selhal (plný disk, chybí oprávnění …)."""
        if self._pending is not None and self._pending[0] == request_id:
            path = self._pending[1]
            self._pending = None
            self._set_busy(False, "⚠ " + _("Soubor se nepodařilo uložit do {path}: {error}").format(path=path, error=message))

    def _set_busy(self, busy: bool, text: str) -> None:
        """Během výpočtu a zápisu zakáže tlačítka exportu."""
        self.excel_btn.setEnabled(not busy)
        self.pdf_btn.setEnabled(not busy)
        self.status.setText(text)


def _date_edit(value: date) -> QDateEdit:
    """Pole data s rozbalovacím kalendářem ve formátu podle jazyka."""
    edit = QDateEdit(QDate(value.year, value.month, value.day))
    edit.setCalendarPopup(True)
    edit.setDisplayFormat(qt_date_format())
    return edit


def _check_list(items: list[tuple[str, str, bool]]) -> QListWidget:
    """Seznam se zaškrtávátky; položka = (id, text, zaškrtnuto)."""
    widget = QListWidget()
    for item_id, text, checked in items:
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, item_id)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        widget.addItem(item)
    return widget


def _checked(widget: QListWidget) -> list[str]:
    """Id zaškrtnutých položek."""
    items = (widget.item(i) for i in range(widget.count()))
    return [it.data(Qt.ItemDataRole.UserRole) for it in items if it.checkState() == Qt.CheckState.Checked]


def _pick_buttons(widget: QListWidget) -> QHBoxLayout:
    """Tlačítka „Vše“ / „Nic“ pod seznamem."""
    row = QHBoxLayout()
    for text, state in ((_("Vše"), Qt.CheckState.Checked), (_("Nic"), Qt.CheckState.Unchecked)):
        button = QPushButton(text)
        button.clicked.connect(lambda _checked=False, s=state: [widget.item(i).setCheckState(s)
                                                         for i in range(widget.count())])
        row.addWidget(button)
    row.addStretch(1)
    return row
