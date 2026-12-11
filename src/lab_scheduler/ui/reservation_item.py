"""Blok jednoho testu v Ganttově diagramu (zatím jen zobrazení; detaily ukazuje `popup_card`)."""

from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import QGraphicsItem, QStyleOptionGraphicsItem, QWidget

from lab_scheduler.models import (
    RECOMMENDED_FIELDS,
    Project,
    Reservation,
    ReservationStatus,
    TestState,
    missing_fields,
)
from lab_scheduler.ui.block_style import paint_block
from lab_scheduler.ui.popup_card import card_html

# U hotových a zrušených testů už chybějící údaje nikoho nezajímají
_NO_BADGE = {ReservationStatus.DONE, ReservationStatus.CANCELLED}


class ReservationItem(QGraphicsItem):
    """Obdélník testu umístěný v souřadnicích scény; vzhled viz `block_style.paint_block`."""

    def __init__(
        self,
        res: Reservation,
        equipment_name: str,
        project: Project | None,
        state: TestState | None,
        width: float,
        height: float,
        font: QFont,
    ) -> None:
        super().__init__()
        self.res = res
        self.equipment_name = equipment_name
        self.project = project
        self.state = state
        self.missing = missing_fields(res, RECOMMENDED_FIELDS) if res.status not in _NO_BADGE else []
        self._rect = QRectF(0, 0, width, height)
        self._font = font

    @property
    def width(self) -> float:
        """Šířka bloku (px ve scéně)."""
        return self._rect.width()

    def set_width(self, width: float) -> None:
        """Změní šířku bloku (náhled při změně délky tažením za okraj)."""
        self.prepareGeometryChange()
        self._rect.setWidth(width)
        self.update()

    def boundingRect(self) -> QRectF:
        """Oblast, kterou blok kreslí (včetně tlustšího okraje běžícího testu)."""
        return self._rect.adjusted(-2, -2, 2, 2)

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        """Vykreslí blok; text bloku začínajícího pod připnutým sloupcem se posune na viditelný okraj."""
        text = (f"{self.state.icon} " if self.state and self.state.icon else "") + self.res.title
        paint_block(
            painter,
            self._rect,
            self.project.color if self.project else None,
            self.res.status,
            text,
            self._font,
            badge=bool(self.missing),
            text_left=self._visible_left() - self.pos().x(),
        )

    def _visible_left(self) -> float:
        """Scénová x-souřadnice prvního viditelného bodu vpravo od připnutého levého sloupce."""
        views = self.scene().views() if self.scene() else []
        if not views:
            return float("-inf")
        view = views[0]
        return view.horizontalScrollBar().value() + view.cfg.label_width


    def card(self, link: bool) -> tuple[str, str]:
        """Obsah karty s detaily: (html, cesta ke složce)."""
        return card_html(self.res, self.equipment_name, self.project, self.state, self.missing, link), self.res.data_folder
