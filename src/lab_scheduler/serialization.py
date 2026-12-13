"""Obecný převod dataclasses ⇄ JSON-kompatibilní slovníky odvozený z typových anotací.

Schéma dat je tak definované jen na jednom místě (dataclass v `models.py`); přidání nebo
přejmenování pole nevyžaduje úpravu žádného ručně psaného převodu.
"""

from __future__ import annotations

import dataclasses
import functools
import types
import typing
from datetime import date, datetime
from enum import Enum
from typing import Any, TypeVar

T = TypeVar("T")


class ModelError(ValueError):
    """Data neodpovídají schématu (chybějící pole, špatný typ, porušený invariant)."""


def to_dict(obj: Any) -> Any:
    """Převede dataclass (i vnořené) na strukturu serializovatelnou přes `json.dumps`.

    Datumy a časy se ukládají jako ISO 8601 řetězce, enumy jako jejich hodnota.
    """
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: to_dict(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
    if isinstance(obj, Enum):
        return obj.value
    # datetime je podtřída date → musí se testovat první
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, list):
        return [to_dict(item) for item in obj]
    if isinstance(obj, dict):
        # klíče typu date (rozvrh po dnech) → ISO řetězec; JSON povoluje jen řetězcové klíče
        return {to_dict(key): to_dict(value) for key, value in obj.items()}
    return obj


def from_dict(cls: type[T], data: Any, path: str = "") -> T:
    """Sestaví instanci dataclass `cls` ze slovníku načteného z JSON.

    Chybějící pole s výchozí hodnotou se doplní, neznámé klíče se ignorují.
    Vyhodí `ModelError` s cestou k chybnému místu (např. `comments[0].time`).
    """
    return _convert(cls, data, path or cls.__name__)


@functools.cache
def _field_types(cls: type) -> dict[str, Any]:
    """Vrátí vyhodnocené typové anotace dataclass (cache – volá se pro každý načtený záznam)."""
    return typing.get_type_hints(cls)


def _convert(tp: Any, value: Any, path: str) -> Any:
    """Převede JSON hodnotu `value` na typ `tp`; `path` slouží jen pro chybové hlášky."""
    if tp is Any:
        return value

    origin = typing.get_origin(tp)

    if origin in (typing.Union, types.UnionType):
        args = typing.get_args(tp)
        if value is None:
            if type(None) in args:
                return None
            raise ModelError(f"{path}: hodnota nesmí být null")
        non_none = [a for a in args if a is not type(None)]
        if len(non_none) != 1:
            raise TypeError(f"{path}: nepodporovaný union {tp}")
        return _convert(non_none[0], value, path)

    if value is None:
        raise ModelError(f"{path}: hodnota nesmí být null")

    if origin is list:
        (item_tp,) = typing.get_args(tp)
        if not isinstance(value, list):
            raise ModelError(f"{path}: očekáván seznam, je {type(value).__name__}")
        return [_convert(item_tp, item, f"{path}[{i}]") for i, item in enumerate(value)]

    if origin is dict:
        key_tp, value_tp = typing.get_args(tp)
        if not isinstance(value, dict):
            raise ModelError(f"{path}: očekáván objekt, je {type(value).__name__}")
        return {
            _convert(key_tp, key, f"{path}.{key}"): _convert(value_tp, item, f"{path}.{key}")
            for key, item in value.items()
        }

    if dataclasses.is_dataclass(tp):
        return _convert_dataclass(tp, value, path)

    if isinstance(tp, type) and issubclass(tp, Enum):
        try:
            return tp(value)
        except ValueError:
            allowed = ", ".join(str(m.value) for m in tp)
            raise ModelError(f"{path}: neplatná hodnota {value!r} (povoleno: {allowed})") from None

    if tp is datetime:
        parsed = _parse_iso(datetime.fromisoformat, value, path)
        # Ručně upravený soubor může mít čas bez offsetu → bereme ho jako lokální čas.
        return parsed if parsed.tzinfo else parsed.astimezone()

    if tp is date:
        return _parse_iso(date.fromisoformat, value, path)

    if tp is float and isinstance(value, int) and not isinstance(value, bool):
        return float(value)

    # bool je podtřída int → "true" nesmí projít jako číslo a naopak
    if tp in (str, int, float, bool):
        if isinstance(value, tp) and not (tp is int and isinstance(value, bool)):
            return value
        raise ModelError(f"{path}: očekáván {tp.__name__}, je {type(value).__name__}")

    raise TypeError(f"{path}: nepodporovaný typ {tp}")


def _convert_dataclass(cls: type, value: Any, path: str) -> Any:
    """Sestaví dataclass ze slovníku; chybí-li povinné pole nebo selže invariant, vyhodí `ModelError`."""
    if not isinstance(value, dict):
        raise ModelError(f"{path}: očekáván objekt, je {type(value).__name__}")
    hints = _field_types(cls)
    kwargs = {}
    for f in dataclasses.fields(cls):
        if f.name in value:
            kwargs[f.name] = _convert(hints[f.name], value[f.name], f"{path}.{f.name}")
        elif f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING:
            raise ModelError(f"{path}.{f.name}: chybí povinné pole")
    try:
        return cls(**kwargs)
    except ModelError as exc:
        raise ModelError(f"{path}: {exc}") from None


def _parse_iso(parser: Any, value: Any, path: str) -> Any:
    """Zavolá `parser` (date/datetime.fromisoformat) a chybu převede na `ModelError`."""
    if not isinstance(value, str):
        raise ModelError(f"{path}: očekáván ISO řetězec, je {type(value).__name__}")
    try:
        return parser(value)
    except ValueError:
        raise ModelError(f"{path}: neplatný formát data/času {value!r}") from None
