"""Nízkoúrovňové souborové operace bezpečné pro souběžný přístup přes SMB.

Bez znalosti domény: atomický zápis JSON, krátkodobý souborový zámek, opakování při
sdílení souboru jiným klientem a odhad času serveru (hodiny klientů v offline síti
se mohou rozcházet, proto se stáří zámků nikdy neměří lokálními hodinami).
"""

from __future__ import annotations

import json
import os
import random
import re
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, TypeVar

R = TypeVar("R")

# Výchozí parametry – laditelné podle chování skutečného síťového disku v pilotu
RETRY_ATTEMPTS = 10
RETRY_BASE_DELAY = 0.02  # s; zdvojnásobuje se se stropem RETRY_MAX_DELAY, součet ≈ 2–3 s
RETRY_MAX_DELAY = 0.5  # s
LOCK_TIMEOUT = 3.0  # s; jak dlouho čekat na cizí zámek
LOCK_STALE_AFTER = 30.0  # s; starší zámek = opuštěný po pádu klienta
LOCK_POLL = 0.05  # s


class LockTimeoutError(TimeoutError):
    """Zámek se nepodařilo získat včas; `owner` je identita držitele, pokud jde zjistit."""

    def __init__(self, path: Path, owner: str | None) -> None:
        super().__init__(f"Zámek {path.name} drží {owner or 'neznámý klient'}")
        self.path = path
        self.owner = owner


def safe_tag(*parts: str) -> str:
    """Složí z identity (uživatel, PC) bezpečnou část názvu souboru."""
    return "_".join(re.sub(r"[^A-Za-z0-9.-]", "-", p) for p in parts)


def retry_io(
    fn: Callable[..., R],
    *args: Any,
    attempts: int = RETRY_ATTEMPTS,
    base_delay: float = RETRY_BASE_DELAY,
) -> R:
    """Zavolá `fn(*args)` a při `PermissionError` ho opakuje s exponenciálním backoffem.

    `PermissionError` na Windows/SMB typicky znamená, že soubor má zrovna otevřený jiný
    klient (sharing violation) – za pár desítek ms bývá volný. Náhodný rozptyl prodlevy
    brání tomu, aby se pokusy opakovaně trefovaly do pravidelného rytmu čtenáře.
    Po posledním pokusu se chyba propustí.
    """
    for attempt in range(attempts):
        try:
            return fn(*args)
        except PermissionError:
            if attempt == attempts - 1:
                raise
            delay = min(base_delay * 2**attempt, RETRY_MAX_DELAY)
            time.sleep(delay * random.uniform(0.5, 1.5))
    raise AssertionError("nedosažitelné")


def read_json(path: Path) -> Any:
    """Načte JSON soubor; soubor drží otevřený co nejkratší dobu (otevřený blokuje `os.replace` ostatním)."""
    return json.loads(retry_io(path.read_bytes))


def atomic_write_json(path: Path, data: Any, tag: str) -> None:
    """Atomicky zapíše `data` jako JSON do `path` (viz `atomic_write_bytes`)."""
    atomic_write_bytes(path, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), tag)


def atomic_write_bytes(path: Path, payload: bytes, tag: str) -> None:
    """Atomicky zapíše `payload` do `path`: dočasný soubor → fsync → `os.replace`.

    `tag` (identita klienta) dělá název dočasného souboru unikátním mezi klienty.
    Čtenář tak vždy vidí buď starou, nebo novou úplnou verzi, nikdy rozepsaný soubor.
    """
    tmp = path.with_name(f"{path.name}.{tag}-{os.getpid()}.tmp")
    try:
        with open(tmp, "wb") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        retry_io(os.replace, tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def server_now(directory: Path, tag: str) -> float:
    """Vrátí aktuální čas serveru (epoch s) – `mtime` čerstvě zapsaného souboru ve `directory`.

    Zápisem obsahu nastaví čas server; `os.utime(path, None)` by naopak poslal čas klienta.
    """
    clock = directory / f".clock_{tag}"
    retry_io(clock.write_bytes, str(time.time()).encode())
    return clock.stat().st_mtime


def read_lock_owner(path: Path) -> str | None:
    """Vrátí identitu držitele zámku, nebo None (zámek neexistuje / je právě rozepsaný)."""
    try:
        return json.loads(path.read_bytes())["owner"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


@contextmanager
def file_lock(
    path: Path,
    owner: str,
    timeout: float = LOCK_TIMEOUT,
    stale_after: float = LOCK_STALE_AFTER,
) -> Iterator[None]:
    """Krátkodobý exkluzivní zámek realizovaný souborem `path` (drží se jen po dobu zápisu).

    Vznik zámku je atomický (`O_CREAT | O_EXCL`). Zámek starší než `stale_after` sekund
    (měřeno časem serveru) se považuje za opuštěný a převezme se. Vyhodí `LockTimeoutError`.
    """
    token = uuid.uuid4().hex
    tag = safe_tag(owner, token[:8])
    deadline = time.monotonic() + timeout
    clock_offset: float | None = None  # čas serveru − lokální čas, zjišťuje se líně jednou

    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except (FileExistsError, PermissionError):
            # PermissionError: na Windows při vytváření souboru, jehož smazání ještě probíhá
            if clock_offset is None:
                clock_offset = server_now(path.parent, tag) - time.time()
                (path.parent / f".clock_{tag}").unlink(missing_ok=True)
            if _break_if_stale(path, time.time() + clock_offset, stale_after):
                continue
            if time.monotonic() >= deadline:
                raise LockTimeoutError(path, read_lock_owner(path)) from None
            time.sleep(LOCK_POLL)
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"owner": owner, "token": token, "pid": os.getpid()}, fh)
        break

    try:
        yield
    finally:
        _release(path, token)


def _break_if_stale(path: Path, server_time: float, stale_after: float) -> bool:
    """Odstraní opuštěný zámek; vrátí True, pokud má smysl hned zkusit zámek znovu vytvořit.

    Převzetí přes `os.rename` na unikátní jméno projde jen jednomu klientovi. Vítěz ještě
    ověří, že nepřejmenoval mezitím vzniklý čerstvý zámek (jiné `mtime`) – pak ho vrátí zpět.
    """
    try:
        before = path.stat()
    except FileNotFoundError:
        return True
    except PermissionError:
        return False
    if server_time - before.st_mtime < stale_after:
        return False

    grave = path.with_name(f"{path.name}.stale-{uuid.uuid4().hex[:8]}")
    try:
        os.rename(path, grave)
    except (FileNotFoundError, PermissionError):
        return True  # převzal ho někdo jiný
    if grave.stat().st_mtime_ns != before.st_mtime_ns:
        try:
            os.rename(grave, path)
        except FileExistsError:
            # Trojitý souběh během ms po pádu klienta – krajně nepravděpodobné; zámek už má někdo další.
            grave.unlink(missing_ok=True)
        return False
    grave.unlink(missing_ok=True)
    return True


def _release(path: Path, token: str) -> None:
    """Uvolní zámek, ale jen pokud je stále náš (mohl být převzat jako opuštěný)."""
    try:
        current = json.loads(retry_io(path.read_bytes)).get("token")
    except (FileNotFoundError, ValueError):
        return
    if current == token:
        retry_io(path.unlink, True)
