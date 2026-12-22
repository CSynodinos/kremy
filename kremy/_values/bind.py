"""
The value step: from what the scanner read, every value still text, to the arguments the command is called with.

enforced does all the parsing and checking (`coerce = True` for text, `deep = True` for the items of collections, one
options set for every value read), through `validate_record`, which checks a call without making it: kremy calls the
command itself afterwards, so an `InvalidDataError` raised inside the app's own code is never taken for a wrong
command line. Every value problem is reported at once, in terms of what the user typed. A default its annotation
refuses is the developer's mistake: a `KremyDefinitionError`. A positional of a collection is one word in brackets
(`[a,b,c]`), split into its items here, before enforced reads each.
"""
from .._scan import FlagText, ScannedCommand
from .._spec import (
    UNANNOTATED,
    LayerSpec,
    CommandSpec,
    KremyDefinitionError,
    Flag,
    Positional,
    bracketed,
    bracketed_parts,
    function_label,
    is_secret,
    readable_annotation,
    without_trailing_underscore,
    )
from typing import Any, Final, NotRequired, TypedDict, cast
from dataclasses import dataclass, replace
from enforced import InvalidDataError, with_options
import inspect
import re


#* Enforced lib configuration that parses text and checks collections' items deeply.
_DeepLaxValidator = with_options(coerce = True, deep = True)


__all__ = [
    "BoundCall",
    "ValueProblem",
    "ValueProblems",
    "bind_parameters",
    "brackets_are_read",
    "check_command_defaults",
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
        item (int | None): For a list flag or `*args`, which word (0 for the first), for a positional typed in
            brackets which item; `None` for a single value.
        kind (str): enforced's `type` for it: `type`, `invalid`, `missing`, and the rest; or kremy's own for a
            positional typed in brackets: `brackets` (the word isn't in brackets), `empty` (an item is empty), `count`
            (a fixed-length tuple's items are too few or too many).
        text (str | None): What was typed; `None` when nothing was, or for a secret.
        expected (str): What enforced expected, as it names it (`int`, `Port`).
        reason (str): enforced's reason for an invalid value (`must be between 1 and 65535`), else its message.
        key (str | None): For a dict flag, the key whose value it is; `None` for any other.
        typed_items (int | None): For `count`, how many items were typed; `None` for any other.
    """
    name: str
    typed_as: str
    item: int | None
    kind: str
    text: str | None
    expected: str
    reason: str
    key: str | None = None
    typed_items: int | None = None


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


@dataclass(frozen = True, slots = True)
class _BracketedWords:
    """
    The positionals typed in brackets, split into their items.

    Args:
        items (dict[str, list[str] | tuple[str, ...]]): What enforced reads for each, by name: its items, empty ones
            left out (a tuple's as a tuple, so that its length is checked).
        places (dict[str, tuple[int, ...]]): Each item's place in the word typed, by name: an item enforced refuses is
            reported where the user typed it.
        refused (frozenset[str]): Those whose word kremy refused whole: enforced's problems with them are left out.
        problems (tuple[ValueProblem, ...]): kremy's own problems with them.
    """
    items: dict[str, list[str] | tuple[str, ...]]
    places: dict[str, tuple[int, ...]]
    refused: frozenset[str]
    problems: tuple[ValueProblem, ...]


def _split_brackets(spec: CommandSpec, scanned: ScannedCommand) -> _BracketedWords:
    """
    Each positional of a collection typed, its word split into items: `[a,b,c]` is `a`, `b`, `c`, each without the
    spaces around it, `[]` none. No brackets, an empty item, or a fixed-length tuple's items too few or too many is
    kremy's problem; a word not in brackets is still read as if it were (`a` as `[a]`), so that its items' own problems
    are reported with it, and a fix line that writes it in brackets is never refused again.
    """
    items: dict[str, list[str] | tuple[str, ...]] = {}
    places: dict[str, tuple[int, ...]] = {}
    refused: set[str] = set()
    problems: list[ValueProblem] = []
    for positional in spec.positionals:
        shape = bracketed(positional.annotation)
        if positional.variadic or shape is None:
            continue
        text = scanned.named_positionals.get(positional.name)
        if text is None:
            text = scanned.placed_positionals.get(positional.name)
        if text is None:
            continue
        by_name = positional.name in scanned.named_positionals
        typed_as = (
            _determine_flag_format(positional, scanned, None) if by_name
            else f"<{without_trailing_underscore(positional.name)}>"
            )
        shown = None if is_secret(positional.annotation) else text

        def problem(kind: str, item: int | None = None, typed_items: int | None = None) -> ValueProblem:
            return ValueProblem(
                name = positional.name,
                typed_as = typed_as,
                item = item,
                kind = kind,
                text = shown,
                expected = "",
                reason = "",
                typed_items = typed_items,
                )

        closed, typed_parts = bracketed_parts(text)
        if not closed:
            problems.append(problem("brackets"))
        parts = [part.strip() for part in typed_parts]
        empty = [place for place, part in enumerate(parts) if not part]
        problems.extend(problem("empty", place) for place in empty)
        if shape.fixed and (empty or len(parts) != len(shape.items)):
            if not empty:
                problems.append(problem("count", typed_items = len(parts)))
            refused.add(positional.name)
            continue
        kept = tuple(place for place, part in enumerate(parts) if part)
        values = [parts[place] for place in kept]
        items[positional.name] = tuple(values) if shape.collection is tuple else values
        places[positional.name] = kept
    return _BracketedWords(
        items = items,
        places = places,
        refused = frozenset(refused),
        problems = tuple(problems),
        )


def brackets_are_read(spec: CommandSpec, name: str, text: str) -> bool:
    """
    Whether a bracketed word holds values its positional takes (`[1,2]` for a `list[int]`; never `[1 2]`), on its own:
    before the rest of the line can be read.

    Args:
        spec (CommandSpec): The command.
        name (str): The positional's name.
        text (str): The word (`[1,2]`).
    """
    brackets = _split_brackets(spec, ScannedCommand(command_sequence = (), named_positionals = {name: text}))
    if brackets.problems:
        return False
    annotation = next(positional.annotation for positional in spec.positionals if positional.name == name)

    def stand_in(value: object) -> None:
        return

    try:
        _DeepLaxValidator.validate_record({
            "object_name": stand_in,
            "record": {"value": readable_annotation(annotation)},
            "kwargs": {"value": brackets.items[name]},
            })
    except (InvalidDataError, KremyDefinitionError):
        return False
    return True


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
    brackets = _split_brackets(spec, scanned)
    #* Every layer checked, every problem gathered before any is reported: one line's problems at once, across the
    #* app, the group and the command.
    found: list[_Found] = []
    try:
        args, kwargs = _DeepLaxValidator.validate_record(
            _record_spec(spec, scanned, has_self = has_self, brackets = brackets)
            )
    except InvalidDataError as error:
        found.extend((problem, None, error) for problem in _problems_of(error))
        args, kwargs = (), {}
    layers: list[dict[str, Any]] = []
    for layer in spec.layers:
        try:
            layers.append(_validation_layer(layer, scanned))
        except InvalidDataError as error:
            found.extend((problem, layer, error) for problem in _problems_of(error))
    if found or brackets.problems:
        _raise_problems(found, spec, scanned, brackets)
    if has_self:
        args = args[1:]     # the stand-in for self, never checked
    return BoundCall(
        args = tuple(args),
        kwargs = dict(kwargs),
        layers = tuple(layers),
        )


def check_command_defaults(spec: CommandSpec) -> None:
    """
    Check a command's own defaults once, when `Main` builds: its classes' are `check_layer_defaults`'.

    Raises:
        KremyDefinitionError: A default its annotation refuses.
    """
    #* Nothing typed: what is required is missing, which a build doesn't care about.
    nothing = ScannedCommand(command_sequence = ())
    try:
        _DeepLaxValidator.validate_record(_record_spec(
            spec,
            nothing,
            has_self = _target_has_self(spec),
            brackets = _split_brackets(spec, nothing),
            ))
    except InvalidDataError as error:
        _refuse_wrong_default(_problems_of(error), function_label(spec.target), about = None)
    return


def check_layer_defaults(layer: LayerSpec) -> None:
    """
    Check a class's defaults once, when `Main` builds.

    Raises:
        KremyDefinitionError: A default its annotation refuses, about the class.
    """
    try:
        _validation_layer(layer, ScannedCommand(command_sequence = ()))
    except InvalidDataError as error:
        _refuse_wrong_default(_problems_of(error), layer.cls.__name__, about = layer.cls)
    return


def _refuse_wrong_default(problems: list[EnforcedProblem], label: str, about: type | None) -> None:
    """
    Refuse the first default its annotation refuses, among enforced's problems: the developer's mistake.

    Raises:
        KremyDefinitionError: Naming it, and `about` the class it is in.
    """
    for problem in problems:
        if problem.get("type") == "default":
            refusal = KremyDefinitionError(
                f"{label}: the default of {_problem_name(problem)} doesn't fit its annotation: {problem['msg']}. Fix "
                "the default"
                )
            refusal.about = about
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
        "record": {flag.name: _checked_against(flag) for flag in layer.flags},
        "kwargs": typed,
        })
    return dict(kwargs)


def _raise_problems(
    found: list[_Found],
    spec: CommandSpec,
    scanned: ScannedCommand,
    brackets: _BracketedWords,
    ) -> None:
    """
    enforced's problems, of every layer, as kremy reports them: a default its annotation refuses is the developer's;
    the rest every value typed wrong, at once, with kremy's own of the words typed in brackets, in the order of the
    parameters (an item enforced refused by its place in the word typed).

    Raises:
        KremyDefinitionError: A default its annotation refuses.
        InvalidDataError: enforced's own, whole, when a problem names no parameter (kremy's bug, never the user's).
        ValueProblems: Otherwise.
    """
    for problem, layer, _ in found:
        label = layer.cls.__name__ if layer is not None else function_label(spec.target)
        _refuse_wrong_default([problem], label, about = layer.cls if layer is not None else None)
    value_problems: list[ValueProblem] = list(brackets.problems)
    for problem, _, error in found:
        value_problem = _read_enforced_problem(problem, spec, scanned)
        if value_problem is None:
            raise error     #! loc names no parameter: not a value typed but kremy's own bug, re-raised whole
        if value_problem.name in brackets.refused:
            continue        # its word is refused whole: what enforced made of a stand-in says nothing
        places = brackets.places.get(value_problem.name)
        if places is not None and value_problem.item is not None and value_problem.item < len(places):
            value_problem = replace(value_problem, item = places[value_problem.item])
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
    """
    Each positional's and own flag's annotation by name, as its value is read (`_checked_against`).
    """
    record: dict[str, object] = {}
    for parameter in (*spec.positionals, *_own_flags(spec)):
        record[parameter.name] = _checked_against(parameter)
    return record


def _checked_against(entry: Positional | Flag) -> object:
    """The annotation enforced reads a value by: as its items are read (`Iterable[int]`), `Any` where there is none."""
    return Any if entry.annotation is UNANNOTATED else readable_annotation(entry.annotation)


def _record_spec(
    spec: CommandSpec,
    scanned: ScannedCommand,
    *,
    has_self: bool,
    brackets: _BracketedWords,
    ) -> dict[str, Any]:
    """
    What `validate_record` checks: the target, the record, and the positionals and typed flags as text.

    Args:
        spec (CommandSpec): The command.
        scanned (ScannedCommand): What was typed.
        has_self (bool): The target takes `self` first: a stand-in (`None`) is given for it, and not checked.
        brackets (_BracketedWords): The positionals typed in brackets, split: their items are given instead of the
            word (an empty collection for one refused whole, which holds its place).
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
        value: object = text
        if positional.name in brackets.items:
            value = brackets.items[positional.name]
        elif positional.name in brackets.refused:
            value = []
        #* After a switch made of a plain parameter (it holds the place), or after a default left, by name. One before
        #* / is never left out with another after it: by place only, it is filled first.
        by_place = by_place and not positional.by_name
        if by_place:
            args.append(value)
        else:
            kwargs[positional.name] = value
    return {
        "object_name": spec.target,
        "record": _record(spec),
        "args": args,
        "kwargs": kwargs,
        "skip_first": has_self,
        }


def _determine_flag_format(parameter: Positional | Flag, scanned: ScannedCommand, item: int | None) -> str:
    """
    The form a flag, or a positional typed by name, was typed in (`-t` or `--times`), for a message to name it so; its
    own when it wasn't typed.

    Args:
        parameter (Positional | Flag): The flag, or the positional.
        scanned (ScannedCommand): What was typed.
        item (int | None): Which of the times it was typed is meant (a list's item, a dict's pair); `None` for the first.
    """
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
    secret = is_secret(parameter.annotation)
    text = typed if isinstance(typed, str) and not secret else None
    context = problem.get("ctx") or {}
    #* enforced's own reason where it has one (an invalid value: "must be between 1 and 65535"), else its message.
    reason = str(context.get("reason") or problem.get("msg", ""))
    return ValueProblem(
        name = name,
        typed_as = flag_format,
        item = item,
        kind = str(problem.get("type", "")),
        text = text,
        expected = str(context.get("expected", "")),
        reason = _SECRET_REASON if secret and _quotes(reason, str(typed)) else reason,
        key = key,
        )


#* What stands for a reason that holds part of a secret: an app's own `transform` may quote what it was given.
_SECRET_REASON: Final = "the reason is left out, as it quotes what was typed"


def _quotes(reason: str, typed: str) -> bool:
    """
    Whether a reason holds what was typed or a part of it, whatever its case: a word of it (`found text ("hunter2")`),
    or a piece of one of four letters or more (`hunt... is too well known`).
    """
    reason, typed = reason.lower(), typed.lower()
    if typed and typed in reason:
        return True
    typed_words = set(re.findall(r"\w\w+", typed))
    return any(word in typed_words or (len(word) > 3 and word in typed) for word in re.findall(r"\w\w+", reason))


def _own_flags(spec: CommandSpec) -> tuple[Flag, ...]:
    """The command's own flags: its keyword-only parameters (and plain switches), never a class's attribute."""
    return tuple(flag for flag in spec.flags if flag.of_class is None)


def _parameter_order(spec: CommandSpec) -> dict[str, int]:
    """Each parameter's place: the positionals first, then the flags (keyword-only always come after)."""
    return {parameter.name: index for index, parameter in enumerate((*spec.positionals, *spec.flags))}
