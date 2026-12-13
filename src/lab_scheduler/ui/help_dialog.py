"""Nápověda (F1): ovládání myší, klávesové zkratky, barvy a značky, TV režim.

Zkratky akcí lišty se čtou přímo z `QAction` okna, takže nápověda nezastará při změně zkratky.
Ovládání bez akce (myš, kolečko, Esc, Shift+tažení) je popsané ručně v `_MOUSE` a `_EXTRA_KEYS`
– při změně chování v `gantt_view.py` je potřeba upravit i tady. Vše offline (cílová síť je bez internetu).
"""

from __future__ import annotations

from html import escape

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTabWidget, QTextBrowser, QVBoxLayout, QWidget

# Ovládání myší v plánu: (akce, co se stane)
_MOUSE = [
    ("Tažení přes prázdné dny v jednom řádku", "Nový test na vybrané dny a zařízení"),
    ("Dvojklik na prázdný den", "Nový test na ten den"),
    ("<b>Tažení přes víc řádků</b>", "Nová <b>nedostupnost</b> (dovolená, kalibrace, servis …) "
     "pro vybraná zařízení a dny – jako výběr buněk v Excelu"),
    ("<b>Shift + tažení</b>", "Nová nedostupnost i v jednom řádku; se Shiftem lze táhnout i přes bloky testů"),
    ("Tažení bloku", "Přesun testu na jiný termín nebo zařízení"),
    ("Tažení za okraj bloku", "Změna začátku / konce testu"),
    ("Dvojklik na blok", "Úprava testu (všechny jeho rezervace v jednom dialogu)"),
    ("Pravé tlačítko na bloku", "Stav provozu, životní cyklus, složka s daty, zrušení"),
    ("Najetí na blok", "Karta s detaily testu; obrys zvýrazní ostatní rezervace téhož testu"),
    ("Dvojklik na zařízení (levý sloupec)", "Úprava zařízení v Nastavení"),
    ("Pravé tlačítko na zařízení", "Rychlá změna stavu, přidání nedostupnosti, úprava zařízení"),
    ("Pravé tlačítko na podbarveném dni", "Úprava / smazání nedostupnosti"),
    ("Najetí na podbarvený den / hlavičku", "Tooltip s nedostupností / datem, týdnem a svátkem"),
    ("Ctrl + kolečko", "Přiblížit / oddálit časovou osu"),
    ("Shift + kolečko", "Posun časové osy vodorovně"),
]
# Klávesy, které nejsou akcí lišty
_EXTRA_KEYS = [("Esc", "Zrušit rozběhnuté tažení nebo výběr")]

_COLORS = """
<h3>Bloky testů</h3>
<ul>
<li><b>Výplň</b> = barva projektu (Nastavení → Projekty).</li>
<li><b>Styl</b> = životní cyklus: předběžný (světlý, šrafovaný, čárkovaný okraj), naplánovaný,
    běží (zelený okraj), pozastavený (oranžový okraj), hotový (utlumený).</li>
<li><b>Ikona</b> před názvem = stav provozu (Měření, Porucha …).</li>
<li><b>Odznak „!“</b> = chybí doporučené údaje.</li>
</ul>
<h3>Podbarvení dnů</h3>
<ul>
<li><b>Červená + červený pruh nahoře</b> = <b>přetížení</b>: v ten den je obsazeno víc slotů, než má zařízení.</li>
<li><b>Barva druhu + pruh nahoře</b> = <b>nedostupnost</b> (dovolená, kalibrace, servis …). Barvy druhů
    se nastavují v Nastavení → Druhy nedostupnosti. Test do nedostupnosti naplánovat jde, aplikace jen upozorní.</li>
<li>Při souběhu přetížení a nedostupnosti vyhraje červená; pruh nedostupnosti je hned pod červeným.</li>
<li>Šedé sloupce = víkend, oranžové = státní svátek, červená svislá čára = dnešek.</li>
</ul>
<h3>Levý sloupec</h3>
<ul>
<li>Kontrolka = stav zařízení: zelená v provozu, oranžová údržba, červená porucha.</li>
<li>Odznak „2/4“ = obsazené / celkové sloty dnes; červený při přetížení.</li>
</ul>
<p>Úplný přehled barev je v <b>Legendě</b> (F2 nebo najetí na pravý okraj okna).</p>
"""

_TV = """
<p><b>TV režim</b> (F11) je kiosk pro televizi na výšku: větší písmo, plán na 4 týdny, bez lišty.</p>
<ul>
<li>Jen pro čtení – tažení, dvojklik ani kontextová menu nic nemění.</li>
<li><b>Tažení myší kdekoli posouvá plán</b> – v čase i nahoru / dolů.</li>
<li>Nedostupnosti, přetížení i stavy se zobrazují stejně jako na počítači.</li>
<li>Tlačítko <b>Dnes</b> vlevo nahoře vrátí plán na dnešek; F11 přepne zpět.</li>
<li>Plán se obnovuje sám každých pár sekund; <b>„Aktuální k …“</b> dole ukazuje čas poslední kontroly
(změna od kolegy se kvůli síťovému disku projeví do ~15 s), při výpadku sítě je tam červeně <b>Offline</b>.
F5 načte data hned.</li>
<li>Na monitoru na výšku se TV režim zapne sám při startu.</li>
</ul>
"""

_STATS = """
<p><b>Statistiky…</b> v liště: zvolte období, zařízení a projekty a uložte přehled do Excelu nebo PDF
(výchozí složka <i>Statistiky</i> vedle aplikace, jde vybrat jiná). Počítá se i z archivu.</p>
<h3>Každý den zařízení patří do jedné kategorie (v tomto pořadí)</h3>
<ul>
<li><b>Jelo</b> – aspoň jeden test ve stavu Běží, Pozastaveno nebo Hotovo (nejpozději dnes).</li>
<li><b>Nedostupné</b> – dovolená, kalibrace, servis … (běh během nedostupnosti se počítá jako Jelo).</li>
<li><b>Nejelo</b> – byl tam plán (předběžný, naplánovaný nebo zrušený), ale den proběhl bez běhu.</li>
<li><b>Plánováno</b> – dnes a dál s naplánovaným testem.</li>
<li><b>Volno</b> – nic.</li>
</ul>
<p><b>Vytížení</b> = Jelo ÷ (Jelo + Nejelo + Volno) za dny do dneška – nedostupné a budoucí dny se nepočítají.
Druhé číslo totéž jen pro pracovní dny (bez víkendů a svátků). Filtr projektů platí pro všechny listy.</p>
"""

_CSS = "<style>td { padding: 3px 10px 3px 0; vertical-align: top; } h3 { margin-bottom: 2px; }</style>"


def _table(rows: list[tuple[str, str]]) -> str:
    """HTML tabulka dvou sloupců (texty už jsou HTML)."""
    return _CSS + "<table>" + "".join(f"<tr><td><nobr>{a}</nobr></td><td>{b}</td></tr>" for a, b in rows) + "</table>"


def shortcut_rows(actions: list[QAction]) -> list[tuple[str, str]]:
    """Řádky (zkratka, akce) z akcí okna, které mají klávesovou zkratku, + ruční `_EXTRA_KEYS`."""
    rows = []
    for action in actions:
        # dict.fromkeys = bez duplicit se zachováním pořadí (Redo je ve Windows taky Ctrl+Y)
        keys = " / ".join(dict.fromkeys(s.toString(QKeySequence.SequenceFormat.NativeText) for s in action.shortcuts()))
        if keys:
            rows.append((f"<b>{escape(keys)}</b>", escape(action.text().replace("&", "").rstrip("…"))))
    return rows + [(f"<b>{k}</b>", v) for k, v in _EXTRA_KEYS]


class HelpDialog(QDialog):
    """Okno nápovědy se záložkami (nemodální – jde nechat otevřené vedle plánu)."""

    def __init__(self, actions: list[QAction], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Nápověda – Plánovač zkušebny")
        self.resize(720, 560)
        tabs = QTabWidget()
        for title, html in (
            ("Ovládání myší", _table(_MOUSE)),
            ("Klávesové zkratky", _table(shortcut_rows(actions))),
            ("Barvy a značky", _COLORS),
            ("TV režim", _TV),
            ("Statistiky", _STATS),
        ):
            view = QTextBrowser()
            view.setOpenLinks(False)
            view.setHtml(html)
            tabs.addTab(view, title)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Zavřít")
        buttons.rejected.connect(self.close)
        layout = QVBoxLayout(self)
        layout.addWidget(tabs, 1)
        layout.addWidget(buttons)
