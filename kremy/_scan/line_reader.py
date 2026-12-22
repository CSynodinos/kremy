"""
A command line read a word at a time (`LineReader`): where it has got to, what was typed so far, as text, and what is
wrong with it. What reads the app's flags before the path (`app`) and a command's own words (`command`) alike.
"""
from .problems import FlagText, ProblemKind, UsageProblem
from .words import MOST_COUNTED, FlagTable, flag_table, is_switch, next_is_value, read_flag_word
from .._spec import Entry, Flag, Node, Positional
from dataclasses import dataclass, field
from itertools import groupby


__all__ = ["LineReader"]


@dataclass(slots = True)
class LineReader:
    """
    A line, read against a node from one of its words on.

    Args:
        node (Node): What its words are read against: the app before the path, or the command.
        words (list[str]): The whole line.
        index (int): The word to read next.
        command_start (int): Where it started to read.
        table (FlagTable): What can be typed by name there.
        flags (dict[str, FlagText]): The flags typed so far (`ScannedCommand.flags`).
        positionals_by_name (dict[str, str]): The positionals typed by name so far.
        value_places (dict[str, tuple[int, str]]): Where each of them has its value: the word, and what comes before the
            value in it (`--tags=`).
        flag_forms (dict[str, list[str]]): How each flag, or positional typed by name, was typed so far.
        problems (list[UsageProblem]): What is wrong so far, in no order.
    """
    node: Node
    words: list[str]
    index: int = 0
    command_start: int = field(init = False)
    table: FlagTable = field(init = False)
    flags: dict[str, FlagText] = field(default_factory = dict[str, FlagText])
    positionals_by_name: dict[str, str] = field(default_factory = dict[str, str])
    value_places: dict[str, tuple[int, str]] = field(default_factory = dict[str, tuple[int, str]])
    flag_forms: dict[str, list[str]] = field(default_factory = dict[str, list[str]])
    problems: list[UsageProblem] = field(default_factory = list[UsageProblem])

    def __post_init__(self) -> None:
        self.command_start = self.index
        self.table = flag_table(self.node)
        return

    def report(
        self,
        kind: ProblemKind,
        word: str,
        word_index: int,
        *fix: str,
        word_count: int = 1,
        typed_value: str = "",
        key: str = "",
        positional: str = "",
        ) -> None:
        """One more problem of the line (`UsageProblem`), read against the reader's node."""
        self.problems.append(UsageProblem(
            kind = kind,
            word = word,
            node = self.node,
            fix = fix,
            word_index = word_index,
            command_start = self.command_start,
            word_count = word_count,
            typed_value = typed_value,
            key = key,
            positional = positional,
            ))
        return

    def read_flag_word(self) -> bool:
        """
        Read the flag word at `index`, and its value; `False`, nothing read, when it names nothing of the node's: the
        caller says what is wrong with it.
        """
        word = self.words[self.index]
        read = read_flag_word(word, self.table)
        if read is None:
            return False
        self.index += 1
        if read.is_bundle:
            self._read_bundle(word)
        else:
            #* -d5 is -d 5, a spelling: read as the flag typed alone, its value the digits.
            alone = read.form if read.value is not None and "=" not in word else word
            self._read_entry(read.entries[0], read.form, alone, read.value)
        return True

    def _read_entry(self, entry: Entry, form: str, word: str, value: str | None) -> None:
        """
        A word that names a flag, or a positional typed by name: a switch alone, a value after `=` or in the next word, a
        list gathered.

        Args:
            entry (Entry): What the word named.
            form (str): The form typed. A fix keeps it: -v stays -v, never --verbose.
            word (str): The word, as a message names it.
            value (str | None): What the word gave as its value, if anything.
        """
        word_index = self.index - 1
        forms = self.flag_forms.setdefault(entry.name, [])
        forms.append(form)
        #* Typed a third time or more, it is still one mistake: reported once, at the second.
        again = len(forms) == 2
        if is_switch(entry):
            if value is not None:
                self.report("switch_value", word, word_index, form)
            elif entry.name in self.flags and again:
                self.report("given_twice", word, word_index, form)
            self.flags[entry.name] = 1 if isinstance(entry, Flag) and entry.kind == "count" else True
            return
        value_place = (word_index, f"{word.partition('=')[0]}=")
        if value is None:
            #* The next word is the value unless it looks like a flag: --region --verbose is never region "--verbose".
            if not next_is_value(self.words, self.index):
                self.report("missing_value", word, word_index, f"{form}=VALUE")
                if entry.name in self.value_places:
                    self.value_places[entry.name] = (word_index, "")
                return
            value, value_place = self.words[self.index], (self.index, "")
            self.index += 1
        if isinstance(entry, Positional):
            if entry.name in self.positionals_by_name and again:
                self.report("given_twice", word, word_index, form)
            self.positionals_by_name[entry.name] = value
            self.value_places[entry.name] = value_place
        elif entry.kind == "list":
            gathered = self.flags.setdefault(entry.name, [])
            assert isinstance(gathered, list)
            gathered.append(value)
        elif entry.kind == "dict":
            #* One KEY=VALUE, split at the first =: the value may hold more of them, or be empty.
            key, equals, text = value.partition("=")
            pairs = self.flags.setdefault(entry.name, {})
            assert isinstance(pairs, dict)
            if not equals:
                self.report("pair_no_equals", word, word_index, f"{value}=VALUE", typed_value = value)
            elif not key:
                self.report("pair_no_key", word, word_index, f"KEY={text}", typed_value = value)
            elif key in pairs:
                self.report("pair_key_twice", word, word_index, key = key)
            else:
                pairs[key] = text
        elif entry.name not in self.flags:
            self.flags[entry.name] = value
        elif again:
            self.report("given_twice", word, word_index, form)
        return

    def _read_bundle(self, word: str) -> None:
        """
        The switches of a bundled word (`-lv` is `-l -v`), each read as if typed alone, in order. A counted flag's
        letters side by side (`-vv`) are one count, up to three; the same letter apart (`-vlv`) is the flag typed twice.
        """
        for letter, run in groupby(word[1:]):
            letters = "".join(run)
            entry = self.table[f"-{letter}"]
            counted = isinstance(entry, Flag) and entry.kind == "count"
            #* A run of a plain switch is the switch typed again and again; a counted flag's run is read once.
            for _ in range(1 if counted else len(letters)):
                self._read_entry(entry, f"-{letter}", f"-{letter}", None)
            if not counted or len(letters) == 1:
                continue
            if len(letters) > MOST_COUNTED:
                capped = word.replace(letters, letter * MOST_COUNTED)
                self.report("count_too_high", word, self.index - 1, capped, typed_value = letters)
            self.flags[entry.name] = min(len(letters), MOST_COUNTED)
        return
