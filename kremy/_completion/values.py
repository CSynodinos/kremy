"""
What is offered for a value, by its type: the words of a choice (a `Literal`, an `Enum`, as the help lists them), the
shell's listing of files or folders for a path, nothing for a switch or a `dict`, and the shell's own files for any
other type (its default, never a guess). Nothing imported to compare with: the standard library's classes and kremy's
path types are told by name (`is_one_of`).
"""
from .._spec import (
    COLLECTIONS,
    UNANNOTATED,
    is_abstract_collection,
    is_mapping,
    is_one_of,
    is_transform,
    transform_input,
    union_members,
    unwrapped,
    )
from enum import Enum, EnumType
from typing import Any, Final, Literal, NamedTuple, cast, get_args, get_origin


__all__ = [
    "Values",
    "enum_words",
    "values_of",
    ]


class Values(NamedTuple):
    """
    What a value is completed with: the words of a choice, in order, and the shell's own listing (`file`, `dir`), or
    none (`""`).
    """
    words: tuple[str, ...] = ()
    listing: Literal["", "file", "dir"] = ""


#* The shell's default: its own listing of files, for a type kremy has no words for.
_FILES: Final = Values(listing = "file")
#* Nothing: a switch takes no value, and a dict's KEY=VALUE has no words to offer.
_NOTHING: Final = Values()
#* kremy's folder types (`kremy.models`), and every path, by the names along a class's MRO.
_DIRS: Final = (("kremy", "Dir"), ("kremy", "ExistingDir"))
_PATHS: Final = (("pathlib", "PurePath"), ("os", "PathLike"))


def values_of(annotation: object) -> Values:
    """
    What a value of this annotation is completed with: past its wrappers (an alias, `Annotated`), a collection by its
    items, a union by each of its members (the choices' words joined once each, `None` left out), a `Transform` by
    what it takes.

    Args:
        annotation (object): A flag's or a positional's annotation, or `UNANNOTATED`.
    """
    annotation = unwrapped(annotation)
    if annotation is UNANNOTATED or annotation is Any or annotation is object:
        return _FILES
    origin = get_origin(annotation)
    if origin is Literal:
        return Values(words = tuple(dict.fromkeys(str(value) for value in get_args(annotation))))
    if members := union_members(annotation):
        return _union_values(members)
    if origin is not None:
        return _generic_values(origin, get_args(annotation))
    if not isinstance(annotation, type):
        return _FILES                                   # something kremy doesn't know: the shell's default
    return _class_values(annotation)


def _union_values(members: tuple[object, ...]) -> Values:
    """A union's values: every member's words once each, in order, and the first listing a member asks for."""
    found = [values_of(member) for member in members]
    words = tuple(dict.fromkeys(word for values in found for word in values.words))
    listed = [values for values in found if values.listing]
    return Values(words = words, listing = listed[0].listing if listed else "")


def _generic_values(origin: object, args: tuple[object, ...]) -> Values:
    """A generic's values: a mapping's none, a collection's its items', any other its class's."""
    if is_mapping(origin):
        return _NOTHING
    if any(origin is collection for collection in COLLECTIONS) or is_abstract_collection(origin):
        items = [item for item in args if item is not Ellipsis]
        return values_of(items[0]) if items else _FILES
    return _class_values(origin) if isinstance(origin, type) else _FILES


def _class_values(cls: type) -> Values:
    """A class's values: an `Enum`'s words, a path's listing, a `Transform`'s by what it takes, else the files."""
    if cls is bool or is_mapping(cls):
        return _NOTHING
    if isinstance(cls, EnumType):
        return Values(words = enum_words(cast("type[Enum]", cls)))
    if is_one_of(cls, (), _DIRS):
        return Values(listing = "dir")
    if is_one_of(cls, (), _PATHS):
        return _FILES
    if is_transform(cls):
        taken = transform_input(cls)
        return values_of(taken) if taken is not None else _FILES
    return _FILES


def enum_words(enum: type[Enum]) -> tuple[str, ...]:
    """
    An `Enum`'s members as they are typed, once each, in order: each member by its value's text, the words the help
    lists (`value_wording_maker`'s), the common values worded here so a request loads none of the help's modules.
    """
    return tuple(dict.fromkeys(_member_word(member) for member in enum))


def _member_word(member: Enum) -> str:
    """A member as it is typed: its value's text; for a value other than text, a number or bytes, the help's own."""
    value: object = member.value
    while isinstance(value, Enum):
        value = value.value
    if value is None or isinstance(value, str) and value == "":
        return ""
    match value:
        case bool():
            return str(value)
        case str():
            return str.__str__(value)
        case int():
            return int.__repr__(value)
        case float():
            return float.__repr__(value)
        case bytes():
            return value.decode("utf-8", errors = "backslashreplace")
        case _:
            #* A duration, a date, a path, a collection: the help's wording, whose module loads only for such an Enum.
            from .._printing.result_lines import value_wording_maker
            return value_wording_maker(member)
