"""
What a display of something gone wrong holds, already worded, and how it is drawn: a wrong command line
(`ErrorDisplay`, exit 2), the app's own exception (`TracebackDisplay`, 1), an app kremy refuses (`RefusalDisplay`,
1), the app's `Fail` (`FailDisplay`, 1). rich is imported only in `render()`.
"""
from .._drawing import (
    KEPT_SPACE,
    ONION,
    drawing_console,
    drawn_text,
    fitted_usage,
    is_control,
    style_line,
    usage_grid,
    )
from .._run.program import EXIT_FAILED, EXIT_USAGE
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Final
import re

if TYPE_CHECKING:
    from rich.panel import Panel
    from rich.text import Text                          # for the annotations only: rich is imported when drawing


__all__ = [
    "AnyErrorDisplay",
    "changed_words",
    "ErrorDisplay",
    "FailDisplay",
    "RefusalDisplay",
    "TracebackDisplay",
    "WordedProblem",
    ]


#* An error's title and its box's border, bold red as the problem it holds; a fix line, and the help to see.
_STYLE_ERROR: Final = "bold red"
_STYLE_WRITE: Final = "bold green"
_STYLE_SEE: Final = "bold cyan"
#* A refusal's name, and where the refused definition is.
_STYLE_REFUSAL: Final = "bold red"
_STYLE_PLACE: Final = "dim"
_STYLE_CHANGED: Final = "bold"                          # added to a fix line's own styles: the words it corrected


@dataclass(frozen = True, slots = True)
class WordedProblem:
    """
    One problem of a command line, worded: what is wrong, and what to write instead.

    Args:
        text (str): The sentence (`--lod is not a flag of greet.py`, `--times: "two" is not an int`): no capitals,
            no Python type, positionals as the help names them.
        fix_line (str): The whole command line to write, quoted for the shell, a placeholder (`<name>`) where the value is
            the user's to choose; empty when there is nothing to offer. Shown as `write: ...` under the sentence.
        typed (str): The line as typed, quoted as `fix_line` is: what it changes in it is drawn bold.
        marks (tuple[tuple[int, int, str], ...]): Parts of `text` drawn in a style (`(start, end, "bold")`), where a type
            words its own reason and knows which parts matter (a place, the value found there); never in the text itself.
        from_the_app (bool): The app's own message (`UsageError`): its line breaks and tabs are kept.
    """
    text: str
    fix_line: str = ""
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
        problems (tuple[WordedProblem, ...]): Every problem: usage problems in the order typed (several share one
            `write:` line, under the last), value problems in the signature's order.
        usage (str): The usage line after `usage: `, as the help writes it, every flag in it (a long choice in it cut
            to the width when it is drawn).
        usage_short (str): The same with the optional flags as `[flags]`, for a narrow terminal.
        program (str): The program's name, for `see: <program> --help`.
        exit_code (int): 2, the command line is wrong.
    """
    problems: tuple[WordedProblem, ...]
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
        from rich.cells import cell_len
        from rich.text import Text

        console, terminal, buffer = drawing_console(width, colour, stderr = True)

        def fix_text(problem: WordedProblem) -> Text:
            #* A fix line is never wrapped where it can be helped: it is copied whole, by a person or a log tool.
            line = style_line(problem.fix_line)
            for start, end in changed_words(problem.typed, problem.fix_line):
                line.stylize(_STYLE_CHANGED, start, end)        # what was corrected (`report` for `reprt`)
            return Text.assemble(("write:", _STYLE_WRITE), " ", line)

        def with_quoted_names_whole(text: str) -> str:
            #* A quoted name ("mycli deploy run") is never split by a wrap: it is read, and searched for, whole.
            return re.sub(r'"[^"]*"', lambda match: match.group().replace(" ", KEPT_SPACE), text)

        def sentence_text(problem: WordedProblem) -> Text:
            #* The sentence, with the parts its type marked in their style (a kept space is as long as a space).
            #* A control character the user typed is shown escaped (`\n`, `\x1b`): the sentence stays one line, and
            #* sends the terminal no code of its own; `shown_at` keeps the marks on the characters they were on.
            kept = "\n\t" if problem.from_the_app else ""
            shown = [char if char in kept else _visible(char) for char in problem.text]
            shown_at = [0]
            for part in shown:
                shown_at.append(shown_at[-1] + len(part))
            line = Text(with_quoted_names_whole("".join(shown)))
            for start, end, style in problem.marks:
                line.stylize(style, shown_at[start], shown_at[end])
            return line

        if terminal:
            #* A fix line wider than the box goes under it, whole (the terminal wraps it, a copy keeps it one line):
            #* all of them, in order, so none is read as another problem's.
            inside = all(cell_len(f"write: {problem.fix_line}") <= console.width - 4 for problem in self.problems)
            lines: list[Text] = []
            for problem in self.problems:
                lines.append(sentence_text(problem))
                if problem.fix_line and inside:
                    lines.append(fix_text(problem))
            console.print(_error_box(Text("\n").join(lines)))
            for problem in self.problems:
                if problem.fix_line and not inside:
                    console.print(fix_text(problem), soft_wrap = True)
        else:
            for problem in self.problems:
                console.print(Text.assemble(("error:", _STYLE_ERROR), " ", sentence_text(problem)))
                if problem.fix_line:
                    console.print(fix_text(problem), soft_wrap = True)
        #* The width decides, as in the help: every flag while the line fits, else [flags]; a long choice cut to it.
        usage = fitted_usage(self.usage, self.usage_short, width = console.width, terminal = terminal)
        console.print(usage_grid(usage, terminal = terminal))
        see = Text.assemble(ONION if terminal else "", ("see:", _STYLE_SEE), " ", style_line(f"{self.program} --help"))
        console.print(see)
        return drawn_text(buffer)


def _error_box(content: "Text") -> "Panel":
    """What went wrong, in a red box titled `Error`, on a terminal."""
    from rich.box import ROUNDED
    from rich.panel import Panel
    from rich.text import Text

    return Panel(
        renderable = content,
        title = Text("Error", style = _STYLE_ERROR),
        title_align = "left",
        box = ROUNDED,
        border_style = _STYLE_ERROR,
        padding = (0, 1),
        )


def _app_text(message: str) -> str:
    """A message of the app's as shown: its line breaks and tabs kept, any other control character escaped."""
    return "".join(char if char in "\n\t" else _visible(char) for char in message.replace("\r\n", "\n"))


def _visible(char: str) -> str:
    """
    A character as a sentence shows it: itself, or escaped (`\\n`, `\\x1b`) when it is a control character (`is_control`).
    """
    if not is_control(char):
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
class RefusalDisplay:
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
        from rich.text import Text

        console, terminal, buffer = drawing_console(width, colour, stderr = True)
        if terminal:
            console.print(_error_box(Text(_app_text(self.message))))
        else:
            console.print(Text.assemble(("error:", _STYLE_ERROR), " ", _app_text(self.message)))
        if self.traceback:
            console.print()
            console.print(Text(_app_text(self.traceback.rstrip("\n"))), soft_wrap = True)
        return drawn_text(buffer)


type AnyErrorDisplay = ErrorDisplay | TracebackDisplay | RefusalDisplay | FailDisplay


def changed_words(typed: str, fix_line: str) -> list[tuple[int, int]]:
    """
    Where a fix line differs from the line typed: the spans of its words (as split at spaces) that replace or add to
    the words typed, compared in order (`report` in `app report --help` for `app reprt --help`; of words moved, one
    side). None when nothing was typed to compare with.
    """
    from difflib import SequenceMatcher

    if not typed:
        return []
    spans = [match.span() for match in re.finditer(r"\S+", fix_line)]
    words = [fix_line[start:end] for start, end in spans]
    matcher = SequenceMatcher(a = typed.split(), b = words, autojunk = False)
    return [
        spans[index]
        for tag, _, _, first, last in matcher.get_opcodes() if tag in ("replace", "insert")
        for index in range(first, last)
        ]
