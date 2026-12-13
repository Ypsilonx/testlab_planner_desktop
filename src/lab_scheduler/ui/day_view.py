"""Pohled Den: rozvrh hodinových zařízení na jeden den (osa 0–24 h po čtvrthodinách).

Shora dolů: pruh nerozvržených rezervací (bez přiděleného času, seskupené podle zařízení),
hlavička hodin a řádky zařízení s rozvrženými bloky. Pozadí, mřížka a popisky se kreslí
v `drawBackground`, bloky jsou položky scény (`ReservationItem` jako v Ganttu), čára aktuálního
času v `drawForeground`. Pohled je jen na počítači – v TV režimu ho hlavní okno nenabízí.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from lab_scheduler import config
from lab_scheduler.config import DayViewConfig
from lab_scheduler.day_schedule import assign_lanes, day_reservations, fmt_time, peak_conflicts, peak_load, time_of
from lab_scheduler.i18n import _, fmt_date, weekday_short
from lab_scheduler.models import Equipment, Reservation
from lab_scheduler.storage import Snapshot
from lab_scheduler.ui.block_info import InfoIndex
from lab_scheduler.ui.day_axis import TimeAxis
from lab_scheduler.ui.equipment_card import paint_equipment_card
from lab_scheduler.ui.popup_card import PopupCard
from lab_scheduler.ui.reservation_item import ReservationItem

_BAND_GAP = 6.0  # px mezi bloky v pruhu nerozvržených


@dataclass
class _Row:
    """Řádek zařízení na ose: rozvržené rezervace, jejich podřádky a souběh nad kapacitou."""

    equipment: Equipment
    top: float
    height: float
    timed: list[Reservation] = field(default_factory=list)
    lanes: dict[str, int] = field(default_factory=dict)
    conflicts: set[str] = field(default_factory=set)  # id rezervací v okamžiku nad kapacitou
    peak: int = 0  # nejvyšší souběžně obsazené sloty


@dataclass
class _BandRow:
    """Řádek pruhu nerozvržených: rezervace jednoho zařízení bez času v daný den."""

    equipment: Equipment
    top: float
    height: float
    items: list[Reservation]


class DayView(QGraphicsView):
    """Rozvrh jednoho dne; data přes `set_data`, den přes `set_day`."""

    def __init__(self, cfg: DayViewConfig = config.DAY_VIEW, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.cfg = cfg  # `ReservationItem` čte `cfg.label_width`
        self.day = date.today()
        self.axis = TimeAxis.fit(cfg.label_width, 800, cfg.focus_start, cfg.focus_end, cfg.focus_ratio,
                                 cfg.min_hour_width)
        self._snapshot: Snapshot | None = None
        self._index: InfoIndex | None = None
        self.rows: list[_Row] = []
        self.band: list[_BandRow] = []
        self._header_top = 0.0
        self._items: dict[str, ReservationItem] = {}
        self.card = PopupCard()
        self.card.set_style(cfg.font_pt, cfg.card_width)
        self.viewport().setMouseTracking(True)
        self.font_block = QFont("Segoe UI", cfg.font_pt)
        self.font_header = QFont("Segoe UI", max(cfg.font_pt - 1, 7))
        self.font_eq_name = QFont(config.LABEL_FONT, cfg.font_pt + 1, QFont.Weight.DemiBold)
        self.font_eq_small = QFont("Segoe UI", max(cfg.font_pt - 1, 7))

    # --- veřejné API ------------------------------------------------------

    def set_data(self, snapshot: Snapshot) -> None:
        """Nahradí zobrazená data a překreslí."""
        self._snapshot = snapshot
        self._index = InfoIndex(snapshot)
        self._rebuild()

    def set_day(self, day: date) -> None:
        """Zobrazí rozvrh dne `day`."""
        if day != self.day:
            self.day = day
            self._rebuild()

    def has_rows(self) -> bool:
        """Je co zobrazit (aspoň jedno hodinové zařízení)."""
        return bool(self.rows)

    # --- rozvržení --------------------------------------------------------

    def _rebuild(self) -> None:
        """Přepočte osu podle šířky okna, rozvržení řádků a znovu vytvoří bloky."""
        cfg = self.cfg
        self.axis = TimeAxis.fit(cfg.label_width, self.viewport().width() - cfg.label_width - 2,
                                 cfg.focus_start, cfg.focus_end, cfg.focus_ratio, cfg.min_hour_width)
        self.rows, self.band = [], []
        scene = self.scene()
        scene.clear()
        self._items = {}
        if self._snapshot is None:
            return
        by_equipment = {e.id: e for e in self._snapshot.equipment.items}
        groups = day_reservations(self._snapshot.equipment.items, self._snapshot.reservations.values(), self.day)

        per_line = max(int((self.axis.right - self.axis.left + _BAND_GAP) // (cfg.chip_width + _BAND_GAP)), 1)
        y = 0.0
        for eq_id, items in groups.items():
            waiting = [r for r in items if time_of(r, self.day) is None]
            if waiting:
                lines = math.ceil(len(waiting) / per_line)
                height = lines * (cfg.lane_height + cfg.row_padding) + cfg.row_padding
                self.band.append(_BandRow(by_equipment[eq_id], y, height, waiting))
                y += height
        self._header_top = y
        y += cfg.header_height
        for eq_id, items in groups.items():
            eq = by_equipment[eq_id]
            timed = [r for r in items if time_of(r, self.day) is not None]
            lanes = assign_lanes(timed, self.day)
            n_lanes = max([*lanes.values(), 0]) + 1
            height = max(n_lanes * cfg.lane_height + 2 * cfg.row_padding, 2 * cfg.lane_height)
            self.rows.append(_Row(eq, y, height, timed, lanes, peak_conflicts(timed, self.day, eq.capacity),
                                  peak_load(timed, self.day)))
            y += height
        scene.setSceneRect(0, 0, self.axis.right + 1, y + 1)

        for band in self.band:
            for i, res in enumerate(band.items):
                line, col = divmod(i, per_line)
                item = ReservationItem(self._index.info(res), cfg.chip_width, cfg.lane_height, self.font_block)
                item.setPos(self.axis.left + col * (cfg.chip_width + _BAND_GAP),
                            band.top + cfg.row_padding + line * (cfg.lane_height + cfg.row_padding))
                self._add(item)
        for row in self.rows:
            for res in row.timed:
                span = time_of(res, self.day)
                x0, x1 = self.axis.x_of(span.start), self.axis.x_of(span.end)
                info = self._index.info(res)
                text = f"{fmt_time(span.start)}–{fmt_time(span.end)} {info.label}"
                item = ReservationItem(info, x1 - x0, cfg.lane_height, self.font_block, text)
                item.setPos(x0, row.top + cfg.row_padding + row.lanes[res.id] * cfg.lane_height)
                self._add(item)

        shown = self._items.get(self.card.current_key or "")
        self.card.refresh((lambda: shown.card(True)) if shown else None)
        self.viewport().update()

    def _add(self, item: ReservationItem) -> None:
        """Přidá blok do scény a zapamatuje si ho podle id rezervace."""
        self.scene().addItem(item)
        self._items[item.res.id] = item

    # --- kreslení ---------------------------------------------------------

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:  # noqa: N802 – Qt API
        """Pruh nerozvržených, hlavička hodin, mimopracovní hodiny, souběh nad kapacitou, mřížka a karty zařízení."""
        cfg, axis = self.cfg, self.axis
        painter.fillRect(rect, QColor("white"))
        right = axis.right
        rows_top = self._header_top + cfg.header_height
        bottom = self.rows[-1].top + self.rows[-1].height if self.rows else rows_top

        for band in self.band:
            painter.fillRect(QRectF(0, band.top, right, band.height), QColor(config.DAY_UNSCHEDULED_BG))
            self._draw_band_label(painter, band)
        if self.band:
            painter.setPen(QPen(QColor(config.GRID_WEEK), 1))
            painter.drawLine(QPointF(0, self._header_top), QPointF(right, self._header_top))

        off = QColor(config.DAY_OFF_HOURS_BG)
        painter.fillRect(QRectF(axis.left, rows_top, axis.x_of(axis.focus_start) - axis.left, bottom - rows_top), off)
        painter.fillRect(QRectF(axis.x_of(axis.focus_end), rows_top, right - axis.x_of(axis.focus_end),
                                bottom - rows_top), off)

        over = QColor(config.OVERBOOKED_BG)
        for row in self.rows:
            for res in row.timed:
                if res.id in row.conflicts:
                    span = time_of(res, self.day)
                    x0 = axis.x_of(span.start)
                    painter.fillRect(QRectF(x0, row.top, axis.x_of(span.end) - x0, row.height), over)

        quarter_pen = QPen(QColor(config.GRID_DAY), 0, Qt.PenStyle.DotLine)
        hour_pen = QPen(QColor(config.GRID_DAY), 0)
        for minutes in range(0, 24 * 60 + 1, cfg.step_min):
            x = axis.x_of(minutes)
            if minutes % 60 == 0:
                painter.setPen(hour_pen)
            elif axis.x_of(minutes + cfg.step_min) - x >= 8:  # čtvrthodiny jen tam, kde nesplývají
                painter.setPen(quarter_pen)
            else:
                continue
            painter.drawLine(QPointF(x, rows_top), QPointF(x, bottom))
        painter.setPen(QPen(QColor(config.GRID_DAY), 0))
        for row in self.rows:
            y = row.top + row.height
            painter.drawLine(QPointF(0, y), QPointF(right, y))

        self._draw_header(painter)
        m = config.LABEL_CARD_MARGIN
        for row in self.rows:
            paint_equipment_card(painter, QRectF(m, row.top + m, cfg.label_width - 2 * m, row.height - 2 * m),
                                 row.equipment, row.peak, self.font_eq_name, self.font_eq_small, cfg.font_pt)

    def _draw_band_label(self, painter: QPainter, band: _BandRow) -> None:
        """Popisek řádku pruhu nerozvržených v levém sloupci."""
        cfg = self.cfg
        box = QRectF(10, band.top, cfg.label_width - 16, band.height)
        metrics = QFontMetrics(self.font_header)
        painter.setFont(self.font_header)
        painter.setPen(QColor(config.CARD_MUTED))
        text = _("Nerozvrženo · {name}").format(name=band.equipment.name)
        painter.drawText(box, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(box.width())))

    def _draw_header(self, painter: QPainter) -> None:
        """Hlavička: den vlevo, hodiny na ose (popisky jen tam, kde se vejdou)."""
        cfg, axis = self.cfg, self.axis
        top, height = self._header_top, cfg.header_height
        painter.fillRect(QRectF(0, top, axis.right, height), QColor(config.HEADER_BG))
        painter.setFont(self.font_header)
        metrics = QFontMetrics(self.font_header)
        painter.setPen(QColor(config.HEADER_TEXT))
        painter.drawText(QRectF(10, top, cfg.label_width - 16, height),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         f"{weekday_short(self.day)} {fmt_date(self.day)}")
        last_right = -math.inf
        for hour in range(25):
            x = axis.x_of(hour * 60)
            painter.setPen(QPen(QColor(config.GRID_WEEK), 1))
            painter.drawLine(QPointF(x, top + height * 0.6), QPointF(x, top + height))
            # pracovní doba „06:00“ (vejde-li se), mimo ni jen číslo hodiny
            in_focus = axis.focus_start <= hour * 60 <= axis.focus_end
            text = fmt_time(hour * 60) if in_focus and axis.focus_hour >= metrics.horizontalAdvance("00:00") + 6 \
                else str(hour)
            width = metrics.horizontalAdvance(text)
            if x - width / 2 > last_right + 4 and x + width / 2 <= axis.right + 2:
                painter.setPen(QColor(config.HEADER_TEXT))
                painter.drawText(QRectF(x - width / 2, top, width, height * 0.6), Qt.AlignmentFlag.AlignCenter, text)
                last_right = x + width / 2
        painter.setPen(QPen(QColor(config.GRID_WEEK), 1))
        painter.drawLine(QPointF(0, top + height), QPointF(axis.right, top + height))
        painter.drawLine(QPointF(cfg.label_width, top), QPointF(cfg.label_width, top + height))

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:  # noqa: N802 – Qt API
        """Čára aktuálního času (jen u dneška)."""
        now = datetime.now()
        if self.day != now.date() or not self.rows:
            return
        x = self.axis.x_of(now.hour * 60 + now.minute)
        bottom = self.rows[-1].top + self.rows[-1].height
        painter.setPen(QPen(QColor(config.TODAY_LINE), 2))
        painter.drawLine(QPointF(x, self._header_top), QPointF(x, bottom))

    # --- události ---------------------------------------------------------

    def resizeEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Osa se přizpůsobí šířce okna."""
        super().resizeEvent(event)
        self._rebuild()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Najetí na blok → karta s detaily testu, mimo blok → zavřít."""
        super().mouseMoveEvent(event)
        item = next((i for i in self.items(event.position().toPoint()) if isinstance(i, ReservationItem)), None)
        if item is None:
            self.card.unhover()
        else:
            self.card.hover(item.res.id, lambda: item.card(True), event.globalPosition().toPoint())

    def leaveEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Myš opustila pohled – karta se zavře."""
        self.card.unhover()
        super().leaveEvent(event)


class DayPage(QWidget):
    """Stránka pohledu Den: přepínač Včera / Dnes / Zítra / Pozítří nad `DayView`.

    Den se drží jako posun od dneška – po půlnoci se „Dnes“ sám posune na nový den.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.view = DayView()
        self._offset = 0
        bar = QHBoxLayout()
        bar.setContentsMargins(6, 4, 6, 4)
        self._group = QButtonGroup(self)
        choices = {-1: _("Včera"), 0: _("Dnes"), 1: _("Zítra"), 2: _("Pozítří")}  # posun od dneška → popisek
        for offset, label in choices.items():
            button = QToolButton(text=label, checkable=True)
            button.setChecked(offset == 0)
            self._group.addButton(button, offset)
            bar.addWidget(button)
        self._group.idClicked.connect(self.select_offset)
        bar.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(bar)
        layout.addWidget(self.view, 1)

        # čára času se posouvá sama; po půlnoci se přepne i den
        self._timer = QTimer(self, interval=config.NOW_LINE_INTERVAL_MS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_data(self, snapshot: Snapshot) -> None:
        """Nová data ze synchronizace."""
        self.view.set_data(snapshot)

    def select_offset(self, offset: int) -> None:
        """Zobrazí den `dnes + offset` (−1 = včera … 2 = pozítří)."""
        self._offset = offset
        self._group.button(offset).setChecked(True)
        self.view.set_day(date.today() + timedelta(days=offset))

    def _tick(self) -> None:
        """Po minutě: posunout čáru času, po půlnoci přepnout den."""
        self.view.set_day(date.today() + timedelta(days=self._offset))
        self.view.viewport().update()
