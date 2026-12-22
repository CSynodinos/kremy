"""
The help as it is shown (`HelpDisplay`, its rows and sections, every part already worded), and how it is laid out: its
tables, an example's prompts. rich is imported only when it is drawn.
"""
from .._drawing import (
    KEPT_SPACE,
    STYLE_HEADING,
    drawing_console,
    drawn_text,
    fit_choices,
    fitted_usage,
    style_line,
    usage_grid,
    )
from typing import TYPE_CHECKING, Final
from dataclasses import dataclass, field
import re
import sys

if TYPE_CHECKING:
    from rich.console import Console, RenderableType
    from rich.table import Table
    from rich.text import Text                          # for the annotations only: rich is imported when drawing


__all__ = [
    "HelpDisplay",
    "HelpRow",
    "HelpSection",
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
                    width = console.width - (_BOX_WIDTH if terminal else _HEADING_INDENT),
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
    docs = min(_DOC_WIDTH_KEPT, max(cell_len(about.plain) for about in abouts))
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
    if left < min(_DOC_WIDTH_LEAST, max(cell_len(about.plain) for about in abouts)):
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

    indent = _ROW_INDENT if width > 2 * _ROW_INDENT else 0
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
_BOX_WIDTH: Final = 4
_HEADING_INDENT: Final = 2
_DOC_WIDTH_KEPT: Final = 24
#* The fewest columns the docs are laid out in beside their rows; with less left they go under them, this far in.
_DOC_WIDTH_LEAST: Final = 14
_ROW_INDENT: Final = 4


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
            title = Text(heading, style = STYLE_HEADING),
            title_align = "left",
            box = ROUNDED,
            border_style = _STYLE_BORDER,
            padding = (0, 1),
            )
    return Group(Text(heading, style = STYLE_HEADING), Padding(table, (0, 0, 0, 2)))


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
