"""
What the scanner returns: a command line as text (`ScannedCommand`), or what is wrong with it (`UsageProblem`, one
of the kinds of `ProblemKind`), the first problem carrying the rest.
"""
from .._spec import Node
from dataclasses import dataclass, field, replace
from typing import Literal


__all__ = [
    "chain_problems",
    "FlagText",
    "ProblemKind",
    "ScannedCommand",
    "UsageProblem",
    ]


#* What a flag was given as: a switch typed (True), how many times a counted one was (`-vv` is 2), a value's text, a
#* list's texts, a dict's pairs, in the order typed.
type FlagText = bool | int | str | list[str] | dict[str, str]

#* Every usage problem the scanner reports. Those marked "path" are met only before a class app's command, the one
#* marked "class app" only on a class app's line, before the command or after it.
type ProblemKind = Literal[
    "unknown_flag",             # --regoin: not a flag of this command (closest names offered, never a private one)
    "negated_switch",           # --no-verbose, for the switch --verbose: off unless typed, so the word is left out
    "dash_count",               # --x (one letter takes one dash), -verbose (a word takes two)
    "count_too_high",           # -vvvv: a counted flag counts to three at most, so write -vvv
    "bundled_value",            # -qn 3: write -q -n 3 (a value flag ends a bundle: its value is the next word)
    "glued_value",              # -n5: write -n 5
    "switch_value",             # --verbose=yes: a switch is typed alone
    "help_value",               # --help=x, -h=x (and --version=x, when the app has a version): typed alone
    "missing_value",            # --region at the end, or followed by a word that looks like a flag
    "pair_no_equals",           # --env REGION: a dict flag's word is KEY=VALUE
    "pair_no_key",              # --env =eu: nothing before the =
    "pair_key_twice",           # --env A=1 --env A=2
    "given_twice",              # --region eu --region us, or --dry-run --dry_run (one flag, two spellings); a positional
                                # named twice (--name a --name b)
    "too_few",                  # "greet" needs <name>
    "too_many",                 # "greet" takes 1 positional argument (NAME), got 2: a b
    "positional_as_flag",       # --name Ana, where name is a positional typed by place only (before /, or *args)
    "split_list",               # [1, 2] unquoted: the shell split a positional's bracketed word at its spaces
    "flag_too_early",           # path: a flag that isn't the app's, before or inside the path
    "foreign_flag",             # class app: a flag of another branch (--region is a flag of "deploy", not of "status")
    "unknown_command",          # path: a word that names no command or group
    "disabled_plugin",          # path: the name of a plugin that is disabled
    "missing_command",          # path: the line stops at a group, or at the app
    "private_command",          # path: "_notify" is a private method of "deploy"
    ]


@dataclass(frozen = True, slots = True)
class ScannedCommand:
    """
    What a command line typed, every value still as text.

    Args:
        path (tuple[str, ...]): The words that reach the command; empty for a function app.
        words_by_place (tuple[str, ...]): The words typed by place, in order (a variadic one's included).
        flags (dict[str, FlagText]): The flags typed, by Python name: `True` for a switch, the text for a value, the
            texts in order for a list, the pairs in order for a dict.
        help (bool): `--help`, `-h` or `--help-all` was typed: nothing else is read, and the other fields hold only the
            path so far.
        help_all (bool): The help was asked for with `--help-all`: what is hidden is listed too, marked.
        version (str): `--version` was typed on a plugin's path: what it prints (`mycli-cache 0.4.1`); nothing else is
            read. Empty otherwise.
        positionals_by_name (dict[str, str]): The positionals typed by name (`--name Ana`), in the order typed.
        positionals_by_place (dict[str, str]): Which positional each word typed by place filled, in the signature's
            order (`*args` left out): kept as the scanner fills them, so the binder and the messages never work it
            out again. Derived from the rest, so left out of equality.
        flag_forms (dict[str, list[str]]): How each flag, or positional typed by name, was typed (`-t`, `--times`), once
            per time, in the order typed: a message names what the user wrote. Left out of equality.
    """
    path: tuple[str, ...]
    words_by_place: tuple[str, ...] = ()
    flags: dict[str, FlagText] = field(default_factory = dict[str, FlagText])
    help: bool = False
    help_all: bool = False
    version: str = ""
    positionals_by_name: dict[str, str] = field(default_factory = dict[str, str])
    positionals_by_place: dict[str, str] = field(default_factory = dict[str, str], compare = False)
    flag_forms: dict[str, list[str]] = field(default_factory = dict[str, list[str]], compare = False)


@dataclass(eq = False)
class UsageProblem(Exception):
    """
    Something is wrong in the command line: the user's mistake, found before any value is read.

    It holds the parts of its message, not rendered text: `sentence_and_fix` words it.

    Args:
        kind (ProblemKind): Which rule the line broke.
        word (str): The word it broke it at, as typed (`--regoin`), or empty when nothing was typed (too few).
        node (Node): What it was read against: the command, or for a problem of the path the app or the group the
            line had reached.
        fix (tuple[str, ...]): The words to write instead (`-q`, `-n`, `5` for `-qn5`), empty when there is none to
            offer; for what is missing, its placeholders (`<name>`).
        word_index (int): Where the word is in argv, when the scanner knows it; else -1.
        command_start (int): Where the command's own words start in argv (after the path; 0 for a function app).
        word_count (int): How many words of the line it is about: a flag typed too early and its value, or the pieces
            of a list the shell split.
        owners (tuple[str, ...]): For `foreign_flag`, the commands or groups whose flag it is (`deploy run`).
        typed_value (str): The value typed: after a dict flag (`REGION`), glued to its flag (`5` of `-n5`), or a
            counted flag's letters (`vvvv`).
        key (str): For `pair_key_twice`, the key.
        positional (str): For `split_list`, the positional's name.
        reason (str): For `disabled_plugin`, the sentence that says why.
        later_problems (tuple[UsageProblem, ...]): On a line's first problem, every problem found after it, in the
            order typed: the line raises its first problem, which carries the rest.
    """
    kind: ProblemKind
    word: str
    node: Node
    fix: tuple[str, ...] = ()
    word_index: int = -1
    command_start: int = 0
    word_count: int = 1
    owners: tuple[str, ...] = ()
    typed_value: str = ""
    key: str = ""
    positional: str = ""
    reason: str = ""
    later_problems: "tuple[UsageProblem, ...]" = ()

    def __str__(self) -> str:
        return f"{self.kind}: {self.word}" + (f" (write {' '.join(self.fix)})" if self.fix else "")


def chain_problems(problems: list[UsageProblem]) -> UsageProblem:
    """
    A line's first problem, carrying every one after it (`later_problems`): the one to raise. They are put in the order
    typed here, whatever the order they were found in; what the line lacks (`too_few`) has no place in it and comes last.
    """
    first, *rest = sorted(problems, key = lambda problem: (problem.word_index < 0, problem.word_index))
    return replace(first, later_problems = tuple(rest))
