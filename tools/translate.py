"""Překlady rozhraní: vytažení textů z kódu do katalogů `.po` a jejich kompilace do `.mo`.

    uv run python tools/translate.py extract   # nové texty z kódu → .pot a doplnění do en/de .po (prázdné msgstr)
    uv run python tools/translate.py compile   # .po → .mo (aplikace čte .mo; bez něj ukazuje češtinu)

Překlad se upravuje v `src/lab_scheduler/locale/<jazyk>/LC_MESSAGES/lab_scheduler.po` (např. v Poeditu),
pak `compile`. Babel je jen vývojová závislost – za běhu aplikace není potřeba.
"""

from __future__ import annotations

import sys
from pathlib import Path

from babel.messages.catalog import Catalog
from babel.messages.extract import extract_from_dir
from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po, write_po

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "lab_scheduler"
LOCALE = PACKAGE / "locale"
DOMAIN = "lab_scheduler"
TARGET_LANGUAGES = ("en", "de")
KEYWORDS = {"_": None, "ngettext": (1, 2), "pgettext": ((1, "c"), 2)}


def po_path(language: str) -> Path:
    """Cesta ke katalogu jazyka."""
    return LOCALE / language / "LC_MESSAGES" / f"{DOMAIN}.po"


def extract_template() -> Catalog:
    """Vytáhne všechny texty `_()` / `ngettext()` z kódu aplikace (docstringy a komentáře ne)."""
    template = Catalog(project="Lab Scheduler", charset="utf-8")
    for filename, lineno, message, _comments, context in extract_from_dir(
            PACKAGE, method_map=[("**.py", "python")], keywords=KEYWORDS):
        template.add(message, locations=[(f"lab_scheduler/{Path(filename).as_posix()}", lineno)], context=context)
    return template


def read_catalog(language: str) -> Catalog:
    """Načte katalog jazyka (neexistuje-li, prázdný)."""
    path = po_path(language)
    if not path.exists():
        return Catalog(locale=language, project="Lab Scheduler", charset="utf-8")
    with path.open("rb") as fh:
        return read_po(fh, locale=language)


def write_catalog(catalog: Catalog, language: str) -> None:
    """Uloží katalog jazyka (bez zastaralých textů, řazeno podle msgid)."""
    path = po_path(language)
    path.parent.mkdir(parents=True, exist_ok=True)
    catalog.fuzzy = False  # hlavička s Plural-Forms musí do .mo
    with path.open("wb") as fh:
        write_po(fh, catalog, sort_output=True, ignore_obsolete=True, width=120)


def extract() -> None:
    """Aktualizuje `.pot` a katalogy en/de podle textů v kódu."""
    template = extract_template()
    LOCALE.mkdir(parents=True, exist_ok=True)
    with (LOCALE / f"{DOMAIN}.pot").open("wb") as fh:
        write_po(fh, template, sort_output=True, width=120)
    for language in TARGET_LANGUAGES:
        catalog = read_catalog(language)
        catalog.update(template, no_fuzzy_matching=True)
        write_catalog(catalog, language)
        missing = sum(1 for m in catalog if m.id and not m.string)
        print(f"{language}: {len(catalog)} textů, nepřeložených {missing}")


def compile_all() -> None:
    """Zkompiluje katalogy en/de do `.mo`, které čte aplikace."""
    for language in TARGET_LANGUAGES:
        catalog = read_catalog(language)
        with po_path(language).with_suffix(".mo").open("wb") as fh:
            write_mo(fh, catalog)
        print(f"{language}: {po_path(language).with_suffix('.mo')}")


if __name__ == "__main__":
    commands = {"extract": extract, "compile": compile_all}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    commands[sys.argv[1]]()
