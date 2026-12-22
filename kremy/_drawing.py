"""
How kremy draws, for the help and for an error alike: a rich console into a buffer, a line of what can be typed styled,
the usage line, a long choice cut to the width. rich is imported only when something is drawn.
"""
from typing import TYPE_CHECKING, Any, Final
from collections.abc import Sequence
import re

if TYPE_CHECKING:
    from io import StringIO
    from rich.console import Console
    from rich.table import Table
    from rich.text import Text                          # for the annotations only: rich is imported when drawing


__all__ = [
    "CHOICES_SHOWN",
    "KEPT_SPACE",
    "ONION",
    "STYLE_HEADING",
    "cut_choices",
    "drawing_console",
    "drawn_text",
    "fit_choices",
    "fit_words",
    "fitted_usage",
    "is_control",
    "mark_long_choice",
    "style_line",
    "usage_grid",
    ]


ONION: Final = "\N{ONION} "                             # kremy's mark
#* A space rich never wraps at, made a space again once a display is drawn: one cell, not whitespace (rich wraps at a
#* no-break space too), from Unicode's private use, never in a display's own text.
KEPT_SPACE: Final = "\ue000"
STYLE_HEADING: Final = "bold magenta"
_STYLE_TYPED: Final = "bold cyan"
_STYLE_VALUE: Final = "green"


def drawing_console(width: int | None, colour: bool | None, *, stderr: bool) -> "tuple[Console, bool, StringIO]":
    """
    A rich console drawing into a buffer, as the stream a display is written to would show it: its colour (rich's
    reading: a terminal or not, `NO_COLOR`, `FORCE_COLOR`) and its width (the terminal's when it is one, else
    `COLUMNS` if set, else 80, so a log is the same whatever window it was started from).

    Args:
        width (int | None): The width; `None` for the stream's.
        colour (bool | None): `None` for the stream's; `False` plain; `True` forced.
        stderr (bool): The display is written to stderr, not stdout.

    Returns:
        tuple[Console, bool, StringIO]: The console, whether it draws for a terminal (the boxes go with it), and the
            buffer it writes into (`drawn_text` reads it).
    """
    from io import StringIO
    import os
    from rich.console import Console

    #* legacy_windows off, as the console drawn on: rich takes a column off a legacy Windows console's width, which
    #* would make every box one column narrower than COLUMNS says.
    probe = Console(stderr = stderr, legacy_windows = False) if width is None or colour is None else None
    system: Any                                         # rich's names: "standard", "truecolor", ... or None
    if colour is None and probe is not None:
        terminal, system, no_colour = probe.is_terminal, probe.color_system, probe.no_color
    else:
        terminal, system, no_colour = bool(colour), "standard" if colour else None, not colour
    if width is None and probe is not None:
        columns = os.environ.get("COLUMNS", "")
        width = probe.width if probe.is_terminal else int(columns) if columns.isdigit() and int(columns) > 0 else 80
    buffer = StringIO()
    console = Console(
        file = buffer,
        width = width if width is not None else 80,
        force_terminal = terminal,
        color_system = system,
        no_color = no_colour,
        highlight = False,
        markup = False,
        emoji = False,
        soft_wrap = False,
        legacy_windows = False,
        )
    return console, terminal, buffer


def style_line(text: str) -> "Text":
    """
    A line of what can be typed, styled: a flag (typed as shown) in one style, a value to put in its place (`<...>`)
    in another. A `<...>` is never split by a wrap.

    Args:
        text (str): A usage line, a row's name, a fix line.
    """
    from rich.text import Text

    result = Text(re.sub(r"<[^>]*>", lambda match: match.group().replace(" ", KEPT_SPACE), text))
    result.highlight_regex(r"<[^>]*>", _STYLE_VALUE)
    result.highlight_regex(r"(?<![\w<-])--?[A-Za-z][\w-]*", _STYLE_TYPED)
    return result


def fitted_usage(usage: str, usage_short: str, *, width: int, terminal: bool) -> str:
    """
    The usage line drawn at a width: every flag on it while it fits on one line, else the optional ones as `[flags]`;
    a long choice in it cut to fit the line beside `usage:` (`fit_words`).

    Args:
        usage (str): The line with every flag.
        usage_short (str): The line with `[flags]`.
        width (int): The console's width.
        terminal (bool): Drawn for a terminal, where the onion is before `usage:` (`usage_grid`).
    """
    from rich.cells import cell_len

    room = width - cell_len(f"{ONION if terminal else ''}usage: ")
    whole = fit_words(usage, room)
    return whole if cell_len(whole) <= room else fit_words(usage_short, room)


def usage_grid(usage: str, *, terminal: bool) -> "Table":
    """
    `usage:` and the line, in two columns: a line too long for the width wraps under itself, not under `usage:`. On a
    terminal, kremy's onion before it; never in a log or a pipe, where an emoji may be drawn as `?`.
    """
    from rich.table import Table
    from rich.text import Text
    line = Table.grid(padding = (0, 1))
    line.add_column(no_wrap = True)
    #* A word wider than the line (a cut choice's fewest values, on a narrow terminal) is folded, never cropped.
    line.add_column(ratio = 1, overflow = "fold")
    heading = Text.assemble(ONION if terminal else "", ("usage:", STYLE_HEADING))
    line.add_row(heading, style_line(usage))
    return line


def drawn_text(buffer: "StringIO") -> str:
    """
    What a display drew, as text to print: no line ends in spaces (a table pads its cells), the kept spaces are
    spaces again, a newline at the end of each line.
    """
    return "".join(line.rstrip(" ").replace(KEPT_SPACE, " ") + "\n" for line in buffer.getvalue().splitlines())


def is_control(char: str) -> bool:
    """
    Whether a character is shown escaped: a control character or a line or paragraph separator (`unicodedata`'s Cc,
    Zl, Zp), or `KEPT_SPACE`, which would be drawn as a space.
    """
    import unicodedata

    return unicodedata.category(char) in ("Cc", "Zl", "Zp") or char == KEPT_SPACE


#* A choice of up to this many values is shown whole, everywhere; a longer one is cut (`cut_choices`).
CHOICES_SHOWN: Final = 6
#* The first values a cut choice keeps without a width (an error: it goes to logs too, where there is no width), and
#* the fewest a width ever leaves.
_FIRST_WITHOUT_WIDTH: Final = 5
_FIRST_AT_LEAST: Final = 2
#* What stands for the values a cut leaves out.
_LEFT_OUT: Final = "..."


def cut_choices(values: Sequence[str], *, join: str, width: int | None = None) -> str:
    """
    A choice's values joined, cut when there are more than six: the first values, `...`, then the last
    (`region-00 | region-01 | ... | region-39`). With a width (the help's rows, the usage lines, laid out to the
    terminal), as many first values as it leaves, two at least, and every value when they all fit; without one (an
    error's sentence, a fix line's placeholder), the first five.

    Args:
        values (Sequence[str]): The values, as typed, in order.
        join (str): What goes between them: `|` in the usage line and a placeholder, ` | ` elsewhere.
        width (int | None): The columns the values may take; `None` for the fixed count.
    """
    from rich.cells import cell_len                     # a wide character takes two columns

    whole = join.join(values)
    if len(values) <= CHOICES_SHOWN or (width is not None and cell_len(whole) <= width):
        return whole

    def cut(first: int) -> str:
        return join.join((*values[:first], _LEFT_OUT, values[-1]))

    if width is None:
        return cut(_FIRST_WITHOUT_WIDTH)
    first = _FIRST_AT_LEAST
    #* One value more while it fits; a cut always leaves one out (every value fitting was said above).
    while first + 2 < len(values) and cell_len(cut(first + 1)) <= width:
        first += 1
    return cut(first)


#* A long choice in a display laid out to the width, marked until the width is known (`fit_choices`): its join, then
#* its values, between characters of Unicode's private use, never in a display's own text (as `KEPT_SPACE`).
_OPEN: Final = "\ue001"
_BETWEEN: Final = "\ue002"
_CLOSE: Final = "\ue003"
_MARKED: Final = re.compile(f"{_OPEN}([^{_BETWEEN}]*){_BETWEEN}([^{_CLOSE}]*){_CLOSE}")
#* A word of a line as rich wraps it: never split inside a `<...>` (`style_line` keeps its spaces) nor a marked choice.
_ANY_MARKED: Final = f"{_OPEN}[^{_CLOSE}]*{_CLOSE}"
_WORD: Final = re.compile(f"(?:<(?:{_ANY_MARKED}|[^<>])*>|{_ANY_MARKED}|[^ ])+")


def mark_long_choice(values: list[str], join: str) -> str:
    """A choice to be cut once the width is known (`fit_choices`); one short enough to be shown whole, joined."""
    if len(values) <= CHOICES_SHOWN or any(mark in value for value in values for mark in (_OPEN, _BETWEEN, _CLOSE)):
        return cut_choices(values, join = join)         # an app's own value with a mark in it would end the choice early
    return f"{_OPEN}{join}{_BETWEEN}{_BETWEEN.join(values)}{_CLOSE}"


def fit_choices(text: str, width: int) -> str:
    """
    Text of a display with each long choice in it (marked by `type_wording(..., mark_long_choices = True)`) cut to fit
    the width beside the rest of the text (`cut_choices`); text with none as it is.

    Args:
        text (str): A row's wording, a word of the usage line.
        width (int): The columns the whole text may take.
    """
    found = _MARKED.findall(text)
    if not found:
        return text
    from rich.cells import cell_len

    #* What the choices leave of the width is shared between them (a row's wording holds one: a union is one list).
    room = (width - cell_len(_MARKED.sub("", text))) // len(found)
    return _MARKED.sub(
        lambda match: cut_choices(match.group(2).split(_BETWEEN), join = match.group(1), width = room),
        text,
        )


def fit_words(line: str, width: int) -> str:
    """
    A line of what can be typed (the usage line) with each long choice in it cut to fit the width (`fit_choices`),
    laid out as rich wraps it, between its words: a choice is cut to what is left of the line it lands on, or to a
    line of its own when its fewest values don't fit there.

    Args:
        line (str): The line, its words one space apart.
        width (int): The columns of a line.
    """
    from rich.cells import cell_len

    fitted: list[str] = []
    column = 0
    for word in _WORD.findall(line):
        left = width - column - (1 if column else 0)
        fewest = fit_choices(word, 0)
        word = fit_choices(word, left if cell_len(fewest) <= left else width)
        column = column + (1 if column else 0) + cell_len(word) if cell_len(word) <= left else cell_len(word)
        fitted.append(word)
    return " ".join(fitted)
