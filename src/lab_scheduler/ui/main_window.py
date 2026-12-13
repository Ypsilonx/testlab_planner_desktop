"""Hlavní okno: lišta, Ganttův diagram, stavový řádek a periodická synchronizace."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from PySide6.QtCore import QPoint, QSettings, QTimer
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QScrollArea,
    QStackedWidget,
    QToolBar,
    QToolButton,
)

from lab_scheduler import config, i18n, undo
from lab_scheduler.i18n import _, fmt_range
from lab_scheduler.capacity import conflict_days
from lab_scheduler.day_schedule import fmt_time
from lab_scheduler.downtime import overlap_text, overlapping
from lab_scheduler.editing import RESERVATION_FIELDS, TEST_FIELDS, changed_fields, merge_onto
from lab_scheduler.models import (
    RESERVATION_FIELD_LABELS,
    TEST_FIELD_LABELS,
    Downtime,
    Equipment,
    EquipmentStatus,
    Reservation,
    ReservationStatus,
    TimeRange,
)
from lab_scheduler.storage import Snapshot, Storage
from lab_scheduler.ui import data_service as ds
from lab_scheduler.ui.admin_dialog import AdminDialog
from lab_scheduler.ui.block_menu import build_block_menu
from lab_scheduler.ui.combos import EQUIPMENT_STATUS_LABELS
from lab_scheduler.ui.config_lists import ConfigSaver
from lab_scheduler.ui.data_service import DataService
from lab_scheduler.ui.day_view import DayPage
from lab_scheduler.ui.downtime_dialog import DowntimeDialog, DowntimeSaver, confirm_delete
from lab_scheduler.ui.downtime_dialog import describe as describe_downtime
from lab_scheduler.ui.explorer import FolderOpener
from lab_scheduler.ui.gantt_view import GanttView
from lab_scheduler.ui.help_dialog import HelpDialog
from lab_scheduler.ui.history import History
from lab_scheduler.ui.legend import LegendWidget
from lab_scheduler.ui.save_errors import ask_overwrite, ask_retry, failure_text, who_when
from lab_scheduler.ui.side_panel import SlideOutHost
from lab_scheduler.ui.stats_dialog import StatsDialog
from lab_scheduler.ui.test_dialog import TestDialog, add_to_test_dialog, edit_dialog, new_test_dialog
from lab_scheduler.ui.test_picker import NEW_TEST, choose_test
from lab_scheduler.undo import UndoEntry


@dataclass
class _QuickOp:
    """Rozběhnutý zápis mimo dialog: z jakého stavu vychází, moje pole a komu ohlásit výsledek."""

    kind: str
    loaded: Any
    mine: dict[str, Any]
    done: Callable[[bool], None] | None


class MainWindow(QMainWindow):
    """Hlavní okno plánovače."""

    def __init__(self, storage: Storage, tv_mode: bool) -> None:
        super().__init__()
        self.setWindowTitle(_("Plánovač zkušebny – {root}").format(root=storage.root))
        self.resize(1400, 800)

        self.gantt = GanttView(config.TV if tv_mode else config.DESKTOP)
        self.day_page = DayPage()  # rozvrh dne hodinového zařízení (ikona ⏱ v plánu), jen mimo TV
        self.day_page.back_requested.connect(lambda: self._show_day_view(""))
        self.day_page.view.time_requested.connect(self._set_day_time)
        self.day_page.view.edit_requested.connect(self.edit_test)
        self.day_page.view.create_requested.connect(self._new_timed_test)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.gantt)
        self.stack.addWidget(self.day_page)
        self._settings = QSettings("LabScheduler", "LabScheduler")  # lokální předvolby (registr Windows)
        self._build_legend()
        self._build_toolbar(tv_mode)
        self.status = QLabel(_("Načítám…"))
        for source in (self.gantt.card, self.day_page.details):
            source.folder_failed.connect(lambda msg: self.statusBar().showMessage(msg, 10000))
        self.folder_opener = FolderOpener(self)
        self.folder_opener.failed.connect(lambda msg: self.statusBar().showMessage(msg, 10000))
        self.statusBar().addWidget(self.status, 1)
        self._first_load = True
        self.last_snapshot: Snapshot | None = None
        self._checked_at: datetime | None = None  # kdy naposledy proběhla kontrola složky bez chyby
        self._data_parts: list[str] = []  # souhrn posledních dat pro stavový řádek (počty, chyby)

        self.data = DataService(storage, self)
        self.data.data_loaded.connect(self._on_data)
        self.data.checked.connect(self._on_checked)
        self.data.failed.connect(self._on_failed)
        self.gantt.create_requested.connect(self._new_test)
        self.gantt.edit_requested.connect(self.edit_test)
        self.gantt.menu_requested.connect(self._show_block_menu)
        self.gantt.equipment_menu_requested.connect(self._show_equipment_menu)
        self.gantt.equipment_edit_requested.connect(lambda eq_id: self.open_admin("equipment", eq_id))
        self.gantt.downtime_menu_requested.connect(self._show_downtime_menu)
        self.gantt.downtime_requested.connect(lambda ids, start, end: self.open_downtime(None, ids, start, end))
        self.gantt.reschedule_requested.connect(self._reschedule_test)
        self.gantt.day_view_requested.connect(self._show_day_view)
        # zápisy mimo dialog (přetažení, Zpět/Znovu): request_id → _QuickOp
        self._quick: dict[str, _QuickOp] = {}
        self.data.saved.connect(self._on_quick_saved)
        self.data.save_failed.connect(self._on_quick_failed)
        self.history = History(self)
        self._config_saver = ConfigSaver(self.data, self)
        self._downtime_saver = DowntimeSaver(self.data, self)
        self._help: HelpDialog | None = None
        history_actions = [self.history.undo_action, self.history.redo_action]
        self.toolbar.insertActions(self.toolbar.actions()[1], history_actions)  # hned za „Nový test“
        self.addActions(history_actions)

        self._timer = QTimer(self)
        self._timer.setInterval(config.SYNC_INTERVAL_MS)
        self._timer.timeout.connect(self.data.poll)
        self._timer.start()
        self.data.poll()

        self._apply_mode(tv_mode)

    def _build_toolbar(self, tv_mode: bool) -> None:
        """Lišta s navigací a přepínačem TV režimu."""
        self.toolbar = QToolBar(_("Navigace"))
        self.toolbar.setMovable(False)
        self.addToolBar(self.toolbar)

        new_test = QAction(_("Nový test"), self, shortcut=QKeySequence("Ctrl+N"))
        new_test.setToolTip(_("Nový test (Ctrl+N); také dvojklik nebo tažení přes prázdné dny v řádku zařízení"))
        new_test.triggered.connect(lambda: self._new_test("", date.today(), date.today() + timedelta(days=6)))
        today = QAction(_("Dnes"), self, shortcut=QKeySequence("Home"))
        today.triggered.connect(self._go_today)
        self.zoom_in = QAction(_("Přiblížit"), self, shortcut=QKeySequence.StandardKey.ZoomIn)
        self.zoom_in.triggered.connect(lambda: self.gantt.zoom(1.25))
        self.zoom_out = QAction(_("Oddálit"), self, shortcut=QKeySequence.StandardKey.ZoomOut)
        self.zoom_out.triggered.connect(lambda: self.gantt.zoom(1 / 1.25))
        self.tv_action = QAction(_("TV režim"), self, shortcut=QKeySequence("F11"), checkable=True)
        self.tv_action.setChecked(tv_mode)
        self.tv_action.toggled.connect(self._apply_mode)
        self.legend_action = QAction(_("Legenda"), self, shortcut=QKeySequence("F2"), checkable=True)
        self.legend_action.setToolTip(_("Připnout / odepnout legendu (F2); bez připnutí se vysune najetím na pravý okraj"))
        self.legend_action.setChecked(self.side.is_pinned())
        self.legend_action.toggled.connect(lambda checked: self.side.set_pinned(checked))
        refresh = QAction(_("Obnovit"), self, shortcut=QKeySequence("F5"))
        refresh.setToolTip(_("Načíst data ze sdílené složky hned (jinak se kontroluje každých pár sekund)"))
        refresh.triggered.connect(self.reload)
        admin = QAction(_("Nastavení…"), self)
        admin.setToolTip(_("Zařízení, projekty, stavy provozu, účely, osoby a nedostupnost (dovolená, kalibrace …)"))
        admin.triggered.connect(lambda: self.open_admin())
        stats_action = QAction(_("Statistiky…"), self)
        stats_action.setToolTip(_("Přehled za období (testy, čísla testů, provoz a vytížení zařízení, "
                                  "nedostupnosti) do Excelu nebo PDF"))
        stats_action.triggered.connect(self.open_stats)
        help_action = QAction(_("Nápověda"), self, shortcut=QKeySequence("F1"))
        help_action.setToolTip(_("Ovládání myší, klávesové zkratky, význam barev (F1)"))
        help_action.triggered.connect(self.show_help)
        for action in (new_test, today, self.zoom_in, self.zoom_out, refresh, admin, stats_action, self.legend_action, self.tv_action, help_action):
            self.toolbar.addAction(action)
            self.addAction(action)  # zkratky fungují i při skryté liště (TV režim)
        self._build_language_menu()

    def _build_language_menu(self) -> None:
        """Tlačítko „Jazyk“ na konci lišty; volba se uloží a projeví po restartu."""
        menu = QMenu(_("Jazyk"), self)
        group = QActionGroup(self)
        for code, name in i18n.LANGUAGES.items():  # názvy jazyků se nepřekládají (každý ve svém jazyce)
            action = menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(code == i18n.current())
            group.addAction(action)
            action.triggered.connect(lambda _checked=False, c=code: self._set_language(c))
        menu.menuAction().setToolTip(_("Jazyk rozhraní (projeví se po restartu)"))
        self.toolbar.addAction(menu.menuAction())
        button = self.toolbar.widgetForAction(menu.menuAction())
        if isinstance(button, QToolButton):
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)

    def _set_language(self, code: str) -> None:
        """Uloží jazyk rozhraní (lokálně) a řekne, že se projeví po restartu."""
        if code == self._settings.value("language", i18n.current(), type=str):
            return
        self._settings.setValue("language", code)
        QMessageBox.information(self, _("Jazyk"), _("Jazyk se změní po restartu aplikace."))

    def show_help(self) -> None:
        """Okno nápovědy (nemodální, i v TV režimu); opakované F1 jen vrátí otevřené okno dopředu."""
        if self._help is None:
            self._help = HelpDialog(self.actions(), self)
        self._help.show()
        self._help.raise_()
        self._help.activateWindow()

    def _build_legend(self) -> None:
        """Legenda ve vysouvacím panelu vpravo (desktop i TV); připnutí si aplikace pamatuje."""
        self.legend = LegendWidget()
        self._legend_scroll = QScrollArea()
        self._legend_scroll.setWidget(self.legend)
        self._legend_scroll.setWidgetResizable(True)
        self._legend_scroll.setFrameShape(QScrollArea.Shape.NoFrame)

        pinned = self._settings.value("legend_pinned", False, type=bool)
        self.side = SlideOutHost(self.stack, _("Legenda"), pinned=pinned)
        self.side.set_content(self._legend_scroll)
        self.side.pinned_changed.connect(self._on_legend_pinned)
        self.setCentralWidget(self.side)

    def _on_legend_pinned(self, pinned: bool) -> None:
        """Panel připnut/odepnut (i jazýčkem nebo 📌) → sladit tlačítko a zapamatovat si volbu."""
        self.legend_action.setChecked(pinned)
        self._settings.setValue("legend_pinned", pinned)

    def _go_today(self) -> None:
        """„Dnes“ (Home): v plánu posun osy na dnešek, v rozvrhu dne rozvrh dneška."""
        if self.stack.currentWidget() is self.day_page:
            self.day_page.select_offset(0)
        else:
            self.gantt.scroll_to_today()

    def _show_day_view(self, equipment_id: str) -> None:
        """Otevře rozvrh dne zařízení `equipment_id` ("" = zpět na plán); přiblížení platí jen pro plán."""
        on = bool(equipment_id) and not self.tv_action.isChecked()
        if on:
            self.day_page.open(equipment_id)
        self.stack.setCurrentWidget(self.day_page if on else self.gantt)
        self.zoom_in.setEnabled(not on)
        self.zoom_out.setEnabled(not on)
        self.gantt.card.hide_now()
        if not on:
            self.gantt.setFocus()

    def _apply_mode(self, tv_mode: bool) -> None:
        """Přepne Desktop / TV režim (TV: celá obrazovka, skrytá lišta, větší písmo)."""
        self.toolbar.setVisible(not tv_mode)
        if tv_mode:
            self._show_day_view("")  # rozvrh dne se v TV neukazuje
        cfg = config.TV if tv_mode else config.DESKTOP
        self.legend.set_font_pt(cfg.font_pt)
        font = self.status.font()
        font.setPointSize(cfg.status_font_pt)
        self.status.setFont(font)
        if self.last_snapshot:
            self._update_legend(self.last_snapshot)
        if tv_mode:
            self.showFullScreen()
        else:
            self.showNormal()
        self.gantt.set_config(cfg)

    def _on_data(self, snapshot: Snapshot) -> None:
        """Nová data ze synchronizace → překreslit Gantt a aktualizovat stavový řádek."""
        reservations, errors = snapshot.reservations, snapshot.errors
        self.gantt.set_data(snapshot)
        self.day_page.set_data(snapshot)
        self.last_snapshot = snapshot
        self._update_legend(snapshot)
        if self._first_load:
            self.gantt.scroll_to_today()
            self._first_load = False
        parts = [_("rezervací: {n}").format(n=len(reservations))]
        if self.gantt.orphans:
            parts.append(_("na neznámém zařízení: {n}").format(n=len(self.gantt.orphans)))
        if no_test := sum(1 for r in reservations.values() if r.test_id not in snapshot.tests):
            parts.append(_("bez testu: {n}").format(n=no_test))
        if errors:
            parts.append(_("poškozené soubory: {n}").format(n=len(errors)))
            self.status.setToolTip("\n".join(errors))
        else:
            self.status.setToolTip("")  # po návratu z offline nenechat starou chybu
        self._data_parts = parts

    def _on_checked(self) -> None:
        """Kontrola složky proběhla (i bez změn) → čas v řádku ukazuje, že data jsou čerstvá."""
        self._checked_at = datetime.now()
        self.status.setStyleSheet("")
        self.status.setText(" · ".join([_("Aktuální k {time}").format(time=f"{self._checked_at:%H:%M:%S}"), *self._data_parts]))

    def reload(self) -> None:
        """F5: načíst data hned (jinak každých `SYNC_INTERVAL_MS`)."""
        self.status.setText(_("Načítám…"))
        self.data.reload()

    def _update_legend(self, snapshot: Snapshot) -> None:
        """Naplní legendu projekty, stavy provozu a druhy nedostupnosti z aktuálních dat."""
        used = {t.project_id for t in snapshot.tests.values()}
        self.legend.set_data(snapshot.projects.items, snapshot.test_states.items, used, snapshot.downtime_kinds.items)
        # nové prvky legendy Qt rozvrhne až v další smyčce událostí – do té doby je sizeHint mylný
        QTimer.singleShot(0, self._fit_legend)

    def _fit_legend(self) -> None:
        """Šířka panelu legendy podle obsahu."""
        hint = self.legend.sizeHint()
        scrollbar = self._legend_scroll.verticalScrollBar().sizeHint().width()
        self.side.set_panel_width(hint.width() + scrollbar + 4)

    def _new_test(self, equipment_id: str, start: date, end: date,
                  day_times: dict[date, TimeRange] | None = None) -> None:
        """Nová rezervace: z Ganttu / rozvrhu dne se nejdřív zeptá, zda jde o nový test, nebo doplnění existujícího.

        `day_times` = čas z rozvrhu dne (jednodenní rezervace hodinového zařízení).
        """
        snapshot = self.last_snapshot
        if not self.gantt.cfg.editable or snapshot is None:
            return
        test_id = NEW_TEST
        if equipment_id:  # z Ganttu (Ctrl+N zakládá rovnou nový test)
            where = f"{self.equipment_name(equipment_id)}, {fmt_range(start, end)}"
            if day_times and (span := day_times.get(start)):
                where += f" {fmt_time(span.start)}–{fmt_time(span.end)}"
            test_id = choose_test(snapshot, where, self)
            if test_id is None:
                return
        if test_id == NEW_TEST:
            dialog = new_test_dialog(self.data, snapshot, equipment_id, start, end, self, day_times)
        else:
            dialog = add_to_test_dialog(self.data, snapshot, test_id, equipment_id, start, end, self, day_times)
        self._run_dialog(dialog)

    def _new_timed_test(self, equipment_id: str, span: TimeRange) -> None:
        """Rozvrh dne: tažení / dvojklik na prázdné místo → nový test (nebo rezervace k existujícímu) s časem."""
        day = self.day_page.view.day
        self._new_test(equipment_id, day, day, {day: span})

    def edit_test(self, res_id: str) -> None:
        """Dialog testu, ke kterému patří rezervace (dvojklik na blok)."""
        if self.gantt.cfg.editable and self.last_snapshot:
            if dialog := edit_dialog(self.data, self.last_snapshot, res_id, self):
                self._run_dialog(dialog)

    def _run_dialog(self, dialog: TestDialog) -> None:
        """Otevře dialog testu; co se v něm uložilo (i při částečném selhání), jde jako celek vrátit."""
        dialog.exec()
        if dialog.history:
            self.history.record(UndoEntry(_("úprava testu: {title}").format(title=dialog.title_for_history()), tuple(dialog.history)))
        dialog.deleteLater()  # jinak zůstane (dítě okna) připojený k signálům DataService

    def _show_block_menu(self, res_id: str, global_pos: QPoint) -> None:
        """Pravé tlačítko na bloku → kontextové menu."""
        if self.last_snapshot and (res := self.last_snapshot.reservations.get(res_id)):
            build_block_menu(self, res).exec(global_pos)

    def _show_equipment_menu(self, equipment_id: str, global_pos: QPoint) -> None:
        """Pravé tlačítko na názvu zařízení → rychlá změna stavu, úprava v Nastavení."""
        snapshot = self.last_snapshot
        equipment = next((e for e in snapshot.equipment.items if e.id == equipment_id), None) if snapshot else None
        if equipment is None:
            return
        menu = QMenu(self)
        menu.addSection(equipment.name)
        for status, label in EQUIPMENT_STATUS_LABELS.items():
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(equipment.status is status)
            if equipment.status is not status:
                action.triggered.connect(lambda _checked=False, s=status: self._set_equipment_status(equipment, s))
        menu.addSeparator()
        if equipment.hourly:
            menu.addAction(_("Rozvrh dne…"), lambda: self._show_day_view(equipment_id))
        menu.addAction(_("Přidat nedostupnost…"),
                       lambda: self.open_downtime(None, [equipment_id], date.today(), date.today()))
        menu.addAction(_("Upravit zařízení…"), lambda: self.open_admin("equipment", equipment_id))
        menu.exec(global_pos)

    def _show_downtime_menu(self, downtime_id: str, global_pos: QPoint) -> None:
        """Pravé tlačítko na nedostupném dni → úprava / smazání nedostupnosti."""
        snapshot = self.last_snapshot
        downtime = snapshot.downtimes.get(downtime_id) if snapshot else None
        if downtime is None:
            return
        what = describe_downtime(snapshot, downtime)
        menu = QMenu(self)
        menu.addSection(what)
        menu.addAction(_("Upravit nedostupnost…"), lambda: self.open_downtime(downtime))
        menu.addAction(_("Smazat nedostupnost"), lambda: self._delete_downtime(downtime, what))
        menu.exec(global_pos)

    def _delete_downtime(self, downtime: Downtime, what: str) -> None:
        """Smaže nedostupnost (příznak `cancelled`) po potvrzení."""
        if confirm_delete(self, what):
            self._downtime_saver.save(downtime, dataclasses.replace(downtime, cancelled=True), what,
                                      lambda ok: ok and self.statusBar().showMessage(_("Smazáno: {what}").format(what=what), 4000))

    def open_downtime(self, downtime: Downtime | None, equipment_ids: list[str] | None = None,
                      start: date | None = None, end: date | None = None) -> None:
        """Dialog nové nedostupnosti (zařízení a interval předvyplněné) nebo úpravy existující."""
        if self.gantt.cfg.editable and self.last_snapshot:
            today = date.today()
            dialog = DowntimeDialog(self.data, self.last_snapshot, downtime, equipment_ids or [], start or today,
                                    end or today, self)
            dialog.exec()
            dialog.deleteLater()

    def _set_equipment_status(self, equipment: Equipment, status: EquipmentStatus) -> None:
        """Uloží nový stav jednoho zařízení (souběžné změny seznamu se sloučí)."""
        if status is EquipmentStatus.RETIRED and QMessageBox.question(
                self, _("Vyřadit zařízení"),
                _("Vyřadit zařízení {name}? Zmizí z plánu, rezervace zůstanou; vrátit jde v Nastavení… → Zařízení.")
                .format(name=equipment.name)) != QMessageBox.StandardButton.Yes:
            return
        loaded = self.last_snapshot.equipment
        mine = [dataclasses.replace(e, status=status) if e.id == equipment.id else e for e in loaded.items]
        self._config_saver.save("equipment", loaded, mine, lambda ok, _cfg: ok and self.statusBar().showMessage(
            f"{equipment.name}: {EQUIPMENT_STATUS_LABELS[status]}", 4000))

    def open_admin(self, tab: str = "equipment", select_id: str = "") -> None:
        """Dialog Nastavení (jen při editaci, ne v TV režimu)."""
        if self.gantt.cfg.editable and self.last_snapshot:
            dialog = AdminDialog(self.data, self.last_snapshot, tab, select_id, self)
            dialog.exec()
            dialog.deleteLater()  # záložka Nedostupnost poslouchá sync – zavřený dialog nesmí žít dál

    def open_stats(self) -> None:
        """Okno statistik (pro kohokoli; počítá se z dat na disku včetně archivu)."""
        if self.last_snapshot:
            dialog = StatsDialog(self.data, self.last_snapshot, self)
            dialog.exec()
            dialog.deleteLater()  # poslouchá signály DataService – zavřený dialog nesmí žít dál

    def _test_title(self, res: Reservation) -> str:
        """Název testu, ke kterému rezervace patří (pro hlášky)."""
        test = self.last_snapshot.tests.get(res.test_id) if self.last_snapshot else None
        return test.title if test else _("(neznámý test)")

    def _set_day_time(self, res_id: str, span: TimeRange | None) -> None:
        """Rozvrh dne: přidělit / změnit čas rezervace ve zobrazeném dni, `None` = zrušit čas (zpět do pruhu)."""
        res = self.last_snapshot.reservations.get(res_id) if self.last_snapshot else None
        if res is None:
            return
        day = self.day_page.view.day
        times = dict(res.day_times)
        if span is None:
            times.pop(day, None)
            label = _("zrušení času: {title}")
        else:
            times[day] = span
            label = _("čas v rozvrhu: {title}")
        self.quick_edit([(res, {"day_times": times})], label.format(title=self._test_title(res)))

    def _reschedule_test(self, res_id: str, equipment_id: str, start: date, end: date) -> None:
        """Přetažený blok / okraj: při přetížení, poruše nebo nedostupnosti zařízení se zeptat, pak uložit."""
        snapshot = self.last_snapshot
        res = snapshot.reservations.get(res_id) if snapshot else None
        equipment = next((e for e in snapshot.equipment.items if e.id == equipment_id), None) if snapshot else None
        if res is None or equipment is None:
            return
        moved = dataclasses.replace(res, equipment_id=equipment_id, start_date=start, end_date=end)
        warnings = []
        if res.status is not ReservationStatus.CANCELLED:
            others = [r for r in snapshot.reservations.values() if r.equipment_id == equipment_id]
            if over := conflict_days(moved, others, equipment.capacity):
                warnings.append(_("překročí kapacitu zařízení {name} ({days} d)").format(name=equipment.name, days=len(over)))
        if equipment.status in (EquipmentStatus.BROKEN, EquipmentStatus.MAINTENANCE):
            warnings.append(_("zařízení {name} je v poruše / údržbě").format(name=equipment.name))
        if hits := overlapping(snapshot.downtimes.values(), equipment_id, start, end):
            kinds = {k.id: k.name for k in snapshot.downtime_kinds.items}
            warnings.append(_("zasáhne do nedostupnosti zařízení {name} ({what})").format(name=equipment.name, what=overlap_text(hits, kinds)))
        if warnings and QMessageBox.question(
            self, _("Změnit termín testu?"),
            _("Test „{title}“ po změně {warnings}.\n\nPřesto uložit?").format(
                title=self._test_title(res), warnings=_(" a ").join(warnings))
        ) != QMessageBox.StandardButton.Yes:
            self.gantt.set_data(snapshot)  # vrátit blok na původní místo
            return
        mine = changed_fields(res, moved, RESERVATION_FIELDS)
        resized = len(mine) == 1 and mine.keys() <= {"start_date", "end_date"}  # tažení za jeden okraj
        self.quick_edit([(res, mine)], (_("změna délky: {title}") if resized else _("přesun: {title}")).format(title=self._test_title(res)))

    def quick_edit(self, items: list[tuple[Reservation, dict]], label: str) -> None:
        """Změna jedné či více rezervací mimo dialog (přetažení, kontextové menu) jako jedna akce.

        `items` = (stav, ze kterého změna vychází, moje pole). Do historie Zpět jde, co se uložilo.
        """
        items = [(res, mine) for res, mine in items if mine]
        results: list[bool] = []
        saved: list[undo.RecordChange] = []

        def done_for(res: Reservation, mine: dict) -> Callable[[bool], None]:
            """Výsledek jednoho zápisu; po posledním zapsat akci do historie."""
            def done(ok: bool) -> None:
                results.append(ok)
                if ok:
                    saved.append(undo.edited("reservation", res, mine))
                if len(results) == len(items) and saved:
                    self.history.record(UndoEntry(label, tuple(saved)))
            return done

        for res, mine in items:
            self.quick_save("reservation", res, mine, done_for(res, mine))

    def quick_save(self, kind: str, loaded: Any, mine: dict, done: Callable[[bool], None] | None = None) -> None:
        """Uloží změnu mimo dialog (přetažení, Zpět/Znovu) – jen pole `mine` nad verzí `loaded`.

        `done(ok)` se zavolá po konečném výsledku (po sloučení / opakování; False = vzdáno).
        """
        request_id = self.data.save(kind, dataclasses.replace(loaded, **mine))
        self._quick[request_id] = _QuickOp(kind, loaded, mine, done)
        self.statusBar().showMessage(_("Ukládám…"))

    def _on_quick_saved(self, request_id: str, obj: object) -> None:
        """Rychlá úprava uložena (data se obnoví samy)."""
        if (op := self._quick.pop(request_id, None)) is None:
            return
        self.statusBar().showMessage(_("Uloženo: {what}").format(what=self._describe(op.kind, obj)), 4000)
        if op.done:
            op.done(True)

    def _on_quick_failed(self, request_id: str, kind: str, message: str, current: object) -> None:
        """Rychlá úprava neprošla: cizí změnu jiných polí sloučit, při kolizi se zeptat,
        u zámku / výpadku nabídnout opakování, jinak vrátit blok podle disku."""
        op = self._quick.pop(request_id, None)
        if op is None:
            return
        self.statusBar().clearMessage()
        what = self._describe(op.kind, op.loaded)
        fields, labels = (RESERVATION_FIELDS, RESERVATION_FIELD_LABELS) if op.kind == "reservation" \
            else (TEST_FIELDS, TEST_FIELD_LABELS)
        if kind == ds.CONFLICT:
            merged, collisions = merge_onto(current, op.loaded, op.mine)
            names = ", ".join(labels[n] for n in collisions)
            if not collisions or ask_overwrite(
                self, _("Záznam mezitím změnil někdo jiný"),
                _("{what}\n\n{who} mezitím změnil: {fields}.\n\nPřepsat vaší změnou, nebo ponechat jeho verzi?")
                .format(what=what, who=who_when(current), fields=names),
            ):
                self.quick_save(op.kind, current, changed_fields(current, merged, fields), op.done)
                return
        elif kind == ds.NOT_FOUND:
            QMessageBox.warning(self, _("Neuloženo"), failure_text(kind, message, what))
        elif ask_retry(self, _("Neuloženo"), failure_text(kind, message, what)):  # LOCKED, IO
            self.quick_save(op.kind, op.loaded, op.mine, op.done)
            return
        if op.done:
            op.done(False)
        if self.last_snapshot:
            self.gantt.set_data(self.last_snapshot)  # blok zpět podle dat z disku
            self.day_page.set_data(self.last_snapshot)

    def _describe(self, kind: str, record: Any) -> str:
        """Popis záznamu do hlášek: test „X“, u rezervace i se zařízením."""
        if kind == "test":
            return _("Test „{title}“").format(title=record.title)
        return _("Test „{title}“ ({equipment})").format(title=self._test_title(record),
                                                        equipment=self.equipment_name(record.equipment_id))

    def equipment_name(self, equipment_id: str) -> str:
        """Název zařízení pro hlášky."""
        items = self.last_snapshot.equipment.items if self.last_snapshot else []
        return next((e.name for e in items if e.id == equipment_id), equipment_id)

    def _on_failed(self, message: str) -> None:
        """Složka nedostupná – ponechat poslední data a zobrazit varování (zkouší se dál každý sync)."""
        self.status.setStyleSheet(f"color: {config.OVERLOAD_TEXT}; font-weight: bold;")
        since = _("data z {time}").format(time=f"{self._checked_at:%H:%M:%S}") if self._checked_at else _("žádná data")
        self.status.setText(_("⚠ Offline – sdílená složka není dostupná, zobrazena {since}; úpravy se teď neuloží.")
                            .format(since=since))
        self.status.setToolTip(f"{datetime.now():%H:%M:%S} {message}")

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 – Qt API
        """Zastaví časovač a synchronizační vlákno před zavřením okna."""
        self._timer.stop()
        self.gantt.card.close()
        self.data.stop()
        super().closeEvent(event)
