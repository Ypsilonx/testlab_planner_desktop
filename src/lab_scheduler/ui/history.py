"""Zpět / Znovu v hlavním okně: akce s klávesovými zkratkami a provedení přes rychlé ukládání.

Logika historie je v `lab_scheduler.undo` (bez Qt); tady se jen zjistí aktuální stav záznamů,
zeptá se na cizí změny a zápisy se pošlou přes `MainWindow.quick_save` (sloučení, opakování, chyby).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QMessageBox

from lab_scheduler import config
from lab_scheduler.i18n import _
from lab_scheduler.models import RESERVATION_FIELD_LABELS, TEST_FIELD_LABELS, Reservation, Test
from lab_scheduler.undo import UndoEntry, UndoStack
from lab_scheduler.ui.save_errors import who_when

if TYPE_CHECKING:
    from lab_scheduler.ui.main_window import MainWindow


class History(QObject):
    """Historie vlastních úprav této relace (neukládá se; po restartu aplikace začíná znovu)."""

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._window = window
        self._stack = UndoStack(config.UNDO_LIMIT)
        self._recent: dict[tuple[str, str], Any] = {}  # poslední uložené verze (snapshot může být o krok pozadu)
        self._busy = False  # běží vrácení/opakování – další Ctrl+Z až po něm
        self.undo_action = QAction(_("Zpět"), window, shortcut=QKeySequence.StandardKey.Undo)
        self.undo_action.triggered.connect(lambda: self._run(redo=False))
        self.redo_action = QAction(_("Znovu"), window)
        self.redo_action.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence.StandardKey.Redo])
        self.redo_action.triggered.connect(lambda: self._run(redo=True))
        window.data.saved.connect(self._remember)
        self._update_actions()

    def record(self, entry: UndoEntry) -> None:
        """Nová akce uživatele (přetažení, uložený dialog)."""
        self._stack.push(entry)
        self._update_actions()

    def _remember(self, request_id: str, obj: object) -> None:
        """Každý úspěšný zápis: zapamatovat si novou verzi pro případné hned následující Ctrl+Z."""
        if isinstance(obj, Test | Reservation):  # konfigurační seznamy historie nesleduje
            self._recent[("test" if isinstance(obj, Test) else "reservation", obj.id)] = obj

    def _current(self, kind: str, record_id: str) -> Any:
        """Nejnovější známý stav záznamu (ze synchronizace nebo z vlastního zápisu); None = zmizel."""
        snapshot = self._window.last_snapshot
        records = (snapshot.tests if kind == "test" else snapshot.reservations) if snapshot else {}
        synced, saved = records.get(record_id), self._recent.get((kind, record_id))
        if synced is None:
            # právě založený záznam, který sync ještě nepřinesl; když byl mezitím archivován,
            # ohlásí to zápis (NOT_FOUND)
            return saved
        return saved if saved is not None and saved.version > synced.version else synced

    def _run(self, redo: bool) -> None:
        """Ctrl+Z / Ctrl+Y: zapíše cílové hodnoty polí; když je mezitím změnil někdo jiný, zeptá se."""
        entry = self._stack.next_redo() if redo else self._stack.next_undo()
        if entry is None or self._busy or not self._window.gantt.cfg.editable:
            return
        pending, foreign = [], []
        for step in entry.redo_steps() if redo else entry.undo_steps():
            current = self._current(step.kind, step.record_id)
            if current is None:
                QMessageBox.warning(
                    self._window, _("Zopakovat nelze") if redo else _("Vrátit nelze"),
                    (_("„{label}“ už nejde zopakovat – záznam byl mezitím archivován nebo smazán.") if redo else
                     _("„{label}“ už nejde vrátit – záznam byl mezitím archivován nebo smazán.")).format(label=entry.label))
                self._stack.drop_redo() if redo else self._stack.drop_undo()
                self._update_actions()
                return
            labels = TEST_FIELD_LABELS if step.kind == "test" else RESERVATION_FIELD_LABELS
            if names := step.foreign_fields(current):
                foreign.append(f"{who_when(current)}: " + ", ".join(labels[n] for n in names))
            if mine := step.changes(current):
                pending.append((step.kind, current, mine))
        if foreign and QMessageBox.question(
            self._window, (_("Zopakovat: {label}") if redo else _("Vrátit: {label}")).format(label=entry.label),
            (_("Stejná pole mezitím změnil někdo jiný:\n{list}\n\nPřesto zopakovat?") if redo else
             _("Stejná pole mezitím změnil někdo jiný:\n{list}\n\nPřesto vrátit?")).format(list="\n".join(foreign)),
        ) != QMessageBox.StandardButton.Yes:
            return
        if not pending:
            self._finish(redo, entry, ok=True)  # na disku už je cílový stav
            return
        self._busy = True
        results: list[bool] = []

        def done(ok: bool) -> None:
            """Po posledním zápisu posunout historii (jen když prošlo vše; jinak jde akci zkusit znovu)."""
            results.append(ok)
            if len(results) == len(pending):
                self._busy = False
                self._finish(redo, entry, ok=all(results))

        for kind, current, mine in pending:
            self._window.quick_save(kind, current, mine, done)

    def _finish(self, redo: bool, entry: UndoEntry, ok: bool) -> None:
        """Posune historii a ohlásí výsledek ve stavovém řádku."""
        if ok:
            self._stack.redone() if redo else self._stack.undone()
            self._window.statusBar().showMessage((_("Zopakováno: {label}") if redo else _("Vráceno: {label}")).format(label=entry.label), 5000)
        self._update_actions()

    def _update_actions(self) -> None:
        """Povolení a popisky akcí podle toho, co je v historii."""
        for action, entry, name, keys in (
            (self.undo_action, self._stack.next_undo(), _("Zpět"), "Ctrl+Z"),
            (self.redo_action, self._stack.next_redo(), _("Znovu"), "Ctrl+Y"),
        ):
            action.setEnabled(entry is not None)
            action.setToolTip(f"{name}: {entry.label} ({keys})" if entry else f"{name} ({keys})")
