"""Karta zařízení v levém sloupci (Gantt i pohled Den): kontrolka stavu, název, kategorie, odznak vytížení."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen

from lab_scheduler import config
from lab_scheduler.models import Equipment


SCHEDULE_ICON = "⏱"  # ikona hodinového zařízení – klik otevře rozvrh dne


def schedule_icon_rect(card: QRectF, font_small: QFont) -> QRectF:
    """Obdélník ikony rozvrhu vlevo od odznaku vytížení (pevná poloha – podle ní se pozná i klik)."""
    small = QFontMetrics(font_small)
    size = small.height() + 6
    pill_max = small.horizontalAdvance("99/99") + 10  # místo pro nejširší odznak, ať ikona neskáče
    return QRectF(card.right() - 5 - pill_max - 4 - size, card.center().y() - size / 2, size, size)


def paint_equipment_card(painter: QPainter, card: QRectF, eq: Equipment, load: int, font_name: QFont,
                         font_small: QFont, font_pt: int, schedule_icon: bool = False) -> None:
    """Vykreslí kartu zařízení `eq` do `card`; `load` = obsazené sloty (odznak „load/kapacita“, nad ní červeně).

    `schedule_icon` = u hodinového zařízení ikona ⏱ vlevo od odznaku (otevírá rozvrh dne).
    """
    painter.setPen(QPen(QColor(config.LABEL_CARD_BORDER), 1))
    painter.setBrush(QColor(config.LABEL_CARD_BG))
    painter.drawRoundedRect(card, 5, 5)

    # kontrolka: plná tečka ve světlejším „svitu“ stejné barvy
    dot = max(font_pt * 0.8, 7)
    center = QPointF(card.left() + 6 + dot, card.center().y())
    color = QColor(config.EQUIPMENT_DOT[eq.status])
    glow = QColor(color)
    glow.setAlpha(60)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(glow)
    painter.drawEllipse(center, dot * 0.95, dot * 0.95)
    painter.setBrush(color)
    painter.drawEllipse(center, dot / 2, dot / 2)

    # odznak vytížení dnes (např. 2/4), při přetížení červený
    small = QFontMetrics(font_small)
    load_text = f"{load}/{eq.capacity}"
    pill_w = small.horizontalAdvance(load_text) + 10
    pill_h = small.height() + 2
    pill = QRectF(card.right() - pill_w - 5, card.center().y() - pill_h / 2, pill_w, pill_h)
    overloaded = load > eq.capacity
    painter.setBrush(QColor(config.LOAD_PILL_FULL_BG if overloaded else config.LOAD_PILL_BG))
    painter.drawRoundedRect(pill, pill_h / 2, pill_h / 2)
    painter.setFont(font_small)
    painter.setPen(QColor(config.OVERLOAD_TEXT if overloaded else config.LABEL_TEXT))
    painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, load_text)
    right_edge = pill.left()
    if schedule_icon:
        icon = schedule_icon_rect(card, font_small)
        painter.setPen(QPen(QColor(config.LABEL_CARD_BORDER), 1))
        painter.setBrush(QColor(config.LOAD_PILL_BG))
        painter.drawRoundedRect(icon, 4, 4)
        painter.setPen(QColor(config.LABEL_TEXT))
        painter.drawText(icon, Qt.AlignmentFlag.AlignCenter, SCHEDULE_ICON)
        right_edge = icon.left()

    # název (zalomí se, pokud je karta dost vysoká) a pod ním kategorie, celé na střed
    text_left = center.x() + dot + 4
    text = QRectF(text_left, card.top() + 2, right_edge - 4 - text_left, card.height() - 4)
    metrics = QFontMetrics(font_name)
    flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
    name_box = metrics.boundingRect(text.toRect(), flags, eq.name)
    if name_box.height() > text.height():
        name = metrics.elidedText(eq.name, Qt.TextElideMode.ElideRight, int(text.width()))
        name_h = metrics.height()
    else:
        name, name_h = eq.name, name_box.height()
    show_category = bool(eq.category) and name_h + small.height() <= text.height()
    block_h = name_h + (small.height() if show_category else 0)
    top = text.center().y() - block_h / 2
    painter.setFont(font_name)
    painter.setPen(QColor(config.LABEL_TEXT))
    painter.drawText(QRectF(text.left(), top, text.width(), name_h), flags, name)
    if show_category:
        painter.setFont(font_small)
        painter.setPen(QColor(config.CARD_MUTED))
        painter.drawText(QRectF(text.left(), top + name_h, text.width(), small.height()),
                         Qt.AlignmentFlag.AlignCenter,
                         small.elidedText(eq.category, Qt.TextElideMode.ElideRight, int(text.width())))
