"""Konfigurace zobrazení (Desktop / TV), barvy a lokální nastavení `settings.json`.

Všechny vizuální parametry, které se ladí podle vkusu a monitoru, jsou tady na jednom místě.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lab_scheduler.models import EquipmentStatus, ReservationStatus


@dataclass(frozen=True)
class ViewConfig:
    """Rozměry a typografie Ganttova diagramu pro jeden režim zobrazení."""

    day_width: float = 28.0  # px na den (mění se zoomem Ctrl+kolečko)
    slot_height: float = 20.0  # px na jeden slot (podřádek) zařízení
    row_padding: float = 3.0  # px nad a pod bloky v řádku zařízení
    header_height: float = 44.0  # výška hlavičky (týdny + dny)
    label_width: float = 240.0  # šířka levého sloupce se zařízeními
    font_pt: int = 9
    bold: bool = False
    weeks_before: int = 1  # kolik týdnů před dneškem ukázat po startu / tlačítkem „Dnes“
    min_day_width: float = 6.0
    max_day_width: float = 160.0
    fit_days: int | None = None  # TV: šířka dne se dopočítá, aby bylo vidět právě tolik dní
    fit_height: bool = False  # TV: výška slotů se dopočítá, aby se vešla všechna zařízení
    min_slot_height: float = 14.0
    max_slot_height: float = 80.0


# Pracovní režim – 14" notebook / monitor
DESKTOP = ViewConfig()

# TV režim – kiosk na výšku, čitelnost ze 2–3 m
TV = ViewConfig(
    slot_height=30.0,
    row_padding=5.0,
    header_height=64.0,
    label_width=320.0,
    font_pt=15,
    bold=True,
    weeks_before=0,
    fit_days=28,
    fit_height=True,
)

SYNC_INTERVAL_MS = 5000  # jak často se kontroluje sdílená složka
TIMELINE_WEEKS_BACK = 12  # rozsah časové osy kolem dneška (scroll)
TIMELINE_WEEKS_AHEAD = 52

# Barvy bloků podle stavu testu (výplň)
STATUS_FILL = {
    ReservationStatus.TENTATIVE: "#a9c4e4",
    ReservationStatus.PLANNED: "#5b8fd1",
    ReservationStatus.RUNNING: "#5b8fd1",
    ReservationStatus.PAUSED: "#e8913a",
    ReservationStatus.DONE: "#c4c4c4",
    ReservationStatus.CANCELLED: "#e2e2e2",
}
RUNNING_BORDER = "#16a34a"  # výrazný zelený okraj běžícího testu
BLOCK_TEXT = "#ffffff"
BLOCK_TEXT_LIGHT_BG = "#1f2a37"  # text na světlých blocích (tentative, done)

# Barva tečky stavu zařízení
EQUIPMENT_DOT = {
    EquipmentStatus.ACTIVE: "#22a04b",
    EquipmentStatus.MAINTENANCE: "#e0a020",
    EquipmentStatus.BROKEN: "#d23c3c",
    EquipmentStatus.RETIRED: "#888888",
}

GRID_DAY = "#e6e7ec"
GRID_WEEK = "#c5c8d2"
WEEKEND_BG = "#f0f1f5"
HOLIDAY_BG = "#fbeee0"  # státní svátek (jemně teplejší než víkend)
HOLIDAY_TEXT = "#b4531a"
ROW_ALT_BG = "#fafbfd"
OVERBOOKED_BG = "#f8c9c9"
TODAY_LINE = "#e02424"
HEADER_BG = "#f7f8fa"
HEADER_TEXT = "#30343c"
LABEL_BG = "#ffffff"
LABEL_TEXT = "#1f2328"
OVERLOAD_TEXT = "#d23c3c"

SETTINGS_PATH = Path(os.environ.get("APPDATA", Path.home())) / "LabScheduler" / "settings.json"


def load_settings() -> dict[str, Any]:
    """Načte lokální nastavení (`data_dir` = cesta ke sdílené složce); chybí-li, vrátí prázdný slovník."""
    if not SETTINGS_PATH.exists():
        return {}
    return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
