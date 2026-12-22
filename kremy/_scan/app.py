"""
A class app's line: the app's flags before the path, the path to a command (a misplaced flag read past, a misspelled
name read on as the closest), then the command's own words, and the flags typed before the path joined with them.
"""
from .problems import FlagText, ProblemKind, ScannedCommand, UsageProblem, chain_problems
from .words import (
    HELP_ALL,
    VERSION,
    flag_table,
    help_asked,
    index_of_flag_word,
    looks_like_flag,
    read_flag_word,
    split_flag_word,
    )
from .line_reader import LineReader
from .unknown_flag import read_bundle_with_value
from .command import CommandReader
from .early_flags import read_past_early_flag
from .tree import (
    AppEntries,
    find_commands_with_flag,
    find_glued_int_flag_in_app,
    path_reached,
    plugin_on_path,
    unknown_command_problem,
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
    words (`CommandReader`, with every flag of its path).

    The path comes first, nothing between its words; every flag after the command, in any order; the app's flags may
    also come before the path (given before and after, one is given twice, a list's gathered in order). `--help`
    anywhere before `--` is the help of the path typed so far.

    Args:
        app (AppSpec): The app, as `Main` put it together.
        argv (list[str]): The words after the program's name.

    Returns:
        ScannedCommand: Its `path` the one read (to a command, or as far as it went for help).

    Raises:
        UsageProblem: The line's first problem, every other one in its `later_problems`.
    """
    words = list(argv)
    before_dashes = words[:words.index("--")] if "--" in words else words
    if (version := _ask_plugin_version(app, before_dashes)) is not None:
        return version
    if asked := help_asked(before_dashes):
        return ScannedCommand(path = path_reached(app, before_dashes), help = True, help_all = asked == HELP_ALL)

    app_entries = AppEntries(app)
    before = LineReader(app, words)
    command = _read_path(app, before, app_entries)
    after = CommandReader(command, words, before.index, app_entries = app_entries)
    after.read()
    problems = [
        *(_with_its_owner(app, command, problem, app_entries) for problem in before.problems),
        *(_with_its_owner(app, command, problem, app_entries) for problem in after.problems),
        ]
    flags = _join_flags(before, after, len(before_dashes), problems)
    if problems:
        raise chain_problems(problems)
    #* In the order typed: before the path, then after the command (a list's items are gathered so).
    flag_forms = {
        name: [*before.flag_forms.get(name, []), *after.flag_forms.get(name, [])]
        for name in (*before.flag_forms, *after.flag_forms)
        }
    return replace(after.scanned(), flags = flags, flag_forms = flag_forms)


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
        raise UsageProblem("help_value", asked, app, fix = (VERSION,), word_index = words.index(asked))
    return ScannedCommand(path = path_reached(app, words), version = app.plugin_versions[plugin])


def _read_path(app: AppSpec, line: LineReader, app_entries: AppEntries) -> CommandSpec:
    """
    The app's flags before the path (only they can be there: only they mean one thing everywhere), then the path, a word
    at a time, to a command, where the line is left; a misspelled name with a close one is read on as that one.

    Raises:
        UsageProblem: Every problem so far, where the path can't go on.
    """
    node: AppSpec | GroupSpec = app
    while True:
        word = line.words[line.index] if line.index < len(line.words) else "--"
        if word == "--":
            line.problems.append(UsageProblem(
                kind = "missing_command",
                word = "",
                node = node,
                fix = (f"<{'|'.join(displayed_only(node.children))}>",),
                word_index = line.index,
                ))
            raise chain_problems(line.problems)
        if looks_like_flag(word):
            if node is not app or not line.read_flag_word():
                read_past_early_flag(app, node, line, app_entries)
            continue
        child = node.children.get(command_key(word))
        if child is None:
            line.problems.append(problem := unknown_command_problem(node, word, line.index))
            if not problem.fix:
                raise chain_problems(line.problems)
            child = node.children[problem.fix[0]]
        line.index += 1
        if isinstance(child, CommandSpec):
            return child
        node = child


def _with_its_owner(app: AppSpec, command: CommandSpec, problem: UsageProblem, app_entries: AppEntries) -> UsageProblem:
    """
    A flag the command's path doesn't have, which another branch does, told as that branch's (`foreign_flag`), typed after
    the command (`unknown_flag`) or before it (`flag_too_early`: moving it after the command wouldn't help). Any other
    problem as it is.
    """
    word = problem.word
    if problem.node is command:
        if problem.kind != "unknown_flag":
            return problem
        owners = find_commands_with_flag(app, command, word)
    else:
        table = flag_table(command)
        form = split_flag_word(word)[0]
        if problem.kind != "flag_too_early" or read_flag_word(form, table) or read_bundle_with_value(word, table):
            return problem
        owners = find_commands_with_flag(app, command, word)
        read = read_flag_word(form, app_entries.switches)
        if not owners and (problem.fix or (read is not None and read.is_bundle)):
            #* A bundle (`-qn5`): told by its first letter the command doesn't have, as that flag typed alone is.
            word = next((f"-{letter}" for letter in form[1:] if f"-{letter}" not in table), "")
            owners = find_commands_with_flag(app, command, word) if word else ()
    if not owners:
        return problem
    #* -j3 is named by its flag, -j: the 3 is its value.
    glued = find_glued_int_flag_in_app(app, word) is not None
    return replace(
        problem,
        kind = "foreign_flag",
        word = word[:2] if glued else word,
        node = command,
        fix = (),
        word_count = 1,
        owners = owners,
        )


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


def _join_flags(
    before: LineReader,
    after: LineReader,
    end: int,
    problems: list[UsageProblem],
    ) -> dict[str, FlagText]:
    """
    The command's flags with the app's typed before the path: a list's or a dict's gathered in the order typed, any
    other given on both sides a problem, at its word after the command.

    Args:
        before (LineReader): What was typed before the path.
        after (LineReader): What was typed after the command.
        end (int): Where `--` is, or the line's end.
        problems (list[UsageProblem]): The line's problems.
    """
    flags = dict(after.flags)
    for name, text in before.flags.items():
        typed_after = flags.get(name)
        kind: ProblemKind = "given_twice"
        keys = [""]
        if typed_after is None:
            flags[name] = text
            continue
        if isinstance(text, list) and isinstance(typed_after, list):
            flags[name] = [*text, *typed_after]
            continue
        if isinstance(text, dict) and isinstance(typed_after, dict):
            flags[name] = {**text, **typed_after}
            kind, keys = "pair_key_twice", [key for key in text if key in typed_after]
        flag = next(entry for entry in before.node.flags if entry.name == name)
        for key in keys:
            #* Typed three times (`--region a go --region b --region c`) it is one mistake, reported once, at the second.
            problems[:] = [
                problem for problem in problems
                if (problem.kind, problem.key) != (kind, key) or split_flag_word(problem.word)[0] not in forms_of(flag)
                ]
            word_index = index_of_flag_word(
                entry = flag,
                node = after.node,
                words = after.words,
                start = after.command_start,
                end = end,
                )
            problems.append(UsageProblem(
                kind = kind,
                word = _flag_word(flag, after.words[word_index]),
                node = after.node,
                fix = () if key else (flag.form,),
                word_index = word_index,
                command_start = after.command_start,
                key = key,
                ))
    return flags
