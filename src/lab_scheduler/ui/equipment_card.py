"""Karta zařízení v levém sloupci (Gantt i pohled Den): kontrolka stavu, název, kategorie, odznak vytížení."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen

from lab_scheduler import config
from lab_scheduler.models import Equipment


def paint_equipment_card(painter: QPainter, card: QRectF, eq: Equipment, load: int, font_name: QFont,
                         font_small: QFont, font_pt: int) -> None:
    """Vykreslí kartu zařízení `eq` do `card`; `load` = obsazené sloty (odznak „load/kapacita“, nad ní červeně)."""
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

    # název (zalomí se, pokud je karta dost vysoká) a pod ním kategorie, celé na střed
    text_left = center.x() + dot + 4
    text = QRectF(text_left, card.top() + 2, pill.left() - 4 - text_left, card.height() - 4)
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
