"""
An annotation read past what it is wrapped in: a type alias (`type Tags = list[str]`), a generic one (`Many[int]`), a
`NewType`, `Annotated` and `| None`. Every question about an annotation (`annotation_kinds`, the help, completion, what
a command returns) asks here first, so that none of them forgets a wrapper.
"""
from typing import (
    Annotated,
    Any,
    Final,
    Literal,
    NewType,
    TypeAliasType,
    TypeVarTuple,
    Union,
    cast,
    get_args,
    get_origin,
    get_type_hints,
    )
from types import UnionType, get_original_bases
from collections.abc import Iterable, Iterator, Mapping
from enforced import Transform, TypeModel


__all__ = [
    "COLLECTIONS",
    "classes_in",
    "is_abstract_collection",
    "is_mapping",
    "is_secret",
    "is_transform",
    "is_type_model",
    "literal_values",
    "metadata_in",
    "recursive_alias",
    "union_members",
    "unwrapped",
    "without_alias",
    ]


#* TypeModel as a class to test against: enforced types the name as the model's type variable.
_TYPE_MODEL: Final = cast(type, TypeModel)


def is_type_model(cls: type) -> bool:
    """Whether a class is a `TypeModel` (`Email`, `Port`, an app's own)."""
    return issubclass(cls, _TYPE_MODEL)


def is_transform(cls: type) -> bool:
    """Whether a class is a `Transform`."""
    return issubclass(cls, Transform)


#* The collections that hold several values of one type, each typed as one word (or one item in brackets), and printed
#* one a line.
COLLECTIONS: Final[tuple[type, ...]] = (list, set, frozenset, tuple)


def is_abstract_collection(cls: object) -> bool:
    """Whether a class, or a generic's origin, is one of `collections.abc`'s (`Sequence`, `Iterator`, `Mapping`)."""
    return isinstance(cls, type) and issubclass(cls, Iterable) and cls.__module__ == "collections.abc"


def is_mapping(annotation: object) -> bool:
    """Whether an annotation is a mapping: a `dict`, or any other (`Mapping`, `defaultdict`, `OrderedDict`)."""
    inner = unwrapped(annotation)
    cls = get_origin(inner) or inner
    return isinstance(cls, type) and issubclass(cls, Mapping)


def without_alias(annotation: object) -> object:
    """
    What a name given to a type stands for, however many deep: a type alias's value (a generic one's with its arguments
    in place), a `NewType`'s base. Anything else as it is, and an alias that only names itself.
    """
    seen: set[object] = set()
    while True:
        alias = get_origin(annotation) or annotation
        if isinstance(alias, TypeAliasType):
            if alias in seen:
                return annotation
            seen.add(alias)
            annotation = _alias_value(alias, get_args(annotation))
        elif isinstance(annotation, NewType):
            annotation = annotation.__supertype__
        else:
            return annotation


def _alias_value(alias: TypeAliasType, args: tuple[object, ...]) -> object:
    """A type alias's value, a generic one's (`type Many[T] = list[T]`) with the arguments it is given."""
    value: Any = alias.__value__
    if not args:
        return value
    given = _arguments_given(alias.__type_params__, args)
    if value in given:
        return given[value]
    #* By name, never by place: `type Pairs[K, V] = dict[V, K]` holds its parameters in another order.
    parameters: tuple[Any, ...] = getattr(value, "__parameters__", ())
    if not parameters:
        return value
    filled: list[object] = []
    for parameter in parameters:
        #* Those of a `*Ts` are given one by one, as Python takes them.
        filled += given[parameter] if isinstance(parameter, TypeVarTuple) else (given.get(parameter, parameter),)
    try:
        return value[tuple(filled)]
    except TypeError:
        return value                                    # a parameter no plain type stands for (`**P`)


def _arguments_given(parameters: tuple[Any, ...], args: tuple[Any, ...]) -> dict[Any, Any]:
    """Each parameter of an alias with its argument, a `*Ts` with all those between its neighbours', in a tuple."""
    many = next((index for index, parameter in enumerate(parameters) if isinstance(parameter, TypeVarTuple)), None)
    if many is None:
        return dict(zip(parameters, args))
    end = len(args) - (len(parameters) - many - 1)
    return dict(zip(parameters, (*args[:many], args[many:end], *args[end:])))


def union_members(annotation: object) -> tuple[object, ...]:
    """A union's members but `None` (`int | str | None`: `int` and `str`); none for anything else."""
    if get_origin(annotation) not in (Union, UnionType):
        return ()
    return tuple(member for member in get_args(annotation) if member is not type(None))


def unwrapped(annotation: object) -> object:
    """
    An annotation past its names (`without_alias`), its `Annotated` and its `| None`: what a value is read as. A union
    of several types stays one.
    """
    aliases: set[object] = set()
    while True:
        alias = get_origin(annotation) or annotation
        if isinstance(alias, TypeAliasType):
            if alias in aliases:
                return annotation                       # `type A = A | None`: nothing under it
            aliases.add(alias)
            annotation = without_alias(annotation)
        elif isinstance(annotation, NewType):
            annotation = without_alias(annotation)
        elif alias is Annotated:
            annotation = get_args(annotation)[0]
        elif len(members := union_members(annotation)) == 1:
            annotation = members[0]
        else:
            return annotation


def _parts(annotation: object) -> tuple[object, ...]:
    """
    What an annotation is made of, one step in: an alias's value (then a generic one's arguments), what `Annotated`
    wraps, a union's members, a generic's class then its arguments. None for a class or a `Literal`.
    """
    origin = get_origin(annotation)
    if isinstance(annotation, TypeAliasType):
        return (annotation.__value__,)
    if isinstance(annotation, NewType):
        return (annotation.__supertype__,)
    if origin is Annotated:
        return get_args(annotation)[:1]
    if origin is None or origin is Literal or origin is annotation:     # a bare Generic is its own origin
        return ()
    return get_args(annotation) if origin in (Union, UnionType) else (origin, *get_args(annotation))


def _every_part(annotation: object) -> Iterator[object]:
    """
    An annotation and everything it is made of, in the order written, through every wrapper, a union and a generic's
    arguments. An alias that names itself (`type Json = dict[str, Json] | str`) is read once.
    """
    aliases: set[object] = set()
    left = [annotation]
    while left:
        part = left.pop()
        if isinstance(part, TypeAliasType):
            if part in aliases:
                continue
            aliases.add(part)
        yield part
        left.extend(reversed(_parts(part)))


def classes_in(annotation: object) -> Iterator[type]:
    """Every class an annotation names, in the order written, through every wrapper."""
    return (part for part in _every_part(annotation) if isinstance(part, type) and get_origin(part) is None)


def literal_values(annotation: object) -> tuple[object, ...]:
    """Every value of the `Literal`s an annotation holds, in the order written, through every wrapper."""
    return tuple(value for part in _every_part(annotation) if get_origin(part) is Literal for value in get_args(part))


def metadata_in(annotation: object) -> tuple[object, ...]:
    """What every `Annotated` in an annotation holds beside its type, the outermost first, through every wrapper."""
    return tuple(
        item for part in _every_part(annotation) if get_origin(part) is Annotated for item in get_args(part)[1:]
        )


def recursive_alias(annotation: object, _within: tuple[object, ...] = ()) -> str | None:
    """The first alias an annotation holds that names itself (`type Tree = list[Tree] | str`), or `None`."""
    if isinstance(annotation, TypeAliasType):
        if annotation in _within:
            return annotation.__name__
        _within = (*_within, annotation)
    return next((name for part in _parts(annotation) if (name := recursive_alias(part, _within)) is not None), None)


def is_secret(annotation: object) -> bool:
    """
    Whether an annotation is, or holds, a `SecretStr`: what is typed for it is then never shown. Looked for through
    every wrapper, in a union, in a collection's items, and in what a `Transform` or a `TypeModel` takes and makes (a
    `TextTransform[SecretStr]`, a `JsonIn` of a dict of them, of a `TypedDict` or a dataclass with such a field).
    """
    read: set[type] = set()
    left = [annotation]
    while left:
        for cls in classes_in(left.pop()):
            if cls in read:
                continue
            read.add(cls)
            #* By its name, not imported: `enforced.data_types` loads with the values, not with every app.
            if any(base.__qualname__ == "SecretStr" and base.__module__ == "enforced.data_types" for base in cls.__mro__):
                return True
            left.extend(_held_types(cls))
    return False


def _held_types(cls: type) -> list[object]:
    """What a class is made of, as annotations: a `Transform`'s or a `TypeModel`'s types, a record's fields."""
    if is_transform(cls) or is_type_model(cls):
        return [arg for klass in cls.__mro__ for base in get_original_bases(klass) for arg in get_args(base)]
    if not any(hasattr(cls, mark) for mark in ("__dataclass_fields__", "__total__", "_fields")):
        return []
    try:
        return list(get_type_hints(cls, include_extras = True).values())
    except Exception:                                   # a name not found: nothing can be read of its fields
        return []
