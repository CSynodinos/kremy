"""
A flag word before a class app's command that isn't one of the app's flags: one the app declares, typed too early
(the fix moves it, and its value, after the command), or one it declares nowhere (worded as at a command), and how
many words it took, so the line is read on past it.
"""
from .problems import UsageProblem, first_with_rest
from .words import (
    flag_table,
    find_glued_int_flag,
    is_switch,
    looks_like_flag,
    split_flag_word,
    switch_bundle,
    value_word_count,
    )
from .meant import ONE_WORD, unknown_flag_problem, would_guess
from .._spec import AppSpec, Flag, GroupSpec, Positional
from typing import NamedTuple


__all__ = [
    "read_past_misplaced",
    ]


def read_past_misplaced(
    app: AppSpec,
    node: AppSpec | GroupSpec,
    words: list[str],
    index: int,
    entries: dict[str, Flag | Positional],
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
        raise first_with_rest(problems)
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
    entries: dict[str, Flag | Positional],
    ) -> _Skipped:
    """
    The problem with a flag word before the command: one the app declares nowhere (worded as at a command: unknown,
    the wrong dashes, bundled, glued), or one it declares, too early (`flag_too_early`), with the line that moves it,
    and its value, to the end.

    Args:
        app (AppSpec): The app.
        node (AppSpec | GroupSpec): Where the path had got to.
        words (list[str]): The line.
        index (int): Where the flag word is.
        entries (dict[str, Flag | Positional]): Every flag of the app.
    """
    word = words[index]
    form, value = split_flag_word(word)
    anywhere = entries.get(form)
    glued = find_glued_int_flag(form, value, entries) if anywhere is None else None
    if anywhere is None and (glued is not None or (value is None and switch_bundle(form, entries) is not None)):
        #* -dl before the command, both switches of the app's, or -d5, a flag and its number: moved whole, as one flag
        #* typed too early is.
        moved = [*words[:index], *words[index + 1:]]
        at = moved.index("--") if "--" in moved else len(moved)
        problem = UsageProblem(
            kind = "flag_too_early",
            word = word,
            spec = node,
            at = index,
            line = (*moved[:at], word, *moved[at:]),
            moved = 1,
            )
        return _Skipped(problem, 1)
    if anywhere is None:
        problem, meant = unknown_flag_problem(node, word, form, flag_table(node))
        problem.at = index
        if problem.kind in ONE_WORD:
            return _Skipped(problem, 1)
        if meant is None or would_guess(
            problem = problem,
            meant = meant,
            form = form,
            value = value,
            words = words,
            index = index + 1,
            elsewhere = entries,
            ):
            return _Skipped(problem, None)
        return _Skipped(problem, 1 + value_word_count(meant, value, words, index + 1))
    count = 1
    takes_value = value is None and not is_switch(anywhere)
    if takes_value and index + 1 < len(words) and words[index + 1] != "--" and not looks_like_flag(words[index + 1]):
        count = 2
    moved = [*words[:index], *words[index + count:]]
    at = moved.index("--") if "--" in moved else len(moved)
    line = (*moved[:at], *words[index:index + count], *moved[at:])
    problem = UsageProblem(
        kind = "flag_too_early",
        word = word,
        spec = node,
        at = index,
        line = line,
        moved = count,
        )
    return _Skipped(problem, count)
