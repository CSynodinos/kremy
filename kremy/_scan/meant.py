"""
What the user meant by a flag word that names no flag: the wrong number of dashes, a value glued or bundled, a
negated switch, a positional typed by place only, or a name that isn't there (the closest offered), and whether
reading on past it would be a guess.
"""
from .problems import UsageProblem
from .words import flag_spellings, is_switch, looks_like_flag
from .._spec import Flag, Node, Positional, flag_form, get_displayed_entries
from collections.abc import Iterable
from typing import Final, NamedTuple
import difflib


__all__ = [
    "closest_name",
    "ONE_WORD",
    "unknown_flag_problem",
    "would_guess",
    ]


def would_guess(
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


def closest_name(word: str, candidates: Iterable[str]) -> str:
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


#* The problems whose word is one word, with no value after it to read past.
ONE_WORD: Final = frozenset({"glued_value", "negated_switch"})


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


def _with_value(spelling: str, entry: Flag | Positional, word: str) -> str:
    """A spelling with the value typed after `=` in `word` kept, unless the flag is a switch, which takes none."""
    _, equals, value = word.partition("=")
    return f"{spelling}={value}" if equals and not is_switch(entry) else spelling


def _dash_count_fix(entry: Flag | Positional, word: str) -> str:
    """
    The word to write for a flag typed with the wrong number of dashes, a value after `=` kept (`-region=eu` gives
    `--region=eu`), except for a switch, which takes none.
    """
    spellings = flag_spellings(entry)
    _, equals, value = word.partition("=")
    if not equals or is_switch(entry):
        return spellings
    return " or ".join(f"{spelling}={value}" for spelling in spellings.split(" or "))


class _Misread(NamedTuple):
    """A flag word that names no flag: its problem, and what it was read as (`None`: nobody's, so stop there)."""
    problem: UsageProblem
    meant: Flag | Positional | None


def unknown_flag_problem(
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
    closest = closest_name(form, get_displayed_entries(table))
    #* Read past by what it names elsewhere in the app, else by the flag offered: either way its value goes with it.
    meant = (elsewhere or {}).get(form) or (table[closest] if closest else None)
    problem = UsageProblem(
        kind = "unknown_flag",
        word = word,
        spec = spec,
        fix = flag_spellings(table[closest]) if closest else "",
        )
    return _Misread(problem, meant)
