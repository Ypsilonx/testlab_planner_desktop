"""Záložka „Laboratoř“ v Nastavení: země (svátky a pracovní dny), u Německa spolková země.

Rozhraním odpovídá `ListEditor` (`spec`, `loaded`, `items`, `changed`, `errors`, `set_saved`),
takže ji dialog Nastavení ukládá stejně jako seznamy (verze, sloučení, audit).
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from datetime import date, timedelta

from PySide6.QtWidgets import QComboBox, QFormLayout, QLabel, QVBoxLayout, QWidget

from lab_scheduler.i18n import _, fmt_date
from lab_scheduler.lab_calendar import COUNTRIES, HolidayCalendar, country_name, normalize, subdivisions
from lab_scheduler.models import LabConfig, LabSettings
from lab_scheduler.ui.config_lists import LAB_SPEC

PREVIEW_DAYS = 120  # jak daleko dopředu ukázat nejbližší svátky


class LabSettingsEditor(QWidget):
    """Výběr země a spolkové země + náhled nejbližších svátků."""

    def __init__(self, loaded: LabConfig, on_change: Callable[[], None]) -> None:
        super().__init__()
        self.spec = LAB_SPEC
        self.loaded = loaded
        self.items: list[LabSettings] = [loaded.settings]
        self._on_change = on_change

        self.country = QComboBox()
        for code in (*COUNTRIES, ""):
            self.country.addItem(country_name(code), code)
        self.subdivision = QComboBox()
        self.preview = QLabel()
        self.preview.setWordWrap(True)
        hint = QLabel(_("Svátky se zvýrazní v plánu a nepočítají se mezi pracovní dny ve statistikách. "
                        "Platí pro všechny uživatele této datové složky; jazyk rozhraní si volí každý sám."))
        hint.setWordWrap(True)

        form = QFormLayout()
        form.addRow(_("Země laboratoře"), self.country)
        form.addRow(_("Spolková země"), self.subdivision)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(hint)
        layout.addWidget(self.preview)
        layout.addStretch(1)

        self._show(self.items[0])
        self.country.currentIndexChanged.connect(self._country_changed)
        self.subdivision.currentIndexChanged.connect(self._changed)

    # --- rozhraní jako ListEditor ----------------------------------------------

    def changed(self) -> bool:
        """Liší se volba od uložené?"""
        return self.items != list(self.loaded.items or [LabSettings()])

    def errors(self) -> list[str]:
        """Výběr z nabídky nemůže být neplatný."""
        return []

    def set_saved(self, cfg: LabConfig) -> None:
        """Uloženo (případně sloučeno s cizí změnou)."""
        self.loaded = cfg
        self.items = [cfg.settings]
        self._show(cfg.settings)

    # --- vnitřní ---------------------------------------------------------------

    def _show(self, settings: LabSettings) -> None:
        """Naplní pole podle nastavení (bez vyvolání změny)."""
        for combo in (self.country, self.subdivision):
            combo.blockSignals(True)
        country, subdivision = normalize(settings.country, settings.subdivision)  # jak ji uvidí plán
        self.country.setCurrentIndex(self.country.findData(country))
        self._fill_subdivisions(country, subdivision)
        for combo in (self.country, self.subdivision):
            combo.blockSignals(False)
        self._update_preview()

    def _fill_subdivisions(self, country: str, selected: str) -> None:
        """Nabídka spolkových zemí (jen u zemí, kde se svátky liší po regionech)."""
        self.subdivision.clear()
        regions = subdivisions(country)
        self.subdivision.addItem(_("(jen celostátní svátky)"), "")
        for code, name in sorted(regions.items(), key=lambda kv: kv[1]):
            self.subdivision.addItem(name, code)
        self.subdivision.setCurrentIndex(max(self.subdivision.findData(selected), 0))
        self.subdivision.setEnabled(bool(regions))

    def _country_changed(self) -> None:
        """Jiná země → regiony od začátku."""
        self.subdivision.blockSignals(True)
        self._fill_subdivisions(self.country.currentData(), "")
        self.subdivision.blockSignals(False)
        self._changed()

    def _changed(self) -> None:
        """Zapsat volbu do `items` a ohlásit dialogu."""
        self.items = [dataclasses.replace(self.items[0], country=self.country.currentData(),
                                          subdivision=self.subdivision.currentData() or "")]
        self._update_preview()
        self._on_change()

    def _update_preview(self) -> None:
        """Nejbližší svátky podle zvolené země – rychlá kontrola, že volba sedí."""
        settings = self.items[0]
        calendar = HolidayCalendar(settings.country, settings.subdivision)
        today = date.today()
        days = [today + timedelta(days=i) for i in range(PREVIEW_DAYS)]
        found = [f"{fmt_date(d, 'short')} {calendar.name(d)}" for d in days if calendar.is_holiday(d)]
        self.preview.setText(_("Nejbližší svátky: {list}").format(list=", ".join(found[:6]) or "–"))
