"""Karta s detaily testu po najetí myší na blok (nahrazuje tooltip).

Karta je samostatné okno typu ToolTip bez aktivace (nebere fokus hlavnímu oknu). Ukáže se se
zpožděním, při přejetí na jiný blok se přepne hned (nebliká) a zůstane otevřená, když na ni
uživatel přejede myší – kvůli klikacímu odkazu na složku s daty.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from html import escape

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout

from lab_scheduler import config
from lab_scheduler.day_schedule import fmt_time
from lab_scheduler.i18n import _, fmt_date, fmt_range, plural
from lab_scheduler.models import TEST_FIELD_LABELS, ReservationStatus
from lab_scheduler.ui.block_info import BlockInfo
from lab_scheduler.ui.block_style import STATUS_LABELS
from lab_scheduler.ui.explorer import FolderOpener

FOLDER_LINK = "open-folder"  # href odkazu; skutečná cesta je v `_folder` (UNC by se v URL rozbila)
_CURSOR_GAP = QPoint(16, 20)  # odstup karty od kurzoru


class PopupCard(QFrame):
    """Plovoucí karta; řízení přes `hover` / `unhover`, obsah přes funkci vracející (html, složka)."""

    folder_failed = Signal(str)  # složku se nepodařilo otevřít (text chyby pro stavový řádek)

    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFrameShape(QFrame.Shape.Box)
        self.setStyleSheet(
            f"PopupCard {{ background: {config.CARD_BG}; border: 1px solid {config.CARD_BORDER}; }}"
            f" QLabel {{ color: {config.LABEL_TEXT}; }}"
        )
        self._label = QLabel()
        self._label.setTextFormat(Qt.TextFormat.RichText)
        self._label.setWordWrap(True)
        self._label.linkActivated.connect(self._on_link)
        self._opener = FolderOpener(self)
        self._opener.failed.connect(self.folder_failed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.addWidget(self._label)

        self.current_key: str | None = None
        self._folder = ""
        self._pending: tuple[str, Callable[[], tuple[str, str]], QPoint] | None = None
        self._show_timer = QTimer(self, singleShot=True, interval=config.CARD_SHOW_DELAY_MS)
        self._show_timer.timeout.connect(self._show_pending)
        self._hide_timer = QTimer(self, singleShot=True, interval=config.CARD_HIDE_DELAY_MS)
        self._hide_timer.timeout.connect(self.hide_now)

    # --- řízení -----------------------------------------------------------

    def set_style(self, font_pt: int, width: int) -> None:
        """Velikost písma a šířka karty podle režimu (Desktop / TV)."""
        self._label.setFont(QFont("Segoe UI", font_pt))
        self._label.setFixedWidth(width)

    def hover(self, key: str, content: Callable[[], tuple[str, str]], global_pos: QPoint) -> None:
        """Myš je nad blokem `key`; `content()` vrátí (html, složka) až ve chvíli zobrazení."""
        self._hide_timer.stop()
        if self.isVisible():
            if key != self.current_key:
                self._show(key, content, global_pos)  # přejetí na jiný blok: hned, bez bliknutí
            return
        self._pending = (key, content, global_pos)
        if not self._show_timer.isActive():
            self._show_timer.start()

    def unhover(self) -> None:
        """Myš opustila blok – karta se zavře s malým zpožděním (dá se na ni ještě přejet)."""
        self._show_timer.stop()
        self._pending = None
        if self.isVisible():
            self._hide_timer.start()

    def refresh(self, content: Callable[[], tuple[str, str]] | None) -> None:
        """Po obnovení dat: aktualizuje obsah otevřené karty, `None` = test zmizel → zavřít."""
        if not self.isVisible():
            return
        if content is None:
            self.hide_now()
        else:
            self._set_content(content)

    def hide_now(self) -> None:
        """Okamžitě zavře kartu (scroll, zoom, odchod z okna)."""
        self._show_timer.stop()
        self._hide_timer.stop()
        self._pending = None
        self.current_key = None
        self.hide()

    # --- vnitřní ----------------------------------------------------------

    def _show_pending(self) -> None:
        """Uplynulo zpoždění – ukázat kartu pro blok, nad kterým myš zůstala."""
        if self._pending:
            self._show(*self._pending)
            self._pending = None

    def _show(self, key: str, content: Callable[[], tuple[str, str]], global_pos: QPoint) -> None:
        """Naplní kartu a umístí ji vedle kurzoru tak, aby nepřesáhla obrazovku."""
        self.current_key = key
        self._set_content(content)
        self.adjustSize()
        pos = global_pos + _CURSOR_GAP
        screen = QGuiApplication.screenAt(global_pos) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        if pos.x() + self.width() > area.right():
            pos.setX(global_pos.x() - self.width() - _CURSOR_GAP.x())
        if pos.y() + self.height() > area.bottom():
            pos.setY(global_pos.y() - self.height() - _CURSOR_GAP.y())
        self.move(max(pos.x(), area.left()), max(pos.y(), area.top()))
        self.show()

    def _set_content(self, content: Callable[[], tuple[str, str]]) -> None:
        """Vloží HTML a zapamatuje si cestu ke složce pro odkaz."""
        html, self._folder = content()
        self._label.setText(html)
        # zalamovaný text: výška závisí na šířce; bez pevné výšky dá adjustSize() menší rozměr, než
        # pak vynutí layout, a Windows hlásí „QWindowsWindow::setGeometry: Unable to set geometry“.
        # Předchozí pevnou výšku nejdřív uvolnit – heightForWidth ji respektuje, takže by karta jen
        # rostla (např. po návratu z TV režimu zůstala vysoká).
        self._label.setMinimumHeight(0)
        self._label.setMaximumHeight(16777215)  # QWIDGETSIZE_MAX
        self._label.setFixedHeight(self._label.heightForWidth(self._label.width()))
        self.adjustSize()

    def _on_link(self, href: str) -> None:
        """Klik na odkaz: otevře složku v Průzkumníku (na pozadí, nedostupná UNC cesta blokuje)."""
        if href == FOLDER_LINK and self._folder:
            self._opener.open(self._folder)

    def enterEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Myš přejela na kartu – nezavírat."""
        self._hide_timer.stop()

    def leaveEvent(self, event) -> None:  # noqa: N802 – Qt API
        """Myš kartu opustila – zavřít se zpožděním."""
        self._hide_timer.start()


def card_html(info: BlockInfo, link: bool, day: date | None = None) -> str:
    """HTML obsah karty rezervace a jejího testu; `link=False` (TV) zobrazí cestu ke složce jen jako text.

    `day` = den pod myší / zobrazený v rozvrhu: má-li v něm rezervace čas (hodinové zařízení), ukáže se.
    """
    res, test, project = info.res, info.test, info.project
    days = (res.end_date - res.start_date).days + 1
    color = project.color if project else config.NO_PROJECT_FILL
    project_name = escape(project.name) if project else _("(bez projektu)")
    status = STATUS_LABELS[res.status]
    if info.state:
        status += f" · {escape(info.state.icon)} {escape(info.state.name)}"
    slots = plural(res.slots_used, _("{n} slot"), _("{n} sloty"), _("{n} slotů"))

    rows: list[tuple[str, str]] = [
        (_("Projekt"), f"<span style='color:{color}; font-size:120%'>■</span> {project_name}"),
        (_("Účel"), escape(info.purpose) or "–"),
        (_("Zařízení"), f"{escape(info.equipment_name)} · {slots}"),
        (_("Termín"), f"{fmt_range(res.start_date, res.end_date)} ({_('{n} d').format(n=days)})"),
        (_("Stav"), status),
    ]
    if day is not None and (span := res.day_times.get(day)):
        when = f"{fmt_time(span.start)}–{fmt_time(span.end)}"
        if res.start_date != res.end_date:  # vícedenní: čas platí jen pro den pod myší
            when = f"{fmt_date(day, 'short')} {when}"
        rows.insert(4, (_("Čas"), when))
    if res.responsible:
        rows.append((_("Odpovědná osoba"), escape(info.person(res.responsible))))
    if res.note:
        rows.append((_("Poznámka k rezervaci"), _multiline(res.note)))
    if test:
        for field in ("requester", "processor"):
            if getattr(test, field):
                rows.append((TEST_FIELD_LABELS[field], escape(info.person(getattr(test, field)))))
        for field in ("order_number", "samples", "procedure", "note"):
            if getattr(test, field):
                rows.append((TEST_FIELD_LABELS[field], _multiline(getattr(test, field))))
        if test.data_folder:
            folder = escape(test.data_folder)
            rows.append((TEST_FIELD_LABELS["data_folder"],
                         f"<a href='{FOLDER_LINK}'>📁 {folder}</a>" if link else folder))

    table = "".join(
        f"<tr><td style='color:{config.CARD_MUTED}; padding-right:8px'>{label}</td><td>{value}</td></tr>"
        for label, value in rows
    )
    parts = [f"<div style='font-size:120%'><b>{escape(info.title)}</b></div>", f"<table cellspacing='2'>{table}</table>"]
    if len(info.siblings) > 1:
        parts.append(_siblings_html(info))
    if info.missing:
        parts.append(f"<div style='color:{config.CARD_WARN}'>⚠ "
                     + escape(_("Chybí: {list}").format(list=", ".join(info.missing))) + "</div>")
    if test and test.comments:
        last = test.comments[-1]
        parts.append(
            f"<div style='color:{config.CARD_MUTED}'><i>💬 {escape(last.author)} ({fmt_date(last.time, 'short')} {last.time:%H:%M}): "
            f"{escape(last.text)}</i></div>"
        )
    who = escape(res.updated_by or res.owner)
    when = f"{fmt_date(res.updated_at)} {res.updated_at:%H:%M}" if res.updated_at else ""
    if who or when:
        parts.append(f"<div style='color:{config.CARD_MUTED}; font-size:85%'>"
                     + _("Změnil: {who} {when}").format(who=who, when=when) + "</div>")
    return "".join(parts)


def _siblings_html(info: BlockInfo) -> str:
    """Seznam všech rezervací testu podle termínu; ta pod myší je tučně se šipkou, zrušené přeškrtnuté."""
    index = info.index
    rows = []
    for res in info.siblings:
        state = index.states.get(res.state_id)
        cells = (
            "▸" if res.id == info.res.id else "",
            f"{fmt_date(res.start_date, 'short')}–{fmt_date(res.end_date, 'short')}",
            escape(index.purposes.get(res.purpose_id, "–")),
            escape(index.equipment.get(res.equipment_id, res.equipment_id)),
            escape(state.icon) if state else "",
        )
        style = "font-weight:bold" if res.id == info.res.id else f"color:{config.CARD_MUTED}"
        if res.status is ReservationStatus.CANCELLED:
            style += "; text-decoration:line-through"  # v Ganttu se nezobrazuje, tady je vidět, že byla zrušena
        rows.append(f"<tr style='{style}'>" + "".join(f"<td style='padding-right:6px'>{c}</td>" for c in cells) + "</tr>")
    return (f"<div style='margin-top:4px'><b>{_('Rezervace testu ({n})').format(n=len(info.siblings))}</b></div>"
            f"<table cellspacing='1'>{''.join(rows)}</table>")


def _multiline(text: str) -> str:
    """Escapuje víceřádkový text pro HTML karty."""
    return escape(text).replace("\n", "<br>")
