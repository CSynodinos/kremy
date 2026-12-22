"""
A flag word before a class app's command that isn't one of the app's flags: one the app declares, typed too early
(the fix moves it, and its value, after the command), or one it declares nowhere (worded as at a command), and how
many words it took, so the line is read on past it.
"""
from .problems import UsageProblem, chain_problems
from .words import (
    HELP,
    AppEntries,
    flag_table,
    is_switch,
    looks_like_flag,
    split_flag_word,
    switch_bundle,
    value_word_count,
    )
from .unknown_flag import is_whole_in_its_word, next_word_is_ambiguous, switches_then_value, unknown_flag_problem
from .tree import entries_at, find_glued_int_flag_in_app
from .._spec import AppSpec, GroupSpec
from typing import NamedTuple


__all__ = [
    "read_past_misplaced",
    ]


def read_past_misplaced(
    app: AppSpec,
    node: AppSpec | GroupSpec,
    words: list[str],
    index: int,
    entries: AppEntries,
    problems: list[UsageProblem],
    ) -> int:
    """
    A flag word before the command that isn't one of the app's flags, its problem added (`_misplaced_flag`).

    Returns:
        int: The place after it (and its value).

    Raises:
        UsageProblem: Every problem so far, when the flag is nobody's: reading on would be a guess.
    """
    skipped = _misplaced_flag(
        app = app,
        node = node,
        words = words,
        index = index,
        entries = entries,
        )
    problems.append(skipped.problem)
    if skipped.taken is None:
        raise chain_problems(problems)
    return index + skipped.taken


class _Skipped(NamedTuple):
    """A flag word misplaced: its problem, and how many words it took (`None`: nobody's, so stop there)."""
    problem: UsageProblem
    taken: int | None


def _misplaced_flag(
    app: AppSpec,
    node: AppSpec | GroupSpec,
    words: list[str],
    index: int,
    entries: AppEntries,
    ) -> _Skipped:
    """
    The problem with a flag word before the command: one the app declares nowhere (worded as at a command: unknown,
    the wrong dashes, bundled, glued), the help with a value (`help_value`), or one it declares, too early (`flag_too_early`), with the line that moves it,
    and its value, to the end.

    Args:
        app (AppSpec): The app.
        node (AppSpec | GroupSpec): Where the path had got to.
        words (list[str]): The line.
        index (int): Where the flag word is.
        entries (AppEntries): Every flag of the app.
    """
    word = words[index]
    form, value = split_flag_word(word)
    if form in HELP:
        #* The help asked for is found before any word is read: this one has a value, which help never takes.
        return _Skipped(UsageProblem("help_value", word, node, fix = form, at = index), 1)
    table = entries_at(entries, node, words, index + 1)
    anywhere = table.get(form)
    glued = find_glued_int_flag_in_app(app, word) if anywhere is None else None
    if anywhere is None and (glued is not None or (value is None and switch_bundle(form, table) is not None)):
        #* -dl before the command, both switches of the app's, or -d5, a flag and its number: moved whole, as one flag
        #* typed too early is.
        moved = [*words[:index], *words[index + 1:]]
        at = moved.index("--") if "--" in moved else len(moved)
        problem = UsageProblem(
            kind = "flag_too_early",
            word = word,
            node = node,
            at = index,
            line = (*moved[:at], word, *moved[at:]),
            moved = 1,
            )
        return _Skipped(problem, 1)
    bundle = switches_then_value(form, word, table) if anywhere is None else None
    if bundle is not None and (bundle[1] is None or _value_follows(words, index)):
        #* -qn5 (or -qn 5) before the command, short flags of the app's ending in one that takes a value: moved after
        #* the command, each flag a word of its own (`-q -n 5`), its value with it.
        count = 1 if bundle[1] is None else 2
        moved = [*words[:index], *words[index + count:]]
        at = moved.index("--") if "--" in moved else len(moved)
        problem = UsageProblem(
            kind = "flag_too_early",
            word = word,
            node = node,
            fix = bundle[0],
            at = index,
            line = (*moved[:at], *bundle[0].split(" "), *words[index + 1:index + count], *moved[at:]),
            moved = count,
            )
        return _Skipped(problem, count)
    if anywhere is None:
        problem, meant = unknown_flag_problem(node, word, form, flag_table(node))
        problem.at = index
        if is_whole_in_its_word(problem, meant):
            return _Skipped(problem, 1)
        if meant is None or next_word_is_ambiguous(
            problem = problem,
            meant = meant,
            form = form,
            value = value,
            words = words,
            index = index + 1,
            app_entries = entries,
            ):
            return _Skipped(problem, None)
        return _Skipped(problem, 1 + value_word_count(meant, value, words, index + 1))
    count = 1
    if value is None and not is_switch(anywhere) and _value_follows(words, index):
        count = 2
    moved = [*words[:index], *words[index + count:]]
    at = moved.index("--") if "--" in moved else len(moved)
    line = (*moved[:at], *words[index:index + count], *moved[at:])
    problem = UsageProblem(
        kind = "flag_too_early",
        word = word,
        node = node,
        at = index,
        line = line,
        moved = count,
        )
    return _Skipped(problem, count)


def _value_follows(words: list[str], index: int) -> bool:
    """Whether the word after a flag word is its value: there is one, and it is neither `--` nor a flag."""
    return index + 1 < len(words) and words[index + 1] != "--" and not looks_like_flag(words[index + 1])
