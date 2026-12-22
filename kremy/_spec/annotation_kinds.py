"""
What an annotation is to a command line: a switch, a list or a dict flag, a value, a positional typed in brackets
(`bracket_shape`); whether text is read as it (`unreadable_type`, `nested_collection`), and what is typed for a
`TypeModel` or a `Transform`. Each reads the annotation past its wrappers (`annotations`).
"""
from .annotations import (
    COLLECTIONS,
    classes_in,
    is_abstract_collection,
    is_mapping,
    is_transform,
    is_type_model,
    union_members,
    unwrapped,
    without_alias,
    )
from .model import UNANNOTATED, FlagKind
from typing import Annotated, Any, Final, Literal, NamedTuple, Union, cast, get_args, get_origin
from types import UnionType, get_original_bases
from enum import Enum
from collections.abc import Collection, Iterable
from enforced import Transform
import inspect


__all__ = [
    "BracketShape",
    "bracket_shape",
    "bracketed_parts",
    "dict_types",
    "flag_kind",
    "how_bool_appears",
    "is_dict",
    "is_fixed_tuple",
    "is_one_of",
    "is_plain_switch",
    "is_repeatable",
    "nested_collection",
    "readable_annotation",
    "reads_as_int",
    "reads_from_text",
    "transform_input",
    "typemodel_base",
    "unreadable_type",
    ]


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
    inner = unwrapped(annotation)
    if isinstance(inner, type) and is_type_model(inner):
        made_from = typemodel_base(inner)
        return made_from is not None and reads_as_int(made_from)
    return inner is int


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
    is), a `TypeModel` by what it is made from, a `Transform` by what it takes; a collection by its items; a union
    when any member but `None` is. Any other class is refused (`dict`, an app's own class), and so is a collection
    that a list or a set of items is not (`Iterator`).
    """
    inner = unwrapped(annotation)
    if inner in (UNANNOTATED, Any, object, None, type(None)):
        return None                                     # object takes any value, text included, as Any does
    if members := union_members(inner):
        found = [unreadable_type(member) for member in members]
        return None if any(item is None for item in found) else found[0]
    origin = get_origin(inner)
    if origin is Literal:
        return None
    if _collection_of(inner) is not None:
        #* A list or a set, or an abstract one (Sequence[str], Iterable[Path]): read by its items, each one word.
        items = [item for item in get_args(inner) if item is not Ellipsis]
        return next((found for item in items if (found := unreadable_type(item)) is not None), None)
    if origin is not None:
        #* Another generic (dict[str, str], a class's own generic): read as its class.
        return unreadable_type(origin) and inner
    if not isinstance(inner, type):
        return None                                     # something kremy doesn't know: left to enforced
    cls = cast("type[object]", inner)
    if reads_from_text(cls) or issubclass(cls, Enum):
        return None
    if is_transform(cls):
        taken = transform_input(cls)
        return None if taken is None or unreadable_type(taken) is None else cls
    if is_type_model(cls):
        made_from = typemodel_base(cls)
        return None if made_from is None or unreadable_type(made_from) is None else cls
    return cls


def nested_collection(annotation: object, *, item: bool = False) -> object | None:
    """
    The collection (or mapping) an annotation holds where only one value is typed, or `None`: an item of another one
    (`list[int]` in `list[list[int]]`), and with `item`, the annotation itself (an item of `*args`, a dict's value). A
    union holds one when every member does (`list[int] | str` is typed as text).
    """
    inner = unwrapped(annotation)
    if members := union_members(inner):
        found = [nested_collection(member, item = True) for member in members]
        return None if any(member is None for member in found) else found[0]
    if is_mapping(inner):
        return inner if item else None
    if _collection_of(inner) is None:
        return None
    if item:
        return inner
    items = [each for each in get_args(inner) if each is not Ellipsis]
    return next((found for each in items if (found := nested_collection(each, item = True)) is not None), None)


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
    """
    How `bool` appears in an annotation: exactly (by a name given to it too), inside `Annotated`, in a union; `None`
    when it doesn't.
    """
    inner = without_alias(annotation)
    if inner is bool:
        return "bool"
    while get_origin(inner) is Annotated:
        inner = without_alias(get_args(inner)[0])
    if inner is bool:
        return "annotated"
    return "union" if any(how_bool_appears(member) for member in union_members(inner)) else None


def flag_kind(annotation: object) -> FlagKind:
    """A switch for exactly `bool`, a dict for a `dict`, a list for a collection (`is_repeatable`), else a value."""
    if how_bool_appears(annotation) == "bool":
        return "switch"
    if is_dict(unwrapped(annotation)):
        return "dict"
    return "list" if is_repeatable(annotation) else "value"


def is_dict(annotation: object) -> bool:
    """Whether an annotation, as `unwrapped` leaves it, is exactly `dict`, bare or with its types."""
    return annotation is dict or get_origin(annotation) is dict


def dict_types(annotation: object) -> tuple[object, object]:
    """A `dict` flag's key and value types (`str` and `str` for a bare `dict`), as annotated."""
    args = get_args(unwrapped(annotation))
    return (args[0], args[1]) if len(args) == 2 else (str, str)


def is_repeatable(annotation: object) -> bool:
    """
    Whether a flag is repeated to gather several values: a list, set, frozenset or `tuple[X, ...]`, or an abstract
    collection a list or a set is (`Sequence`, `Iterable`, `AbstractSet`), bare or of a type, through any wrapper. A
    fixed-length tuple is not (it is refused).
    """
    shape = bracket_shape(annotation)
    return shape is not None and not shape.fixed


def is_fixed_tuple(annotation: object) -> bool:
    """
    Whether an annotation is, or holds, a fixed-length tuple (`tuple[int, str]`, `tuple[()]`), through any wrapper and
    in a union too; `tuple[X, ...]` and a bare `tuple` are not.
    """
    inner = unwrapped(annotation)
    shape = bracket_shape(inner)
    return shape.fixed if shape is not None else any(is_fixed_tuple(member) for member in union_members(inner))


class BracketShape(NamedTuple):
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


def bracket_shape(annotation: object) -> BracketShape | None:
    """
    How a positional of this annotation is typed in brackets: a list, a set, a frozenset, a tuple (of any length), or
    an abstract collection a list or a set is (`Sequence`, `Iterable`, `Collection`, `AbstractSet`), bare or of a
    type, through any wrapper. `None` for anything else (text, a mapping, an `Iterator`).
    """
    inner = unwrapped(annotation)
    found = _collection_of(inner)
    if found is None:
        return None
    collection, args = found
    if get_origin(inner) is tuple and not (len(args) == 2 and args[1] is Ellipsis):
        return BracketShape(tuple, args, fixed = True)             # none for tuple[()]
    items = [item for item in args if item is not Ellipsis]
    return BracketShape(collection, (items[0] if items else str,), fixed = False)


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


def readable_annotation(annotation: object) -> object:
    """
    What the items typed for a collection are checked against: its annotation, an abstract collection in it beside the
    class its items are read into (`Sequence[int]` as `list[int] | Sequence[int]`): each item is then read as an int,
    and a default of another class (`range(3)`) is still one.
    """
    if not any(is_abstract_collection(cls) for cls in classes_in(annotation)):
        return annotation
    named = without_alias(annotation)
    if get_origin(named) is Annotated:
        inner, *extras = get_args(named)
        return Annotated[readable_annotation(inner), *extras]
    if get_origin(named) in (Union, UnionType):
        return cast(Any, Union)[tuple(readable_annotation(member) for member in get_args(named))]
    found = _collection_of(named)
    if found is None:
        return annotation
    collection, args = found
    #* enforced never reads an Iterable's items (it may be read once only): a Collection's, which a default is too.
    whole: Any = named if issubclass(cast(type, get_origin(named) or named), Collection) else Collection
    if args:
        return cast(Any, Union)[cast(Any, collection)[args[0]], named if whole is named else whole[args[0]]]
    return cast(Any, Union)[collection, whole]


def _collection_of(annotation: object) -> tuple[type, tuple[object, ...]] | None:
    """
    A collection's annotation, unwrapped, as the class its items are read into and its arguments, or `None`. An
    abstract collection is read as a list when a list is one (`Sequence`, `Iterable`), else as a set when a set is one
    (`AbstractSet`, `MutableSet`); a mapping and any other (`Iterator`) are none.
    """
    shape = get_origin(annotation) or annotation
    if not isinstance(shape, type):
        return None
    if shape in COLLECTIONS:
        return shape, get_args(annotation)
    if not is_abstract_collection(shape) or is_mapping(shape):
        return None
    read_as: type = list if issubclass(list, shape) else set
    return (read_as, get_args(annotation)) if issubclass(read_as, shape) else None
