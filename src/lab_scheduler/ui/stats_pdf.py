"""Export statistik do PDF: tabulky `StatsReport` jako HTML → `QTextDocument` → `QPdfWriter`.

Bez nové závislosti (QtGui). Volat v GUI vlákně – `QTextDocument` potřebuje fonty z `QGuiApplication`.
Soubor se vyrobí v paměti (`bytes`); na disk ho zapíše volající atomicky přes `fsio`.
"""

from __future__ import annotations

from datetime import date
from html import escape
from typing import Any

from PySide6.QtCore import QBuffer, QIODevice, QMarginsF
from PySide6.QtGui import QFont, QPageLayout, QPageSize, QPdfWriter, QTextDocument

from lab_scheduler.i18n import _, fmt_date, fmt_percent
from lab_scheduler.stats import Percent, StatsReport, Table

PDF_FONT = "Segoe UI"
PDF_FONT_PT = 8  # tabulka Testy má 9 sloupců – větší písmo by na A4 na šířku zalamovalo
PDF_MARGIN_MM = 0  # okraj stránky navíc; Qt (`QTextDocument.print_`) sám přidává 2 cm a číslo stránky
PDF_HEADER_BG = "#dce3ee"  # podbarvení hlavičky tabulky (stejné jako v Excelu)
PDF_BORDER = "#9aa3b2"


def pdf_bytes(report: StatsReport) -> bytes:
    """Vrátí obsah PDF (A4 na šířku, číslované stránky, hlavička tabulky se opakuje na každé stránce)."""
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    writer = QPdfWriter(buffer)
    writer.setTitle(report.title)
    writer.setCreator(_("Plánovač zkušebny"))
    writer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Landscape,
                                     QMarginsF(*[PDF_MARGIN_MM] * 4), QPageLayout.Unit.Millimeter))
    document = QTextDocument()
    document.setDefaultFont(QFont(PDF_FONT, PDF_FONT_PT))
    document.setHtml(report_html(report))
    document.print_(writer)  # stránkuje sám; PDF je hotové po skončení kreslení
    buffer.close()
    return bytes(buffer.data())


def report_html(report: StatsReport) -> str:
    """HTML celého přehledu (Qt umí jen podmnožinu HTML/CSS – tabulky přes atributy, žádné flexboxy)."""
    parts = [f"<h1>{escape(report.title)}</h1>"]
    for table in report.tables:
        parts.append(f"<h2>{escape(table.title)}</h2>")
        parts.append(_table_html(table) if table.rows else f"<p><i>{escape(_('Žádné záznamy.'))}</i></p>")
    return "<html><body>" + "".join(parts) + "</body></html>"


def _table_html(table: Table) -> str:
    """Jedna tabulka; `<thead>` = hlavička opakovaná na každé stránce, čísla zarovnaná vpravo."""
    head = "".join(f'<th bgcolor="{PDF_HEADER_BG}" align="left">{escape(h)}</th>' for h in table.headers)
    rows = []
    for row in table.rows:
        cells = "".join(f'<td align="{_align(v)}">{escape(_text(v))}</td>' for v in row)
        rows.append(f"<tr>{cells}</tr>")
    return (f'<table border="1" cellspacing="0" cellpadding="3" width="100%" '
            f'style="border-collapse: collapse; border-color: {PDF_BORDER};">'
            f"<thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>")


def _text(value: Any) -> str:
    """Text buňky podle jazyka: datum (01.12.2026 / 1 Dec 2026), procenta (73,5 % / 73.5%), prázdná hodnota –."""
    if value is None:
        return "–"
    if isinstance(value, Percent):
        return fmt_percent(value)
    if isinstance(value, date):
        return fmt_date(value)
    return str(value)


def _align(value: Any) -> str:
    """Čísla a procenta vpravo, ostatní vlevo."""
    return "right" if isinstance(value, (int, float)) and not isinstance(value, bool) else "left"
