"""Konfigurace zobrazení (Desktop / TV), barvy a lokální nastavení `settings.json`.

Všechny vizuální parametry, které se ladí podle vkusu a monitoru, jsou tady na jednom místě.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lab_scheduler.models import EquipmentStatus


@dataclass(frozen=True)
class ViewConfig:
    """Rozměry a typografie Ganttova diagramu pro jeden režim zobrazení."""

    day_width: float = 28.0  # px na den (mění se zoomem Ctrl+kolečko)
    slot_height: float = 20.0  # px na jeden slot (podřádek) zařízení
    row_padding: float = 3.0  # px nad a pod bloky v řádku zařízení
    header_height: float = 44.0  # výška hlavičky (týdny + dny)
    label_width: float = 190.0  # šířka levého sloupce se zařízeními (dlouhé názvy se zalomí / zkrátí)
    font_pt: int = 9
    status_font_pt: int = 9  # stavový řádek („Aktuální k 14:32:05“, offline)
    bold: bool = False
    weeks_before: int = 1  # kolik týdnů před dneškem ukázat po startu / tlačítkem „Dnes“ (od pondělí)
    days_before: int | None = None  # místo týdnů: přesně tolik dní před dneškem (TV – víc místa pro budoucnost)
    min_day_width: float = 6.0
    max_day_width: float = 160.0
    fit_days: int | None = None  # TV: šířka dne se dopočítá, aby bylo vidět právě tolik dní
    fit_height: bool = False  # TV: výška slotů se dopočítá, aby se vešla všechna zařízení
    min_slot_height: float = 14.0
    max_slot_height: float = 80.0
    card_width: int = 380  # px, šířka karty s detaily testu (najetí myší)
    card_link: bool = True  # klikací odkaz na složku v kartě (TV: jen text)
    today_button: bool = False  # tlačítko „Dnes“ v levém horním rohu Ganttu (TV nemá lištu)
    editable: bool = True  # dvojklik / tažení / Ctrl+N (TV kiosk jen zobrazuje)


# Pracovní režim – 14" notebook / monitor
DESKTOP = ViewConfig()

# TV režim – kiosk na výšku, čitelnost ze 2–3 m
TV = ViewConfig(
    slot_height=30.0,
    row_padding=5.0,
    header_height=64.0,
    label_width=270.0,
    font_pt=15,
    status_font_pt=13,  # čas aktualizace musí být čitelný z dálky
    bold=True,
    days_before=2,  # předevčírem a včera, pak dnešek a budoucnost
    fit_days=12,  # výchozí počet dní na šířku; přiblížení v TV přepíná mezi `TV_ZOOM_DAYS`
    fit_height=True,
    min_slot_height=34.0,  # aby se vešlo tučné písmo; když se zařízení nevejdou, objeví se svislý posuvník
    card_width=620,
    card_link=False,
    today_button=True,
    editable=False,
)

@dataclass(frozen=True)
class DayViewConfig:
    """Pohled Den (rozvrh jednoho hodinového zařízení): osa 0–24 h, pracovní doba širší; jen počítač, ne TV.

    Šířka hodiny se dopočítá z šířky okna (osa se vejde bez vodorovného posuvníku);
    hodina v pracovní době je `focus_ratio`× širší než mimo ni.
    """

    focus_start: int = 6  # h, začátek širšího úseku (pracovní doba)
    focus_end: int = 14  # h, konec širšího úseku
    focus_ratio: float = 3.0  # kolikrát je hodina v pracovní době širší než mimo ni
    min_hour_width: float = 18.0  # px, nejužší hodina mimo pracovní dobu (užší okno → posuvník)
    step_min: int = 15  # min, mřížka a přichytávání
    default_min: int = 60  # min, výchozí délka bloku přetaženého z pruhu nerozvržených
    lane_height: float = 34.0  # px, výška bloku (podřádku)
    row_padding: float = 4.0  # px nad a pod bloky v řádku zařízení
    header_height: float = 28.0  # výška hlavičky s hodinami
    label_width: float = 190.0  # šířka levého sloupce se zařízeními
    chip_width: float = 200.0  # px, šířka bloku v pruhu nerozvržených
    font_pt: int = 9
    detail_width: int = 420  # px, výchozí šířka panelu s detaily vpravo (mění se tažením předělu)
    detail_min_width: int = 260  # px, nejužší panel s detaily


DAY_VIEW = DayViewConfig()
DAY_OFF_HOURS_BG = "#f1f3f7"  # pohled Den: hodiny mimo pracovní dobu
DAY_UNSCHEDULED_BG = "#fff8e6"  # pohled Den: pruh nerozvržených rezervací
NOW_LINE_INTERVAL_MS = 60_000  # jak často se posune čára aktuálního času

TV_ZOOM_DAYS = (7, 12, 21, 28, 42)  # kroky přiblížení v TV: kolik dní se vejde na šířku

RESIZE_EDGE_PX = 6  # jak blízko okraje bloku se tažením mění délka (u úzkých bloků méně)
CARD_SHOW_DELAY_MS = 800  # zpoždění karty po najetí na blok
CARD_HIDE_DELAY_MS = 00  # jak dlouho karta vydrží po odjetí myší (stihne se na ni přejet)
UNDO_LIMIT = 50  # kolik posledních vlastních akcí jde vrátit (Ctrl+Z); jen v paměti relace
ADMIN_TEXT_COLUMN_MIN = 130  # px, minimální šířka textových sloupců v Nastavení (kategorie, ikona)
ADMIN_CELL_PADDING = 32  # px rezerva k šířce textu v tabulce nedostupností (okraje stylu Windows 11)
TIME_COMBO_PADDING = 44  # px rezerva k šířce „00:00“ v poli času (šipka + okraje stylu Windows 11)
ADMIN_TEXT_COLUMN_MAX = 220  # px, nejširší sloupec tabulky nedostupností (delší text se zkrátí …)
SYNC_INTERVAL_MS = 5000  # jak často se kontroluje sdílená složka
TIMELINE_WEEKS_BACK = 12  # rozsah časové osy kolem dneška (scroll)
TIMELINE_WEEKS_AHEAD = 52

# Bloky testů: výplň = barva projektu, styl = životní cyklus, emoji před názvem = stav provozu
NO_PROJECT_FILL = "#9aa4b2"  # test bez projektu / s neznámým projektem
RUNNING_BORDER = "#16a34a"  # výrazný zelený okraj běžícího testu
PAUSED_BORDER = "#f97316"  # oranžový okraj pozastaveného testu
STATUS_BORDER_WIDTH = 3.0  # px, okraj běžícího / pozastaveného testu
SIBLING_OUTLINE = "#0f172a"  # obrys všech bloků testu, nad jehož blokem je myš
SIBLING_OUTLINE_WIDTH = 2.5  # px
TENTATIVE_LIGHTEN = 0.55  # předběžný test: podíl bílé ve výplni (0 = plná barva projektu)
TENTATIVE_HATCH_ALPHA = 110  # průhlednost šrafování předběžného testu (0–255; méně = jemnější)
DONE_MUTE = 0.65  # hotový test: podíl šedé ve výplni
BLOCK_TEXT = "#ffffff"  # text na tmavé výplni
BLOCK_TEXT_DARK = "#1f2a37"  # text na světlé výplni (volí se automaticky podle jasu)
TEXT_LUMINANCE_THRESHOLD = 0.6  # jas výplně (0–1), nad kterým se použije tmavý text
BADGE_FILL = "#fbbf24"  # odznak „!“ – chybí doporučené údaje
BADGE_TEXT = "#1f2a37"

# Barva tečky stavu zařízení
EQUIPMENT_DOT = {
    EquipmentStatus.ACTIVE: "#22a04b",
    EquipmentStatus.MAINTENANCE: "#e0a020",
    EquipmentStatus.BROKEN: "#d23c3c",
    EquipmentStatus.RETIRED: "#888888",
}

GRID_DAY = "#e6e7ec"
GRID_WEEK = "#c5c8d2"
WEEKEND_BG = "#e3e7f0"  # víkend v plánu i v hlavičce
WEEKEND_ALPHA = 255  # krytí víkendu v plánu (0–255; méně = prosvítá střídání řádků)
HOLIDAY_BG = "#fbeee0"  # státní svátek (jemně teplejší než víkend)
HOLIDAY_TEXT = "#b4531a"
ROW_ALT_BG = "#fafbfd"
OVERBOOKED_BG = "#f8c9c9"
# Nedostupnost zařízení (dovolená, kalibrace …): barva je z druhu v Nastavení, tady jen síla zvýraznění
DOWNTIME_ALPHA = 75  # krytí podbarvení dnů (0–255)
DOWNTIME_BAR_HEIGHT = 4  # px, pruh u horního okraje řádku (jako u přetížení)
DOWNTIME_UNKNOWN = "#64748b"  # druh, který mezitím zmizel ze seznamu
TODAY_LINE = "#e02424"
TODAY_BUTTON_BG = "#e02424"  # tlačítko „Dnes“ v TV (bílý text; barva jako čára dneška)
HEADER_BG = "#f7f8fa"
HEADER_TEXT = "#30343c"
LABEL_BG = "#ffffff"
LABEL_TEXT = "#1f2328"
# Levý sloupec: každé zařízení jako karta se stavovou kontrolkou a vytížením dnes
LABEL_CARD_BG = "#e8ecf3"
LABEL_CARD_BORDER = "#c3cad8"
LABEL_CARD_MARGIN = 3.0  # px mezera karty od okrajů řádku
LABEL_FONT = "Segoe UI Semibold"  # písmo názvu zařízení
LOAD_PILL_BG = "#ffffff"  # odznak vytížení „1/4“
SCHEDULE_BUTTON_BG = "#dbeafe"  # tlačítko „⏱ Rozvrh dne“ v kartě hodinového zařízení
SCHEDULE_BUTTON_BORDER = "#93c5fd"
LOAD_PILL_FULL_BG = "#fde2e2"  # odznak při přetížení (text OVERLOAD_TEXT)
OVERLOAD_TEXT = "#d23c3c"

SETTINGS_PATH = Path(os.environ.get("APPDATA", Path.home())) / "LabScheduler" / "settings.json"


def load_settings() -> dict[str, Any]:
    """Načte lokální nastavení (`data_dir` = cesta ke sdílené složce); chybí-li, vrátí prázdný slovník."""
    if not SETTINGS_PATH.exists():
        return {}
    return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))


EXPORT_FOLDER = "Statistiky"  # podsložka vedle .exe, kam se nabízí ukládat exporty statistik


def export_dir() -> Path:
    """Výchozí složka exportů: `export_dir` ze `settings.json` → složka `.exe` + `Statistiky` → `.devexports/`.

    Ve vývoji (`uv run`) je `sys.executable` Python z `.venv`, proto se exporty dávají do projektu.
    """
    if configured := load_settings().get("export_dir"):
        return Path(configured)
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / EXPORT_FOLDER
    return Path(__file__).resolve().parents[2] / ".devexports"

# Karta s detaily testu
CARD_BG = "#ffffff"
CARD_BORDER = "#94a3b8"
CARD_MUTED = "#64748b"  # popisky a vedlejší údaje
CARD_WARN = "#b45309"  # chybějící doporučené údaje
RECOMMENDED_EMPTY_BG = "#fef3c7"  # dialog testu: prázdné doporučené pole
SELECTION_FILL = "#3b82f6"  # tažení přes prázdné dny (nový test), kreslí se poloprůhledně
SELECTION_DOWNTIME_FILL = "#9333ea"  # tažení přes víc řádků / se Shiftem (nová nedostupnost)
