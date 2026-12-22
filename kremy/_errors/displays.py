"""
What a display of something gone wrong holds, already worded, and how it is drawn: a wrong command line
(`ErrorDisplay`, exit 2), the app's own exception (`TracebackDisplay`, 1), an app kremy refuses (`LibTracebackDisplay`,
1), the app's `Fail` (`FailDisplay`, 1); and what a display needs to know of the run (`RunContext`). rich is imported
only in `render()`.
"""
from .._spec import CommandSpec, Flag, Positional
from .._help import KEPT_SPACE, ONION, drawing_console, drawn_text, fitted_usage, style_line, usage_grid
from .._run.program import EXIT_FAILED, EXIT_USAGE
from .._scan import ScannedCommand
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Final
import re


__all__ = [
    "changed_words",
    "ErrorDisplay",
    "ErrorLine",
    "FailDisplay",
    "KremyIssueDisplay",
    "LibTracebackDisplay",
    "RunContext",
    "TracebackDisplay",
    ]


#* An error's title and its box's border, bold red as the problem it holds; a fix line, and the help to see.
_STYLE_ERROR: Final = "bold red"
_STYLE_ERROR_BORDER: Final = "bold red"
_STYLE_WRITE: Final = "bold green"
_STYLE_SEE: Final = "bold cyan"
#* A refusal's name, and where the refused definition is.
_STYLE_REFUSAL: Final = "bold red"
_STYLE_PLACE: Final = "dim"
_STYLE_CHANGED: Final = "bold"                          # added to a fix line's own styles: the words it corrected


@dataclass(frozen = True, slots = True)
class ErrorLine:
    """
    One problem of a command line, worded: what is wrong, and what to write instead.

    Args:
        text (str): The sentence (`--lod is not a flag of greet.py`, `--times: "two" is not an int`): no capitals,
            no Python type, positionals as the help names them.
        fix (str): The whole command line to write, quoted for the shell, a placeholder (`<name>`) where the value is
            the user's to choose; empty when there is nothing to offer. Shown as `write: ...` under the sentence.
        typed (str): The line as typed, quoted as `fix` is: what `fix` changes in it is drawn bold.
        marks (tuple[tuple[int, int, str], ...]): Parts of `text` drawn in a style (`(start, end, "bold")`), where a type
            words its own reason and knows which parts matter (a place, the value found there); never in the text itself.
        from_the_app (bool): The app's own message (`UsageError`): its line breaks and tabs are kept.
    """
    text: str
    fix: str = ""
    typed: str = field(default = "", compare = False)
    marks: tuple[tuple[int, int, str], ...] = field(default = (), compare = False)
    from_the_app: bool = False


@dataclass(frozen = True, slots = True)
class ErrorDisplay:
    """
    The command line is wrong: every usage problem the scanner found, or every value enforced refused.

    Laid out as the help: on a terminal, the problems in a box titled `Error`, its border red; elsewhere an `error:`
    line per problem, `write:` under one with a fix. Then the usage line and `see: <program> --help`. To stderr, exit 2.

    Args:
        problems (tuple[ErrorLine, ...]): Every problem: usage problems in the order typed (several share one
            `write:` line, under the last), value problems in the signature's order.
        usage (str): The usage line after `usage: `, as the help writes it, every flag in it (a long choice in it cut
            to the width when it is drawn).
        usage_short (str): The same with the optional flags as `[flags]`, for a narrow terminal.
        program (str): The program's name, for `see: <program> --help`.
        exit_code (int): 2, the command line is wrong.
    """
    problems: tuple[ErrorLine, ...]
    usage: str
    usage_short: str
    program: str
    exit_code: int = field(default = EXIT_USAGE, init = False)

    def render(self, *, width: int | None = None, colour: bool | None = None) -> str:
        """
        The error as text to print on stderr, laid out by rich as the help is, width and colour read from stderr.

        Args:
            width (int | None): The width to lay out at; `None` for stderr's.
            colour (bool | None): `None` for rich's choice for stderr; `False` for plain text (the tests); `True`
                to force it. The box goes with it.

        Returns:
            str: The error, ending in a newline, ready for `print(..., end = "", file = sys.stderr)`.
        """
        from rich.box import ROUNDED
        from rich.cells import cell_len
        from rich.console import Group
        from rich.panel import Panel
        from rich.text import Text

        console, terminal, buffer = drawing_console(width, colour, stderr = True)

        def written(problem: ErrorLine) -> Text:
            #* A fix line is never wrapped where it can be helped: it is copied whole, by a person or a log tool.
            line = style_line(problem.fix)
            for start, end in changed_words(problem.typed, problem.fix):
                line.stylize(_STYLE_CHANGED, start, end)        # what was corrected (`report` for `reprt`)
            return Text.assemble(("write:", _STYLE_WRITE), " ", line)

        def sentence(text: str) -> str:
            #* A quoted name ("mycli deploy run") is never split by a wrap: it is read, and searched for, whole.
            return re.sub(r'"[^"]*"', lambda match: match.group().replace(" ", KEPT_SPACE), text)

        def said(problem: ErrorLine) -> Text:
            #* The sentence, with the parts its type marked in their style (same length: `sentence` swaps characters).
            #* A control character the user typed is shown escaped (`\n`, `\x1b`): the sentence stays one line, and
            #* sends the terminal no code of its own; `at` keeps the marks on the characters they were on.
            kept = "\n\t" if problem.from_the_app else ""
            shown = [char if char in kept else _visible(char) for char in problem.text]
            at = [0]
            for part in shown:
                at.append(at[-1] + len(part))
            line = Text(sentence("".join(shown)))
            for start, end, style in problem.marks:
                line.stylize(style, at[start], at[end])
            return line

        if terminal:
            #* A fix line wider than the box goes under it, whole (the terminal wraps it, a copy keeps it one line):
            #* all of them, in order, so none is read as another problem's.
            inside = all(cell_len(f"write: {problem.fix}") <= console.width - 4 for problem in self.problems)
            lines: list[Text] = []
            for problem in self.problems:
                lines.append(said(problem))
                if problem.fix and inside:
                    lines.append(written(problem))
            console.print(
                Panel(
                    renderable = Group(*lines),
                    title = Text("Error", style = _STYLE_ERROR),
                    title_align = "left",
                    box = ROUNDED,
                    border_style = _STYLE_ERROR_BORDER,
                    padding = (0, 1),
                    )
                )
            for problem in self.problems:
                if problem.fix and not inside:
                    console.print(written(problem), soft_wrap = True)
        else:
            for problem in self.problems:
                console.print(Text.assemble(("error:", _STYLE_ERROR), " ", said(problem)))
                if problem.fix:
                    console.print(written(problem), soft_wrap = True)
        #* The width decides, as in the help: every flag while the line fits, else [flags]; a long choice cut to it.
        usage = fitted_usage(self.usage, self.usage_short, width = console.width, terminal = terminal)
        console.print(usage_grid(usage, terminal = terminal))
        see = Text.assemble(ONION if terminal else "", ("see:", _STYLE_SEE), " ", style_line(f"{self.program} --help"))
        console.print(see)
        return drawn_text(buffer)


def _app_text(message: str) -> str:
    """A message of the app's as shown: its line breaks and tabs kept, any other control character escaped."""
    return "".join(char if char in "\n\t" else _visible(char) for char in message.replace("\r\n", "\n"))


def _visible(char: str) -> str:
    """
    A character as a sentence shows it: itself, or a control character escaped (`\\n`, `\\x1b`), and the character
    kremy marks a space it keeps from wrapping with, which would be drawn as a space.
    """
    import unicodedata

    if unicodedata.category(char) not in ("Cc", "Zl", "Zp") and char != KEPT_SPACE:
        return char
    named = {"\n": "\\n", "\t": "\\t", "\r": "\\r"}
    return named.get(char) or (f"\\x{ord(char):02x}" if ord(char) < 0x100 else f"\\u{ord(char):04x}")


@dataclass(frozen = True, slots = True)
class TracebackDisplay:
    """
    The app's own code raised: Python's traceback, in Python's own format, from the app's function down (kremy's
    frames above it left out unless `KREMY_DEBUG` is set). To stderr, exit 1.

    Args:
        text (str): The traceback as Python formats it, ending with the exception's line.
        exit_code (int): 1, the app ran and failed (Python's own code for an uncaught exception).
    """
    text: str
    exit_code: int = field(default = EXIT_FAILED, init = False)

    def render(self) -> str:
        """The traceback as printed on stderr, as Python wrote it, ending in a newline."""
        return self.text if self.text.endswith("\n") else f"{self.text}\n"


@dataclass(frozen = True, slots = True)
class LibTracebackDisplay:
    """
    kremy refused the app (`KremyDefinitionError`, through `run()`): `KremyDefinitionError: <message>`, the place of
    the definition under it, and with `KREMY_DEBUG` the refusal's traceback. To stderr, exit 1.

    Args:
        message (str): The refusal's message, whole (what is wrong and the fix).
        place (str): Where the refused definition is (`examples/app.py:5, in wait`); empty when it has none.
        traceback (str): With `KREMY_DEBUG`, the refusal's Python traceback; else empty.
        exit_code (int): 1.
    """
    message: str
    place: str
    traceback: str = ""
    exit_code: int = field(default = EXIT_FAILED, init = False)

    def render(self, *, width: int | None = None, colour: bool | None = None) -> str:
        """
        The refusal as text to print on stderr, by rich; never wrapped, as it is copied into an editor or a search.

        Args:
            width (int | None): The width; `None` for stderr's.
            colour (bool | None): As for `ErrorDisplay.render`.
        """
        from rich.text import Text

        console, _, buffer = drawing_console(width, colour, stderr = True)
        console.print(Text.assemble(("KremyDefinitionError:", _STYLE_REFUSAL), " ", self.message), soft_wrap = True)
        if self.place:
            console.print(Text(f"  at {self.place}", style = _STYLE_PLACE), soft_wrap = True)
        if self.traceback:
            console.print()
            console.print(Text(self.traceback.rstrip("\n")), soft_wrap = True)
        return drawn_text(buffer)


@dataclass(frozen = True, slots = True)
class FailDisplay:
    """
    The app failed on purpose (`Fail`): `error: <message>`, boxed on a terminal as `ErrorDisplay`'s problems are, no
    usage line (the command line was right), no traceback unless `KREMY_DEBUG` is set. To stderr, exit 1.

    Args:
        message (str): The app's message.
        traceback (str): With `KREMY_DEBUG`, the traceback of the `Fail`; else empty.
        exit_code (int): 1, the app ran and failed.
    """
    message: str
    traceback: str = ""
    exit_code: int = field(default = EXIT_FAILED, init = False)

    def render(self, *, width: int | None = None, colour: bool | None = None) -> str:
        """
        The failure as text to print on stderr, by rich, width and colour read from stderr.

        Args:
            width (int | None): The width; `None` for stderr's.
            colour (bool | None): As for `ErrorDisplay.render`.
        """
        from rich.box import ROUNDED
        from rich.panel import Panel
        from rich.text import Text

        console, terminal, buffer = drawing_console(width, colour, stderr = True)
        if terminal:
            console.print(
                Panel(
                    renderable = Text(_app_text(self.message)),
                    title = Text("Error", style = _STYLE_ERROR),
                    title_align = "left",
                    box = ROUNDED,
                    border_style = _STYLE_ERROR_BORDER,
                    padding = (0, 1),
                    )
                )
        else:
            console.print(Text.assemble(("error:", _STYLE_ERROR), " ", _app_text(self.message)))
        if self.traceback:
            console.print()
            console.print(Text(_app_text(self.traceback.rstrip("\n"))), soft_wrap = True)
        return drawn_text(buffer)


type KremyIssueDisplay = ErrorDisplay | TracebackDisplay | LibTracebackDisplay | FailDisplay


@dataclass(frozen = True, slots = True)
class RunContext:
    """
    What a display needs to know about the run that went wrong, beyond the problem itself.

    Args:
        argv (tuple[str, ...]): The words after the program's name, as typed (a fix line is made from them).
        program (str): The program's name, as the user types it.
        target (Callable[..., object]): The app's function or class (the traceback starts at it; a refusal's place is
            its definition).
        spec (CommandSpec | None): The command, once the line reached one.
        scanned (ScannedCommand | None): What the scanner read, for a value problem; `None` before it.
        debug (bool): `KREMY_DEBUG` is on: nothing hidden.
        rescan (Callable[[list[str]], object] | None): Reads a command line as the run read its own, raising
            `UsageProblem` if it can't: a `write:` line is shown only if it reads clean. `None`: not checked.
        secret_flags (Mapping[str, Flag | Positional]): Everything the app takes a secret by, at any layer, by form
            (`--token`, a group's `--signing-key`, a positional typed by name): its value is hidden wherever it is typed, also where the line reaches another
            command than the one that has it.
    """
    argv: tuple[str, ...]
    program: str
    target: Callable[..., object]
    spec: CommandSpec | None = None
    scanned: ScannedCommand | None = None
    debug: bool = False
    rescan: Callable[[list[str]], object] | None = None
    secret_flags: Mapping[str, Flag | Positional] = field(default_factory = dict[str, Flag | Positional])


def changed_words(typed: str, fix: str) -> list[tuple[int, int]]:
    """
    Where a fix line differs from the line typed: the spans of its words (as split at spaces) that replace or add to
    the words typed, compared in order (`report` in `app report --help` for `app reprt --help`; of words moved, one
    side). None when nothing was typed to compare with.
    """
    from difflib import SequenceMatcher

    if not typed:
        return []
    spans = [match.span() for match in re.finditer(r"\S+", fix)]
    words = [fix[start:end] for start, end in spans]
    matcher = SequenceMatcher(a = typed.split(), b = words, autojunk = False)
    return [
        spans[index]
        for tag, _, _, first, last in matcher.get_opcodes() if tag in ("replace", "insert")
        for index in range(first, last)
        ]
