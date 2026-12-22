"""
A command's spec, built from a function (`get_function_spec`) or a method (`get_method_spec`): its positionals and
flags in signature order, each parameter checked, `flag()`'s short name read from `Annotated`.
"""
from .model import FLAG_DOC, FLAG_SHORT, REQUIRED, UNANNOTATED, CommandSpec, Flag, KremyDefinitionError, Positional
from .annotations import metadata_in, without_alias
from .names import annotation_name, as_written, check_typed_once, describe_object, flag_form, function_label
from .annotation_kinds import flag_kind, is_plain_switch
from .validate import check_parameter
from .docstrings import arg_docs_from_docstring
from .hiding import hide_and_hide_flags_conflict_check, hidden_flag_names, is_hidden, with_hidden_flags
from typing import Annotated, Any, NamedTuple, cast, get_args, get_origin, get_type_hints
from types import BuiltinFunctionType, FunctionType, MethodType
from functools import partial
from collections.abc import Callable
from dataclasses import Field, MISSING, replace
import inspect
import sys


__all__ = [
    "get_function_spec",
    "get_method_spec",
    "markers_in",
    "resolved_hints",
    ]


def get_function_spec(fn: Callable[..., object]) -> CommandSpec:
    """
    The `CommandSpec` of a function given to `Main(fn)`, read through `__wrapped__`.

    A plain parameter, or one before `/`, is a positional (the plain one typed by place or by name); `*args` a
    variadic positional; a keyword-only parameter a flag; a private one (`_name`) is left out.

    Args:
        fn (Callable[..., object]): A function written with `def` or `async def`.

    Raises:
        KremyDefinitionError: Anything else than a named function, an annotation that can't be resolved, two
            parameters typed alike, or a parameter refused (`check_parameter`).
    """
    if not isinstance(fn, FunctionType) or fn.__name__ == "<lambda>":
        refused = _describe_refused_callable(fn)
        raise KremyDefinitionError(
            f"Main takes a function written with def or async def, got {refused.kind}: {refused.fix}"
            )
    if is_hidden(fn):
        raise KremyDefinitionError(
            f"{function_label(fn)} is the app's only command, and an app with nothing to list can't hide it: remove "
            "@hide (@hide_flags hides flags)"
            )
    all_parameters = _parameters(fn)
    return _build_command_spec(fn, all_parameters, command_sequence = ())


def get_method_spec(
    method: Callable[..., object],
    *,
    command_sequence: tuple[str, ...],
    static: bool = False,
    ) -> CommandSpec:
    """
    The `CommandSpec` of a method that is a command (`Deploy.run`), its `self` left out; of a `staticmethod`'s function,
    every parameter read (it has no `self`), and the spec marked static.

    The method is read as it is stored in its class, unbound: the object is made only when a command runs.

    Args:
        method (Callable[..., object]): The function in the class (`Deploy.run`, not `Deploy().run`), a
            `staticmethod`'s own function for a static one.
        command_sequence (tuple[str, ...]): The words that reach it (`("deploy", "run")`).
        static (bool): It is a `staticmethod`'s function: no `self`.

    Raises:
        KremyDefinitionError: A bound method or anything else than a function, one with no `self`, or a parameter
            refused as for `get_function_spec`.
    """
    if isinstance(method, MethodType):
        if isinstance(method.__self__, type):               # a classmethod: bound to the class itself
            raise KremyDefinitionError(
                f"get_method_spec takes the function in the class, got {_bound_name(method)}: a command method "
                f"takes self first: def {method.__func__.__name__}(self, ...)"
                )
        owner_class = type(method.__self__).__name__
        raise KremyDefinitionError(
            f"get_method_spec takes the function in the class ({owner_class}.{method.__func__.__name__}), "
            f"got {_bound_name(method)}"
            )
    if not isinstance(method, FunctionType):
        raise KremyDefinitionError(
            f"get_method_spec takes a function stored in a class, got {_describe_refused_callable(method).kind}"
            )
    parameters = _parameters(method)
    if static:
        return replace(_build_command_spec(method, parameters, command_sequence = command_sequence), static = True)
    #* self comes first and by position; anything else there would be a real parameter lost.
    if not parameters or parameters[0].kind not in (parameters[0].POSITIONAL_ONLY, parameters[0].POSITIONAL_OR_KEYWORD):
        raise KremyDefinitionError(
            f"{function_label(method)} has no self: a command method takes self first: def {method.__name__}(self, ...)"
            )
    return _build_command_spec(method, parameters[1:], command_sequence = command_sequence)


def _parameters(fn: Callable[..., object]) -> list[inspect.Parameter]:
    """
    A function's parameters, its annotations left unevaluated: from 3.14 `inspect.signature` evaluates them, and a name
    that can't be found would escape as a bare `NameError`. `get_type_hints` reads them, and words that.
    """
    if sys.version_info >= (3, 14):
        from annotationlib import Format

        try:
            return list(inspect.signature(fn, annotation_format = Format.FORWARDREF).parameters.values())
        except Exception:                               # one that is no type at all: refused in kremy's words
            original = inspect.unwrap(fn)
            resolved_hints(original, function_label(original))
            raise
    return list(inspect.signature(fn).parameters.values())


def resolved_hints(owner: Any, label: str) -> dict[str, Any]:
    """
    The annotations of a function or a class, resolved.

    Args:
        owner (Any): The function (unwrapped) or the class.
        label (str): How a message names it.

    Raises:
        KremyDefinitionError: One that can't be: a name not found, or text that isn't a type (`"list[str"`). Python
            doesn't say which one it is, so the message names what it is on, and the reason.
    """
    try:
        return get_type_hints(owner, include_extras = True)
    except NameError as error:
        raise KremyDefinitionError(
            f"{label}: an annotation can't be resolved: {error}. Import it where {label} is defined"
            ) from None
    except KremyDefinitionError:
        raise                                           # a flag() in one, evaluated only now: it says it better
    except Exception as error:                          # evaluating one runs whatever it says: anything may be raised
        reason = error.msg if isinstance(error, SyntaxError) else error
        raise KremyDefinitionError(
            f"{label}: an annotation can't be read: {type(error).__name__}: {reason}. Write a type there"
            ) from error


def _build_command_spec(
    fn: Callable[..., object],
    parameters: list[inspect.Parameter],
    *,
    command_sequence: tuple[str, ...],
    ) -> CommandSpec:
    """
    The `CommandSpec` of `fn`, from the parameters the command line gives (in signature order).

    Raises:
        KremyDefinitionError: The first parameter refused, in signature order.
    """
    #* The signature says what each parameter is (its kind, its default); the hints only give its annotation.
    #* Iterating the hints instead would miss every unannotated parameter and include "return".
    original: Any = inspect.unwrap(fn)
    label = function_label(original)
    type_hints = resolved_hints(original, label)
    doc = inspect.cleandoc(original.__doc__ or "")
    docs = arg_docs_from_docstring(doc)

    positionals: list[Positional] = []
    flags: list[Flag] = []
    #* The first plain parameter made a switch (`loud: bool = False`): every positional after it is passed by name.
    promoted: str | None = None
    for parameter in parameters:
        name: str = parameter.name
        annotation, short = _without_marker(label, name, type_hints.get(name, UNANNOTATED))
        if _is_marker(parameter.default):
            raise KremyDefinitionError(_marker_as_default(label, name, annotation, parameter.default))
        check_parameter(label, parameter, annotation)
        if name.startswith("_"):
            continue                                        # private: never on the command line
        if is_plain_switch(parameter, annotation) and promoted is None:
            promoted = name
        if parameter.kind is parameter.VAR_POSITIONAL and promoted is not None:
            #* Python fills *args only once every plain parameter before it is given by place, the switch's too.
            raise KremyDefinitionError(
                f"{label}: {promoted} would be a switch, but it comes before *{name}, which Python fills only once "
                f"every parameter before it is typed by place. Move it after *{name}, where it is keyword-only: "
                f"def {original.__name__}(..., *{name}, {promoted}: bool = False)"
                )
        #* Typed by name: a flag, or a plain positional; before / and *args by place only.
        named = parameter.kind in (parameter.KEYWORD_ONLY, parameter.POSITIONAL_OR_KEYWORD)
        if short and not named:
            shown = f"*{name}" if parameter.kind is parameter.VAR_POSITIONAL else name
            raise KremyDefinitionError(
                f"{label}: {shown} is typed by place only, so it takes no short name. Remove its flag(short = ...)"
                )
        form = flag_form(name) if named else ""
        #* Dropping a trailing _ can make two names one (type and type_), positionals share the flags' names, and a
        #* short name may be another's one-letter name: checked once all are read, so every clash is reported.
        if parameter.kind is parameter.KEYWORD_ONLY or is_plain_switch(parameter, annotation):
            flags.append(
                Flag(
                    name = name,
                    form = form,
                    annotation = annotation,
                    kind = flag_kind(annotation),
                    default = _default(parameter),
                    owner = label,
                    doc = docs.get(name, ""),
                    short = short,
                    )
                )
        else:
            positionals.append(
                Positional(
                    name = name,
                    annotation = annotation,
                    default = _default(parameter),
                    variadic = parameter.kind is parameter.VAR_POSITIONAL,
                    doc = docs.get(name, ""),
                    by_name = promoted is not None,
                    form = form,
                    short = short,
                    )
                )

    check_typed_once(label, (*positionals, *flags))
    hide_and_hide_flags_conflict_check(fn, label)
    return CommandSpec(
        command_sequence = command_sequence,
        target = fn,
        positionals = tuple(positionals),
        flags = with_hidden_flags(tuple(flags), tuple(positionals), hidden_flag_names(fn), label = label),
        doc = doc,
        hidden = is_hidden(fn),
        )


def _without_marker(label: str, name: str, annotation: object) -> tuple[object, str]:
    """
    An annotation with kremy's `flag()` marker taken out of its `Annotated` (`Annotated[bool, flag(short = "l")]` is
    `bool`, so a switch is still exactly `bool`), and the marker's short name, or empty.

    Raises:
        KremyDefinitionError: Two markers; one inside the type; one with a default or a doc, which are the parameter's
            own there.
    """
    markers = markers_in(annotation)
    if not markers:
        return annotation, ""
    named = without_alias(annotation)
    inner, *extras = get_args(named) if get_origin(named) is Annotated else (named,)
    if not all(any(marker is extra for extra in extras) for marker in markers):
        raise KremyDefinitionError(
            f"{label}: {name}'s flag() is inside its type, where it marks a part of it. Put it around the whole: "
            f"{name}: Annotated[..., {_marker_written(markers[0])}]"
            )
    if len(markers) > 1:
        raise KremyDefinitionError(f"{label}: {name} has two flag() markers. Keep one")
    marker = markers[0]
    if marker.default is not MISSING or marker.default_factory is not MISSING:
        raise KremyDefinitionError(
            f"{label}: {name}'s flag() takes no default in a signature: the parameter's own is it ({name}: ... = "
            "<default>)"
            )
    if marker.metadata[FLAG_DOC]:
        raise KremyDefinitionError(
            f"{label}: {name}'s flag() takes no doc in a signature: it is the docstring's Args: entry for {name}"
            )
    rest = [extra for extra in extras if extra is not marker]
    cleaned: object = Annotated[inner, *rest] if rest else inner
    return cleaned, str(marker.metadata[FLAG_SHORT])


def _is_marker(extra: object) -> bool:
    """Whether an `Annotated` extra is kremy's `flag()` (a field holding a short name)."""
    return isinstance(extra, Field) and FLAG_SHORT in cast("Field[object]", extra).metadata


def markers_in(annotation: object) -> list["Field[object]"]:
    """Every `flag()` in an annotation's `Annotated`s, however it is named and wrapped."""
    return [cast("Field[object]", extra) for extra in metadata_in(annotation) if _is_marker(extra)]


def _marker_written(marker: "Field[object]") -> str:
    """A `flag()` as a signature writes it: its short name alone."""
    short = marker.metadata[FLAG_SHORT]
    return f'flag(short = "{short}")' if short else "flag()"


def _marker_as_default(label: str, name: str, annotation: object, marker: "Field[object]") -> str:
    """The refusal of `n: int = flag(default = 3)` in a signature: a class's way to write a flag, and what to write."""
    has_default = marker.default is not MISSING
    typed = annotation_name(annotation) if annotation is not UNANNOTATED else (
        type(marker.default).__name__ if has_default and marker.default is not None else "str"
        )
    written = f"Annotated[{typed}, {_marker_written(marker)}]" if marker.metadata[FLAG_SHORT] else typed
    default = f" = {as_written(marker.default, annotation)}" if has_default else (
        " = ..." if marker.default_factory is not MISSING else ""
        )
    doc = "; its doc goes in the docstring's Args:" if marker.metadata[FLAG_DOC] else ""
    return (
        f"{label}: {name} = flag(...) is how a class writes a flag, and in a signature the default is the parameter's "
        f"own. Write {name}: {written}{default}{doc}"
        )


class _Refused(NamedTuple):
    """What was given instead of a `def`, as a message names it, and the fix."""
    kind: str
    fix: str


def _describe_refused_callable(obj: object) -> _Refused:
    """A callable `Main` refuses, by its kind (`a lambda`, `the builtin print`), with the fix."""
    match obj:
        case FunctionType():
            return _Refused("a lambda", "write it as a def, with a name and annotations")
        case partial():
            return _Refused("a functools.partial", "write a def that calls it")
        case MethodType():
            return _Refused(_bound_name(obj), "write a def that calls it")
        case BuiltinFunctionType():
            return _Refused(f"the builtin {obj.__name__}", "write a def that calls it")
        case type():
            return _Refused(describe_object(obj), "write a def")
        case _:
            return _Refused(describe_object(obj), "write a def that calls it")


def _bound_name(method: MethodType) -> str:
    """
    A bound method as a message names it: `a bound method (Deploy().run)`, or `the classmethod Maker.make` (bound to
    the class itself, so `type(__self__)` would name `type`).
    """
    bound_to = method.__self__
    if isinstance(bound_to, type):
        return f"the classmethod {bound_to.__name__}.{method.__func__.__name__}"
    return f"a bound method ({type(bound_to).__name__}().{method.__func__.__name__})"


def _default(parameter: inspect.Parameter) -> object:
    """A parameter's default, `REQUIRED` when it has none, `()` for `*args` (no words)."""
    if parameter.kind is parameter.VAR_POSITIONAL:
        return ()
    return REQUIRED if parameter.default is parameter.empty else parameter.default
