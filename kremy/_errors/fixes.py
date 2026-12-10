"""
A fix line: the edits a problem's fix makes to the words typed, made at once for every problem of a line, read again
to be shown only if it reads clean, and quoted for the shell (a placeholder, `<name>`, left as the help writes it).
"""
from .displays import RunContext
from .._spec import CommandSpec, Flag, Positional, forms_of
from .._scan import UsageProblem, flag_table, is_switch, looks_like_flag, split_flag_word
from dataclasses import dataclass
import shlex
import sys


__all__ = [
    "apply_edits",
    "Edit",
    "Fix",
    "Placeholder",
    "positional_in_place",
    "reads_clean",
    "replace_value",
    "replace_word",
    "shell_line",
    ]


class Placeholder(str):
    """
    A word of a fix line kremy wrote for the user to replace (`<name>`, `<eu|us>`), as the help writes one: never
    quoted for the shell, read as its first choice when the line is read again. Marked by its type, never its shape:
    a value the user typed as `<html>` is theirs, and quoted.
    """
    __slots__ = ()


@dataclass(frozen = True, slots = True)
class Edit:
    """
    One change a fix makes to the words typed: at `at`, `remove` words taken out and `insert` put in their place, so
    the fixes of a line's problems can be made at once. `last`: after anything else inserted at the same place (a
    flag moved to the end goes after a command written there: `deploy <run|rollback> --region eu`).
    """
    at: int
    remove: int
    insert: tuple[str, ...] = ()
    last: bool = False


@dataclass(frozen = True, slots = True)
class Fix:
    """
    A usage problem's fix: the edits to the words typed (none: nothing to offer), or a whole line where only a whole
    line can be given, which is never made at once with another's.
    """
    edits: tuple[Edit, ...] = ()
    whole_line: tuple[str, ...] | None = None


def apply_edits(argv: tuple[str, ...], edits: list[Edit]) -> list[str] | None:
    """
    The words typed with every edit made, or `None` when two touch the same word (no single line makes both).

    Args:
        argv (tuple[str, ...]): The words typed.
        edits (list[Edit]): The edits, in the order of their problems (two inserted at one place keep it).
    """
    words: list[str] = []
    position = 0
    for _, edit in sorted(enumerate(edits), key = lambda pair: (pair[1].at, pair[1].last, pair[0])):
        if edit.at < position:
            return None
        words.extend(argv[position:edit.at])
        words.extend(edit.insert)
        position = edit.at + edit.remove
    words.extend(argv[position:])
    return words


def reads_clean(ctx: RunContext, words: list[str]) -> bool:
    """
    Whether a fix line reads clean, as the run read its own line; a placeholder stands for a value the user chooses
    (`<eu|us>` read as `eu`). True when the run gave no way to read it.
    """
    if ctx.rescan is None:
        return True
    filled = [word[1:-1].split("|")[0] if isinstance(word, Placeholder) else word for word in words]
    try:
        ctx.rescan(filled)
    except UsageProblem as problem:
        #* A line with a placeholder is a step, not the end: once the command is chosen, its own arguments are still
        #* to come. It may still need what the user supplies (a command, a positional), never anything else.
        still = {kind.kind for kind in (problem, *problem.also)}
        return any(isinstance(word, Placeholder) for word in words) and still <= {"missing_command", "too_few"}
    return True


def _word_index(problem: UsageProblem, ctx: RunContext) -> int:
    """The place of a problem's word in argv: as the scanner found it, else looked for (a problem made by hand)."""
    return problem.at if problem.at >= 0 else _index_of(ctx, problem.word, problem.start)


def replace_word(problem: UsageProblem, ctx: RunContext, *words: str) -> Fix:
    """The fix that replaces a problem's word with `words` (none: the word left out)."""
    return Fix((Edit(_word_index(problem, ctx), 1, words),))


def replace_value(problem: UsageProblem, ctx: RunContext, value: str) -> Fix:
    """The fix that replaces the value typed after a flag: in its own word, or after the `=` of the flag's."""
    word = problem.word
    if split_flag_word(word)[1] is not None:
        return replace_word(problem, ctx, f"{word.partition('=')[0]}={value}")
    return Fix((Edit(_word_index(problem, ctx) + 1, 1, (value,)),))


def _index_of(ctx: RunContext, word: str, start: int = 0) -> int:
    """
    Where a word is in argv: its first place before `--` (a flag word never comes after it), from `start` (where the
    command's own words start); the end of argv when it isn't there (an empty word: `too_few`).
    """
    end = ctx.argv.index("--", start) if "--" in ctx.argv[start:] else len(ctx.argv)
    for index in range(start, end):
        if ctx.argv[index] == word:
            return index
    return len(ctx.argv)


def shell_line(ctx: RunContext, words: list[str]) -> str:
    """The program, then the words quoted for the shell (`_shell_join`)."""
    joined = _shell_join(words)
    return f"{ctx.program} {joined}".rstrip() if joined else ctx.program


def positional_in_place(
    ctx: RunContext,
    spec: CommandSpec,
    word: str,
    positional: Positional,
    *,
    start: int = 0,
    ) -> list[str]:
    """
    The line with a positional typed by name, where it can only be typed by place, written in its place: the flag
    word gone, its value among the words typed by place at that positional's slot (`greet --times 2 Ana` is
    `greet Ana 2`); a `*args` word after them.

    Args:
        ctx (RunContext): The run.
        spec (CommandSpec): The command.
        word (str): The flag word typed (`--times`, `--times=2`).
        positional (Positional): The positional it named.
        start (int): Where the command's own words start in argv (after a class app's path, kept as it is).
    """
    head, argv = list(ctx.argv[:start]), ctx.argv[start:]
    index = _index_of(ctx, word, start) - start
    _, equals, value = word.partition("=")
    takes_next = not equals and index + 1 < len(argv)
    if not equals:
        value = argv[index + 1] if takes_next else ""
    rest: list[str] = [*argv[:index], *argv[index + (2 if takes_next else 1):]]
    #* The words typed by place, found as the scanner finds them: what isn't a flag or a flag's value.
    table: dict[str, Flag | Positional] = flag_table(spec)
    placed: list[int] = []
    position, after_dashes = 0, False
    while position < len(rest):
        typed = rest[position]
        if after_dashes or not looks_like_flag(typed):
            after_dashes = after_dashes or typed == "--"
            if typed != "--":
                placed.append(position)
            position += 1
            continue
        entry = table.get(split_flag_word(typed)[0])
        position += 2 if entry is not None and not is_switch(entry) and "=" not in typed else 1
    typed_forms = {split_flag_word(typed)[0] for typed in rest if typed.startswith("-")}
    named = {p.name for p in spec.positionals if any(form in typed_forms for form in forms_of(p))}
    before = spec.positionals[:spec.positionals.index(positional)]
    slot = sum(1 for p in before if not p.variadic and p.name not in named)
    at = placed[slot] if not positional.variadic and slot < len(placed) else (placed[-1] + 1 if placed else len(rest))
    if "--" in rest and at > rest.index("--") and not any(i > rest.index("--") for i in placed):
        at = rest.index("--")
    return [*head, *rest[:at], value, *rest[at:]]


def _shell_join(words: list[str]) -> str:
    """
    Words as one command line a shell reads back as the same words: `shlex.join` on POSIX, `subprocess.list2cmdline`
    on Windows. A placeholder (`<name>`) stays as the help writes it: it is replaced by hand, never run as it is.
    """
    placeholder = [isinstance(word, Placeholder) for word in words]
    if sys.platform == "win32":
        import subprocess
        return " ".join(word if keep else subprocess.list2cmdline([word]) for word, keep in zip(words, placeholder))
    return " ".join(word if keep else shlex.quote(word) for word, keep in zip(words, placeholder))
