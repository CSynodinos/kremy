"""
What the user meant by a flag word that names no flag: the wrong number of dashes, a value glued or bundled, a
negated switch, a positional typed by place only, or a name that isn't there (the closest offered), and whether
reading on past it would be a guess.
"""
from .problems import UsageProblem
from .words import AppEntries, flag_spellings, is_switch, looks_like_flag
from .._spec import Flag, Node, Positional, flag_form, get_displayed_entries
from collections.abc import Iterable
from typing import Final, NamedTuple


__all__ = [
    "closest_name",
    "closest_values",
    "ONE_WORD",
    "is_one_word",
    "switches_then_value",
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
    elsewhere: AppEntries | None,
    ) -> bool:
    """
    Whether reading past a misspelled flag would be a guess: its closest flag is a switch, but a word that isn't a
    flag follows it (`--lod yes`), which may well be the value meant. A flag that is another branch's by its exact
    name, one typed with the wrong dashes, or one with a value after `=` is known; but not one that is a switch in one
    command and takes a value in another.

    Args:
        problem (UsageProblem): The word's problem.
        meant (Flag | Positional): What the scanner would read it as.
        form (str): The word's name in flag form.
        value (str | None): What followed `=`, if anything.
        words (list[str]): The words read.
        index (int): The place after the word.
        elsewhere (AppEntries | None): Every flag of a class app.
    """
    if problem.kind != "unknown_flag" or value is not None:
        return False
    if elsewhere is not None and form in elsewhere.valued:
        unsure = is_switch(elsewhere.valued[form]) != is_switch(elsewhere.switches[form])
    else:
        unsure = is_switch(meant)
    return unsure and index < len(words) and not looks_like_flag(words[index]) and words[index] != "--"


def closest_name(word: str, candidates: Iterable[str]) -> str:
    """
    The candidate closest to a word typed, ignoring case (`CONFIG` finds `config`), or empty. The names stay
    case-sensitive: the match is a fix, never a second spelling.

    Args:
        word (str): As typed, in the candidates' form (a command's key, a flag's form).
        candidates (Iterable[str]): The names it may have meant.
    """
    import difflib                                      # only for a word that is wrong: a line that runs never loads it

    lowered: dict[str, str] = {}
    for candidate in candidates:
        lowered.setdefault(candidate.lower(), candidate)
    match = difflib.get_close_matches(word.lower(), list(lowered), n = 1)
    return lowered[match[0]] if match else ""


def closest_values(word: str, candidates: Iterable[str], *, most: int) -> list[str]:
    """
    The candidates closest to a word typed, ignoring case, as `closest_name` finds one: those as close as the
    closest (`region-04`, `region-14` and `region-24` for `region-4`), in the candidates' order; none when none is
    close, or when every candidate is as close as the best.

    Args:
        word (str): As typed.
        candidates (Iterable[str]): The values it may have meant.
        most (int): How many at most.
    """
    import difflib                                      # only for a value that is wrong, as in closest_name

    lowered: dict[str, str] = {}
    for candidate in candidates:
        lowered.setdefault(candidate.lower(), candidate)
    matcher = difflib.SequenceMatcher()
    matcher.set_seq2(word.lower())
    scored: list[tuple[float, int, str]] = []
    for place, candidate in enumerate(lowered):
        matcher.set_seq1(candidate)
        #* get_close_matches' tests and cutoff, written out for the order: its ties go by the text, these by place.
        if matcher.real_quick_ratio() < _CLOSE or matcher.quick_ratio() < _CLOSE:
            continue
        if (ratio := matcher.ratio()) >= _CLOSE:
            scored.append((-ratio, place, lowered[candidate]))
    best = min(scored)[0] if scored else 0.0
    closest = [value for score, _, value in sorted(scored) if score == best]
    #* None when every value is as close as the best: offering the first few of them says nothing (`colour-x`).
    return [] if len(closest) == len(lowered) else closest[:most]


#* How alike a candidate must be to a word typed to be offered (difflib's own cutoff).
_CLOSE: Final = 0.6


#* The problems whose word is one word, with no value after it to read past.
ONE_WORD: Final = frozenset({"glued_value", "negated_switch"})


def is_one_word(problem: UsageProblem, meant: Flag | Positional | None) -> bool:
    """
    Whether a flag word's problem is the word alone, its value (if any) in it: a glued value, a negated switch, or a
    bundle whose value flag has its value in the word (`-qn5`, `-qn=5`), so the next word is read as itself.
    """
    return problem.kind in ONE_WORD or (problem.kind == "bundled_value" and meant is None)


def switches_then_value(
    form: str,
    word: str,
    table: dict[str, Flag | Positional],
    ) -> tuple[str, Flag | Positional | None] | None:
    """
    A bundle of short switches ending in a short value flag: what to write instead, each a word of its own, and the
    flag that takes the next word (`None` when the value was in the word). `-qn` is `-q -n`, its value the next word;
    `-qn5` and `-qn=5` are `-q -n 5`, the value as typed (`-qn5=3` is `-q -n 5=3`; after `=` when it looks like a flag:
    `-q -n=-x`). `None` for anything else.
    """
    if not form.startswith("-") or form.startswith("--") or len(form) < 3:
        return None
    letters = word[1:].partition("=")[0] if "=" in word else word[1:]
    for index, letter in enumerate(letters):
        entry = table.get(f"-{letter}")
        if entry is None:
            return None
        if is_switch(entry):
            continue
        if index == 0:
            return None                                 # -n5: a value glued to its flag, another rule
        switches = [f"-{switch}" for switch in letters[:index]]
        rest = word[index + 2:]                         # after the value flag's letter, as typed (`5`, `=5`, `5=3`)
        if not rest:
            return " ".join([*switches, f"-{letter}"]), entry
        value = rest[1:] if rest.startswith("=") else rest
        written = [f"-{letter}={value}"] if looks_like_flag(value) or not value else [f"-{letter}", value]
        return " ".join([*switches, *written]), None
    return None


def _is_number(text: str) -> bool:
    """Whether a word's rest is a number as typed (`5`, `-2`, `0.5`, `1_000`)."""
    import re

    return re.fullmatch(r"[-+]?\d[\d_]*(\.\d+)?", text) is not None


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
    elsewhere: AppEntries | None = None,
    ) -> _Misread:
    """
    The problem with a flag word that names no flag: the wrong number of dashes, bundled or glued short flags, a
    negated switch, a positional typed by place only typed as a flag, or a name that isn't there (the closest offered).

    Args:
        spec (Node): The command (or the app, or a group, before the command).
        word (str): The word as typed.
        form (str): Its name in flag form.
        table (dict[str, Flag | Positional]): What can be typed by name, by form.
        elsewhere (AppEntries | None): Every flag of a class app, for a name another branch has.
    """
    dashes, name = ("--", form[2:]) if form.startswith("--") else ("-", form[1:])
    glued = table.get(f"-{name[:1]}") if dashes == "--" and len(name) > 1 else None
    if glued is not None and not is_switch(glued) and _is_number(word[3:].partition("=")[0]) and f"--{name}" not in table:
        #* --n5: -n with its number glued, typed with two dashes; the number kept (`-n 5`), never left for a placeholder.
        return _Misread(UsageProblem("glued_value", word, spec, fix = f"-{name[0]} {word[3:]}"), None)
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
    if (ended := switches_then_value(form, word, table)) is not None:
        fixed, last = ended
        return _Misread(UsageProblem("bundled_value", word, spec, fix = fixed), last)
    #* Only one typed by place only can be here: one that can be typed by name is in the table.
    by_place = {flag_form(positional.name): positional for positional in spec.positionals if not positional.form}
    positional = by_place.get(f"--{name}") or by_place.get(f"-{name}")
    if positional is not None:
        return _Misread(UsageProblem("positional_as_flag", word, spec), positional)
    closest = closest_name(form, get_displayed_entries(table))
    #* Read past by what it names elsewhere in the app, else by the flag offered: either way its value goes with it.
    meant = (elsewhere.valued.get(form) if elsewhere is not None else None) or (table[closest] if closest else None)
    problem = UsageProblem(
        kind = "unknown_flag",
        word = word,
        spec = spec,
        fix = flag_spellings(table[closest]) if closest else "",
        )
    return _Misread(problem, meant)
