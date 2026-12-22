"""
Whether what a command returns can be printed, read from its return annotation when `Main` builds: a value whose
text would be its repr (`-> dict[str, int]`, a class with no `__str__` of its own), or a collection holding
collections (`-> list[list[str]]`), is refused there, with the fix. What is printed, and how, is `wording`'s.

Light on purpose: every app is checked when it builds, and the wording (its `dispatch` versions) loads only when a
result that isn't text is printed.
"""
from .._spec import KremyDefinitionError, annotation_name, function_label, is_one_of
from collections.abc import Callable, Iterable, Iterator
from enum import Enum
from types import UnionType
from typing import (
    Annotated,
    Any,
    Final,
    Literal,
    TypeAliasType,
    TypeVar,
    Union,
    get_args,
    get_origin,
    get_type_hints,
    )


__all__ = [
    "NO_LINE",
    "REPR",
    "check_return",
    "print_result",
    "is_worded",
    ]


#* The values kremy words itself (`wording.value_wording_maker`'s versions): their `str()` may be a repr (`int`'s is
#* `object`'s). The standard library's are named by their module, never imported to check one (`is_one_of`).
_WORDED_BUILTINS: Final[tuple[type, ...]] = (str, int, float, bool, bytes, Enum)
_WORDED_STDLIB: Final = (("datetime", "timedelta"), ("datetime", "date"), ("pathlib", "PurePath"))


def is_worded(cls: type) -> bool:
    """Whether kremy words a class itself: text, the numbers, `bytes`, an `Enum`, a `timedelta`, a `date`, a path."""
    return is_one_of(cls, _WORDED_BUILTINS, _WORDED_STDLIB)


#* The two refusals' fixes, the same when `Main` builds and when a command returns.
NO_LINE: Final = (
    "each item is printed on a line of its own, and an item that is itself a collection is no line. Format each item "
    "as a str, or return JsonOut(item) for each to print it as JSON"
    )
REPR: Final = (
    "its text would be its repr. Return a str (or something with a __str__ of its own), format it, or return "
    "JsonOut(value) to print it as JSON"
    )


def check_return(target: Callable[..., object]) -> None:
    """
    Refuse a command whose return annotation says its result can't be printed (`-> dict[str, int]`, a class with no
    `__str__` of its own), or holds items that are collections (`-> list[list[str]]`). A union is refused only when
    none of it can be (`-> str | dict[str, int]` is left to the check when the command returns). No annotation,
    `Any`, `object` or a type variable is checked when the command returns.

    Raises:
        KremyDefinitionError: Naming the command and its annotation, with the fix.
    """
    import inspect

    try:
        annotation = get_type_hints(inspect.unwrap(target), include_extras = True).get("return", Any)
    except NameError:
        return                                          # an annotation kremy can't read: checked when it returns
    label = function_label(target)
    match _evaluate_return_annotation(annotation):
        case None:
            return
        case "repr":
            raise KremyDefinitionError(f"{label} returns {annotation_name(annotation)}, which can't be printed: {REPR}")
        case _:
            raise KremyDefinitionError(f"{label} returns {annotation_name(annotation)}: {NO_LINE}")


#* The collections, their items printed a line each.
_ITEMS: Final = (list, tuple, set, frozenset)


def _evaluate_return_annotation(annotation: object, *, item: bool = False) -> Literal["repr", "nested"] | None:
    """Why a return annotation (or an item's, with `item`) can't be printed, or `None` when it can, or may."""
    if annotation in (Any, object, None, type(None)) or isinstance(annotation, TypeVar):
        return None
    if isinstance(annotation, TypeAliasType):
        return _evaluate_return_annotation(annotation.__value__, item = item)
    origin = get_origin(annotation)
    if origin is Annotated:
        return _evaluate_return_annotation(get_args(annotation)[0], item = item)
    if origin is Literal:
        return None
    if origin in (Union, UnionType):
        #* Refused only when nothing it allows can be printed (`None` aside, which prints nothing): `str | dict` may
        #* return the str, and a dict returned is refused when it comes.
        members = [member for member in get_args(annotation) if member is not type(None)]
        reasons: list[Literal["repr", "nested"] | None] = [
            _evaluate_return_annotation(member, item = item) for member in members
            ]
        return reasons[0] if all(reasons) else None
    if origin in _ITEMS or _is_iterable_abc(origin):
        if item:
            return "nested"
        #* A tuple's every item; an iterator's or a generator's yield type (its first argument).
        arguments = get_args(annotation) if origin is tuple else get_args(annotation)[:1]
        members = [member for member in arguments if member is not Ellipsis]
        return next((found for member in members if (found := _evaluate_return_annotation(member, item = True))), None)
    if origin is not None:
        return _evaluate_return_annotation(origin, item = item)
    if not isinstance(annotation, type):
        return None
    if annotation in _ITEMS or _is_iterable_abc(annotation) or (item and hasattr(annotation, "__kremy_print__")):
        return "nested" if item else None
    if is_worded(annotation) or annotation.__str__ is not object.__str__:
        return None
    return "repr"


def _is_iterable_abc(cls: object) -> bool:
    """Whether a class is one of `collections.abc`'s iterables (`Iterator`, `Sequence`, `Generator`), never `Mapping`."""
    from collections.abc import Mapping
    return (
        isinstance(cls, type) and issubclass(cls, Iterable) and cls.__module__ == "collections.abc"
        and not issubclass(cls, Mapping) and cls is not str
        )


def print_result(result: object, target: Callable[..., object]) -> None:
    """
    Print what a command returned: nothing for `None`, a `str` as it is, a result with a `__kremy_print__` as it prints
    itself, anything else by `wording`'s rules, a line at a time (a generator's as it yields).

    Raises:
        KremyDefinitionError: A result whose text would be its repr, or a collection holding a collection.
    """
    if result is None:
        return
    if isinstance(result, str):
        print(result)
        return
    if (print_itself := getattr(type(result), "__kremy_print__", None)) is not None:
        print_itself(result)                            # a result that draws itself (`kremy.display.TableOut`)
        return
    from .wording import printed_lines

    #* Lines made as they are printed are seen as they come, in a pipe too; a collection's are there already, and a
    #* flush for each would only slow it.
    comes_later = isinstance(result, Iterator)
    for line in printed_lines(result, target):
        print(line, flush = comes_later)
    return
