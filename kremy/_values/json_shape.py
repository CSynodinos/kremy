"""
What JSON a type takes (`JsonIn[T]`): the types no JSON is ever read as refused when the class is made, a whole number
made a float where one is asked for, what enforced finds wrong in a value, and that worded for the person who typed it.
"""
from .text_transform import Words
from .._spec import KremyDefinitionError
from collections.abc import (
    Collection,
    Iterable,
    Mapping,
    MutableMapping,
    MutableSequence,
    MutableSet,
    Sequence,
    Set as AbstractSet,
    )
from typing import (
    TYPE_CHECKING,
    Annotated,
    Final,
    Literal,
    NotRequired,
    Required,
    TypeAliasType,
    Union,
    cast,
    get_args,
    get_origin,
    get_type_hints,
    is_typeddict,
    )
from types import NoneType, UnionType
import json
import math

if TYPE_CHECKING:
    from .bind import EnforcedProblem


__all__ = [
    "refuse_never_json",
    "shape_problems",
    "too_large",
    "type_label",
    "with_floats",
    "worded",
    ]


_SHOWN: Final = 5                                       # how many problems a message lists before "and N more"
#* Drawn on a terminal: where in the JSON, and what is there that is wrong.
_STYLE_PLACE: Final = "bold"
_STYLE_FOUND: Final = "red"
#* What kremy says of a JSON value it found, as the person typing it would: the kinds `json.loads` makes (by the name of
#* the type: a `bool` is no number here). `None` is `null`.
_FOUND: Final[dict[str, str]] = {
    "bool": "true or false",
    "int": "a whole number",
    "float": "a number with decimals",
    "str": "text",
    "list": "a list",
    "dict": "an object",
    }
#* What a type expects, as the same person would say it (a type not here is shown by its name).
_EXPECTED: Final[dict[object, str]] = {
    str: "text",
    int: "a whole number",
    float: "a number",
    bool: "true or false",
    NoneType: "null",
    }
#* The types a JSON list and a JSON object are read as, bare or with their items; and those neither can ever be.
_LISTS: Final[frozenset[object]] = frozenset({list, Sequence, MutableSequence, Collection, Iterable})
_OBJECTS: Final[frozenset[object]] = frozenset({dict, Mapping, MutableMapping})
_NEVER_JSON: Final[frozenset[object]] = frozenset({tuple, set, frozenset, AbstractSet, MutableSet})


def refuse_never_json(out: object) -> None:
    """
    Refuse a type no JSON is read as, at any depth: a tuple or a set (JSON has lists only), an object whose keys aren't
    text. A command line could never fill it.

    Raises:
        KremyDefinitionError: Naming it, with the type to write instead.
    """
    pending, seen = [out], set[object]()
    while pending:
        kind = _bare(pending.pop())
        if kind in seen:
            continue                                    # a type alias that holds itself
        seen.add(kind)
        origin, args = get_origin(kind) or kind, get_args(kind)
        if origin is Literal:
            continue                                    # its arguments are values, not types
        if origin in _NEVER_JSON:
            raise KremyDefinitionError(
                f"JsonIn[{type_label(out)}]: JSON has no {'tuple' if origin is tuple else 'set'}, only lists, so nothing "
                f"typed could be a {type_label(kind)}. Write a list there: list[...]"
                )
        if origin in _OBJECTS and args and not _takes_text(args[0]):
            raise KremyDefinitionError(
                f"JsonIn[{type_label(out)}]: a JSON object's keys are text, so nothing typed could be a {type_label(kind)}. "
                f"Write its keys as text: {type_label(origin)}[str, {type_label(args[1])}]"
                )
        pending += _fields(kind).values() if is_typeddict(kind) else args
    return


def _takes_text(key: object) -> bool:
    """Whether an object's key type takes a text (`str`, `Literal["a"]`, `int | str`, anything a check can't tell)."""
    key = _bare(key)
    origin, args = get_origin(key), get_args(key)
    if origin in (Union, UnionType):
        return any(_takes_text(member) for member in args)
    if origin is Literal:
        return any(isinstance(value, str) for value in args)
    return not isinstance(key, type) or key is object or issubclass(key, str)


def type_label(out: object) -> str:
    """A type as a class name shows it: `dict[str, int]`, `list[int]`."""
    if isinstance(out, type) and not getattr(out, "__args__", ()):
        return out.__name__
    return repr(out).replace("typing.", "")


def _bare(out: object) -> object:
    """A type past what only names or marks it: a type alias, `Annotated`, a `TypedDict` key's `NotRequired`."""
    while True:
        origin = get_origin(out)
        if isinstance(out, TypeAliasType):
            out = out.__value__
        elif isinstance(origin, TypeAliasType):
            out = origin.__value__[get_args(out)]
        elif origin in (Annotated, Required, NotRequired):
            out = get_args(out)[0]
        else:
            return out


def _fields(out: object) -> dict[str, object]:
    """A `TypedDict`'s keys and their types; none when one names what isn't there yet (enforced then says so)."""
    try:
        return get_type_hints(out, include_extras = True)
    except NameError:
        return {}


def _members(out: object) -> list[object]:
    """A union's members, each past its wrappers (`_bare`), a union among them spread; a type alone is its own."""
    out = _bare(out)
    if get_origin(out) not in (Union, UnionType):
        return [out]
    return [inner for member in get_args(out) for inner in _members(member)]


def _containers(out: object, kind: Literal["object", "list"]) -> list[object]:
    """Which of a type's members a JSON object, or a JSON list, is read as."""
    if kind == "object":
        return [member for member in _members(out) if (get_origin(member) or member) in _OBJECTS or is_typeddict(member)]
    return [member for member in _members(out) if (get_origin(member) or member) in _LISTS]


def with_floats(value: object, out: object) -> object:
    """
    A JSON value with each whole number made a float where the type takes a float and no int (`1` is a `float`'s JSON
    too). Never `true` or `false`, which are no number.

    Raises:
        ValueError: A whole number too large for a float.
    """
    out = _bare(out)
    origin, args = get_origin(out) or out, get_args(out)
    if origin in (Union, UnionType):
        if not isinstance(value, (list, dict)):
            #* `int | float`: a whole number is one of them as it is.
            return with_floats(value, float) if shape_problems(value, out) and float in _members(out) else value
        members = _containers(out, "object" if isinstance(value, dict) else "list")
        value = cast(object, value)
        if len(members) < 2:
            return with_floats(value, members[0]) if members else value
        #* `list[int] | list[float]`: as the one it fits, or is nearest to, so only what is wrong with it is reported.
        return min(
            (value, *(with_floats(value, member) for member in members)),
            key = lambda read: len(shape_problems(read, out)),
            )
    if out is float and isinstance(value, int) and not isinstance(value, bool):
        try:
            return float(value)
        except OverflowError:
            raise ValueError(too_large(str(value))) from None
    if isinstance(value, list) and origin in _LISTS and args:
        return [with_floats(item, args[0]) for item in cast(list[object], value)]
    if isinstance(value, dict):
        entries = cast(dict[str, object], value)
        if origin in _OBJECTS and args:
            return {key: with_floats(item, args[1]) for key, item in entries.items()}
        if is_typeddict(out):
            fields = _fields(out)
            return {key: with_floats(item, fields.get(key, object)) for key, item in entries.items()}
    return cast(object, value)


def too_large(number: str) -> str:
    """The reason for a number no float holds."""
    return f"{number} is too large: write a smaller number"


def shape_problems(value: object, out: object) -> "list[EnforcedProblem]":
    """
    What enforced finds wrong in a value against a type and its items (`dict[str, int]` is an object whose values are
    whole numbers), each with its place, what was expected and what was found.
    """
    from enforced import InvalidDataError, validate

    def read() -> object:
        return value

    read.__annotations__ = {"return": out}
    read.__name__ = read.__qualname__ = "JsonIn"
    try:
        validate(check_return = True, convert = False, deep = True)(read)()
    except InvalidDataError as error:
        return cast("list[EnforcedProblem]", error.errors())
    else:
        return []


def worded(problems: "list[EnforcedProblem]", out: object) -> tuple[str, tuple[tuple[int, int, str], ...]]:
    """
    The reason for a list of problems, up to five (then `and N more`), and the parts of it worth a style: each place
    bold, each value found red, and the number of the ones left out red. Both made from the same pieces, so the marks
    are where the parts are. A problem is its place (`$` is the top, `["a"][0]` inside it), what is expected there and
    what was found, and how to write it when the mistake is only the quotes; or the key an object needs.

    Args:
        problems (list[EnforcedProblem]): What enforced found wrong.
        out (object): The type the JSON was read as.
    """
    text = ""
    marks: list[tuple[int, int, str]] = []
    for index, problem in enumerate(problems[:_SHOWN]):
        path, context = problem["loc"][1:], problem.get("ctx", {})
        text += "; " if index else ""
        if problem["type"] == "missing_key":
            place = _place(path[:-1])
            marks.append((len(text), len(text) + len(place), _STYLE_PLACE))
            text += f"{place}: needs the key {json.dumps(path[-1], ensure_ascii = False)}"
            continue
        value = problem.get("input")
        #* enforced marks an object's key refused by a step of its own after it (`["a", "[key]"]`), the key its input.
        of_key = path[-1:] == ["[key]"] and path[-2:-1] == [value]
        place = _place(path[:-2] if of_key else path)
        kind = _key_type_at(out, path[:-2]) if of_key else _type_at(out, path)
        expected = _expected(kind) if kind is not None else str(context.get("expected"))
        seen = _found(value)
        marks.append((len(text), len(text) + len(place), _STYLE_PLACE))
        #* The type is right and a check of the app's own refused the value: its reason, unless the type has its words.
        refused = problem["type"] == "invalid" and _words(kind) is None
        text += f"{place}: found " if refused else f"{place}: expected {'as a key ' if of_key else ''}{expected}, found "
        marks.append((len(text), len(text) + len(seen), _STYLE_FOUND))
        text += seen
        if refused:
            text += f": {context.get('reason') or problem['msg']}"
        elif not of_key and (fix := _fix(kind, value)):
            text += f": {fix}"
    if len(problems) > _SHOWN:
        count = str(len(problems) - _SHOWN)
        text += "; and "
        marks.append((len(text), len(text) + len(count), _STYLE_FOUND))
        text += f"{count} more"
    return text, tuple(marks)


def _type_at(out: object, path: list[str | int]) -> object | None:
    """The type expected at a place of the JSON (`["cpu"]` of `dict[str, int]` is `int`), or `None` when it can't be told."""
    for step in path:
        found = _containers(out, "object" if isinstance(step, str) else "list")
        if len(found) != 1:
            return None
        args = get_args(found[0])
        out = _fields(found[0]).get(str(step)) if is_typeddict(found[0]) else (args[-1] if args else None)
        if out is None:
            return None
    return out


def _key_type_at(out: object, path: list[str | int]) -> object | None:
    """The type of the keys of the object at a place of the JSON, or `None` when it can't be told."""
    found = _containers(_type_at(out, path), "object")
    return get_args(found[0])[0] if len(found) == 1 and get_args(found[0]) else None


def _fix(kind: object, value: object) -> str:
    """
    How to write it when the mistake is only the quotes: a number, `true` or `false` where text is expected needs them,
    a number written as text (`"5"`) where a number is expected must lose them. Anything else has no one fix.
    """
    base = _bare(kind)
    if base is str and isinstance(value, (bool, int, float)):
        return f"write it in quotes: {json.dumps(json.dumps(value))}"
    if (base is int or base is float) and isinstance(value, str):
        try:
            number = int(value)
        except ValueError:
            try:
                number = float(value)
            except ValueError:
                return ""
            if base is int or not math.isfinite(number):
                return ""                               # "nan" is no JSON without its quotes either
        return f"write it without quotes: {json.dumps(number)}"
    return ""


def _place(path: list[str | int]) -> str:
    """Where in the JSON: `$` for the top, `$["limits"][0]` inside."""
    return "$" + "".join(f"[{json.dumps(step)}]" if isinstance(step, str) else f"[{step}]" for step in path)


def _words(kind: object) -> Words | None:
    """The help's wording an `Annotated` type carries (`kremy.models.PositiveInt`), if any, through a type alias."""
    while isinstance(kind, TypeAliasType):
        kind = kind.__value__
    if get_origin(kind) in (Required, NotRequired):
        return _words(get_args(kind)[0])
    return next((part for part in getattr(kind, "__metadata__", ()) if isinstance(part, Words)), None)


def _expected(kind: object) -> str:
    """
    What a type expects, in a person's words: `str` is text, `dict[str, int]` an object, `int | None` a whole number or
    null, a choice its values as JSON writes them.
    """
    if (words := _words(kind)) is not None:
        return words[1]
    kind = _bare(kind)
    origin, args = get_origin(kind) or kind, get_args(kind)
    if origin in (Union, UnionType):
        return " or ".join(dict.fromkeys(_expected(member) for member in args))
    if origin is Literal:
        from .._help.wording import cut_choices                 # only for a value that is wrong
        values = [json.dumps(value, ensure_ascii = False, default = str) for value in args]
        return values[0] if len(values) == 1 else f"one of {cut_choices(values, join = ' | ')}"
    if origin in _LISTS:
        return "a list"
    if origin in _OBJECTS or is_typeddict(kind):
        return "an object"
    return _EXPECTED.get(kind) or type_label(kind)


def _found(value: object) -> str:
    """What was found, as JSON calls it: `text ("x")`, `a whole number (1)`, `null`, `a list`, `an object`."""
    kind = type(value).__name__
    word = "null" if value is None else _FOUND.get(kind, kind)
    return f"{word} ({json.dumps(value)})" if kind in ("bool", "int", "float", "str") else word
