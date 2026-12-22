"""
What the user meant by a flag word that names no flag: the wrong number of dashes, a value glued or bundled, a
negated switch, a positional typed by place only, or a name that isn't there (the closest offered), and how many words
it takes, when that can be known.
"""
from .problems import ProblemKind
from .words import FlagTable, is_switch, looks_like_flag, next_is_value, split_flag_word
from .._spec import Entry, Node, displayed_only, flag_form
from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING, Final, NamedTuple

if TYPE_CHECKING:
    from .tree import AppEntries


__all__ = [
    "closest_name",
    "closest_values",
    "FlagMistake",
    "read_bundle_with_value",
    "read_unknown_flag",
    "words_to_read_past",
    ]


class FlagMistake(NamedTuple):
    """
    What is wrong with a flag word, and what it is read past as.

    Args:
        kind (ProblemKind): Which rule it broke.
        fix (tuple[str, ...]): The words to write instead, if any.
        meant (Entry | None): The flag, or the positional, it is read as; `None` when it is nobody's, or its value (if
            any) is in the word.
        typed_value (str): The value glued to it (`5` of `-n5`), if any.
    """
    kind: ProblemKind
    fix: tuple[str, ...] = ()
    meant: Entry | None = None
    typed_value: str = ""


def words_to_read_past(
    mistake: FlagMistake,
    words: Sequence[str],
    index: int,
    app_entries: "AppEntries | None",
    ) -> int | None:
    """
    How many words a flag word that names no flag takes, or `None` when that would be a guess: a flag that is nobody's,
    or one whose closest is a switch, but a word that isn't a flag follows it (`--lod yes`), which may well be the value
    meant. A flag that is another branch's by its exact name, one typed with the wrong dashes, or one with a value after
    `=` is known; but not one that is a switch in one command and takes a value in another.

    Args:
        mistake (FlagMistake): What is wrong with the word (`read_unknown_flag`).
        words (Sequence[str]): The line.
        index (int): Where the word is.
        app_entries (AppEntries | None): Every flag of a class app.
    """
    meant = mistake.meant
    if mistake.kind in _WHOLE_IN_ITS_WORD or (mistake.kind == "bundled_value" and meant is None):
        return 1
    if meant is None:
        return None
    form, value = split_flag_word(words[index])
    if value is not None or not next_is_value(words, index + 1):
        return 1
    if mistake.kind == "unknown_flag":
        if app_entries is not None and form in app_entries.valued:
            is_a_guess = is_switch(app_entries.valued[form]) != is_switch(app_entries.switches[form])
        else:
            is_a_guess = is_switch(meant)
        if is_a_guess:
            return None
    return 1 if is_switch(meant) else 2


#* The mistakes whose word is one word, with no value after it to read past.
_WHOLE_IN_ITS_WORD: Final = frozenset({"glued_value", "negated_switch"})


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


def read_bundle_with_value(word: str, table: FlagTable) -> FlagMistake | None:
    """
    A bundle of short switches ending in a short value flag (`bundled_value`): its fix each flag a word of its own, and
    the flag that takes the next word, `None` when the value was in the word. `-qn` is `-q -n`, its value the next word;
    `-qn5` and `-qn=5` are `-q -n 5`, the value as typed (`-qn5=3` is `-q -n 5=3`; after `=` when it looks like a flag:
    `-q -n=-x`). `None` for anything else.
    """
    if word.startswith("--") or len(split_flag_word(word)[0]) < 3:
        return None
    letters = word[1:].partition("=")[0]
    for index, letter in enumerate(letters):
        entry = table.get(f"-{letter}")
        if entry is None:
            return None
        if is_switch(entry):
            continue
        if index == 0:
            return None                                 # -n5: a value glued to its flag, another rule
        switches = [f"-{switch}" for switch in letters[:index]]
        glued = word[index + 2:]                        # after the value flag's letter, as typed (`5`, `=5`, `5=3`)
        if not glued:
            return FlagMistake("bundled_value", (*switches, f"-{letter}"), entry)
        value = glued.removeprefix("=")
        return FlagMistake("bundled_value", (*switches, *_with_glued_value(letter, value)), typed_value = value)
    return None


def _with_glued_value(letter: str, value: str) -> tuple[str, ...]:
    """A short flag and the value glued to it, as they are written: a word each, or with `=` (`-n=-x`, `-n=`)."""
    return (f"-{letter}={value}",) if looks_like_flag(value) or not value else (f"-{letter}", value)


def _is_number(text: str) -> bool:
    """Whether a word's rest is a number as typed (`5`, `-2`, `0.5`, `1_000`)."""
    import re

    return re.fullmatch(r"[-+]?\d[\d_]*(\.\d+)?", text) is not None


def _with_value(form: str, entry: Entry, word: str) -> str:
    """A form with the value typed after `=` in `word` kept, unless the flag is a switch, which takes none."""
    _, equals, value = word.partition("=")
    return f"{form}={value}" if equals and not is_switch(entry) else form


def read_unknown_flag(
    node: Node,
    word: str,
    table: FlagTable,
    *,
    app_entries: "AppEntries | None" = None,
    ) -> FlagMistake:
    """
    What is wrong with a flag word that names no flag: the wrong number of dashes, bundled or glued short flags, a
    negated switch, a positional typed by place only typed as a flag, or a name that isn't there (the closest offered).

    Args:
        node (Node): The command (or the app, or a group, before the command).
        word (str): The word as typed.
        table (FlagTable): What can be typed by name there.
        app_entries (AppEntries | None): Every flag of a class app, for a name another branch has.
    """
    form = split_flag_word(word)[0]
    two_dashes = form.startswith("--")
    name = form[2:] if two_dashes else form[1:]
    if two_dashes:
        short = table.get(f"-{name[:1]}")
        if len(name) > 1 and short is not None and not is_switch(short) and _is_number(word[3:].partition("=")[0]):
            #* --n5: -n with its number glued, typed with two dashes; the number kept (`-n 5`), never left for a
            #* placeholder.
            return FlagMistake("glued_value", (f"-{name[0]}", word[3:]), typed_value = word[3:])
        if len(name) == 1 and short is not None:
            #* --v for -v (a one-letter name, or a short one): the fix is -v, as typed with one dash.
            return FlagMistake("dash_count", (_with_value(f"-{name}", short, word),), short)
        switch = table.get(f"--{name[3:]}") if name.startswith("no-") else None
        if switch is not None and is_switch(switch):
            #* --no-verbose for the switch --verbose: a switch is off unless typed, so the word is left out; never
            #* "write --verbose", which turns on what was meant off.
            return FlagMistake("negated_switch", (switch.form,))
    elif len(name) > 1:
        if (entry := table.get(f"--{name}")) is not None:
            return FlagMistake("dash_count", (_with_value(entry.form, entry, word),), entry)
        first = table.get(f"-{name[0]}")
        if first is not None and not is_switch(first):
            #* The value as typed, not as the name was read (`_` kept): -nmy_file is -n my_file, never -n my-file.
            return FlagMistake("glued_value", _with_glued_value(name[0], word[2:]), typed_value = word[2:])
        if (bundle := read_bundle_with_value(word, table)) is not None:
            return bundle
    #* Only one typed by place only can be here: one that can be typed by name is in the table.
    by_place = {flag_form(positional.name): positional for positional in node.positionals if not positional.form}
    positional = by_place.get(f"--{name}") or by_place.get(f"-{name}")
    if positional is not None:
        return FlagMistake("positional_as_flag", (), positional)
    closest = closest_name(form, displayed_only(table))
    #* Read past by what it names elsewhere in the app, else by the flag offered: either way its value goes with it.
    elsewhere = app_entries.valued.get(form) if app_entries is not None else None
    if not closest:
        return FlagMistake("unknown_flag", (), elsewhere)
    return FlagMistake("unknown_flag", (table[closest].form,), elsewhere or table[closest])
