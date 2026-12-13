"""Nápověda (F1): ovládání myší, klávesové zkratky, barvy a značky, rozvrh dne, TV režim, statistiky.

Zkratky akcí lišty se čtou přímo z `QAction` okna, takže nápověda nezastará při změně zkratky.
Ovládání bez akce (myš, kolečko, Esc, Shift+tažení) je popsané ručně v `_MOUSE` a `_EXTRA_KEYS`
– při změně chování v `gantt_view.py` je potřeba upravit i tady. Vše offline (cílová síť je bez internetu).
"""

from __future__ import annotations

from html import escape

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTabWidget, QTextBrowser, QVBoxLayout, QWidget

from lab_scheduler.i18n import _

# Ovládání myší v plánu: (akce, co se stane)
_MOUSE = [
    (_("Tažení přes prázdné dny v jednom řádku"), _("Nový test na vybrané dny a zařízení")),
    (_("Dvojklik na prázdný den"), _("Nový test na ten den")),
    (_("<b>Tažení přes víc řádků</b>"), _("Nová <b>nedostupnost</b> (dovolená, kalibrace, servis …) "
     "pro vybraná zařízení a dny – jako výběr buněk v Excelu")),
    (_("<b>Shift + tažení</b>"), _("Nová nedostupnost i v jednom řádku; se Shiftem lze táhnout i přes bloky testů")),
    (_("Tažení bloku"), _("Přesun testu na jiný termín nebo zařízení")),
    (_("Tažení za okraj bloku"), _("Změna začátku / konce testu")),
    (_("Dvojklik na blok"), _("Úprava testu (všechny jeho rezervace v jednom dialogu)")),
    (_("Pravé tlačítko na bloku"), _("Stav provozu, životní cyklus, složka s daty, zrušení")),
    (_("Najetí na blok"), _("Karta s detaily testu; obrys zvýrazní ostatní rezervace téhož testu")),
    (_("Dvojklik na zařízení (levý sloupec)"), _("Úprava zařízení v Nastavení")),
    (_("Pravé tlačítko na zařízení"), _("Rychlá změna stavu, přidání nedostupnosti, úprava zařízení")),
    (_("Tlačítko ⏱ Rozvrh dne v kartě zařízení"), _("Rozvrh po hodinách pro zařízení „Po hodinách“ "
     "(viz záložka Rozvrh dne)")),
    (_("Pravé tlačítko na podbarveném dni"), _("Úprava / smazání nedostupnosti")),
    (_("Najetí na podbarvený den / hlavičku"), _("Tooltip s nedostupností / datem, týdnem a svátkem")),
    (_("Ctrl + kolečko"), _("Přiblížit / oddálit časovou osu")),
    (_("Shift + kolečko"), _("Posun časové osy vodorovně")),
]
# Klávesy, které nejsou akcí lišty
_EXTRA_KEYS = [("Esc", _("Zrušit rozběhnuté tažení nebo výběr"))]

_COLORS = _("""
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
""")

_TV = _("""
<p><b>TV režim</b> (F11) je kiosk pro televizi na výšku: větší písmo, plán na 12 dní, bez lišty.</p>
<ul>
<li>Jen pro čtení – tažení, dvojklik ani kontextová menu nic nemění.</li>
<li><b>Tažení myší kdekoli posouvá plán</b> – v čase i nahoru / dolů.</li>
<li>Nedostupnosti, přetížení i stavy se zobrazují stejně jako na počítači.</li>
<li>Tlačítko <b>Dnes</b> vlevo nahoře vrátí plán na dnešek; F11 přepne zpět.</li>
<li>Tlačítka <b>− / +</b> vedle něj (nebo Ctrl + kolečko) ukážou víc / méně dní (7 až 42).</li>
<li>Plán se obnovuje sám každých pár sekund; <b>„Aktuální k …“</b> dole ukazuje čas poslední kontroly
(změna od kolegy se kvůli síťovému disku projeví do ~15 s), při výpadku sítě je tam červeně <b>Offline</b>.
F5 načte data hned.</li>
<li>Na monitoru na výšku se TV režim zapne sám při startu.</li>
</ul>
""")

_DAY = _("""
<p>Zařízení s volbou <b>„Po hodinách“</b> (Nastavení → Zařízení) – typicky měřicí pracoviště s krátkými
měřeními – mají v kartě v levém sloupci tlačítko <b>⏱ Rozvrh dne</b>. Otevře rozvrh jednoho dne
po čtvrthodinách; vpravo jsou detaily a poznámky vybraného testu.</p>
<ul>
<li><b>Nerozvrženo</b> (žlutý pruh nahoře) = rezervace toho dne bez přiděleného času.</li>
<li><b>Tažení z pruhu na osu</b> přidělí čas (výchozí 1 h), <b>tažení bloku</b> ho posune,
    <b>tažení okraje</b> změní délku – vše po 15 minutách.</li>
<li><b>Tažení přes prázdné místo</b> nebo <b>dvojklik</b> do prázdna = nový test s tímto časem.</li>
<li><b>Klik na blok</b> ukáže detaily vpravo, <b>dvojklik</b> otevře dialog testu, <b>pravé tlačítko</b>
    nabídne „Zrušit čas“ (blok se vrátí do pruhu).</li>
<li><b>Červená plocha</b> = v tu dobu běží víc měření, než má zařízení slotů; počítají se jen rozvržené.</li>
<li>Úseky 6–14 h jsou širší (hlavní pracovní doba), zbytek dne je zúžený a šedý.</li>
<li>Přepínač <b>Včera / Dnes / Zítra / Pozítří</b> a výběr zařízení jsou nahoře;
    <b>← Plán</b> nebo Esc vrátí hlavní plán. Ctrl+Z vrátí poslední změnu.</li>
<li>Jednodenní rezervaci jde čas zadat i v dialogu testu (sloupec <b>Čas</b>); v hlavním plánu
    ho ukáže karta po najetí na blok.</li>
</ul>
<p>Hlavní plán u těchto zařízení dál počítá obsazení za celý den – kapacitu (sloty) nastavte podle toho,
kolik měření se tam za den reálně vejde.</p>
""")

_STATS = _("""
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
""")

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
        self.setWindowTitle(_("Nápověda – Plánovač zkušebny"))
        self.resize(720, 560)
        tabs = QTabWidget()
        for title, html in (
            (_("Ovládání myší"), _table(_MOUSE)),
            (_("Klávesové zkratky"), _table(shortcut_rows(actions))),
            (_("Barvy a značky"), _COLORS),
            (_("Rozvrh dne"), _DAY),
            (_("TV režim"), _TV),
            (_("Statistiky"), _STATS),
        ):
            view = QTextBrowser()
            view.setOpenLinks(False)
            view.setHtml(html)
            tabs.addTab(view, title)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(_("Zavřít"))
        buttons.rejected.connect(self.close)
        layout = QVBoxLayout(self)
        layout.addWidget(tabs, 1)
        layout.addWidget(buttons)
