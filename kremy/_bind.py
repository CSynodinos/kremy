"""
The value step: from what the scanner read, every value still text, to the arguments the command is called with.

enforced does all the parsing and checking (`coerce = True` for text, `deep = True` for the items of collections),
through `validate_record`, which checks a call without making it: kremy calls the command itself afterwards (M4), so
an `InvalidDataError` raised inside the app's own code is never taken for a wrong command line. Every value problem
is reported at once, each mapped from enforced's `loc` to what the user typed.
A blueprint for now (`PLAN_function_app.md`, M3; `PLAN_cli.md`, "Values: enforced").
"""
from ._scan import ScannedCommand
from ._spec import CommandSpec
from enforced import validate_record
from dataclasses import dataclass
from typing import Any


__all__ = [
    "BoundCall",
    "ValueProblem",
    "ValueProblems",
    "bind_arguments",
    ]


@dataclass(frozen = True, slots = True)
class BoundCall:
    """
    The arguments a command is called with, every value typed by enforced: `spec.target(*args, **kwargs)` (a
    method's target is bound to its object first, M4 and the class app).

    Args:
        args (tuple[object, ...]): The positionals, in order, a variadic one's spread at the end.
        kwargs (dict[str, object]): The flags by Python name, those not typed left out (the function's defaults
            apply, as Python applies them).
    """
    args: tuple[object, ...]
    kwargs: dict[str, object]


@dataclass(frozen = True, slots = True)
class ValueProblem:
    """
    One value enforced refused, in terms of what the user typed: the parts of its message, not rendered text (the
    wording is Slice 2, `PLAN_cli.md`, "Values: enforced").

    Args:
        name (str): The parameter's Python name (`steps`, `services`).
        typed_as (str): How the user typed it: a flag's form (`--steps`), a positional's name in capitals (`NAME`).
        item (int | None): For a list flag, which occurrence (0 for the first `--tags`); for `*args`, which of its
            words; `None` for a single value.
        kind (str): enforced's `type` for it: `type`, `invalid`, `missing`, and the rest (`e.errors()`).
        text (str | None): What was typed, or `None` when nothing was (a required flag not given).
        expected (str): What enforced expected, as it names it (`int`, `Port`): the help's wording of types (M5)
            turns it into what the user meets.
        reason (str): enforced's `msg`, kept whole, so that nothing is lost when no rewording fits.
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


def bind_arguments(spec: CommandSpec, scanned: ScannedCommand, /) -> BoundCall:
    """
    Turn what was typed into the command's arguments, through enforced.

    The positionals are given in order (a variadic one's words spread after the others), the typed flags by name;
    what wasn't typed keeps the function's default, checked by enforced as any default. An unannotated parameter is
    text, passed through untouched (decision 3). A list, set or tuple flag's texts arrive as a list, which enforced
    converts (`enforced>=0.2.1` reports a failing item by its place).

    Args:
        spec (CommandSpec): The command, as for the scan.
        scanned (ScannedCommand): What the scanner read, `help` False.

    Returns:
        BoundCall: The arguments, typed.

    Raises:
        ValueProblems: Every value enforced refused, and every required flag not given, at once.
    """
    raise NotImplementedError("PLAN_function_app.md, M3")


def _record(spec: CommandSpec, /) -> dict[str, object]:
    """
    The record `validate_record` checks the call against: each positional's and flag's annotation by Python name,
    `Any` for an unannotated one (text passed through, nothing checked).

    Args:
        spec (CommandSpec): The command.

    Returns:
        dict[str, object]: Parameter name -> annotation.
    """
    raise NotImplementedError("PLAN_function_app.md, M3")


def _validate_record_spec(spec: CommandSpec, scanned: ScannedCommand, /) -> dict[str, Any]:
    """
    What is given to `validate_record`: the target, the record, the positionals and typed flags as text, and the
    options (`coerce = True`, `deep = True`; `skip_first = True` for a method, whose unbound target has `self`).

    Args:
        spec (CommandSpec): The command.
        scanned (ScannedCommand): What was typed.

    Returns:
        dict[str, Any]: A `RecordSpec` for `validate_record`.
    """
    raise NotImplementedError("PLAN_function_app.md, M3")


def _problem_from(entry: dict[str, Any], spec: CommandSpec, scanned: ScannedCommand, /) -> ValueProblem:
    """
    One of enforced's problems (an entry of `e.errors()`) in terms of what was typed.

    `loc` is read against the spec: `['steps']` is the flag `--steps`; `['tags', 1]` the second `--tags`; `['name']`
    the positional `NAME`; for `*args`, its index among the variadic words. Still to verify in enforced: `loc` for an
    item of `*args`, and for a `Transform` parameter.

    Args:
        entry (dict[str, Any]): `{"type", "loc", "msg", "input", "ctx"}`, from `InvalidDataError.errors()`.
        spec (CommandSpec): The command.
        scanned (ScannedCommand): What was typed, for the text of a value.

    Returns:
        ValueProblem: The problem, its parts ready for `ErrorDisplay`.
    """
    raise NotImplementedError("PLAN_function_app.md, M3")
