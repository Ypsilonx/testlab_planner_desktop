"""Vysouvací panel u pravého okraje (jako v IDE): najetí myší na jazýček = náhled, klik / 📌 = připnout.

Nepřipnutý panel se vysouvá **přes** hlavní obsah (Gantt se nepřekresluje), připnutý stojí vedle
obsahu v layoutu. Jazýček je v layoutu trvale, aby nezakrýval posuvník Ganttu.
"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from lab_scheduler import config
from lab_scheduler.i18n import _

HANDLE_WIDTH = 24  # px, šířka svislého jazýčku
SLIDE_MS = 160  # délka animace vysunutí / zasunutí
HIDE_DELAY_MS = 350  # jak dlouho po odjetí myší panel ještě zůstane


class _Handle(QWidget):
    """Svislý jazýček s otočeným textem; najetí = vysunout, klik = připnout."""

    hovered = Signal()
    left = Signal()
    clicked = Signal()

    def __init__(self, text: str) -> None:
        super().__init__()
        self._text = text
        self.setFixedWidth(HANDLE_WIDTH)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(_("Najeďte myší pro náhled, kliknutím připnete (F2)"))

    def enterEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Najetí myší → náhled panelu."""
        self.hovered.emit()

    def leaveEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Odjetí z jazýčku (ne do panelu) → zpožděné zasunutí."""
        self.left.emit()

    def mousePressEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Klik → připnout panel."""
        self.clicked.emit()

    def paintEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Pozadí, levá linka a text otočený o 90°."""
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(config.HEADER_BG))
        painter.setPen(QPen(QColor(config.GRID_WEEK), 1))
        painter.drawLine(0, 0, 0, self.height())
        painter.setPen(QColor(config.HEADER_TEXT))
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        painter.translate(self.width() / 2 + 5, 16)
        painter.rotate(90)
        painter.drawText(0, 0, self._text)


class SlideOutHost(QWidget):
    """Hostitel hlavního obsahu a vysouvacího panelu vpravo."""

    pinned_changed = Signal(bool)

    def __init__(self, main: QWidget, title: str, pinned: bool = False) -> None:
        super().__init__()
        self._pinned = pinned
        self._panel_width = 220

        self._panel = QFrame(self)
        self._panel.setFrameShape(QFrame.Shape.StyledPanel)
        self._panel.setAutoFillBackground(True)
        panel_layout = QVBoxLayout(self._panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(0)
        header = QHBoxLayout()
        header.setContentsMargins(8, 4, 4, 4)
        caption = QLabel(title)
        caption.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        self._pin = QToolButton()
        self._pin.setCheckable(True)
        self._pin.setAutoRaise(True)
        self._pin.clicked.connect(lambda checked: self.set_pinned(checked))
        header.addWidget(caption)
        header.addStretch(1)
        header.addWidget(self._pin)
        panel_layout.addLayout(header)
        self._content_layout = panel_layout

        self._slot = QWidget()  # místo pro připnutý panel v layoutu
        self._slot_layout = QVBoxLayout(self._slot)
        self._slot_layout.setContentsMargins(0, 0, 0, 0)
        self._handle = _Handle(title)
        self._handle.hovered.connect(self.slide_in)
        self._handle.left.connect(lambda: self._pinned or self._hide_timer.start())
        self._handle.clicked.connect(lambda: self.set_pinned(True))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(main, 1)
        layout.addWidget(self._slot)
        layout.addWidget(self._handle)

        self._anim = QPropertyAnimation(self._panel, b"geometry", self)
        self._anim.setDuration(SLIDE_MS)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.finished.connect(self._on_anim_finished)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(HIDE_DELAY_MS)
        self._hide_timer.timeout.connect(self._maybe_slide_out)
        self._panel.installEventFilter(self)
        self._sliding_out = False
        self._apply_pinned()

    # --- veřejné API ------------------------------------------------------

    def set_content(self, widget: QWidget) -> None:
        """Vloží obsah panelu (přesune ho sem z jiného rodiče)."""
        self._content_layout.addWidget(widget, 1)

    def set_panel_width(self, width: int) -> None:
        """Šířka panelu podle obsahu."""
        self._panel_width = width
        if self._pinned:
            self._slot.setFixedWidth(width)
        elif self._panel.isVisible():
            self._panel.setGeometry(self._open_rect())

    def is_pinned(self) -> bool:
        """Je panel připnutý?"""
        return self._pinned

    def set_pinned(self, pinned: bool) -> None:
        """Připne (panel v layoutu vedle obsahu) nebo odepne (vysouvací náhled)."""
        if pinned == self._pinned:
            self._pin.setChecked(pinned)
            return
        self._pinned = pinned
        self._apply_pinned()
        self.pinned_changed.emit(pinned)

    def slide_in(self) -> None:
        """Vysune nepřipnutý panel přes obsah."""
        if self._pinned:
            return
        self._hide_timer.stop()
        if self._panel.isVisible() and not self._sliding_out:
            return
        self._sliding_out = False
        start = self._panel.geometry() if self._panel.isVisible() else self._closed_rect()
        self._panel.setGeometry(start)
        self._panel.show()
        self._panel.raise_()
        self._animate(start, self._open_rect())

    # --- vnitřní ----------------------------------------------------------

    def _apply_pinned(self) -> None:
        """Přesune panel mezi layoutem (připnuto) a volným překryvem (náhled)."""
        self._anim.stop()
        self._hide_timer.stop()
        self._pin.setChecked(self._pinned)
        self._pin.setText("📌 " + (_("Odepnout") if self._pinned else _("Připnout")))
        if self._pinned:
            self._slot_layout.addWidget(self._panel)
            self._slot.setFixedWidth(self._panel_width)
            self._panel.show()
        else:
            self._slot_layout.removeWidget(self._panel)
            self._panel.setParent(self)
            self._panel.hide()
        self._slot.setVisible(self._pinned)
        self._handle.setVisible(not self._pinned)

    def _open_rect(self) -> QRect:
        """Poloha vysunutého panelu: těsně vlevo od jazýčku, přes celou výšku."""
        right = self._handle.x()
        return QRect(right - self._panel_width, 0, self._panel_width, self.height())

    def _closed_rect(self) -> QRect:
        """Poloha zasunutého panelu (nulová šířka u jazýčku)."""
        return QRect(self._handle.x(), 0, 0, self.height())

    def _animate(self, start: QRect, end: QRect) -> None:
        """Spustí animaci geometrie panelu."""
        self._anim.stop()
        self._anim.setStartValue(start)
        self._anim.setEndValue(end)
        self._anim.start()

    def _maybe_slide_out(self) -> None:
        """Zasune panel, pokud nad ním ani nad jazýčkem není myš."""
        if self._pinned or self._panel.underMouse() or self._handle.underMouse():
            return
        self._sliding_out = True
        self._animate(self._panel.geometry(), self._closed_rect())

    def _on_anim_finished(self) -> None:
        """Po dokončeném zasunutí panel skryje."""
        if self._sliding_out:
            self._panel.hide()
            self._sliding_out = False

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 – Qt API
        """Odjetí myší z nepřipnutého panelu spustí zpožděné zasunutí, návrat ho zruší."""
        if obj is self._panel and not self._pinned:
            if event.type() == event.Type.Leave:
                self._hide_timer.start()
            elif event.type() == event.Type.Enter:
                self._hide_timer.stop()
        return super().eventFilter(obj, event)

    def resizeEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Vysunutý panel drží výšku okna."""
        super().resizeEvent(event)
        if not self._pinned and self._panel.isVisible() and not self._sliding_out:
            self._panel.setGeometry(self._open_rect())

