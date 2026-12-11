"""Blok jednoho testu v Ganttově diagramu (zatím jen zobrazení + tooltip, bez editace)."""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QRectF
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import QGraphicsItem, QStyleOptionGraphicsItem, QWidget

from lab_scheduler.models import (
    FIELD_LABELS,
    RECOMMENDED_FIELDS,
    Project,
    Reservation,
    ReservationStatus,
    TestState,
    missing_fields,
)
from lab_scheduler.ui.block_style import STATUS_LABELS, paint_block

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
        self.project = project
        self.state = state
        self.missing = missing_fields(res, RECOMMENDED_FIELDS) if res.status not in _NO_BADGE else []
        self._rect = QRectF(0, 0, width, height)
        self._font = font
        self.setAcceptHoverEvents(True)
        self.setToolTip(_tooltip(res, equipment_name, project, state, self.missing))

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


def _tooltip(
    res: Reservation, equipment_name: str, project: Project | None, state: TestState | None, missing: list[str]
) -> str:
    """HTML tooltip s metadaty testu (dočasně – v tasku 4 ho nahradí popup karta)."""
    days = (res.end_date - res.start_date).days + 1
    lines = [
        f"<b>{escape(res.title)}</b>",
        f"{escape(project.name if project else '(bez projektu)')} · {escape(equipment_name)}",
        f"{res.start_date:%d.%m.} – {res.end_date:%d.%m.%Y} ({days} d)",
        f"Stav: {STATUS_LABELS[res.status]}" + (f" · {escape(state.icon)} {escape(state.name)}" if state else ""),
        f"Sloty: {res.slots_used} · Vlastník: {escape(res.owner)}",
    ]
    if res.comments:
        last = res.comments[-1]
        lines.append(f"<i>{escape(last.author)}: {escape(last.text)}</i>")
    if missing:
        lines.append("<span style='color:#b45309'>Chybí: " + ", ".join(FIELD_LABELS[f] for f in missing) + "</span>")
    if res.data_folder:
        lines.append(f"<span style='color:#666'>{escape(res.data_folder)}</span>")
    return "<br>".join(lines)
