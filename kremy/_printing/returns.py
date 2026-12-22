"""
Whether what a command returns can be printed, read from its return annotation when `Main` builds: a value whose
text would be its repr (`-> dict[str, int]`, a class with no `__str__` of its own), or a collection holding
collections (`-> list[list[str]]`), is refused there, with the fix. What is printed, and how, is `result_lines`'s.

Light on purpose: every app is checked when it builds, and the wording (its `dispatch` versions) loads only when a
result that isn't text is printed.
"""
from .._spec import (
    COLLECTIONS,
    KremyDefinitionError,
    annotation_name,
    function_label,
    is_abstract_collection,
    is_mapping,
    is_one_of,
    union_members,
    without_alias,
    )
from collections.abc import Callable, Iterable, Iterator
from enum import Enum
from typing import (
    Annotated,
    Any,
    Final,
    Literal,
    TypeVar,
    get_args,
    get_origin,
    get_type_hints,
    )


__all__ = [
    "NESTED_COLLECTION_FIX",
    "REPR_FIX",
    "check_return_annotation",
    "print_result",
    "is_printed_by_lines",
    "is_worded",
    ]


#* The values kremy words itself (`result_lines.value_as_typed`'s versions): their `str()` may be a repr (`int`'s is
#* `object`'s). The standard library's are named by their module, never imported to check one (`is_one_of`).
_WORDED_BUILTINS: Final[tuple[type, ...]] = (str, int, float, bool, bytes, Enum)
_WORDED_STDLIB: Final = (("datetime", "timedelta"), ("datetime", "date"), ("pathlib", "PurePath"))


def is_worded(cls: type) -> bool:
    """Whether kremy words a class itself: text, the numbers, `bytes`, an `Enum`, a `timedelta`, a `date`, a path."""
    return is_one_of(cls, _WORDED_BUILTINS, _WORDED_STDLIB)


def is_printed_by_lines(cls: type[object]) -> bool:
    """
    Whether a class's result is printed one item a line: a list, tuple, set or frozenset, and anything else that gives
    its items one by one (a generator, a `map`, a `range`, a `deque`) with no text of its own (`__str__`). Never a
    mapping, nor bytes. Asked of the annotation when `Main` builds and of the result when it returns.
    """
    if issubclass(cls, COLLECTIONS):
        return True
    if is_worded(cls) or cls is memoryview or is_mapping(cls) or hasattr(cls, "__kremy_print__"):
        return False
    has_own_text = cls.__str__ is not object.__str__
    return not has_own_text and issubclass(cls, Iterable)


#* The two refusals' fixes, the same when `Main` builds and when a command returns.
NESTED_COLLECTION_FIX: Final = (
    "each item is printed on a line of its own, and an item that is itself a collection is no line. Format each item "
    "as a str, or return JsonOut(item) for each to print it as JSON"
    )
REPR_FIX: Final = (
    "its text would be its repr. Return a str (or something with a __str__ of its own), format it, or return "
    "JsonOut(value) to print it as JSON"
    )


def check_return_annotation(target: Callable[..., object]) -> None:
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
            raise KremyDefinitionError(
                f"{label} returns {annotation_name(annotation)}, which can't be printed: {REPR_FIX}"
                )
        case _:
            raise KremyDefinitionError(f"{label} returns {annotation_name(annotation)}: {NESTED_COLLECTION_FIX}")


def _evaluate_return_annotation(annotation: object, *, item: bool = False) -> Literal["repr", "nested"] | None:
    """Why a return annotation (or an item's, with `item`) can't be printed, or `None` when it can, or may."""
    annotation = without_alias(annotation)
    if annotation in (Any, object, None, type(None)) or isinstance(annotation, TypeVar):
        return None
    origin = get_origin(annotation)
    if origin is Annotated:
        return _evaluate_return_annotation(get_args(annotation)[0], item = item)
    if origin is Literal:
        return None
    if members := union_members(annotation):
        #* Refused only when nothing it allows can be printed (`None` aside, which prints nothing): `str | dict` may
        #* return the str, and a dict returned is refused when it comes.
        reasons: list[Literal["repr", "nested"] | None] = [
            _evaluate_return_annotation(member, item = item) for member in members
            ]
        return reasons[0] if all(reasons) else None
    if origin in COLLECTIONS or (is_abstract_collection(origin) and not is_mapping(origin)):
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
    if is_printed_by_lines(annotation) or (item and hasattr(annotation, "__kremy_print__")):
        return "nested" if item else None
    if is_worded(annotation) or annotation.__str__ is not object.__str__:
        return None
    return "repr"


def print_result(result: object, target: Callable[..., object]) -> None:
    """
    Print what a command returned: nothing for `None`, a `str` as it is, a result with a `__kremy_print__` as it prints
    itself, anything else by `result_lines`'s rules, a line at a time (a generator's as it yields).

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
    from .result_lines import printed_lines

    #* Lines made as they are printed are seen as they come, in a pipe too; a collection's are there already, and a
    #* flush for each would only slow it.
    comes_later = isinstance(result, Iterator)
    for line in printed_lines(result, target):
        print(line, flush = comes_later)
    return
