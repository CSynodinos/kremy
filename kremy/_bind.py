"""
The value step: from what the scanner read, every value still text, to the arguments the command is called with.

enforced does all the parsing and checking (`coerce = True` for text, `deep = True` for the items of collections),
through `validate_record`, which checks a call without making it: kremy calls the command itself afterwards (M4), so
an `InvalidDataError` raised inside the app's own code is never taken for a wrong command line. Every value problem
is reported at once, each mapped from enforced's `loc` to what the user typed.
`PLAN_function_app.md`, M3; `PLAN_cli.md`, "Values: enforced". A default its annotation refuses is the developer's
mistake, not the user's: a `KremyDefinitionError`.
"""
from ._scan import ScannedCommand, _shown
from ._spec import (
    UNANNOTATED,
    LayerSpec,
    CommandSpec,
    KremyDefinitionError,
    Flag,
    Positional,
    _get_function_label
    )
from typing import (
    Annotated,
    Any,
    Union,
    get_args,
    get_origin,
    )
from dataclasses import dataclass
from types import UnionType
from enforced import InvalidDataError, validate_record
from enforced.data_types import SecretStr
import inspect


__all__ = [
    "BoundCall",
    "ValueProblem",
    "ValueProblems",
    "bind_parameters",
    "check_layer_defaults",
    ]


@dataclass(frozen = True, slots = True)
class BoundCall:
    """
    The arguments a command is called with, every value typed by enforced: `spec.target(*args, **kwargs)` (a
    method's target is bound to its object first, M4 and the class app).

    Args:
        args (tuple[Any, ...]): The positionals, in order, a variadic one's spread at the end.
        kwargs (dict[str, Any]): The flags by Python name, those not typed left out (the function's defaults
            apply, as Python applies them).
        layers (tuple[dict[str, Any], ...]): For a class app, the values for each class along the path (the
            `CommandSpec.layers`, the app first), by flag name, those not typed left out (the class's defaults
            apply when its object is made). Empty for a function app.
    """
    args: tuple[Any, ...]       # checked against the command's own annotations: Any to a type checker
    kwargs: dict[str, Any]
    layers: tuple[dict[str, Any], ...] = ()


@dataclass(frozen = True, slots = True)
class ValueProblem:
    """
    One value enforced refused, in terms of what the user typed: the parts of its message, not rendered text (the
    wording is Slice 2, `PLAN_cli.md`, "Values: enforced").

    Args:
        name (str): The parameter's Python name (`steps`, `services`).
        typed_as (str): How the user typed it: a flag's form (`--steps`), a positional's form when it was typed by
            name (`--name`), else its name as the help shows it (`<name>`).
        item (int | None): For a list flag, which occurrence (0 for the first `--tags`); for `*args`, which of its
            words; `None` for a single value.
        kind (str): enforced's `type` for it: `type`, `invalid`, `missing`, and the rest (`e.errors()`).
        text (str | None): What was typed, or `None` when nothing was (a required flag not given).
        expected (str): What enforced expected, as it names it (`int`, `Port`): the help's wording of types (M5)
            turns it into what the user meets.
        reason (str): enforced's reason for an invalid value (`must be between 1 and 65535`, its `ctx["reason"]`),
            else its `msg` kept whole, so that nothing is lost when no rewording fits.
    """
    name: str
    typed_as: str
    item: int | None
    kind: str
    text: str | None
    expected: str
    reason: str


class ValueProblems(Exception):
    """
    The values typed are wrong: every problem at once, found after the scanner accepted the line.

    Its parts, not rendered text: `ErrorDisplay` (Slice 2) words them. Until then, `str()` of it is a plain stand-in.

    Args:
        problems (tuple[ValueProblem, ...]): In the order of the parameters.
        spec (CommandSpec): The command the values were checked for.
    """
    def __init__(self, problems: tuple[ValueProblem, ...], spec: CommandSpec) -> None:
        super().__init__("; ".join(f"{problem.typed_as}: {problem.reason}" for problem in problems))
        self.problems: tuple[ValueProblem, ...] = problems
        self.spec: CommandSpec = spec
        return


def bind_parameters(spec: CommandSpec, scanned: ScannedCommand, /) -> BoundCall:
    """
    Turn what was typed into the arguments for the command's parameters, through enforced.

    Each positional is given what was typed for it by name, else the next word typed by place (a variadic one's
    words spread after the others); the typed flags by name;
    what wasn't typed keeps the function's default, checked by enforced as any default. An unannotated parameter is
    text, passed through untouched (decision 3). A list, set or tuple flag's texts arrive as a list, which enforced
    converts (`enforced>=0.2.1` reports a failing item by its place).

    Args:
        spec (CommandSpec): The command, as for the scan.
        scanned (ScannedCommand): What the scanner read, `help` False.

    Returns:
        BoundCall: A dataclass containing the validated positional and keyword arguments.

    Raises:
        ValueProblems: Every value enforced refused, and every required flag not given, at once.
        KremyDefinitionError: A default its annotation refuses (enforced checks the defaults first, and stops there).
    """
    has_self: bool = _target_has_self(spec)
    #* Every layer checked, and every problem gathered before any is reported: one command line's problems at once,
    #* across the app, the group and the command (PLAN_classes.md, question 1).
    entries: list[tuple[dict[str, Any], LayerSpec | None, InvalidDataError]] = []
    try:
        args, kwargs = _validate_command_inputs_with_enforced(spec, scanned, has_self = has_self)
    except InvalidDataError as error:
        entries.extend((entry, None, error) for entry in error.errors())
        args, kwargs = (), {}
    layers: list[dict[str, Any]] = []
    for layer in spec.layers:
        try:
            layers.append(_validate_layer(layer, scanned))
        except InvalidDataError as error:
            entries.extend((entry, layer, error) for entry in error.errors())
    if entries:
        _raise_problems(entries, spec, scanned)
    if has_self:
        args = args[1:]     # the stand-in for self, never checked
    return BoundCall(
        args = tuple(args),
        kwargs = dict(kwargs),
        layers = tuple(layers),
        )


def check_layer_defaults(layer: LayerSpec, /) -> None:
    """
    Check a class's defaults once, when `Main` builds (each class once, however many commands are under it).

    Args:
        layer (LayerSpec): The class and its flags.

    Raises:
        KremyDefinitionError: A default its annotation refuses, about the class (`PLAN_classes.md`, question 8).
    """
    try:
        _validate_layer(layer, ScannedCommand(command_sequence = ()))
    except InvalidDataError as error:
        default = next((entry for entry in error.errors() if entry.get("type") == "default"), None)
        if default is not None:
            name = default["loc"][0] if default.get("loc") else "?"
            refusal = KremyDefinitionError(
                f"{layer.cls.__name__}: the default of {name} doesn't fit its annotation: {default['msg']}. Fix the "
                "default"
                )
            refusal.about = layer.cls
            raise refusal from None
    return


def _validate_layer(layer: LayerSpec, scanned: ScannedCommand, /) -> dict[str, Any]:
    """
    The values typed for one class along the path, checked against its stand-in (its flags as a signature): typed
    from text as a command's flags are, a required one not typed reported `missing`, the defaults checked.

    Args:
        layer (LayerSpec): The class and its flags.
        scanned (ScannedCommand): What was typed.

    Returns:
        dict[str, Any]: The values for the class's object, by flag name (a default enforced had to convert, too).

    Raises:
        InvalidDataError: Every problem of the layer.
    """
    names = {flag.name for flag in layer.flags}
    typed = {
        name: list(text) if isinstance(text, list) else text for name, text in scanned.flags.items() if name in names
        }
    _, values = validate_record({
        "object_name": layer.check,
        "record": {flag.name: Any if flag.annotation is UNANNOTATED else flag.annotation for flag in layer.flags},
        "kwargs": typed,
        "coerce": True,
        "deep": True,
        })
    return dict(values)


def _raise_problems(
    entries: list[tuple[dict[str, Any], LayerSpec | None, InvalidDataError]],
    spec: CommandSpec,
    scanned: ScannedCommand,
    /,
    ) -> None:
    """
    enforced's problems, of every layer, as kremy reports them: a default its annotation refuses is the developer's
    (`KremyDefinitionError`, naming where it is declared); the rest every value typed wrong, at once, in the order of
    the parameters (the command's own, then each class's along the path).

    Args:
        entries (list[tuple[dict[str, Any], LayerSpec | None, InvalidDataError]]): Each of enforced's problems, with
            the class it is declared in (`None`: the command's own parameters) and the error that held it.
        spec (CommandSpec): The command.
        scanned (ScannedCommand): What was typed.

    Raises:
        KremyDefinitionError: A default its annotation refuses.
        InvalidDataError: enforced's own, whole, when a problem names no parameter (kremy's bug, never the user's).
        ValueProblems: Otherwise.
    """
    for entry, layer, _ in entries:
        if entry.get("type") == "default":
            name = entry["loc"][0] if entry.get("loc") else "?"
            label = layer.cls.__name__ if layer is not None else _get_function_label(spec.target)
            refusal = KremyDefinitionError(
                f"{label}: the default of {name} doesn't fit its annotation: {entry['msg']}. Fix the default"
                )
            refusal.about = layer.cls if layer is not None else None    # a class's line (PLAN_classes.md, question 8)
            raise refusal
    problem_objects: list[ValueProblem] = []
    for entry, _, error in entries:
        problem = _enforced_problem_parsing(entry, spec, scanned)
        if problem is None:
            raise error     #! loc names no parameter: not a value typed but kremy's own bug, re-raised whole
        problem_objects.append(problem)
    order: dict[str, int] = _parameter_order(spec)
    problem_objects.sort(key = lambda problem: (order[problem.name], -1 if problem.item is None else problem.item))
    raise ValueProblems(tuple(problem_objects), spec)


def _validate_command_inputs_with_enforced(
    spec: CommandSpec,
    scanned: ScannedCommand,
    /,
    *,
    has_self: bool,
    ) -> tuple[tuple[Any, ...], dict[str, Any]]:
    """
    Validate the scanned command against the spec using enforced.

    Args:
        spec (CommandSpec): The command specification.
        scanned (ScannedCommand): What the scanner read.
        has_self (bool): Whether the command has a `self` parameter.

    Returns:
        tuple[tuple[Any, ...], dict[str, Any]]: The validated positional and keyword arguments.

    Raises:
        InvalidDataError: enforced's problems, as it gives them (`bind_parameters` words them, every layer's at once).
    """
    return validate_record(_validate_record_input(spec, scanned, has_self = has_self))


def _target_has_self(spec: CommandSpec, /) -> bool:
    """
    Whether the command's target takes `self` first: a method stored in its class, unbound (`get_method_spec`).

    Its first parameter is then positional and in neither the positionals nor the flags (a private positional is
    refused by the spec, so nothing else can be missing there; a plain `verbose: bool = False` first is a flag).

    Args:
        spec (CommandSpec): The command.
    """
    parameters = list(inspect.signature(spec.target).parameters.values())
    if not parameters or parameters[0].kind not in (parameters[0].POSITIONAL_ONLY, parameters[0].POSITIONAL_OR_KEYWORD):
        return False
    return parameters[0].name not in {parameter.name for parameter in (*spec.positionals, *spec.flags)}


def _record(spec: CommandSpec, /) -> dict[str, object]:
    """
    The record `validate_record` checks the call against: each positional's and flag's annotation by Python name,
    `Any` for an unannotated one (text passed through, nothing checked).

    Args:
        spec (CommandSpec): The command.

    Returns:
        dict[str, object]: Parameter name -> annotation.
    """
    parameters: list[Positional | Flag] = [*spec.positionals, *_own_flags(spec)]
    return {
        parameter.name: Any if parameter.annotation is UNANNOTATED else parameter.annotation
        for parameter in parameters
        }


def _validate_record_input(spec: CommandSpec, scanned: ScannedCommand, /, *, has_self: bool) -> dict[str, Any]:
    """
    What is given to `validate_record`: the target, the record, the positionals and typed flags as text, and the
    options (`coerce = True`, `deep = True`; `skip_first = True` for a method, whose unbound target has `self`).

    Args:
        spec (CommandSpec): The command.
        scanned (ScannedCommand): What was typed.
        has_self (bool): The target takes `self` first: a stand-in (`None`) is given for it, and not checked.

    Keys:
        * "object_name": The target of the command.
        * "record": The record of parameter annotations.
        * "args": The positional arguments as a list, with `None` for `self` if applicable.
        * "kwargs": The keyword arguments as a dictionary.
        * "skip_first": Whether to skip the first argument (`self` for methods).
        * "coerce": Whether to coerce types.
        * "deep": Whether to perform deep validation.

    Returns:
        dict[str, Any]: A `RecordSpec` for `validate_record`.
    """
    #* A list flag's texts are a list: enforced converts it to the list, set or tuple the flag is annotated as. Only
    #* the command's own: a class's flags along the path are checked for its object (`_validate_layer`).
    own = {flag.name for flag in _own_flags(spec)}
    kwargs: dict[str, object] = {
        name: list(text) if isinstance(text, list) else text for name, text in scanned.flags.items() if name in own
        }
    args: list[object] = [None] if has_self else []
    #* Each positional gets its text typed by name, else the word the scanner filled it with (its record: the hint
    #* of a value problem reads the same one); *args the words after those.
    by_place = True
    for positional in spec.positionals:
        if positional.variadic:
            #* Words are left only once every positional before was filled by place: Python's own rule for *args.
            args.extend(scanned.positionals[len(scanned.placed_positionals):])
            break
        text = scanned.named_positionals.get(positional.name)
        if text is None:
            text = scanned.placed_positionals.get(positional.name)
        if text is None:
            by_place = False            # its default: Python fills it, so every one after is passed by name
            continue
        #* After a switch made of a plain parameter (it holds the place), or after a default left, by name. One before
        #* / is never left out with another after it: by place only, it is filled first.
        by_place = by_place and not positional.by_name
        if by_place:
            args.append(text)
        else:
            kwargs[positional.name] = text
    return {
        "object_name": spec.target,
        "record": _record(spec),
        "args": args,
        "kwargs": kwargs,
        "skip_first": has_self,
        "coerce": True,
        "deep": True,
        }


def _enforced_problem_parsing(entry: dict[str, Any], spec: CommandSpec, scanned: ScannedCommand, /) -> ValueProblem | None:
    """
    One of enforced's problems (an entry of `e.errors()`) in terms of what was typed.

    `loc` is read against the spec: `['steps']` is the flag `--steps`; `['tags', 1]` the second `--tags`; `['name']`
    the positional `NAME`; `['rest', 1]` the second word of `*rest` (enforced counts the variadic words alone).

    Args:
        entry (dict[str, Any]): `{"type", "loc", "msg", "input", "ctx"}`, from `InvalidDataError.errors()`.
        spec (CommandSpec): The command (enforced's `input` holds the text typed).
        scanned (ScannedCommand): What was typed: a positional typed by name is shown by its form.

    Returns:
        ValueProblem | None: The problem, its parts ready for `ErrorDisplay`; `None` when `loc` names no parameter
            of the command (a problem about the call itself, never about a value typed).
    """
    loc = entry.get("loc") or []
    if not loc or not isinstance(loc[0], str):
        return None
    name: str = loc[0]
    parameter: Positional | Flag | None = next(
        (candidate for candidate in (*spec.positionals, *spec.flags) if candidate.name == name),
        None,
        )
    if parameter is None:
        return None
    #* As the help names it (2026-12-06): <times> typed by place, --times typed by name.
    by_name = isinstance(parameter, Flag) or name in scanned.named_positionals
    typed_as = parameter.form if by_name else f"<{_shown(name)}>"
    item = loc[1] if len(loc) > 1 and isinstance(loc[1], int) else None
    typed = entry.get("input")
    #* A secret is never echoed back, whatever was wrong with it (the help shows no SecretStr default either).
    text = typed if isinstance(typed, str) and not _is_secret(parameter.annotation) else None
    return ValueProblem(
        name = name,
        typed_as = typed_as,
        item = item,
        kind = str(entry.get("type", "")),
        text = text,
        expected = str((entry.get("ctx") or {}).get("expected", "")),
        #* enforced's own reason where it has one (an invalid value: "must be between 1 and 65535"), else its message.
        reason = str((entry.get("ctx") or {}).get("reason") or entry.get("msg", "")),
        )


def _own_flags(spec: CommandSpec, /) -> tuple[Flag, ...]:
    """The command's own flags: its keyword-only parameters (and plain switches), never a class's attribute."""
    return tuple(flag for flag in spec.flags if flag.of_class is None)


def _parameter_order(spec: CommandSpec, /) -> dict[str, int]:
    """
    Each parameter's place in the signature: the positionals first, then the flags (keyword-only always come after).

    Args:
        spec (CommandSpec): The command.
    """
    return {parameter.name: index for index, parameter in enumerate((*spec.positionals, *spec.flags))}


def _is_secret(annotation: object, /) -> bool:
    """
    Whether an annotation is, or holds, a `SecretStr` (inside `Annotated`, a union, or a collection's items).

    Args:
        annotation (object): A parameter's annotation, or `UNANNOTATED`.
    """
    if annotation is SecretStr or (isinstance(annotation, type) and issubclass(annotation, SecretStr)):
        return True
    if get_origin(annotation) is Annotated:
        return _is_secret(annotation.__origin__)                            # type: ignore[attr-defined]
    if get_origin(annotation) in (Union, UnionType) or get_args(annotation):
        return any(_is_secret(member) for member in get_args(annotation))
    return False
