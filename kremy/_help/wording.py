"""
A type and a default as the user meets them (`a duration (30s, 5m, 1h30m)`, `5m`): kremy's table for the common
types, the values of a choice (a long one cut: `region-00 | region-01 | ... | region-39`), a named `Annotated` type
by its name.
"""
from .._spec import (
    UNANNOTATED,
    Node,
    bracketed,
    dict_types,
    is_transform,
    is_type_model,
    transform_input,
    typemodel_base,
    )
from .._values.text_transform import Words, words_of
from .._values.bind import is_secret
from .._printing.wording import value_wording_maker
from typing import Annotated, Any, Final, Literal, TypeAliasType, Union, cast, get_args, get_origin
from collections.abc import Callable, Iterable, Sequence
from datetime import date, datetime, timedelta
from enum import EnumType
from pathlib import Path
from types import UnionType
from enforced.data_types import Port, SecretStr
import enforced.data_types
import inspect
import re
import sys


__all__ = [
    "CHOICES_SHOWN",
    "Aliases",
    "bracketed_default",
    "bracketed_wording",
    "choice_values",
    "cut_choices",
    "default_wording",
    "fit_choices",
    "fit_words",
    "named_aliases",
    "type_wording",
    ]


#* Named Annotated types the help can call by their name, as (name, the Annotated object), in the order looked up.
type Aliases = tuple[tuple[str, object], ...]


def named_aliases(spec: Node) -> Aliases:
    """
    The names an `Annotated` type of the command may go by (`PositiveInt`, an app's `Count = Annotated[int, ...]`):
    an `Annotated` object doesn't hold its name, so it is looked up in the command's own module first (and the
    modules of the classes along its path), then in `enforced.data_types`. A private name is never one.
    """
    target = spec.target
    scopes = [
        _module_names(target) if isinstance(target, type) else getattr(inspect.unwrap(target), "__globals__", {}),
        *(_module_names(layer.cls) for layer in spec.layers),
        vars(enforced.data_types),
        ]
    return tuple(
        (name, value)
        for scope in scopes
        for name, value in scope.items()
        if not name.startswith("_") and get_origin(value) is Annotated
        )


def _module_names(cls: type) -> dict[str, Any]:
    """The names of the module a class is defined in; none when it isn't in `sys.modules` (run by `runpy`, say)."""
    module = sys.modules.get(cls.__module__)
    return vars(module) if module is not None else {}


def type_wording(annotation: object, *, short: bool = False, aliases: Aliases = (), fitted: bool = False) -> str:
    """
    A type as the user meets it: kremy's table for the common ones (`text`, `a duration (30s, 5m, 1h30m)`), the
    values of a `Literal` or an `Enum` (`json | toml`, a long one cut: `cut_choices`), and for a type with a check its
    name and what is typed (`PositiveInt[int]`, `Email[text]`); any other class by its name, anything else `value`.

    Args:
        annotation (object): The annotation, or `UNANNOTATED`.
        short (bool): The usage line's form: one word where the table's is long (`duration`), values joined by `|`
            alone.
        aliases (Aliases): The names an `Annotated` type may go by (`named_aliases`).
        fitted (bool): For a display laid out to the width (the help's rows, the usage lines): a long choice is
            marked, and cut to the width once it is known (`fit_choices`). Otherwise it is cut to the fixed count
            (an error's sentence, a fix line's placeholder).
    """
    def inner_wording(inner: object) -> str:
        return type_wording(inner, short = short, aliases = aliases, fitted = fitted)

    join = "|" if short else " | "

    def joined(values: list[str]) -> str:
        return _marked(values, join) if fitted else cut_choices(values, join = join)

    if annotation is UNANNOTATED or annotation is Any:
        return "text"
    if isinstance(annotation, TypeAliasType):
        value = annotation.__value__
        if get_origin(value) is Annotated:
            return f"{annotation.__name__}[{inner_wording(get_args(value)[0])}]"
        return inner_wording(value)
    origin = get_origin(annotation)
    if origin is Annotated:
        if (words := next((item for item in get_args(annotation)[1:] if isinstance(item, Words)), None)) is not None:
            return words[0 if short else 1]                     # its own wording, written in its metadata
        #* By identity first: the alias the app wrote; an equal one (the same type and checks) after.
        name = next((name for name, value in aliases if value is annotation), None)
        name = name or next((name for name, value in aliases if value == annotation), None)
        inner = inner_wording(get_args(annotation)[0])
        return f"{name}[{inner}]" if name else inner
    if origin in (Union, UnionType):
        #* One list across the union: a choice's values are its words (`Literal[...] | None`, two literals).
        words = [
            word
            for member in get_args(annotation) if member is not type(None)
            for word in (choice_values(member) or (inner_wording(member),))
            ]
        return joined(list(dict.fromkeys(words)))               # once each, in order
    if origin is Literal or isinstance(annotation, EnumType):
        return joined(list(choice_values(annotation)))
    if origin is dict or annotation is dict:
        #* A dict flag is typed as pairs: KEY=VALUE for text, else the value's own wording (KEY=int).
        value = inner_wording(dict_types(annotation)[1])
        return f"KEY={'VALUE' if value == 'text' else value}"
    if origin in _COLLECTIONS:
        items = get_args(annotation)
        return inner_wording(items[0] if items else str)
    if isinstance(annotation, type) and annotation in _COLLECTIONS:
        return "text"                                           # a bare one: its items are text
    if annotation in _TYPE_WORDS:
        return _TYPE_WORDS[annotation][0 if short else 1]
    if isinstance(annotation, type):
        return _class_wording(annotation, short = short, inner_wording = inner_wording)
    #* Something that is no class (a generic alias kremy doesn't know): never its repr.
    return "value"


def bracketed_wording(annotation: object, *, aliases: Aliases = (), fitted: bool = False) -> str:
    """
    A positional typed in brackets as the user types it: its items' types in the usage line's words, `[text,...]`
    for several of one type (`[int,...]`, `[eu|us,...]`), each item's for a fixed-length tuple (`[int,text]`).

    Args:
        annotation (object): The positional's annotation (`bracketed` reads it as a collection).
        aliases (Aliases): The names an `Annotated` type may go by (`named_aliases`).
        fitted (bool): As for `type_wording`: a long choice marked, to be cut to the width.
    """
    shape = bracketed(annotation)
    assert shape is not None, "only a positional typed in brackets is worded so"
    words = [type_wording(item, short = True, aliases = aliases, fitted = fitted) for item in shape.items]
    return f"[{','.join(words)}]" if shape.fixed else f"[{words[0]},...]"


def bracketed_default(annotation: object, default: object) -> str:
    """
    A bracketed positional's default as it is typed (`[]`, `[a,b]`), each item as `default_wording` words it; any
    other default (`None`) as `default_wording` words it. Empty for a secret.
    """
    if not isinstance(default, (list, tuple, set, frozenset)):
        return default_wording(annotation, default)
    items = list(cast("Iterable[object]", default))
    if is_secret(annotation) or any(isinstance(item, SecretStr) for item in items):
        return ""
    shown = [value_wording_maker(item) for item in items]
    return f"[{','.join(sorted(shown) if isinstance(default, (set, frozenset)) else shown)}]"


def _class_wording(cls: type, *, short: bool, inner_wording: Callable[[object], str]) -> str:
    """A class the table doesn't word: by its own words, a secret, a `TypeModel` or a `Transform` by what is typed."""
    if (words := words_of(cls)) is not None:
        return words[0 if short else 1]                         # its own wording (`Worded`)
    if is_secret(cls):
        return _TYPE_WORDS[SecretStr][0 if short else 1]
    if is_type_model(cls):
        base = typemodel_base(cls)
        return f"{cls.__name__}[{inner_wording(base)}]" if base is not None else cls.__name__
    if is_transform(cls):
        taken = transform_input(cls)
        return f"{cls.__name__}[{inner_wording(taken)}]" if taken is not None else cls.__name__
    return cls.__name__


def choice_values(annotation: object) -> tuple[str, ...]:
    """
    The values of a choice as they are typed, in order: a `Literal`'s, an `Enum`'s (as `value_wording_maker` words
    a member), through a type alias and `Annotated`, across a union, once each (`Literal[...] | None`, two literals), and a
    collection's items' (`list[Region]`, worded by its items). Empty for anything else.
    """
    if isinstance(annotation, TypeAliasType):
        return choice_values(annotation.__value__)
    origin = get_origin(annotation)
    if origin is Annotated:
        return choice_values(get_args(annotation)[0])
    if origin in _COLLECTIONS:
        items = get_args(annotation)
        return choice_values(items[0]) if items else ()
    if origin is Literal:
        return tuple(dict.fromkeys(str(value) for value in get_args(annotation)))
    if isinstance(annotation, EnumType):
        return tuple(dict.fromkeys(value_wording_maker(member) for member in annotation))
    if origin in (Union, UnionType):
        return tuple(dict.fromkeys(value for member in get_args(annotation) for value in choice_values(member)))
    return ()


#* A choice of up to this many values is shown whole, everywhere; a longer one is cut (`cut_choices`).
CHOICES_SHOWN: Final = 6
#* The first values a cut choice keeps without a width (an error: it goes to logs too, where there is no width), and
#* the fewest a width ever leaves.
_FIRST_WITHOUT_WIDTH: Final = 5
_FIRST_AT_LEAST: Final = 2
#* What stands for the values a cut leaves out.
_LEFT_OUT: Final = "..."


def cut_choices(values: Sequence[str], *, join: str, width: int | None = None) -> str:
    """
    A choice's values joined, cut when there are more than six: the first values, `...`, then the last
    (`region-00 | region-01 | ... | region-39`). With a width (the help's rows, the usage lines, laid out to the
    terminal), as many first values as it leaves, two at least, and every value when they all fit; without one (an
    error's sentence, a fix line's placeholder), the first five.

    Args:
        values (Sequence[str]): The values, as typed, in order.
        join (str): What goes between them: `|` in the usage line and a placeholder, ` | ` elsewhere.
        width (int | None): The columns the values may take; `None` for the fixed count.
    """
    from rich.cells import cell_len                     # a wide character takes two columns

    whole = join.join(values)
    if len(values) <= CHOICES_SHOWN or (width is not None and cell_len(whole) <= width):
        return whole

    def cut(first: int) -> str:
        return join.join((*values[:first], _LEFT_OUT, values[-1]))

    if width is None:
        return cut(_FIRST_WITHOUT_WIDTH)
    first = _FIRST_AT_LEAST
    #* One value more while it fits; a cut always leaves one out (every value fitting was said above).
    while first + 2 < len(values) and cell_len(cut(first + 1)) <= width:
        first += 1
    return cut(first)


#* A long choice in a display laid out to the width, marked until the width is known (`fit_choices`): its join, then
#* its values, between characters of Unicode's private use, never in a display's own text (as `KEPT_SPACE`).
_OPEN: Final = "\ue001"
_BETWEEN: Final = "\ue002"
_CLOSE: Final = "\ue003"
_MARKED: Final = re.compile(f"{_OPEN}([^{_BETWEEN}]*){_BETWEEN}([^{_CLOSE}]*){_CLOSE}")
#* A word of a line as rich wraps it: never split inside a `<...>` (`style_line` keeps its spaces) nor a marked choice.
_ANY_MARKED: Final = f"{_OPEN}[^{_CLOSE}]*{_CLOSE}"
_WORD: Final = re.compile(f"(?:<(?:{_ANY_MARKED}|[^<>])*>|{_ANY_MARKED}|[^ ])+")


def _marked(values: list[str], join: str) -> str:
    """A choice to be cut once the width is known (`fit_choices`); one short enough to be shown whole, joined."""
    if len(values) <= CHOICES_SHOWN:
        return join.join(values)
    return f"{_OPEN}{join}{_BETWEEN}{_BETWEEN.join(values)}{_CLOSE}"


def fit_choices(text: str, width: int) -> str:
    """
    Text of a display with each long choice in it (marked by `type_wording(..., fitted = True)`) cut to fit the width
    beside the rest of the text (`cut_choices`); text with none as it is.

    Args:
        text (str): A row's wording, a word of the usage line.
        width (int): The columns the whole text may take.
    """
    found = _MARKED.findall(text)
    if not found:
        return text
    from rich.cells import cell_len

    #* What the choices leave of the width is shared between them (a row's wording holds one: a union is one list).
    room = (width - cell_len(_MARKED.sub("", text))) // len(found)
    return _MARKED.sub(
        lambda match: cut_choices(match.group(2).split(_BETWEEN), join = match.group(1), width = room),
        text,
        )


def fit_words(line: str, width: int) -> str:
    """
    A line of what can be typed (the usage line) with each long choice in it cut to fit the width (`fit_choices`),
    laid out as rich wraps it, between its words: a choice is cut to what is left of the line it lands on, or to a
    line of its own when its fewest values don't fit there.

    Args:
        line (str): The line, its words one space apart.
        width (int): The columns of a line.
    """
    from rich.cells import cell_len

    fitted: list[str] = []
    column = 0
    for word in _WORD.findall(line):
        left = width - column - (1 if column else 0)
        fewest = fit_choices(word, 0)
        word = fit_choices(word, left if cell_len(fewest) <= left else width)
        column = column + (1 if column else 0) + cell_len(word) if cell_len(word) <= left else cell_len(word)
        fitted.append(word)
    return " ".join(fitted)


#* The collections a flag gathers into: worded by their items.
_COLLECTIONS: Final[tuple[type, ...]] = (list, set, frozenset, tuple)
#* kremy's table of types as the user meets them: (the usage line's, the rows').
_TYPE_WORDS: Final[dict[object, tuple[str, str]]] = {
    str: ("text", "text"),
    int: ("int", "int"),
    float: ("number", "number"),
    bool: ("True|False|yes|no", "True | False | yes | no"),       # both ways it is typed
    Path: ("path", "a path"),
    Port: ("port", "a port (1-65535)"),
    timedelta: ("duration", "a duration (30s, 5m, 1h30m)"),
    date: ("date", "a date (2026-10-17)"),
    datetime: ("datetime", "a date and time (2026-10-17T09:30)"),
    SecretStr: ("secret", "secret text"),
    }


def default_wording(annotation: object, default: object) -> str:
    """
    A default as the user would type it (`5m`, never `timedelta(seconds=300)`), or empty when there is nothing to
    show (no default, `None`, a secret).
    """
    return "" if is_secret(annotation) else value_wording_maker(default)
