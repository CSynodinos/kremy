"""
A class app's line: the app's flags before the path, the path to a command (a misplaced flag read past, a misspelled
name read on as the closest), then the command's own words, and the flags typed before the path joined with them.
"""
from .problems import FlagText, ProblemKind, ScannedCommand, UsageProblem, chain_problems
from .words import (
    HELP_ALL,
    AppEntries,
    VERSION,
    find_glued_int_flag,
    flag_table,
    help_asked,
    looks_like_flag,
    split_flag_word,
    switch_bundle,
    index_of_flag_word,
    )
from .unknown_flag import closest_name, switches_then_value
from .command import read_command_words, read_flag_word
from .early_flags import read_past_misplaced
from .tree import (
    app_entries,
    disabled_plugin_sentence,
    find_commands_with_flag,
    find_glued_int_flag_in_app,
    path_reached,
    plugin_on_path,
    )
from .._spec import (
    AppSpec,
    CommandSpec,
    Flag,
    GroupSpec,
    command_key,
    displayed_only,
    forms_of,
    )
from dataclasses import replace


__all__ = [
    "scan_app",
    ]


def scan_app(app: AppSpec, argv: list[str]) -> ScannedCommand:
    """
    Read a class app's command line: the app's flags before the path, the path to a command, then the command's own
    words (`read_command_words`, with every flag of its path).

    The path comes first, nothing between its words; every flag after the command, in any order; the app's flags may
    also come before the path (given before and after, one is given twice, a list's gathered in order). `--help`
    anywhere before `--` is the help of the path typed so far.

    Args:
        app (AppSpec): The app, as `Main` put it together.
        argv (list[str]): The words after the program's name.

    Returns:
        ScannedCommand: Its `path` the one read (to a command, or as far as it went for help).

    Raises:
        UsageProblem: The line's first problem, every other one in its `also`.
    """
    words = list(argv)
    end = words.index("--") if "--" in words else len(words)
    if (version := _ask_plugin_version(app, words[:end])) is not None:
        return version
    if asked := help_asked(words[:end]):
        return ScannedCommand(
            path = path_reached(app, words[:end]),
            help = True,
            help_all = asked == HELP_ALL,
            )

    problems: list[UsageProblem] = []
    entries = app_entries(app)
    before: dict[str, FlagText] = {}
    before_flag_forms: dict[str, list[str]] = {}
    index = _read_flags_before_path(
        app = app,
        words = words,
        entries = entries,
        before = before,
        before_flag_forms = before_flag_forms,
        problems = problems,
        )
    command, index = _read_path(
        app = app,
        words = words,
        index = index,
        entries = entries,
        problems = problems,
        )
    _name_foreign_early_flags(app, command, entries, problems)
    scanned_words = _read_command_words(
        app = app,
        command = command,
        words = words,
        index = index,
        entries = entries,
        problems = problems,
        )
    flags = _with_flags_before_path(
        app = app,
        command = command,
        words = words,
        index = index,
        end = end,
        before = before,
        after = scanned_words.flags,
        problems = problems,
        )
    if problems:
        raise chain_problems(problems)
    #* In the order typed: before the path, then after the command (a list's items are gathered so).
    flag_forms = {
        name: [*before_flag_forms.get(name, []), *scanned_words.flag_forms.get(name, [])]
        for name in (*before_flag_forms, *scanned_words.flag_forms)
        }
    return replace(scanned_words, flags = flags, flag_forms = flag_forms)


def _ask_plugin_version(app: AppSpec, words: list[str]) -> ScannedCommand | None:
    """
    Retrieves the plugin version if `--version` is asked for a plugin's path.
    Returns `None` if not asked for or the plugin has no version.

    Raises:
        UsageProblem: `--version=x`: it takes no value, as `--help` takes none.
    """
    if not app.plugin_versions:
        return None
    asked = next(
        (word for word in words if help_asked([word]) or word == VERSION or word.startswith(f"{VERSION}=")),
        None,
        )
    if asked is None or help_asked([asked]):
        return None
    plugin = plugin_on_path(app, words)
    if plugin not in app.plugin_versions:
        return None
    if asked != VERSION:
        raise UsageProblem("help_value", asked, app, fix = VERSION, at = words.index(asked))
    return ScannedCommand(path = path_reached(app, words), version = app.plugin_versions[plugin])


def _read_flags_before_path(
    app: AppSpec,
    words: list[str],
    entries: AppEntries,
    before: dict[str, FlagText],
    before_flag_forms: dict[str, list[str]],
    problems: list[UsageProblem],
    ) -> int:
    """
    The app's flags before the path (only they can be there: only they mean one thing everywhere), added to `before`,
    how each was typed to `before_flag_forms`.

    Returns:
        int: Where the path starts.

    Raises:
        UsageProblem: Every problem so far, at a flag that is nobody's.
    """
    table = flag_table(app)
    index = 0
    while index < len(words) and words[index] != "--" and looks_like_flag(words[index]):
        word = words[index]
        #* One of the app's flags, or a bundle of its switches (-lq), as after the command.
        after = read_flag_word(
            node = app,
            table = table,
            word = word,
            words = words,
            index = index + 1,
            flags = before,
            positionals_by_name = {},
            flag_forms = before_flag_forms,
            problems = problems,
            )
        if after is not None:
            index = after
            continue
        index = read_past_misplaced(
            app = app,
            node = app,
            words = words,
            index = index,
            entries = entries,
            problems = problems,
            )
    return index


def _read_path(
    app: AppSpec,
    words: list[str],
    index: int,
    entries: AppEntries,
    problems: list[UsageProblem],
    ) -> tuple[CommandSpec, int]:
    """
    The path, a word at a time, to a command; a misspelled name with a close one is read on as that one.

    Returns:
        tuple[CommandSpec, int]: The command, and where its own words start.

    Raises:
        UsageProblem: Every problem so far, where the path can't go on.
    """
    node: AppSpec | GroupSpec = app
    while True:
        if index == len(words) or words[index] == "--":
            problems.append(UsageProblem(
                kind = "missing_command",
                word = "",
                node = node,
                fix = f"<{'|'.join(displayed_only(node.children))}>",
                at = index,
                ))
            raise chain_problems(problems)
        word = words[index]
        if looks_like_flag(word):
            index = read_past_misplaced(
                app = app,
                node = node,
                words = words,
                index = index,
                entries = entries,
                problems = problems,
                )
            continue
        found = node.children.get(command_key(word))
        if found is None:
            if word in node.private_methods:
                problems.append(UsageProblem("private_command", word, node, at = index))
                raise chain_problems(problems)
            if (sentence := disabled_plugin_sentence(node, word)) is not None:
                problems.append(UsageProblem("disabled_plugin", word, node, fix = sentence, at = index))
                raise chain_problems(problems)
            close = closest_name(command_key(word), displayed_only(node.children))
            problems.append(UsageProblem(
                kind = "unknown_command",
                word = word,
                node = node,
                fix = close,
                at = index,
                ))
            if not close:
                raise chain_problems(problems)
            found = node.children[close]
        index += 1
        if isinstance(found, CommandSpec):
            return found, index
        node = found


def _name_foreign_early_flags(
    app: AppSpec,
    command: CommandSpec,
    entries: AppEntries,
    problems: list[UsageProblem],
    ) -> None:
    """
    A flag typed before the command that the command's path doesn't have is another branch's, and moving it after
    the command wouldn't help: it is worded as after the command (`foreign_flag`), not as too early.
    """
    table = flag_table(command)
    for place, problem in enumerate(problems):
        if problem.kind != "flag_too_early":
            continue
        form = split_flag_word(problem.word)[0]
        if form in table or find_glued_int_flag(problem.word, table) is not None or switch_bundle(form, table):
            continue
        if switches_then_value(form, problem.word, table) is not None:
            continue
        word = problem.word
        if owners := find_commands_with_flag(app, command, word):
            word = word[:2] if find_glued_int_flag_in_app(app, word) is not None else word
        elif problem.fix or switch_bundle(form, entries.switches):
            #* A bundle (`-qn5`): told by its first letter the command doesn't have, as that flag typed alone is.
            letter = next((f"-{letter}" for letter in form[1:] if f"-{letter}" not in table), "")
            word, owners = letter, find_commands_with_flag(app, command, letter) if letter else ()
        if owners:
            problems[place] = UsageProblem(
                kind = "foreign_flag",
                word = word,
                node = command,
                owners = owners,
                at = problem.at,
                )
    return


def _read_command_words(
    app: AppSpec,
    command: CommandSpec,
    words: list[str],
    index: int,
    entries: AppEntries,
    problems: list[UsageProblem],
    ) -> ScannedCommand:
    """
    The command's own words, from `index`, every flag of its path among them, their problems added to the line's; a
    flag of another branch is worded as such (`foreign_flag`).
    """
    scanned, found = read_command_words(command, words[index:], app_entries = entries)
    for problem in found:
        if problem.kind == "unknown_flag" and (owners := find_commands_with_flag(app, command, problem.word)):
            #* -j3 is named by its flag, -j: the 3 is its value.
            glued = find_glued_int_flag_in_app(app, problem.word) is not None
            problem = UsageProblem(
                kind = "foreign_flag",
                word = problem.word[:2] if glued else problem.word,
                node = command,
                owners = owners,
                at = problem.at,
                )
        problem.start = index
        if problem.at >= 0:
            problem.at += index                             # from the command's words to the whole line's
        problems.append(problem)
    return scanned


def _flag_word(flag: Flag, word: str) -> str:
    """
    The word as the flag's own: the word itself, or the flag's letter when the word is a bundle holding it.

    Args:
        flag (Flag): The flag the word types.
        word (str): The word as typed.

    Returns:
        str: What a message calls the flag.

    Examples:
        With `quiet`, whose letter is `-q`:

        - `_flag_word(quiet, "--quiet")` is `"--quiet"`.
        - `_flag_word(quiet, "-lq")` is `"-q"`.
    """
    if split_flag_word(word)[0] in forms_of(flag):
        return word
    return next(form for form in forms_of(flag) if len(form) == 2 and form[1] in word)


def _drop_reported(problems: list[UsageProblem], kind: ProblemKind, flag: Flag, *, value: str = "") -> None:
    """
    Leave out a flag's problem already found after the command (`--region a go --region b --region c`): typed three
    times it is one mistake, reported once, at the second.
    """
    problems[:] = [
        problem for problem in problems
        if not (problem.kind == kind and problem.value == value and split_flag_word(problem.word)[0] in forms_of(flag))
        ]
    return


def _with_flags_before_path(
    app: AppSpec,
    command: CommandSpec,
    words: list[str],
    index: int,
    end: int,
    before: dict[str, FlagText],
    after: dict[str, FlagText],
    problems: list[UsageProblem],
    ) -> dict[str, FlagText]:
    """
    The command's flags with the app's typed before the path: a list's or a dict's gathered in the order typed, any other given
    on both sides a `given_twice` problem (at its word after the command).

    Args:
        app (AppSpec): The app.
        command (CommandSpec): The command.
        words (list[str]): The line.
        index (int): Where the command's own words start.
        end (int): Where `--` is, or the line's end.
        before (dict[str, FlagText]): The flags typed before the path.
        after (dict[str, FlagText]): The flags typed after the command.
        problems (list[UsageProblem]): The line's problems.
    """
    flags = dict(after)
    for name, text in before.items():
        typed_after = flags.get(name)
        if typed_after is None:
            flags[name] = text
        elif isinstance(text, list) and isinstance(typed_after, list):
            flags[name] = [*text, *typed_after]
        elif isinstance(text, dict) and isinstance(typed_after, dict):
            flags[name] = {**text, **typed_after}
            for twice in (key for key in text if key in typed_after):
                flag = next(entry for entry in app.flags if entry.name == name)
                again = index_of_flag_word(
                    entry = flag,
                    node = command,
                    words = words,
                    start = index,
                    end = end,
                    )
                _drop_reported(problems, "pair_key_twice", flag, value = twice)
                problems.append(UsageProblem(
                    kind = "pair_key_twice",
                    word = _flag_word(flag, words[again]),
                    node = command,
                    at = again,
                    start = index,
                    value = twice,
                    ))
        else:
            flag = next(entry for entry in app.flags if entry.name == name)
            again = index_of_flag_word(
                entry = flag,
                node = command,
                words = words,
                start = index,
                end = end,
                )
            _drop_reported(problems, "given_twice", flag)
            problems.append(UsageProblem(
                kind = "given_twice",
                word = _flag_word(flag, words[again]),
                node = command,
                fix = flag.form,
                at = again,
                start = index,
                ))
    return flags
