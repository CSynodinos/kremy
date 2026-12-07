"""
The scanner: from the words of a command line to what was typed, as text, before any value is read.

A pure function of the spec and argv: no printing, no exit, no enforced, no environment. It reads on past a usage
problem wherever it knows how many words the problem took, so every problem of a line is reported at once (kremy
0.1.2, A2); it stops where reading on would be guesswork (a flag it can't place, a word that names no command). It
leaves every value as text for enforced.
`PLAN_function_app.md`, M2 (the grammar is `PLAN_cli.md`, "The scanner"): the simplest version that follows the
grammar, for a command with no path.
"""
from ._spec import REQUIRED, AppSpec, CommandSpec, Flag, GroupSpec, Node, Positional, command_key, flag_form
from dataclasses import dataclass, field, replace
from collections.abc import Iterable
from typing import Final, Literal
import difflib
import re

__all__ = [
    "ProblemKind",
    "ScannedCommand",
    "UsageProblem",
    "scan_app",
    "scan_commandspec",
    ]


#* What a flag was given as: a switch typed (True), a value's text, a list's texts in the order typed.
type FlagText = bool | str | list[str]

#* Every usage problem the scanner reports, one sentence each (their wording is Slice 2). Those marked "path" are met
#* only once a class app has words before the command.
type ProblemKind = Literal[
    "unknown_flag",             # --regoin: not a flag of this command (closest names offered, never a private one)
    "negated_switch",           # --no-verbose, for the switch --verbose: off unless typed, so the word is left out
    "dash_count",               # --x (one letter takes one dash), -verbose (a word takes two)
    "bundled",                  # -vq: write -v -q
    "glued_value",              # -n5: write -n 5
    "switch_value",             # --verbose=yes: a switch is typed alone
    "help_value",               # --help=x, -h=x (and --version=x, when the app has a version): typed alone
    "missing_value",            # --region at the end, or followed by a word that looks like a flag
    "given_twice",              # --region eu --region us, or --dry-run --dry_run (one flag, two spellings); a positional
                                # named twice (--name a --name b)
    "too_few",                  # "greet" needs <name>
    "too_many",                 # "greet" takes 1 positional argument (NAME), got 2: a b
    "positional_as_flag",       # --name Ana, where name is a positional typed by place only (before /, or *args)
    "flag_too_early",           # path: a flag that isn't the app's, before or inside the path
    "foreign_flag",             # path: a flag of another branch (--region is a flag of "deploy", not of "status")
    "unknown_command",          # path: a word that names no command or group
    "missing_command",          # path: the line stops at a group, or at the app
    "private_command",          # path: "_notify" is a private method of "deploy"
    ]


@dataclass(frozen = True, slots = True)
class ScannedCommand:
    """
    What a command line typed, every value still as text.

    Args:
        command_sequence (tuple[str, ...]): The sequence of subcommand names leading to this command (e.g.
            `("deploy", "image")`); empty for a top-level function app.
        positionals (tuple[str, ...]): The words typed by place, in order (a variadic one's included): they fill the
            positionals not typed by name, in the signature's order.
        flags (dict[str, FlagText]): By the flag's Python name (`dry_run`), only the flags that were typed: `True` for
            a switch, the text for a value, the texts in order for a list.
        help (bool): `--help` or `-h` was typed somewhere in the command: nothing else on the line is read, and the
            other fields hold only the command sequence typed so far.
        named_positionals (dict[str, str]): The positionals typed by name (`--name Ana`), by Python name, the text
            as typed, in the order typed.
        placed_positionals (dict[str, str]): Which positional each word typed by place filled, by Python name, in the
            signature's order (`*args` left out: its words are those after them): the record the binder and the
            trap's hint read, kept as the scanner fills them, never worked out again (`PLAN_errors.md`, "Decided",
            3). Derived from the fields above and the spec, so left out of equality.
    """
    command_sequence: tuple[str, ...]
    positionals: tuple[str, ...] = ()
    flags: dict[str, FlagText] = field(default_factory = dict)
    help: bool = False
    named_positionals: dict[str, str] = field(default_factory = dict)
    placed_positionals: dict[str, str] = field(default_factory = dict, compare = False)


class UsageProblem(Exception):
    """
    Something is wrong in the command line input: user's mistake, found before any value is read.

    It holds the parts of its message, not rendered text: `ErrorDisplay` words it and draws it. Until then,
    `str()` of it is a plain stand-in.

    Args:
        kind (ProblemKind): Which rule the line broke.
        word (str): The word it broke it at, as typed (`--regoin`, `-vq`), or empty when nothing was typed (too few).
        spec (Node): The command it was read against, for the usage line and the names a fix can offer; for a
            problem of the path, the app or the group the line had reached.
        fix (str): The command line or word to write instead, or empty when there is none to offer.
        at (int): Where the word is in argv, when the scanner knows it (the path's problems); else -1.
        start (int): Where the command's own words start in argv (after the path; 0 for a function app): a fix
            line looks for the word from there.
        line (tuple[str, ...]): The whole line to write, as words, when the fix moves a word (`flag_too_early`).
        owners (tuple[str, ...]): For `foreign_flag`, the commands or groups whose flag it is (`deploy`,
            `deploy run`).

    Two more are set by the scanner: `moved`, how many words `flag_too_early` moves (the flag, and its value); and
    `also`, on the first problem of a line, every problem found after it, in the order typed (kremy 0.1.2, A2): the
    line raises its first problem, which carries the rest.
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
        ) -> None:
        super().__init__(
            f"{kind}: {word}" + (f" (write {fix})" if fix else "")
            )
        self.kind: ProblemKind = kind
        self.word: str = word
        self.spec: Node = spec
        self.fix: str = fix
        self.at: int = at
        self.line: tuple[str, ...] = line
        self.owners: tuple[str, ...] = owners
        self.start: int = 0
        self.moved: int = 0
        self.also: tuple[UsageProblem, ...] = ()
        return


def scan_commandspec(
    spec: CommandSpec,
    argv: list[str],
    /,
    *,
    elsewhere: dict[str, Flag | Positional] | None = None,
    ) -> ScannedCommand:
    """
    Read a command line against a command's spec.

    Each word, in order, is one of (`PLAN_cli.md`, "The scanner"; no path for a function app):
        * `--`: every word after it is a positional;
        * `--help` / `-h`: help, at once; nothing else is read (`--help=x` is refused: help takes no value);
        * `--name` or `--name=value` (two letters or more), `-x` or `-x=value` (one letter); a `_` in the name is read
            as `-`, so `--dry_run` and `--dry-run` are one flag;
        * a negative number (`-5`, `-.5`): a value, never a flag (a name can't start with a digit);
        * anything else: a positional (`-` alone too: the usual name for stdin).

    A value flag takes what follows `=`, else the next word, which may not look like a flag. A switch takes neither.
    A list flag is repeated and gathers in the order typed. A positional typed by name (`--name Ana`, not before `/`
    nor `*args`) takes a value as a value flag does; the words typed by place then fill the positionals left, in
    order (`greet --name Ana 3` gives `times` 3; the owner, 2026-11-29).

    Args:
        spec (CommandSpec): The command, from `get_function_spec` (later, the one the path reaches).
        argv (list[str]): The words after the program's name.
        elsewhere (dict[str, Flag | Positional] | None): For a class app's command, every flag the app declares
            anywhere (`_every_entry`): a flag of another branch is then read past by its own kind, not given up on.

    Returns:
        ScannedCommand: The positionals and flags as text, or `help = True`.

    Raises:
        UsageProblem: The line's first problem, every other one in its `also`: each word that can't be read, and
            too few or too many positionals (unless the line was given up on at a flag that is nobody's).
    """
    all_words = list(argv)
    #* Help anywhere before `--` wins: nothing else on the line is read.
    help_boundary = all_words.index("--") if "--" in all_words else len(all_words)
    if any(word in _HELP for word in all_words[:help_boundary]):
        return ScannedCommand(command_sequence = spec.command_sequence, help = True)

    #* Prepare the flag table and storage for positionals and flags.
    positionals: list[str] = []
    flags: dict[str, FlagText] = {}
    named_positionals: dict[str, str] = {}
    flags_table: dict[str, Flag | Positional] = _create_flag_table(spec)
    #* Every problem of the line, in the order typed (A2); `stopped` once reading on would be guesswork.
    problems: list[UsageProblem] = []
    stopped = False
    only_positionals = False
    index = 0
    while index < len(all_words):
        at = index
        word: str = all_words[index]
        index += 1
        if word == "--" and not only_positionals:
            only_positionals = True
            continue
        if only_positionals or not _word_looks_like_flag(word):
            positionals.append(word)
            continue
        form, value = _extract_flag_info_from_word(word)
        if form in _HELP:
            #* Help typed as written was found before the loop: here it is --help_ (help, as from_ is --from), or
            #* it has a value, which help never takes.
            if value is None:
                return ScannedCommand(command_sequence = spec.command_sequence, help = True)
            problems.append(_placed(UsageProblem("help_value", word, spec, fix = form), at))
            continue
        flag: Flag | Positional | None = flags_table.get(form)
        if flag is None:
            problem, meant = _word_is_not_a_flag_usage_error(spec, word, form, flags_table, elsewhere = elsewhere)
            problems.append(_placed(problem, at))
            if problem.kind in _ONE_WORD:
                continue
            if meant is None or _guessing(problem, meant, form, value, all_words, index, elsewhere):
                #* Whether the next word is its value can't be known: stop here, never guess.
                stopped = True
                break
            taken = _value_words(meant, value, all_words, index)
            if isinstance(meant, Positional) and meant in spec.positionals:
                #* Counted as filled: its fix types it (by name, or in its place), so it is no "too few" as well.
                named_positionals[meant.name] = all_words[index] if taken else (value or "")
            index += taken
            continue
        if isinstance(flag, Flag) and flag.kind == "switch":
            if value is not None:
                problems.append(_placed(UsageProblem("switch_value", word, spec, fix = _generate_fixed_spellings_for_bad_flag(flag)), at))
            elif flag.name in flags:
                problems.append(_placed(UsageProblem("given_twice", word, spec, fix = _generate_fixed_spellings_for_bad_flag(flag)), at))
            flags[flag.name] = True
            continue
        if value is None:
            #* The next word is the value unless it looks like a flag: --region --verbose is never region "--verbose".
            if index == len(all_words) or _word_looks_like_flag(all_words[index]):
                problems.append(_placed(UsageProblem("missing_value", word, spec, fix = f"{form}=VALUE"), at))
                continue
            value = all_words[index]
            index += 1
        if isinstance(flag, Positional):
            if flag.name in named_positionals:
                problems.append(_placed(UsageProblem("given_twice", word, spec, fix = _generate_fixed_spellings_for_bad_flag(flag)), at))
            named_positionals[flag.name] = value
        elif flag.kind == "list":
            gathered = flags.setdefault(flag.name, [])
            assert isinstance(gathered, list)
            gathered.append(value)
        elif flag.name in flags:
            problems.append(_placed(UsageProblem("given_twice", word, spec, fix = _generate_fixed_spellings_for_bad_flag(flag)), at))
        else:
            flags[flag.name] = value

    #* Check the number of positionals against the command's spec (unless the line was given up on), then return
    #* what was typed, or raise every problem found.
    if not stopped:
        try:
            _validate_positionals_count(spec, positionals, named_positionals)
        except UsageProblem as problem:
            problems.append(problem)
    _raise_every(problems)
    #* The record of which positional each word by place filled, kept here, where they are filled: the binder and the
    #* trap's hint read it, never working it out again (PLAN_errors.md, "Decided", 3).
    open_slots = [p.name for p in spec.positionals if not p.variadic and p.name not in named_positionals]
    return ScannedCommand(
        command_sequence = spec.command_sequence,
        positionals = tuple(positionals),
        flags = flags,
        named_positionals = named_positionals,
        placed_positionals = dict(zip(open_slots, positionals)),
        )


def _placed(problem: UsageProblem, at: int, /) -> UsageProblem:
    """A problem with the place of its word in the words scanned (made absolute by `scan_app` for a path's)."""
    problem.at = at
    return problem


def _raise_every(problems: list[UsageProblem], /) -> None:
    """
    Raise a line's problems, if there are any: the first, carrying every one after it (`also`).

    Raises:
        UsageProblem: The first problem.
    """
    if problems:
        first = problems[0]
        first.also = tuple(problems[1:])
        raise first


def _guessing(
    problem: UsageProblem,
    meant: Flag | Positional,
    form: str,
    value: str | None,
    words: list[str],
    index: int,
    elsewhere: dict[str, Flag | Positional] | None,
    /,
    ) -> bool:
    """
    Whether reading past a misspelled flag would be a guess: its closest flag is a switch, but a word that isn't a
    flag follows it (`--lod yes`, `--verbos eu`), which may well be the value the user meant it to take. A flag that
    is another branch's by its exact name, or one typed with the wrong dashes, is known; so is a value after `=`.

    Args:
        problem (UsageProblem): The word's problem.
        meant (Flag | Positional): What the scanner would read it as.
        form (str): The word's name in flag form.
        value (str | None): What followed `=`, if anything.
        words (list[str]): The command line.
        index (int): The place after the word.
        elsewhere (dict[str, Flag | Positional] | None): Every flag of a class app.
    """
    if problem.kind != "unknown_flag" or form in (elsewhere or {}) or value is not None:
        return False
    return _is_switch(meant) and index < len(words) and words[index] != "--" and not _word_looks_like_flag(words[index])


def _value_words(entry: Flag | Positional, value: str | None, words: list[str], index: int, /) -> int:
    """
    How many words after a flag word are its value, as the scanner reads one: none for a switch or a value given
    after `=`, else the next word unless there is none or it looks like a flag.

    Args:
        entry (Flag | Positional): What the word was read as.
        value (str | None): What followed `=`, if anything.
        words (list[str]): The command line.
        index (int): The place after the flag word.
    """
    if _is_switch(entry) or value is not None:
        return 0
    return 1 if index < len(words) and not _word_looks_like_flag(words[index]) else 0


def _closest(word: str, candidates: Iterable[str], /) -> str:
    """
    The candidate closest to a word typed, ignoring case (kremy 0.1.2, A8: `CONFIG` finds `config`, `--VERBOSE`
    finds `--verbose`; the names themselves stay case-sensitive, so it is the fix, never a second spelling), or empty.

    Args:
        word (str): As typed, in the form the candidates are in (a command's key, a flag's form).
        candidates (Iterable[str]): The names it may have meant.
    """
    lowered: dict[str, str] = {}
    for candidate in candidates:
        lowered.setdefault(candidate.lower(), candidate)
    match = difflib.get_close_matches(word.lower(), list(lowered), n = 1)
    return lowered[match[0]] if match else ""


#* The problems whose word is one word, with no value after it to read past: bundled switches, a value glued to its
#* flag, a negated switch.
_ONE_WORD: Final = frozenset({"bundled", "glued_value", "negated_switch"})


_HELP: Final = ("--help", "-h")
#* A dash then a digit (or a dot and a digit) is a value, never a flag: a flag's name can't start with a digit. So
#* -5, -.5, -1e3, and -1_000, -0x1F and -5abc too: enforced says whether the value is a number (the owner, 2026-11-28).
_NUMBER_LIKE: Final = re.compile(r"-\.?\d.*", re.DOTALL)


def _create_flag_table(spec: Node, /) -> dict[str, Flag | Positional]:
    """
    Everything typed by name, by its form (`--dry-run`, `-n`, `--name`), the table the scanner looks a typed name up
    in: every flag, and every positional that can be typed by name (the spec refuses two with one form).

    Args:
        spec (Node): The command (or the app, or a group: their flags).

    Returns:
        dict[str, Flag | Positional]: Keyed by `form`; a typed name is read through `_extract_flag_info_from_word`
            first.
    """
    named: list[Flag | Positional] = [positional for positional in spec.positionals if positional.form]
    return {entry.form: entry for entry in (*named, *spec.flags)}


def _extract_flag_info_from_word(w: str, /) -> tuple[str, str | None]:
    """
    A flag word taken apart: its name in flag form and the value after `=`, if any.

    The name is read as `flag_form` writes a Python name (`_` as `-`, one trailing `_` dropped), keeping the dashes
    as typed: `--dry_run` and `--from_` reach `dry_run` and `from_`, and `--x` stays `--x` (refused: one letter).

    Args:
        w (str): A word that starts with `-` and isn't `--` or a negative number (`--dry_run=x`, `-n`).

    Returns:
        tuple[str, str | None]: `("--dry-run", "x")`, `("-n", None)`; `--name=` gives the empty text, not `None`.
    """
    dashes = "--" if w.startswith("--") else "-"
    name, equals, value = w[len(dashes):].partition("=")
    if name.endswith("_") and len(name) > 1:
        name = name[:-1]
    return f"{dashes}{name.replace('_', '-')}", (value if equals else None)


def _word_starts_like_a_negative_number(w: str, /) -> bool:
    """
    Whether a word starts like a negative number (`-5`, `-.5`, `-1e3`, `-1_000`, `-0x1F`, `-5abc`): a value, never a
    flag. `-inf` and `-nan` are flags as any word is (written `--x=-inf` as a value).

    Args:
        w (str): A word that starts with `-`.
    """
    return _NUMBER_LIKE.fullmatch(w) is not None


def _word_looks_like_flag(w: str, /) -> bool:
    """
    Whether a word is read as a flag: it starts with `-`, and isn't `-` alone or something that starts like a
    negative number.

    Args:
        w (str): A word of the command line.
    """
    return w.startswith("-") and w != "-" and not _word_starts_like_a_negative_number(w)


def _is_switch(f: Flag | Positional, /) -> bool:
    """
    Whether what a name was typed for takes no value: a switch. A positional typed by name always takes one.

    Args:
        f (Flag | Positional): From the table.
    """
    return isinstance(f, Flag) and f.kind == "switch"


def _generate_fixed_spellings_for_bad_flag(f: Flag | Positional, /) -> str:
    """
    How a flag can be typed, for a fix: `--dry-run or --dry_run`, `--from or --from_`, `--verbose`, `-n`.

    Args:
        f (Flag | Positional): The flag, or a positional typed by name.

    Returns:
        str: How the flag can be typed, for a fix.
    """
    as_written = f"--{f.name}"
    if len(f.form) > 2 and as_written != f.form:
        return f"{f.form} or {as_written}"
    return f.form


def _dash_count_fix(f: Flag | Positional, word: str, /) -> str:
    """
    The word to write for a flag typed with the wrong number of dashes, keeping a value given after `=`.

    `--n=3` gives `-n=3`; `-region=eu` gives `--region=eu`; `-dry_run=x` gives `--dry-run=x or --dry_run=x`. A
    switch takes no value, so its fix is the switch alone (`--v=x` gives `-v`): a fix is always a word the scanner
    accepts.

    Args:
        f (Flag | Positional): The flag (or positional typed by name) the word meant.
        word (str): The word as typed.

    Returns:
        str: The word, or its spellings joined with `or`.
    """
    spellings = _generate_fixed_spellings_for_bad_flag(f)
    _, equals, value = word.partition("=")
    if not equals or _is_switch(f):
        return spellings
    return " or ".join(f"{spelling}={value}" for spelling in spellings.split(" or "))


def _word_is_not_a_flag_usage_error(
    spec: Node,
    word: str,
    form: str,
    table: dict[str, Flag | Positional],
    /,
    *,
    elsewhere: dict[str, Flag | Positional] | None = None,
    ) -> tuple[UsageProblem, Flag | Positional | None]:
    """
    The problem with a flag word that names no flag: the wrong number of dashes, bundled or glued short flags, a
    positional typed by place only typed as a flag, or a name that isn't there at all (with the closest one offered).

    Args:
        spec (Node): The command (or the app, or a group, before the command).
        word (str): The word as typed.
        form (str): Its name in flag form, from `_extract_flag_info_from_word`.
        table (dict[str, Flag | Positional]): What can be typed by name, by form.
        elsewhere (dict[str, Flag | Positional] | None): Every flag of a class app, for a name that is another
            branch's (read past by its kind).

    Returns:
        tuple[UsageProblem, Flag | Positional | None]: The problem, and what the word was read as, so the scanner can
            read past it (its value with it); `None` when nobody's (the scanner stops there).
    """
    dashes, name = ("--", form[2:]) if form.startswith("--") else ("-", form[1:])
    if dashes == "--" and len(name) == 1 and f"-{name}" in table:
        entry = table[f"-{name}"]
        return UsageProblem("dash_count", word, spec, fix = _dash_count_fix(entry, word)), entry
    if dashes == "-" and len(name) > 1:
        if f"--{name}" in table:
            entry = table[f"--{name}"]
            return UsageProblem("dash_count", word, spec, fix = _dash_count_fix(entry, word)), entry
        first = table.get(f"-{name[0]}")
        if first is not None and _is_switch(first) and all(f"-{letter}" in table for letter in name):
            return UsageProblem("bundled", word, spec, fix = " ".join(f"-{letter}" for letter in name)), None
        if first is not None and not _is_switch(first):
            #* The value as typed, not as the name was read (`_` kept): -nmy_file is -n my_file, never -n my-file.
            glued = word[2:]
            fixed = f"-{name[0]}={glued}" if _word_looks_like_flag(glued) else f"-{name[0]} {glued}"
            return UsageProblem("glued_value", word, spec, fix = fixed), None
    #* --no-verbose for the switch --verbose (A3): a switch is off unless typed, so the word is left out; never
    #* "write --verbose", which turns on what was meant off.
    switch = table.get(f"--{name[3:]}") if dashes == "--" and name.startswith("no-") else None
    if switch is not None and _is_switch(switch):
        return UsageProblem("negated_switch", word, spec, fix = switch.form), None
    #* Only one typed by place only can be here: one that can be typed by name is in the table.
    by_place = {flag_form(positional.name): positional for positional in spec.positionals if not positional.form}
    positional = by_place.get(f"--{name}") or by_place.get(f"-{name}")
    if positional is not None:
        return UsageProblem("positional_as_flag", word, spec), positional
    closest_match = _closest(form, table)
    #* Read past by what it names elsewhere in the app, else by the flag offered: either way its value goes with it.
    meant = (elsewhere or {}).get(form) or (table[closest_match] if closest_match else None)
    problem = UsageProblem(
        kind = "unknown_flag",
        word = word,
        spec = spec,
        fix = _generate_fixed_spellings_for_bad_flag(table[closest_match]) if closest_match else ""
        )
    return problem, meant


def _shown(name: str, /) -> str:
    """A parameter's name as the help and the messages show it: one trailing `_` dropped (`from_` is `from`)."""
    return name[:-1] if name.endswith("_") and len(name) > 1 else name


def _validate_positionals_count(
    spec: CommandSpec,
    positionals: list[str],
    named_positionals: dict[str, str],
    /,
    ) -> None:
    """
    Refuse too few or too many positionals for the command.

    The words typed by place fill the positionals not typed by name, in order (Python's order of parameters puts the
    required ones first, so the required ones left are filled first); the rest go to `*args`, if there is one.

    Args:
        spec (CommandSpec): The command.
        positionals (list[str]): The words typed by place, in order.
        named_positionals (dict[str, str]): The positionals typed by name.

    Raises:
        UsageProblem: `too_few` (its fix names the missing ones as the help does, `<name> <times>`), or `too_many` (at
            the first extra word).
    """
    # len of positionals must be >= required and <= len(open_slots) unless variadic
    fixed = [positional for positional in spec.positionals if not positional.variadic]
    variadic = len(fixed) < len(spec.positionals)
    open_slots = [positional for positional in fixed if positional.name not in named_positionals]
    required = sum(positional.default is REQUIRED for positional in open_slots)
    if len(positionals) < required:
        #* As the help names them (2026-12-06): <name>, one trailing _ dropped (<from> for from_).
        missing = " ".join(f"<{_shown(positional.name)}>" for positional in open_slots[len(positionals):required])
        raise UsageProblem("too_few", "", spec, fix = missing)
    if not variadic and len(positionals) > len(open_slots):
        raise UsageProblem("too_many", positionals[len(open_slots)], spec)
    return


def scan_app(app: AppSpec, argv: list[str], /) -> ScannedCommand:
    """
    Read a class app's command line: the app's flags before the path, the path to a command, then the command's own
    words (`scan_commandspec`, with every flag of its path).

    The grammar (`PLAN_cli.md`, "Flags after the command"): the path first, nothing between its words; every flag
    after the command, in any order; the app's flags may also come before the path (a global given before and after
    is given twice, a list's gathered in order); `--help` anywhere before `--` is the help of the path typed so far.
    A command's name is typed as a flag's is: `_` or `-`, one trailing `_` dropped.

    Args:
        app (AppSpec): The app, as `Main` put it together.
        argv (list[str]): The words after the program's name.

    Returns:
        ScannedCommand: Its `command_sequence` the path read (to a command, or as far as it went for help).

    Raises:
        UsageProblem: The first problem: one of the path (`flag_too_early`, `unknown_command`, `missing_command`,
            `private_command`), a flag before the path, or one of the command's words (`foreign_flag` for a flag of
            another branch).
    """
    words = list(argv)
    end = words.index("--") if "--" in words else len(words)
    if any(word in _HELP for word in words[:end]):
        return ScannedCommand(command_sequence = _help_path(app, words[:end]), help = True)

    #* Every problem of the line, in the order typed (A2): before the path, the path, the command's own words.
    problems: list[UsageProblem] = []
    entries = _every_entry(app)

    #* 1. The app's flags before the path: only they can be there, since only they mean one thing everywhere.
    before: dict[str, FlagText] = {}
    table = _create_flag_table(app)
    index = 0
    while index < len(words) and words[index] != "--" and _word_looks_like_flag(words[index]):
        word = words[index]
        form, value = _extract_flag_info_from_word(word)
        if form in _HELP:
            problems.append(UsageProblem(
                kind = "help_value",
                word = word,
                spec = app,
                fix = form,
                at = index,
                ))   # help alone was found above
            index += 1
            continue
        entry = table.get(form)
        if not isinstance(entry, Flag):
            problem, taken = _misplaced_flag(app, app, words, index, entries)
            problems.append(problem)
            if taken is None:
                _raise_every(problems)
            index += taken or 0
            continue
        index = _read_global(app, entry, word, value, words, index + 1, before, problems)

    #* 2. The path, a word at a time, to a command. A misspelled command with a close one is read on as that one.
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
            _raise_every(problems)
        word = words[index]
        if _word_looks_like_flag(word):
            problem, taken = _misplaced_flag(app, node, words, index, entries)
            problems.append(problem)
            if taken is None:
                _raise_every(problems)
            index += taken or 0
            continue
        found = node.commands.get(command_key(word))
        if found is None:
            if word in node.private:
                problems.append(UsageProblem("private_command", word, node, at = index))
                _raise_every(problems)
            close = _closest(command_key(word), node.commands)
            problems.append(UsageProblem(
                kind = "unknown_command",
                word = word,
                spec = node,
                fix = close,
                at = index,
                ))
            if not close:
                _raise_every(problems)
            found = node.commands[close]
        index += 1
        if isinstance(found, CommandSpec):
            command = found
            break
        node = found

    #* 3. The command's own words, every flag of its path among them.
    try:
        scanned = scan_commandspec(command, words[index:], elsewhere = entries)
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
        _raise_every(problems)
        raise                                               # never reached: there was a problem
    flags = dict(scanned.flags)
    for name, text in before.items():
        after = flags.get(name)
        if after is None:
            flags[name] = text
        elif isinstance(text, list) and isinstance(after, list):
            flags[name] = [*text, *after]                   # a list gathers in the order typed
        else:
            flag = next(entry for entry in app.flags if entry.name == name)
            again = next(
                position for position in range(index, end)
                if _word_looks_like_flag(words[position]) and _extract_flag_info_from_word(words[position])[0] == flag.form
                )
            twice = UsageProblem(
                kind = "given_twice",
                word = words[again],
                spec = command,
                fix = _generate_fixed_spellings_for_bad_flag(flag),
                at = again,
                )
            twice.start = index
            problems.append(twice)
    _raise_every(problems)
    return replace(scanned, flags = flags)


def _read_global(
    app: AppSpec,
    flag: Flag,
    word: str,
    value: str | None,
    words: list[str],
    index: int,
    flags: dict[str, FlagText],
    problems: list[UsageProblem],
    /,
    ) -> int:
    """
    One of the app's flags typed before the path, read as `scan_commandspec` reads a flag: a switch alone, a value
    after `=` or in the next word (which may not look like a flag), a list gathered. A problem is added to
    `problems`, and reading goes on after it (A2).

    Args:
        app (AppSpec): The app (a problem is read against it).
        flag (Flag): The flag the word named.
        word (str): The word as typed.
        value (str | None): What followed `=`, if anything.
        words (list[str]): The command line.
        index (int): The place after the word.
        flags (dict[str, FlagText]): What was read so far, added to.
        problems (list[UsageProblem]): The line's problems, added to: `switch_value`, `missing_value`, `given_twice`.

    Returns:
        int: The place after the flag (and its value).
    """
    at = index - 1
    spellings = _generate_fixed_spellings_for_bad_flag(flag)
    if flag.kind == "switch":
        if value is not None:
            problems.append(UsageProblem(
                kind = "switch_value",
                word = word,
                spec = app,
                fix = spellings,
                at = at,
                ))
        elif flag.name in flags:
            problems.append(UsageProblem(
                kind = "given_twice",
                word = word,
                spec = app,
                fix = spellings,
                at = at,
                ))
        flags[flag.name] = True
        return index
    if value is None:
        if index == len(words) or _word_looks_like_flag(words[index]):
            problems.append(UsageProblem(
                kind = "missing_value",
                word = word,
                spec = app,
                fix = f"{flag.form}=VALUE",
                at = at,
                ))
            return index
        value = words[index]
        index += 1
    if flag.kind == "list":
        gathered = flags.setdefault(flag.name, [])
        assert isinstance(gathered, list)
        gathered.append(value)
    elif flag.name in flags:
        problems.append(UsageProblem(
            kind = "given_twice",
            word = word,
            spec = app,
            fix = spellings,
            at = at,
            ))
    else:
        flags[flag.name] = value
    return index


def _misplaced_flag(
    app: AppSpec,
    node: AppSpec | GroupSpec,
    words: list[str],
    index: int,
    entries: dict[str, Flag | Positional],
    /,
    ) -> tuple[UsageProblem, int | None]:
    """
    The problem with a flag word before the command: one the app declares nowhere in reach (worded as at a command:
    unknown, the wrong dashes, bundled, glued), or one it does, too early (`flag_too_early`), with the line that
    moves it, and its value, to the end.

    Args:
        app (AppSpec): The app.
        node (AppSpec | GroupSpec): Where the path had got to.
        words (list[str]): The command line.
        index (int): Where the flag word is.
        entries (dict[str, Flag | Positional]): Every flag of the app (`_every_entry`).

    Returns:
        tuple[UsageProblem, int | None]: The problem, and how many words it took (the flag, and its value), so the
            scanner reads on after them; `None` for a flag that is nobody's (the scanner stops there).
    """
    word = words[index]
    form, value = _extract_flag_info_from_word(word)
    anywhere = entries.get(form)
    if anywhere is None:
        problem, meant = _word_is_not_a_flag_usage_error(node, word, form, _create_flag_table(node))
        problem.at = index
        if problem.kind in _ONE_WORD:
            return problem, 1
        if meant is None or _guessing(problem, meant, form, value, words, index + 1, entries):
            return problem, None
        return problem, 1 + _value_words(meant, value, words, index + 1)
    count = 1
    takes_value = value is None and not _is_switch(anywhere)
    if takes_value and index + 1 < len(words) and words[index + 1] != "--" and not _word_looks_like_flag(words[index + 1]):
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
        )
    problem.moved = count
    return problem, count


def _every_entry(app: AppSpec, /) -> dict[str, Flag | Positional]:
    """Everything the app lets be typed by name anywhere, by form: the app's, every group's and every command's."""
    entries: dict[str, Flag | Positional] = {}
    for node in _every_node(app):
        for form, entry in _create_flag_table(node).items():
            entries.setdefault(form, entry)
    return entries


def _every_node(app: AppSpec, /) -> list[Node]:
    """The app, then each group and each command, in the order declared."""
    nodes: list[Node] = [app]
    for entry in app.commands.values():
        nodes.append(entry)
        if isinstance(entry, GroupSpec):
            nodes.extend(entry.commands.values())
    return nodes


def _owners_of(app: AppSpec, command: CommandSpec, word: str, /) -> tuple[str, ...]:
    """
    The groups and commands whose own flag a word names, when the command it was typed after has none of that name:
    `("deploy",)` for a group's flag, `("deploy run",)` for a command's own (a flag, a positional typed by name, a
    command class's attribute). The app's are every command's, so never another's.

    Args:
        app (AppSpec): The app.
        command (CommandSpec): The command typed.
        word (str): The flag word.
    """
    form = _extract_flag_info_from_word(word)[0]
    owners: list[str] = []
    for node in _every_node(app):
        if node is command or isinstance(node, AppSpec):
            continue
        if any(entry.form == form for entry in _own_entries(node)):
            owners.append(" ".join(node.command_sequence))
    return tuple(dict.fromkeys(owners))


def _own_entries(node: CommandSpec | GroupSpec, /) -> list[Flag | Positional]:
    """
    What a group or a command declares itself, typed by name: a group's attributes; a command's keyword-only
    parameters and positionals typed by name, and a command class's attributes.

    Args:
        node (CommandSpec | GroupSpec): A group or a command.
    """
    from ._classes import Command

    if isinstance(node, GroupSpec):
        return [flag for flag in node.flags if flag.of_class is node.target]
    inner = node.layers[-1].cls if node.layers else None
    own_class = inner if inner is not None and issubclass(inner, Command) else None
    return [
        *(positional for positional in node.positionals if positional.form),
        *(flag for flag in node.flags if flag.of_class is None or flag.of_class is own_class),
        ]


def _help_path(app: AppSpec, words: list[str], /) -> tuple[str, ...]:
    """
    How far the path goes on a line asking for help: every word that names the next group or command, flags (and
    the values they take) skipped, until a command is reached (`mycli deploy -h` is deploy's help; `mycli deploy run
    v1 --help` run's: words after a command are its own, and don't matter to the help).

    A word before the command that names nothing is refused as it is without `--help` (kremy 0.1.2, A7; it replaces
    "`mycli deplo -h` is the app's help", `PLAN_classes.md`, C4): the help of something else is never shown for it.

    Args:
        app (AppSpec): The app.
        words (list[str]): The words before `--`.

    Raises:
        UsageProblem: `unknown_command` (its fix the closest, the line keeping `--help`) or `private_command`.
    """
    entries = _every_entry(app)
    node: Node = app
    path: list[str] = []
    index = 0
    while index < len(words):
        word = words[index]
        index += 1
        if _word_looks_like_flag(word):
            form, value = _extract_flag_info_from_word(word)
            if form in _HELP:
                continue                                    # the help asked for: no flag to read past
            entry = entries.get(form) or (entries.get(close) if (close := _closest(form, entries)) else None)
            follows = value is None and index < len(words) and not _word_looks_like_flag(words[index])
            if follows and (entry is None or (form not in entries and _is_switch(entry))):
                #* A flag that is nobody's, or misspelled near a switch, before a word: that word may be its value
                #* or the path; which can't be known, so the help is of as far as the path is known (never a guess).
                break
            if follows and entry is not None and not _is_switch(entry):
                index += 1                                  # its value
            continue
        if isinstance(node, CommandSpec):
            break
        found = node.commands.get(command_key(word))
        if found is None:
            if word in node.private:
                raise UsageProblem("private_command", word, node, at = index - 1)
            raise UsageProblem(
                kind = "unknown_command",
                word = word,
                spec = node,
                fix = _closest(command_key(word), node.commands),
                at = index - 1,
                )
        path.append(command_key(word))
        node = found
    return tuple(path)
