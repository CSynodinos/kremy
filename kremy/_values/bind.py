"""
The value step: from what the scanner read, every value still text, to the arguments the command is called with.

enforced does all the parsing and checking (`coerce = True` for text, `deep = True` for the items of collections, one
options set for every value read), through `validate_record`, which checks a call without making it: kremy calls the
command itself afterwards, so an `InvalidDataError` raised inside the app's own code is never taken for a wrong
command line. Every value problem is reported at once, in terms of what the user typed. A default its annotation
refuses is the developer's mistake: a `KremyDefinitionError`.
"""
from .._scan import FlagText, ScannedCommand
from .._spec import (
    UNANNOTATED,
    LayerSpec,
    CommandSpec,
    KremyDefinitionError,
    Flag,
    Positional,
    function_label,
    without_trailing_underscore,
    )
from typing import (
    Annotated,
    Any,
    NotRequired,
    TypedDict,
    Union,
    cast,
    get_args,
    get_origin,
    )
from dataclasses import dataclass
from types import UnionType
from enforced import InvalidDataError, with_options
from enforced.data_types import SecretStr
import inspect


#* Enforced lib configuration that parses text and checks collections' items deeply.
_DeepLaxValidator = with_options(coerce = True, deep = True)


__all__ = [
    "BoundCall",
    "ValueProblem",
    "ValueProblems",
    "bind_parameters",
    "check_layer_defaults",
    "is_secret",
    ]


@dataclass(frozen = True, slots = True)
class BoundCall:
    """
    The arguments a command is called with, every value typed by enforced.

    Args:
        args (tuple[Any, ...]): The positionals, in order, a variadic one's spread at the end.
        kwargs (dict[str, Any]): The flags by Python name; those not typed left out (the function's defaults apply).
        layers (tuple[dict[str, Any], ...]): For a class app, the values for each class along the path, the app
            first; those not typed left out (the class's defaults apply). Empty for a function app.
    """
    args: tuple[Any, ...]       # checked against the command's own annotations: Any to a type checker
    kwargs: dict[str, Any]
    layers: tuple[dict[str, Any], ...] = ()


@dataclass(frozen = True, slots = True)
class ValueProblem:
    """
    One value enforced refused, in terms of what the user typed: the parts of its message, not rendered text.

    Args:
        name (str): The parameter's Python name.
        typed_as (str): How the user typed it: a flag's form (`--steps`), a positional's form when typed by name,
            else its name as the help shows it (`<name>`).
        item (int | None): For a list flag or `*args`, which word (0 for the first); `None` for a single value.
        kind (str): enforced's `type` for it: `type`, `invalid`, `missing`, and the rest.
        text (str | None): What was typed; `None` when nothing was, or for a secret.
        expected (str): What enforced expected, as it names it (`int`, `Port`).
        reason (str): enforced's reason for an invalid value (`must be between 1 and 65535`), else its message.
        key (str | None): For a dict flag, the key whose value it is; `None` for any other.
    """
    name: str
    typed_as: str
    item: int | None
    kind: str
    text: str | None
    expected: str
    reason: str
    key: str | None = None


class ValueProblems(Exception):
    """
    The values typed are wrong: every problem at once, found after the scanner accepted the line.

    Args:
        problems (tuple[ValueProblem, ...]): In the order of the parameters.
        spec (CommandSpec): The command the values were checked for.
    """
    def __init__(self, problems: tuple[ValueProblem, ...], spec: CommandSpec) -> None:
        super().__init__("; ".join(f"{problem.typed_as}: {problem.reason}" for problem in problems))
        self.problems: tuple[ValueProblem, ...] = problems
        self.spec: CommandSpec = spec
        return


class EnforcedProblem(TypedDict):
    """One of enforced's problems, an entry of `InvalidDataError.errors()` (pydantic's errors have the same shape)."""
    type: str
    loc: list[str | int]
    msg: str
    input: NotRequired[object]
    ctx: NotRequired[dict[str, object]]


def _copied(text: FlagText) -> object:
    """What was typed for a flag, a list's or a dict's as a new object (enforced converts it, the scanner's stays)."""
    if isinstance(text, list):
        return list(text)
    return dict(text) if isinstance(text, dict) else text


def _problems_of(error: InvalidDataError) -> list[EnforcedProblem]:
    """enforced's problems, typed by their shape."""
    return cast(list[EnforcedProblem], error.errors())


#* One of enforced's problems, the class it is declared in (`None`: the command's own parameters), and its error.
type _Found = tuple[EnforcedProblem, LayerSpec | None, InvalidDataError]


def bind_parameters(spec: CommandSpec, scanned: ScannedCommand) -> BoundCall:
    """
    Turn what was typed into the arguments of the command, through enforced.

    Each positional is given what was typed for it by name, else the next word typed by place; the flags typed, by
    name; what wasn't typed keeps its default. An unannotated parameter is the text, untouched.

    Args:
        spec (CommandSpec): The command.
        scanned (ScannedCommand): What the scanner read, `help` False.

    Raises:
        ValueProblems: Every value enforced refused, and every required flag not given, at once.
        KremyDefinitionError: A default its annotation refuses.
    """
    has_self = _target_has_self(spec)
    #* Every layer checked, every problem gathered before any is reported: one line's problems at once, across the
    #* app, the group and the command.
    found: list[_Found] = []
    try:
        args, kwargs = _DeepLaxValidator.validate_record(_record_spec(spec, scanned, has_self = has_self))
    except InvalidDataError as error:
        found.extend((problem, None, error) for problem in _problems_of(error))
        args, kwargs = (), {}
    layers: list[dict[str, Any]] = []
    for layer in spec.layers:
        try:
            layers.append(_validation_layer(layer, scanned))
        except InvalidDataError as error:
            found.extend((problem, layer, error) for problem in _problems_of(error))
    if found:
        _raise_problems(found, spec, scanned)
    if has_self:
        args = args[1:]     # the stand-in for self, never checked
    return BoundCall(
        args = tuple(args),
        kwargs = dict(kwargs),
        layers = tuple(layers),
        )


def check_layer_defaults(layer: LayerSpec) -> None:
    """
    Check a class's defaults once, when `Main` builds.

    Raises:
        KremyDefinitionError: A default its annotation refuses, about the class.
    """
    try:
        _validation_layer(layer, ScannedCommand(command_sequence = ()))
    except InvalidDataError as error:
        default = next((problem for problem in _problems_of(error) if problem.get("type") == "default"), None)
        if default is not None:
            refusal = KremyDefinitionError(
                f"{layer.cls.__name__}: the default of {_problem_name(default)} doesn't fit its annotation: "
                f"{default['msg']}. Fix the default"
                )
            refusal.about = layer.cls
            raise refusal from None
    return


def _problem_name(problem: EnforcedProblem) -> object:
    """The parameter a problem is about, as `loc` names it, or `?`."""
    return problem["loc"][0] if problem.get("loc") else "?"


def _validation_layer(layer: LayerSpec, scanned: ScannedCommand) -> dict[str, Any]:
    """
    The values typed for one class along the path, checked against its stand-in (its flags as a signature).

    Returns:
        dict[str, Any]: The values for the class's object, by flag name.

    Raises:
        InvalidDataError: Every problem of the layer.
    """
    names = {flag.name for flag in layer.flags}
    typed = {
        name: _copied(text) for name, text in scanned.flags.items() if name in names
        }
    _, kwargs = _DeepLaxValidator.validate_record({
        "object_name": layer.check,
        "record": {flag.name: Any if flag.annotation is UNANNOTATED else flag.annotation for flag in layer.flags},
        "kwargs": typed,
        })
    return dict(kwargs)


def _raise_problems(found: list[_Found], spec: CommandSpec, scanned: ScannedCommand) -> None:
    """
    enforced's problems, of every layer, as kremy reports them: a default its annotation refuses is the developer's;
    the rest every value typed wrong, at once, in the order of the parameters.

    Raises:
        KremyDefinitionError: A default its annotation refuses.
        InvalidDataError: enforced's own, whole, when a problem names no parameter (kremy's bug, never the user's).
        ValueProblems: Otherwise.
    """
    for problem, layer, _ in found:
        if problem.get("type") == "default":
            label = layer.cls.__name__ if layer is not None else function_label(spec.target)
            refusal = KremyDefinitionError(
                f"{label}: the default of {_problem_name(problem)} doesn't fit its annotation: {problem['msg']}. Fix "
                "the default"
                )
            refusal.about = layer.cls if layer is not None else None
            raise refusal
    value_problems: list[ValueProblem] = []
    for problem, _, error in found:
        value_problem = _read_enforced_problem(problem, spec, scanned)
        if value_problem is None:
            raise error     #! loc names no parameter: not a value typed but kremy's own bug, re-raised whole
        value_problems.append(value_problem)
    order = _parameter_order(spec)
    value_problems.sort(key = lambda problem: (order[problem.name], -1 if problem.item is None else problem.item))
    raise ValueProblems(tuple(value_problems), spec)


def _target_has_self(spec: CommandSpec) -> bool:
    """
    Whether the command's target takes `self` first: a method stored in its class, unbound. Its first parameter is
    then positional and neither a positional nor a flag of the command.
    """
    parameters = list(inspect.signature(spec.target).parameters.values())
    if not parameters or parameters[0].kind not in (parameters[0].POSITIONAL_ONLY, parameters[0].POSITIONAL_OR_KEYWORD):
        return False
    return parameters[0].name not in {parameter.name for parameter in (*spec.positionals, *spec.flags)}


def _record(spec: CommandSpec) -> dict[str, object]:
    """Each positional's and own flag's annotation by name, `Any` for an unannotated one (the text, unchecked)."""
    parameters: list[Positional | Flag] = [*spec.positionals, *_own_flags(spec)]
    return {
        parameter.name: Any if parameter.annotation is UNANNOTATED else parameter.annotation
        for parameter in parameters
        }


def _record_spec(spec: CommandSpec, scanned: ScannedCommand, *, has_self: bool) -> dict[str, Any]:
    """
    What `validate_record` checks: the target, the record, and the positionals and typed flags as text.

    Args:
        spec (CommandSpec): The command.
        scanned (ScannedCommand): What was typed.
        has_self (bool): The target takes `self` first: a stand-in (`None`) is given for it, and not checked.
    """
    #* A list flag's texts are a list: enforced converts it to the list, set or tuple the flag is annotated as. Only
    #* the command's own: a class's flags are checked for its object (`_validation_layer`).
    own = {flag.name for flag in _own_flags(spec)}
    kwargs: dict[str, object] = {
        name: _copied(text) for name, text in scanned.flags.items() if name in own
        }
    args: list[object] = [None] if has_self else []
    #* Each positional gets its text typed by name, else the word the scanner filled it with; *args the words after.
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
        }


def _determine_flag_format(parameter: Positional | Flag, scanned: ScannedCommand, item: int | None) -> str:
    """Answers: was it `-t` or `--times` in the terminal?"""
    flag_forms = scanned.flag_forms.get(parameter.name, [])
    if not flag_forms:
        return parameter.form
    return flag_forms[item] if item is not None and item < len(flag_forms) else flag_forms[0]


def _read_enforced_problem(problem: EnforcedProblem, spec: CommandSpec, scanned: ScannedCommand) -> ValueProblem | None:
    """
    One of enforced's problems in terms of what was typed: `loc` read against the spec (`['tags', 1]` is the second
    `--tags`, `['rest', 1]` the second word of `*rest`).

    Returns:
        ValueProblem | None: The problem; `None` when `loc` names no parameter of the command.
    """
    loc = problem.get("loc") or []
    if not loc or not isinstance(loc[0], str):
        return None
    name: str = loc[0]
    parameter: Positional | Flag | None = next(
        (candidate for candidate in (*spec.positionals, *spec.flags) if candidate.name == name),
        None,
        )
    if parameter is None:
        return None
    item = loc[1] if len(loc) > 1 and isinstance(loc[1], int) else None
    key = loc[1] if len(loc) > 1 and isinstance(loc[1], str) else None
    #* As the user typed it: <times> by place, -t or --times by name (a list's item, a dict's pair, by its own word's form).
    by_name = isinstance(parameter, Flag) or name in scanned.named_positionals
    pairs = scanned.flags.get(name)
    place = list(pairs).index(key) if key is not None and isinstance(pairs, dict) and key in pairs else item
    flag_format = _determine_flag_format(parameter, scanned, place) if by_name else f"<{without_trailing_underscore(name)}>"
    typed = problem.get("input")
    #* A secret is never echoed back, whatever was wrong with it.
    text = typed if isinstance(typed, str) and not is_secret(parameter.annotation) else None
    context = problem.get("ctx") or {}
    return ValueProblem(
        name = name,
        typed_as = flag_format,
        item = item,
        kind = str(problem.get("type", "")),
        text = text,
        expected = str(context.get("expected", "")),
        #* enforced's own reason where it has one (an invalid value: "must be between 1 and 65535"), else its message.
        reason = str(context.get("reason") or problem.get("msg", "")),
        key = key,
        )


def _own_flags(spec: CommandSpec) -> tuple[Flag, ...]:
    """The command's own flags: its keyword-only parameters (and plain switches), never a class's attribute."""
    return tuple(flag for flag in spec.flags if flag.of_class is None)


def _parameter_order(spec: CommandSpec) -> dict[str, int]:
    """Each parameter's place: the positionals first, then the flags (keyword-only always come after)."""
    return {parameter.name: index for index, parameter in enumerate((*spec.positionals, *spec.flags))}


def is_secret(annotation: object) -> bool:
    """Whether an annotation is, or holds, a `SecretStr` (inside `Annotated`, a union, or a collection's items)."""
    if annotation is SecretStr or (isinstance(annotation, type) and issubclass(annotation, SecretStr)):
        return True
    if get_origin(annotation) is Annotated:
        return is_secret(get_args(annotation)[0])
    if get_origin(annotation) in (Union, UnionType) or get_args(annotation):
        return any(is_secret(member) for member in get_args(annotation))
    return False
