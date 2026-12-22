"""
A value as a user would type it, the same everywhere: a default in the help (`5m`, never `timedelta(seconds=300)`), a
choice's values, a printed result, a table's cell.
"""
from .._spec import REQUIRED
from datetime import date, datetime, timedelta
from enum import Enum
from pathlib import Path
from enforced import dispatch
from enforced.data_types import SecretStr


__all__ = [
    "duration_wording",
    "value_as_typed",
    ]


@dispatch
def value_as_typed(value: object) -> str:
    """
    A value as a user would type it: a default in the help, a choice's values, a printed result, a table's cell. One
    version per type (`enforced.dispatch`); any other value by its own `__str__`, empty when it has none.
    """
    if type(value).__str__ is object.__str__ or value is REQUIRED or value is None or value == "":
        return ""
    return str(value)

@value_as_typed.register
def _(value: str) -> str:
    #* A secret is never shown, wherever it sits (a list's item, a dict's value) and whatever the annotation says.
    return "" if isinstance(value, SecretStr) else str.__str__(value)

@value_as_typed.register
def _(value: int) -> str:
    return int.__repr__(value)

@value_as_typed.register
def _(value: float) -> str:
    return float.__repr__(value)

@value_as_typed.register
def _(value: bool) -> str:
    return str(value)

@value_as_typed.register
def _(value: Enum) -> str:
    #* Its value as typed (enforced reads a member from that text, whatever the value's type): 1m30s, never 0:01:30.
    return value_as_typed(value.value)

@value_as_typed.register
def _(value: bytes) -> str:
    #* enforced reads text as UTF-8 bytes, so they are shown as that text: ab, never b'ab'.
    return value.decode("utf-8", errors = "backslashreplace")

@value_as_typed.register
def _(value: timedelta) -> str:
    return duration_wording(value)

@value_as_typed.register
def _(value: date | datetime) -> str:
    #* Both named: to enforced a datetime is no date (strict, as a bool is no int), so date alone would miss it.
    return value.isoformat()

@value_as_typed.register
def _(value: Path) -> str:
    return value.as_posix()

@value_as_typed.register
def _(value: list[object] | tuple[object, ...] | set[object] | frozenset[object]) -> str:
    items = sorted(value, key = str) if isinstance(value, (set, frozenset)) else list(value)
    return ", ".join(word for item in items if (word := value_as_typed(item)))

@value_as_typed.register
def _(value: dict[object, object]) -> str:
    #* A dict flag's default, as it is typed: A=1, B=2 (a secret's value is never shown).
    return ", ".join(f"{key}={value_as_typed(item)}" for key, item in value.items())


def duration_wording(duration: timedelta) -> str:
    """A duration as enforced reads one: `1d2h30m`, `90s` is `1m30s`, `1.5s`, `0s`; a negative one with its `-`."""
    sign = "-" if duration < timedelta(0) else ""
    duration = abs(duration)
    hours, rest = divmod(duration.seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    second_text = f"{seconds}.{duration.microseconds:06d}".rstrip("0") if duration.microseconds else str(seconds)
    parts = [
        f"{duration.days}d" if duration.days else "",
        f"{hours}h" if hours else "",
        f"{minutes}m" if minutes else "",
        f"{second_text}s" if seconds or duration.microseconds else "",
        ]
    return sign + ("".join(parts) or "0s")
