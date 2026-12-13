"""Kontextové menu bloku rezervace (pravé tlačítko v Ganttu).

Menu jen sestaví volby; změny polí ukládá hlavní okno přes `quick_edit` (sloučení, opakování, Zpět),
takže se chovají stejně jako přetažení bloku.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtWidgets import QMenu, QMessageBox

from lab_scheduler.i18n import _, plural
from lab_scheduler.models import Reservation, ReservationStatus
from lab_scheduler.ui.block_style import STATUS_LABELS

if TYPE_CHECKING:
    from lab_scheduler.ui.main_window import MainWindow


def build_block_menu(window: MainWindow, res: Reservation) -> QMenu:
    """Menu pro rezervaci `res` z posledních načtených dat."""
    snapshot = window.last_snapshot
    test = snapshot.tests.get(res.test_id)
    title = test.title if test else _("(neznámý test)")
    where = window.equipment_name(res.equipment_id)
    menu = QMenu(window)

    edit = menu.addAction(_("Upravit test…"), lambda: window.edit_test(res.id))
    font = edit.font()
    font.setBold(True)  # výchozí akce = totéž co dvojklik
    edit.setFont(font)
    menu.addSeparator()

    states = menu.addMenu(_("Stav provozu"))
    for state_id, label in [("", _("(žádný)"))] + [(s.id, f"{s.icon} {s.name}".strip()) for s in snapshot.test_states.items
                                              if s.active or s.id == res.state_id]:
        _choice(states, label, res.state_id == state_id,
                lambda _checked=False, v=state_id, n=label: window.quick_edit(
                    [(res, {"state_id": v})], _("stav provozu „{state}“: {title}").format(state=n, title=title)))

    statuses = menu.addMenu(_("Životní cyklus"))
    for status, label in STATUS_LABELS.items():
        if status is ReservationStatus.CANCELLED:
            continue  # rušení má vlastní položku s potvrzením
        _choice(statuses, label, res.status is status,
                lambda _checked=False, v=status, n=label: window.quick_edit(
                    [(res, {"status": v})], f"{n.lower()}: {title}"))
    menu.addSeparator()

    folder = test.data_folder if test else ""
    menu.addAction(_("Otevřít složku s daty"), lambda: window.folder_opener.open(folder)).setEnabled(bool(folder))
    menu.addAction(_("Kopírovat cestu ke složce"),
                   lambda: QGuiApplication.clipboard().setText(folder)).setEnabled(bool(folder))
    menu.addSeparator()

    cancel = menu.addAction(_("Zrušit rezervaci ({equipment})…").format(equipment=where))
    cancel.triggered.connect(lambda: _cancel(
        window, [res], _("Zrušit rezervaci zařízení {equipment} testu „{title}“?").format(equipment=where, title=title),
        _("zrušení rezervace: {title}").format(title=title)))
    active = [r for r in snapshot.reservations.values()
              if r.test_id == res.test_id and r.status is not ReservationStatus.CANCELLED]
    if len(active) > 1:
        whole = menu.addAction(_("Zrušit celý test ({count})…").format(count=_count(len(active))))
        whole.triggered.connect(lambda: _cancel(
            window, active,
            _("Zrušit celý test „{title}“ – všechny jeho rezervace ({count})?").format(title=title,
                                                                                    count=_count(len(active))),
            _("zrušení testu: {title}").format(title=title)))
    return menu


def _count(n: int) -> str:
    """„2 rezervace“ / „5 rezervací“."""
    return plural(n, _("{n} rezervace"), _("{n} rezervace"), _("{n} rezervací"))


def _choice(menu: QMenu, label: str, current: bool, handler) -> None:
    """Položka výběru se zaškrtnutím aktuální hodnoty (ta se znovu neukládá)."""
    action = QAction(label, menu, checkable=True, checked=current)
    if not current:
        action.triggered.connect(handler)
    menu.addAction(action)


def _cancel(window: MainWindow, reservations: list[Reservation], question: str, label: str) -> None:
    """Zrušení po potvrzení (stav „Zrušeno“, soubory zůstávají; jde vrátit Ctrl+Z)."""
    if QMessageBox.question(window, _("Zrušit"),
                            question + "\n\n" + _("Rezervace se skryjí z plánu; vrátit jde přes Ctrl+Z.")) \
            == QMessageBox.StandardButton.Yes:
        window.quick_edit([(r, {"status": ReservationStatus.CANCELLED}) for r in reservations], label)
