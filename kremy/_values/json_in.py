"""
`JsonIn[T]`: JSON text typed on a command line, read as a `T` (a `dict[str, str]` unless it says otherwise): the pair of
`JsonOut[T]`, so what a command prints with one is read back with the other.

A `TextTransform`, so the command is given the instance and reads `.value`. Text that isn't JSON says where it breaks, a
key written twice is refused (JSON allows it and Python keeps the last, silently), and so are `NaN` and `Infinity`
(no JSON). JSON of another shape than `T` is refused with the place and what was found there.
"""
from .text_transform import TextTransform
from typing import TYPE_CHECKING, Any, Final, TypeVar as AnyTypeVar, cast
from types import new_class
from threading import Lock
import json
import sys

if sys.version_info >= (3, 13):
    from typing import TypeVar
else:
    from typing_extensions import TypeVar               # a TypeVar's default: in typing from 3.13


__all__ = ["JsonIn"]


T = TypeVar("T", default = dict[str, str])

#* What kremy says of a JSON value it found, as the person typing it would: the kinds `json.loads` makes (by the name of
#* the type: a `bool` is no number here). `None` is `null`.
_SHOWN: Final = 5                                       # how many problems a message lists before "and N more"
#* Drawn on a terminal: where in the JSON, and what is there that is wrong.
_STYLE_PLACE: Final = "bold"
_STYLE_FOUND: Final = "red"
_FOUND: Final[dict[str, str]] = {
    "bool": "true or false",
    "int": "a whole number",
    "float": "a number with decimals",
    "str": "text",
    "list": "a list",
    "dict": "an object",
    }
#* What a type expects, as the same person would say it (a type not here is shown as it is written).
_EXPECTED: Final[dict[str, str]] = {
    "str": "text",
    "int": "a whole number",
    "float": "a number",
    "bool": "true or false",
    "list": "a list",
    "dict": "an object",
    "tuple": "a list",
    "set": "a list",
    "NoneType": "null",
    }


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
        value = _read(raw)
        _check_shape(value, cls.__output_type__)
        return cast(T, value)

    @classmethod
    def __kremy_marks__(cls, text: str) -> tuple[tuple[int, int, str], ...]:
        """Which parts of the reason for this text are drawn in a style: the places and what was found there."""
        try:
            value = _read(text)
        except ValueError:
            return ()
        return _worded(_shape_problems(value, cls.__output_type__))[1]

    def __class_getitem__(cls, item: object) -> Any:
        if isinstance(item, AnyTypeVar):
            return _generic_alias(item)                 # in a generic signature: typing's own alias, not a class
        return _cached_jsonin_with_generic(item)


def _generic_alias(item: object) -> Any:
    """`_JsonIn[item]` by typing's own machinery (the `__class_getitem__` of `Generic`, which `_JsonIn` replaces)."""
    return getattr(super(_JsonIn, _JsonIn), "__class_getitem__")(item)


def _shown(out: object) -> str:
    """A type as a class name shows it: `dict[str, int]`, `list[int]`."""
    if isinstance(out, type) and not getattr(out, "__args__", ()):
        return out.__name__
    return repr(out).replace("typing.", "")


def _make_jsonin_with_generic(out: object) -> type:
    """
    Make the class that reads JSON text as `out`: a subclass of `_JsonIn` whose `Out` is `out`, named as it is written
    (`JsonIn[list[int]]`) and given `JsonIn`'s docstring. For `dict[str, str]` the class is named `JsonIn` itself.
    """
    name = "JsonIn" if out == dict[str, str] else f"JsonIn[{_shown(out)}]"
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
    """
    try:
        cached = _CACHED_JSONIN_CLASS_DEFINITIONS.get(out)
    except TypeError:
        raise TypeError(f"JsonIn[...] takes a type, got {out!r}") from None
    if cached is None:
        with _MAKING_JSONIN_LOCK:                           # another thread may have made it while this one waited
            cached = _CACHED_JSONIN_CLASS_DEFINITIONS.get(out) or _CACHED_JSONIN_CLASS_DEFINITIONS.setdefault(out, _make_jsonin_with_generic(out))
    return cached


if TYPE_CHECKING:
    JsonIn = _JsonIn                                    # what an editor reads: a generic class, `T` defaulting to dict[str, str]
else:
    JsonIn = _cached_jsonin_with_generic(dict[str, str])   # what runs: the class for the default, `JsonIn[T]` made on demand


def _read(raw: str) -> object:
    """
    The JSON in a text, or `ValueError` with where it breaks. Duplicate keys, `NaN` and `Infinity` are refused: JSON
    allows the first and has none of the others, and Python would keep the last key or write a number JSON can't.
    """
    try:
        return json.loads(raw, object_pairs_hook = _no_duplicates, parse_constant = _no_constant)
    except json.JSONDecodeError as error:
        raise ValueError(
            f"{error.msg} at line {error.lineno}, column {error.colno}: write JSON, with double quotes around every key "
            'and every text: {"name": "ana"}'
            ) from None
    except RecursionError:
        raise ValueError("it is nested too deeply: flatten it") from None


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


def _check_shape(value: object, out: object) -> None:
    """
    Check what was read against the `T` asked for, with its items (`dict[str, int]` is an object whose values are whole
    numbers), by enforced.

    Raises:
        ValueError: Every wrong value, up to five (then `and N more`): the place (`$` is the top, `["a"][0]` inside it),
            what is expected there, what was found, and how to write it when the mistake is only the quotes.
    """
    problems = _shape_problems(value, out)
    if problems:
        raise ValueError(_worded(problems)[0])
    return


def _shape_problems(value: object, out: object) -> list[dict[str, Any]]:
    """What enforced finds wrong in a value against a type, each with its place, what was expected and what was found."""
    from enforced import InvalidDataError, validate

    def read() -> object:
        return value

    read.__annotations__ = {"return": out}
    read.__name__ = read.__qualname__ = "JsonIn"
    try:
        validate(check_return = True, convert = False, deep = True)(read)()
    except InvalidDataError as error:
        return error.errors()
    else:
        return []


def _worded(problems: list[dict[str, Any]]) -> tuple[str, tuple[tuple[int, int, str], ...]]:
    """
    The reason for a list of problems, and the parts of it worth a style: each place bold, each value found red, and the
    number of the ones left out red. Both made from the same pieces, so the marks are where the parts are.
    """
    text = ""
    marks: list[tuple[int, int, str]] = []
    for index, found in enumerate(problems[:_SHOWN]):
        place = _place(found["loc"][1:])
        expected = _expected(found["ctx"]["expected"])
        value = found["input"]
        seen = _found(value)
        text += "; " if index else ""
        marks.append((len(text), len(text) + len(place), _STYLE_PLACE))
        text += f"{place}: expected {expected}, found "
        marks.append((len(text), len(text) + len(seen), _STYLE_FOUND))
        text += seen
        if fix := _fix(expected, value):
            text += f": {fix}"
    if len(problems) > _SHOWN:
        count = str(len(problems) - _SHOWN)
        text += "; and "
        marks.append((len(text), len(text) + len(count), _STYLE_FOUND))
        text += f"{count} more"
    return text, tuple(marks)


def _fix(expected: str, value: object) -> str:
    """
    How to write it when the mistake is only the quotes: a number, `true` or `false` where text is expected needs them,
    a number written as text (`"5"`) where a number is expected must lose them. Anything else has no one fix.
    """
    if expected == "text" and isinstance(value, (bool, int, float)):
        return f"write it in quotes: {json.dumps(json.dumps(value))}"
    if expected in ("a whole number", "a number") and isinstance(value, str):
        try:
            number = int(value) if expected == "a whole number" else float(value)
        except ValueError:
            return ""
        return f"write it without quotes: {json.dumps(number)}"
    return ""


def _place(path: list[object]) -> str:
    """Where in the JSON: `$` for the top, `$["limits"][0]` inside."""
    return "$" + "".join(f"[{json.dumps(step)}]" if isinstance(step, str) else f"[{step}]" for step in path)


def _expected(annotation: str) -> str:
    """What a type expects, in a person's words: `str` is text, `dict[str, int]` an object."""
    name = annotation.split("[", 1)[0]
    return _EXPECTED.get(name, annotation)


def _found(value: object) -> str:
    """What was found, as JSON calls it: `text ("x")`, `a whole number (1)`, `null`, `a list`, `an object`."""
    kind = type(value).__name__
    word = "null" if value is None else _FOUND.get(kind, kind)
    return f"{word} ({json.dumps(value)})" if kind in ("bool", "int", "float", "str") else word
