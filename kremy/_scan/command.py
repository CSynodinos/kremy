"""
A command's own words: `scan_commandspec` reads a function app's line, `CommandReader` the words of a command, a flag at
a time (`LineReader`), the words typed by place counted against the positionals; a positional's bracketed word the shell
split at its spaces found whole.
"""
from .problems import ScannedCommand, chain_problems
from .words import HELP, HELP_ALL, help_asked, looks_like_flag, open_positionals, split_flag_word
from .line_reader import LineReader
from .unknown_flag import read_unknown_flag, words_to_read_past
from .._spec import REQUIRED, CommandSpec, Positional, bracket_shape, without_trailing_underscore
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .tree import AppEntries


__all__ = [
    "CommandReader",
    "scan_commandspec",
    ]


def scan_commandspec(spec: CommandSpec, argv: list[str]) -> ScannedCommand:
    """
    Read a function app's command line against its command (`CommandReader`).

    Args:
        spec (CommandSpec): The command.
        argv (list[str]): Its words.

    Returns:
        ScannedCommand: The positionals and flags as text, or `help = True`.

    Raises:
        UsageProblem: The line's first problem, every other one in its `later_problems`.
    """
    #* Help anywhere before `--` wins: nothing else on the line is read.
    if asked := help_asked(argv[:argv.index("--") if "--" in argv else len(argv)]):
        return ScannedCommand(path = spec.path, help = True, help_all = asked == HELP_ALL)
    reader = CommandReader(spec, list(argv))
    reader.read()
    if reader.problems:
        raise chain_problems(reader.problems)
    return reader.scanned()


class CommandReader(LineReader):
    """
    A command's own words, read.

    Each word is one of: `--` (every word after it is a positional); a flag, `--name` or `-x`, its value after `=` or in
    the next word (which may not look like a flag), `_` read as `-`; short switches bundled (`-lq` is `-l -q`); a negative
    number (`-5`), a value; anything else a positional (`-` alone too). A positional typed by name takes a value as a
    value flag does, and the words typed by place fill the positionals left, in order.

    Attributes:
        app_entries (AppEntries | None): For a class app, every flag the app declares anywhere: a flag of another
            branch is read past by its own kind, not given up on.
        words_by_place (dict[int, str]): The words typed by place, by where each is in the line, in order.
        guessed (set[str]): The positionals only a misspelled flag may name.
    """
    def __init__(
        self,
        node: CommandSpec,
        words: list[str],
        index: int = 0,
        *,
        app_entries: "AppEntries | None" = None,
        ) -> None:
        super().__init__(node, words, index)
        self.app_entries = app_entries
        self.words_by_place: dict[int, str] = {}
        self.guessed: set[str] = set()
        return

    def read(self) -> None:
        """Read every word, up to a flag past which reading on would be a guess."""
        only_positionals = False
        while self.index < len(self.words):
            word = self.words[self.index]
            if word == "--" and not only_positionals:
                only_positionals = True
                self.index += 1
            elif only_positionals or not looks_like_flag(word):
                self.words_by_place[self.index] = word
                self.index += 1
            elif (form := split_flag_word(word)[0]) in HELP:
                #* Help typed alone was found before any word was read: here it has a value, which help never takes.
                self.report("help_value", word, self.index, form)
                self.index += 1
            elif not self.read_flag_word() and not self._read_past_unknown_flag():
                return
        self._join_split_lists()
        self._check_positional_count()
        return

    def scanned(self) -> ScannedCommand:
        """What was read, the positional each word typed by place fills recorded."""
        words = tuple(self.words_by_place.values())
        open_slots = [positional.name for positional in self._open_positionals()]
        return ScannedCommand(
            path = self.node.path,
            words_by_place = words,
            flags = self.flags,
            positionals_by_name = self.positionals_by_name,
            positionals_by_place = dict(zip(open_slots, words)),
            flag_forms = self.flag_forms,
            )

    def _open_positionals(self) -> list[Positional]:
        return open_positionals(self.node, self.positionals_by_name)

    def _read_past_unknown_flag(self) -> bool:
        """A flag word that names nothing, its problem reported; `False` when how many words it takes can't be known."""
        word = self.words[self.index]
        unknown = read_unknown_flag(self.node, word, self.table, app_entries = self.app_entries)
        self.report(unknown.kind, word, self.index, *unknown.fix, typed_value = unknown.typed_value)
        count = words_to_read_past(unknown, self.words, self.index, self.app_entries)
        if count is None:
            return False
        if isinstance(unknown.meant, Positional) and unknown.meant in self.node.positionals:
            #* Counted as filled: its fix types it (by name, or in its place), so it is no "too few" as well.
            value = self.words[self.index + 1] if count == 2 else split_flag_word(word)[1]
            self.positionals_by_name[unknown.meant.name] = value or ""
            if unknown.kind == "unknown_flag":
                self.guessed.add(unknown.meant.name)
        self.index += count
        return True

    def _join_split_lists(self) -> None:
        """
        Find a positional's bracketed word the shell split at its spaces (`[1, 2]` typed unquoted is `[1,` and `2]`),
        typed by name or by place, and read it as that one word from then on (so it is no "too many" as well).
        """
        positionals = {positional.name: positional for positional in self.node.positionals}
        for name, (index, before_value) in self.value_places.items():
            typed = self.positionals_by_name[name]
            self.positionals_by_name[name] = self._joined(positionals[name], typed, index, before_value)
        for slot, positional in enumerate(self._open_positionals()):
            if slot >= len(self.words_by_place):
                break
            index = list(self.words_by_place)[slot]
            self.words_by_place[index] = self._joined(positional, self.words_by_place[index], index)
        return

    def _joined(self, positional: Positional, typed: str, index: int, before_value: str = "") -> str:
        """
        A positional's value: as typed, or when the shell split it, a `split_list` problem reported and its pieces made
        one word again, the others taken out of the words typed by place.
        """
        if positional.variadic or bracket_shape(positional.annotation) is None:
            return typed
        following = self._find_rest_of_list(typed, index)
        if not following:
            return typed
        pieces = [typed, *(self.words_by_place.pop(place) for place in following)]
        joined = typed
        for piece in pieces[1:]:
            #* Next to a comma or a bracket the space was the user's slip; between two words, an item's own.
            glued = joined.endswith((",", "[")) or piece.startswith((",", "]"))
            joined = f"{joined}{'' if glued else ' '}{piece}"
        self.report(
            "split_list",
            " ".join(pieces),
            index,
            f"{before_value}{joined}",
            word_count = len(pieces),
            positional = positional.name,
            )
        return joined

    def _find_rest_of_list(self, first: str, index: int) -> list[int]:
        """The places of the words typed by place right after `index` that close the bracket `first` opens, or none."""
        if not first.startswith("[") or "]" in first:
            return []
        places: list[int] = []
        while (piece := self.words_by_place.get(index := index + 1)) is not None and "[" not in piece:
            places.append(index)
            if "]" in piece:
                return places if piece.endswith("]") and piece.count("]") == 1 else []
        return []

    def _check_positional_count(self) -> None:
        """
        Report too few or too many words typed by place. They fill the positionals not typed by name, in order (Python
        puts the required ones first); the rest go to `*args`, if there is one. `too_few` has the missing ones as the help
        names them (`<name>`), `too_many` is at the first extra word. A positional a misspelled flag may name isn't missing,
        nor is a word typed in its place one too many (`Ana --nope`).
        """
        slots = self._open_positionals()
        most = len(slots) + len(self.guessed - self.flag_forms.keys())
        required = sum(positional.default is REQUIRED for positional in slots)
        count = len(self.words_by_place)
        if count < required:
            missing = [f"<{without_trailing_underscore(positional.name)}>" for positional in slots[count:required]]
            self.report("too_few", "", -1, *missing)
        elif count > most and not any(positional.variadic for positional in self.node.positionals):
            index, word = list(self.words_by_place.items())[most]
            self.report("too_many", word, index)
        return
