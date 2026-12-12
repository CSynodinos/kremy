"""
A class's flags: its public annotated attributes, read from the dataclass it is (`flag_fields`), every flag rule
applied as for a keyword-only parameter (`class_layer`), and the stand-in their values are checked against.
"""
from .._classes import FLAG_DOC, FLAG_SHORT, KremyBase, is_plugin_command, own_doc
from .._spec import (
    REQUIRED,
    UNANNOTATED,
    Flag,
    KremyDefinitionError,
    LayerSpec,
    arg_docs_from_docstring,
    check_parameter,
    check_typed_once,
    flag_form,
    flag_kind,
    hide_and_hide_flags_conflict_check,
    hidden_flag_names,
    is_hidden,
    with_hidden_flags,
    )
from collections.abc import Callable
from dataclasses import Field, MISSING, fields
from types import FunctionType
from typing import Any, NamedTuple, get_type_hints
import inspect


__all__ = [
    "check_flags_class",
    "field_default",
    "class_layer",
    "flag_fields",
    "FlagField",
    ]


class FlagField(NamedTuple):
    """
    One flag of a class, as every kind of flag set gives it (a dataclass, a `@flags` class; a dataclass parameter and
    a pydantic model later): what `class_layer` reads, whatever the set is made of.

    Args:
        name (str): The attribute's name.
        annotation (object): Its annotation as resolved, or `UNANNOTATED`.
        default (object): Its default (a factory's product), or `REQUIRED`; for a private name only whether it has
            one (`None`, never a factory run).
        doc (str): `flag(doc = ...)`, else the entry of its class's docstring `Args:`, else empty.
        short (str): Its short name's letter, or empty.
        is_method (bool): Its default is a function: a flag and a method of one name.
    """
    name: str
    annotation: object
    default: object
    doc: str
    short: str
    is_method: bool


def flag_fields(cls: type, hints: dict[str, Any]) -> tuple[FlagField, ...]:
    """
    The flags of a class that is a dataclass (the app, a group, a `@flags` or `dataclass(kw_only = True)` mixin).

    Args:
        cls (type): The class.
        hints (dict[str, Any]): Its annotations, resolved.
    """
    found: list[FlagField] = []
    for field in fields(cls):
        private = field.name.startswith("_")
        if private:
            #* The app's own state: never on the command line, and its factory never run before the object is made
            #* (a client it makes would connect when Main builds, --help included). Only "has it a default?" matters.
            has_default = field.default is not MISSING or field.default_factory is not MISSING
            default: object = None if has_default else REQUIRED
        else:
            default = field_default(field)
        found.append(
            FlagField(
                name = field.name,
                annotation = hints.get(field.name, UNANNOTATED),
                default = default,
                doc = "" if private else _flag_doc(cls, field),
                short = str(field.metadata.get(FLAG_SHORT, "")),
                is_method = isinstance(field.default, FunctionType),
                )
            )
    return tuple(found)


def _flag_doc(cls: type, field: Field[Any]) -> str:
    """A flag's doc: its own `flag(doc = ...)`, else its entry in the `Args:` of the class that declares it."""
    if (own := str(field.metadata.get(FLAG_DOC, ""))):
        return own
    for klass in cls.__mro__:
        if field.name in inspect.get_annotations(klass):
            #* A plain dataclass's own docstring. 3.15 puts a lazy object there, not text, where it wrote none.
            written = vars(klass).get("__doc__")
            doc = own_doc(klass) or inspect.cleandoc(written if isinstance(written, str) else "")
            return arg_docs_from_docstring(doc).get(field.name, "")
    return ""


def check_flags_class(cls: type) -> None:
    """
    A `@flags` class's flags, checked where it is written: every flag rule as a group's own, and each default against
    its annotation, about the class.

    Raises:
        KremyDefinitionError: As `class_layer` refuses; an annotation that can't be resolved yet is left to the
            class the flags are mixed into.
    """
    from .._values.bind import check_layer_defaults

    _refuse_hidden_flag_set(cls)
    try:
        get_type_hints(cls, include_extras = True)
    except NameError:
        return                                          # defined further down: read again when it is mixed in
    try:
        check_layer_defaults(class_layer(cls))
    except KremyDefinitionError as refusal:
        refusal.about = cls
        raise


def _refuse_hidden_flag_set(cls: type) -> None:
    """
    Refuse a set of flags marked `hide`, which would hide nothing: only a group or a command is hidden whole.

    Raises:
        KremyDefinitionError: About the set, with the fix.
    """
    if is_hidden(cls):
        refusal = KremyDefinitionError(
            f"{cls.__name__} is a set of flags, and a set of flags can't be hidden whole: remove @hide. @hide_flags "
            "hides flags (on the class that takes them, or on this one)"
            )
        refusal.about = cls
        raise refusal
    return


def class_layer(cls: type) -> LayerSpec:
    """
    A class's flags (its public annotated attributes, every flag rule applied as for a keyword-only parameter) and
    the stand-in `validate_record` checks their values against.

    Raises:
        KremyDefinitionError: An annotation that can't be resolved, a flag refused by the flags' rules, a flag and a
            method of one name, two flags typed the same.
    """
    label = cls.__name__
    for base in cls.__mro__[1:]:
        #* A mixin marked above its @flags, where @flags can't see the mark.
        if KremyBase not in base.__mro__:
            _refuse_hidden_flag_set(base)
    try:
        hints: dict[str, Any] = get_type_hints(cls, include_extras = True)
    except NameError as error:
        raise KremyDefinitionError(
            f"{label}: an annotation can't be resolved: {error}. Import it where {label} is defined"
            ) from None
    flags: list[Flag] = []
    for found in flag_fields(cls, hints):
        name = found.name
        annotation = found.annotation
        if found.is_method:
            raise KremyDefinitionError(f"{label}.{name} is both a flag and a method. Rename one of them")
        if name.startswith("_"):
            check_parameter(label, inspect.Parameter(
                name, inspect.Parameter.KEYWORD_ONLY, default = None if found.default is None else inspect.Parameter.empty,
                ), annotation)
            continue
        default = found.default
        parameter = inspect.Parameter(
            name,
            inspect.Parameter.KEYWORD_ONLY,
            default = inspect.Parameter.empty if default is REQUIRED else default,
            )
        check_parameter(label, parameter, annotation)
        form = flag_form(name)
        short = found.short
        flags.append(
            Flag(
                name = name,
                form = form,
                annotation = annotation,
                kind = flag_kind(annotation),
                default = default,
                owner = label,
                doc = found.doc,
                of_class = cls,
                short = short,
                )
            )
    check_typed_once(label, flags)
    shown = tuple(flags)
    if not is_plugin_command(cls):
        #* A plugin command's hide_flags names __call__'s parameters: read where its command is made.
        hide_and_hide_flags_conflict_check(cls, label)
        shown = with_hidden_flags(shown, (), hidden_flag_names(cls), label = label)
    return LayerSpec(cls = cls, flags = shown, check = _flags_signature(cls, shown))


def field_default(found: Field[Any]) -> object:
    """A field's default: its value, what its factory makes (made once, for the help and the check), or `REQUIRED`."""
    if found.default is not MISSING:
        return found.default
    if found.default_factory is not MISSING:
        return found.default_factory()
    return REQUIRED


def _flags_signature(cls: type, flags: tuple[Flag, ...]) -> Callable[..., object]:
    """
    A stand-in whose signature is a class's flags (keyword-only, with their defaults and annotations), named as the
    class: `validate_record` checks the values typed for the class against it as it checks a function's call, so a
    class's problems are worded as a function's are. Never called.
    """
    def check(**values: object) -> None:
        raise AssertionError("a stand-in is never called")

    setattr(check, "__signature__", inspect.Signature([
        inspect.Parameter(
            flag.name,
            inspect.Parameter.KEYWORD_ONLY,
            default = inspect.Parameter.empty if flag.default is REQUIRED else flag.default,
            annotation = Any if flag.annotation is UNANNOTATED else flag.annotation,
            )
        for flag in flags
        ]))
    check.__name__ = check.__qualname__ = cls.__name__
    check.__module__ = cls.__module__
    return check
