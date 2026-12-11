"""Testy detekce změn v datové složce."""

from __future__ import annotations

import os

import pytest

from lab_scheduler.sync import DirectoryScanner


def _touch(path, text, mtime_ns):
    """Zapíše soubor s explicitním mtime (bez závislosti na rozlišení hodin souborového systému)."""
    path.write_text(text, encoding="utf-8")
    os.utime(path, ns=(mtime_ns, mtime_ns))


def test_added_changed_removed(tmp_path):
    _touch(tmp_path / "res_a.json", "{}", 1_000)
    _touch(tmp_path / "res_b.json", "{}", 1_000)
    (tmp_path / "res_a.lock").write_text("x")  # zámky a tmp soubory se ignorují
    (tmp_path / "res_a.json.novak-1.tmp").write_text("x")
    scanner = DirectoryScanner(tmp_path)

    first = scanner.scan()
    assert first.added == {"res_a", "res_b"} and not first.changed and not first.removed
    assert not scanner.scan()

    _touch(tmp_path / "res_a.json", "{}", 2_000)  # stejná velikost, jiný mtime
    (tmp_path / "res_b.json").unlink()
    _touch(tmp_path / "res_c.json", "{}", 1_000)

    diff = scanner.scan()
    assert (diff.added, diff.changed, diff.removed) == ({"res_c"}, {"res_a"}, {"res_b"})


def test_unavailable_directory_keeps_state(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    _touch(data / "res_a.json", "{}", 1_000)
    scanner = DirectoryScanner(data)
    scanner.scan()

    data.rename(tmp_path / "offline")
    with pytest.raises(OSError):
        scanner.scan()
    (tmp_path / "offline").rename(data)
    assert not scanner.scan()
