"""
What an annotation is to a command line: a switch, a list or a dict flag, a value, a positional typed in brackets
(`bracketed`); whether text is read as it (`unreadable_type`), and what is typed for a `TypeModel` or a `Transform`.
"""
from .layers import UNANNOTATED, FlagKind
from typing import Annotated, Any, Final, Literal, NamedTuple, TypeAliasType, Union, cast, get_args, get_origin
from types import UnionType, get_original_bases
from enum import Enum
from collections.abc import Iterable, Mapping
from enforced import Transform, TypeModel
import inspect


__all__ = [
    "Bracketed",
    "bracketed",
    "bracketed_annotation",
    "bracketed_parts",
    "dict_types",
    "fixed_tuple",
    "flag_kind",
    "how_bool_appears",
    "is_dict",
    "is_mapping",
    "is_plain_switch",
    "is_repeated",
    "is_transform",
    "is_type_model",
    "is_one_of",
    "reads_from_text",
    "reads_as_int",
    "the_mapping",
    "transform_input",
    "typemodel_base",
    "unreadable_type",
    ]


#* TypeModel as a class to test against: enforced types the name as the model's type variable.
_TYPE_MODEL: Final = cast(type, TypeModel)


def is_type_model(cls: type) -> bool:
    """Whether a class is a `TypeModel` (`Email`, `Port`, an app's own)."""
    return issubclass(cls, _TYPE_MODEL)


def is_transform(cls: type) -> bool:
    """Whether a class is a `Transform`."""
    return issubclass(cls, Transform)


def typemodel_base(model: type) -> type | None:
    """
    The builtin a `TypeModel` is made from, what the user types (`str` for `Email`, `int` for `Port`): the first class
    of its MRO that is no `TypeModel` and no part of `typing`.
    """
    return next(
        (
            base for base in model.__mro__
            if not is_type_model(base) and base.__module__ != "typing" and base is not object
            ),
        None,
        )


def reads_as_int(annotation: object) -> bool:
    """
    Whether a command line types an annotation as an integer: `int`, a `TypeModel` made from it (`Port`), an
    `Annotated` or alias over one (`PositiveInt`), or one of them or `None` in a union (`int | None`). A `bool`, an
    `IntEnum` and a union of two types that aren't `None` don't.
    """
    if isinstance(annotation, TypeAliasType):
        return reads_as_int(annotation.__value__)
    origin = get_origin(annotation)
    if origin is Annotated:
        return reads_as_int(get_args(annotation)[0])
    if origin in (Union, UnionType):
        members = [member for member in get_args(annotation) if member is not type(None)]
        return len(members) == 1 and reads_as_int(members[0])
    if annotation is int:
        return True
    if isinstance(annotation, type) and is_type_model(annotation):
        made_from = typemodel_base(annotation)
        return made_from is not None and reads_as_int(made_from)
    return False


def transform_input(transform: type) -> object | None:
    """What a `Transform[In, Out]` takes, what the user types (`int` for `Seconds(Transform[int, int])`)."""
    for klass in transform.__mro__:
        for base in get_original_bases(klass):
            if get_origin(base) is Transform and get_args(base):
                return get_args(base)[0]
    return None


def unreadable_type(annotation: object) -> object | None:
    """
    The part of an annotation no text can be read as, or `None` when a command line can type it.

    Read from text: `reads_from_text`, an `Enum`, a `Literal`, no annotation, `Any` or `object` (the text as it
    is), a `TypeModel` by what it is made from, a `Transform` by what it takes; through `Annotated` and a type alias;
    a collection by its items; a union when any member but `None` is. Any other class is refused (`dict`, an app's
    own class).
    """
    if annotation is UNANNOTATED or annotation is Any or annotation is object or annotation is type(None):
        return None                                     # object takes any value, text included, as Any does
    if isinstance(annotation, TypeAliasType):
        return unreadable_type(annotation.__value__)
    origin = get_origin(annotation)
    if origin is Annotated:
        return unreadable_type(get_args(annotation)[0])
    if origin is Literal:
        return None
    if origin in (Union, UnionType):
        members = [member for member in get_args(annotation) if member is not type(None)]
        found = [unreadable_type(member) for member in members]
        return None if any(item is None for item in found) else (found[0] if found else None)
    if origin in _REPEATED or _is_abstract_collection(origin):
        #* A list or a set, or an abstract one (Sequence[str], Iterable[Path]): read by its items, each one word.
        items = [item for item in get_args(annotation) if item is not Ellipsis]
        return next((found for item in items if (found := unreadable_type(item)) is not None), None)
    if origin is not None:
        #* Another generic (dict[str, str], a class's own generic): read as its class.
        return unreadable_type(origin) and annotation
    if not isinstance(annotation, type):
        return None                                     # something kremy doesn't know: left to enforced
    if _is_read_from_text(annotation) or _is_abstract_collection(annotation):
        return None                                     # an abstract collection: its items text
    if is_transform(annotation):
        taken = transform_input(annotation)
        return None if taken is None or unreadable_type(taken) is None else annotation
    if is_type_model(annotation):
        made_from = typemodel_base(annotation)
        return None if made_from is None or unreadable_type(made_from) is None else annotation
    return annotation


def _is_read_from_text(cls: type) -> bool:
    """Whether text is read as a class: one of `READABLE_FROM_TEXT`, an `Enum`, or a bare collection (of text)."""
    return cls in _REPEATED or reads_from_text(cls) or issubclass(cls, Enum)


def _is_abstract_collection(cls: object) -> bool:
    """Whether a class is one of `collections.abc`'s collections (`Sequence`, `Iterable`, ...)."""
    return isinstance(cls, type) and issubclass(cls, Iterable) and cls.__module__ == "collections.abc"


#* What enforced reads from text (its coercions from str); an Enum member is read by its value's. The standard
#* library's classes are named by their module, not imported: see `is_one_of`.
_BUILTINS_READ_FROM_TEXT: Final[tuple[type, ...]] = (str, int, float, complex, bytes)
_STDLIB_READ_FROM_TEXT: Final = (
    ("decimal", "Decimal"),
    ("fractions", "Fraction"),
    ("uuid", "UUID"),
    ("pathlib", "PurePath"),
    ("datetime", "date"),
    ("datetime", "datetime"),
    ("datetime", "time"),
    ("datetime", "timedelta"),
    )


def is_one_of(cls: type, builtins: tuple[type, ...], named: Iterable[tuple[str, str]]) -> bool:
    """
    Whether a class is one of these builtins, or one of the classes named `(module, name)`, or made from one: those
    are told by the names along its MRO (the module's top package: `PurePath` is `pathlib._local`'s from 3.13), so
    nothing is imported to find that a flag is none of them (a command line without a `UUID` never loads `uuid`), and
    a class is found even when its module is no longer in `sys.modules`.
    """
    if issubclass(cls, builtins):
        return True
    wanted = set(named)
    return any((klass.__module__.partition(".")[0], klass.__qualname__) in wanted for klass in cls.__mro__)


def reads_from_text(cls: type) -> bool:
    """
    Whether enforced reads a class from text: `str`, the numbers, `bytes`, and the standard library's `Decimal`,
    `Fraction`, `UUID`, `PurePath` and the `datetime` classes, or one made from them (`is_one_of`).
    """
    return is_one_of(cls, _BUILTINS_READ_FROM_TEXT, _STDLIB_READ_FROM_TEXT)


def is_plain_switch(parameter: inspect.Parameter, annotation: object) -> bool:
    """
    Whether a plain parameter (neither before `/` nor after `*`) is a flag: with `bool` in its annotation and a
    default it can only be a switch (`verbose: bool = False`), and is checked as one.
    """
    return (
        parameter.kind is parameter.POSITIONAL_OR_KEYWORD
        and parameter.default is not parameter.empty
        and how_bool_appears(annotation) is not None
        )


def how_bool_appears(annotation: object) -> Literal["bool", "annotated", "union"] | None:
    """How `bool` appears in an annotation: exactly, inside `Annotated`, in a union; `None` when it doesn't."""
    if annotation is bool:
        return "bool"
    stripped = annotation
    while get_origin(stripped) is Annotated:
        stripped = get_args(stripped)[0]
    if stripped is bool:
        return "annotated"
    if get_origin(stripped) in (Union, UnionType) and any(how_bool_appears(member) for member in get_args(stripped)):
        return "union"
    return None


def flag_kind(annotation: object) -> FlagKind:
    """A switch for exactly `bool`, a dict for a `dict`, a list for a collection (`is_repeated`), else a value."""
    if annotation is bool:
        return "switch"
    if is_dict(the_mapping(annotation)):
        return "dict"
    return "list" if is_repeated(annotation) else "value"


def the_mapping(annotation: object) -> object:
    """An annotation without its `Annotated`, its alias and its `| None`: what a flag's value is read as."""
    while True:
        if isinstance(annotation, TypeAliasType):
            annotation = annotation.__value__
        elif get_origin(annotation) is Annotated:
            annotation = get_args(annotation)[0]
        elif get_origin(annotation) in (Union, UnionType):
            members = [member for member in get_args(annotation) if member is not type(None)]
            if len(members) != 1:
                return annotation
            annotation = members[0]
        else:
            return annotation


def is_dict(annotation: object) -> bool:
    """Whether an annotation, as `the_mapping` leaves it, is exactly `dict`, bare or with its types."""
    return annotation is dict or get_origin(annotation) is dict


def is_mapping(annotation: object) -> bool:
    """Whether a flag's value is read as a mapping: a `dict`, or any other (`Mapping`, `defaultdict`, `OrderedDict`)."""
    mapping = the_mapping(annotation)
    origin = get_origin(mapping) or mapping
    return isinstance(origin, type) and issubclass(origin, Mapping)


def dict_types(annotation: object) -> tuple[object, object]:
    """A `dict` flag's key and value types (`str` and `str` for a bare `dict`), as annotated."""
    args = get_args(the_mapping(annotation))
    return (args[0], args[1]) if len(args) == 2 else (str, str)


#* Several of one type: a repeated flag gathers into any of them.
_REPEATED: Final[tuple[type, ...]] = (list, set, frozenset, tuple)


def is_repeated(annotation: object) -> bool:
    """
    Whether a flag is repeated to gather several values: a list, set, frozenset or `tuple[X, ...]`, bare or of a type,
    or one of them `| None`, inside `Annotated` too. A fixed-length tuple is not (it is refused).
    """
    while get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    if isinstance(annotation, type) and annotation in _REPEATED:
        return True
    origin = get_origin(annotation)
    if origin is tuple:
        return fixed_tuple(annotation) is False
    if origin in _REPEATED:
        return True
    if origin in (Union, UnionType):
        members = [member for member in get_args(annotation) if member is not type(None)]
        return len(members) == 1 and len(get_args(annotation)) == 2 and is_repeated(members[0])
    return False


def fixed_tuple(annotation: object) -> bool:
    """
    Whether an annotation is, or holds, a fixed-length tuple (`tuple[int, str]`, `tuple[()]`), inside `Annotated` or
    a union too; `tuple[X, ...]` and a bare `tuple` are not.
    """
    while get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    origin = get_origin(annotation)
    if origin is tuple:
        items = get_args(annotation)
        return not (len(items) == 2 and items[1] is Ellipsis)
    if origin in (Union, UnionType):
        return any(fixed_tuple(member) for member in get_args(annotation))
    return False


class Bracketed(NamedTuple):
    """
    A positional typed as one word in brackets (`[a,b,c]`): what its items are gathered into, and their types.

    Args:
        collection (type): `list`, `set`, `frozenset` or `tuple`: what enforced reads the items into (an abstract
            collection as the class it is made of: `Sequence` as a list, `AbstractSet` as a set).
        items (tuple[object, ...]): Each item's type for a fixed-length tuple (none for `tuple[()]`), else the one
            type of every item (`str` for a bare collection, whose items are text).
        fixed (bool): A fixed-length tuple: exactly as many items as `items`.
    """
    collection: type
    items: tuple[object, ...]
    fixed: bool


def bracketed(annotation: object) -> Bracketed | None:
    """
    How a positional of this annotation is typed in brackets: a list, a set, a frozenset, a tuple (of any length), or
    an abstract collection a list or a set is (`Sequence`, `Iterable`, `Collection`, `AbstractSet`), bare or of a
    type, through `Annotated`, a type alias and `| None`. `None` for anything else (text, a mapping, an `Iterator`).
    """
    found = _collection_of(the_mapping(annotation))
    if found is None:
        return None
    collection, args, shape = found
    if collection is tuple and shape is tuple and args and not (len(args) == 2 and args[1] is Ellipsis):
        return Bracketed(tuple, args, fixed = True)
    if collection is tuple and args == () and get_origin(the_mapping(annotation)) is tuple:
        return Bracketed(tuple, (), fixed = True)               # tuple[()]: no item
    items = [item for item in args if item is not Ellipsis]
    return Bracketed(collection, (items[0] if items else str,), fixed = False)


def bracketed_parts(text: str) -> tuple[bool, list[str]]:
    """
    A bracketed positional's word split at its commas, each part as typed (`[a, b]`: `a` and ` b`; `[]` and `[ ]`
    none), and whether it is in brackets. One that isn't is split as if it were (`a,b` as `[a,b]`, `[a` as `[a]`): its
    items are still checked, and its fix line written from them.
    """
    word = text.strip()
    closed = len(word) >= 2 and word.startswith("[") and word.endswith("]")
    inside = word[1:-1] if closed else word.removeprefix("[").removesuffix("]")
    return closed, inside.split(",") if inside.strip() else []


def bracketed_annotation(annotation: object) -> object:
    """
    What a bracketed positional's items are checked against: its annotation, an abstract collection in it made the
    class it is read as (`Iterable[int]` as `list[int]`, so that each item is read as an int), the rest kept.
    """
    if isinstance(annotation, TypeAliasType):
        return bracketed_annotation(annotation.__value__)
    origin = get_origin(annotation)
    if origin is Annotated:
        inner, *extras = get_args(annotation)
        return Annotated[bracketed_annotation(inner), *extras]
    if origin in (Union, UnionType):
        members = tuple(bracketed_annotation(member) for member in get_args(annotation))
        return cast(Any, Union)[members]
    found = _collection_of(annotation)
    if found is None or not _is_abstract_collection(origin or annotation):
        return annotation
    collection, args, _ = found
    return cast(Any, collection)[args[0]] if args else collection


def _collection_of(annotation: object) -> tuple[type, tuple[object, ...], object] | None:
    """
    A collection annotation as (the class its items are read into, its arguments, its origin or class), or `None`.
    An abstract collection is read as a list when a list is one (`Sequence`, `Iterable`), else as a set when a set is
    one (`AbstractSet`, `MutableSet`); a mapping and any other (`Iterator`) are none.
    """
    found: object = get_origin(annotation) or annotation
    if not isinstance(found, type):
        return None
    shape: type = found
    args = get_args(annotation)
    if shape in _REPEATED:
        return shape, args, shape
    if not _is_abstract_collection(shape) or issubclass(shape, Mapping):
        return None
    read_as: type = list if issubclass(list, shape) else set
    return (read_as, args, found) if issubclass(read_as, shape) else None
