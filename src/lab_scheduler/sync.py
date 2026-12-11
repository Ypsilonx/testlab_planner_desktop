"""Detekce změn v datové složce (logika bez Qt).

Qt worker, který `scan()` volá periodicky v pracovním vlákně a výsledek posílá signálem
do GUI, vznikne ve fázi 2 – sem nepatří, aby šla logika testovat bez GUI.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path


@dataclass
class ScanDiff:
    """Výsledek jednoho průchodu: id (název souboru bez přípony) přidaných, změněných a zmizelých záznamů."""

    added: set[str] = field(default_factory=set)
    changed: set[str] = field(default_factory=set)
    removed: set[str] = field(default_factory=set)

    def __bool__(self) -> bool:
        """Pravda, pokud se cokoli změnilo."""
        return bool(self.added or self.changed or self.removed)


class DirectoryScanner:
    """Porovnává `(mtime_ns, size)` souborů odpovídajících `pattern` mezi po sobě jdoucími průchody.

    První `scan()` vrátí všechny soubory jako přidané.
    """

    def __init__(self, directory: Path, pattern: str = "res_*.json") -> None:
        self.directory = directory
        self.pattern = pattern
        self._seen: dict[str, tuple[int, int]] = {}

    def scan(self) -> ScanDiff:
        """Projde složku a vrátí rozdíl proti minulému průchodu.

        Vyhodí `OSError`, pokud je složka nedostupná (výpadek sítě) – stav se pak nemění,
        takže po obnovení spojení další `scan()` nahlásí jen skutečné změny.
        """
        current: dict[str, tuple[int, int]] = {}
        with os.scandir(self.directory) as entries:
            for entry in entries:
                if not fnmatch(entry.name, self.pattern):
                    continue
                try:
                    st = entry.stat()
                except FileNotFoundError:
                    continue  # smazán/archivován během průchodu
                current[Path(entry.name).stem] = (st.st_mtime_ns, st.st_size)

        diff = ScanDiff(
            added=current.keys() - self._seen.keys(),
            removed=self._seen.keys() - current.keys(),
            changed={k for k in current.keys() & self._seen.keys() if current[k] != self._seen[k]},
        )
        self._seen = current
        return diff
