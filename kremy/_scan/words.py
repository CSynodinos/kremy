"""
One word of a command line: whether it is a flag, its name and its value after `=`, a bundle of short switches,
what can be typed by name, how a flag is spelled in a fix, and how many words a flag takes.
"""
from .._spec import Flag, Node, Positional, forms_of, reads_as_int, without_trailing_underscore
from typing import Final, NamedTuple
import re


__all__ = [
    "AppEntries",
    "find_glued_int_flag",
    "flag_spellings",
    "flag_table",
    "HELP",
    "HELP_ALL",
    "help_asked",
    "is_switch",
    "looks_like_flag",
    "split_flag_word",
    "switch_bundle",
    "typed_at",
    "value_word_count",
    "VERSION",
    ]


def value_word_count(entry: Flag | Positional, value: str | None, words: list[str], index: int) -> int:
    """
    How many words after a flag word are its value: none for a switch or a value after `=`, else the next word
    unless there is none or it looks like a flag.
    """
    if is_switch(entry) or value is not None:
        return 0
    return 1 if index < len(words) and not looks_like_flag(words[index]) else 0


#* -d5: one letter, then digits.
_GLUED_INT: Final = re.compile(r"-(?P<letter>[A-Za-z])(?P<digits>[0-9]+)")
#* The help, and the help with what is hidden listed too.
HELP_ALL: Final = "--help-all"
HELP: Final = ("--help", "-h", HELP_ALL)
VERSION: Final = "--version"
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


class AppEntries(NamedTuple):
    """
    Everything a class app lets be typed by name anywhere, by form. One form may be a switch in one command and take a
    value in another, so there are two tables, which differ for such a form only: what the app reads never depends on
    the order its commands are declared in.

    Args:
        valued (dict[str, Flag | Positional]): Each form as the entry that takes a value, where one does.
        switches (dict[str, Flag | Positional]): Each form as the switch, where one is.
    """
    valued: dict[str, Flag | Positional]
    switches: dict[str, Flag | Positional]


def split_flag_word(word: str) -> tuple[str, str | None]:
    """
    A flag word taken apart: its name in flag form, the dashes as typed (`--dry_run=x` is `("--dry-run", "x")`,
    `-n` is `("-n", None)`), and the value after `=`, if any (`--name=` gives the empty text).
    """
    dashes = "--" if word.startswith("--") else "-"
    name, equals, value = word[len(dashes):].partition("=")
    return f"{dashes}{without_trailing_underscore(name).replace('_', '-')}", (value if equals else None)


def help_asked(words: list[str]) -> str:
    """
    The help a line asks for: `--help-all` if any word is it, else `--help` for `--help` or `-h`, else empty. A flag's
    `_` reads as `-` here as anywhere (`--help_all`); with a value after `=` it asks for nothing (`help_value`).

    Args:
        words (list[str]): The words before `--`.
    """
    asked = {form for form, value in map(split_flag_word, filter(looks_like_flag, words)) if value is None and form in HELP}
    return HELP_ALL if HELP_ALL in asked else ("--help" if asked else "")


def looks_like_flag(word: str) -> bool:
    """Whether a word is read as a flag: it starts with `-`, and is neither `-` alone nor like a negative number."""
    return word.startswith("-") and word != "-" and _NUMBER_LIKE.fullmatch(word) is None


def switch_bundle(form: str, table: dict[str, Flag | Positional]) -> list[tuple[str, Flag | Positional]] | None:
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


def find_glued_int_flag(word: str, table: dict[str, Flag | Positional]) -> tuple[Flag | Positional, str] | None:
    """
    The flag and the number a word glues together (`-d5` is `-d` and `5`), or `None` when it is no such word: one
    letter that names a flag taking one value read as an integer (or a positional typed by name), then only digits.
    Anything else (`-d5k`, `-d-5`, `-d5_`, `-d5=3`, a word flag, a list, a counted flag, a flag of another type)
    keeps its refusal.

    Args:
        word (str): The word as typed (never its form: `-d5_` would read as `-d5`).
        table (dict[str, Flag | Positional]): What can be typed by name, by form.

    Returns:
        tuple[Flag | Positional, str] | None: The flag and its digits.

    Examples:
        With `depth: int` as `-d`:

        - `find_glued_int_flag("-d5", table)` is `(depth, "5")`.
        - `find_glued_int_flag("-d5k", table)`, `find_glued_int_flag("-d5_", table)` and
          `find_glued_int_flag("-d5=3", table)` are `None`.
    """
    match = _GLUED_INT.fullmatch(word)
    if match is None:
        return None
    entry = table.get(f"-{match['letter']}")
    if isinstance(entry, Flag):
        takes_an_int = entry.kind == "value"
    else:
        takes_an_int = entry is not None and not entry.variadic
    if entry is None or not takes_an_int or not reads_as_int(entry.annotation):
        return None
    return entry, match["digits"]


def typed_at(entry: Flag, spec: Node, words: list[str], start: int, end: int) -> int:
    """
    The place of the first word in `words[start:end]` that types a flag: the flag itself, or a bundle of short
    switches holding its letter (`-lq` types `-q`).

    Args:
        entry (Flag): The flag looked for.
        spec (Node): What the line is read against (its flags tell which letters are switches).
        words (list[str]): The line.
        start (int): Where to start looking.
        end (int): Where to stop: `--`, or the line's end.

    Returns:
        int: The place in `words` of the word that types it.

    Examples:
        With `quiet` (`-q`) and `loud` (`-l`) switches:

        - `typed_at(quiet, spec, ["ping", "-lq"], 0, 2)` is `1`: the bundle holds `-q`.
        - `typed_at(quiet, spec, ["--quiet", "-l"], 0, 2)` is `0`: the flag's own word.
        - `typed_at(quiet, spec, ["ping", "-l"], 0, 2)` raises `ValueError`: nothing types it.

    Raises:
        ValueError: No word of the range types it.
    """
    table = flag_table(spec)
    for position in range(start, end):
        if not looks_like_flag(words[position]):
            continue
        form, value = split_flag_word(words[position])
        if form in forms_of(entry):
            return position
        if (glued := find_glued_int_flag(words[position], table)) is not None and glued[0] is entry:
            return position
        bundle = switch_bundle(form, table) if value is None else None
        if bundle is not None and any(switch is entry for _, switch in bundle):
            return position
    raise ValueError(f"no word types {entry.name}")


def is_switch(entry: Flag | Positional) -> bool:
    """Whether what a name was typed for takes no value. A positional typed by name always takes one."""
    return isinstance(entry, Flag) and entry.kind in ("switch", "count")


def flag_spellings(entry: Flag | Positional) -> str:
    """How a flag can be typed, for a fix: `--dry-run or --dry_run`, `--from or --from_`, `--verbose`, `-n`."""
    as_written = f"--{entry.name}"
    if len(entry.form) > 2 and as_written != entry.form:
        return f"{entry.form} or {as_written}"
    return entry.form
