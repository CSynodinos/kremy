"""
A fix line: the edits a problem's fix makes to the words typed, made at once for every problem of a line, read again
to be shown only if it reads clean, and quoted for the shell (a placeholder, `<name>`, left as the help writes it).
"""
from .displays import RunContext
from .._help import KEPT_SPACE
from .._spec import AppSpec, CommandSpec, Flag, GroupSpec, Node, Positional, bracketed_parts, forms_of
from .._values.bind import ValueProblems, bind_parameters, brackets_are_read
from .._scan import UsageProblem, closest_name, flag_table, is_switch, looks_like_flag, split_flag_word
from dataclasses import dataclass, replace
from typing import NamedTuple
import shlex
import sys


__all__ = [
    "apply_edits",
    "bracketed_fix",
    "Edit",
    "Fix",
    "node_reached",
    "Placeholder",
    "positional_in_place",
    "reads_clean",
    "replace_value",
    "replace_word",
    "SECRET_PLACEHOLDER",
    "sentence_with_secrets_hidden",
    "shell_line",
    "split_list_is_read",
    "words_with_secrets_hidden",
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
        head = word.partition("=")[0]
        #* A placeholder is a word of its own (`--keys <KEY=secret>`): read again, it stands for the value it names.
        return replace_word(problem, ctx, head, value) if isinstance(value, Placeholder) else replace_word(
            problem, ctx, f"{head}={value}",
            )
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


#* A secret's value is never shown: where it was typed, a fix line has the placeholder the help writes for it.
SECRET_PLACEHOLDER = "<secret>"


def node_reached(ctx: RunContext, words: list[str], fallback: Node) -> Node:
    """
    What a fix line reaches when read again (a placeholder as its first choice): the command whose flags say which
    of its values are secret, which may be another than the problem's once the fix names the command. `fallback`
    when the run gave no way to read it.
    """
    if ctx.rescan is None:
        return fallback
    filled = [word[1:-1].split("|")[0] if isinstance(word, Placeholder) else word for word in words]
    try:
        reached = ctx.rescan(filled)
    except UsageProblem as problem:
        return problem.spec
    return reached if isinstance(reached, (CommandSpec, GroupSpec, AppSpec)) else fallback


def words_with_secrets_hidden(
    ctx: RunContext,
    node: Node,
    words: list[str],
    read_positionals: bool = True,
    ) -> list[str]:
    """
    The words of a line with each secret value it holds replaced by `<secret>`, found by its place (never by its text,
    which may also be a command's or another value's): a word that is one, or the value after a flag word's `=`, glued
    to its short form, or after a pair's key (`--password=<secret>`, `-p<secret>`, `db=<secret>`).

    Args:
        ctx (RunContext): The run: the app's secret flags at every layer (`RunContext.secret_flags`).
        node (Node): What the line reaches (`node_reached`).
        words (list[str]): The line's words.
        read_positionals (bool): Whether a secret positional's place is read too: not in the line typed when there is a
            fix line (an unknown flag there may have taken the next word, so a place is a guess).
    """
    shown = list(words)
    for secret in _secrets_in_line(ctx, node, words, read_positionals):
        shown[secret.at] = _hidden(words[secret.at], secret.value)
    return shown


def sentence_with_secrets_hidden(text: str, problem: UsageProblem, ctx: RunContext) -> str:
    """
    A problem's sentence with the secret its own word holds hidden, that word written as a fix line writes it
    (`-qp<secret>: -p takes a value`), a secret value it quotes after its flag (`"<secret>" has no =`), and the whole
    word when it follows a secret flag left without a value (`--key -s3cret`: it was meant as the secret). Only those
    words, by their place in the line: never another part of the sentence that happens to be the same text.
    """
    at = _word_index(problem, ctx)
    typed = list(ctx.argv)
    if problem.kind == "unknown_flag" and not problem.fix and 0 < at < len(typed):
        if _takes_a_secret_next(ctx, problem.spec, typed[at - 1]):
            #* `--key -s3cret`: read as a flag, so the secret flag has no value; but it is no flag of the app, nor near
            #* one, so it is what the user typed for the secret. A flag (or one a letter off) is told as itself.
            return _word_hidden(text, typed[at], SECRET_PLACEHOLDER)
    for secret in _secrets_in_line(ctx, problem.spec, typed, True):
        if secret.at not in (at, at + 1):
            continue
        word = typed[secret.at]
        if f'"{word}"' in text or secret.at == at:
            text = _word_hidden(text, word, _hidden(word, secret.value))
    return text


def _word_hidden(text: str, word: str, shown: str) -> str:
    """A sentence with a word that stands alone in it (quoted or not), written as `shown`: the first place only."""
    import re

    alone = rf"(?<![^\s\"']){re.escape(word)}(?![^\s\"',:;.!?])"
    return re.sub(alone, lambda _: shown, text, count = 1)


def _takes_a_secret_next(ctx: RunContext, node: Node, word: str) -> bool:
    """Whether a word is a secret flag that takes the next word as its value (`--key`, `-key`, `-qk`; not `--key=x`)."""
    from .._values.bind import is_secret

    named = _flags_named_by_word(word, {**ctx.secret_flags, **flag_table(node)})
    return bool(named) and named[-1][2] and is_secret(named[-1][0].annotation)


def _hidden(word: str, secret: str) -> Placeholder:
    """A word holding a secret, written with `<secret>` for it: the word itself, or its end (`--password=<secret>`)."""
    return Placeholder(word[:-len(secret)] + SECRET_PLACEHOLDER if word != secret else SECRET_PLACEHOLDER)


def _pair_value(entry: Flag | Positional, value: str) -> str:
    """
    A dict flag's secret: the value after the pair's key (`db=x` is `x`; `db=` holds none), the whole word when it has
    no `=` (the user's mistake: it may be the value).
    """
    if isinstance(entry, Flag) and entry.kind == "dict" and "=" in value:
        return value.partition("=")[2]
    return value


class _SecretTyped(NamedTuple):
    """A secret value in a line: the word that holds it (as the word, or at its end: `--password=x`, `-px`)."""
    at: int
    value: str


def _secrets_in_line(ctx: RunContext, node: Node, words: list[str], read_positionals: bool) -> list[_SecretTyped]:
    """
    The secret values of a line, read as the scanner reads it: after a secret flag's form (`--password x`,
    `--password=x`, `-p x`, `-px`, a bundle's last letter), and with `read_positionals`, in a secret positional's place.
    Never a placeholder: that is kremy's own word (`<password>`), where the user is still to type.
    """
    from .._values.bind import is_secret

    #* The app's secret flags at every layer, then the node's own: a flag the node hasn't is still a secret's.
    named_entries: dict[str, Flag | Positional] = {**ctx.secret_flags, **flag_table(node)}
    found: list[_SecretTyped] = []
    by_place: list[int] = []
    typed_by_name: set[str] = set()
    position, after_dashes = 0, False
    while position < len(words):
        at, word = position, words[position]
        position += 1
        if word == "--" and not after_dashes:
            after_dashes = True                         # what follows is typed by place, a `--` among it too
            continue
        if after_dashes or not looks_like_flag(word):
            by_place.append(at)
            continue
        for entry, value, takes_next in _flags_named_by_word(word, named_entries):
            value_at = at
            if takes_next:
                #* As the scanner reads it: a word that looks like a flag (`--`, `-x`) is no value, and is read itself.
                if position >= len(words) or looks_like_flag(words[position]):
                    continue
                value, value_at = words[position], position
                position += 1
            #* Typed by name only by its own form, with its value: a form misspelled (`--pasword x`) or without one
            #* (`--password` last) leaves a secret positional's word typed by place its secret, hidden rather than risked.
            if not (word.startswith("--") and split_flag_word(word)[0] not in named_entries):
                typed_by_name.add(entry.name)
            if value and is_secret(entry.annotation) and (secret := _pair_value(entry, value)):
                found.append(_SecretTyped(value_at, secret))
    if read_positionals:
        #* The words typed by place: past the command's own words, a positional's each, in order (`*args` the rest).
        by_place = by_place[len(node.command_sequence):]
        positionals_left = [positional for positional in node.positionals if positional.name not in typed_by_name]
        for index, at in enumerate(by_place):
            positional = positionals_left[min(index, len(positionals_left) - 1)] if positionals_left else None
            if positional is None or (index >= len(positionals_left) and not positional.variadic):
                break
            if is_secret(positional.annotation) and words[at]:
                found.append(_SecretTyped(at, words[at]))
    return [secret for secret in found if not isinstance(words[secret.at], Placeholder)]


def _flags_named_by_word(
    word: str,
    table: dict[str, Flag | Positional],
    ) -> list[tuple[Flag | Positional, str | None, bool]]:
    """
    What a flag word names, each with its value: typed after `=` or glued to a short form (`-px`), or `None` and
    `True` when it is the next word's. A bundle of short forms (`-qp`) names each letter, past one it doesn't know (so a
    secret glued after it is still found: a value is hidden rather than risked); a long form it doesn't know: none.
    """
    form, value = split_flag_word(word)
    #* As the scanner reads it: a word with one dash too few for a long name is that flag (`-key` is `--key`).
    entry = table.get(form) or (table.get(f"-{form}") if not form.startswith("--") and len(form) > 2 else None)
    if entry is not None:
        return [(entry, value, value is None and not is_switch(entry))]
    if word.startswith("--"):
        #* A long form it doesn't know (`--tokn`, `---token`): the flag the scanner would offer for it, if a secret's.
        near = _secret_flag_offered(form, table)
        return [(near, value, value is None)] if near is not None else []
    flags_named: list[tuple[Flag | Positional, str | None, bool]] = []
    unknown_letter = False
    for index, letter in enumerate(word[1:], start = 1):
        entry = table.get(f"-{letter}")
        if entry is None:
            unknown_letter = True                       # -xpVALUE: what follows may still hold a value
            continue
        if not is_switch(entry):
            #* Its value follows its letter, after `=` or glued (`-qp=x`, `-qpx`), as the scanner reads it; the next
            #* word only in a word the scanner reads as a bundle (past an unknown letter, `-quick` is no bundle).
            rest = word[index + 1:]
            glued = rest[1:] if rest.startswith("=") else rest
            if glued or not unknown_letter:
                flags_named.append((entry, glued or None, not rest))
            return flags_named
        flags_named.append((entry, None, False))
    return flags_named


def _secret_flag_offered(form: str, table: dict[str, Flag | Positional]) -> Flag | Positional | None:
    """
    The flag a long form no flag has is closest to, its dashes made two (`---token` is `--token`), when it is a secret
    flag: what the user meant to type a secret after. `None` when it is another flag, or none.
    """
    from .._values.bind import is_secret

    bare = "--" + form.lstrip("-")
    offered = bare if bare in table else closest_name(bare, [typed for typed in table if typed.startswith("--")])
    entry = table.get(offered) if offered else None
    return entry if entry is not None and is_secret(entry.annotation) else None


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


def bracketed_fix(ctx: RunContext, spec: CommandSpec, names: list[str]) -> tuple[str, str]:
    """
    The fix line for positionals typed without brackets or with an empty item: each one's word written in brackets,
    its empty items left out (`a,b` as `[a,b]`, `[a` as `[a]`, `[a,,b]` as `[a,b]`), all at once, and the line as
    typed, both quoted for the shell (`'[a]'`: a shell reads brackets as a pattern). Shown only if the line reads clean
    and those positionals' values are then read without a problem: a `write:` line is never one that would fail again.
    Empty when a word can't be found where it was typed, or the line would fail.

    Args:
        ctx (RunContext): The run, its scanner's record (`ctx.scanned`) included.
        spec (CommandSpec): The command.
        names (list[str]): The positionals' names, each typed once by place or by name.

    Returns:
        tuple[str, str]: The fix line and the line typed, or two empty texts.
    """
    scanned = ctx.scanned
    if scanned is None:
        return "", ""
    words = list(ctx.argv)
    placed = _placed_words(ctx, spec)
    named, by_place = dict(scanned.named_positionals), dict(scanned.placed_positionals)
    for name in names:
        found = _value_word(ctx, spec, name, placed)
        if found is None:
            return "", ""
        at, head, value = found
        written = f"[{','.join(part for part in bracketed_parts(value)[1] if part.strip())}]"
        words[at] = f"{head}{written}"
        if name in named:
            named[name] = written
        else:
            by_place[name] = written
    if not reads_clean(ctx, words):
        return "", ""
    try:
        bind_parameters(spec, replace(scanned, named_positionals = named, placed_positionals = by_place))
    except ValueProblems as still:
        if any(problem.name in names for problem in still.problems):
            return "", ""
    typed = list(ctx.argv)
    return (
        shell_line(ctx, words_with_secrets_hidden(ctx, spec, words)),
        shell_line(ctx, words_with_secrets_hidden(ctx, spec, typed)),
        )


def split_list_is_read(spec: Node, problem: UsageProblem) -> bool:
    """
    Whether a bracketed word the shell split, its pieces joined, holds values its positional takes: `[1 2 3]` made one
    word is still no list of ints, so it is no fix.
    """
    assert isinstance(spec, CommandSpec), "a word is split after the command"
    text = problem.fix[problem.fix.index("["):]             # after the form, when typed by name (`--counts=[1,2]`)
    return brackets_are_read(spec, problem.value, text)


def _placed_words(ctx: RunContext, spec: CommandSpec) -> list[int]:
    """
    Where the words typed by place are in argv, found as the scanner finds them (what isn't a flag or a flag's value,
    and what follows `--`), past the command's own words (its path).
    """
    table: dict[str, Flag | Positional] = flag_table(spec)
    placed: list[int] = []
    position, after_dashes = 0, False
    while position < len(ctx.argv):
        typed = ctx.argv[position]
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
    return placed[len(spec.command_sequence):]


def _value_word(ctx: RunContext, spec: CommandSpec, name: str, placed: list[int]) -> tuple[int, str, str] | None:
    """
    Where a positional's value was typed: (the word's place in argv, what comes before the value in it: `--load=`, or
    nothing, the value). By name after its form, or by place in its slot; `None` when it isn't found there.
    """
    scanned = ctx.scanned
    assert scanned is not None, "a value problem comes with the scanner's record"
    if name in scanned.named_positionals:
        text = scanned.named_positionals[name]
        forms = scanned.flag_forms.get(name, [])
        if not forms:
            return None
        form = forms[0]
        for index, typed in enumerate(ctx.argv):
            if typed == form and index + 1 < len(ctx.argv) and ctx.argv[index + 1] == text:
                return index + 1, "", text
            if typed == f"{form}={text}":
                return index, f"{form}=", text
        return None
    slots = list(scanned.placed_positionals)
    if name not in slots or slots.index(name) >= len(placed):
        return None
    at = placed[slots.index(name)]
    text = scanned.placed_positionals[name]
    return (at, "", text) if ctx.argv[at] == text else None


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
