"""
A fix line: the edits a problem's fix makes to the words typed, made at once for every problem of a line, read again
to be shown only if it reads clean, and quoted for the shell (a placeholder, `<name>`, left as the help writes it).
"""
from .error_displays import RunContext
from .hidden_secrets import Placeholder, words_with_secrets_hidden
from .._help import KEPT_SPACE
from .._spec import AppSpec, CommandSpec, Entry, GroupSpec, Node, Positional, bracketed_parts, forms_of
from .._values.bind import ValueProblems, bind_parameters, brackets_are_read
from .._scan import UsageProblem, flag_table, is_switch, looks_like_flag, split_flag_word
from dataclasses import dataclass, replace
import shlex
import sys


__all__ = [
    "apply_edits",
    "Edit",
    "Fix",
    "node_reached",
    "positional_in_place",
    "replace_value",
    "replace_word",
    "shell_line",
    "split_list_is_read",
    "values_fix",
    "word_index",
    ]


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


def node_reached(context: RunContext, words: list[str], fallback: Node) -> Node | None:
    """
    What a fix line reaches when it is read again as the run read its own, a placeholder as a value the user chooses
    (`<eu|us>` read as `eu`): the command whose flags say which of its values are secret, which may be another than the
    problem's once the fix names the command. `None` when the line doesn't read clean, so it is no fix; `fallback` when
    the run gave no way to read it.
    """
    if context.rescan is None:
        return fallback
    filled = [word[1:-1].split("|")[0] if isinstance(word, Placeholder) else word for word in words]
    try:
        reached = context.rescan(filled)
    except UsageProblem as problem:
        #* A line with a placeholder is a step, not the end: once the command is chosen, its own arguments are still
        #* to come. It may still need what the user supplies (a command, a positional), never anything else.
        still = {kind.kind for kind in (problem, *problem.later_problems)}
        to_fill = any(isinstance(word, Placeholder) for word in words) and still <= {"missing_command", "too_few"}
        return problem.node if to_fill else None
    return reached if isinstance(reached, (CommandSpec, GroupSpec, AppSpec)) else fallback


def word_index(problem: UsageProblem, context: RunContext) -> int:
    """The place of a problem's word in argv: as the scanner found it, else looked for (a problem made by hand)."""
    return problem.word_index if problem.word_index >= 0 else _index_of(context, problem.word, problem.command_start)


def replace_word(problem: UsageProblem, context: RunContext, *words: str) -> Fix:
    """The fix that replaces a problem's word with `words` (none: the word left out)."""
    return Fix((Edit(word_index(problem, context), 1, words),))


def replace_value(problem: UsageProblem, context: RunContext, value: str) -> Fix:
    """The fix that replaces the value typed after a flag: in its own word, or after the `=` of the flag's."""
    word = problem.word
    if split_flag_word(word)[1] is not None:
        head = word.partition("=")[0]
        #* A placeholder is a word of its own (`--keys <KEY=secret>`): read again, it stands for the value it names.
        return replace_word(problem, context, head, value) if isinstance(value, Placeholder) else replace_word(
            problem, context, f"{head}={value}",
            )
    return Fix((Edit(word_index(problem, context) + 1, 1, (value,)),))


def _index_of(context: RunContext, word: str, start: int = 0) -> int:
    """
    Where a word is in argv: its first place before `--` (a flag word never comes after it), from `start` (where the
    command's own words start); the end of argv when it isn't there (an empty word: `too_few`).
    """
    end = context.argv.index("--", start) if "--" in context.argv[start:] else len(context.argv)
    for index in range(start, end):
        if context.argv[index] == word:
            return index
    return len(context.argv)


def shell_line(context: RunContext, words: list[str]) -> str:
    """The program, then the words quoted for the shell (`_shell_join`)."""
    joined = _shell_join(words)
    return f"{context.program} {joined}".rstrip() if joined else context.program


def positional_in_place(
    context: RunContext,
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
        context (RunContext): The run.
        spec (CommandSpec): The command.
        word (str): The flag word typed (`--times`, `--times=2`).
        positional (Positional): The positional it named.
        start (int): Where the command's own words start in argv (after a class app's path, kept as it is).
    """
    head, argv = list(context.argv[:start]), context.argv[start:]
    index = _index_of(context, word, start) - start
    _, equals, value = word.partition("=")
    takes_next = not equals and index + 1 < len(argv)
    if not equals:
        value = argv[index + 1] if takes_next else ""
    rest: list[str] = [*argv[:index], *argv[index + (2 if takes_next else 1):]]
    #* The words typed by place, found as the scanner finds them: what isn't a flag or a flag's value.
    table: dict[str, Entry] = flag_table(spec)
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


def values_fix(context: RunContext, spec: CommandSpec, names: list[str], missing: list[str]) -> tuple[str, str]:
    """
    The fix line for the required flags not typed (`--token <text>`, after the words typed), and for positionals typed
    without brackets or with an empty item: each one's word written in brackets,
    its empty items left out (`a,b` as `[a,b]`, `[a` as `[a]`, `[a,,b]` as `[a,b]`), all at once, and the line as
    typed, both quoted for the shell (`'[a]'`: a shell reads brackets as a pattern). Shown only if the line reads clean
    and every value typed is then read without a problem: a `write:` line is never one that would fail again.
    Empty when a word can't be found where it was typed, or the line would fail.

    Args:
        context (RunContext): The run, its scanner's record (`context.scanned`) included.
        spec (CommandSpec): The command.
        names (list[str]): The positionals' names, each typed once by place or by name.
        missing (list[str]): What to type for the flags not typed: each one's form and its value's placeholder.

    Returns:
        tuple[str, str]: The fix line and the line typed, or two empty texts.
    """
    scanned = context.scanned
    if scanned is None:
        return "", ""
    words = list(context.argv)
    placed = _placed_words(context, spec)
    named, by_place = dict(scanned.positionals_by_name), dict(scanned.positionals_by_place)
    for name in names:
        found = _value_word(context, spec, name, placed)
        if found is None:
            return "", ""
        at, head, value = found
        written = f"[{','.join(part for part in bracketed_parts(value)[1] if part.strip())}]"
        words[at] = f"{head}{written}"
        if name in named:
            named[name] = written
        else:
            by_place[name] = written
    end = words.index("--") if "--" in words else len(words)
    words[end:end] = missing
    if node_reached(context, words, spec) is None:
        return "", ""
    try:
        bind_parameters(spec, replace(scanned, positionals_by_name = named, positionals_by_place = by_place))
    except ValueProblems as still:
        if any(problem.kind != "missing" for problem in still.problems):
            return "", ""
    typed = list(context.argv)
    return (
        shell_line(context, words_with_secrets_hidden(context, spec, words)),
        shell_line(context, words_with_secrets_hidden(context, spec, typed)),
        )


def split_list_is_read(node: Node, problem: UsageProblem) -> bool:
    """
    Whether a bracketed word the shell split, its pieces joined, holds values its positional takes: `[1 2 3]` made one
    word is still no list of ints, so it is no fix.
    """
    assert isinstance(node, CommandSpec), "a word is split after the command"
    fix = problem.fix[0]
    text = fix[fix.index("["):]                             # after the form, when typed by name (`--counts=[1,2]`)
    return brackets_are_read(node, problem.positional, text)


def _placed_words(context: RunContext, spec: CommandSpec) -> list[int]:
    """
    Where the words typed by place are in argv, found as the scanner finds them (what isn't a flag or a flag's value,
    and what follows `--`), past the command's own words (its path).
    """
    table: dict[str, Entry] = flag_table(spec)
    placed: list[int] = []
    position, after_dashes = 0, False
    while position < len(context.argv):
        typed = context.argv[position]
        if typed == "--" and not after_dashes:
            after_dashes = True
            position += 1
            continue
        if after_dashes or not looks_like_flag(typed):
            placed.append(position)
            position += 1
            continue
        entry = table.get(split_flag_word(typed)[0])
        position += 2 if entry is not None and not is_switch(entry) and "=" not in typed else 1
    return placed[len(spec.path):]


def _value_word(context: RunContext, spec: CommandSpec, name: str, placed: list[int]) -> tuple[int, str, str] | None:
    """
    Where a positional's value was typed: (the word's place in argv, what comes before the value in it: `--load=`, or
    nothing, the value). By name after its form, or by place in its slot; `None` when it isn't found there.
    """
    scanned = context.scanned
    assert scanned is not None, "a value problem comes with the scanner's record"
    if name in scanned.positionals_by_name:
        text = scanned.positionals_by_name[name]
        forms = scanned.flag_forms.get(name, [])
        if not forms:
            return None
        form = forms[0]
        for index, typed in enumerate(context.argv):
            if typed == form and index + 1 < len(context.argv) and context.argv[index + 1] == text:
                return index + 1, "", text
            if typed == f"{form}={text}":
                return index, f"{form}=", text
        return None
    slots = list(scanned.positionals_by_place)
    if name not in slots or slots.index(name) >= len(placed):
        return None
    at = placed[slots.index(name)]
    text = scanned.positionals_by_place[name]
    return (at, "", text) if context.argv[at] == text else None


def _shell_join(words: list[str]) -> str:
    """
    Words as one command line a shell reads back as the same words: `shlex.join` on POSIX, `subprocess.list2cmdline`
    on Windows. A placeholder (`<name>`) stays as the help writes it: it is replaced by hand, never run as it is.
    """
    return " ".join(word if isinstance(word, Placeholder) else _quoted(word) for word in words)


def _quoted(word: str) -> str:
    """
    A word quoted for the platform's shell: `_posix_quote`, or on Windows as `subprocess.list2cmdline` quotes it; there
    a word with a control character, which no Windows shell can type, is shown escaped as a placeholder (`<a\\nb>`):
    the line stays one line, the word replaced by hand.
    """
    if sys.platform != "win32":
        return _posix_quote(word)
    import subprocess

    if any(_is_control(char) for char in word):
        return f"<{_posix_quote(word)[2:-1]}>"
    return subprocess.list2cmdline([word])


def _posix_quote(word: str) -> str:
    """
    A word quoted for a POSIX shell: `shlex.quote`, or, when it holds a control character or a line separator (a
    newline, an escape, NEL, U+2028), as bash and zsh write one, `$'...'` with each such character escaped: the fix line
    stays one line, and never sends the terminal a code of its own.
    """
    if not any(_is_control(char) for char in word):
        return shlex.quote(word)
    named = {"\n": "\\n", "\t": "\\t", "\r": "\\r", "\\": "\\\\", "'": "\\'"}

    def escaped(char: str) -> str:
        if char in named:
            return named[char]
        if not _is_control(char):
            return char
        return f"\\x{ord(char):02x}" if ord(char) < 0x80 else f"\\u{ord(char):04x}"

    return "$'" + "".join(escaped(char) for char in word) + "'"


def _is_control(char: str) -> bool:
    """
    Whether a character is written escaped: a control character or a line or paragraph separator (`unicodedata`'s Cc,
    Zl, Zp), or the one kremy marks a space it keeps from wrapping with, which would be drawn as a space.
    """
    import unicodedata

    return unicodedata.category(char) in ("Cc", "Zl", "Zp") or char == KEPT_SPACE
