"""Legenda Ganttu: projekty (barvy), životní cyklus (styly), stavy provozu, nedostupnost a značky."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QGridLayout, QLabel, QVBoxLayout, QWidget

from lab_scheduler import config
from lab_scheduler.i18n import _
from lab_scheduler.models import DowntimeKind, Project, ReservationStatus, TestState
from lab_scheduler.ui.block_style import STATUS_LABELS, paint_block

# Neutrální barva vzorků životního cyklu (projektová barva by sváděla k záměně s projektem)
_SAMPLE_COLOR = "#64748b"
_LIFECYCLE = [
    ReservationStatus.TENTATIVE,
    ReservationStatus.PLANNED,
    ReservationStatus.RUNNING,
    ReservationStatus.PAUSED,
    ReservationStatus.DONE,
]


class Swatch(QWidget):
    """Malý vzorek vykreslený funkcí `draw(painter, rect)`."""

    def __init__(self, draw: Callable[[QPainter, QRectF], None], size: QSize) -> None:
        super().__init__()
        self._draw = draw
        self.setFixedSize(size)

    def paintEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Vykreslí vzorek přes celou plochu widgetu."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._draw(painter, QRectF(self.rect()))


class LegendWidget(QWidget):
    """Legenda: sekce pod sebou (obsah vysouvacího panelu)."""

    def __init__(self, font_pt: int = 9) -> None:
        super().__init__()
        self._font_pt = font_pt
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(8, 6, 8, 6)
        self._boxes: list[QWidget] = []

    def set_font_pt(self, font_pt: int) -> None:
        """Velikost písma (Desktop / TV); projeví se při dalším `set_data`."""
        self._font_pt = font_pt

    def set_data(self, projects: list[Project], states: list[TestState], used_project_ids: set[str],
                 downtime_kinds: list[DowntimeKind]) -> None:
        """Znovu sestaví obsah; projekty jen aktivní nebo použité ve viditelných testech."""
        for box in self._boxes:
            self._layout.removeWidget(box)
            box.deleteLater()
        while self._layout.count():  # odstraní koncový stretch z minulého sestavení
            self._layout.takeAt(0)
        swatch = QSize(self._font_pt * 4, int(self._font_pt * 1.9))
        shown = [p for p in projects if p.active or p.id in used_project_ids]
        self._boxes = [
            self._section(_("Projekty"), [(_block(p.color, ReservationStatus.PLANNED), p.name) for p in shown], swatch),
            self._section(_("Plánování"), [
                (_block(_SAMPLE_COLOR, status), STATUS_LABELS[status]) for status in _LIFECYCLE
            ], swatch),
            self._section(_("Stav provozu"), [
                (_icon(s.icon), s.name) for s in states if s.active
            ], swatch),
            self._section(_("Nedostupnost"), [
                (_downtime(k.color), k.name) for k in downtime_kinds if k.active
            ], swatch),
            self._section(_("Značky"), [
                (_block(_SAMPLE_COLOR, ReservationStatus.PLANNED, badge=True), _("Chybí doporučené údaje")),
                (_overload, _("Přetížená kapacita")),
                (_today, _("Dnes")),
                (_holiday, _("Státní svátek")),
            ], swatch),
        ]
        for box in self._boxes:
            self._layout.addWidget(box)
        self._layout.addStretch(1)

    def _section(self, title: str, rows: list[tuple[Callable[[QPainter, QRectF], None], str]], swatch: QSize) -> QWidget:
        """Vytvoří sekci: nadpis a řádky „vzorek + popis“."""
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 6)
        layout.setSpacing(3)
        heading = QLabel(title)
        heading.setFont(QFont("Segoe UI", self._font_pt, QFont.Weight.Bold))
        layout.addWidget(heading)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(3)
        for row, (draw, text) in enumerate(rows):
            label = QLabel(text)
            label.setFont(QFont("Segoe UI", self._font_pt))
            grid.addWidget(Swatch(draw, swatch), row, 0)
            grid.addWidget(label, row, 1)
        grid.setColumnStretch(2, 1)
        layout.addLayout(grid)
        return box


def _icon(icon: str):
    """Vrátí kreslicí funkci vzorku stavu provozu: emoji na středu."""

    def draw(painter: QPainter, rect: QRectF) -> None:
        painter.setFont(QFont("Segoe UI Emoji", max(int(rect.height() * 0.6), 9)))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, icon)

    return draw


def _block(color: str, status: ReservationStatus, badge: bool = False):
    """Vrátí kreslicí funkci vzorku bloku (stejné kreslení jako v Ganttu)."""
    return lambda painter, rect: paint_block(painter, rect, color, status, badge=badge)


def _overload(painter: QPainter, rect: QRectF) -> None:
    """Vzorek přetížení: červený pruh u horního okraje buňky."""
    painter.fillRect(rect, QColor(config.OVERBOOKED_BG))
    painter.fillRect(QRectF(rect.left(), rect.top(), rect.width(), 4), QColor(config.OVERLOAD_TEXT))


def _downtime(color: str):
    """Vrátí kreslicí funkci vzorku nedostupnosti: podbarvení a pruh barvou druhu (jako v Ganttu)."""

    def draw(painter: QPainter, rect: QRectF) -> None:
        fill = QColor(color)
        fill.setAlpha(config.DOWNTIME_ALPHA)
        painter.fillRect(rect, fill)
        painter.fillRect(QRectF(rect.left(), rect.top(), rect.width(), config.DOWNTIME_BAR_HEIGHT), QColor(color))

    return draw


def _today(painter: QPainter, rect: QRectF) -> None:
    """Vzorek čáry „dnes“."""
    painter.setPen(QPen(QColor(config.TODAY_LINE), 2))
    x = rect.center().x()
    painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))


def _holiday(painter: QPainter, rect: QRectF) -> None:
    """Vzorek podbarvení svátku."""
    painter.fillRect(rect, QColor(config.HOLIDAY_BG))
    painter.setPen(QColor(config.HOLIDAY_TEXT))
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "24")
