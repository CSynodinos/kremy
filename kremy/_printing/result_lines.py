"""
What a command returns is printed by one rule: nothing for `None`, a `str` as it is, a value kremy words (a number,
a path, an `Enum`, a duration, a date) worded so, a list, a set, a generator, a `map` one item per line (an iterator's
as they come), anything else by its own `__str__`. A value whose text would be its repr is refused, with the fix,
when it is returned (`returns` refuses it when `Main` builds, where the return annotation says so).
"""
from .returns import NESTED_COLLECTION_FIX, REPR_FIX, is_printed_by_lines, is_worded
from .._values.as_typed import value_as_typed
from .._spec import KremyDefinitionError, describe_object, function_label
from collections.abc import Callable, Iterable, Iterator
from types import GeneratorType
from typing import cast


__all__ = [
    "is_collection",
    "own_text",
    "printed_lines",
    ]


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
    if not is_printed_by_lines(type(result)):
        yield _line(result, label, f"returned {_described(result)}")
        return
    collection = cast(Iterable[object], result)
    kind = "generator" if type(result) is GeneratorType else type(result).__name__
    unordered = _is_unordered(collection)
    items: Iterable[object] = sorted(collection, key = str) if unordered else collection
    for item in items:
        if is_collection(item):
            raise KremyDefinitionError(f"{label} returned a {kind} holding {_described(item)}: {NESTED_COLLECTION_FIX}")
        yield _line(item, label, f"returned a {kind} holding {_described(item)}")


def _is_unordered(value: object) -> bool:
    """Whether a result is a set, whose items are printed sorted (by their text), the same at every run."""
    return isinstance(value, (set, frozenset))


def is_collection(value: object) -> bool:
    """Whether a value is printed as several lines, or would be (a mapping, a table): never one line of a collection."""
    cls: type[object] = type(value)
    return is_printed_by_lines(cls) or issubclass(cls, dict) or hasattr(cls, "__kremy_print__")


def _line(value: object, label: str, what: str) -> str:
    """One value as a line, or its refusal."""
    if (text := own_text(value)) is None:
        raise KremyDefinitionError(f"{label} {what}, which can't be printed: {REPR_FIX}")
    return text


def own_text(value: object) -> str | None:
    """A value's text as a result prints it: worded by kremy, else its own `__str__`; `None` when that is its repr."""
    if isinstance(value, str):
        return str(value)                               # a SecretStr's is its mask
    if is_worded(type(value)):
        return value_as_typed(value)
    return str(value) if value is not None and type(value).__str__ is not object.__str__ else None


def _described(value: object) -> str:
    """A value as a refusal names it: `None`, `an object of type Report`, `the class Report`."""
    return "None" if value is None else describe_object(value)
