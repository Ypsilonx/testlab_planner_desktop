"""Ganttův diagram: časová osa × zařízení nad `QGraphicsScene`.

Mřížka, víkendy a přetížené dny se kreslí v `drawBackground` (souřadnice scény), bloky testů
jsou položky scény a připnutá hlavička s levým sloupcem se kreslí v `drawForeground`
v souřadnicích viewportu – proto zůstávají na místě při scrollování.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QWheelEvent
from PySide6.QtWidgets import QApplication, QGraphicsScene, QGraphicsView, QToolButton, QToolTip, QWidget

from lab_scheduler import config
from lab_scheduler.config import ViewConfig
from lab_scheduler.capacity import conflict_days
from lab_scheduler.i18n import _, fmt_date, fmt_range, month_name, week_label, weekday_short
from lab_scheduler.lab_calendar import HolidayCalendar
from lab_scheduler.models import Downtime, DowntimeKind, Equipment, Reservation
from lab_scheduler.storage import Snapshot
from lab_scheduler.ui.block_info import InfoIndex
from lab_scheduler.ui.equipment_card import paint_equipment_card, schedule_button_rect
from lab_scheduler.ui.layout import RowLayout, build_rows, total_lanes
from lab_scheduler.ui.popup_card import PopupCard
from lab_scheduler.ui.reservation_item import ReservationItem

ZOOM_STEP = 1.15  # násobek šířky dne na jeden krok kolečka


@dataclass
class _Drag:
    """Rozběhnuté přetahování bloku; `start`/`end`/`equipment_id` = kam by se test přesunul.

    `mode`: "move" = přesun celého bloku, "left" / "right" = změna délky tažením za okraj.
    """

    item: ReservationItem
    mode: str
    press: QPoint  # místo stisku (viewport) – tažení začne až po pohybu o kus dál
    grab_offset: int  # o kolik dní za začátkem testu uživatel blok chytil
    start: date
    end: date
    equipment_id: str
    active: bool = False
    conflicts: set[date] = field(default_factory=set)  # dny, kde by se překročila kapacita


@dataclass
class _Selection:
    """Výběr buněk tažením (jako v Excelu): obdélník od stisku k myši.

    Řádky jsou určené id zařízení (ne pořadím) – synchronizace během tažení výběr nerozbije.
    `shift` = nedostupnost i v jednom řádku (jinak jeden řádek = nový test, víc řádků = nedostupnost).
    """

    anchor_id: str
    anchor_day: date
    current_id: str
    current_day: date
    shift: bool = False

    @property
    def start(self) -> date:
        """První vybraný den."""
        return min(self.anchor_day, self.current_day)

    @property
    def end(self) -> date:
        """Poslední vybraný den (včetně)."""
        return max(self.anchor_day, self.current_day)

    @property
    def for_downtime(self) -> bool:
        """Výběr povede na nedostupnost (Shift nebo víc řádků), ne na nový test."""
        return self.shift or self.anchor_id != self.current_id


class GanttView(QGraphicsView):
    """Zobrazení plánu; data se předávají přes `set_data`, režim přes `set_config`.

    Editaci jen ohlašuje signály (dialog otevírá hlavní okno):
    dvojklik na blok → `edit_requested`, dvojklik / tažení přes prázdné dny → `create_requested`.
    """

    create_requested = Signal(str, object, object)  # equipment_id, první den, poslední den (včetně)
    edit_requested = Signal(str)  # id rezervace
    reschedule_requested = Signal(str, str, object, object)  # id rezervace, equipment_id, nový začátek, nový konec
    menu_requested = Signal(str, QPoint)  # id rezervace, kde otevřít kontextové menu (globální souřadnice)
    equipment_menu_requested = Signal(str, QPoint)  # id zařízení (pravé tlačítko v levém sloupci)
    equipment_edit_requested = Signal(str)  # id zařízení (dvojklik v levém sloupci)
    downtime_menu_requested = Signal(str, QPoint)  # id nedostupnosti (pravé tlačítko na jejím volném dni)
    downtime_requested = Signal(list, object, object)  # id zařízení, první den, poslední den (výběr tažením)
    day_view_requested = Signal(str)  # id hodinového zařízení (klik na ikonu ⏱ v levém sloupci)

    def __init__(self, cfg: ViewConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        # Připnutá hlavička a sloupec závisí na scrollu → posouvání bitmapy by je rozmazalo
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)

        self.today = date.today()
        self.calendar = HolidayCalendar()  # svátky země laboratoře (ze snapshotu)
        self.origin = self.today - timedelta(weeks=config.TIMELINE_WEEKS_BACK)
        self.day_count = (config.TIMELINE_WEEKS_BACK + config.TIMELINE_WEEKS_AHEAD) * 7
        self.base_cfg = cfg
        self.cfg = cfg
        self._equipment: list[Equipment] = []
        self._reservations: list[Reservation] = []
        self._downtimes: list[Downtime] = []
        self._downtime_kinds: dict[str, DowntimeKind] = {}
        self._index: InfoIndex | None = None
        self._hover_test: str | None = None  # test, jehož bloky jsou zvýrazněné
        self.rows: list[RowLayout] = []
        self.orphans: list[Reservation] = []
        self._items: dict[str, ReservationItem] = {}
        self._selection: _Selection | None = None  # rozběhnutý výběr buněk tažením
        self._pan: tuple[QPoint, int, int] | None = None  # TV: posun tažením (stisk, posuvník x, posuvník y)
        self._drag: _Drag | None = None  # přetahování bloku
        self._deferred: Snapshot | None = None  # data ze syncu, která přišla během přetahování
        self.card = PopupCard()
        self.viewport().setMouseTracking(True)
        # TV nemá lištu → návrat na dnešek tlačítkem v rohu hlavičky
        self.today_button = QToolButton(self.viewport())
        self.today_button.setCursor(Qt.CursorShape.PointingHandCursor)
        # vlastní pozadí: bez něj je tlačítko průhledné a bílý text systémového tmavého motivu
        # na světlé hlavičce skoro nejde přečíst
        self.today_button.setStyleSheet(
            f"QToolButton {{ background: {config.TODAY_BUTTON_BG}; color: white; border: none; border-radius: 4px; }}"
            f" QToolButton:hover {{ background: {config.TODAY_LINE}cc; }}"
        )
        self.today_button.clicked.connect(self.scroll_to_today)
        # TV: přiblížení / oddálení (méně / víc dní na šířku) vedle „Dnes“ – lišta se zoomem tam není
        self.zoom_buttons: list[QToolButton] = []
        for text, tip, factor in (("−", _("Oddálit"), 1 / ZOOM_STEP), ("+", _("Přiblížit"), ZOOM_STEP)):
            button = QToolButton(self.viewport(), text=text, toolTip=tip)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(self.today_button.styleSheet())
            button.clicked.connect(lambda _checked=False, f=factor: self.zoom(f))
            self.zoom_buttons.append(button)
        self._fonts()

    # --- veřejné API ------------------------------------------------------

    def set_data(self, snapshot: Snapshot) -> None:
        """Nahradí zobrazená data a překreslí; pozice scrollu zůstane zachována.

        Během přetahování se data jen odloží – překreslení by tažený blok vrátilo na původní místo.
        """
        if self._drag is not None:
            self._deferred = snapshot
            return
        self._equipment = snapshot.equipment.items
        self._reservations = list(snapshot.reservations.values())
        self._downtimes = list(snapshot.downtimes.values())
        self._downtime_kinds = {k.id: k for k in snapshot.downtime_kinds.items}
        lab = snapshot.lab.settings
        self.calendar = HolidayCalendar(lab.country, lab.subdivision)
        self._index = InfoIndex(snapshot)
        self._rebuild()

    def set_config(self, cfg: ViewConfig) -> None:
        """Přepne režim zobrazení (Desktop / TV) a posune osu na dnešek.

        Rozběhnuté tažení nebo výběr dnů se zruší – jinak by F11 uprostřed tažení
        a puštění myši v TV režimu (jen pro čtení) změnu přesto uložilo.
        """
        interrupted = self._drag is not None or self._selection is not None
        self._drag = None
        self._selection = None
        self._pan = None
        self.viewport().unsetCursor()
        self.base_cfg = cfg
        self.cfg = cfg
        self._fonts()
        if interrupted:
            self._end_drag_view()  # vrátí blok podle dat (i odložených ze syncu)
        else:
            self._rebuild()
        self.scroll_to_today()

    def scroll_to_today(self) -> None:
        """Posune osu tak, aby vlevo bylo `days_before` dní, jinak `weeks_before` týdnů (od pondělí) před dneškem."""
        if self.cfg.days_before is not None:
            first = self.today - timedelta(days=self.cfg.days_before)
        else:
            first = self.today - timedelta(days=self.today.weekday()) - timedelta(weeks=self.cfg.weeks_before)
        self.horizontalScrollBar().setValue(int(self._x(first) - self.cfg.label_width))

    def zoom(self, factor: float, anchor_viewport_x: float | None = None) -> None:
        """Změní šířku dne; den pod `anchor_viewport_x` (výchozí střed) zůstane na místě."""
        if self.base_cfg.fit_days:
            self._zoom_fit_days(zoom_in=factor > 1)  # TV: šířka dne se dopočítává z počtu dní
            return
        new_width = min(max(self.cfg.day_width * factor, self.cfg.min_day_width), self.cfg.max_day_width)
        if anchor_viewport_x is None:
            anchor_viewport_x = self.viewport().width() / 2
        bar = self.horizontalScrollBar()
        anchor_scene_x = bar.value() + anchor_viewport_x
        day_pos = (anchor_scene_x - self.cfg.label_width) / self.cfg.day_width
        self.cfg = replace(self.cfg, day_width=new_width)
        self._rebuild()
        bar.setValue(int(self.cfg.label_width + day_pos * new_width - anchor_viewport_x))

    def _zoom_fit_days(self, zoom_in: bool) -> None:
        """TV: další krok z `config.TV_ZOOM_DAYS` (přiblížit = méně dní); první viditelný den zůstane vlevo.

        Dnešek tak zůstane na svém místě (TV ukazuje vlevo jen `days_before` dní minulosti).
        """
        current = self.base_cfg.fit_days
        steps = sorted(config.TV_ZOOM_DAYS)
        candidates = [n for n in steps if n < current] if zoom_in else [n for n in steps if n > current]
        if not candidates:
            return
        new = candidates[-1] if zoom_in else candidates[0]
        bar = self.horizontalScrollBar()
        first_day = self._day_at_scene_x(bar.value() + self.cfg.label_width + 1)
        self.base_cfg = replace(self.base_cfg, fit_days=new)
        self._rebuild()
        bar.setValue(int(self._x(first_day) - self.cfg.label_width))
        self._update_zoom_buttons()

    def _update_zoom_buttons(self) -> None:
        """Tlačítka ＋/− jen v TV; na krajním kroku je příslušné tlačítko vypnuté."""
        days = self.base_cfg.fit_days
        for button, enabled in zip(self.zoom_buttons, (days is not None and days < max(config.TV_ZOOM_DAYS),
                                                       days is not None and days > min(config.TV_ZOOM_DAYS))):
            button.setVisible(self.cfg.today_button)
            button.setEnabled(enabled)

    # --- geometrie --------------------------------------------------------

    def _x(self, day: date) -> float:
        """Scénová x-souřadnice levého okraje dne."""
        return self.cfg.label_width + (day - self.origin).days * self.cfg.day_width

    def _fonts(self) -> None:
        """Připraví písma podle aktuálního režimu."""
        weight = QFont.Weight.Bold if self.cfg.bold else QFont.Weight.Normal
        self.font_block = QFont("Segoe UI", self.cfg.font_pt, weight)
        self.font_label = QFont("Segoe UI", self.cfg.font_pt + 1, weight)
        self.font_eq_name = QFont(config.LABEL_FONT, self.cfg.font_pt + 1,
                                  QFont.Weight.Bold if self.cfg.bold else QFont.Weight.DemiBold)
        self.font_eq_small = QFont("Segoe UI", max(self.cfg.font_pt - 1, 7))
        self.font_header = QFont("Segoe UI", max(self.cfg.font_pt - 1, 7), weight)
        self.card.set_style(self.cfg.font_pt, self.cfg.card_width)
        self.today_button.setFont(self.font_label)
        self.today_button.setText(_("⟲ Dnes {date}").format(date=fmt_date(self.today, "short")))
        self.today_button.setToolTip(_("Posunout plán na dnešek"))
        self.today_button.setVisible(self.cfg.today_button)
        for button in self.zoom_buttons:
            button.setFont(self.font_label)
        self._update_zoom_buttons()
        self._place_today_button()

    def _fit_to_viewport(self) -> None:
        """TV režim: dopočte šířku dne a výšku slotu tak, aby se plán vešel na obrazovku."""
        base = self.base_cfg
        cfg = base
        if base.fit_days:
            width = (self.viewport().width() - base.label_width) / base.fit_days
            cfg = replace(cfg, day_width=max(width, base.min_day_width))
        if base.fit_height and self._equipment:
            n_rows, n_lanes = total_lanes(self._equipment, self._reservations)
            if n_lanes:
                free = self.viewport().height() - base.header_height - n_rows * 2 * base.row_padding
                slot = min(max(free / n_lanes, base.min_slot_height), base.max_slot_height)
                cfg = replace(cfg, slot_height=slot)
        self.cfg = cfg

    def _rebuild(self) -> None:
        """Přepočte rozvržení a znovu vytvoří položky scény."""
        if self.base_cfg.fit_days or self.base_cfg.fit_height:
            self._fit_to_viewport()
        cfg = self.cfg
        self.rows, self.orphans = build_rows(
            self._equipment, self._reservations, self.today, cfg.slot_height, cfg.row_padding, self._downtimes,
            (self.origin, self.origin + timedelta(days=self.day_count - 1)),
        )
        scene = self.scene()
        scene.clear()
        self._items = {}
        content_height = self.rows[-1].top + self.rows[-1].height if self.rows else 0
        scene.setSceneRect(0, 0, self._x(self.origin + timedelta(days=self.day_count)),
                           cfg.header_height + content_height + 20)
        for row in self.rows:
            for res in row.reservations:
                lane = row.lanes[res.id]
                item = ReservationItem(
                    self._index.info(res),
                    ((res.end_date - res.start_date).days + 1) * cfg.day_width,
                    res.slots_used * cfg.slot_height,
                    self.font_block,
                )
                item.setPos(self._x(res.start_date),
                            cfg.header_height + row.top + cfg.row_padding + lane * cfg.slot_height)
                scene.addItem(item)
                self._items[res.id] = item
        self._place_today_button()
        self._highlight_test(self._hover_test)
        # otevřená karta dostane čerstvá data (nebo se zavře, když test zmizel)
        res_id, _sep, day = (self.card.current_key or "").partition("@")
        shown = self._items.get(res_id)
        day = date.fromisoformat(day) if day else shown.res.start_date if shown else None
        self.card.refresh((lambda: shown.card(self.cfg.card_link, day)) if shown else None)
        self.viewport().update()

    def _place_today_button(self) -> None:
        """Levý horní roh hlavičky: tlačítko „Dnes“ a za ním − / + (přiblížení v TV)."""
        margin = 6
        height = int(self.cfg.header_height) - 2 * margin
        zoom_width = int(height * 0.7)
        right = int(self.cfg.label_width) - margin
        for button in reversed(self.zoom_buttons):
            right -= zoom_width
            button.setGeometry(right, margin, zoom_width, height)
            right -= 4
        self.today_button.setGeometry(margin, margin, right - margin, height)

    def _cell_at(self, pos: QPoint) -> tuple[RowLayout, date] | None:
        """Řádek zařízení a den pod bodem viewportu (mimo připnutou hlavičku a sloupec)."""
        if pos.x() <= self.cfg.label_width or pos.y() <= self.cfg.header_height:
            return None
        scene = self.mapToScene(pos)
        y = scene.y() - self.cfg.header_height
        row = next((r for r in self.rows if r.top <= y < r.top + r.height), None)
        if row is None:
            return None
        return row, self._day_at_scene_x(scene.x())

    def _day_at_scene_x(self, x: float) -> date:
        """Den, do kterého padne scénová x-souřadnice (oříznuto na rozsah osy)."""
        index = int((x - self.cfg.label_width) // self.cfg.day_width)
        return self.origin + timedelta(days=min(max(index, 0), self.day_count - 1))

    def _edge_at(self, item: ReservationItem, pos: QPoint) -> str | None:
        """"left" / "right", když je bod u okraje bloku (tažením se mění délka), jinak None."""
        x = self.mapToScene(pos).x() - item.pos().x()
        width = item.width
        edge = min(config.RESIZE_EDGE_PX, width / 4)
        if x <= edge:
            return "left"
        if x >= width - edge:
            return "right"
        return None

    def _item_at(self, pos) -> ReservationItem | None:
        """Blok testu pod bodem viewportu; připnutá hlavička a levý sloupec bloky zakrývají."""
        if pos.x() <= self.cfg.label_width or pos.y() <= self.cfg.header_height:
            return None
        for item in self.items(pos):
            if isinstance(item, ReservationItem):
                return item
        return None

    # --- události ---------------------------------------------------------

    def mousePressEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Stisk na bloku připraví přetažení, na prázdném místě (se Shiftem kdekoli) začne výběr buněk.

        V TV režimu (jen pro čtení) levé tlačítko kdekoli začne posun plánu tažením.
        """
        pos = event.position().toPoint()
        if not self.cfg.editable and event.button() == Qt.MouseButton.LeftButton:
            self._pan = (pos, self.horizontalScrollBar().value(), self.verticalScrollBar().value())
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            self.card.hide_now()
            return
        if event.button() == Qt.MouseButton.LeftButton and (row := self._schedule_icon_at(pos)):
            self.card.hide_now()
            self.day_view_requested.emit(row.equipment.id)
            return
        cell = self._cell_at(pos)
        item = self._item_at(pos)
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if self.cfg.editable and event.button() == Qt.MouseButton.LeftButton and item and cell and not shift:
            res = item.res
            mode = self._edge_at(item, pos) or "move"
            self._drag = _Drag(item, mode, pos, (cell[1] - res.start_date).days, res.start_date, res.end_date,
                               res.equipment_id)
            self.card.hide_now()
            return
        # výběr začíná na volném místě, se Shiftem kdekoli (i na bloku – nedostupnost přes obsazené dny)
        if self.cfg.editable and event.button() == Qt.MouseButton.LeftButton and cell and (shift or item is None):
            row, day = cell
            self._selection = _Selection(row.equipment.id, day, row.equipment.id, day, shift)
            self.card.hide_now()
            self.viewport().update()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Konec tažení: blok → přesun; výběr v 1 řádku přes víc dnů → nový test; víc řádků / Shift → nedostupnost."""
        if self._pan is not None:
            self._pan = None
            self.viewport().unsetCursor()
            return
        if self._drag is not None:
            drag = self._drag
            self._drag = None
            self.viewport().unsetCursor()
            res = drag.item.res
            moved = (drag.start, drag.end, drag.equipment_id) != (res.start_date, res.end_date, res.equipment_id)
            if drag.active and moved:
                # blok zůstane na novém místě; potvrzení a uložení řeší hlavní okno (při zamítnutí `set_data`)
                self._deferred = None
                # signál až po dokončení události myši – případný modální dotaz se neotevře uprostřed ní
                args = (res.id, drag.equipment_id, drag.start, drag.end)
                QTimer.singleShot(0, lambda: self.reschedule_requested.emit(*args))
            elif drag.active or self._deferred is not None:  # obyčejný klik nic nepřekresluje
                self._end_drag_view()
            return
        if self._selection is not None:
            sel = self._selection
            self._selection = None
            self.viewport().update()
            if sel.for_downtime:
                ids = [r.equipment.id for r in self._selected_rows(sel)]
                if ids and (len(ids) > 1 or sel.start != sel.end):  # pouhé kliknutí se Shiftem nic neotevře
                    QTimer.singleShot(0, lambda: self.downtime_requested.emit(ids, sel.start, sel.end))
            elif sel.start != sel.end:
                self.create_requested.emit(sel.anchor_id, sel.start, sel.end)
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Dvojklik na blok = úprava, na prázdné místo = nový test na ten den, na zařízení = jeho úprava."""
        pos = event.position().toPoint()
        if not self.cfg.editable or event.button() != Qt.MouseButton.LeftButton:
            return
        self._selection = None
        if self._drag is not None:
            self._drag = None
            self._end_drag_view()
        if row := self._label_row_at(pos):
            self.equipment_edit_requested.emit(row.equipment.id)
        elif item := self._item_at(pos):
            self.card.hide_now()
            self.edit_requested.emit(item.res.id)
        elif cell := self._cell_at(pos):
            row, day = cell
            self.create_requested.emit(row.equipment.id, day, day)

    def contextMenuEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Pravé tlačítko na bloku / názvu zařízení / nedostupném dni = kontextové menu (jen při editaci)."""
        if not self.cfg.editable or self._drag is not None or self._selection is not None:
            return
        self.card.hide_now()
        if item := self._item_at(event.pos()):
            self.menu_requested.emit(item.res.id, event.globalPos())
        elif row := self._label_row_at(event.pos()):
            self.equipment_menu_requested.emit(row.equipment.id, event.globalPos())
        elif (cell := self._cell_at(event.pos())) and (downtime := cell[0].downtime.get(cell[1])):
            self.downtime_menu_requested.emit(downtime.id, event.globalPos())

    def _label_card_rect(self, row: RowLayout) -> QRectF:
        """Obdélník karty zařízení v levém sloupci (souřadnice viewportu)."""
        m = config.LABEL_CARD_MARGIN
        y = self.cfg.header_height + row.top + self.mapFromScene(QPointF(0, 0)).y()
        return QRectF(m, y + m, self.cfg.label_width - 2 * m, row.height - 2 * m)

    def _shows_schedule_icon(self, row: RowLayout) -> bool:
        """Ikona rozvrhu dne: hodinové zařízení a jen při editaci (TV pohled Den nenabízí)."""
        return row.equipment.hourly and self.cfg.editable

    def _schedule_icon_at(self, pos: QPoint) -> RowLayout | None:
        """Řádek, jehož ikonu ⏱ v kartě zařízení je bod `pos` (viewport), jinak None."""
        row = self._label_row_at(pos)
        if row is None or not self._shows_schedule_icon(row):
            return None
        button = schedule_button_rect(self._label_card_rect(row), self.font_eq_name, self.font_eq_small)
        return row if button.contains(QPointF(pos)) else None

    def _label_row_at(self, pos: QPoint) -> RowLayout | None:
        """Řádek zařízení pod bodem v připnutém levém sloupci s názvy."""
        if pos.x() > self.cfg.label_width or pos.y() <= self.cfg.header_height:
            return None
        y = self.mapToScene(pos).y() - self.cfg.header_height
        return next((r for r in self.rows if r.top <= y < r.top + r.height), None)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Tažení bloku / výběru dnů / posun plánu (TV); jinak najetí na blok → karta s detaily, mimo blok → zavřít."""
        if self._pan is not None:
            press, x, y = self._pan
            delta = event.position().toPoint() - press
            self.horizontalScrollBar().setValue(x - delta.x())
            self.verticalScrollBar().setValue(y - delta.y())
            return
        if self._drag is not None:
            self._drag_to(event.position().toPoint())
            return
        if self._selection is not None:
            scene = self.mapToScene(event.position().toPoint())
            self._selection.current_day = self._day_at_scene_x(scene.x())
            if row := self._nearest_row(scene.y() - self.cfg.header_height):
                self._selection.current_id = row.equipment.id
            self.viewport().update()
            return
        super().mouseMoveEvent(event)
        item = self._item_at(event.position().toPoint())
        if self.cfg.editable and item is not None and self._edge_at(item, event.position().toPoint()):
            self.viewport().setCursor(Qt.CursorShape.SizeHorCursor)  # okraj bloku = změna délky
        elif self._schedule_icon_at(event.position().toPoint()):
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
            QToolTip.showText(event.globalPosition().toPoint(), _("Rozvrh dne po hodinách"), self.viewport())
        else:
            self.viewport().unsetCursor()
        self._highlight_test(item.res.test_id if item and len(item.info.siblings) > 1 else None)
        if item is None:
            self.card.unhover()
        else:
            day = self._day_at_scene_x(self.mapToScene(event.position().toPoint()).x())
            self.card.hover(item.card_key(day), lambda: item.card(self.cfg.card_link, day),
                            event.globalPosition().toPoint())

    def keyPressEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Esc zruší přetahování i výběr dnů."""
        if event.key() == Qt.Key.Key_Escape and (self._drag is not None or self._selection is not None):
            self._selection = None
            self._drag = None
            self._end_drag_view()
            return
        super().keyPressEvent(event)

    def _drag_to(self, pos: QPoint) -> None:
        """Posune tažený blok (nebo jeho okraj) na den a řádek pod myší, přichytí na dny a spočte konflikty."""
        drag = self._drag
        if not drag.active:
            if (pos - drag.press).manhattanLength() < QApplication.startDragDistance():
                return
            drag.active = True
            drag.item.setZValue(10)
            drag.item.setOpacity(0.85)
            self.viewport().setCursor(
                Qt.CursorShape.ClosedHandCursor if drag.mode == "move" else Qt.CursorShape.SizeHorCursor)
        res = drag.item.res
        scene = self.mapToScene(pos)
        day = self._day_at_scene_x(scene.x())
        if drag.mode == "move":
            length = res.end_date - res.start_date
            drag.start = day - timedelta(days=drag.grab_offset)
            drag.end = drag.start + length
            y = scene.y() - self.cfg.header_height
            row = next((r for r in self.rows if r.top <= y < r.top + r.height), None)
            if row is not None:
                drag.equipment_id = row.equipment.id
            row = next(r for r in self.rows if r.equipment.id == drag.equipment_id)
            drag.item.setPos(self._x(drag.start), self.cfg.header_height + row.top + self.cfg.row_padding)
        else:  # změna délky: druhý okraj stojí, test má aspoň 1 den
            if drag.mode == "left":
                drag.start = min(day, res.end_date)
            else:
                drag.end = max(day, res.start_date)
            row = next(r for r in self.rows if r.equipment.id == drag.equipment_id)
            drag.item.setPos(self._x(drag.start), drag.item.pos().y())
            drag.item.set_width(((drag.end - drag.start).days + 1) * self.cfg.day_width)
        candidate = replace(res, start_date=drag.start, end_date=drag.end, equipment_id=drag.equipment_id)
        others = [r for r in self._reservations if r.equipment_id == drag.equipment_id]
        drag.conflicts = conflict_days(candidate, others, row.equipment.capacity)
        self.viewport().update()

    def _highlight_test(self, test_id: str | None) -> None:
        """Zvýrazní obrysem všechny bloky testu `test_id` (None = žádný)."""
        self._hover_test = test_id
        for item in self._items.values():
            item.set_highlighted(test_id is not None and item.res.test_id == test_id)

    def _end_drag_view(self) -> None:
        """Po zrušeném přetahování vrátí zobrazení do stavu podle dat (i odložených ze syncu)."""
        self.viewport().unsetCursor()
        deferred, self._deferred = self._deferred, None
        if deferred is not None:
            self.set_data(deferred)
        else:
            self._rebuild()

    def scrollContentsBy(self, dx: int, dy: int) -> None:  # noqa: N802 – Qt API
        """Při posunu plánu karta ztrácí vazbu na blok → zavřít."""
        self.card.hide_now()
        super().scrollContentsBy(dx, dy)

    def hideEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Skryté okno (minimalizace, zavření) nesmí nechat viset kartu."""
        self.card.hide_now()
        super().hideEvent(event)


    def resizeEvent(self, event) -> None:  # noqa: N802 – Qt API
        """V TV režimu se při změně velikosti okna přepočte rozvržení."""
        super().resizeEvent(event)
        if self.base_cfg.fit_days or self.base_cfg.fit_height:
            self._rebuild()
        if self.base_cfg.fit_days:
            self.scroll_to_today()  # šířka dne se změnila → stará pozice posuvníku by ukazovala jiné datum

    def viewportEvent(self, event: QEvent) -> bool:  # noqa: N802 – Qt API
        """Tooltip v hlavičce: datum, číslo týdne a název svátku (hlavička není položka scény)."""
        if event.type() == QEvent.Type.ToolTip and event.pos().y() < self.cfg.header_height \
                and event.pos().x() > self.cfg.label_width:
            scene_x = self.horizontalScrollBar().value() + event.pos().x()
            day = self.origin + timedelta(days=int((scene_x - self.cfg.label_width) // self.cfg.day_width))
            text = f"{weekday_short(day)} {fmt_date(day)} · {week_label(day.isocalendar().week)}"
            if name := self.calendar.name(day):
                text += f"\n{name}"
            QToolTip.showText(event.globalPos(), text, self.viewport())
            return True
        if event.type() == QEvent.Type.ToolTip and (text := self._downtime_tooltip(event.pos())):
            QToolTip.showText(event.globalPos(), text, self.viewport())
            return True
        if event.type() == QEvent.Type.Leave:
            self.card.unhover()  # myš opustila plán (třeba přes okraj okna)
            self._highlight_test(None)
        return super().viewportEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802 – Qt API
        """Ctrl+kolečko = zoom časové osy, Shift+kolečko = vodorovný posun."""
        delta = event.angleDelta().y()
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom(ZOOM_STEP if delta > 0 else 1 / ZOOM_STEP, event.position().x())
            return
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            bar = self.horizontalScrollBar()
            bar.setValue(bar.value() - delta)
            return
        super().wheelEvent(event)

    # --- kreslení ---------------------------------------------------------

    def _visible_days(self, left: float, right: float) -> range:
        """Indexy dní (od `origin`) protínající scénový interval x ∈ [left, right]."""
        first = max(int((left - self.cfg.label_width) // self.cfg.day_width), 0)
        last = min(int((right - self.cfg.label_width) // self.cfg.day_width) + 1, self.day_count - 1)
        return range(first, last + 1)

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:  # noqa: N802 – Qt API
        """Pruhy řádků, víkendy, přetížené dny a mřížka (scénové souřadnice)."""
        cfg = self.cfg
        painter.fillRect(rect, QColor("white"))
        top = cfg.header_height
        bottom = top + (self.rows[-1].top + self.rows[-1].height if self.rows else 0)
        days = self._visible_days(rect.left(), rect.right())

        for i, row in enumerate(self.rows):
            if i % 2:
                painter.fillRect(QRectF(rect.left(), top + row.top, rect.width(), row.height), QColor(config.ROW_ALT_BG))

        weekend = QColor(config.WEEKEND_BG)
        weekend.setAlpha(config.WEEKEND_ALPHA)
        holiday = QColor(config.HOLIDAY_BG)
        holiday.setAlpha(200)
        for i in days:
            day = self.origin + timedelta(days=i)
            if self.calendar.name(day):
                painter.fillRect(QRectF(self._x(day), top, cfg.day_width, bottom - top), holiday)
            elif day.weekday() >= 5:
                painter.fillRect(QRectF(self._x(day), top, cfg.day_width, bottom - top), weekend)

        visible = [self.origin + timedelta(days=i) for i in days]
        for row in self.rows:
            for day in visible:
                if (downtime := row.downtime.get(day)) is None:
                    continue
                fill = self._downtime_color(downtime)
                fill.setAlpha(config.DOWNTIME_ALPHA)
                painter.fillRect(QRectF(self._x(day), top + row.top, cfg.day_width, row.height), fill)

        # přetížení se kreslí až po nedostupnosti – při souběhu má přednost
        over = QColor(config.OVERBOOKED_BG)
        for row in self.rows:
            for day in row.overbooked:
                painter.fillRect(QRectF(self._x(day), top + row.top, cfg.day_width, row.height), over)

        day_pen = QPen(QColor(config.GRID_DAY), 0)
        week_pen = QPen(QColor(config.GRID_WEEK), 0)
        for i in days:
            day = self.origin + timedelta(days=i)
            if day.weekday() == 0:
                painter.setPen(week_pen)
            elif cfg.day_width >= 10:
                painter.setPen(day_pen)
            else:
                continue
            x = self._x(day)
            painter.drawLine(QPointF(x, top), QPointF(x, bottom))
        painter.setPen(day_pen)
        for row in self.rows:
            y = top + row.top + row.height
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))

    def _downtime_color(self, downtime: Downtime) -> QColor:
        """Barva druhu nedostupnosti (neznámý druh = neutrální šedá)."""
        kind = self._downtime_kinds.get(downtime.kind_id)
        return QColor(kind.color if kind else config.DOWNTIME_UNKNOWN)

    def _downtime_tooltip(self, pos: QPoint) -> str:
        """Text tooltipu nad nedostupným dnem mimo bloky testů; jinak prázdný."""
        cell = self._cell_at(pos)
        if cell is None or self._item_at(pos) is not None:
            return ""
        row, day = cell
        downtime = row.downtime.get(day)
        if downtime is None:
            return ""
        kind = self._downtime_kinds.get(downtime.kind_id)
        lines = [f"{kind.name if kind else _('Nedostupnost')}: {fmt_range(downtime.start_date, downtime.end_date)}"]
        if downtime.note:
            lines.append(downtime.note)
        if len(downtime.equipment_ids) > 1:
            lines.append(_("Týká se {n} zařízení").format(n=len(downtime.equipment_ids)))
        lines.append(_("Zadal: {who}").format(who=downtime.updated_by or downtime.owner))
        return "\n".join(lines)

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:  # noqa: N802 – Qt API
        """Čára „dnes“ (scéna) a připnutá hlavička + levý sloupec (viewport)."""
        cfg = self.cfg
        x_today = self._x(self.today) + cfg.day_width / 2
        painter.setPen(QPen(QColor(config.TODAY_LINE), 2))
        painter.drawLine(QPointF(x_today, cfg.header_height), QPointF(x_today, self.sceneRect().bottom()))

        # Přetížené dny: výrazný pruh u horního okraje řádku – podbarvení pozadí bývá zakryté bloky
        over = QColor(config.OVERLOAD_TEXT)
        visible = [self.origin + timedelta(days=i) for i in self._visible_days(rect.left(), rect.right())]
        for row in self.rows:
            for day in visible:
                if (downtime := row.downtime.get(day)) is None:
                    continue
                # při souběhu s přetížením pruh nedostupnosti pod červeným, ať jsou vidět oba
                y = cfg.header_height + row.top + (4 if day in row.overbooked else 0)
                painter.fillRect(QRectF(self._x(day), y, cfg.day_width, config.DOWNTIME_BAR_HEIGHT),
                                 self._downtime_color(downtime))
            for day in row.overbooked:
                painter.fillRect(QRectF(self._x(day), cfg.header_height + row.top, cfg.day_width, 4), over)

        if self._selection:
            self._draw_selection(painter)
        if self._drag is not None and self._drag.active:
            self._draw_drag(painter)

        painter.save()
        painter.resetTransform()  # dál se kreslí v souřadnicích viewportu
        offset = self.mapFromScene(QPointF(0, 0))
        self._draw_labels(painter, offset.y())
        self._draw_header(painter, -offset.x())
        painter.restore()

    def _nearest_row(self, y: float) -> RowLayout | None:
        """Řádek pod y (relativně k obsahu); nad / pod plánem nejbližší krajní řádek."""
        if not self.rows:
            return None
        if y < 0:
            return self.rows[0]
        return next((r for r in self.rows if y < r.top + r.height), self.rows[-1])

    def _selected_rows(self, sel: _Selection) -> list[RowLayout]:
        """Souvislé řádky mezi řádkem stisku a řádkem pod myší (prázdné, když zařízení mezitím zmizelo)."""
        ids = [r.equipment.id for r in self.rows]
        if sel.anchor_id not in ids or sel.current_id not in ids:
            return []
        a, b = sorted((ids.index(sel.anchor_id), ids.index(sel.current_id)))
        return self.rows[a:b + 1]

    def _draw_selection(self, painter: QPainter) -> None:
        """Vybrané buňky: nový test (modře, počet dní), nebo nedostupnost (jinou barvou, i počet zařízení)."""
        sel = self._selection
        rows = self._selected_rows(sel)
        if not rows:
            return
        top = self.cfg.header_height + rows[0].top
        rect = QRectF(self._x(sel.start), top, self._x(sel.end) - self._x(sel.start) + self.cfg.day_width,
                      rows[-1].top + rows[-1].height - rows[0].top)
        color = QColor(config.SELECTION_DOWNTIME_FILL if sel.for_downtime else config.SELECTION_FILL)
        fill = QColor(color)
        fill.setAlpha(60)
        painter.fillRect(rect, fill)
        painter.setPen(QPen(color, 2, Qt.PenStyle.DashLine))
        painter.drawRect(rect)
        days = _("{n} d").format(n=(sel.end - sel.start).days + 1)
        text = _("Nedostupnost · {days} · {n} zař.").format(days=days, n=len(rows)) if sel.for_downtime else days
        painter.setFont(self.font_block)
        painter.setPen(QColor(config.LABEL_TEXT) if sel.for_downtime else color)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_drag(self, painter: QPainter) -> None:
        """Během přetahování: dny s překročenou kapacitou červeně a nový termín nad blokem."""
        drag = self._drag
        row = next((r for r in self.rows if r.equipment.id == drag.equipment_id), None)
        if row is None:
            return
        over = QColor(config.OVERLOAD_TEXT)
        over.setAlpha(70)
        for day in drag.conflicts:
            painter.fillRect(QRectF(self._x(day), self.cfg.header_height + row.top, self.cfg.day_width, row.height), over)
        days = (drag.end - drag.start).days + 1
        text = f"{fmt_range(drag.start, drag.end)} ({_('{n} d').format(n=days)}) · {row.equipment.name}"
        if drag.conflicts:
            text += " · ⚠ " + _("přetížení {n} d").format(n=len(drag.conflicts))
        metrics = QFontMetrics(self.font_block)
        top_left = drag.item.pos()
        width = metrics.horizontalAdvance(text) + 12
        # popisek drží uvnitř viditelné části (blok může přesahovat okraj obrazovky)
        visible_left = self.mapToScene(QPoint(int(self.cfg.label_width), 0)).x()
        visible_right = self.mapToScene(QPoint(self.viewport().width(), 0)).x()
        x = max(min(top_left.x(), visible_right - width - 4), visible_left + 4)
        height = metrics.height() + 4
        y = top_left.y() - height - 2
        # nad blokem schovaný pod připnutou hlavičkou → štítek pod blok
        if y < self.mapToScene(QPoint(0, int(self.cfg.header_height))).y() + 2:
            y = top_left.y() + drag.item.boundingRect().height() + 2
        label = QRectF(x, y, width, height)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(config.OVERLOAD_TEXT if drag.conflicts else config.LABEL_TEXT))
        painter.drawRoundedRect(label, 3, 3)
        painter.setPen(QColor("white"))
        painter.setFont(self.font_block)
        painter.drawText(label, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_labels(self, painter: QPainter, dy: float) -> None:
        """Levý sloupec: zařízení jako karty – kontrolka stavu, název na střed, kategorie, vytížení dnes."""
        cfg = self.cfg
        width = cfg.label_width
        height = self.viewport().height()
        painter.fillRect(QRectF(0, 0, width, height), QColor(config.LABEL_BG))
        for row in self.rows:
            y = cfg.header_height + row.top + dy
            if y > height or y + row.height < cfg.header_height:
                continue
            self._draw_label_card(painter, row, self._label_card_rect(row))
        painter.setPen(QPen(QColor(config.GRID_WEEK), 1))
        painter.drawLine(QPointF(width, 0), QPointF(width, height))

    def _draw_label_card(self, painter: QPainter, row: RowLayout, card: QRectF) -> None:
        """Jedna karta zařízení v levém sloupci (`card` = obdélník ve viewportu)."""
        paint_equipment_card(painter, card, row.equipment, row.load_today, self.font_eq_name, self.font_eq_small,
                             self.cfg.font_pt, self._shows_schedule_icon(row))

    def _draw_header(self, painter: QPainter, scroll_x: float) -> None:
        """Hlavička: horní pás týdny (KW + měsíc), spodní pás dny; víkendy a dnešek zvýrazněné."""
        cfg = self.cfg
        vw = self.viewport().width()
        half = cfg.header_height / 2
        painter.fillRect(QRectF(0, 0, vw, cfg.header_height), QColor(config.HEADER_BG))
        painter.setFont(self.font_header)
        metrics = QFontMetrics(self.font_header)
        # zkratky dnů buď u všech, nebo u žádného – rozhoduje nejširší (liší se podle jazyka a písma TV)
        sample_week = date(2024, 1, 1)  # libovolné pondělí
        widest = max(metrics.horizontalAdvance(f"{weekday_short(sample_week + timedelta(days=d))} 30") for d in range(7))
        show_weekday = widest + 6 <= cfg.day_width
        show_number = metrics.horizontalAdvance("30") + 4 <= cfg.day_width

        days = self._visible_days(scroll_x + cfg.label_width, scroll_x + vw)
        painter.setClipRect(QRectF(cfg.label_width, 0, vw - cfg.label_width, cfg.header_height))
        for i in days:
            day = self.origin + timedelta(days=i)
            x = self._x(day) - scroll_x
            cell = QRectF(x, half, cfg.day_width, half)
            is_holiday = self.calendar.name(day) is not None
            if is_holiday:
                painter.fillRect(cell, QColor(config.HOLIDAY_BG))
            elif day.weekday() >= 5:
                painter.fillRect(cell, QColor(config.WEEKEND_BG))
            if day == self.today:
                painter.fillRect(cell, QColor(config.TODAY_LINE))
                painter.setPen(QColor("white"))
            else:
                painter.setPen(QColor(config.HOLIDAY_TEXT if is_holiday else config.HEADER_TEXT))
            label = f"{weekday_short(day)} {day.day}" if show_weekday else str(day.day) if show_number else ""
            if label:
                painter.drawText(cell, Qt.AlignmentFlag.AlignCenter, label)

            if day.weekday() == 0 or i == days.start:
                monday = day - timedelta(days=day.weekday())
                week_x = self._x(monday) - scroll_x
                week = QRectF(week_x, 0, 7 * cfg.day_width, half)
                painter.setPen(QPen(QColor(config.GRID_WEEK), 1))
                painter.drawLine(QPointF(week_x, 0), QPointF(week_x, cfg.header_height))
                iso = monday.isocalendar()
                text = f"{week_label(iso.week)} · {month_name(monday.month)} {monday.year}"
                if metrics.horizontalAdvance(text) > week.width() - 8:
                    text = week_label(iso.week)
                painter.setPen(QColor(config.HEADER_TEXT))
                # text týdne drží u levého okraje viewportu, dokud je týden vidět
                text_rect = QRectF(max(week_x, cfg.label_width) + 4, 0, week.right() - max(week_x, cfg.label_width) - 4, half)
                painter.drawText(text_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                                 metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(text_rect.width())))
        painter.setClipping(False)

        painter.setPen(QPen(QColor(config.GRID_WEEK), 1))
        painter.drawLine(QPointF(cfg.label_width, half), QPointF(vw, half))
        painter.drawLine(QPointF(0, cfg.header_height), QPointF(vw, cfg.header_height))
        corner = QRectF(0, 0, cfg.label_width, cfg.header_height)
        painter.fillRect(corner, QColor(config.HEADER_BG))
        painter.setFont(self.font_label)
        painter.setPen(QColor(config.HEADER_TEXT))
        if not cfg.today_button:  # jinak roh zabírá tlačítko „Dnes“
            painter.drawText(corner.adjusted(10, 0, -6, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                             _("Zařízení · dnes {date}").format(date=fmt_date(self.today, "short")))
        painter.drawLine(QPointF(cfg.label_width, 0), QPointF(cfg.label_width, cfg.header_height))
