"""
A class's flags: its public annotated attributes, read from the dataclass it is (`read_flag_fields`), every flag rule
applied as for a keyword-only parameter (`build_layer_spec`), and the stand-in their values are checked against.
"""
from .._classes import FLAG_DOC, FLAG_SHORT, KremyBase, is_plugin_command, own_doc
from .._spec import REQUIRED, UNANNOTATED, Flag, KremyDefinitionError, LayerSpec, annotation_name, flag_form
from .._spec.annotation_kinds import flag_kind
from .._spec.docstrings import arg_docs_from_docstring
from .._spec.validate import check_parameter
from .._spec.build import markers_in, resolved_hints
from .._spec.hiding import refuse_hide_with_hide_flags, hidden_flag_names, is_hidden, with_hidden_flags
from .._spec.names import value_as_code, check_typed_once
from collections.abc import Callable
from dataclasses import Field, InitVar, MISSING, fields
from types import FunctionType
from typing import Annotated, Any, Final, NamedTuple, cast, get_args, get_origin, get_type_hints
import inspect


__all__ = [
    "check_flags_class",
    "field_default",
    "build_layer_spec",
    "read_flag_fields",
    "FlagField",
    "RESERVED_NAME",
    ]


#* The refusal of the one name kremy keeps on every object it makes, whatever it is used for.
RESERVED_NAME: Final = "{0}.kremy: kremy is the library's (self.kremy.root is the app); rename it"


class FlagField(NamedTuple):
    """
    One flag of a class, as every kind of flag set gives it (a dataclass, a `@flags` class): what `build_layer_spec`
    reads, whatever the set is made of.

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


def read_flag_fields(cls: type, hints: dict[str, Any]) -> tuple[FlagField, ...]:
    """
    The flags of a class that is a dataclass (the app, a group, a `@flags` or `dataclass(kw_only = True)` mixin).

    Args:
        cls (type): The class.
        hints (dict[str, Any]): Its annotations, resolved.
    """
    flag_fields: list[FlagField] = []
    arg_docs: dict[type, dict[str, str]] = {}
    for field in fields(cls):
        private = field.name.startswith("_")
        if private:
            #* The app's own state: never on the command line, and its factory never run before the object is made
            #* (a client it makes would connect when Main builds, --help included). Only "has it a default?" matters.
            #* One kept out of `__init__` needs none: the app gives it its value in `__post_init__`.
            has_default = (
                field.default is not MISSING or field.default_factory is not MISSING or not field.init
                )
            default: object = None if has_default else REQUIRED
        else:
            default = field_default(field, cls)
        flag_fields.append(
            FlagField(
                name = field.name,
                annotation = hints.get(field.name, UNANNOTATED),
                default = default,
                doc = "" if private else _flag_doc(cls, field, arg_docs),
                short = str(field.metadata.get(FLAG_SHORT, "")),
                is_method = isinstance(field.default, FunctionType),
                )
            )
    return tuple(flag_fields)


def _flag_doc(cls: type, field: Field[Any], arg_docs: dict[type, dict[str, str]]) -> str:
    """
    A flag's doc: its own `flag(doc = ...)`, else its entry in the `Args:` of the class that declares it, each class's
    read once, into `arg_docs`.
    """
    if (own := str(field.metadata.get(FLAG_DOC, ""))):
        return own
    declaring = next((klass for klass in cls.__mro__ if field.name in inspect.get_annotations(klass)), None)
    if declaring is None:
        return ""
    if declaring not in arg_docs:
        #* A plain dataclass's own docstring. 3.15 puts a lazy object there, not text, where it wrote none.
        written = vars(declaring).get("__doc__")
        doc = own_doc(declaring) or inspect.cleandoc(written if isinstance(written, str) else "")
        arg_docs[declaring] = arg_docs_from_docstring(doc)
    return arg_docs[declaring].get(field.name, "")


def check_flags_class(cls: type) -> None:
    """
    A `@flags` class's flags, checked where it is written: every flag rule as a group's own, and each default against
    its annotation, about the class.

    Raises:
        KremyDefinitionError: As `build_layer_spec` refuses; an annotation that can't be resolved yet is left to the
            class the flags are mixed into.
    """
    from .._values.bind import check_layer_defaults

    _refuse_hidden_flag_set(cls)
    try:
        get_type_hints(cls, include_extras = True)
    except NameError:
        return                                          # defined further down: read again when it is mixed in
    except Exception:
        pass                                            # no type at all: refused below, as any class's is
    try:
        check_layer_defaults(build_layer_spec(cls))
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
        raise KremyDefinitionError(
            f"{cls.__name__} is a set of flags, and a set of flags can't be hidden whole: remove @hide. @hide_flags "
            "hides flags (on the class that takes them, or on this one)",
            about = cls,
            )
    return


def build_layer_spec(cls: type) -> LayerSpec:
    """
    A class's flags (its public annotated attributes, every flag rule applied as for a keyword-only parameter) and
    the stand-in `validate_record` checks their values against.

    Raises:
        KremyDefinitionError: An annotation that can't be resolved; a flag named `kremy`; an `InitVar` or a public
            `field(init = False)`; a `flag()` in an annotation; a flag refused by the flags' rules; a flag and a method
            of one name; two flags typed the same.
    """
    label = cls.__name__
    for base in cls.__mro__[1:]:
        #* A mixin marked above its @flags, where @flags can't see the mark.
        if KremyBase not in base.__mro__:
            _refuse_hidden_flag_set(base)
    hints = resolved_hints(cls, label)
    if "kremy" in hints:
        raise KremyDefinitionError(RESERVED_NAME.format(label))
    _refuse_init_only(cls, hints)
    flags: list[Flag] = []
    for flag_field in read_flag_fields(cls, hints):
        name = flag_field.name
        annotation = flag_field.annotation
        if flag_field.is_method:
            raise KremyDefinitionError(f"{label}.{name} is both a flag and a method. Rename one of them")
        private = name.startswith("_")
        if not private and (markers := markers_in(annotation)):
            raise KremyDefinitionError(_marker_in_annotation_refusal(flag_field, label, markers[0]))
        parameter = inspect.Parameter(
            name,
            inspect.Parameter.KEYWORD_ONLY,
            default = inspect.Parameter.empty if flag_field.default is REQUIRED else flag_field.default,
            )
        check_parameter(label, parameter, annotation)
        if private:
            continue
        flags.append(
            Flag(
                name = name,
                form = flag_form(name),
                annotation = annotation,
                kind = flag_kind(annotation),
                default = flag_field.default,
                declared_by = label,
                doc = flag_field.doc,
                layer_class = cls,
                short = flag_field.short,
                )
            )
    check_typed_once(label, flags)
    layer_flags = tuple(flags)
    if not is_plugin_command(cls):
        #* A plugin command's hide_flags names __call__'s parameters: read where its command is made.
        refuse_hide_with_hide_flags(cls, label)
        layer_flags = with_hidden_flags(layer_flags, (), hidden_flag_names(cls), label = label)
    return LayerSpec(cls = cls, flags = layer_flags, signature_stand_in = _flags_signature(cls, layer_flags))


def field_default(field: Field[Any], cls: type) -> object:
    """
    A field's default: its value, what its factory makes (made once, for the help and the check), or `REQUIRED`.

    Args:
        field (Field[Any]): The field.
        cls (type): The class it is read for, as a message names it.

    Raises:
        KremyDefinitionError: Its factory raised.
    """
    if field.default is not MISSING:
        return field.default
    if field.default_factory is not MISSING:
        try:
            return field.default_factory()
        except Exception as error:
            raise KremyDefinitionError(
                f"{cls.__name__}: the default_factory of {field.name} raised {type(error).__name__}: {error}. Main "
                "calls it, for the help and the check, before any command runs: return a value whatever is missing"
                ) from error
    return REQUIRED


def _refuse_init_only(cls: type, hints: dict[str, Any]) -> None:
    """
    Refuse what a dataclass treats apart from its other fields: a value typed for it could never be given.

    Raises:
        KremyDefinitionError: An `InitVar`; a public `field(init = False)`.
    """
    label = cls.__name__
    for name, annotation in hints.items():
        if annotation is InitVar or isinstance(annotation, InitVar):
            inner: object = getattr(cast(object, annotation), "type", str)
            raise KremyDefinitionError(
                f"{label}.{name} is an InitVar, which is no attribute of the object, and a flag is one. Write {name}: "
                f"{annotation_name(inner)}, and read self.{name} in __post_init__"
                )
    for field in fields(cls):
        if not field.init and not field.name.startswith("_"):
            raise KremyDefinitionError(
                f"{label}.{field.name} has init = False, so no value typed could reach it. Make it private "
                f"(_{field.name}) if it is the app's own state, or write it without init to make it a flag"
                )
    return


def _marker_in_annotation_refusal(found: FlagField, label: str, marker: "Field[object]") -> str:
    """The refusal of a class's flag whose `flag()` is in its `Annotated`, as a signature writes it, with what to write."""
    if found.default is REQUIRED:
        default = ""
    else:
        written = value_as_code(found.default, found.annotation)
        mutable = isinstance(found.default, (list, set, dict))
        default = "default_factory = ..." if mutable else f"default = {written}"
    short = str(marker.metadata[FLAG_SHORT])
    #* The type is written out when the marker is all that was put around it; an alias or more beside it is left to `...`.
    alone = get_origin(found.annotation) is Annotated and len(get_args(found.annotation)) == 2
    typed = annotation_name(get_args(found.annotation)[0]) if alone else "..."
    given = ", ".join(part for part in (default, f'short = "{short}"' if short else "") if part)
    return (
        f"{label}.{found.name} has its flag() in its annotation, which is how a signature writes one. On a class it is "
        f"the value: {found.name}: {typed} = flag({given})"
        )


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
