"""
A flag word before a class app's command that isn't one of the app's flags: one the app declares, typed too early
(the fix moves it, and its value, after the command), or one it declares nowhere (worded as at a command), and how
many words it took, so the line is read on past it.
"""
from .problems import UsageProblem, chain_problems
from .words import HELP, flag_table, next_is_value, read_flag_word, split_flag_word
from .line_reader import LineReader
from .unknown_flag import FlagMistake, read_unknown_flag, read_bundle_with_value, words_to_read_past
from .tree import AppEntries, entries_at, find_glued_int_flag_in_app
from .._spec import AppSpec, GroupSpec


__all__ = [
    "read_past_early_flag",
    ]


def read_past_early_flag(app: AppSpec, node: AppSpec | GroupSpec, line: LineReader, app_entries: AppEntries) -> None:
    """
    Read past a flag word before the command that isn't one of the app's flags, and its value, its problem reported: one
    the app declares, too early (`flag_too_early`), the help with a value (`help_value`), or one the app declares nowhere
    (unknown, the wrong dashes, bundled, glued).

    Args:
        app (AppSpec): The app.
        node (AppSpec | GroupSpec): Where the path had got to.
        line (LineReader): The line, at the flag word.
        app_entries (AppEntries): Every flag of the app.

    Raises:
        UsageProblem: Every problem so far, when the flag is nobody's: reading on would be a guess.
    """
    word, word_index = line.words[line.index], line.index
    has_value = next_is_value(line.words, word_index + 1)
    table = entries_at(app_entries, node, line.words, word_index + 1)
    read = read_flag_word(word, table)
    count: int | None = 1
    if (form := split_flag_word(word)[0]) in HELP:
        #* The help asked for is found before any word is read: this one has a value, which help never takes.
        mistake = FlagMistake("help_value", (form,))
    elif read is not None or find_glued_int_flag_in_app(app, word) is not None:
        #* Moved whole, a bundle of the app's switches (-dl) and a flag glued to its number (-d5) too.
        mistake = FlagMistake("flag_too_early")
        count = 2 if read is not None and read.takes_next_word and has_value else 1
    elif (bundle := read_bundle_with_value(word, table)) is not None and (bundle.meant is None or has_value):
        #* -qn5 (or -qn 5), short flags of the app's ending in one that takes a value: each flag a word of its own
        #* (`-q -n 5`), its value with it.
        mistake = bundle._replace(kind = "flag_too_early")
        count = 1 if bundle.meant is None else 2
    else:
        mistake = read_unknown_flag(node, word, flag_table(node))
        count = words_to_read_past(mistake, line.words, word_index, app_entries)
    line.problems.append(UsageProblem(
        kind = mistake.kind,
        word = word,
        node = node,
        fix = mistake.fix,
        word_index = word_index,
        word_count = count or 1,
        typed_value = mistake.typed_value,
        ))
    if count is None:
        raise chain_problems(line.problems)
    line.index += count
    return
