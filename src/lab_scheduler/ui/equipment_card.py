"""Karta zařízení v levém sloupci (Gantt i pohled Den): kontrolka stavu, název, kategorie, odznak vytížení."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen

from lab_scheduler import config
from lab_scheduler.i18n import _
from lab_scheduler.models import Equipment

SCHEDULE_ICON = "⏱"  # ikona hodinového zařízení – klik otevře rozvrh dne


def schedule_button_rect(card: QRectF, font_name: QFont, font_small: QFont) -> QRectF:
    """Tlačítko rozvrhu dne v kartě (podle něj se pozná i klik).

    Vejde-li se, je to druhý řádek karty přes celou šířku („⏱ Rozvrh dne“); v nízké kartě
    (zařízení s 1 slotem) jen malá ikona vlevo od odznaku vytížení.
    """
    small = QFontMetrics(font_small)
    height = small.height() + 10
    if card.height() >= QFontMetrics(font_name).height() + height + 12:
        return QRectF(card.left() + 6, card.bottom() - 5 - height, card.width() - 12, height)
    size = small.height() + 6
    pill_max = small.horizontalAdvance("99/99") + 10  # místo pro nejširší odznak, ať ikona neskáče
    return QRectF(card.right() - 5 - pill_max - 4 - size, card.center().y() - size / 2, size, size)


def paint_equipment_card(painter: QPainter, card: QRectF, eq: Equipment, load: int, font_name: QFont,
                         font_small: QFont, font_pt: int, schedule_icon: bool = False) -> None:
    """Vykreslí kartu zařízení `eq` do `card`; `load` = obsazené sloty (odznak „load/kapacita“, nad ní červeně).

    `schedule_icon` = u hodinového zařízení tlačítko rozvrhu dne (`schedule_button_rect`).
    """
    painter.setPen(QPen(QColor(config.LABEL_CARD_BORDER), 1))
    painter.setBrush(QColor(config.LABEL_CARD_BG))
    painter.drawRoundedRect(card, 5, 5)
    button = schedule_button_rect(card, font_name, font_small) if schedule_icon else None
    wide = button is not None and button.width() > button.height() * 2
    # obsah karty (tečka, název, odznak) se centruje nad širokým tlačítkem
    body = QRectF(card.left(), card.top(), card.width(), button.top() - card.top()) if wide else card

    # kontrolka: plná tečka ve světlejším „svitu“ stejné barvy
    dot = max(font_pt * 0.8, 7)
    center = QPointF(card.left() + 6 + dot, body.center().y())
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
    pill = QRectF(card.right() - pill_w - 5, body.center().y() - pill_h / 2, pill_w, pill_h)
    overloaded = load > eq.capacity
    painter.setBrush(QColor(config.LOAD_PILL_FULL_BG if overloaded else config.LOAD_PILL_BG))
    painter.drawRoundedRect(pill, pill_h / 2, pill_h / 2)
    painter.setFont(font_small)
    painter.setPen(QColor(config.OVERLOAD_TEXT if overloaded else config.LABEL_TEXT))
    painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, load_text)
    right_edge = pill.left()
    if button is not None:
        painter.setPen(QPen(QColor(config.SCHEDULE_BUTTON_BORDER), 1))
        painter.setBrush(QColor(config.SCHEDULE_BUTTON_BG))
        painter.drawRoundedRect(button, 4, 4)
        painter.setPen(QColor(config.LABEL_TEXT))
        label = f"{SCHEDULE_ICON} {_('Rozvrh dne')}" if wide else SCHEDULE_ICON
        painter.drawText(button, Qt.AlignmentFlag.AlignCenter,
                         small.elidedText(label, Qt.TextElideMode.ElideRight, int(button.width() - 6)))
        if not wide:
            right_edge = button.left()

    # název (zalomí se, pokud je karta dost vysoká) a pod ním kategorie, celé na střed
    text_left = center.x() + dot + 4
    text = QRectF(text_left, body.top() + 2, right_edge - 4 - text_left, body.height() - 4)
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
