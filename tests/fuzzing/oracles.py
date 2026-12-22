"""
What must hold of any run of a fuzz app, whatever was typed: it ran (0) or the line was wrong (2), never a traceback;
a wrong line is told on stderr in kremy's shape; the same line gives the same outcome; a secret is never written back;
and a `write:` line is one that reads clean, and isn't the line typed; for a line that reads clean (its problems are
values: a word not in brackets, an empty item), one that brings back none of the problems it fixes.
"""
from collections.abc import Callable
from dataclasses import dataclass
from kremy import Main
from kremy._scan import UsageProblem, looks_like_flag
from kremy.testing import Result, Runner
from .apps import SECRET_MARK
import re
import shlex
import sys


#* A placeholder of a fix line (`<int>`, `<eu|us>`, `--key=<secret>`), read as its first choice, as kremy reads it.
_PLACEHOLDER = re.compile(r"<([^<>|]*)(?:\|[^<>]*)?>")
#* What a fix line may still need once its placeholders are filled: a command, or a positional, to be chosen.
_STILL_TO_CHOOSE = {"missing_command", "too_few"}


@dataclass(frozen = True)
class SecretSpots:
    """
    Where an app takes a secret: its long flags (`--key`), those of its dicts of secrets (`--vault NAME=SECRET`: only
    the value is secret), its short ones and the switches a bundle may hold before them (`-qk`), and the command words a
    secret positional follows (`deploy unlock <password>`), with the flags that take a value, whose value is no
    positional (`deploy unlock --tries 2 <password>`), and those that take none.
    """
    flags: tuple[str, ...] = ()
    pairs: tuple[str, ...] = ()
    short: str = ""
    switches: str = ""
    positional_after: tuple[str, ...] = ()
    valued: tuple[str, ...] = ()
    unvalued: tuple[str, ...] = ()



def check_run(cli: Main, argv: list[str], *, program: str, secrets: SecretSpots = SecretSpots()) -> Result:
    """
    Run a line, and check what must hold of it (`AssertionError` naming what doesn't). Returns the result.

    Args:
        cli (Main): The app.
        argv (list[str]): The words typed.
        program (str): Its name in what it writes.
        secrets (SecretSpots): Where the app takes a secret: one typed there is never written back.
    """
    runner = Runner(cli, program = program)
    result = runner.invoke(argv)
    shown = f"{argv!r} gave {result.exit_code}:\n{result.output}"
    assert "Traceback" not in result.output, shown
    assert result.exit_code in (0, 2), shown
    if result.exit_code == 2:
        lines = result.stderr.splitlines()
        assert result.stdout == "", shown
        assert lines and lines[0].startswith("error: "), shown
        assert lines[-1] == f"see: {program} --help" or lines[-1].startswith(f"see: {program} "), shown
        for line in lines:
            if line.startswith("write: "):
                _check_fix_line(
                    cli = cli,
                    argv = argv,
                    fix = line.removeprefix("write: "),
                    program = program,
                    shown = shown,
                    )
                _check_value_fix(cli, argv, fix = line.removeprefix("write: "), program = program, shown = shown)
    for secret in _secrets_typed(argv, secrets):
        assert secret not in result.output, f"the secret {secret!r} was written back: {shown}"
    again = runner.invoke(argv)
    assert again == result, f"{argv!r} gave another outcome the second time:\n{again.output}\n---\n{result.output}"
    return result


def _secrets_typed(argv: list[str], spots: SecretSpots) -> list[str]:
    """
    The secrets typed where the app takes one (from the mark on: `S3CR3T-`, whatever came before it in the word), that
    appear nowhere else in the line: the same text typed for something else as well may rightly be quoted.
    """
    found: list[str] = []
    for index, word in enumerate(argv):
        if word == "--":
            break                                       # what follows is typed by place: no flag, no secret flag
        following = argv[index + 1] if index + 1 < len(argv) else ""
        if looks_like_flag(following):
            following = ""                              # read as a flag, as kremy reads it: no value of the one before
        head, equals, value = word.partition("=")
        meant_with_value = head if head in spots.flags else _secret_flag_near(head, spots)
        meant = word if word in spots.flags else _secret_flag_near(word, spots)
        if meant_with_value and equals:
            found.append(_pair_value(value) if meant_with_value in spots.pairs else value)
        elif meant or word in (f"-{letter}" for letter in spots.short):
            found.append(_pair_value(following) if meant in spots.pairs else following)
        elif word.startswith("-") and not word.startswith("--") and SECRET_MARK in word:
            #* A bundle: its switches, then a secret's letter, then the secret, glued or after `=`.
            letters = word[1:word.index(SECRET_MARK)].rstrip("=")
            if letters and letters[-1] in spots.short and all(letter in spots.switches for letter in letters[:-1]):
                found.append(word)
    if placed := _positional_after(argv, spots):
        found.append(placed)
    secrets = [value[value.index(SECRET_MARK):] for value in found if SECRET_MARK in value]
    return [secret for secret in secrets if sum(secret in word for word in argv) == 1]


def _positional_after(argv: list[str], spots: SecretSpots) -> str:
    """
    The word typed for the secret positional: the first one after its command's path (wherever the path starts: the
    app's flags may come first) that is no flag nor a flag's value; past `--`, every word is by place. `""` if none, or
    after a flag the app hasn't (`-TR`), which the scanner reads as the flag it is closest to: whether that one takes
    the next word is its guess, not the user's.
    """
    path = list(spots.positional_after)
    if not path:
        return ""
    starts = [index for index in range(len(argv)) if argv[index:index + len(path)] == path]
    if not starts or "--" in argv[:starts[0]]:
        return ""
    after = argv[starts[0] + len(path):]
    index, by_place = 0, False
    while index < len(after):
        word = after[index]
        if word == "--" and not by_place:
            by_place = True
        elif by_place or not looks_like_flag(word):
            return word
        elif word in spots.valued:
            if index + 1 < len(after) and not looks_like_flag(after[index + 1]):
                index += 1                              # its value, never the positional (`--`, a flag: none)
        elif word not in spots.unvalued:
            return ""
        index += 1
    return ""


def _pair_value(pair: str) -> str:
    """A dict pair's secret: its value after the first `=` (its key is no secret), the whole word without one."""
    return pair.partition("=")[2] if "=" in pair else pair


def _secret_flag_near(word: str, spots: SecretSpots) -> str:
    """
    The secret flag a word is one mistake away from (`--ky`, `-key`, `---key`, `--kkey` are `--key`), or `""`: its fix
    names that flag, so the value after it is a secret too. One letter off, a dash added or taken off; never a word
    that starts with a short flag's letter, which is read as that flag (`-k-ey` is `-k` with `-ey`).
    """
    import difflib

    if not word.startswith("-") or word in spots.flags:
        return ""
    if not word.startswith("--") and word[1:2] in spots.short + spots.switches:
        return ""
    bare = word.lstrip("-")
    for form in spots.flags:
        name = form.lstrip("-")
        if bare == name or (len(name) > 2 and difflib.SequenceMatcher(None, bare, name).ratio() >= 0.8):
            return form
    return ""


#* Escapes bash and zsh read in a `$'...'` word, a fix line's way to write a control character (`$'x\ny'`).
_ANSI_C_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", "'": "'"}


def split_fix_line(fix: str) -> list[str]:
    """
    A fix line's words, as the platform's shell reads them: on Windows as a program's arguments are (`_split_windows`);
    elsewhere as a POSIX shell does: `'...'` as written, `"..."` and a bare word with `\\` escaping the next character,
    and bash's `$'...'` with its escapes (`\\n`, `\\xHH`, `\\uHHHH`) decoded.
    """
    if sys.platform == "win32":
        return _split_windows(fix)
    words: list[str] = []
    word: list[str] | None = None
    at = 0
    while at < len(fix):
        char = fix[at]
        if char in " \t" and word is not None:
            words.append("".join(word))
            word = None
        elif char in " \t":
            pass
        elif fix.startswith("$'", at):
            word = word if word is not None else []
            at += 2
            while fix[at] != "'":
                if fix[at] == "\\":
                    kind = fix[at + 1]
                    if kind in "xu":
                        size = 2 if kind == "x" else 4
                        word.append(chr(int(fix[at + 2:at + 2 + size], 16)))
                        at += 2 + size
                        continue
                    word.append(_ANSI_C_ESCAPES.get(kind, kind))
                    at += 2
                    continue
                word.append(fix[at])
                at += 1
        elif char == "'":
            word = word if word is not None else []
            end = fix.index("'", at + 1)
            word.append(fix[at + 1:end])
            at = end
        elif char == '"':
            word = word if word is not None else []
            at += 1
            while fix[at] != '"':
                if fix[at] == "\\":
                    at += 1
                word.append(fix[at])
                at += 1
        else:
            word = word if word is not None else []
            if char == "\\":
                at += 1
            word.append(fix[at])
        at += 1
    if word is not None:
        words.append("".join(word))
    return words


def _split_windows(line: str) -> list[str]:
    """
    A line's words as a Windows program reads its arguments (the rules `subprocess.list2cmdline` quotes for): spaces
    apart outside quotes, `"` opens and closes a quote, and backslashes are literal except before a `"`, where each
    pair is one backslash and an odd one left makes the `"` literal.
    """
    words: list[str] = []
    word: list[str] | None = None
    quoted = False
    at = 0
    while at < len(line):
        char = line[at]
        if char in " \t" and not quoted:
            if word is not None:
                words.append("".join(word))
                word = None
            at += 1
            continue
        word = word if word is not None else []
        if char == "\\":
            end = at
            while end < len(line) and line[end] == "\\":
                end += 1
            count = end - at
            if end < len(line) and line[end] == '"':
                word.append("\\" * (count // 2))
                if count % 2:
                    word.append('"')
                    end += 1
            else:
                word.append("\\" * count)
            at = end
            continue
        if char == '"':
            quoted = not quoted
        else:
            word.append(char)
        at += 1
    if word is not None:
        words.append("".join(word))
    return words


def _check_fix_line(cli: Main, argv: list[str], fix: str, program: str, shown: str) -> None:
    """A fix line reads clean as the app reads one (a placeholder as its first choice), and changes the line typed."""
    words = split_fix_line(fix)
    assert words[:len(program.split())] == program.split(), shown
    words = words[len(program.split()):]
    assert words != argv, f"the fix is the line typed: {shown}"
    filled = [_PLACEHOLDER.sub(lambda match: match.group(1), word) for word in words]
    rescan: Callable[[list[str]], object] = cli._rescan            # pyright: ignore[reportPrivateUsage]
    try:
        rescan(filled)
    except UsageProblem as problem:
        still = {each.kind for each in (problem, *problem.later_problems)}
        placeholders = any(_PLACEHOLDER.search(word) for word in words)
        assert placeholders and still <= _STILL_TO_CHOOSE, f"the fix {fix!r} doesn't read clean ({still}): {shown}"
    return


def _check_value_fix(cli: Main, argv: list[str], fix: str, program: str, shown: str) -> None:
    """
    A fix line for a line that reads clean (its problems are values), with nothing left to choose, is never refused
    again for what it fixed: run, it gives only problems the line typed had, and fewer.
    """
    rescan: Callable[[list[str]], object] = cli._rescan            # pyright: ignore[reportPrivateUsage]
    try:
        rescan(argv)
    except UsageProblem:
        return
    words = split_fix_line(fix)[len(program.split()):]
    if any(_PLACEHOLDER.search(word) for word in words):
        return
    runner = Runner(cli, program = program)

    def errors(line: list[str]) -> list[str]:
        result = runner.invoke(line, width = 10_000)
        return [text for text in result.stderr.splitlines() if text.startswith("error: ")]

    before, after = errors(argv), errors(words)
    assert set(after) <= set(before) and len(after) < len(before), f"the fix {fix!r} gave {after}: {shown}"
    return
