"""
One word of a command line: whether it is a flag, its name and its value after `=`, a bundle of short switches,
what can be typed by name, and how many words a flag takes.
"""
from .._spec import Entry, Flag, Node, Positional, forms_of, without_trailing_underscore
from .._spec.annotation_kinds import reads_as_int
from collections.abc import Container, Sequence
from typing import Final, NamedTuple
import re


__all__ = [
    "find_glued_int_flag",
    "FlagTable",
    "FlagWord",
    "flag_table",
    "HELP",
    "HELP_ALL",
    "help_asked",
    "index_of_flag_word",
    "is_switch",
    "looks_like_flag",
    "MOST_COUNTED",
    "next_is_value",
    "open_positionals",
    "read_flag_word",
    "split_flag_word",
    "VERSION",
    ]


def next_is_value(words: Sequence[str], index: int) -> bool:
    """Whether the word at `index`, the one after a flag's, can be its value: there is one, and it is no flag, nor `--`."""
    return index < len(words) and not looks_like_flag(words[index])


#* -d5: one letter, then digits.
_GLUED_INT: Final = re.compile(r"-(?P<letter>[A-Za-z])(?P<digits>[0-9]+)")
#* The help, and the help with what is hidden listed too.
HELP_ALL: Final = "--help-all"
HELP: Final = ("--help", "-h", HELP_ALL)
VERSION: Final = "--version"
#* The most a counted flag counts to: -vvv.
MOST_COUNTED: Final = 3
#* A dash then a digit (or a dot and a digit) is a value, never a flag: a flag's name can't start with a digit. So
#* -5, -.5, -1e3, and -1_000, -0x1F and -5abc too: enforced says whether the value is a number.
_NUMBER_LIKE: Final = re.compile(r"-\.?\d.*", re.DOTALL)


#* Everything that can be typed by name somewhere, by its form.
type FlagTable = dict[str, Entry]


def flag_table(node: Node) -> FlagTable:
    """
    Everything that can be typed by name, by its form (`--dry-run`, `--name`): every flag, and every positional that
    can be typed by name.
    """
    named: list[Entry] = [positional for positional in node.positionals if positional.form]
    return {typed: entry for entry in (*named, *node.flags) for typed in forms_of(entry)}


class AppEntries(NamedTuple):
    """
    Everything a class app lets be typed by name anywhere, by form. One form may be a switch in one command and take a
    value in another, so there are two tables, which differ for such a form only: what the app reads never depends on
    the order its commands are declared in.

    Args:
        valued (FlagTable): Each form as the entry that takes a value, where one does.
        switches (FlagTable): Each form as the switch, where one is.
    """
    valued: FlagTable
    switches: FlagTable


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


def _switch_bundle(form: str, table: FlagTable) -> tuple[Entry, ...] | None:
    """
    The switches a bundled word names (`-lv` is `-l` and `-v`), one for each letter; `None` when it is no bundle of
    short switches: a letter that is none of the table's, or one letter alone (which names no flag).
    """
    if form.startswith("--") or len(form) < 3:
        return None
    switches = [entry for letter in form[1:] if (entry := table.get(f"-{letter}")) is not None and is_switch(entry)]
    return tuple(switches) if len(switches) == len(form) - 1 else None


class FlagWord(NamedTuple):
    """
    A flag word that names something, read.

    Args:
        entries (tuple[Entry, ...]): What it names: one flag or positional, or a bundle's switches, a letter each.
        form (str): The form typed (`--dry-run`, `-lq`; `-d` for `-d5`).
        value (str | None): Its value, when the word holds one: after `=`, or the digits of `-d5`.
    """
    entries: tuple[Entry, ...]
    form: str
    value: str | None

    @property
    def is_bundle(self) -> bool:
        """Whether it is short switches in one word, a letter each."""
        return len(self.entries) > 1

    @property
    def takes_next_word(self) -> bool:
        """Whether its value is the next word's."""
        return self.value is None and not is_switch(self.entries[0])


def read_flag_word(word: str, table: FlagTable) -> FlagWord | None:
    """
    What a flag word names, or `None` when it is nothing of the table's: a form as it is (`--region`, `--region=eu`), a
    bundle of short switches (`-lq`), or a number glued to its flag's letter (`-d5`).
    """
    form, value = split_flag_word(word)
    if (entry := table.get(form)) is not None:
        return FlagWord((entry,), form, value)
    if value is None and (bundle := _switch_bundle(form, table)) is not None:
        return FlagWord(bundle, form, None)
    if (glued := find_glued_int_flag(word, table)) is not None:
        return FlagWord((glued[0],), form[:2], glued[1])
    return None


def find_glued_int_flag(word: str, table: FlagTable) -> tuple[Entry, str] | None:
    """
    The flag and the number a word glues together (`-d5` is `-d` and `5`), or `None` when it is no such word: one
    letter that names a flag taking one value read as an integer (or a positional typed by name), then only digits.
    Anything else (`-d5k`, `-d-5`, `-d5_`, `-d5=3`, a word flag, a list, a counted flag, a flag of another type)
    keeps its refusal.

    Args:
        word (str): The word as typed (never its form: `-d5_` would read as `-d5`).
        table (FlagTable): What can be typed by name, by form.

    Returns:
        tuple[Entry, str] | None: The flag and its digits.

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


def index_of_flag_word(entry: Flag, node: Node, words: list[str], start: int, end: int) -> int:
    """
    The place of the first word in `words[start:end]` that types a flag: the flag itself, or a bundle of short
    switches holding its letter (`-lq` types `-q`).

    Args:
        entry (Flag): The flag looked for.
        node (Node): What the line is read against (its flags tell which letters are switches).
        words (list[str]): The line.
        start (int): Where to start looking.
        end (int): Where to stop: `--`, or the line's end.

    Returns:
        int: The place in `words` of the word that types it.

    Examples:
        With `quiet` (`-q`) and `loud` (`-l`) switches:

        - `index_of_flag_word(quiet, node, ["ping", "-lq"], 0, 2)` is `1`: the bundle holds `-q`.
        - `index_of_flag_word(quiet, node, ["--quiet", "-l"], 0, 2)` is `0`: the flag's own word.
        - `index_of_flag_word(quiet, node, ["ping", "-l"], 0, 2)` raises `ValueError`: nothing types it.

    Raises:
        ValueError: No word of the range types it.
    """
    table = flag_table(node)
    for index in range(start, end):
        word = words[index]
        read = read_flag_word(word, table) if looks_like_flag(word) else None
        if read is not None and any(each.name == entry.name for each in read.entries):
            return index
    raise ValueError(f"no word types {entry.name}")


def open_positionals(node: Node, typed_by_name: Container[str]) -> list[Positional]:
    """The positionals that words typed by place fill, in order: every one but `*args` and those typed by name."""
    return [
        positional for positional in node.positionals
        if not positional.variadic and positional.name not in typed_by_name
        ]


def is_switch(entry: Entry) -> bool:
    """Whether what a name was typed for takes no value. A positional typed by name always takes one."""
    return isinstance(entry, Flag) and entry.kind in ("switch", "count")
