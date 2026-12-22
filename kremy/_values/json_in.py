"""
`JsonIn[T]`: JSON text typed on a command line, read as a `T` (a `dict[str, str]` unless it says otherwise): the pair of
`JsonOut[T]`, so what a command prints with one is read back with the other.

A `TextTransform`, so the command is given the instance and reads `.value`. Text that isn't JSON says where it breaks, a
key written twice is refused (JSON allows it and Python keeps the last, silently), and so are `NaN` and `Infinity`
(no JSON). JSON of another shape than `T` is refused with the place and what was found there. JSON has one kind of
number, so a whole number is read as a `float` where `T` takes one; nothing else is converted.
"""
from .json_shape import refuse_never_json, shape_problems, too_large, type_label, with_floats, worded
from .text_transform import TextTransform
from typing import TYPE_CHECKING, Any, Final, TypeVar as AnyTypeVar, cast
from types import new_class
from threading import Lock
import json
import math
import sys

if sys.version_info >= (3, 13):
    from typing import TypeVar
else:
    from typing_extensions import TypeVar               # a TypeVar's default: in typing from 3.13

if TYPE_CHECKING:
    from .bind import EnforcedProblem


__all__ = ["JsonIn"]


T = TypeVar("T", default = dict[str, str])


class _JsonIn(TextTransform[T]):
    """
    JSON text, read as a `T` (default `dict[str, str]`) and held in `.value`:

        >>> def import_limits(limits: JsonIn[dict[str, int]]) -> str:
        ...     return str(sum(limits.value.values()))      # --limits '{"cpu": 2, "memory": 8}'

    Text that isn't JSON, a key written twice, `NaN` and `Infinity`, and JSON that isn't a `T`, are refused with the
    place and the reason. What `JsonOut` prints, `JsonIn` reads back.
    """
    words = ("json", "JSON text")

    @classmethod
    def transform(cls, raw: str) -> T:
        value, problems = _read_as(raw, cls.__output_type__)
        if problems:
            raise ValueError(worded(problems, cls.__output_type__)[0])
        return cast(T, value)

    @classmethod
    def __kremy_marks__(cls, text: str) -> tuple[tuple[int, int, str], ...]:
        """Which parts of the reason for this text are drawn in a style: the places and what was found there."""
        try:
            _, problems = _read_as(text, cls.__output_type__)
        except ValueError:
            return ()
        return worded(problems, cls.__output_type__)[1]

    def __class_getitem__(cls, item: object) -> Any:
        if isinstance(item, AnyTypeVar):
            return _generic_alias(item)                 # in a generic signature: typing's own alias, not a class
        return _cached_jsonin_with_generic(item)


def _generic_alias(item: object) -> Any:
    """`_JsonIn[item]` by typing's own machinery (the `__class_getitem__` of `Generic`, which `_JsonIn` replaces)."""
    return getattr(super(_JsonIn, _JsonIn), "__class_getitem__")(item)


def _make_jsonin_with_generic(out: object) -> type:
    """
    Make the class that reads JSON text as `out`: a subclass of `_JsonIn` whose `Out` is `out`, named as it is written
    (`JsonIn[list[int]]`) and given `JsonIn`'s docstring. For `dict[str, str]` the class is named `JsonIn` itself.
    """
    refuse_never_json(out)
    name = "JsonIn" if out == dict[str, str] else f"JsonIn[{type_label(out)}]"
    base = _generic_alias(out)

    def body(namespace: dict[str, Any]) -> None:
        namespace.update(__module__ = __name__, __doc__ = _JsonIn.__doc__)

    return new_class(name, (base,), {}, body)


_CACHED_JSONIN_CLASS_DEFINITIONS: Final[dict[object, type]] = {}
_MAKING_JSONIN_LOCK: Final[Lock] = Lock()
def _cached_jsonin_with_generic(out: object) -> type:
    """
    The class behind `JsonIn[out]`, the one that reads JSON text as `out`, taken from a cache: made the first time `out`
    is asked for, the same one every time after.

    enforced works with real classes that say what they read i.e whats inside the generic,
    never with the `JsonIn[...]` an editor shows, so the class for a type is made once
    and kept: `JsonIn[dict[str, int]]` is the same class wherever it is written,
    and when several threads ask for it together only one class is made.

    Raises:
        TypeError: `out` is not a type (something unhashable, like `[]`).
        KremyDefinitionError: No JSON is ever an `out` (`refuse_never_json`).
    """
    try:
        cached = _CACHED_JSONIN_CLASS_DEFINITIONS.get(out)
    except TypeError:
        raise TypeError(f"JsonIn[...] takes a type, got {out!r}") from None
    if cached is None:
        with _MAKING_JSONIN_LOCK:                           # another thread may have made it while this one waited
            cached = _CACHED_JSONIN_CLASS_DEFINITIONS.get(out) or _CACHED_JSONIN_CLASS_DEFINITIONS.setdefault(out, _make_jsonin_with_generic(out))
    return cached


_TOO_DEEP: Final = "it is nested too deeply: flatten it"


def _read_as(raw: str, out: object) -> "tuple[object, list[EnforcedProblem]]":
    """
    The JSON in a text, read as an `out`, and what is wrong with it, if anything: a whole number is made a float where
    `out` takes only a float.

    Raises:
        ValueError: The text isn't JSON, or is nested too deeply.
    """
    value = _read(raw)
    try:
        problems = shape_problems(value, out)
        if problems:
            #* Looked for only now: JSON that fits as it is pays nothing for it.
            value = with_floats(value, out)
            problems = shape_problems(value, out)
    except RecursionError:                              # a type that holds itself (`type Tree = list[Tree] | str`)
        raise ValueError(_TOO_DEEP) from None
    return value, problems


def _read(raw: str) -> object:
    """
    The JSON in a text, or `ValueError` with where it breaks. Duplicate keys, `NaN` and `Infinity` are refused: JSON
    allows the first and has none of the others, and Python would keep the last key or write a number JSON can't.
    """
    try:
        return json.loads(
            raw,
            object_pairs_hook = _no_duplicates,
            parse_constant = _no_constant,
            parse_float = _float,
            parse_int = _int,
            )
    except json.JSONDecodeError as error:
        raise ValueError(
            f"{error.msg} at line {error.lineno}, column {error.colno}: write JSON, with double quotes around every key "
            'and every text: {"name": "ana"}'
            ) from None
    except RecursionError:
        raise ValueError(_TOO_DEEP) from None


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """An object whose keys are all different: one written twice is refused, naming it."""
    found: dict[str, object] = {}
    for key, value in pairs:
        if key in found:
            raise ValueError(f'the key "{key}" is written twice: keep one')
        found[key] = value
    return found


def _no_constant(name: str) -> object:
    """`NaN`, `Infinity` and `-Infinity` are no JSON: refused."""
    raise ValueError(f"{name} is no JSON: write a number, or null")


def _int(text: str) -> int:
    """A whole number; one of more digits than Python reads (4300) is refused in the same words as `_float`'s."""
    try:
        return int(text)
    except ValueError:
        raise ValueError(too_large(text)) from None


def _float(text: str) -> float:
    """A number with decimals or an exponent; one too large (`1e999`) is refused, as the `Infinity` it would become."""
    number = float(text)
    if math.isinf(number):
        raise ValueError(too_large(text))
    return number


if TYPE_CHECKING:
    JsonIn = _JsonIn                                    # what an editor reads: a generic class, `T` defaulting to dict[str, str]
else:
    JsonIn = _cached_jsonin_with_generic(dict[str, str])   # what runs: the class for the default, `JsonIn[T]` made on demand
