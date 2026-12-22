"""
What is offered at the word being completed: a pure function of the app's spec and the words typed, no printing, no
environment, never raising for a line it can't read.

The words are read as the scanner reads them, leniently: the app's flags before the path, the path's words, then the
command's flags and positionals, `--` ending the flags. A line it can't read (a word that names nothing, a flag between
the path's words, a flag left without its value, a hidden group or command on the path) is offered nothing: a guess
at a wrong line is worse than none. What is hidden is never offered, as if it did not exist.
"""
from .values import values_of
from .._scan.words import (
    HELP,
    HELP_ALL,
    VERSION,
    find_glued_int_flag,
    flag_table,
    is_switch,
    looks_like_flag,
    split_flag_word,
    switch_bundle,
    )
from .._spec import (
    AppSpec,
    CommandSpec,
    Flag,
    GroupSpec,
    Positional,
    bracket_shape,
    command_key,
    docstring_summary,
    is_displayed,
    )
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Final, Literal, NamedTuple


__all__ = [
    "Candidate",
    "complete",
    ]


class Candidate(NamedTuple):
    """
    One thing offered: `plain` a word as it is (a command, a flag, a choice), `file` or `dir` the shell's own listing
    of paths (its `value` empty).
    """
    kind: Literal["plain", "file", "dir"]
    value: str
    description: str = ""


#* The help's own flags as completion offers them, worded as the help words `--version`.
_HELP_DOC: Final = "Print the help."
_VERSION_DOC: Final = "Print the version."
_PLUGIN_VERSION_DOC: Final = "Print the plugin's version."
#* The most a counted flag counts to (`-vvv`): offered again until then.
_MOST_COUNTED: Final = 3


def complete(app: AppSpec | CommandSpec, words: Sequence[str], current: str, *, has_version: bool) -> list[Candidate]:
    """
    What is offered for the word being typed.

    Args:
        app (AppSpec | CommandSpec): The app as `Main` scans it (a class app's spec, or a function app's command).
        words (Sequence[str]): The words typed after the program's name, before the one being completed.
        current (str): The word being completed, as typed so far (empty after a space).
        has_version (bool): Whether the app has `--version`.
    """
    line = _read_line(app, words)
    if line is None:
        return []
    if line.waiting is not None:
        return _values(line.waiting, current, line)
    if line.only_positionals:
        return _positional_values(line, current)
    if current == "-" or looks_like_flag(current):
        return _flags(line, current, has_version = has_version)
    if isinstance(line.node, CommandSpec):
        return _positional_values(line, current)
    return _commands(line, current)


@dataclass(slots = True)
class _LineRead:
    """
    How far a line was read: the node reached and the words that reach it, how many times each flag (or positional
    typed by name) was typed, by its form, the words typed by place, and what is waiting for its value.
    """
    app: AppSpec | CommandSpec
    node: AppSpec | GroupSpec | CommandSpec
    path: list[str] = field(default_factory = list[str])
    typed: dict[str, int] = field(default_factory = dict[str, int])
    placed: int = 0
    waiting: Flag | Positional | None = None
    only_positionals: bool = False


def _read_line(app: AppSpec | CommandSpec, words: Sequence[str]) -> _LineRead | None:
    """The line read a word at a time, or `None` at the first word it can't read."""
    line = _LineRead(app = app, node = app)
    for word in words:
        if not _step(line, word):
            return None
    return line


def _step(line: _LineRead, word: str) -> bool:
    """Read one word; `False` when it can't be read."""
    if line.waiting is not None:
        line.waiting = None
        #* A flag word is never a value (`--region --verbose`): the flag before it was left without one.
        return not looks_like_flag(word)
    node = line.node
    if line.only_positionals:
        line.placed += 1
        return True
    if word == "--":
        line.only_positionals = True
        return isinstance(node, CommandSpec)            # before the command it ends the path: nothing reached
    if looks_like_flag(word):
        return _read_flag(line, word)
    if isinstance(node, CommandSpec):
        line.placed += 1
        return True
    found = node.children.get(command_key(word))
    if found is None or not is_displayed(found):
        return False                                    # a word that names nothing, or a hidden group or command
    line.path.append(command_key(word))
    line.node = found
    return True


def _read_flag(line: _LineRead, word: str) -> bool:
    """Read a flag word: one of the node's, a bundle of its switches (`-lq`), or one glued to its number (`-d5`)."""
    form, value = split_flag_word(word)
    #* Between the path's words, no flag is read but the help and the version.
    table = flag_table(line.node) if not isinstance(line.node, GroupSpec) else {}
    if form in HELP or (form == VERSION and form not in table):
        #* The help, or kremy's version (never a flag the app has of that name): valid anywhere before `--`, no value.
        _count(line, "--help" if form in HELP and form != HELP_ALL else form)
        return value is None
    entry = table.get(form)
    if entry is not None:
        _count(line, entry.form)
        if value is None and not is_switch(entry):
            line.waiting = entry
        return True
    if value is None and (bundle := switch_bundle(form, table)) is not None:
        for _, switch in bundle:
            _count(line, switch.form)
        return True
    if (glued := find_glued_int_flag(word, table)) is not None:
        _count(line, glued[0].form)
        return True
    return False


def _count(line: _LineRead, form: str) -> None:
    """One more time a flag was typed, by its form."""
    line.typed[form] = line.typed.get(form, 0) + 1
    return


def _offered(entry: Flag | Positional, line: _LineRead, *, value: bool = False) -> bool:
    """
    Whether a flag, or a positional typed by name, is offered. Never what is hidden; not when already typed, but a list
    or a dict flag (repeated) and a counted one (up to `-vvv`); a positional not when it is filled by place.

    Args:
        entry (Flag | Positional): What may be offered.
        line (_LineRead): The line read so far.
        value (bool): Whether its value is what is offered (a flag waiting for one, the positional next by place):
            then only whether it is hidden counts.
    """
    if not is_displayed(entry):
        return False
    if value:
        return True
    times = line.typed.get(entry.form, 0)
    if isinstance(entry, Positional):
        return times == 0 and all(filled is not entry for filled in _placed(line))
    if entry.kind in ("list", "dict"):
        return True
    return times < (_MOST_COUNTED if entry.kind == "count" else 1)


def _open_slots(line: _LineRead) -> list[Positional]:
    """The positionals words typed by place fill, in order: every one but `*args` and those typed by name."""
    if not isinstance(line.node, CommandSpec):
        return []
    return [
        positional for positional in line.node.positionals
        if not positional.variadic and not (positional.form and positional.form in line.typed)
        ]


def _placed(line: _LineRead) -> list[Positional]:
    """The positionals filled by the words typed by place."""
    return _open_slots(line)[:line.placed]


def _flags(line: _LineRead, current: str, *, has_version: bool) -> list[Candidate]:
    """
    The flags valid where the line is: a command's (its positionals typed by name, then every flag of its path), the
    app's before the path, none between the path's words; then `--help` and `--version` where it is valid. Their
    forms first; a short one (`-v`) only for a lone `-`, after them.
    """
    node = line.node
    entries: list[Flag | Positional] = []
    if isinstance(node, CommandSpec):
        entries.extend(positional for positional in node.positionals if positional.form)
    if not isinstance(node, GroupSpec):
        entries.extend(node.flags)
    forms: list[tuple[str, str]] = []
    shorts: list[tuple[str, str]] = []
    for entry in entries:
        if not _offered(entry, line):
            continue
        forms.append((entry.form, _first_line(entry.doc)))
        if entry.short and f"-{entry.short}" != entry.form:
            shorts.append((f"-{entry.short}", _first_line(entry.doc)))
    if "--help" not in line.typed and HELP_ALL not in line.typed:
        forms.append(("--help", _HELP_DOC))
        shorts.append(("-h", _HELP_DOC))
    if VERSION not in line.typed and (doc := _version_doc(line, has_version = has_version)):
        forms.append((VERSION, doc))
    prefix = current.replace("_", "-")                  # as the scanner reads a flag's name (`--dry_run`)
    offered = forms + shorts if current == "-" else [(form, doc) for form, doc in forms if form.startswith(prefix)]
    return [Candidate("plain", form, doc) for form, doc in offered]


def _version_doc(line: _LineRead, *, has_version: bool) -> str:
    """
    What `--version` prints where the line is, as the help words it, or empty where it isn't valid: on a plugin's
    path the plugin's version (when its distribution has one), never the app's.
    """
    app = line.app
    plugin = line.path[0] if isinstance(app, AppSpec) and line.path and line.path[0] in app.plugins else ""
    if plugin:
        assert isinstance(app, AppSpec)
        return _PLUGIN_VERSION_DOC if plugin in app.plugin_versions else ""
    return _VERSION_DOC if has_version else ""


def _commands(line: _LineRead, current: str) -> list[Candidate]:
    """The commands and groups of the app or a group, each with its summary, `_` typed as `-`."""
    node = line.node
    if isinstance(node, CommandSpec):
        return []
    prefix = current.replace("_", "-")
    return [
        Candidate("plain", name, _summary(entry.doc))
        for name, entry in node.children.items()
        if name.startswith(prefix) and is_displayed(entry)
        ]


def _positional_values(line: _LineRead, current: str) -> list[Candidate]:
    """The values of the positional the next word typed by place fills: `*args` once the others are; none after."""
    node = line.node
    if not isinstance(node, CommandSpec):
        return []
    slots = _open_slots(line)
    if line.placed < len(slots):
        return _values(slots[line.placed], current, line)
    variadic = next((positional for positional in node.positionals if positional.variadic), None)
    return _values(variadic, current, line) if variadic is not None else []


def _values(entry: Flag | Positional, current: str, line: _LineRead) -> list[Candidate]:
    """
    A flag's or a positional's values (`values_of`): a choice's words that start with what is typed, then the shell's
    own listing; nothing for a `dict` flag, a positional typed in brackets (`[a,b]`: no word of a choice or the
    shell's is one), nor a word the shell can't take as one (a tab or a line break in it), or one read as a flag there
    (the choice `-fast`, typed only after `--` or `=`).
    """
    if not _offered(entry, line, value = True) or (isinstance(entry, Flag) and entry.kind == "dict"):
        return []
    if isinstance(entry, Positional) and not entry.variadic and bracket_shape(entry.annotation) is not None:
        return []
    found = values_of(entry.annotation)
    offered = [
        Candidate("plain", word) for word in found.words
        if word and word.startswith(current) and not any(sign in word for sign in "\t\n\r")
        and (line.only_positionals or not looks_like_flag(word))
        ]
    if found.listing:
        offered.append(Candidate(found.listing, ""))
    return offered


def _first_line(doc: str) -> str:
    """A flag's or a positional's doc as a description: its first line, a tab as a space."""
    lines = doc.strip().splitlines()
    return lines[0].strip().replace("\t", " ") if lines else ""


def _summary(doc: str) -> str:
    """A command's or a group's summary as the help shows it, on one line (a tab as a space)."""
    return " ".join(line.strip() for line in docstring_summary(doc).splitlines()).replace("\t", " ")
