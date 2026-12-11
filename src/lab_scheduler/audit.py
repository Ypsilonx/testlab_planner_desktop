"""Audit log – historie změn jako JSON Lines.

Každý klient (uživatel + PC) připisuje jen do vlastního měsíčního souboru, takže zápisy
různých klientů nikdy nekolidují. Čtení slévá soubory všech klientů daného měsíce.
"""

from __future__ import annotations

import json
from pathlib import Path

from lab_scheduler.fsio import retry_io, safe_tag
from lab_scheduler.models import AuditEntry
from lab_scheduler.serialization import ModelError, from_dict, to_dict


class AuditLog:
    """Zápis a čtení audit logu ve složce `directory` za klienta `user` na počítači `pc`."""

    def __init__(self, directory: Path, user: str, pc: str) -> None:
        self.directory = directory
        self.tag = safe_tag(user, pc)

    def append(self, entry: AuditEntry) -> None:
        """Připíše záznam jako jeden řádek (jedno volání `write`, aby se řádek nerozdělil)."""
        path = self.directory / f"{entry.time:%Y-%m}_{self.tag}.jsonl"
        line = json.dumps(to_dict(entry), ensure_ascii=False) + "\n"
        retry_io(_append_line, path, line)

    def read_month(self, year: int, month: int) -> list[AuditEntry]:
        """Vrátí záznamy všech klientů za daný měsíc seřazené podle času; rozbité řádky přeskočí."""
        entries = []
        for path in self.directory.glob(f"{year:04d}-{month:02d}_*.jsonl"):
            text = retry_io(path.read_text, "utf-8")
            for line in text.splitlines():
                try:
                    entries.append(from_dict(AuditEntry, json.loads(line)))
                except (ValueError, ModelError):
                    continue  # useknutý řádek po pádu klienta nesmí zablokovat celou historii
        entries.sort(key=lambda e: e.time)
        return entries


def _append_line(path: Path, line: str) -> None:
    """Otevře soubor v režimu append, zapíše řádek a hned zavře."""
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(line)
