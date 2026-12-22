"""
The help as it is shown (`HelpDisplay`, its rows and sections, every part already worded) and how a display is
drawn: a console into a buffer, a line of what can be typed styled, the usage line, an example's prompts. rich is
imported only when something is drawn.
"""
from .type_wording import fit_choices, fit_words
from typing import TYPE_CHECKING, Any, Final
from dataclasses import dataclass, field
import re
import sys

if TYPE_CHECKING:
    from io import StringIO
    from rich.console import Console, RenderableType
    from rich.table import Table
    from rich.text import Text                          # for the annotations only: rich is imported when drawing


__all__ = [
    "drawing_console",
    "drawn_text",
    "fitted_usage",
    "HelpDisplay",
    "HelpRow",
    "HelpSection",
    "KEPT_SPACE",
    "ONION",
    "style_line",
    "usage_grid",
    ]


@dataclass(frozen = True, slots = True)
class HelpRow:
    """
    One positional, flag or command of the help, worded as the user meets it.

    Args:
        name (str): As it is typed: `<name>, --name`, `<name>` (`<extra>...` for `*args`), `--times`, `deploy`.
        wording (str): Its type as the user meets it (`int`, `a port (1-65535)`, `repeatable int`); empty for a
            switch or a command. A long choice in it is cut to the width when it is drawn.
        default (str): Its default as it would be typed (`1`, `5m`); empty when there is nothing to show.
        required (bool): It must be typed.
        doc (str): Its doc, or empty.
        from_plugin (bool): The row is of a command or group that is a plugin (it is in `Plugins`).
        disabled_reason (str): For a plugin that is disabled, why (its row says `disabled:`, in red on a terminal);
            empty otherwise.
        hidden (bool): The row is of something hidden, listed because the help was asked for with `--help-all`: it is
            drawn dim and in italics when colour is on, else marked `(hidden)`.
        group (bool): The row is a group (it has commands of its own), drawn in its own colour when colour is on.
    """
    name: str
    wording: str
    default: str
    required: bool
    doc: str
    from_plugin: bool = False
    disabled_reason: str = ""
    hidden: bool = False
    group: bool = False


@dataclass(frozen = True, slots = True)
class HelpSection:
    """
    A section of the docstring other than `Args:` (whose entries are the rows' docs), shown under its heading.

    Args:
        title (str): The heading, without its `:` (`Examples`); empty for text at the margin after a section.
        text (str): Its text, its own indent removed.
        verbatim (bool): Shown exactly as written, never rewrapped: an example, so a command line in it stays copyable.
    """
    title: str
    text: str
    verbatim: bool


@dataclass(frozen = True, slots = True)
class HelpDisplay:
    """
    The help of a command, a group or the app, shown on `--help` or `-h` anywhere before `--`, to stdout, exit 0.

    Every field is text already worded: nothing Python can leak into the help (a `repr`, a class path, a file name).

    Args:
        usage (str): The usage line after `usage: `, every flag in it: `mycli <name: text> [<times: int>] [--loud]`.
            A long choice in it is cut to the width when it is drawn (`fitted_usage`).
        usage_short (str): The same with the optional flags as `[flags]`, for a terminal too narrow for `usage`.
        summary (str): The docstring's first paragraph, or empty.
        description (str): The docstring's other paragraphs before its first section, or empty.
        positionals (tuple[HelpRow, ...]): In the order they are typed.
        flags (tuple[HelpRow, ...]): The command's own flags (or a group's), in the order declared.
        sections (tuple[HelpSection, ...]): Every other part of the docstring, in its order.
        commands (tuple[HelpRow, ...]): For the app or a group, each command and group (`Commands`), the plugins' left
            out.
        plugins (tuple[HelpRow, ...]): For the app, the commands and groups its plugins add (`Plugins`).
        flag_groups (tuple[tuple[str, tuple[HelpRow, ...]], ...]): For a class app, the flags of the classes along
            the path after the command's own, the innermost first, each under its heading (`deploy flags`,
            `Global flags`).
        note (str): A line under everything else, drawn only where `(hidden)` is (colour off); empty for none
            (`--help-all` explains the mark when it listed something hidden).
        exit_code (int): 0, the run asked for help and got it.
    """
    usage: str
    usage_short: str
    summary: str
    description: str
    positionals: tuple[HelpRow, ...]
    flags: tuple[HelpRow, ...]
    sections: tuple[HelpSection, ...] = ()
    commands: tuple[HelpRow, ...] = ()
    plugins: tuple[HelpRow, ...] = ()
    flag_groups: tuple[tuple[str, tuple[HelpRow, ...]], ...] = ()
    note: str = ""
    exit_code: int = field(default = 0, init = False)

    def render(self, *, width: int | None = None, colour: bool | None = None) -> str:
        """
        The help as text to print, laid out by rich: the usage line, the summary and description, a table each of
        the positionals, commands, plugins and flags (boxed on a terminal, under a plain heading anywhere else),
        then the sections. rich is imported here.

        Args:
            width (int | None): The width to lay out at; `None` for stdout's (`drawing_console`).
            colour (bool | None): `None` for rich's choice for stdout; `False` for plain text (the tests); `True` to
                force it. The boxes go with it.

        Returns:
            str: The help, ending in a newline, ready for `print(..., end = "")`.
        """
        from rich.text import Text

        console, terminal, buffer = drawing_console(width, colour, stderr = False)
        usage = fitted_usage(self.usage, self.usage_short, width = console.width, terminal = terminal)
        console.print(usage_grid(usage, terminal = terminal))
        for paragraph in (self.summary, self.description):
            if paragraph:
                console.print()
                console.print(Text(paragraph))
        tables = (
            ("Arguments", self.positionals, False),
            ("Commands", self.commands, True),
            ("Plugins", self.plugins, True),
            ("Flags", self.flags, False),
            *((heading, entries, False) for heading, entries in self.flag_groups),
            )
        for heading, entries, commands in tables:
            if entries:
                console.print()
                table = _rows_table(
                    entries,
                    commands = commands,
                    coloured = console.color_system is not None,
                    width = console.width - (_IN_A_BOX if terminal else _UNDER_A_HEADING),
                    )
                console.print(_framed(heading, table, terminal = terminal))
        for section in self.sections:
            console.print()
            _print_section(console, section)
        if self.note and console.color_system is None:
            console.print()
            console.print(Text(self.note, style = _STYLE_NOTE))
        return _that_can_be_written(drawn_text(buffer), sys.stdout)


def _that_can_be_written(text: str, stream: object) -> str:
    """
    Text with each character the stream's encoding hasn't escaped (`\\xfc` under `PYTHONIOENCODING=ascii`, or in a pipe on
    Windows), as Python writes to stderr: the help is never an encoding error.
    """
    encoding = getattr(stream, "encoding", None)
    if not isinstance(encoding, str):
        return text
    return text.encode(encoding, "backslashreplace").decode(encoding)


def _rows_table(entries: tuple[HelpRow, ...], *, commands: bool, coloured: bool, width: int) -> "Table":
    """
    A table of rows: the name, the wording, then the doc with the default or `(required)` after it. A hidden row is
    dim and italic when colour is on, and marked `(hidden)` when it is off, where styling can't say it. A long choice
    in a wording takes what the width leaves beside the names and some room for the docs. Where the names and the
    wordings leave the docs too little, each row's doc is under it instead (`_stacked_rows`): nothing is ever cropped.
    """
    from rich.cells import cell_len
    from rich.table import Table

    abouts = [_about(row, coloured = coloured, width = width) for row in entries]
    names = max(cell_len(row.name) for row in entries)
    docs = min(_DOC_ROOM, max(cell_len(about.plain) for about in abouts))
    room = width - names - 2 * _PADDING - docs
    wordings = [fit_choices(row.wording, room) for row in entries]
    #* A cut choice wider than its room (the fewest values, on a narrow terminal) wraps in it, a line ending after a
    #* `|`, never before one.
    wraps = any(
        fitted != row.wording and cell_len(fitted) > room for row, fitted in zip(entries, wordings, strict = True)
        )
    taken = max(cell_len(fitted) for fitted in wordings)
    if wraps:
        wordings = [fitted.replace(" | ", f"{KEPT_SPACE}| ") for fitted in wordings]
        taken = max(room, *(cell_len(word) for fitted in wordings for word in fitted.split()))
    left = width - names - taken - 2 * _PADDING
    if left < min(_DOC_LEAST, max(cell_len(about.plain) for about in abouts)):
        return _stacked_rows(entries, abouts, commands = commands, width = width)
    #* A default is kept on one line with its `(default:` where it fits; a word wider than the column is folded.
    abouts = [_about(row, coloured = coloured, width = left) for row in entries]
    table = Table.grid(padding = (0, _PADDING))
    table.add_column(no_wrap = True)
    if wraps:
        #* Folded, so that nothing is cut: rich counts characters, not columns, to leave out the space a line ends with,
        #* and would write a wide character's line with an ellipsis.
        table.add_column(width = taken, overflow = "fold")
    else:
        table.add_column(no_wrap = True)
    table.add_column(ratio = 1, overflow = "fold")
    for row, fitted, about in zip(entries, wordings, abouts, strict = True):
        table.add_row(_row_name(row, commands = commands), _row_wording(row, fitted), about)
    return table


def _stacked_rows(entries: "tuple[HelpRow, ...]", abouts: "list[Text]", *, commands: bool, width: int) -> "Table":
    """
    Rows for a narrow terminal: a row's name and its wording on one line (the wording on the next when it doesn't fit),
    its doc under them, further in.
    """
    from rich.cells import cell_len
    from rich.padding import Padding
    from rich.table import Table
    from rich.text import Text

    indent = _UNDER_A_ROW if width > 2 * _UNDER_A_ROW else 0
    table = Table.grid()
    table.add_column(ratio = 1, overflow = "fold")
    for row, about in zip(entries, abouts, strict = True):
        name = _row_name(row, commands = commands)
        beside = width - cell_len(row.name) - _PADDING
        fitted = fit_choices(row.wording, beside)
        if fitted and cell_len(fitted) <= beside:
            table.add_row(Text.assemble(name, " " * _PADDING, _row_wording(row, fitted)))
        else:
            table.add_row(name)
            if fitted:
                fitted = fit_choices(row.wording, width - indent).replace(" | ", f"{KEPT_SPACE}| ")
                table.add_row(Padding(_row_wording(row, fitted), (0, 0, 0, indent)))
        if about.plain:
            table.add_row(Padding(about, (0, 0, 0, indent)))
    return table


def _row_name(row: HelpRow, *, commands: bool) -> "Text":
    """A row's name: a command's bold, a flag's or an argument's as typed, one look for everything hidden."""
    from rich.text import Text

    if row.hidden:
        return Text(row.name, style = _STYLE_HIDDEN)              # dim and slanted
    if not commands:
        return style_line(row.name)
    if row.disabled_reason:
        return Text(row.name, style = _STYLE_DISABLED)
    return Text(row.name, style = _STYLE_GROUP if row.group else _STYLE_COMMAND)


def _row_wording(row: HelpRow, fitted: str) -> "Text":
    """A row's wording, its long choice already cut to its room."""
    from rich.text import Text

    return Text(fitted, style = _STYLE_HIDDEN if row.hidden else _STYLE_WORDING)


def _about(row: HelpRow, *, coloured: bool, width: int) -> "Text":
    """
    A row's last column: its doc (or why a plugin is disabled), then `(required)` or its default, and `(hidden)`. A
    default stays on the line of its `(default:` when the two fit the width.
    """
    from rich.cells import cell_len
    from rich.text import Text

    disabled = row.disabled_reason
    about = Text(f"disabled: {disabled}" if disabled else row.doc, style = _STYLE_DISABLED if disabled else "")
    if row.required:
        about.append((" " if row.doc else "") + "(required)", style = _STYLE_NOTE)
    elif row.default:
        space = KEPT_SPACE if cell_len(f"(default: {row.default})") <= width else " "
        about.append((" " if row.doc else "") + f"(default:{space}{row.default})", style = _STYLE_NOTE)
    if row.hidden and not coloured:
        about.append((" " if about.plain else "") + "(hidden)", style = _STYLE_HIDDEN)
    return about


#* The columns between a table's columns; what a box takes of the width (its sides and padding), and the indent under
#* a plain heading; the room a long choice leaves for the docs beside it (less when every doc is shorter).
_PADDING: Final = 2
_IN_A_BOX: Final = 4
_UNDER_A_HEADING: Final = 2
_DOC_ROOM: Final = 24
#* The fewest columns the docs are laid out in beside their rows; with less left they go under them, this far in.
_DOC_LEAST: Final = 14
_UNDER_A_ROW: Final = 4


def _framed(heading: str, table: "Table", *, terminal: bool) -> "RenderableType":
    """
    A table under its heading: in a box on a terminal; in a log, a pipe or a pasted help, where a box's characters
    are noise (and colour is off), under a plain heading.
    """
    from rich.box import ROUNDED
    from rich.console import Group
    from rich.padding import Padding
    from rich.panel import Panel
    from rich.text import Text

    if terminal:
        return Panel(
            renderable = table,
            title = Text(heading, style = _STYLE_HEADING),
            title_align = "left",
            box = ROUNDED,
            border_style = _STYLE_BORDER,
            padding = (0, 1),
            )
    return Group(Text(heading, style = _STYLE_HEADING), Padding(table, (0, 0, 0, 2)))


def _print_section(console: "Console", section: HelpSection) -> None:
    """A docstring section under its heading; an example never wrapped nor cut, so it stays copyable."""
    from rich.padding import Padding
    from rich.text import Text

    if section.title:
        console.print(Text(section.title, style = _STYLE_SECTION))
    indent = "  " if section.title else ""
    if section.verbatim:
        for text_line in _example_lines(section.text, coloured = console.color_system is not None):
            console.print(Text(indent) + text_line, soft_wrap = True)
    else:
        console.print(Padding(Text(section.text), (0, 0, 0, len(indent))))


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
    heading = Text.assemble(ONION if terminal else "", ("usage:", _STYLE_HEADING))
    line.add_row(heading, style_line(usage))
    return line


ONION: Final = "\N{ONION} "     # Emoji for kremy's mark (an onion)


def drawn_text(buffer: "StringIO") -> str:
    """
    What a display drew, as text to print: no line ends in spaces (a table pads its cells), the kept spaces are
    spaces again, a newline at the end of each line.
    """
    return "".join(line.rstrip(" ").replace(KEPT_SPACE, " ") + "\n" for line in buffer.getvalue().splitlines())


#* A space rich never wraps at, made a space again once a display is drawn: one cell, not whitespace (rich wraps at a
#* no-break space too), from Unicode's private use, never in a display's own text.
KEPT_SPACE: Final = ""
_STYLE_HEADING: Final = "bold magenta"
_STYLE_TYPED: Final = "bold cyan"
_STYLE_VALUE: Final = "green"
_STYLE_WORDING: Final = "yellow"
_STYLE_NOTE: Final = "dim"
_STYLE_BORDER: Final = "bold"
_STYLE_COMMAND: Final = "bold"
#* A group: bold blue, a basic colour (the same on every terminal) and the one hue no other part of the help uses.
_STYLE_GROUP: Final = "bold blue"
_STYLE_DISABLED: Final = "bold red"
_STYLE_HIDDEN: Final = "dim italic" # for --help-all
#* A docstring section's title (`Returns`, `Examples`): bold, quieter than the boxes' magenta titles.
_STYLE_SECTION: Final = "bold"
#* A doctest's prompt
_STYLE_PROMPT: Final = "dim"
#* A doctest prompt: >>> or ..., alone or followed by a space and code (">>>x" is text).
_PROMPT: Final = re.compile(r"(\s*)(>>>|\.\.\.)(?: (.*))?")


def _example_lines(text: str, *, coloured: bool) -> "list[Text]":     # quoted: 3.13 reads it at once, and rich waits
    """
    An example's lines, as written, Python's prompts dim and the code after them highlighted as Python; only the
    colour changes, so it stays copyable. `...` is a prompt only after a prompt: in a doctest's output it stands for
    "anything".

    Args:
        text (str): The example section's text.
        coloured (bool): Colour is on; off, nothing is highlighted (nor is pygments imported).
    """
    from rich.text import Text

    if not coloured:
        return [Text(line) for line in text.splitlines()]
    from rich.syntax import Syntax
    python = Syntax("", "python", theme = "ansi_dark")
    lines: list[Text] = []
    prompted = False
    for line in text.splitlines():
        match = _PROMPT.fullmatch(line)
        if match is None or (match.group(2) == "..." and not prompted):
            lines.append(Text(line))
            prompted = False
            continue
        margin, prompt, code = match.groups()
        highlighted = python.highlight(code or "")
        highlighted.style = ""                                  # no background of its own
        highlighted.rstrip()
        space = Text(" " if code is not None else "")
        lines.append(Text(margin) + Text(prompt, style = _STYLE_PROMPT) + space + highlighted)
        prompted = True
    return lines
