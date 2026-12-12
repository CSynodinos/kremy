"""
A type and a default as the user meets them (`a duration (30s, 5m, 1h30m)`, `5m`): kremy's table for the common
types, the values of a choice, a named `Annotated` type by its name.
"""
from .._spec import UNANNOTATED, Node, dict_types, is_transform, is_type_model, transform_input, typemodel_base
from .._values.text_transform import Words, words_of
from .._values.bind import is_secret
from .._printing.wording import value_wording_maker
from typing import Annotated, Any, Final, Literal, TypeAliasType, Union, get_args, get_origin
from collections.abc import Callable
from datetime import date, datetime, timedelta
from enum import EnumType
from pathlib import Path
from types import UnionType
from enforced.data_types import Port, SecretStr
import enforced.data_types
import inspect
import sys


__all__ = [
    "Aliases",
    "default_wording",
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


def type_wording(annotation: object, *, short: bool = False, aliases: Aliases = ()) -> str:
    """
    A type as the user meets it: kremy's table for the common ones (`text`, `a duration (30s, 5m, 1h30m)`), the
    values of a `Literal` or an `Enum` (`json | toml`), and for a type with a check its name and what is typed
    (`PositiveInt[int]`, `Email[text]`); any other class by its name, anything else `value`.

    Args:
        annotation (object): The annotation, or `UNANNOTATED`.
        short (bool): The usage line's form: one word where the table's is long (`duration`), values joined by `|`
            alone.
        aliases (Aliases): The names an `Annotated` type may go by (`named_aliases`).
    """
    def inner_wording(inner: object) -> str:
        return type_wording(inner, short = short, aliases = aliases)

    join = "|" if short else " | "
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
        words = [inner_wording(member) for member in get_args(annotation) if member is not type(None)]
        return join.join(dict.fromkeys(words))                   # once each, in order
    if origin is Literal:
        return join.join(str(value) for value in get_args(annotation))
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


def _class_wording(cls: type, *, short: bool, inner_wording: Callable[[object], str]) -> str:
    """A class the table doesn't word: an `Enum`'s values, a secret, a `TypeModel` or a `Transform` by what is typed."""
    if isinstance(cls, EnumType):
        return ("|" if short else " | ").join(value_wording_maker(member) for member in cls)
    if is_secret(cls):
        return _TYPE_WORDS[SecretStr][0 if short else 1]
    if (words := words_of(cls)) is not None:
        return words[0 if short else 1]                         # its own wording (`Worded`)
    if is_type_model(cls):
        base = typemodel_base(cls)
        return f"{cls.__name__}[{inner_wording(base)}]" if base is not None else cls.__name__
    if is_transform(cls):
        taken = transform_input(cls)
        return f"{cls.__name__}[{inner_wording(taken)}]" if taken is not None else cls.__name__
    return cls.__name__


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
    if is_secret(annotation) or isinstance(default, SecretStr):
        return ""
    return value_wording_maker(default)
