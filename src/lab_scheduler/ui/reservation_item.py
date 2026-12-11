"""Blok jednoho testu v Ganttově diagramu (zatím jen zobrazení + tooltip, bez editace)."""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QGraphicsItem, QStyleOptionGraphicsItem, QWidget

from lab_scheduler import config
from lab_scheduler.models import Project, Reservation, ReservationStatus, TestState

STATUS_LABELS = {
    ReservationStatus.TENTATIVE: "Předběžná",
    ReservationStatus.PLANNED: "Naplánováno",
    ReservationStatus.RUNNING: "Běží",
    ReservationStatus.PAUSED: "Pozastaveno",
    ReservationStatus.DONE: "Hotovo",
    ReservationStatus.CANCELLED: "Zrušeno",
}

_LIGHT_FILL = {ReservationStatus.TENTATIVE, ReservationStatus.DONE, ReservationStatus.CANCELLED}


class ReservationItem(QGraphicsItem):
    """Obdélník testu umístěný v souřadnicích scény; vzhled podle stavu testu."""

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
        self.project = project
        self.state = state
        self._rect = QRectF(0, 0, width, height)
        self._font = font
        self.setAcceptHoverEvents(True)
        self.setToolTip(_tooltip(res, equipment_name, project, state))

    def boundingRect(self) -> QRectF:
        """Oblast, kterou blok kreslí (včetně tlustšího okraje běžícího testu)."""
        return self._rect.adjusted(-2, -2, 2, 2)

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        """Vykreslí blok: výplň a okraj podle stavu, název (u běžícího testu i fázi)."""
        status = self.res.status
        fill = QColor(config.STATUS_FILL[status])
        rect = self._rect.adjusted(1, 1, -1, -1)
        radius = min(4.0, rect.height() / 3)

        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(fill)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(rect, radius, radius)

        if status is ReservationStatus.TENTATIVE:
            painter.setBrush(QBrush(fill.darker(135), Qt.BrushStyle.BDiagPattern))
            painter.drawRoundedRect(rect, radius, radius)
            pen = QPen(fill.darker(170), 1.2, Qt.PenStyle.DashLine)
        elif status is ReservationStatus.RUNNING:
            pen = QPen(QColor(config.RUNNING_BORDER), 3)
        else:
            pen = QPen(fill.darker(125), 1)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(pen)
        painter.drawRoundedRect(rect, radius, radius)

        text = self.res.title
        if self.state:
            text = f"{text} · {self.state.name}"
        text_rect = rect.adjusted(5, 0, -4, 0)
        # Blok začínající vlevo pod připnutým sloupcem: text se posune na viditelný okraj
        visible_left = self._visible_left() - self.pos().x()
        if visible_left > text_rect.left():
            text_rect.setLeft(visible_left + 5)
        metrics = QFontMetrics(self._font)
        if text_rect.width() < 12 or text_rect.height() < metrics.height() * 0.8:
            return
        painter.setFont(self._font)
        painter.setPen(QColor(config.BLOCK_TEXT_LIGHT_BG if status in _LIGHT_FILL else config.BLOCK_TEXT))
        elided = metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(text_rect.width()))
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)

    def _visible_left(self) -> float:
        """Scénová x-souřadnice prvního viditelného bodu vpravo od připnutého levého sloupce."""
        views = self.scene().views() if self.scene() else []
        if not views:
            return float("-inf")
        view = views[0]
        return view.horizontalScrollBar().value() + view.cfg.label_width


def _tooltip(res: Reservation, equipment_name: str, project: Project | None, state: TestState | None) -> str:
    """HTML tooltip s metadaty testu (dočasně místo plnohodnotné popup karty z fáze 3)."""
    days = (res.end_date - res.start_date).days + 1
    lines = [
        f"<b>{escape(res.title)}</b>",
        f"{escape(project.name if project else '(bez projektu)')} · {escape(equipment_name)}",
        f"{res.start_date:%d.%m.} – {res.end_date:%d.%m.%Y} ({days} d)",
        f"Stav: {STATUS_LABELS[res.status]}" + (f" · {escape(state.name)}" if state else ""),
        f"Sloty: {res.slots_used} · Vlastník: {escape(res.owner)}",
    ]
    if res.comments:
        last = res.comments[-1]
        lines.append(f"<i>{escape(last.author)}: {escape(last.text)}</i>")
    if res.data_folder:
        lines.append(f"<span style='color:#666'>{escape(res.data_folder)}</span>")
    return "<br>".join(lines)
