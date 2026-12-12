"""
The test runner's strict mode: what a command returns, checked against its return annotation by enforced once the
command has run (a generator's items as they are printed). Only a run inside `kremy.testing.Runner(..., strict = True)`
checks: an app run from a terminal never pays for it, nor fails by it.
"""
from collections.abc import Callable, Generator, Iterable, Iterator
from contextvars import ContextVar
from types import UnionType
from typing import Annotated, Final, Union, cast, get_args, get_origin
import collections.abc


__all__ = ["STRICT_FAILURES", "checked_result"]


#* `None` outside a strict run (every run from a terminal). In one, a list that takes the first value that didn't fit:
#* the run itself shows it as the app's error, and the runner raises it once the run is over, so the test fails. A
#* context variable, as the verbosity level, so runners in threads at once don't see each other's.
STRICT_FAILURES: Final[ContextVar[list[BaseException] | None]] = ContextVar("kremy_strict_failures", default = None)

#* What a return annotation names when the command yields its items one at a time.
_ITERATORS: Final = frozenset({
    Iterator,
    Iterable,
    Generator,
    collections.abc.Iterator,
    collections.abc.Iterable,
    collections.abc.Generator,
    })


def checked_result(result: object, target: Callable[..., object]) -> object:
    """
    What a command returned, as it is outside a strict run; in one, checked against its return annotation first, and
    a generator wrapped so each item is checked as it is printed (it is never read ahead).

    Raises:
        InvalidDataError: In a strict run, a value its annotation doesn't allow (also kept for the runner to raise).
    """
    failures = STRICT_FAILURES.get()
    if failures is None:
        return result
    from typing import get_type_hints

    annotation = get_type_hints(target, include_extras = True).get("return")
    if annotation is None:
        return result                                   # no annotation: nothing to check against
    if _is_iterator(result):
        items = _item_types(annotation)
        if items is not None:
            return _checked_items(cast("Iterator[object]", result), items, target, failures)
    _check(result, annotation, target, failures)
    return result


def _is_iterator(value: object) -> bool:
    """Whether a value is read one item at a time (a generator): checked by its items, never read ahead."""
    return isinstance(value, Iterator)


def _item_types(annotation: object) -> object | None:
    """
    The type of each item an annotation allows a command to yield (`Iterator[JsonOut[T]]` gives `JsonOut[T]`; a union
    with two, both), or `None` when it names no iterator.
    """
    if get_origin(annotation) is Annotated:
        return _item_types(get_args(annotation)[0])
    members = get_args(annotation) if get_origin(annotation) in (Union, UnionType) else (annotation,)
    items = [get_args(member)[0] for member in members if get_origin(member) in _ITERATORS and get_args(member)]
    if not items:
        return None
    return items[0] if len(items) == 1 else Union[tuple(items)]  # pyright: ignore[reportInvalidTypeArguments]


def _checked_items(
    items: Iterator[object],
    item_type: object,
    target: Callable[..., object],
    failures: list[BaseException],
    ) -> Iterator[object]:
    """A command's items, each checked as it is printed."""
    for item in items:
        _check(item, item_type, target, failures)
        yield item


def _check(value: object, annotation: object, target: Callable[..., object], failures: list[BaseException]) -> None:
    """
    Check a value against an annotation with enforced's own return check, by a stand-in that returns it: the command
    is never called again. The message names the command.
    """
    from enforced import InvalidDataError, validate

    def returned() -> object:
        return value

    returned.__annotations__ = {"return": annotation}
    returned.__name__ = getattr(target, "__name__", returned.__name__)
    returned.__qualname__ = getattr(target, "__qualname__", returned.__qualname__)
    returned.__module__ = getattr(target, "__module__", returned.__module__)
    try:
        validate(check_return = True, convert = False, deep = True)(returned)()
    except InvalidDataError as error:
        if not failures:
            failures.append(error)
        raise
    return
