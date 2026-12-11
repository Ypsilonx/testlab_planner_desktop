"""Hlavní okno: lišta, Ganttův diagram, stavový řádek a periodická synchronizace."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import QLabel, QMainWindow, QScrollArea, QToolBar

from lab_scheduler import config
from lab_scheduler.storage import Snapshot, Storage
from lab_scheduler.ui.data_service import DataService
from lab_scheduler.ui.gantt_view import GanttView
from lab_scheduler.ui.legend import LegendWidget
from lab_scheduler.ui.side_panel import SlideOutHost
from lab_scheduler.ui.test_dialog import TestDialog, new_draft


class MainWindow(QMainWindow):
    """Hlavní okno plánovače."""

    def __init__(self, storage: Storage, tv_mode: bool) -> None:
        super().__init__()
        self.setWindowTitle(f"Plánovač zkušebny – {storage.root}")
        self.resize(1400, 800)

        self.gantt = GanttView(config.TV if tv_mode else config.DESKTOP)
        self._settings = QSettings("LabScheduler", "LabScheduler")  # lokální předvolby (registr Windows)
        self._build_legend()
        self._build_toolbar(tv_mode)
        self.status = QLabel("Načítám…")
        self.gantt.card.folder_failed.connect(lambda msg: self.statusBar().showMessage(msg, 10000))
        self.statusBar().addWidget(self.status, 1)
        self._first_load = True
        self._last_snapshot: Snapshot | None = None

        self.data = DataService(storage, self)
        self.data.data_loaded.connect(self._on_data)
        self.data.failed.connect(self._on_failed)
        self.gantt.create_requested.connect(self._new_test)
        self.gantt.edit_requested.connect(self._edit_test)

        self._timer = QTimer(self)
        self._timer.setInterval(config.SYNC_INTERVAL_MS)
        self._timer.timeout.connect(self.data.poll)
        self._timer.start()
        self.data.poll()

        self._apply_mode(tv_mode)

    def _build_toolbar(self, tv_mode: bool) -> None:
        """Lišta s navigací a přepínačem TV režimu."""
        self.toolbar = QToolBar("Navigace")
        self.toolbar.setMovable(False)
        self.addToolBar(self.toolbar)

        new_test = QAction("Nový test", self, shortcut=QKeySequence("Ctrl+N"))
        new_test.setToolTip("Nový test (Ctrl+N); také dvojklik nebo tažení přes prázdné dny v řádku zařízení")
        new_test.triggered.connect(lambda: self._new_test("", date.today(), date.today() + timedelta(days=6)))
        today = QAction("Dnes", self, shortcut=QKeySequence("Home"))
        today.triggered.connect(self.gantt.scroll_to_today)
        zoom_in = QAction("Přiblížit", self, shortcut=QKeySequence.StandardKey.ZoomIn)
        zoom_in.triggered.connect(lambda: self.gantt.zoom(1.25))
        zoom_out = QAction("Oddálit", self, shortcut=QKeySequence.StandardKey.ZoomOut)
        zoom_out.triggered.connect(lambda: self.gantt.zoom(1 / 1.25))
        self.tv_action = QAction("TV režim", self, shortcut=QKeySequence("F11"), checkable=True)
        self.tv_action.setChecked(tv_mode)
        self.tv_action.toggled.connect(self._apply_mode)
        self.legend_action = QAction("Legenda", self, shortcut=QKeySequence("F2"), checkable=True)
        self.legend_action.setToolTip("Připnout / odepnout legendu (F2); bez připnutí se vysune najetím na pravý okraj")
        self.legend_action.setChecked(self.side.is_pinned())
        self.legend_action.toggled.connect(lambda checked: self.side.set_pinned(checked))
        for action in (new_test, today, zoom_in, zoom_out, self.legend_action, self.tv_action):
            self.toolbar.addAction(action)
            self.addAction(action)  # zkratky fungují i při skryté liště (TV režim)

    def _build_legend(self) -> None:
        """Legenda ve vysouvacím panelu vpravo (desktop i TV); připnutí si aplikace pamatuje."""
        self.legend = LegendWidget()
        self._legend_scroll = QScrollArea()
        self._legend_scroll.setWidget(self.legend)
        self._legend_scroll.setWidgetResizable(True)
        self._legend_scroll.setFrameShape(QScrollArea.Shape.NoFrame)

        pinned = self._settings.value("legend_pinned", False, type=bool)
        self.side = SlideOutHost(self.gantt, "Legenda", pinned=pinned)
        self.side.set_content(self._legend_scroll)
        self.side.pinned_changed.connect(self._on_legend_pinned)
        self.setCentralWidget(self.side)

    def _on_legend_pinned(self, pinned: bool) -> None:
        """Panel připnut/odepnut (i jazýčkem nebo 📌) → sladit tlačítko a zapamatovat si volbu."""
        self.legend_action.setChecked(pinned)
        self._settings.setValue("legend_pinned", pinned)

    def _apply_mode(self, tv_mode: bool) -> None:
        """Přepne Desktop / TV režim (TV: celá obrazovka, skrytá lišta, větší písmo)."""
        self.toolbar.setVisible(not tv_mode)
        cfg = config.TV if tv_mode else config.DESKTOP
        self.legend.set_font_pt(cfg.font_pt)
        if self._last_snapshot:
            self._update_legend(self._last_snapshot)
        if tv_mode:
            self.showFullScreen()
        else:
            self.showNormal()
        self.gantt.set_config(cfg)

    def _on_data(self, snapshot: Snapshot) -> None:
        """Nová data ze synchronizace → překreslit Gantt a aktualizovat stavový řádek."""
        reservations, errors = snapshot.reservations, snapshot.errors
        self.gantt.set_data(snapshot)
        self._last_snapshot = snapshot
        self._update_legend(snapshot)
        if self._first_load:
            self.gantt.scroll_to_today()
            self._first_load = False
        parts = [f"Aktualizováno {datetime.now():%H:%M:%S}", f"{len(reservations)} rezervací"]
        if self.gantt.orphans:
            parts.append(f"{len(self.gantt.orphans)} na neznámém zařízení")
        if errors:
            parts.append(f"poškozené soubory: {len(errors)}")
            self.status.setToolTip("\n".join(errors))
        self.status.setStyleSheet("")
        self.status.setText(" · ".join(parts))

    def _update_legend(self, snapshot: Snapshot) -> None:
        """Naplní legendu projekty a stavy provozu z aktuálních dat."""
        used = {r.project_id for r in snapshot.reservations.values()}
        self.legend.set_data(snapshot.projects.items, snapshot.test_states.items, used)
        # nové prvky legendy Qt rozvrhne až v další smyčce událostí – do té doby je sizeHint mylný
        QTimer.singleShot(0, self._fit_legend)

    def _fit_legend(self) -> None:
        """Šířka panelu legendy podle obsahu."""
        hint = self.legend.sizeHint()
        scrollbar = self._legend_scroll.verticalScrollBar().sizeHint().width()
        self.side.set_panel_width(hint.width() + scrollbar + 4)

    def _new_test(self, equipment_id: str, start: date, end: date) -> None:
        """Otevře dialog nového testu předvyplněný zařízením a termínem."""
        if self.gantt.cfg.editable and self._last_snapshot:
            TestDialog(self.data, self._last_snapshot, new_draft(equipment_id, start, end), True, self).exec()

    def _edit_test(self, res_id: str) -> None:
        """Otevře dialog úpravy testu z posledních načtených dat."""
        res = self._last_snapshot.reservations.get(res_id) if self._last_snapshot else None
        if self.gantt.cfg.editable and res:
            TestDialog(self.data, self._last_snapshot, res, False, self).exec()

    def _on_failed(self, message: str) -> None:
        """Složka nedostupná – ponechat poslední data a zobrazit varování."""
        self.status.setStyleSheet(f"color: {config.OVERLOAD_TEXT}; font-weight: bold;")
        self.status.setText(f"Offline – zobrazen poslední načtený stav ({datetime.now():%H:%M:%S}): {message}")

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 – Qt API
        """Zastaví časovač a synchronizační vlákno před zavřením okna."""
        self._timer.stop()
        self.gantt.card.close()
        self.data.stop()
        super().closeEvent(event)
