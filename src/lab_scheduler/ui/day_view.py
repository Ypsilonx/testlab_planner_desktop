"""Pohled Den: rozvrh jednoho hodinového zařízení na jeden den (osa 0–24 h po čtvrthodinách).

Otevírá se ikonou ⏱ u zařízení v Ganttu. Shora dolů: pruh nerozvržených rezervací (bez přiděleného
času), hlavička hodin a řádek zařízení s rozvrženými bloky; vpravo panel s detaily vybraného testu.
Pozadí, mřížka a popisky se kreslí v `drawBackground`, bloky jsou položky scény (`ReservationItem`
jako v Ganttu), čára aktuálního času v `drawForeground`. Jen na počítači – v TV režimu se nenabízí.
"""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QGraphicsScene,
    QGraphicsView,
    QApplication,
    QHBoxLayout,
    QMenu,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from lab_scheduler import config
from lab_scheduler.config import DayViewConfig
from lab_scheduler.day_schedule import assign_lanes, day_reservations, fmt_time, peak_conflicts, peak_load, time_of
from lab_scheduler.i18n import _, fmt_date, weekday_short
from lab_scheduler.models import MINUTES_PER_DAY, Equipment, Reservation, TimeRange
from lab_scheduler.storage import Snapshot
from lab_scheduler.ui.block_info import BlockInfo, InfoIndex
from lab_scheduler.ui.day_axis import TimeAxis
from lab_scheduler.ui.day_details import DetailPanel
from lab_scheduler.ui.equipment_card import paint_equipment_card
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
    card_height: float = 0.0  # výška karty zařízení (jen část řádku s bloky, řádek sám vyplní okno)


@dataclass
class _Band:
    """Pruh nerozvržených: rezervace zařízení bez času v daný den."""

    top: float
    height: float
    items: list[Reservation]


@dataclass
class _Drag:
    """Rozběhnuté tažení bloku: `mode` "place" = z pruhu na osu, "move" = posun, "left" / "right" = délka.

    `start` / `end` = kam by se blok umístil (minuty od půlnoci, po krocích mřížky).
    """

    item: ReservationItem
    mode: str
    press: QPoint  # místo stisku (viewport) – tažení začne až po pohybu o kus dál
    grab: int  # o kolik minut za začátkem bloku uživatel blok chytil (posun)
    start: int
    end: int
    home: QPointF  # původní poloha bloku (zrušení tažení)
    home_width: float
    active: bool = False


class DayView(QGraphicsView):
    """Rozvrh jednoho zařízení na jeden den; data přes `set_data`, výběr přes `set_equipment` / `set_day`.

    Klik na blok ho vybere (`selection_changed` s id rezervace, prázdné = nic). Úpravy jen ohlašuje
    signály – uloží je hlavní okno: tažení z pruhu / bloku / okraje → `time_requested` s novým časem,
    menu „Zrušit čas“ → `time_requested` s None, dvojklik / „Upravit test…“ → `edit_requested`,
    tažení / dvojklik přes prázdné místo osy → `create_requested` (nový test s časem).
    """

    selection_changed = Signal(str)
    time_requested = Signal(str, object)  # id rezervace, TimeRange | None (zrušit čas) – pro den `self.day`
    edit_requested = Signal(str)  # id rezervace
    create_requested = Signal(str, object)  # id zařízení, TimeRange – pro den `self.day`

    def __init__(self, cfg: DayViewConfig = config.DAY_VIEW, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.cfg = cfg  # `ReservationItem` čte `cfg.label_width`
        self.day = date.today()
        self.equipment_id = ""
        self.hourly_ids: list[str] = []  # hodinová zařízení (bez vyřazených) v pořadí z konfigurace
        self.axis = TimeAxis.fit(cfg.label_width, 800, cfg.focus_start, cfg.focus_end, cfg.focus_ratio,
                                 cfg.min_hour_width)
        self._snapshot: Snapshot | None = None
        self._index: InfoIndex | None = None
        self.row: _Row | None = None
        self.band: _Band | None = None
        self._header_top = 0.0
        self._items: dict[str, ReservationItem] = {}
        self.selected = ""  # id vybrané rezervace
        self._drag: _Drag | None = None
        self._pick: tuple[int, int] | None = None  # výběr času tažením přes prázdné místo: (stisk, myš) v minutách
        self._deferred: Snapshot | None = None  # data ze syncu, která přišla během tažení
        self.viewport().setMouseTracking(True)  # kurzor změny délky nad okrajem bloku
        self.font_block = QFont("Segoe UI", cfg.font_pt)
        self.font_header = QFont("Segoe UI", max(cfg.font_pt - 1, 7))
        self.font_eq_name = QFont(config.LABEL_FONT, cfg.font_pt + 1, QFont.Weight.DemiBold)
        self.font_eq_small = QFont("Segoe UI", max(cfg.font_pt - 1, 7))

    # --- veřejné API ------------------------------------------------------

    def set_data(self, snapshot: Snapshot) -> None:
        """Nahradí zobrazená data a překreslí (výběr zůstane, pokud rezervace dál v rozvrhu je).

        Během tažení se data jen odloží – překreslení by tažený blok vrátilo na původní místo.
        """
        if self._drag is not None:
            self._deferred = snapshot
            return
        self._snapshot = snapshot
        self._index = InfoIndex(snapshot)
        self._rebuild()

    def set_day(self, day: date) -> None:
        """Zobrazí rozvrh dne `day`."""
        if day != self.day and self._drag is None:
            self.day = day
            self._rebuild()

    def set_equipment(self, equipment_id: str) -> None:
        """Zobrazí rozvrh zařízení `equipment_id`."""
        if equipment_id != self.equipment_id:
            self.cancel_drag()
            self.equipment_id = equipment_id
            self._rebuild()

    def cancel_drag(self) -> bool:
        """Zruší rozběhnuté tažení bloku i výběr času (Esc, přepnutí zařízení); vrací, zda nějaké běželo."""
        if self._pick is not None:
            self._pick = None
            self.viewport().update()
            return True
        if self._drag is None:
            return False
        self._drag = None
        self.viewport().unsetCursor()
        self._apply_deferred_or_rebuild()
        return True

    def _apply_deferred_or_rebuild(self) -> None:
        """Po tažení: překreslit podle dat (i těch, která mezitím přišla ze syncu)."""
        if self._deferred is not None:
            snapshot, self._deferred = self._deferred, None
            self.set_data(snapshot)
        else:
            self._rebuild()

    def selected_info(self) -> BlockInfo | None:
        """Údaje vybrané rezervace (pro panel s detaily); None = nic vybráno."""
        item = self._items.get(self.selected)
        return item.info if item else None

    # --- rozvržení --------------------------------------------------------

    def _rebuild(self) -> None:
        """Přepočte osu podle šířky okna, rozvržení a znovu vytvoří bloky."""
        cfg = self.cfg
        self.axis = TimeAxis.fit(cfg.label_width, self.viewport().width() - cfg.label_width - 2,
                                 cfg.focus_start, cfg.focus_end, cfg.focus_ratio, cfg.min_hour_width)
        self.row, self.band = None, None
        self.scene().clear()
        self._items = {}
        if self._snapshot is not None:
            self._layout(self._snapshot)
        if self.selected and self.selected not in self._items:
            self._select("")
        elif item := self._items.get(self.selected):
            item.set_highlighted(True)
            self.selection_changed.emit(self.selected)  # panel dostane čerstvá data
        self.viewport().update()

    def _layout(self, snapshot: Snapshot) -> None:
        """Rozvrhne pruh nerozvržených, hlavičku a řádek zařízení a vytvoří bloky."""
        cfg = self.cfg
        groups = day_reservations(snapshot.equipment.items, snapshot.reservations.values(), self.day)
        self.hourly_ids = list(groups)
        eq = next((e for e in snapshot.equipment.items if e.id == self.equipment_id), None)
        if eq is None or self.equipment_id not in groups:
            return
        items = groups[self.equipment_id]

        per_line = max(int((self.axis.right - self.axis.left + _BAND_GAP) // (cfg.chip_width + _BAND_GAP)), 1)
        waiting = [r for r in items if time_of(r, self.day) is None]
        y = 0.0
        if waiting:
            height = math.ceil(len(waiting) / per_line) * (cfg.lane_height + cfg.row_padding) + cfg.row_padding
            self.band = _Band(y, height, waiting)
            y += height
        self._header_top = y
        y += cfg.header_height
        timed = [r for r in items if time_of(r, self.day) is not None]
        lanes = assign_lanes(timed, self.day)
        n_lanes = max([*lanes.values(), 0]) + 1
        card_height = max(n_lanes * cfg.lane_height + 2 * cfg.row_padding, 2 * cfg.lane_height)
        # řádek vyplní zbytek okna – rozvrh je jedna souvislá plocha (víc podřádků → posuvník)
        height = max(card_height, self.viewport().height() - y - 2)
        self.row = _Row(eq, y, height, timed, lanes, peak_conflicts(timed, self.day, eq.capacity),
                        peak_load(timed, self.day), card_height)
        self.scene().setSceneRect(0, 0, self.axis.right + 1, y + height + 1)

        for i, res in enumerate(waiting):
            line, col = divmod(i, per_line)
            item = ReservationItem(self._index.info(res), cfg.chip_width, cfg.lane_height, self.font_block)
            item.setPos(self.axis.left + col * (cfg.chip_width + _BAND_GAP),
                        self.band.top + cfg.row_padding + line * (cfg.lane_height + cfg.row_padding))
            self._add(item)
        for res in timed:
            span = time_of(res, self.day)
            x0, x1 = self.axis.x_of(span.start), self.axis.x_of(span.end)
            info = self._index.info(res)
            item = ReservationItem(info, x1 - x0, cfg.lane_height, self.font_block,
                                   f"{fmt_time(span.start)}–{fmt_time(span.end)} {info.label}")
            item.setPos(x0, y + cfg.row_padding + lanes[res.id] * cfg.lane_height)
            self._add(item)

    def _add(self, item: ReservationItem) -> None:
        """Přidá blok do scény a zapamatuje si ho podle id rezervace."""
        self.scene().addItem(item)
        self._items[item.res.id] = item

    def _select(self, res_id: str) -> None:
        """Vybere blok (obrys) a ohlásí změnu výběru."""
        if old := self._items.get(self.selected):
            old.set_highlighted(False)
        self.selected = res_id
        if new := self._items.get(res_id):
            new.set_highlighted(True)
        self.selection_changed.emit(res_id)

    # --- kreslení ---------------------------------------------------------

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:  # noqa: N802 – Qt API
        """Pruh nerozvržených, hlavička hodin, mimopracovní hodiny, souběh nad kapacitou, mřížka a karta zařízení."""
        painter.fillRect(rect, QColor("white"))
        row = self.row
        if row is None:
            return
        cfg, axis = self.cfg, self.axis
        right, top, bottom = axis.right, row.top, row.top + row.height

        if self.band:
            painter.fillRect(QRectF(0, self.band.top, right, self.band.height), QColor(config.DAY_UNSCHEDULED_BG))
            painter.setFont(self.font_header)
            painter.setPen(QColor(config.CARD_MUTED))
            painter.drawText(QRectF(10, self.band.top, cfg.label_width - 16, self.band.height),
                             Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, _("Nerozvrženo"))

        off = QColor(config.DAY_OFF_HOURS_BG)
        painter.fillRect(QRectF(axis.left, top, axis.x_of(axis.focus_start) - axis.left, row.height), off)
        painter.fillRect(QRectF(axis.x_of(axis.focus_end), top, right - axis.x_of(axis.focus_end), row.height), off)

        over = QColor(config.OVERBOOKED_BG)
        for res in row.timed:
            if res.id in row.conflicts:
                span = time_of(res, self.day)
                x0 = axis.x_of(span.start)
                painter.fillRect(QRectF(x0, top, axis.x_of(span.end) - x0, row.height), over)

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
            painter.drawLine(QPointF(x, top), QPointF(x, bottom))
        painter.setPen(hour_pen)
        painter.drawLine(QPointF(0, bottom), QPointF(right, bottom))

        self._draw_header(painter)
        m = config.LABEL_CARD_MARGIN
        paint_equipment_card(painter, QRectF(m, top + m, cfg.label_width - 2 * m, row.card_height - 2 * m),
                             row.equipment, row.peak, self.font_eq_name, self.font_eq_small, cfg.font_pt)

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
        """Čára aktuálního času (jen u dneška) a při tažení štítek s časem (červený = souběh nad kapacitou)."""
        now = datetime.now()
        if self.day == now.date() and self.row is not None:
            x = self.axis.x_of(now.hour * 60 + now.minute)
            painter.setPen(QPen(QColor(config.TODAY_LINE), 2))
            painter.drawLine(QPointF(x, self._header_top), QPointF(x, self.row.top + self.row.height))
        if self._drag is not None and self._drag.active:
            self._draw_drag_label(painter)
        if self._pick is not None:
            self._draw_pick(painter)

    def _draw_pick(self, painter: QPainter) -> None:
        """Vybraný čas pro nový test: poloprůhledný obdélník přes řádek a štítek s časem."""
        start, end = sorted(self._pick)
        if end == start:
            return
        row, color = self.row, QColor(config.SELECTION_FILL)
        rect = QRectF(self.axis.x_of(start), row.top, self.axis.x_of(end) - self.axis.x_of(start), row.card_height)
        fill = QColor(color)
        fill.setAlpha(60)
        painter.fillRect(rect, fill)
        painter.setPen(QPen(color, 1.5))
        painter.drawRect(rect)
        painter.setFont(self.font_header)
        painter.drawText(rect.adjusted(4, 0, 0, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         f"{fmt_time(start)}–{fmt_time(end)}")

    def _draw_drag_label(self, painter: QPainter) -> None:
        """Štítek „09:15–10:15“ nad taženým blokem; červený, když by čas překročil kapacitu."""
        drag = self._drag
        text = f"{fmt_time(drag.start)}–{fmt_time(drag.end)}"
        metrics = QFontMetrics(self.font_header)
        box = QRectF(0, 0, metrics.horizontalAdvance(text) + 10, metrics.height() + 4)
        item_rect = drag.item.sceneBoundingRect()
        box.moveBottomLeft(QPointF(item_rect.left() + 3, item_rect.top() + 2))
        if box.top() < 0:
            box.moveTop(item_rect.bottom() - 2)
        over = self._drag_conflicts()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(config.OVERLOAD_TEXT if over else config.HEADER_TEXT))
        painter.drawRoundedRect(box, 3, 3)
        painter.setPen(QColor("white"))
        painter.setFont(self.font_header)
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def _drag_conflicts(self) -> bool:
        """Překročí tažený blok na novém místě kapacitu zařízení v některém okamžiku?"""
        drag, row = self._drag, self.row
        res = drag.item.res
        candidate = dataclasses.replace(res, day_times={self.day: TimeRange(drag.start, drag.end)})
        others = [r for r in row.timed if r.id != res.id]
        return res.id in peak_conflicts([*others, candidate], self.day, row.equipment.capacity)

    # --- události ---------------------------------------------------------

    def resizeEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Osa se přizpůsobí šířce okna."""
        super().resizeEvent(event)
        self._rebuild()

    def _item_at(self, pos: QPoint) -> ReservationItem | None:
        """Blok pod bodem viewportu."""
        return next((i for i in self.items(pos) if isinstance(i, ReservationItem)), None)

    def _is_timed(self, item: ReservationItem) -> bool:
        """Blok je na ose (rozvržený), ne v pruhu nerozvržených."""
        return time_of(item.res, self.day) is not None

    def _edge_at(self, item: ReservationItem, pos: QPoint) -> str | None:
        """"left" / "right", když je bod u okraje rozvrženého bloku (tažením se mění délka)."""
        if not self._is_timed(item):
            return None
        x = self.mapToScene(pos).x() - item.pos().x()
        edge = min(config.RESIZE_EDGE_PX, item.width / 4)
        return "left" if x <= edge else "right" if x >= item.width - edge else None

    def mousePressEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Klik na blok ho vybere (detaily v panelu) a připraví tažení; klik mimo bloky výběr zruší."""
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        pos = event.position().toPoint()
        item = self._item_at(pos)
        self._select(item.res.id if item else "")
        if item is None and (minutes := self._minutes_in_row(pos)) is not None:
            self._pick = (minutes, minutes)
            return
        if item is not None:
            minutes = self.axis.minutes_at(self.mapToScene(pos).x())
            span = time_of(item.res, self.day)
            if span is None:
                drag = _Drag(item, "place", pos, self.cfg.default_min // 2, 0, self.cfg.default_min, item.pos(), item.width)
            else:
                drag = _Drag(item, self._edge_at(item, pos) or "move", pos, minutes - span.start, span.start, span.end,
                             item.pos(), item.width)
            self._drag = drag

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Tažení bloku (náhled po krocích mřížky); jinak kurzor změny délky nad okrajem bloku."""
        pos = event.position().toPoint()
        if self._drag is not None:
            self._drag_to(pos)
            return
        if self._pick is not None:
            minutes = self.axis.minutes_at(self.mapToScene(pos).x(), self.cfg.step_min)
            self._pick = (self._pick[0], minutes)
            self.viewport().update()
            return
        item = self._item_at(pos)
        if item is not None and self._edge_at(item, pos):
            self.viewport().setCursor(Qt.CursorShape.SizeHorCursor)
        else:
            self.viewport().unsetCursor()
        super().mouseMoveEvent(event)

    def _drag_to(self, pos: QPoint) -> None:
        """Přepočte čas taženého bloku podle myši a posune náhled."""
        drag, cfg, step = self._drag, self.cfg, self.cfg.step_min
        if not drag.active:
            if (pos - drag.press).manhattanLength() < QApplication.startDragDistance():
                return
            drag.active = True
            drag.item.setZValue(10)
            drag.item.setOpacity(0.85)
        minutes = self.axis.minutes_at(self.mapToScene(pos).x())
        length = drag.end - drag.start
        if drag.mode in ("place", "move"):
            start = round((minutes - drag.grab) / step) * step
            drag.start = min(max(start, 0), MINUTES_PER_DAY - length)
            drag.end = drag.start + length
        elif drag.mode == "left":
            drag.start = min(max(round(minutes / step) * step, 0), drag.end - step)
        else:
            drag.end = max(min(round(minutes / step) * step, MINUTES_PER_DAY), drag.start + step)
        x0 = self.axis.x_of(drag.start)
        y = drag.home.y() if drag.mode != "place" else self.row.top + cfg.row_padding
        drag.item.setPos(x0, y)
        drag.item.set_width(self.axis.x_of(drag.end) - x0)
        self.viewport().update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Konec tažení: nový čas ohlásí hlavnímu oknu (blok zůstane na místě, data přijdou po uložení)."""
        if self._pick is not None and event.button() == Qt.MouseButton.LeftButton:
            start, end = sorted(self._pick)
            self._pick = None
            self.viewport().update()
            if end > start:  # pouhý klik nic nezakládá (na to je dvojklik)
                span, eq_id = TimeRange(start, end), self.equipment_id
                QTimer.singleShot(0, lambda: self.create_requested.emit(eq_id, span))
            return
        drag = self._drag
        if drag is None or event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        self._drag = None
        self.viewport().unsetCursor()
        if not drag.active:  # obyčejný klik – blok se nepohnul
            if self._deferred is not None:
                self._apply_deferred_or_rebuild()
            return
        new = TimeRange(drag.start, drag.end)
        dropped_in_band = drag.mode == "place" and self.mapToScene(event.position().toPoint()).y() < self.row.top
        if dropped_in_band or new == time_of(drag.item.res, self.day):
            self._apply_deferred_or_rebuild()
            return
        self._deferred = None  # uložení přinese čerstvá data; při chybě hlavní okno data vrátí
        res_id = drag.item.res.id
        # signál až po dokončení události myši – případná modální hláška se neotevře uprostřed ní
        QTimer.singleShot(0, lambda: self.time_requested.emit(res_id, new))

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Dvojklik na blok = dialog testu; na prázdné místo osy = nový test na výchozí délku od kliknutého času."""
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position().toPoint()
        self.cancel_drag()
        if item := self._item_at(pos):
            self.edit_requested.emit(item.res.id)
        elif (minutes := self._minutes_in_row(pos, floor=True)) is not None:
            start = min(minutes, MINUTES_PER_DAY - self.cfg.step_min)
            self.create_requested.emit(self.equipment_id,
                                       TimeRange(start, min(start + self.cfg.default_min, MINUTES_PER_DAY)))

    def _minutes_in_row(self, pos: QPoint, floor: bool = False) -> int | None:
        """Čas pod bodem, je-li bod v řádku zařízení na ose (jinak None); po krocích mřížky.

        `floor` = zaokrouhlit dolů (dvojklik do čtvrthodiny ji vybere celou), jinak k nejbližší hranici.
        """
        if self.row is None:
            return None
        scene = self.mapToScene(pos)
        if scene.x() < self.axis.left or not self.row.top <= scene.y() < self.row.top + self.row.height:
            return None
        step = self.cfg.step_min
        if floor:
            return int(self.axis.minutes_at(scene.x()) // step * step)
        return self.axis.minutes_at(scene.x(), step)

    def contextMenuEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Pravé tlačítko na bloku: „Zrušit čas“ (vrátí blok do pruhu nerozvržených), „Upravit test…“."""
        item = self._item_at(event.pos())
        if item is None or self._drag is not None:
            return
        self._select(item.res.id)
        res_id = item.res.id
        menu = QMenu(self)
        if self._is_timed(item):
            menu.addAction(_("Zrušit čas"), lambda: self.time_requested.emit(res_id, None))
        menu.addAction(_("Upravit test…"), lambda: self.edit_requested.emit(res_id))
        menu.exec(event.globalPos())


class DayPage(QWidget):
    """Stránka pohledu Den: lišta (← Plán, zařízení, Včera / Dnes / Zítra / Pozítří), rozvrh a panel s detaily.

    Den se drží jako posun od dneška – po půlnoci se „Dnes“ sám posune na nový den.
    """

    back_requested = Signal()  # zpět na plán (tlačítko, Esc, zařízení přestalo být hodinové)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.view = DayView()
        self.details = DetailPanel()
        self._offset = 0

        bar = QHBoxLayout()
        bar.setContentsMargins(6, 4, 6, 4)
        back = QToolButton(text=_("← Plán"))
        back.setToolTip(_("Zpět na plán (Esc)"))
        back.clicked.connect(self.back_requested)
        self._equipment = QComboBox()
        self._equipment.currentIndexChanged.connect(lambda _i: self.view.set_equipment(self._equipment.currentData()))
        bar.addWidget(back)
        bar.addSpacing(8)
        bar.addWidget(self._equipment)
        bar.addSpacing(8)
        self._group = QButtonGroup(self)
        choices = {-1: _("Včera"), 0: _("Dnes"), 1: _("Zítra"), 2: _("Pozítří")}  # posun od dneška → popisek
        for offset, label in choices.items():
            button = QToolButton(text=label, checkable=True)
            button.setChecked(offset == 0)
            # id = posun + 1: id −1 znamená v QButtonGroup „přiděl sám“ (dostal by −2 → Včera = předevčírem)
            self._group.addButton(button, offset + 1)
            bar.addWidget(button)
        self._group.idClicked.connect(lambda button_id: self.select_offset(button_id - 1))
        bar.addStretch(1)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.view)
        splitter.addWidget(self.details)
        splitter.setStretchFactor(0, 1)
        splitter.setSizes([10_000, config.DAY_VIEW.detail_width])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(bar)
        layout.addWidget(splitter, 1)

        self.view.selection_changed.connect(
            lambda _id: self.details.show_info(self.view.selected_info(), self.view.day))
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self._on_escape,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        # čára času se posouvá sama; po půlnoci se přepne i den
        self._timer = QTimer(self, interval=config.NOW_LINE_INTERVAL_MS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def open(self, equipment_id: str) -> None:
        """Otevře rozvrh dneška pro zařízení `equipment_id` (klik na ikonu ⏱ v plánu)."""
        index = self._equipment.findData(equipment_id)
        if index >= 0:
            self._equipment.setCurrentIndex(index)
        self.view.set_equipment(equipment_id)
        self.select_offset(0)
        self.view.setFocus()

    def set_data(self, snapshot: Snapshot) -> None:
        """Nová data ze synchronizace; zmizí-li zobrazené zařízení z hodinových, vrátí se na plán."""
        self.view.set_data(snapshot)
        names = {e.id: e.name for e in snapshot.equipment.items}
        self._equipment.blockSignals(True)  # naplnění seznamu nemá přepínat zařízení
        self._equipment.clear()
        for eq_id in self.view.hourly_ids:
            self._equipment.addItem(names[eq_id], eq_id)
        self._equipment.setCurrentIndex(self._equipment.findData(self.view.equipment_id))
        self._equipment.blockSignals(False)
        if self.isVisible() and self.view.equipment_id not in self.view.hourly_ids:
            self.back_requested.emit()

    def _on_escape(self) -> None:
        """Esc: rozběhnuté tažení zruší, jinak zpět na plán."""
        if not self.view.cancel_drag():
            self.back_requested.emit()

    def select_offset(self, offset: int) -> None:
        """Zobrazí den `dnes + offset` (−1 = včera … 2 = pozítří)."""
        self._offset = offset
        self._group.button(offset + 1).setChecked(True)
        self.view.set_day(date.today() + timedelta(days=offset))

    def _tick(self) -> None:
        """Po minutě: posunout čáru času, po půlnoci přepnout den."""
        self.view.set_day(date.today() + timedelta(days=self._offset))
        self.view.viewport().update()
