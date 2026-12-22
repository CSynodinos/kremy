"""
A type and a default as the user meets them (`a duration (30s, 5m, 1h30m)`, `5m`): kremy's table for the common
types, the values of a choice (a long one cut: `region-00 | region-01 | ... | region-39`), a named `Annotated` type
by its name.
"""
from .._drawing import cut_choices, mark_long_choice
from .._spec import (
    COLLECTIONS,
    UNANNOTATED,
    Node,
    bracket_shape,
    dict_types,
    is_abstract_collection,
    is_secret,
    is_transform,
    is_type_model,
    transform_input,
    typemodel_base,
    union_members,
    unwrapped,
    without_alias,
    )
from .._values.text_transform import Words, words_of
from .._values.as_typed import value_as_typed
from typing import Annotated, Any, Final, Literal, cast, get_args, get_origin
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from enum import EnumType
from pathlib import Path
from enforced.data_types import Port, SecretStr
import enforced.data_types
import inspect
import sys


__all__ = [
    "Aliases",
    "bracketed_default",
    "bracketed_wording",
    "choice_values",
    "default_wording",
    "named_aliases",
    "type_wording",
    ]


#* Named Annotated types the help can call by their name, as (name, the Annotated object), in the order looked up.
type Aliases = tuple[tuple[str, object], ...]


def named_aliases(node: Node) -> Aliases:
    """
    The names an `Annotated` type of the command may go by (`PositiveInt`, an app's `Count = Annotated[int, ...]`):
    an `Annotated` object doesn't hold its name, so it is looked up in the command's own module first (and the
    modules of the classes along its path), then in `enforced.data_types`. A private name is never one.
    """
    target = node.target
    scopes = [
        _module_names(target) if isinstance(target, type) else getattr(inspect.unwrap(target), "__globals__", {}),
        *(_module_names(layer.cls) for layer in node.layers),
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


def type_wording(
    annotation: object,
    *,
    short: bool = False,
    aliases: Aliases = (),
    mark_long_choices: bool = False,
    ) -> str:
    """
    A type as the user meets it: kremy's table for the common ones (`text`, `a duration (30s, 5m, 1h30m)`), the
    values of a `Literal` or an `Enum` (`json | toml`, a long one cut: `cut_choices`), and for a type with a check its
    name and what is typed (`PositiveInt[int]`, `Email[text]`); any other class by its name, anything else `value`.

    Args:
        annotation (object): The annotation, or `UNANNOTATED`.
        short (bool): The usage line's form: one word where the table's is long (`duration`), values joined by `|`
            alone.
        aliases (Aliases): The names an `Annotated` type may go by (`named_aliases`).
        mark_long_choices (bool): For a display laid out to the width (the help's rows, the usage lines): a long choice
            comes back marked, to be cut once the width is known (`fit_choices`). Otherwise it is cut to the fixed count
            (an error's sentence, a fix line's placeholder).
    """
    def inner_wording(inner: object) -> str:
        return type_wording(inner, short = short, aliases = aliases, mark_long_choices = mark_long_choices)

    join = "|" if short else " | "

    def joined(values: list[str]) -> str:
        return mark_long_choice(values, join) if mark_long_choices else cut_choices(values, join = join)

    if annotation is UNANNOTATED or annotation is Any:
        return "text"
    if (named := without_alias(annotation)) is not annotation:
        if get_origin(named) is Annotated and not any(isinstance(item, Words) for item in get_args(named)[1:]):
            alias = get_origin(annotation) or annotation            # a type with a check: by the name given to it
            return f"{getattr(alias, '__name__')}[{inner_wording(get_args(named)[0])}]"
        return inner_wording(named)
    origin = get_origin(annotation)
    if origin is Annotated:
        if (words := next((item for item in get_args(annotation)[1:] if isinstance(item, Words)), None)) is not None:
            return words[0 if short else 1]                     # its own wording, written in its metadata
        #* By identity first: the alias the app wrote; an equal one (the same type and checks) after.
        name = next((name for name, value in aliases if value is annotation), None)
        name = name or next((name for name, value in aliases if value == annotation), None)
        inner = inner_wording(get_args(annotation)[0])
        return f"{name}[{inner}]" if name else inner
    if members := union_members(annotation):
        #* One list across the union: a choice's values are its words (`Literal[...] | None`, two literals).
        words = [
            word
            for member in members
            for word in (choice_values(member) or (inner_wording(member),))
            ]
        return joined(list(dict.fromkeys(words)))               # once each, in order
    if origin is Literal or isinstance(annotation, EnumType):
        return joined(list(choice_values(annotation)))
    if origin is dict or annotation is dict:
        #* A dict flag is typed as pairs: KEY=VALUE for text, else the value's own wording (KEY=int).
        value = inner_wording(dict_types(annotation)[1])
        return f"KEY={'VALUE' if value == 'text' else value}"
    if (origin or annotation) in COLLECTIONS or is_abstract_collection(origin or annotation):
        items = get_args(annotation)
        return inner_wording(items[0] if items else str)        # a bare one's items are text
    if annotation in _TYPE_WORDS:
        return _TYPE_WORDS[annotation][0 if short else 1]
    if isinstance(annotation, type):
        return _class_wording(annotation, short = short, inner_wording = inner_wording)
    #* Something that is no class (a generic alias kremy doesn't know): never its repr.
    return "value"


def bracketed_wording(annotation: object, *, aliases: Aliases = (), mark_long_choices: bool = False) -> str:
    """
    A positional typed in brackets as the user types it: its items' types in the usage line's words, `[text,...]`
    for several of one type (`[int,...]`, `[eu|us,...]`), each item's for a fixed-length tuple (`[int,text]`).

    Args:
        annotation (object): The positional's annotation (`bracket_shape` reads it as a collection).
        aliases (Aliases): The names an `Annotated` type may go by (`named_aliases`).
        mark_long_choices (bool): As for `type_wording`: a long choice marked, to be cut to the width.
    """
    shape = bracket_shape(annotation)
    assert shape is not None, "only a positional typed in brackets is worded so"
    words = [
        type_wording(item, short = True, aliases = aliases, mark_long_choices = mark_long_choices)
        for item in shape.items
        ]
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
    shown = [value_as_typed(item) for item in items]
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
    The values of a choice as they are typed, in order: a `Literal`'s, an `Enum`'s (as `value_as_typed` words
    a member), through a type alias and `Annotated`, across a union, once each (`Literal[...] | None`, two literals), and a
    collection's items' (`list[Region]`, worded by its items). Empty for anything else.
    """
    annotation = unwrapped(annotation)
    origin = get_origin(annotation)
    if origin in COLLECTIONS or is_abstract_collection(origin):
        items = get_args(annotation)
        return choice_values(items[0]) if items else ()
    if origin is Literal:
        return tuple(dict.fromkeys(str(value) for value in get_args(annotation)))
    if isinstance(annotation, EnumType):
        return tuple(dict.fromkeys(value_as_typed(member) for member in annotation))
    return tuple(dict.fromkeys(value for member in union_members(annotation) for value in choice_values(member)))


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
    return "" if is_secret(annotation) else value_as_typed(default)
