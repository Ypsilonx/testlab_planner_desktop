"""Blok jedné rezervace v Ganttově diagramu (detaily ukazuje `popup_card`)."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsItem, QStyleOptionGraphicsItem, QWidget

from lab_scheduler import config
from lab_scheduler.ui.block_info import BlockInfo
from lab_scheduler.ui.block_style import paint_block
from lab_scheduler.ui.popup_card import card_html


class ReservationItem(QGraphicsItem):
    """Obdélník rezervace umístěný v souřadnicích scény; vzhled viz `block_style.paint_block`."""

    def __init__(self, info: BlockInfo, width: float, height: float, font: QFont, text: str | None = None) -> None:
        """`text` nahradí výchozí popisek bloku (pohled Den před něj přidá čas)."""
        super().__init__()
        self.info = info
        self.res = info.res
        self.missing = info.missing
        self.highlighted = False  # obrys: myš je nad některým blokem téhož testu
        self._rect = QRectF(0, 0, width, height)
        self._font = font
        self._text = info.label if text is None else text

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
        """Oblast, kterou blok kreslí (včetně tlustšího okraje běžícího testu a obrysu sourozence)."""
        return self._rect.adjusted(-3, -3, 3, 3)

    def shape(self) -> QPainterPath:
        """Plocha pro klik a najetí myší = jen blok, bez okraje obrysu – jinak by klik na okraj
        bloku chytil sousední navazující blok (jeho rozšířený `boundingRect`)."""
        path = QPainterPath()
        path.addRect(self._rect)
        return path

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        """Vykreslí blok; text bloku začínajícího pod připnutým sloupcem se posune na viditelný okraj."""
        project = self.info.project
        paint_block(
            painter,
            self._rect,
            project.color if project else None,
            self.res.status,
            self._text,
            self._font,
            badge=bool(self.missing),
            text_left=self._visible_left() - self.pos().x(),
        )
        if self.highlighted:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(config.SIBLING_OUTLINE), config.SIBLING_OUTLINE_WIDTH))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(self._rect.adjusted(-1, -1, 1, 1), 4, 4)
            painter.restore()

    def set_highlighted(self, on: bool) -> None:
        """Zapne/vypne obrys sourozence (blok stejného testu jako ten pod myší)."""
        if self.highlighted != on:
            self.highlighted = on
            self.update()

    def _visible_left(self) -> float:
        """Scénová x-souřadnice prvního viditelného bodu vpravo od připnutého levého sloupce."""
        views = self.scene().views() if self.scene() else []
        if not views:
            return float("-inf")
        view = views[0]
        return view.horizontalScrollBar().value() + view.cfg.label_width

    def card(self, link: bool, day: date | None = None) -> tuple[str, str]:
        """Obsah karty s detaily: (html, cesta ke složce); `day` = den pod myší (čas v rozvrhu dne)."""
        return card_html(self.info, link, day), self.info.test.data_folder if self.info.test else ""

    def card_key(self, day: date) -> str:
        """Klíč karty: u vícedenní rozvržené rezervace i den – přejetí na jiný den kartu přepíše (jiný čas)."""
        res = self.res
        return f"{res.id}@{day.isoformat()}" if res.day_times and res.start_date != res.end_date else res.id
