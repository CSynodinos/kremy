"""
The scanner: from the words of a command line to what was typed, as text, before any value is read.

A pure function of the spec and argv: no printing, no exit, no enforced, no environment. It reads on past a usage
problem wherever it knows how many words the problem took, so every problem of a line is reported at once; it stops
where reading on would be guesswork (a flag it can't place, a word that names no command).
"""
from ._spec import (
    REQUIRED,
    AppSpec,
    CommandSpec,
    Flag,
    GroupSpec,
    Node,
    Positional,
    command_key,
    flag_form,
    forms_of,
    without_trailing_underscore,
    )
from dataclasses import dataclass, field, replace
from collections.abc import Iterable
from itertools import groupby
from typing import Final, Literal, NamedTuple
import difflib
import re

__all__ = [
    "FlagText",
    "ProblemKind",
    "ScannedCommand",
    "UsageProblem",
    "flag_table",
    "is_switch",
    "looks_like_flag",
    "plugin_on_path",
    "scan_app",
    "scan_commandspec",
    "split_flag_word",
    ]


#* What a flag was given as: a switch typed (True), a value's text, a list's texts, a dict's pairs, in the order typed.
type FlagText = bool | int | str | list[str] | dict[str, str]

#* Every usage problem the scanner reports. Those marked "path" are met only before a class app's command.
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
    "flag_too_early",           # path: a flag that isn't the app's, before or inside the path
    "foreign_flag",             # path: a flag of another branch (--region is a flag of "deploy", not of "status")
    "unknown_command",          # path: a word that names no command or group
    "broken_plugin",            # path: the name of a plugin that is disabled (its reason is the fix)
    "missing_command",          # path: the line stops at a group, or at the app
    "private_command",          # path: "_notify" is a private method of "deploy"
    ]


@dataclass(frozen = True, slots = True)
class ScannedCommand:
    """
    What a command line typed, every value still as text.

    Args:
        command_sequence (tuple[str, ...]): The words that reach the command; empty for a function app.
        positionals (tuple[str, ...]): The words typed by place, in order (a variadic one's included).
        flags (dict[str, FlagText]): The flags typed, by Python name: `True` for a switch, the text for a value, the
            texts in order for a list, the pairs in order for a dict.
        help (bool): `--help` or `-h` was typed: nothing else is read, and the other fields hold only the path so far.
        version (str): `--version` was typed on a plugin's path: what it prints (`mycli-cache 0.4.1`); nothing else is
            read. Empty otherwise.
        named_positionals (dict[str, str]): The positionals typed by name (`--name Ana`), in the order typed.
        placed_positionals (dict[str, str]): Which positional each word typed by place filled, in the signature's
            order (`*args` left out): kept as the scanner fills them, so the binder and the messages never work it
            out again. Derived from the rest, so left out of equality.
        flag_forms (dict[str, list[str]]): How each flag, or positional typed by name, was typed (`-t`, `--times`), once
            per time, in the order typed: a message names what the user wrote. Left out of equality.
    """
    command_sequence: tuple[str, ...]
    positionals: tuple[str, ...] = ()
    flags: dict[str, FlagText] = field(default_factory = dict[str, FlagText])
    help: bool = False
    version: str = ""
    named_positionals: dict[str, str] = field(default_factory = dict[str, str])
    placed_positionals: dict[str, str] = field(default_factory = dict[str, str], compare = False)
    flag_forms: dict[str, list[str]] = field(default_factory = dict[str, list[str]], compare = False)


class UsageProblem(Exception):
    """
    Something is wrong in the command line: the user's mistake, found before any value is read.

    It holds the parts of its message, not rendered text: `ErrorDisplay` words it and draws it.

    Args:
        kind (ProblemKind): Which rule the line broke.
        word (str): The word it broke it at, as typed (`--regoin`), or empty when nothing was typed (too few).
        spec (Node): What it was read against: the command, or for a problem of the path the app or the group the
            line had reached.
        fix (str): The word or words to write instead, or empty when there is none to offer.
        at (int): Where the word is in argv, when the scanner knows it; else -1.
        line (tuple[str, ...]): The whole line to write, as words, when the fix moves a word (`flag_too_early`).
        owners (tuple[str, ...]): For `foreign_flag`, the commands or groups whose flag it is (`deploy run`).
        start (int): Where the command's own words start in argv (after the path; 0 for a function app).
        moved (int): For `flag_too_early`, how many words move (the flag, and its value).
        value (str): For a dict flag's problems, what was typed after the flag (`REGION`), or the key given twice.
        also (tuple[UsageProblem, ...]): On a line's first problem, every problem found after it, in the order
            typed: the line raises its first problem, which carries the rest.
    """
    def __init__(
        self,
        kind: ProblemKind,
        word: str,
        spec: Node,
        fix: str = "",
        *,
        at: int = -1,
        line: tuple[str, ...] = (),
        owners: tuple[str, ...] = (),
        start: int = 0,
        moved: int = 0,
        value: str = "",
        also: "tuple[UsageProblem, ...]" = (),
        ) -> None:
        super().__init__(f"{kind}: {word}" + (f" (write {fix})" if fix else ""))
        self.kind: ProblemKind = kind
        self.word: str = word
        self.spec: Node = spec
        self.fix: str = fix
        self.at: int = at
        self.line: tuple[str, ...] = line
        self.owners: tuple[str, ...] = owners
        self.start: int = start
        self.moved: int = moved
        self.value: str = value
        self.also: tuple[UsageProblem, ...] = also
        return


def scan_commandspec(
    spec: CommandSpec,
    argv: list[str],
    *,
    elsewhere: dict[str, Flag | Positional] | None = None,
    ) -> ScannedCommand:
    """
    Read a command line against a command.

    Each word is one of: `--` (every word after it is a positional); `--help` or `-h` (help, at once, nothing else
    read); a flag, `--name` or `-x`, its value after `=` or in the next word (which may not look like a flag), `_`
    read as `-`; short switches bundled (`-lq` is `-l -q`); a negative number (`-5`), a value; anything else a
    positional (`-` alone too). A positional typed by
    name takes a value as a value flag does, and the words typed by place fill the positionals left, in order.

    Args:
        spec (CommandSpec): The command.
        argv (list[str]): Its words (for a class app, those after the path).
        elsewhere (dict[str, Flag | Positional] | None): For a class app, every flag the app declares anywhere: a
            flag of another branch is read past by its own kind, not given up on.

    Returns:
        ScannedCommand: The positionals and flags as text, or `help = True`.

    Raises:
        UsageProblem: The line's first problem, every other one in its `also`.
    """
    words = list(argv)
    #* Help anywhere before `--` wins: nothing else on the line is read.
    help_boundary = words.index("--") if "--" in words else len(words)
    if any(word in _HELP for word in words[:help_boundary]):
        return ScannedCommand(command_sequence = spec.command_sequence, help = True)

    positionals: list[str] = []
    flags: dict[str, FlagText] = {}
    named_positionals: dict[str, str] = {}
    flag_forms: dict[str, list[str]] = {}
    table = flag_table(spec)
    problems: list[UsageProblem] = []
    stopped = False                                     # once reading on would be guesswork
    only_positionals = False
    index = 0
    while index < len(words):
        at = index
        word = words[index]
        index += 1
        if word == "--" and not only_positionals:
            only_positionals = True
            continue
        if only_positionals or not looks_like_flag(word):
            positionals.append(word)
            continue
        form, value = split_flag_word(word)
        if form in _HELP:
            #* Help typed as written was found before the loop: here it is --help_ (help, as from_ is --from), or
            #* it has a value, which help never takes.
            if value is None:
                return ScannedCommand(command_sequence = spec.command_sequence, help = True)
            problems.append(UsageProblem(
                kind = "help_value",
                word = word,
                spec = spec,
                fix = form,
                at = at,
                ))
            continue
        entry = table.get(form)
        if entry is not None:
            index = _read_named(
                spec = spec,
                entry = entry,
                word = word,
                value = value,
                words = words,
                index = index,
                flags = flags,
                named_positionals = named_positionals,
                flag_forms = flag_forms,
                problems = problems,
                )
            continue
        if value is None and (bundle := _switch_bundle(form, table)) is not None:
            _read_bundle(
                spec = spec,
                bundle = bundle,
                word = word,
                index = index,
                flags = flags,
                flag_forms = flag_forms,
                problems = problems,
                )
            continue
        misread = _unknown_flag_problem(
            spec = spec,
            word = word,
            form = form,
            table = table,
            elsewhere = elsewhere,
            )
        misread.problem.at = at
        problems.append(misread.problem)
        if misread.problem.kind in _ONE_WORD:
            continue
        meant = misread.meant
        if meant is None or _would_guess(
            problem = misread.problem,
            meant = meant,
            form = form,
            value = value,
            words = words,
            index = index,
            elsewhere = elsewhere,
            ):
            #* Whether the next word is its value can't be known: stop here, never guess.
            stopped = True
            break
        taken = _value_word_count(meant, value, words, index)
        if isinstance(meant, Positional) and meant in spec.positionals:
            #* Counted as filled: its fix types it (by name, or in its place), so it is no "too few" as well.
            named_positionals[meant.name] = words[index] if taken else (value or "")
        index += taken

    if not stopped:
        try:
            _check_positional_count(spec, positionals, named_positionals)
        except UsageProblem as problem:
            problems.append(problem)
    if problems:
        raise _first_with_rest(problems)
    #* Which positional each word by place filled, recorded where they are filled.
    open_slots = [p.name for p in spec.positionals if not p.variadic and p.name not in named_positionals]
    return ScannedCommand(
        command_sequence = spec.command_sequence,
        positionals = tuple(positionals),
        flags = flags,
        named_positionals = named_positionals,
        placed_positionals = dict(zip(open_slots, positionals)),
        flag_forms = flag_forms,
        )


def _read_named(
    spec: Node,
    entry: Flag | Positional,
    word: str,
    value: str | None,
    words: list[str],
    index: int,
    flags: dict[str, FlagText],
    named_positionals: dict[str, str],
    flag_forms: dict[str, list[str]],
    problems: list[UsageProblem],
    ) -> int:
    """
    A word that names a flag, or a positional typed by name: a switch alone, a value after `=` or in the next word, a
    list gathered. What it gave is added to `flags` or `named_positionals`, a problem to `problems`.

    Args:
        spec (Node): What the line is read against (a problem's).
        entry (Flag | Positional): What the word named.
        word (str): The word as typed.
        value (str | None): What followed `=`, if anything.
        words (list[str]): The words read.
        index (int): The place after the word.
        flags (dict[str, FlagText]): The flags read so far.
        named_positionals (dict[str, str]): The positionals typed by name so far.
        flag_forms (dict[str, list[str]]): How each was typed so far; this word's form is added.
        problems (list[UsageProblem]): The line's problems.

    Returns:
        int: The place after the flag (and its value).
    """
    at = index - 1
    #* A fix keeps the form typed: -v stays -v, never --verbose.
    typed = split_flag_word(word)[0]
    spellings = typed if typed != entry.form else _flag_spellings(entry)
    flag_forms.setdefault(entry.name, []).append(typed)

    def problem(kind: ProblemKind, fix: str, typed_value: str = "") -> UsageProblem:
        return UsageProblem(
            kind = kind,
            word = word,
            spec = spec,
            fix = fix,
            at = at,
            value = typed_value,
            )

    #* Typed a third time or more, it is still one mistake: reported once, at the second.
    again = len(flag_forms[entry.name]) == 2
    if is_switch(entry):
        if value is not None:
            problems.append(problem("switch_value", spellings))
        elif entry.name in flags and again:
            problems.append(problem("given_twice", spellings))
        flags[entry.name] = 1 if isinstance(entry, Flag) and entry.kind == "count" else True
        return index
    if value is None:
        #* The next word is the value unless it looks like a flag: --region --verbose is never region "--verbose".
        if index == len(words) or looks_like_flag(words[index]):
            problems.append(problem("missing_value", f"{typed}=VALUE"))
            return index
        value = words[index]
        index += 1
    if isinstance(entry, Positional):
        if entry.name in named_positionals and again:
            problems.append(problem("given_twice", spellings))
        named_positionals[entry.name] = value
    elif entry.kind == "list":
        gathered = flags.setdefault(entry.name, [])
        assert isinstance(gathered, list)
        gathered.append(value)
    elif entry.kind == "dict":
        #* One KEY=VALUE, split at the first =: the value may hold more of them, or be empty.
        key, equals, text = value.partition("=")
        pairs = flags.setdefault(entry.name, {})
        assert isinstance(pairs, dict)
        if not equals:
            problems.append(problem("pair_no_equals", f"{value}=VALUE", value))
        elif not key:
            problems.append(problem("pair_no_key", f"KEY={text}", value))
        elif key in pairs:
            problems.append(problem("pair_key_twice", "", key))
        else:
            pairs[key] = text
    elif entry.name in flags:
        if again:
            problems.append(problem("given_twice", spellings))
    else:
        flags[entry.name] = value
    return index


def _first_with_rest(problems: list[UsageProblem]) -> UsageProblem:
    """A line's first problem, carrying every one after it (`also`): the one to raise."""
    first = problems[0]
    first.also = tuple(problems[1:])
    return first


def _would_guess(
    problem: UsageProblem,
    meant: Flag | Positional,
    form: str,
    value: str | None,
    words: list[str],
    index: int,
    elsewhere: dict[str, Flag | Positional] | None,
    ) -> bool:
    """
    Whether reading past a misspelled flag would be a guess: its closest flag is a switch, but a word that isn't a
    flag follows it (`--lod yes`), which may well be the value meant. A flag that is another branch's by its exact
    name, one typed with the wrong dashes, or one with a value after `=` is known.

    Args:
        problem (UsageProblem): The word's problem.
        meant (Flag | Positional): What the scanner would read it as.
        form (str): The word's name in flag form.
        value (str | None): What followed `=`, if anything.
        words (list[str]): The words read.
        index (int): The place after the word.
        elsewhere (dict[str, Flag | Positional] | None): Every flag of a class app.
    """
    if problem.kind != "unknown_flag" or form in (elsewhere or {}) or value is not None:
        return False
    return is_switch(meant) and index < len(words) and words[index] != "--" and not looks_like_flag(words[index])


def _value_word_count(entry: Flag | Positional, value: str | None, words: list[str], index: int) -> int:
    """
    How many words after a flag word are its value: none for a switch or a value after `=`, else the next word
    unless there is none or it looks like a flag.
    """
    if is_switch(entry) or value is not None:
        return 0
    return 1 if index < len(words) and not looks_like_flag(words[index]) else 0


def _closest_name(word: str, candidates: Iterable[str]) -> str:
    """
    The candidate closest to a word typed, ignoring case (`CONFIG` finds `config`), or empty. The names stay
    case-sensitive: the match is a fix, never a second spelling.

    Args:
        word (str): As typed, in the candidates' form (a command's key, a flag's form).
        candidates (Iterable[str]): The names it may have meant.
    """
    lowered: dict[str, str] = {}
    for candidate in candidates:
        lowered.setdefault(candidate.lower(), candidate)
    match = difflib.get_close_matches(word.lower(), list(lowered), n = 1)
    return lowered[match[0]] if match else ""


#* The most a counted flag counts to: -vvv.
_MOST_COUNTED: Final = 3

#* The problems whose word is one word, with no value after it to read past.
_ONE_WORD: Final = frozenset({"glued_value", "negated_switch"})

_HELP: Final = ("--help", "-h")
_VERSION: Final = "--version"
#* A dash then a digit (or a dot and a digit) is a value, never a flag: a flag's name can't start with a digit. So
#* -5, -.5, -1e3, and -1_000, -0x1F and -5abc too: enforced says whether the value is a number.
_NUMBER_LIKE: Final = re.compile(r"-\.?\d.*", re.DOTALL)


def flag_table(spec: Node) -> dict[str, Flag | Positional]:
    """
    Everything that can be typed by name, by its form (`--dry-run`, `--name`): every flag, and every positional that
    can be typed by name.
    """
    named: list[Flag | Positional] = [positional for positional in spec.positionals if positional.form]
    return {typed: entry for entry in (*named, *spec.flags) for typed in forms_of(entry)}


def split_flag_word(word: str) -> tuple[str, str | None]:
    """
    A flag word taken apart: its name in flag form, the dashes as typed (`--dry_run=x` is `("--dry-run", "x")`,
    `-n` is `("-n", None)`), and the value after `=`, if any (`--name=` gives the empty text).
    """
    dashes = "--" if word.startswith("--") else "-"
    name, equals, value = word[len(dashes):].partition("=")
    return f"{dashes}{without_trailing_underscore(name).replace('_', '-')}", (value if equals else None)


def looks_like_flag(word: str) -> bool:
    """Whether a word is read as a flag: it starts with `-`, and is neither `-` alone nor like a negative number."""
    return word.startswith("-") and word != "-" and _NUMBER_LIKE.fullmatch(word) is None


def _switch_bundle(form: str, table: dict[str, Flag | Positional]) -> list[tuple[str, Flag | Positional]] | None:
    """
    The switches a bundled word names (`-lv` is `-l` and `-v`), each with its letter, in the order typed; `None` when
    the word is no bundle of short switches: a letter that is no short switch of this command, a value after `=`, or
    one letter (which names no flag, so is left to the other rules).
    """
    if not form.startswith("-") or form.startswith("--") or len(form) < 3:
        return None
    bundle: list[tuple[str, Flag | Positional]] = []
    for letter in form[1:]:
        entry = table.get(f"-{letter}")
        if entry is None or not is_switch(entry):
            return None
        bundle.append((letter, entry))
    return bundle


def _read_bundle(
    spec: Node,
    bundle: list[tuple[str, Flag | Positional]],
    word: str,
    index: int,
    flags: dict[str, FlagText],
    flag_forms: dict[str, list[str]],
    problems: list[UsageProblem],
    ) -> None:
    """
    The switches of a bundled word (`-lv` is `-l -v`), each read as if typed alone, in order. A switch takes no word, so
    the place is kept. A counted flag's letters side by side (`-vv`) are one count, up to three; the same letter
    apart (`-vlv`) is the flag typed twice.

    Args:
        spec (Node): What the line is read against (a problem's).
        bundle (list[tuple[str, Flag | Positional]]): Each letter of the word, with its switch.
        word (str): The word as typed.
        index (int): The place after the word.
        flags (dict[str, FlagText]): The flags read so far.
        flag_forms (dict[str, list[str]]): How each was typed so far.
        problems (list[UsageProblem]): The line's problems.
    """
    for letter, run in groupby(bundle, key = lambda item: item[0]):
        switches = list(run)
        entry = switches[0][1]
        counted = isinstance(entry, Flag) and entry.kind == "count"
        #* A run of a plain switch is the switch typed again and again; a counted flag's run is read once.
        for _ in range(1 if counted else len(switches)):
            _read_named(
                spec = spec,
                entry = entry,
                word = f"-{letter}",
                value = None,
                words = [],
                index = index,
                flags = flags,
                named_positionals = {},
                flag_forms = flag_forms,
                problems = problems,
                )
        if not counted or len(switches) == 1:
            continue
        assert isinstance(entry, Flag)
        if len(switches) > _MOST_COUNTED:
            capped = word.replace(letter * len(switches), letter * _MOST_COUNTED)
            problems.append(UsageProblem(
                kind = "count_too_high",
                word = word,
                spec = spec,
                fix = capped,
                at = index - 1,
                value = letter,
                ))
        flags[entry.name] = min(len(switches), _MOST_COUNTED)


def _switches_then_value(
    form: str,
    word: str,
    table: dict[str, Flag | Positional],
    ) -> tuple[str, Flag | Positional] | None:
    """
    A bundle of short switches ending in a short value flag (`-qn`): what to write instead (`-q -n`, the value after
    it), and the value flag. `None` for anything else, and for a word with a value after `=`.
    """
    if not form.startswith("-") or form.startswith("--") or len(form) < 3 or "=" in word:
        return None
    last = table.get(f"-{form[-1]}")
    if last is None or is_switch(last):
        return None
    leading = form[1:-1]
    for letter in leading:
        entry = table.get(f"-{letter}")
        if entry is None or not is_switch(entry):
            return None
    return " ".join([*(f"-{letter}" for letter in leading), f"-{form[-1]}"]), last


def is_switch(entry: Flag | Positional) -> bool:
    """Whether what a name was typed for takes no value. A positional typed by name always takes one."""
    return isinstance(entry, Flag) and entry.kind in ("switch", "count")


def _flag_spellings(entry: Flag | Positional) -> str:
    """How a flag can be typed, for a fix: `--dry-run or --dry_run`, `--from or --from_`, `--verbose`, `-n`."""
    as_written = f"--{entry.name}"
    if len(entry.form) > 2 and as_written != entry.form:
        return f"{entry.form} or {as_written}"
    return entry.form


def _with_value(spelling: str, entry: Flag | Positional, word: str) -> str:
    """A spelling with the value typed after `=` in `word` kept, unless the flag is a switch, which takes none."""
    _, equals, value = word.partition("=")
    return f"{spelling}={value}" if equals and not is_switch(entry) else spelling


def _dash_count_fix(entry: Flag | Positional, word: str) -> str:
    """
    The word to write for a flag typed with the wrong number of dashes, a value after `=` kept (`-region=eu` gives
    `--region=eu`), except for a switch, which takes none.
    """
    spellings = _flag_spellings(entry)
    _, equals, value = word.partition("=")
    if not equals or is_switch(entry):
        return spellings
    return " or ".join(f"{spelling}={value}" for spelling in spellings.split(" or "))


class _Misread(NamedTuple):
    """A flag word that names no flag: its problem, and what it was read as (`None`: nobody's, so stop there)."""
    problem: UsageProblem
    meant: Flag | Positional | None


def _unknown_flag_problem(
    spec: Node,
    word: str,
    form: str,
    table: dict[str, Flag | Positional],
    *,
    elsewhere: dict[str, Flag | Positional] | None = None,
    ) -> _Misread:
    """
    The problem with a flag word that names no flag: the wrong number of dashes, bundled or glued short flags, a
    negated switch, a positional typed by place only typed as a flag, or a name that isn't there (the closest offered).

    Args:
        spec (Node): The command (or the app, or a group, before the command).
        word (str): The word as typed.
        form (str): Its name in flag form.
        table (dict[str, Flag | Positional]): What can be typed by name, by form.
        elsewhere (dict[str, Flag | Positional] | None): Every flag of a class app, for a name another branch has.
    """
    dashes, name = ("--", form[2:]) if form.startswith("--") else ("-", form[1:])
    if dashes == "--" and len(name) == 1 and f"-{name}" in table:
        #* --v for -v (a one-letter name, or a short one): the fix is -v, as typed with one dash.
        entry = table[f"-{name}"]
        if entry.form != f"-{name}":
            return _Misread(UsageProblem("dash_count", word, spec, fix = _with_value(f"-{name}", entry, word)), entry)
        return _Misread(UsageProblem("dash_count", word, spec, fix = _dash_count_fix(entry, word)), entry)
    if dashes == "-" and len(name) > 1:
        if f"--{name}" in table:
            entry = table[f"--{name}"]
            return _Misread(UsageProblem("dash_count", word, spec, fix = _dash_count_fix(entry, word)), entry)
        first = table.get(f"-{name[0]}")
        if first is not None and not is_switch(first):
            #* The value as typed, not as the name was read (`_` kept): -nmy_file is -n my_file, never -n my-file.
            glued = word[2:]
            fixed = f"-{name[0]}={glued}" if looks_like_flag(glued) else f"-{name[0]} {glued}"
            return _Misread(UsageProblem("glued_value", word, spec, fix = fixed), None)
    #* --no-verbose for the switch --verbose: a switch is off unless typed, so the word is left out; never
    #* "write --verbose", which turns on what was meant off.
    switch = table.get(f"--{name[3:]}") if dashes == "--" and name.startswith("no-") else None
    if switch is not None and is_switch(switch):
        return _Misread(UsageProblem("negated_switch", word, spec, fix = switch.form), None)
    if (ended := _switches_then_value(form, word, table)) is not None:
        fixed, last = ended
        return _Misread(UsageProblem("bundled_value", word, spec, fix = fixed), last)
    #* Only one typed by place only can be here: one that can be typed by name is in the table.
    by_place = {flag_form(positional.name): positional for positional in spec.positionals if not positional.form}
    positional = by_place.get(f"--{name}") or by_place.get(f"-{name}")
    if positional is not None:
        return _Misread(UsageProblem("positional_as_flag", word, spec), positional)
    closest = _closest_name(form, table)
    #* Read past by what it names elsewhere in the app, else by the flag offered: either way its value goes with it.
    meant = (elsewhere or {}).get(form) or (table[closest] if closest else None)
    problem = UsageProblem(
        kind = "unknown_flag",
        word = word,
        spec = spec,
        fix = _flag_spellings(table[closest]) if closest else "",
        )
    return _Misread(problem, meant)


def _check_positional_count(
    spec: CommandSpec,
    positionals: list[str],
    named_positionals: dict[str, str],
    ) -> None:
    """
    Refuse too few or too many words typed by place. They fill the positionals not typed by name, in order (Python
    puts the required ones first); the rest go to `*args`, if there is one.

    Raises:
        UsageProblem: `too_few` (its fix the missing ones as the help names them, `<name> <times>`), or `too_many`
            (at the first extra word).
    """
    fixed = [positional for positional in spec.positionals if not positional.variadic]
    variadic = len(fixed) < len(spec.positionals)
    open_slots = [positional for positional in fixed if positional.name not in named_positionals]
    required = sum(positional.default is REQUIRED for positional in open_slots)
    if len(positionals) < required:
        missing = " ".join(
            f"<{without_trailing_underscore(positional.name)}>" for positional in open_slots[len(positionals):required]
            )
        raise UsageProblem("too_few", "", spec, fix = missing)
    if not variadic and len(positionals) > len(open_slots):
        raise UsageProblem("too_many", positionals[len(open_slots)], spec)
    return


def scan_app(app: AppSpec, argv: list[str]) -> ScannedCommand:
    """
    Read a class app's command line: the app's flags before the path, the path to a command, then the command's own
    words (`scan_commandspec`, with every flag of its path).

    The path comes first, nothing between its words; every flag after the command, in any order; the app's flags may
    also come before the path (given before and after, one is given twice, a list's gathered in order). `--help`
    anywhere before `--` is the help of the path typed so far.

    Args:
        app (AppSpec): The app, as `Main` put it together.
        argv (list[str]): The words after the program's name.

    Returns:
        ScannedCommand: Its `command_sequence` the path read (to a command, or as far as it went for help).

    Raises:
        UsageProblem: The line's first problem, every other one in its `also`.
    """
    words = list(argv)
    end = words.index("--") if "--" in words else len(words)
    if (version := _plugin_version_asked(app, words[:end])) is not None:
        return version
    if any(word in _HELP for word in words[:end]):
        return ScannedCommand(command_sequence = _help_path(app, words[:end]), help = True)

    problems: list[UsageProblem] = []
    entries = _every_entry(app)
    before: dict[str, FlagText] = {}
    before_flag_forms: dict[str, list[str]] = {}
    index = _read_flags_before_path(
        app = app,
        words = words,
        entries = entries,
        before = before,
        before_flag_forms = before_flag_forms,
        problems = problems,
        )
    command, index = _read_path(
        app = app,
        words = words,
        index = index,
        entries = entries,
        problems = problems,
        )
    scanned = _read_command_words(
        app = app,
        command = command,
        words = words,
        index = index,
        entries = entries,
        problems = problems,
        )
    flags = _with_flags_before_path(
        app = app,
        command = command,
        words = words,
        index = index,
        end = end,
        before = before,
        after = scanned.flags,
        problems = problems,
        )
    if problems:
        raise _first_with_rest(problems)
    #* In the order typed: before the path, then after the command (a list's items are gathered so).
    flag_forms = {
        name: [*before_flag_forms.get(name, []), *scanned.flag_forms.get(name, [])]
        for name in (*before_flag_forms, *scanned.flag_forms)
        }
    return replace(scanned, flags = flags, flag_forms = flag_forms)


def plugin_on_path(app: AppSpec, words: list[str]) -> str:
    """
    The plugin a line is about: the first command or group on its path when it is a plugin, a disabled one included,
    else empty. Words that name nothing are no plugin's (the line is refused when it is scanned).
    """
    try:
        path = _help_path(app, words[: words.index("--") if "--" in words else len(words)])
    except UsageProblem as problem:
        return problem.word if problem.kind == "broken_plugin" else ""
    return path[0] if path and path[0] in app.plugins else ""


def _plugin_version_asked(app: AppSpec, words: list[str]) -> ScannedCommand | None:
    """
    `--version` on a plugin's path, ahead of any help word (the first of them wins): what it prints, nothing else read.
    `None` when it isn't typed, the line is not about a plugin, or the plugin has no version (then `--version` is read
    as any word, and refused as no flag).

    Raises:
        UsageProblem: `--version=x`: it takes no value, as `--help` takes none.
    """
    if not app.plugin_versions:
        return None
    asked = next((word for word in words if word in _HELP or word == _VERSION or word.startswith(f"{_VERSION}=")), None)
    if asked is None or asked in _HELP:
        return None
    plugin = plugin_on_path(app, words)
    if plugin not in app.plugin_versions:
        return None
    if asked != _VERSION:
        raise UsageProblem("help_value", asked, app, fix = _VERSION, at = words.index(asked))
    return ScannedCommand(command_sequence = _help_path(app, words), version = app.plugin_versions[plugin])


def _read_flags_before_path(
    app: AppSpec,
    words: list[str],
    entries: dict[str, Flag | Positional],
    before: dict[str, FlagText],
    before_flag_forms: dict[str, list[str]],
    problems: list[UsageProblem],
    ) -> int:
    """
    The app's flags before the path (only they can be there: only they mean one thing everywhere), added to `before`,
    how each was typed to `before_flag_forms`.

    Returns:
        int: Where the path starts.

    Raises:
        UsageProblem: Every problem so far, at a flag that is nobody's.
    """
    table = flag_table(app)
    index = 0
    while index < len(words) and words[index] != "--" and looks_like_flag(words[index]):
        word = words[index]
        form, value = split_flag_word(word)
        if form in _HELP:
            #* Help alone was found before: this one has a value.
            problems.append(UsageProblem(
                kind = "help_value",
                word = word,
                spec = app,
                fix = form,
                at = index,
                ))
            index += 1
            continue
        entry = table.get(form)
        if entry is None and value is None and (bundle := _switch_bundle(form, table)) is not None:
            index += 1                                  # -lq before the command: the app's switches, one at a time
            _read_bundle(
                spec = app,
                bundle = bundle,
                word = word,
                index = index,
                flags = before,
                flag_forms = before_flag_forms,
                problems = problems,
                )
            continue
        if not isinstance(entry, Flag):
            index = _read_past_misplaced(
                app = app,
                node = app,
                words = words,
                index = index,
                entries = entries,
                problems = problems,
                )
            continue
        index = _read_named(
            spec = app,
            entry = entry,
            word = word,
            value = value,
            words = words,
            index = index + 1,
            flags = before,
            named_positionals = {},
            flag_forms = before_flag_forms,
            problems = problems,
            )
    return index


def _read_path(
    app: AppSpec,
    words: list[str],
    index: int,
    entries: dict[str, Flag | Positional],
    problems: list[UsageProblem],
    ) -> tuple[CommandSpec, int]:
    """
    The path, a word at a time, to a command; a misspelled name with a close one is read on as that one.

    Returns:
        tuple[CommandSpec, int]: The command, and where its own words start.

    Raises:
        UsageProblem: Every problem so far, where the path can't go on.
    """
    node: AppSpec | GroupSpec = app
    while True:
        if index == len(words) or words[index] == "--":
            problems.append(UsageProblem(
                kind = "missing_command",
                word = "",
                spec = node,
                fix = f"<{'|'.join(node.commands)}>",
                at = index,
                ))
            raise _first_with_rest(problems)
        word = words[index]
        if looks_like_flag(word):
            index = _read_past_misplaced(
                app = app,
                node = node,
                words = words,
                index = index,
                entries = entries,
                problems = problems,
                )
            continue
        found = node.commands.get(command_key(word))
        if found is None:
            if word in node.private:
                problems.append(UsageProblem("private_command", word, node, at = index))
                raise _first_with_rest(problems)
            if (broken := _broken_plugin(node, word)) is not None:
                problems.append(UsageProblem("broken_plugin", word, node, fix = broken, at = index))
                raise _first_with_rest(problems)
            close = _closest_name(command_key(word), node.commands)
            problems.append(UsageProblem(
                kind = "unknown_command",
                word = word,
                spec = node,
                fix = close,
                at = index,
                ))
            if not close:
                raise _first_with_rest(problems)
            found = node.commands[close]
        index += 1
        if isinstance(found, CommandSpec):
            return found, index
        node = found


def _broken_plugin(node: AppSpec | GroupSpec, word: str) -> str | None:
    """
    The sentence for a word that names a disabled plugin (its label, and why), or `None` when it names none: only the
    app has plugins, and a name is matched as a command's is (`my-cache` is `my_cache`).
    """
    if not isinstance(node, AppSpec):
        return None
    key = command_key(word)
    found = next((plugin for plugin in node.broken if command_key(plugin.name) == key), None)
    if found is None:
        return None
    #* The reason's fix is the plugin author's; the user of the app can update or remove the plugin.
    user = f". If it is not yours, update or uninstall {found.distribution}" if found.distribution else ""
    return f"{found.label} is disabled: {found.reason}" + ("" if "uninstall" in found.reason else user)


def _read_command_words(
    app: AppSpec,
    command: CommandSpec,
    words: list[str],
    index: int,
    entries: dict[str, Flag | Positional],
    problems: list[UsageProblem],
    ) -> ScannedCommand:
    """
    The command's own words, from `index`, every flag of its path among them; a flag of another branch is worded as
    such (`foreign_flag`).

    Raises:
        UsageProblem: Every problem of the line, when the command's words have any.
    """
    try:
        return scan_commandspec(command, words[index:], elsewhere = entries)
    except UsageProblem as first:
        for problem in (first, *first.also):
            if problem.kind == "unknown_flag" and (owners := _owners_of(app, command, problem.word)):
                problem = UsageProblem(
                    kind = "foreign_flag",
                    word = problem.word,
                    spec = command,
                    owners = owners,
                    at = problem.at,
                    )
            problem.start = index
            if problem.at >= 0:
                problem.at += index                         # from the command's words to the whole line's
            problems.append(problem)
        raise _first_with_rest(problems)


def _with_flags_before_path(
    app: AppSpec,
    command: CommandSpec,
    words: list[str],
    index: int,
    end: int,
    before: dict[str, FlagText],
    after: dict[str, FlagText],
    problems: list[UsageProblem],
    ) -> dict[str, FlagText]:
    """
    The command's flags with the app's typed before the path: a list's or a dict's gathered in the order typed, any other given
    on both sides a `given_twice` problem (at its word after the command).

    Args:
        app (AppSpec): The app.
        command (CommandSpec): The command.
        words (list[str]): The line.
        index (int): Where the command's own words start.
        end (int): Where `--` is, or the line's end.
        before (dict[str, FlagText]): The flags typed before the path.
        after (dict[str, FlagText]): The flags typed after the command.
        problems (list[UsageProblem]): The line's problems.
    """
    flags = dict(after)
    for name, text in before.items():
        typed_after = flags.get(name)
        if typed_after is None:
            flags[name] = text
        elif isinstance(text, list) and isinstance(typed_after, list):
            flags[name] = [*text, *typed_after]
        elif isinstance(text, dict) and isinstance(typed_after, dict):
            twice = next((key for key in text if key in typed_after), None)
            flags[name] = {**text, **typed_after}
            if twice is not None:
                flag = next(entry for entry in app.flags if entry.name == name)
                again = next(
                    position for position in range(index, end)
                    if looks_like_flag(words[position]) and split_flag_word(words[position])[0] in forms_of(flag)
                    )
                problems.append(UsageProblem(
                    kind = "pair_key_twice",
                    word = words[again],
                    spec = command,
                    at = again,
                    start = index,
                    value = twice,
                    ))
        else:
            flag = next(entry for entry in app.flags if entry.name == name)
            again = next(
                position for position in range(index, end)
                if looks_like_flag(words[position]) and split_flag_word(words[position])[0] in forms_of(flag)
                )
            problems.append(UsageProblem(
                kind = "given_twice",
                word = words[again],
                spec = command,
                fix = _flag_spellings(flag),
                at = again,
                start = index,
                ))
    return flags


def _read_past_misplaced(
    app: AppSpec,
    node: AppSpec | GroupSpec,
    words: list[str],
    index: int,
    entries: dict[str, Flag | Positional],
    problems: list[UsageProblem],
    ) -> int:
    """
    A flag word before the command that isn't one of the app's flags, its problem added (`_misplaced_flag`).

    Returns:
        int: The place after it (and its value).

    Raises:
        UsageProblem: Every problem so far, when the flag is nobody's: reading on would be a guess.
    """
    skipped = _misplaced_flag(
        app = app,
        node = node,
        words = words,
        index = index,
        entries = entries,
        )
    problems.append(skipped.problem)
    if skipped.taken is None:
        raise _first_with_rest(problems)
    return index + skipped.taken


class _Skipped(NamedTuple):
    """A flag word misplaced: its problem, and how many words it took (`None`: nobody's, so stop there)."""
    problem: UsageProblem
    taken: int | None


def _misplaced_flag(
    app: AppSpec,
    node: AppSpec | GroupSpec,
    words: list[str],
    index: int,
    entries: dict[str, Flag | Positional],
    ) -> _Skipped:
    """
    The problem with a flag word before the command: one the app declares nowhere (worded as at a command: unknown,
    the wrong dashes, bundled, glued), or one it declares, too early (`flag_too_early`), with the line that moves it,
    and its value, to the end.

    Args:
        app (AppSpec): The app.
        node (AppSpec | GroupSpec): Where the path had got to.
        words (list[str]): The line.
        index (int): Where the flag word is.
        entries (dict[str, Flag | Positional]): Every flag of the app.
    """
    word = words[index]
    form, value = split_flag_word(word)
    anywhere = entries.get(form)
    if anywhere is None and value is None and _switch_bundle(form, entries) is not None:
        #* -dl before the command, both switches of the app's: moved whole, as one flag typed too early is.
        moved = [*words[:index], *words[index + 1:]]
        at = moved.index("--") if "--" in moved else len(moved)
        problem = UsageProblem(
            kind = "flag_too_early",
            word = word,
            spec = node,
            at = index,
            line = (*moved[:at], word, *moved[at:]),
            moved = 1,
            )
        return _Skipped(problem, 1)
    if anywhere is None:
        problem, meant = _unknown_flag_problem(node, word, form, flag_table(node))
        problem.at = index
        if problem.kind in _ONE_WORD:
            return _Skipped(problem, 1)
        if meant is None or _would_guess(
            problem = problem,
            meant = meant,
            form = form,
            value = value,
            words = words,
            index = index + 1,
            elsewhere = entries,
            ):
            return _Skipped(problem, None)
        return _Skipped(problem, 1 + _value_word_count(meant, value, words, index + 1))
    count = 1
    takes_value = value is None and not is_switch(anywhere)
    if takes_value and index + 1 < len(words) and words[index + 1] != "--" and not looks_like_flag(words[index + 1]):
        count = 2
    moved = [*words[:index], *words[index + count:]]
    at = moved.index("--") if "--" in moved else len(moved)
    line = (*moved[:at], *words[index:index + count], *moved[at:])
    problem = UsageProblem(
        kind = "flag_too_early",
        word = word,
        spec = node,
        at = index,
        line = line,
        moved = count,
        )
    return _Skipped(problem, count)


def _every_entry(app: AppSpec) -> dict[str, Flag | Positional]:
    """Everything the app lets be typed by name anywhere, by form: the app's, every group's and every command's."""
    entries: dict[str, Flag | Positional] = {}
    for node in _every_node(app):
        for form, entry in flag_table(node).items():
            entries.setdefault(form, entry)
    return entries


def _every_node(app: AppSpec) -> list[Node]:
    """The app, then each group and each command, in the order declared."""
    nodes: list[Node] = [app]
    for entry in app.commands.values():
        nodes.append(entry)
        if isinstance(entry, GroupSpec):
            nodes.extend(entry.commands.values())
    return nodes


def _owners_of(app: AppSpec, command: CommandSpec, word: str) -> tuple[str, ...]:
    """
    The groups and commands whose own flag a word names, when the command it was typed after has none of that name:
    `("deploy",)` for a group's flag, `("deploy run",)` for a command's. The app's are every command's, so never
    another's.
    """
    form = split_flag_word(word)[0]
    owners: list[str] = []
    for node in _every_node(app):
        if node is command or isinstance(node, AppSpec):
            continue
        if any(form in forms_of(entry) for entry in _own_entries(node)):
            owners.append(" ".join(node.command_sequence))
    return tuple(dict.fromkeys(owners))


def _own_entries(node: CommandSpec | GroupSpec) -> list[Flag | Positional]:
    """
    What a group or a command declares itself, typed by name: a group's attributes; a command's keyword-only
    parameters, its positionals typed by name, and a command class's attributes.
    """
    from ._classes import is_command_class

    if isinstance(node, GroupSpec):
        return [flag for flag in node.flags if flag.of_class is node.target]
    inner = node.layers[-1].cls if node.layers else None
    own_class = inner if inner is not None and is_command_class(inner) else None
    return [
        *(positional for positional in node.positionals if positional.form),
        *(flag for flag in node.flags if flag.of_class is None or flag.of_class is own_class),
        ]


def _help_path(app: AppSpec, words: list[str]) -> tuple[str, ...]:
    """
    How far the path goes on a line asking for help: every word that names the next group or command, flags (and
    their values) skipped, until a command is reached (`mycli deploy -h` is deploy's help). A word before the command
    that names nothing is refused as it is without `--help`: the help of something else is never shown for it.

    Args:
        app (AppSpec): The app.
        words (list[str]): The words before `--`.

    Raises:
        UsageProblem: `unknown_command` (its fix the closest) or `private_command`.
    """
    entries = _every_entry(app)
    node: Node = app
    path: list[str] = []
    index = 0
    while index < len(words):
        word = words[index]
        index += 1
        if looks_like_flag(word):
            form, value = split_flag_word(word)
            if form in _HELP or form == _VERSION:
                continue                                    # the help or the version asked for: no flag to read past
            entry = entries.get(form) or (entries.get(close) if (close := _closest_name(form, entries)) else None)
            follows = value is None and index < len(words) and not looks_like_flag(words[index])
            if follows and (entry is None or (form not in entries and is_switch(entry))):
                #* A flag that is nobody's, or misspelled near a switch, before a word: that word may be its value
                #* or the path; which can't be known, so the help is of as far as the path is known (never a guess).
                break
            if follows and entry is not None and not is_switch(entry):
                index += 1                                  # its value
            continue
        if isinstance(node, CommandSpec):
            break
        found = node.commands.get(command_key(word))
        if found is None:
            if word in node.private:
                raise UsageProblem("private_command", word, node, at = index - 1)
            if (broken := _broken_plugin(node, word)) is not None:
                raise UsageProblem("broken_plugin", word, node, fix = broken, at = index - 1)
            raise UsageProblem(
                kind = "unknown_command",
                word = word,
                spec = node,
                fix = _closest_name(command_key(word), node.commands),
                at = index - 1,
                )
        path.append(command_key(word))
        node = found
    return tuple(path)
