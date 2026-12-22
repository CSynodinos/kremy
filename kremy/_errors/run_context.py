"""
What is known of a run that went wrong, beyond the problem itself: what its error is worded, placed and drawn from.
"""
from .._spec import CommandSpec, Entry
from .._scan import ScannedCommand
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field


__all__ = ["RunContext"]


@dataclass(frozen = True, slots = True)
class RunContext:
    """
    What wording a problem needs to know about the run it happened in.

    Args:
        argv (tuple[str, ...]): The words after the program's name, as typed (a fix line is made from them).
        program (str): The program's name, as the user types it.
        target (Callable[..., object]): The app's function or class (the traceback starts at it; a refusal's place is
            its definition).
        spec (CommandSpec | None): The command, once the line reached one.
        scanned (ScannedCommand | None): What the scanner read, for a value problem; `None` before it.
        debug (bool): `KREMY_DEBUG` is on: nothing hidden.
        rescan (Callable[[list[str]], object] | None): Reads a command line as the run read its own, raising
            `UsageProblem` if it can't: a `write:` line is shown only if it reads clean. `None`: not checked.
        secret_flags (Mapping[str, Entry]): Everything the app takes a secret by, at any layer, by form
            (`--token`, a group's `--signing-key`, a positional typed by name): its value is hidden wherever it is
            typed, also where the line reaches another command than the one that has it.
    """
    argv: tuple[str, ...]
    program: str
    target: Callable[..., object]
    spec: CommandSpec | None = None
    scanned: ScannedCommand | None = None
    debug: bool = False
    rescan: Callable[[list[str]], object] | None = None
    secret_flags: Mapping[str, Entry] = field(default_factory = dict[str, Entry])
