"""Export statistik do Excelu (bez Qt): každá tabulka `StatsReport` = jeden list.

Soubor se vyrobí v paměti (`bytes`); na disk ho zapíše volající atomicky přes `fsio`.
"""

from __future__ import annotations

from datetime import date
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from lab_scheduler import i18n
from lab_scheduler.stats import Percent, StatsReport, Table

HEADER_FILL = "DCE3EE"  # podbarvení řádku s hlavičkou (RRGGBB)
DATE_FORMATS = {"en": "d mmm yyyy"}  # podle jazyka rozhraní; ostatní jazyky `DATE_FORMAT`
DATE_FORMAT = "dd.mm.yyyy"
PERCENT_FORMATS = {"en": "0.0%"}  # desetinnou čárku/tečku dosadí Excel podle Windows čtenáře
PERCENT_FORMAT = "0.0 %"
MAX_COLUMN_WIDTH = 60  # znaků; delší text (poznámka, seznam zařízení) se v buňce jen useknutě zobrazí


def xlsx_bytes(report: StatsReport) -> bytes:
    """Vrátí obsah souboru `.xlsx` s listem pro každou tabulku přehledu."""
    workbook = Workbook()
    workbook.remove(workbook.active)  # výchozí prázdný list
    for table in report.tables:
        _write_sheet(workbook, table)
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _write_sheet(workbook: Workbook, table: Table) -> None:
    """Jeden list: tučná ukotvená hlavička, filtr, formáty data a procent, šířky sloupců podle obsahu."""
    sheet = workbook.create_sheet(table.title[:31])  # Excel povoluje nejvýš 31 znaků
    sheet.append(table.headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor=HEADER_FILL)
    for row in table.rows:
        row = [_clean(v) for v in row]
        sheet.append(row)  # None = prázdná buňka („nebylo co počítat“)
        for cell, value in zip(sheet[sheet.max_row], row):
            if isinstance(value, str) and value.startswith("="):
                cell.data_type = "s"  # text od uživatele nikdy jako vzorec (=HYPERLINK … ve sdíleném souboru)
            elif isinstance(value, Percent):
                cell.number_format = PERCENT_FORMATS.get(i18n.current(), PERCENT_FORMAT)
            elif isinstance(value, date):
                cell.number_format = DATE_FORMATS.get(i18n.current(), DATE_FORMAT)  # jinak Excel ukáže i čas 00:00:00
    sheet.freeze_panes = "A2"
    if table.rows:
        sheet.auto_filter.ref = sheet.dimensions
    for index, header in enumerate(table.headers):
        width = max([len(header), *(len(_shown(row[index])) for row in table.rows)])
        sheet.column_dimensions[get_column_letter(index + 1)].width = min(width + 2, MAX_COLUMN_WIDTH)


def _clean(value: Any) -> Any:
    """Odstraní řídicí znaky, které Excel v buňce nepovolí (vložené z jiné aplikace)."""
    return ILLEGAL_CHARACTERS_RE.sub("", value) if isinstance(value, str) else value


def _shown(value: Any) -> str:
    """Přibližný text buňky pro výpočet šířky sloupce."""
    if isinstance(value, Percent):
        return "100.0 %"
    if isinstance(value, date):
        return "00.00.0000"
    return "" if value is None else str(value)
