"""
A command's own words: `scan_commandspec` reads them, a flag at a time (`read_flag_word`), the words typed by
place counted against the positionals; a positional's bracketed word the shell split at its spaces found whole.
"""
from .problems import FlagText, ProblemKind, ScannedCommand, UsageProblem, chain_problems
from .words import (
    HELP,
    HELP_ALL,
    AppEntries,
    flag_table,
    find_glued_int_flag,
    help_asked,
    is_switch,
    looks_like_flag,
    split_flag_word,
    switch_bundle,
    value_word_count,
    )
from .unknown_flag import is_whole_in_its_word, unknown_flag_problem, next_word_is_ambiguous
from .._spec import REQUIRED, CommandSpec, Flag, Node, Positional, bracket_shape, without_trailing_underscore
from itertools import groupby
from typing import Final


__all__ = [
    "read_command_words",
    "read_flag_word",
    "scan_commandspec",
    ]


def scan_commandspec(spec: CommandSpec, argv: list[str]) -> ScannedCommand:
    """
    Read a function app's command line against its command (`read_command_words`).

    Args:
        spec (CommandSpec): The command.
        argv (list[str]): Its words.

    Returns:
        ScannedCommand: The positionals and flags as text, or `help = True`.

    Raises:
        UsageProblem: The line's first problem, every other one in its `also`.
    """
    scanned, problems = read_command_words(spec, argv)
    if problems:
        raise chain_problems(problems)
    return scanned


def read_command_words(
    spec: CommandSpec,
    argv: list[str],
    *,
    app_entries: AppEntries | None = None,
    ) -> tuple[ScannedCommand, list[UsageProblem]]:
    """
    Read a command line against a command.

    Each word is one of: `--` (every word after it is a positional); `--help` or `-h` (help, at once, nothing else
    read); a flag, `--name` or `-x`, its value after `=` or in the next word (which may not look like a flag), `_`
    read as `-`; short switches bundled (`-lq` is `-l -q`); a negative number (`-5`), a value; anything else a
    positional (`-` alone too). A positional typed by name takes a value as a value flag does, and the words typed by
    place fill the positionals left, in order.

    Args:
        spec (CommandSpec): The command.
        argv (list[str]): Its words (for a class app, those after the path).
        app_entries (AppEntries | None): For a class app, every flag the app declares anywhere: a flag of another
            branch is read past by its own kind, not given up on.

    Returns:
        tuple[ScannedCommand, list[UsageProblem]]: The positionals and flags as text, or `help = True`; and every
            problem of the words, in no order.
    """
    words = list(argv)
    #* Help anywhere before `--` wins: nothing else on the line is read.
    help_boundary = words.index("--") if "--" in words else len(words)
    if asked := help_asked(words[:help_boundary]):
        return ScannedCommand(
            path = spec.path,
            help = True,
            help_all = asked == HELP_ALL,
            ), []

    positionals: list[str] = []
    positional_at: list[int] = []                       # where each word typed by place is
    #* Where a positional typed by name has its value: (the word's place, what comes before the value in it).
    named_at: dict[str, tuple[int, str]] = {}
    flags: dict[str, FlagText] = {}
    named_positionals: dict[str, str] = {}
    flag_forms: dict[str, list[str]] = {}
    table = flag_table(spec)
    problems: list[UsageProblem] = []
    stopped = False                                     # once reading on would be guesswork
    only_positionals = False
    index = 0
    while index < len(words):
        at = index
        word = words[index]
        index += 1
        if word == "--" and not only_positionals:
            only_positionals = True
            continue
        if only_positionals or not looks_like_flag(word):
            positionals.append(word)
            positional_at.append(at)
            continue
        form, value = split_flag_word(word)
        if form in HELP:
            #* Help typed alone was found before the loop: here it has a value, which help never takes.
            problems.append(UsageProblem(
                kind = "help_value",
                word = word,
                node = spec,
                fix = form,
                at = at,
                ))
            continue
        after = read_flag_word(
            node = spec,
            table = table,
            word = word,
            words = words,
            index = index,
            flags = flags,
            named_positionals = named_positionals,
            flag_forms = flag_forms,
            problems = problems,
            )
        if after is not None:
            named = table.get(form)
            if isinstance(named, Positional) and named.name in named_positionals:
                named_at[named.name] = (at, f"{word.partition('=')[0]}=") if value is not None else (after - 1, "")
            index = after
            continue
        misread = unknown_flag_problem(
            node = spec,
            word = word,
            form = form,
            table = table,
            app_entries = app_entries,
            )
        misread.problem.at = at
        problems.append(misread.problem)
        if is_whole_in_its_word(misread.problem, misread.meant):
            continue
        meant = misread.meant
        if meant is None or next_word_is_ambiguous(
            problem = misread.problem,
            meant = meant,
            form = form,
            value = value,
            words = words,
            index = index,
            app_entries = app_entries,
            ):
            #* Whether the next word is its value can't be known: stop here, never guess.
            stopped = True
            break
        taken = value_word_count(meant, value, words, index)
        if isinstance(meant, Positional) and meant in spec.positionals:
            #* Counted as filled: its fix types it (by name, or in its place), so it is no "too few" as well.
            named_positionals[meant.name] = words[index] if taken else (value or "")
        index += taken

    if not stopped:
        _join_split_lists(
            spec = spec,
            words = words,
            positionals = positionals,
            positional_at = positional_at,
            named_positionals = named_positionals,
            named_at = named_at,
            problems = problems,
            )
        try:
            _check_positional_count(spec, positionals, positional_at, named_positionals)
        except UsageProblem as problem:
            problems.append(problem)
    #* Which positional each word by place filled, recorded where they are filled.
    open_slots = [p.name for p in spec.positionals if not p.variadic and p.name not in named_positionals]
    return ScannedCommand(
        path = spec.path,
        words_by_place = tuple(positionals),
        flags = flags,
        positionals_by_name = named_positionals,
        positionals_by_place = dict(zip(open_slots, positionals)),
        flag_forms = flag_forms,
        ), problems


def read_flag_word(
    node: Node,
    table: dict[str, Flag | Positional],
    word: str,
    words: list[str],
    index: int,
    flags: dict[str, FlagText],
    named_positionals: dict[str, str],
    flag_forms: dict[str, list[str]],
    problems: list[UsageProblem],
    ) -> int | None:
    """
    A flag word read, when it names something of `table` (`_read_entry`), is a bundle of its short switches
    (`_read_bundle`) or a one-letter int flag glued to its digits (`-d5`); `None` when it is none of them, so the
    caller says what is wrong with it.

    Args:
        node (Node): What the line is read against (a problem's).
        table (dict[str, Flag | Positional]): What can be typed by name there, by form (`flag_table`).
        word (str): The word as typed.
        words (list[str]): The words read.
        index (int): The place after the word.
        flags (dict[str, FlagText]): The flags read so far.
        named_positionals (dict[str, str]): The positionals typed by name so far.
        flag_forms (dict[str, list[str]]): How each was typed so far.
        problems (list[UsageProblem]): The line's problems.

    Returns:
        int | None: The place after the flag (and its value), or `None`.
    """
    form, value = split_flag_word(word)
    entry = table.get(form)
    if entry is not None:
        return _read_entry(
            node = node,
            entry = entry,
            word = word,
            value = value,
            words = words,
            index = index,
            flags = flags,
            named_positionals = named_positionals,
            flag_forms = flag_forms,
            problems = problems,
            )
    if value is None and (bundle := switch_bundle(form, table)) is not None:
        _read_bundle(
            node = node,
            bundle = bundle,
            word = word,
            index = index,
            flags = flags,
            flag_forms = flag_forms,
            problems = problems,
            )
        return index                                    # a switch takes no word: the place is kept
    if (glued := find_glued_int_flag(word, table)) is not None:
        #* -d5 is -d 5, a spelling: read as the flag typed alone, its value the digits.
        entry, digits = glued
        return _read_entry(
            node = node,
            entry = entry,
            word = f"-{form[1]}",
            value = digits,
            words = words,
            index = index,
            flags = flags,
            named_positionals = named_positionals,
            flag_forms = flag_forms,
            problems = problems,
            )
    return None


def _read_entry(
    node: Node,
    entry: Flag | Positional,
    word: str,
    value: str | None,
    words: list[str],
    index: int,
    flags: dict[str, FlagText],
    named_positionals: dict[str, str],
    flag_forms: dict[str, list[str]],
    problems: list[UsageProblem],
    ) -> int:
    """
    A word that names a flag, or a positional typed by name: a switch alone, a value after `=` or in the next word, a
    list gathered. What it gave is added to `flags` or `named_positionals`, a problem to `problems`.

    Args:
        node (Node): What the line is read against (a problem's).
        entry (Flag | Positional): What the word named.
        word (str): The word as typed.
        value (str | None): What followed `=`, if anything.
        words (list[str]): The words read.
        index (int): The place after the word.
        flags (dict[str, FlagText]): The flags read so far.
        named_positionals (dict[str, str]): The positionals typed by name so far.
        flag_forms (dict[str, list[str]]): How each was typed so far; this word's form is added.
        problems (list[UsageProblem]): The line's problems.

    Returns:
        int: The place after the flag (and its value).
    """
    at = index - 1
    #* A fix keeps the form typed: -v stays -v, never --verbose.
    typed = split_flag_word(word)[0]
    flag_forms.setdefault(entry.name, []).append(typed)

    def problem(kind: ProblemKind, fix: str, typed_value: str = "") -> UsageProblem:
        return UsageProblem(
            kind = kind,
            word = word,
            node = node,
            fix = fix,
            at = at,
            value = typed_value,
            )

    #* Typed a third time or more, it is still one mistake: reported once, at the second.
    again = len(flag_forms[entry.name]) == 2
    if is_switch(entry):
        if value is not None:
            problems.append(problem("switch_value", typed))
        elif entry.name in flags and again:
            problems.append(problem("given_twice", typed))
        flags[entry.name] = 1 if isinstance(entry, Flag) and entry.kind == "count" else True
        return index
    if value is None:
        #* The next word is the value unless it looks like a flag: --region --verbose is never region "--verbose".
        if index == len(words) or looks_like_flag(words[index]):
            problems.append(problem("missing_value", f"{typed}=VALUE"))
            return index
        value = words[index]
        index += 1
    if isinstance(entry, Positional):
        if entry.name in named_positionals and again:
            problems.append(problem("given_twice", typed))
        named_positionals[entry.name] = value
    elif entry.kind == "list":
        gathered = flags.setdefault(entry.name, [])
        assert isinstance(gathered, list)
        gathered.append(value)
    elif entry.kind == "dict":
        #* One KEY=VALUE, split at the first =: the value may hold more of them, or be empty.
        key, equals, text = value.partition("=")
        pairs = flags.setdefault(entry.name, {})
        assert isinstance(pairs, dict)
        if not equals:
            problems.append(problem("pair_no_equals", f"{value}=VALUE", value))
        elif not key:
            problems.append(problem("pair_no_key", f"KEY={text}", value))
        elif key in pairs:
            problems.append(problem("pair_key_twice", "", key))
        else:
            pairs[key] = text
    elif entry.name in flags:
        if again:
            problems.append(problem("given_twice", typed))
    else:
        flags[entry.name] = value
    return index


#* The most a counted flag counts to: -vvv.
_MOST_COUNTED: Final = 3


def _read_bundle(
    node: Node,
    bundle: list[tuple[str, Flag | Positional]],
    word: str,
    index: int,
    flags: dict[str, FlagText],
    flag_forms: dict[str, list[str]],
    problems: list[UsageProblem],
    ) -> None:
    """
    The switches of a bundled word (`-lv` is `-l -v`), each read as if typed alone, in order. A switch takes no word, so
    the place is kept. A counted flag's letters side by side (`-vv`) are one count, up to three; the same letter
    apart (`-vlv`) is the flag typed twice.

    Args:
        node (Node): What the line is read against (a problem's).
        bundle (list[tuple[str, Flag | Positional]]): Each letter of the word, with its switch.
        word (str): The word as typed.
        index (int): The place after the word.
        flags (dict[str, FlagText]): The flags read so far.
        flag_forms (dict[str, list[str]]): How each was typed so far.
        problems (list[UsageProblem]): The line's problems.
    """
    for letter, run in groupby(bundle, key = lambda item: item[0]):
        switches = list(run)
        entry = switches[0][1]
        counted = isinstance(entry, Flag) and entry.kind == "count"
        #* A run of a plain switch is the switch typed again and again; a counted flag's run is read once.
        for _ in range(1 if counted else len(switches)):
            _read_entry(
                node = node,
                entry = entry,
                word = f"-{letter}",
                value = None,
                words = [],
                index = index,
                flags = flags,
                named_positionals = {},
                flag_forms = flag_forms,
                problems = problems,
                )
        if not counted or len(switches) == 1:
            continue
        assert isinstance(entry, Flag)
        if len(switches) > _MOST_COUNTED:
            capped = word.replace(letter * len(switches), letter * _MOST_COUNTED)
            problems.append(UsageProblem(
                kind = "count_too_high",
                word = word,
                node = node,
                fix = capped,
                at = index - 1,
                value = letter,
                ))
        flags[entry.name] = min(len(switches), _MOST_COUNTED)


def _join_split_lists(
    spec: CommandSpec,
    words: list[str],
    positionals: list[str],
    positional_at: list[int],
    named_positionals: dict[str, str],
    named_at: dict[str, tuple[int, str]],
    problems: list[UsageProblem],
    ) -> None:
    """
    Find a positional's bracketed word the shell split at its spaces (`[1, 2]` typed unquoted is `[1,` and `2]`): a
    word for a positional typed in brackets that opens one and doesn't close it, then the words typed by place right
    after it, up to the first that closes it. Each is a `split_list` problem, its fix the pieces joined, and is read
    as that one word from then on (so it is no "too many" as well).

    Args:
        spec (CommandSpec): The command.
        words (list[str]): The words read.
        positionals (list[str]): The words typed by place: the pieces are joined in it.
        positional_at (list[int]): Where each of them is in `words`, kept in step.
        named_positionals (dict[str, str]): The positionals typed by name: a split one's value is joined.
        named_at (dict[str, tuple[int, str]]): Where each one's value is, and what comes before it in its word.
        problems (list[UsageProblem]): The line's problems: one added per split word.
    """

    def in_brackets(positional: Positional) -> bool:
        return not positional.variadic and bracket_shape(positional.annotation) is not None

    def closing(first: str, at: int) -> list[int] | None:
        #* The places of the words typed by place right after `at` that make one bracketed word with it, or None.
        if not first.startswith("[") or "]" in first:
            return None
        found: list[int] = []
        place = at + 1
        while place in positional_at:
            piece = words[place]
            found.append(place)
            if "[" in piece:
                return None
            if "]" in piece:
                return found if piece.endswith("]") and piece.count("]") == 1 else None
            place += 1
        return None

    def problem(name: str, at: int, head: str, pieces: list[str]) -> str:
        joined = pieces[0]
        for piece in pieces[1:]:
            #* Next to a comma or a bracket the space was the user's slip; between two words, an item's own.
            glued = joined.endswith((",", "[")) or piece.startswith((",", "]"))
            joined = f"{joined}{'' if glued else ' '}{piece}"
        problems.append(UsageProblem(
            kind = "split_list",
            word = " ".join(pieces),
            node = spec,
            fix = f"{head}{joined}",
            at = at,
            moved = len(pieces),
            value = name,
            ))
        return joined

    by_name = {positional.name: positional for positional in spec.positionals}
    for name, (at, head) in named_at.items():
        typed = named_positionals[name]
        following = closing(typed, at) if in_brackets(by_name[name]) else None
        if following is None:
            continue
        pieces = [typed, *(words[place] for place in following)]
        named_positionals[name] = problem(name, at, head, pieces)
        for place in following:
            removed = positional_at.index(place)
            del positionals[removed]
            del positional_at[removed]
    open_slots = [p for p in spec.positionals if not p.variadic and p.name not in named_positionals]
    slot = 0
    while slot < min(len(open_slots), len(positionals)):
        at = positional_at[slot]
        following = closing(positionals[slot], at) if in_brackets(open_slots[slot]) else None
        if following is not None:
            pieces = [positionals[slot], *(words[place] for place in following)]
            positionals[slot] = problem(open_slots[slot].name, at, "", pieces)
            del positionals[slot + 1:slot + 1 + len(following)]
            del positional_at[slot + 1:slot + 1 + len(following)]
        slot += 1
    return


def _check_positional_count(
    spec: CommandSpec,
    positionals: list[str],
    positional_at: list[int],
    named_positionals: dict[str, str],
    ) -> None:
    """
    Refuse too few or too many words typed by place. They fill the positionals not typed by name, in order (Python
    puts the required ones first); the rest go to `*args`, if there is one.

    Raises:
        UsageProblem: `too_few` (its fix the missing ones as the help names them, `<name> <times>`), or `too_many`
            (at the first extra word).
    """
    fixed = [positional for positional in spec.positionals if not positional.variadic]
    variadic = len(fixed) < len(spec.positionals)
    open_slots = [positional for positional in fixed if positional.name not in named_positionals]
    required = sum(positional.default is REQUIRED for positional in open_slots)
    if len(positionals) < required:
        missing = " ".join(
            f"<{without_trailing_underscore(positional.name)}>" for positional in open_slots[len(positionals):required]
            )
        raise UsageProblem("too_few", "", spec, fix = missing)
    if not variadic and len(positionals) > len(open_slots):
        extra = len(open_slots)
        raise UsageProblem("too_many", positionals[extra], spec, at = positional_at[extra])
    return
