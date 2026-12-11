"""Testy atomického zápisu, retry a souborového zámku (lokální disk – logika, ne chování SMB)."""

from __future__ import annotations

import json
import os
import threading
import time

import pytest

from lab_scheduler import fsio
from lab_scheduler.fsio import (
    LockTimeoutError,
    atomic_write_json,
    file_lock,
    read_json,
    read_lock_owner,
    retry_io,
)


@pytest.fixture
def no_sleep(monkeypatch):
    """Zrychlí backoff v retry testech."""
    monkeypatch.setattr(fsio.time, "sleep", lambda _s: None)


def test_atomic_write_overwrites_and_leaves_no_tmp(tmp_path):
    target = tmp_path / "res_1.json"
    atomic_write_json(target, {"a": "ěščř"}, "novak_PC1")
    atomic_write_json(target, {"a": 2}, "novak_PC1")
    assert read_json(target) == {"a": 2}
    assert [p.name for p in tmp_path.iterdir()] == ["res_1.json"]


def test_atomic_write_failure_keeps_old_file(tmp_path, monkeypatch, no_sleep):
    target = tmp_path / "res_1.json"
    atomic_write_json(target, {"v": 1}, "t")

    def always_busy(*_args):
        raise PermissionError("sharing violation")

    monkeypatch.setattr(fsio.os, "replace", always_busy)
    with pytest.raises(PermissionError):
        atomic_write_json(target, {"v": 2}, "t")
    assert read_json(target) == {"v": 1}
    assert [p.name for p in tmp_path.iterdir()] == ["res_1.json"]


def test_retry_io_recovers_after_transient_errors(no_sleep):
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError
        return "ok"

    assert retry_io(flaky) == "ok"
    assert len(calls) == 3


def test_lock_is_exclusive_and_reports_owner(tmp_path):
    lock = tmp_path / "res_1.lock"
    with file_lock(lock, "novak@PC1"):
        assert read_lock_owner(lock) == "novak@PC1"
        with pytest.raises(LockTimeoutError) as exc:
            with file_lock(lock, "dvorak@PC2", timeout=0.2):
                pass
        assert exc.value.owner == "novak@PC1"
    assert not lock.exists()
    with file_lock(lock, "dvorak@PC2"):
        pass


def test_stale_lock_is_taken_over(tmp_path):
    lock = tmp_path / "res_1.lock"
    lock.write_text(json.dumps({"owner": "spadly@PC9", "token": "x"}))
    old = time.time() - 120
    os.utime(lock, (old, old))
    with file_lock(lock, "novak@PC1", timeout=0.5):
        assert read_lock_owner(lock) == "novak@PC1"
    assert [p.name for p in tmp_path.iterdir()] == []  # žádné .stale ani .clock soubory


def test_release_keeps_foreign_lock(tmp_path):
    """Když náš zámek mezitím převzal jiný klient, nesmíme mu ho smazat."""
    lock = tmp_path / "res_1.lock"
    with file_lock(lock, "novak@PC1"):
        lock.write_text(json.dumps({"owner": "dvorak@PC2", "token": "cizi"}))
    assert read_lock_owner(lock) == "dvorak@PC2"


def test_concurrent_increments_are_not_lost(tmp_path):
    """2 zapisovatelé pod zámkem + 1 čtenář bez zámku (jako sync) → žádný inkrement se neztratí.

    Čtenář na Windows vyvolává sharing violation při `os.replace` → ověřuje i `retry_io`.
    Čte ~1000× za sekundu (provoz: 1× za změnu, sync po 5 s); bez pauzy by soubor
    držel otevřený prakticky nepřetržitě, což neodpovídá žádnému reálnému klientovi.
    """
    counter = tmp_path / "counter.json"
    lock = tmp_path / "counter.lock"
    atomic_write_json(counter, {"n": 0}, "init")
    per_thread = 100
    stop = threading.Event()
    errors: list[BaseException] = []

    def writer(name):
        try:
            for _ in range(per_thread):
                with file_lock(lock, name, timeout=10):
                    value = read_json(counter)["n"]
                    atomic_write_json(counter, {"n": value + 1}, name)
        except BaseException as exc:  # noqa: BLE001 – předat chybu hlavnímu vláknu
            errors.append(exc)

    def reader():
        while not stop.is_set():
            try:
                read_json(counter)
            except (PermissionError, FileNotFoundError):
                pass
            time.sleep(0.001)

    threads = [threading.Thread(target=writer, args=(n,)) for n in ("novak", "dvorak")]
    observer = threading.Thread(target=reader)
    observer.start()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    stop.set()
    observer.join()

    assert not errors, errors
    assert read_json(counter)["n"] == 2 * per_thread
    assert sorted(p.name for p in tmp_path.iterdir()) == ["counter.json"]
