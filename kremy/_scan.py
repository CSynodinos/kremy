"""
The scanner: from the words of a command line to what was typed, as text, before any value is read.

A pure function of the spec and argv: no printing, no exit, no enforced, no environment. It stops at the first usage
problem (after a word it can't place, the rest would be guesswork), and leaves every value as text for enforced.
A blueprint for now (`PLAN_function_app.md`, M2; the grammar is `PLAN_cli.md`, "The scanner").
"""
from ._spec import CommandSpec, Flag
from dataclasses import dataclass, field
from typing import Literal

__all__ = [
    "ProblemKind",
    "Scanned",
    "UsageProblem",
    "scan",
    ]


#* What a flag was given as: a switch typed (True), a value's text, a list's texts in the order typed.
type FlagText = bool | str | list[str]

#* Every usage problem the scanner reports, one sentence each (their wording is Slice 2). Those marked "path" are met
#* only once a class app has words before the command.
type ProblemKind = Literal[
    "unknown_flag",             # --regoin: not a flag of this command (closest names offered, never a private one)
    "dash_count",               # --x (one letter takes one dash), -verbose (a word takes two)
    "bundled",                  # -vq: write -v -q
    "glued_value",              # -n5: write -n 5
    "switch_value",             # --verbose=yes: a switch is typed alone
    "missing_value",            # --region at the end, or followed by a word that looks like a flag
    "given_twice",              # --region eu --region us, or --dry-run --dry_run (one flag, two spellings)
    "too_few",                  # "greet" needs NAME
    "too_many",                 # "greet" takes 1 positional argument (NAME), got 2: a b
    "positional_as_flag",       # --name Ana, where name is a positional
    "flag_too_early",           # path: a flag that isn't the app's, before or inside the path
    "foreign_flag",             # path: a flag of another branch (--region is a flag of "deploy", not of "status")
    "unknown_command",          # path: a word that names no command or group
    "missing_command",          # path: the line stops at a group, or at the app
    "private_command",          # path: "_notify" is a private method of "deploy"
    ]


@dataclass(frozen = True, slots = True)
class Scanned:
    """
    What a command line typed, every value still text.

    Args:
        command_sequence (tuple[str, ...]): The words that reached the command; `()` for a function app.
        positionals (tuple[str, ...]): The positional words, in the order typed (a variadic one's included).
        flags (dict[str, FlagText]): By the flag's Python name (`dry_run`), only the flags that were typed: `True` for
            a switch, the text for a value, the texts in order for a list.
        help (bool): `--help` or `-h` was typed somewhere: nothing else on the line is read, and the other fields hold
            only the command sequence typed so far.
    """
    command_sequence: tuple[str, ...]
    positionals: tuple[str, ...] = ()
    flags: dict[str, FlagText] = field(default_factory = dict)
    help: bool = False


class UsageProblem(Exception):
    """
    The command line is wrong: the user's mistake, found before any value is read.

    It holds the parts of its message, not rendered text: `ErrorDisplay` (Slice 2) words it and draws it. Until then,
    `str()` of it is a plain stand-in.

    Args:
        kind (ProblemKind): Which rule the line broke.
        word (str): The word it broke it at, as typed (`--regoin`, `-vq`), or empty when nothing was typed (too few).
        spec (CommandSpec): The command it was read against, for the usage line and the names a fix can offer.
        fix (str): The command line or word to write instead, or empty when there is none to offer.
    """

    def __init__(self, kind: ProblemKind, word: str, spec: CommandSpec, fix: str = "") -> None:
        super().__init__(f"{kind}: {word}" + (f" (write {fix})" if fix else ""))
        self.kind: ProblemKind = kind
        self.word = word
        self.spec = spec
        self.fix = fix
        return


def scan(spec: CommandSpec, argv: list[str], /) -> Scanned:
    """
    Read a command line against one command's spec.

    Each word, in order, is one of (`PLAN_cli.md`, "The scanner"; no path for a function app):
        * `--`: every word after it is a positional;
        * `--help` / `-h`: help, at once; nothing else is read;
        * `--name` or `--name=value` (two letters or more), `-x` or `-x=value` (one letter); a `_` in the name is read
          as `-`, so `--dry_run` and `--dry-run` are one flag;
        * a negative number (`-5`, `-.5`): a value, never a flag (a name can't start with a digit);
        * anything else: a positional.

    A value flag takes what follows `=`, else the next word, which may not look like a flag. A switch takes neither.
    A list flag is repeated and gathers in the order typed.

    Args:
        spec (CommandSpec): The command, from `get_function_spec` (later, the one the path reaches).
        argv (list[str]): The words after the program's name.

    Returns:
        Scanned: The positionals and flags as text, or `help = True`.

    Raises:
        UsageProblem: At the first word the line can't be read past, or when the positionals are too few or too many.
    """
    raise NotImplementedError("PLAN_function_app.md, M2")


def _flag_table(spec: CommandSpec, /) -> dict[str, Flag]:
    """
    Every flag of the command by its form (`--dry-run`, `-n`), the one the scanner looks a typed name up in.

    Args:
        spec (CommandSpec): The command.

    Returns:
        dict[str, Flag]: The flags, keyed by `Flag.form`; a typed name is read through `_read_name` first.
    """
    raise NotImplementedError("PLAN_function_app.md, M2")


def _read_name(word: str, /) -> tuple[str, str | None]:
    """
    A flag word taken apart: its name in flag form (`_` read as `-`) and the value after `=`, if any.

    Args:
        word (str): A word that starts with `-` and isn't `--` or a negative number (`--dry_run=x`, `-n`).

    Returns:
        tuple[str, str | None]: `("--dry-run", "x")`, `("-n", None)`; `--name=` gives the empty text, not `None`.
    """
    raise NotImplementedError("PLAN_function_app.md, M2")


def _is_negative_number(word: str, /) -> bool:
    """
    Whether a word is a negative number (`-5`, `-.5`, `-1e3`): a value, never a flag.

    Args:
        word (str): A word that starts with `-`.
    """
    raise NotImplementedError("PLAN_function_app.md, M2")
