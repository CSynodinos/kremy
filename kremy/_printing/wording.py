"""
How a value is written for a user, the same everywhere: a default in the help (`5m`, never `timedelta(seconds=300)`),
and what a command returns, printed.

What a command returns is printed by one rule: nothing for `None`, a `str` as it is, a value kremy words (a number,
a path, an `Enum`, a duration, a date) worded so, a list, tuple, set or generator one item per line (a generator's
as they come), anything else by its own `__str__`. A value whose text would be its repr is refused, with the fix,
when it is returned (`returns` refuses it when `Main` builds, where the return annotation says so).
"""
from .returns import NO_LINE, REPR, is_worded
from .._spec import REQUIRED, KremyDefinitionError, describe_object, function_label
from collections.abc import Callable, Iterable, Iterator
from datetime import date, datetime, timedelta
from enum import Enum
from pathlib import Path
from types import GeneratorType
from typing import Final, cast
from enforced import dispatch
from enforced.data_types import SecretStr


__all__ = [
    "duration_wording",
    "printed_lines",
    "value_wording_maker",
    ]


@dispatch
def value_wording_maker(value: object) -> str:
    """
    Makes a string that represents the value as a user would type it. Used in the help display.

    `value` making strategy is selected according to value type.

    To add more types, register a new function with `@value_wording_maker.register` and implement how the value should be represented as a string.
    """
    if type(value).__str__ is object.__str__ or value is REQUIRED or value is None or value == "":
        return ""
    return str(value)

@value_wording_maker.register
def _(value: str) -> str:
    #* A secret is never shown, wherever it sits (a list's item, a dict's value) and whatever the annotation says.
    return "" if isinstance(value, SecretStr) else str.__str__(value)

@value_wording_maker.register
def _(value: int) -> str:
    return int.__repr__(value)

@value_wording_maker.register
def _(value: float) -> str:
    return float.__repr__(value)

@value_wording_maker.register
def _(value: bool) -> str:
    return str(value)

@value_wording_maker.register
def _(value: Enum) -> str:
    #* Its value as typed (enforced reads a member from that text, whatever the value's type): 1m30s, never 0:01:30.
    return value_wording_maker(value.value)

@value_wording_maker.register
def _(value: bytes) -> str:
    #* enforced reads text as UTF-8 bytes, so they are shown as that text: ab, never b'ab'.
    return value.decode("utf-8", errors = "backslashreplace")

@value_wording_maker.register
def _(value: timedelta) -> str:
    return duration_wording(value)

@value_wording_maker.register
def _(value: date | datetime) -> str:
    #* Both named: to enforced a datetime is no date (strict, as a bool is no int), so date alone would miss it.
    return value.isoformat()

@value_wording_maker.register
def _(value: Path) -> str:
    return value.as_posix()

@value_wording_maker.register
def _(value: list[object] | tuple[object, ...] | set[object] | frozenset[object]) -> str:
    items = sorted(value, key = str) if isinstance(value, (set, frozenset)) else list(value)
    return ", ".join(word for item in items if (word := value_wording_maker(item)))

@value_wording_maker.register
def _(value: dict[object, object]) -> str:
    #* A dict flag's default, as it is typed: A=1, B=2 (a secret's value is never shown).
    return ", ".join(f"{key}={value_wording_maker(item)}" for key, item in value.items())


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


#* What is printed one item per line.
_COLLECTIONS: Final[tuple[type, ...]] = (list, tuple, set, frozenset)


def printed_lines(result: object, target: Callable[..., object]) -> Iterator[str]:
    """
    The lines a command's result is printed as, one at a time (a generator's as it yields them).

    Args:
        result (object): What the command returned, not `None`.
        target (Callable[..., object]): The command, for a refusal's message.

    Raises:
        KremyDefinitionError: A result, or an item of one, whose text would be its repr; an item that is itself a
            collection.
    """
    label = function_label(target)
    if isinstance(result, str):
        yield result
        return
    if not _is_lines(result):
        yield _line(result, label, f"returned {_described(result)}")
        return
    kind = "generator" if _is_generator(result) else type(result).__name__
    collection = cast(Iterable[object], result)
    unordered = _is_unordered(result)
    items: Iterable[object] = sorted(collection, key = str) if unordered else collection
    for item in items:
        if _is_collection(item):
            raise KremyDefinitionError(f"{label} returned a {kind} holding {_described(item)}: {NO_LINE}")
        yield _line(item, label, f"returned a {kind} holding {_described(item)}")


def _is_lines(value: object) -> bool:
    """Whether a result is printed one item per line: a list, tuple, set or generator."""
    return isinstance(value, (*_COLLECTIONS, GeneratorType))


def _is_generator(value: object) -> bool:
    """Whether a result is a generator (its items printed as it yields them)."""
    return isinstance(value, GeneratorType)


def _is_unordered(value: object) -> bool:
    """Whether a result is a set, whose items are printed sorted (by their text), the same at every run."""
    return isinstance(value, (set, frozenset))


def _is_collection(value: object) -> bool:
    """Whether a value is printed as several lines, or would be (a mapping, a table): never one line of a collection."""
    return isinstance(value, (*_COLLECTIONS, GeneratorType, dict)) or hasattr(type(value), "__kremy_print__")


def _line(value: object, label: str, what: str) -> str:
    """One value as a line: worded by kremy, else its own `__str__`."""
    if is_worded(type(value)):
        return value_wording_maker(value) if not isinstance(value, str) else value
    if value is not None and type(value).__str__ is not object.__str__:
        return str(value)
    raise KremyDefinitionError(f"{label} {what}, which can't be printed: {REPR}")


def _described(value: object) -> str:
    """A value as a refusal names it: `None`, `an object of type Report`, `the class Report`."""
    return "None" if value is None else describe_object(value)
