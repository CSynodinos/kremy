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
    bracketed,
    command_key,
    docstring_summary,
    word_is_displayed,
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


def complete(app: AppSpec | CommandSpec, words: Sequence[str], current: str, *, version: bool) -> list[Candidate]:
    """
    What is offered for the word being typed.

    Args:
        app (AppSpec | CommandSpec): The app as `Main` scans it (a class app's spec, or a function app's command).
        words (Sequence[str]): The words typed after the program's name, before the one being completed.
        current (str): The word being completed, as typed so far (empty after a space).
        version (bool): Whether the app has `--version`.
    """
    walk = _walk(app, words)
    if walk is None:
        return []
    if walk.waiting is not None:
        return _values(walk.waiting, current, walk)
    if walk.only_positionals:
        return _positional_values(walk, current)
    if current == "-" or looks_like_flag(current):
        return _flags(walk, current, version = version)
    if isinstance(walk.node, CommandSpec):
        return _positional_values(walk, current)
    return _commands(walk, current)


@dataclass(slots = True)
class _Walk:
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


def _walk(app: AppSpec | CommandSpec, words: Sequence[str]) -> _Walk | None:
    """The line read a word at a time, or `None` at the first word it can't read."""
    walk = _Walk(app = app, node = app)
    for word in words:
        if not _step(walk, word):
            return None
    return walk


def _step(walk: _Walk, word: str) -> bool:
    """Read one word; `False` when it can't be read."""
    if walk.waiting is not None:
        walk.waiting = None
        #* A flag word is never a value (`--region --verbose`): the flag before it was left without one.
        return not looks_like_flag(word)
    node = walk.node
    if walk.only_positionals:
        walk.placed += 1
        return True
    if word == "--":
        walk.only_positionals = True
        return isinstance(node, CommandSpec)            # before the command it ends the path: nothing reached
    if looks_like_flag(word):
        return _read_flag(walk, word)
    if isinstance(node, CommandSpec):
        walk.placed += 1
        return True
    found = node.commands.get(command_key(word))
    if found is None or not _offered(found, walk):
        return False                                    # a word that names nothing, or a hidden group or command
    walk.path.append(command_key(word))
    walk.node = found
    return True


def _read_flag(walk: _Walk, word: str) -> bool:
    """Read a flag word: one of the node's, a bundle of its switches (`-lq`), or one glued to its number (`-d5`)."""
    form, value = split_flag_word(word)
    if form in HELP or form == VERSION:
        #* The help or the version, valid anywhere before `--`, never with a value.
        _count(walk, "--help" if form in HELP and form != HELP_ALL else form)
        return value is None
    if isinstance(walk.node, GroupSpec):
        return False                                    # between the path's words, no flag is read
    table = flag_table(walk.node)
    entry = table.get(form)
    if entry is not None:
        _count(walk, entry.form)
        if value is None and not is_switch(entry):
            walk.waiting = entry
        return True
    if value is None and (bundle := switch_bundle(form, table)) is not None:
        for _, switch in bundle:
            _count(walk, switch.form)
        return True
    if (glued := find_glued_int_flag(word, table)) is not None:
        _count(walk, glued[0].form)
        return True
    return False


def _count(walk: _Walk, form: str) -> None:
    """One more time a flag was typed, by its form."""
    walk.typed[form] = walk.typed.get(form, 0) + 1
    return


def _offered(entry: Flag | Positional | CommandSpec | GroupSpec, walk: _Walk, *, value: bool = False) -> bool:
    """
    Whether an entry is offered, or read on a path: the one rule every candidate passes. Never what is hidden; a
    command or group only by its own name in the node it is in (a private method and a disabled plugin never are:
    they are left out of the node's commands, the name of a disabled one too); a flag or a positional typed by name
    not when already typed, but a list or a dict flag (repeated) and a counted one (up to `-vvv`); a positional typed
    by name not when it is filled by place.

    Args:
        entry (Flag | Positional | CommandSpec | GroupSpec): What may be offered.
        walk (_Walk): The line read so far.
        value (bool): Whether its value is what is offered (a flag waiting for one, the positional next by place):
            then only whether it is hidden counts.
    """
    if not word_is_displayed(entry):
        return False
    if isinstance(entry, CommandSpec | GroupSpec):
        node = walk.node
        name = entry.command_sequence[-1] if entry.command_sequence else ""
        return (
            not isinstance(node, CommandSpec)
            and name not in node.private
            and node.commands.get(name) is entry
            )
    if value:
        return True
    times = walk.typed.get(entry.form, 0)
    if isinstance(entry, Positional):
        return times == 0 and all(filled is not entry for filled in _placed(walk))
    if entry.kind in ("list", "dict"):
        return True
    return times < (_MOST_COUNTED if entry.kind == "count" else 1)


def _open_slots(walk: _Walk) -> list[Positional]:
    """The positionals words typed by place fill, in order: every one but `*args` and those typed by name."""
    if not isinstance(walk.node, CommandSpec):
        return []
    return [
        positional for positional in walk.node.positionals
        if not positional.variadic and not (positional.form and positional.form in walk.typed)
        ]


def _placed(walk: _Walk) -> list[Positional]:
    """The positionals filled by the words typed by place."""
    return _open_slots(walk)[:walk.placed]


def _flags(walk: _Walk, current: str, *, version: bool) -> list[Candidate]:
    """
    The flags valid where the line is: a command's (its positionals typed by name, then every flag of its path), the
    app's before the path, none between the path's words; then `--help` and `--version` where it is valid. Their
    forms first; a short one (`-v`) only for a lone `-`, after them.
    """
    node = walk.node
    entries: list[Flag | Positional] = []
    if isinstance(node, CommandSpec):
        entries.extend(positional for positional in node.positionals if positional.form)
    if not isinstance(node, GroupSpec):
        entries.extend(node.flags)
    forms: list[tuple[str, str]] = []
    shorts: list[tuple[str, str]] = []
    for entry in entries:
        if not _offered(entry, walk):
            continue
        forms.append((entry.form, _first_line(entry.doc)))
        if entry.short and f"-{entry.short}" != entry.form:
            shorts.append((f"-{entry.short}", _first_line(entry.doc)))
    if "--help" not in walk.typed and HELP_ALL not in walk.typed:
        forms.append(("--help", _HELP_DOC))
        shorts.append(("-h", _HELP_DOC))
    if VERSION not in walk.typed and (doc := _version_doc(walk, version = version)):
        forms.append((VERSION, doc))
    offered = forms + shorts if current == "-" else [(form, doc) for form, doc in forms if form.startswith(current)]
    return [Candidate("plain", form, doc) for form, doc in offered]


def _version_doc(walk: _Walk, *, version: bool) -> str:
    """
    What `--version` prints where the line is, as the help words it, or empty where it isn't valid: on a plugin's
    path the plugin's version (when its distribution has one), never the app's.
    """
    app = walk.app
    plugin = walk.path[0] if isinstance(app, AppSpec) and walk.path and walk.path[0] in app.plugins else ""
    if plugin:
        assert isinstance(app, AppSpec)
        return _PLUGIN_VERSION_DOC if plugin in app.plugin_versions else ""
    return _VERSION_DOC if version else ""


def _commands(walk: _Walk, current: str) -> list[Candidate]:
    """The commands and groups of the app or a group, each with its summary, `_` typed as `-`."""
    node = walk.node
    if isinstance(node, CommandSpec):
        return []
    prefix = current.replace("_", "-")
    return [
        Candidate("plain", name, _summary(entry.doc))
        for name, entry in node.commands.items()
        if name.startswith(prefix) and _offered(entry, walk)
        ]


def _positional_values(walk: _Walk, current: str) -> list[Candidate]:
    """The values of the positional the next word typed by place fills: `*args` once the others are; none after."""
    node = walk.node
    if not isinstance(node, CommandSpec):
        return []
    slots = _open_slots(walk)
    if walk.placed < len(slots):
        return _values(slots[walk.placed], current, walk)
    variadic = next((positional for positional in node.positionals if positional.variadic), None)
    return _values(variadic, current, walk) if variadic is not None else []


def _values(entry: Flag | Positional, current: str, walk: _Walk) -> list[Candidate]:
    """
    A flag's or a positional's values (`values_of`): a choice's words that start with what is typed, then the shell's
    own listing; nothing for a `dict` flag, a positional typed in brackets (`[a,b]`: no word of a choice or the
    shell's is one), nor a word the shell can't take as one (a tab or a line break in it).
    """
    if not _offered(entry, walk, value = True) or (isinstance(entry, Flag) and entry.kind == "dict"):
        return []
    if isinstance(entry, Positional) and not entry.variadic and bracketed(entry.annotation) is not None:
        return []
    found = values_of(entry.annotation)
    offered = [
        Candidate("plain", word) for word in found.words
        if word and word.startswith(current) and not any(sign in word for sign in "\t\n\r")
        ]
    if found.paths:
        offered.append(Candidate(found.paths, ""))
    return offered


def _first_line(doc: str) -> str:
    """A flag's or a positional's doc as a description: its first line, a tab as a space."""
    lines = doc.strip().splitlines()
    return lines[0].strip().replace("\t", " ") if lines else ""


def _summary(doc: str) -> str:
    """A command's or a group's summary as the help shows it, on one line (a tab as a space)."""
    return " ".join(line.strip() for line in docstring_summary(doc).splitlines()).replace("\t", " ")
