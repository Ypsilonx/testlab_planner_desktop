"""Vzhled bloku testu – sdílený Ganttem i legendou, aby vzorek v legendě vypadal přesně jako blok.

Kanály: výplň = barva projektu, styl (šrafa / okraj / ztlumení) = životní cyklus,
pruh vlevo = stav provozu, odznak „!“ = chybí doporučené údaje.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen

from lab_scheduler import config
from lab_scheduler.models import ReservationStatus

STATUS_LABELS = {
    ReservationStatus.TENTATIVE: "Předběžně",
    ReservationStatus.PLANNED: "Naplánováno",
    ReservationStatus.RUNNING: "Běží",
    ReservationStatus.PAUSED: "Pozastaveno",
    ReservationStatus.DONE: "Hotovo",
    ReservationStatus.CANCELLED: "Zrušeno",
}


def mix(color: QColor, other: QColor, ratio: float) -> QColor:
    """Smíchá barvu s jinou; `ratio` = podíl `other` (0–1)."""
    return QColor(
        round(color.red() * (1 - ratio) + other.red() * ratio),
        round(color.green() * (1 - ratio) + other.green() * ratio),
        round(color.blue() * (1 - ratio) + other.blue() * ratio),
    )


def luminance(color: QColor) -> float:
    """Vnímaný jas barvy 0–1 (vážený podle citlivosti oka na R/G/B)."""
    return (0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()) / 255


def effective_fill(project_color: str | None, status: ReservationStatus) -> QColor:
    """Výsledná výplň bloku: barva projektu upravená podle životního cyklu."""
    base = QColor(project_color or config.NO_PROJECT_FILL)
    if status is ReservationStatus.TENTATIVE:
        return mix(base, QColor("white"), config.TENTATIVE_LIGHTEN)
    if status in (ReservationStatus.DONE, ReservationStatus.CANCELLED):
        return mix(base, QColor("#d4d4d8"), config.DONE_MUTE)
    return base


def text_color(fill: QColor) -> QColor:
    """Bílý nebo tmavý text podle jasu výplně – čitelnost při libovolné barvě projektu."""
    dark = luminance(fill) > config.TEXT_LUMINANCE_THRESHOLD
    return QColor(config.BLOCK_TEXT_DARK if dark else config.BLOCK_TEXT)


def paint_block(
    painter: QPainter,
    rect: QRectF,
    project_color: str | None,
    status: ReservationStatus,
    text: str = "",
    font: QFont | None = None,
    badge: bool = False,
    text_left: float | None = None,
) -> None:
    """Vykreslí blok testu do `rect`.

    `text_left` posune začátek textu (blok začínající pod připnutým levým sloupcem).
    """
    base = QColor(project_color or config.NO_PROJECT_FILL)
    fill = effective_fill(project_color, status)
    r = rect.adjusted(1, 1, -1, -1)
    radius = min(4.0, r.height() / 3)
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.fillPath(path, fill)

    if status is ReservationStatus.TENTATIVE:
        hatch = base.darker(110)
        hatch.setAlpha(config.TENTATIVE_HATCH_ALPHA)
        painter.fillPath(path, QBrush(hatch, Qt.BrushStyle.BDiagPattern))

    if status is ReservationStatus.TENTATIVE:
        pen = QPen(base.darker(140), 1.3, Qt.PenStyle.DashLine)
    elif status is ReservationStatus.RUNNING:
        pen = QPen(QColor(config.RUNNING_BORDER), config.STATUS_BORDER_WIDTH)
    elif status is ReservationStatus.PAUSED:
        pen = QPen(QColor(config.PAUSED_BORDER), config.STATUS_BORDER_WIDTH)
    else:
        pen = QPen(fill.darker(130), 1)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)

    badge_size = 0.0
    if badge and r.width() >= 18 and r.height() >= 10:
        badge_size = min(r.height() - 4, 14.0)
        _paint_badge(painter, QPointF(r.right() - badge_size / 2 - 3, r.top() + badge_size / 2 + 2), badge_size)

    if text and font is not None:
        left = r.left() + 5
        if text_left is not None and text_left > left:
            left = text_left + 5
        text_rect = QRectF(left, r.top(), r.right() - left - 4 - (badge_size + 3 if badge_size else 0), r.height())
        metrics = QFontMetrics(font)
        if text_rect.width() >= 12 and text_rect.height() >= metrics.height() * 0.8:
            painter.setFont(font)
            painter.setPen(text_color(fill))
            elided = metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(text_rect.width()))
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)
    painter.restore()


def _paint_badge(painter: QPainter, center: QPointF, size: float) -> None:
    """Kulatý odznak „!“ – test nemá vyplněné doporučené údaje."""
    painter.setPen(QPen(QColor(config.BADGE_TEXT), 1))
    painter.setBrush(QColor(config.BADGE_FILL))
    painter.drawEllipse(center, size / 2, size / 2)
    badge_font = QFont("Segoe UI", max(int(size * 0.55), 6), QFont.Weight.Bold)
    painter.setFont(badge_font)
    painter.drawText(QRectF(center.x() - size / 2, center.y() - size / 2, size, size), Qt.AlignmentFlag.AlignCenter, "!")
