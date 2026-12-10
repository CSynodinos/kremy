"""
The help of a command: what can be typed, and nothing about how the app is written.

`get_help_display` reads a spec into a `HelpDisplay`, every part already worded as the user meets it (the usage line,
the description, a row per positional and per flag, the docstring's sections). The display holds text, not the spec:
tests assert on its fields without rendering it, and `render()` only lays it out. rich is imported in `render()`,
never before, so a command that runs never loads it.
"""
from ._bind import is_secret
from ._text_transform import Words, words_of
from ._wording import value_wording_maker
from ._spec import (
    ARG_HEADINGS,
    REQUIRED,
    UNANNOTATED,
    AppSpec,
    CommandSpec,
    Flag,
    GroupSpec,
    Node,
    Positional,
    dict_types,
    forms_of,
    indent_of,
    is_transform,
    is_type_model,
    transform_input,
    typemodel_base,
    without_trailing_underscore,
    )
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    Final,
    Literal,
    TypeAliasType,
    Union,
    get_args,
    get_origin,
    )
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from enum import EnumType
from pathlib import Path
from types import UnionType
from enforced.data_types import Port, SecretStr
import enforced.data_types
import inspect
import re
import sys
import textwrap

if TYPE_CHECKING:
    from io import StringIO
    from rich.console import Console, RenderableType
    from rich.table import Table
    from rich.text import Text                          # for the annotations only: rich is imported when drawing


__all__ = [
    "HelpDisplay",
    "HelpRow",
    "HelpSection",
    "get_help_display",
    ]


@dataclass(frozen = True, slots = True)
class HelpRow:
    """
    One positional, flag or command of the help, worded as the user meets it.

    Args:
        name (str): As it is typed: `<name>, --name`, `<name>` (`<extra>...` for `*args`), `--times`, `deploy`.
        wording (str): Its type as the user meets it (`int`, `a port (1-65535)`, `repeatable int`); empty for a
            switch or a command.
        default (str): Its default as it would be typed (`1`, `5m`); empty when there is nothing to show.
        required (bool): It must be typed.
        doc (str): Its doc, or empty.
        plugin (str): For a command or group that is a plugin, its distribution (such a row is in `Plugins`); empty
            otherwise.
        broken (str): For a plugin that is disabled, why (its row says `broken:`, in red on a terminal); empty
            otherwise.
    """
    name: str
    wording: str
    default: str
    required: bool
    doc: str
    plugin: str = ""
    broken: str = ""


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
        #* The width decides: every flag on the line while it fits, else [flags].
        usage = self.usage if len(f"usage: {self.usage}") <= console.width else self.usage_short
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
                console.print(_framed(heading, _rows_table(entries, commands = commands), terminal = terminal))
        for section in self.sections:
            console.print()
            _print_section(console, section)
        return drawn_text(buffer)


def _rows_table(entries: tuple[HelpRow, ...], *, commands: bool) -> "Table":
    """A table of rows: the name, the wording, then the doc with the default or `(required)` after it."""
    from rich.table import Table
    from rich.text import Text

    table = Table.grid(padding = (0, 2))
    table.add_column(no_wrap = True)
    table.add_column(no_wrap = True)
    table.add_column(ratio = 1)
    for row in entries:
        about = Text(f"broken: {row.broken}" if row.broken else row.doc, style = _STYLE_BROKEN if row.broken else "")
        if row.required:
            about.append((" " if row.doc else "") + "(required)", style = _STYLE_NOTE)
        elif row.default:
            about.append((" " if row.doc else "") + f"(default:{KEPT_SPACE}{row.default})", style = _STYLE_NOTE)
        #* A command's name bold; a flag's or an argument's as typed.
        command_style = _STYLE_BROKEN if row.broken else _STYLE_COMMAND
        name = Text(row.name, style = command_style) if commands else style_line(row.name)
        table.add_row(name, Text(row.wording, style = _STYLE_WORDING), about)
    return table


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


def usage_grid(usage: str, *, terminal: bool) -> "Table":
    """
    `usage:` and the line, in two columns: a line too long for the width wraps under itself, not under `usage:`. On a
    terminal, kremy's onion before it; never in a log or a pipe, where an emoji may be drawn as `?`.
    """
    from rich.table import Table
    from rich.text import Text
    line = Table.grid(padding = (0, 1))
    line.add_column(no_wrap = True)
    line.add_column(ratio = 1)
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


def get_help_display(
    spec: Node,
    *,
    program: str,
    version: bool = False,
    plugin_version: bool = False,
    ) -> HelpDisplay:
    """
    Word the help of what a line reached: a command, or for a class app the app or a group.

    A command's flags are grouped by owner, its own first (`Flags`), then each class's along its path, the innermost
    first (`deploy flags`, `Global flags`); the app's and a group's help list what can be typed next (`Commands`).

    Args:
        spec (Node): The command, the group or the app.
        program (str): The program's name as the user types it.
        version (bool): The app has a version: `--version` is listed with the flags typed anywhere.
        plugin_version (bool): The path is a plugin's, whose distribution has a version: `--version` is listed among
            its flags, printing the plugin's.
    """
    summary, description, sections = _docstring_parts(spec.doc)
    aliases = named_aliases(spec)
    own, groups = _flags_by_owner(spec)

    def rows(flags: Iterable[Flag]) -> tuple[HelpRow, ...]:
        return tuple(_flag_row(flag, aliases = aliases) for flag in flags)

    own_rows = rows(own)
    group_rows = [(heading, rows(flags)) for heading, flags in groups]
    if version:
        if spec.layers or isinstance(spec, AppSpec):
            found = next((index for index, (heading, _) in enumerate(group_rows) if heading == "Global flags"), None)
            if found is None:
                group_rows.append(("Global flags", (_VERSION_ROW,)))
            else:
                group_rows[found] = ("Global flags", (*group_rows[found][1], _VERSION_ROW))
        else:
            own_rows = (*own_rows, _VERSION_ROW)
    if plugin_version:
        own_rows = (*own_rows, _PLUGIN_VERSION_ROW)
    next_rows = _command_rows(spec)
    return HelpDisplay(
        usage = usage_line(spec, program, every_flag = True, aliases = aliases),
        usage_short = usage_line(spec, program, every_flag = False, aliases = aliases),
        summary = summary,
        description = description,
        positionals = tuple(_positional_row(positional, aliases = aliases) for positional in spec.positionals),
        flags = own_rows,
        sections = sections,
        commands = tuple(row for row in next_rows if not row.plugin),
        plugins = tuple(row for row in next_rows if row.plugin),
        flag_groups = tuple((heading, entries) for heading, entries in group_rows if entries),
        )


#* `--version`, when the app has one: kremy's, typed alone, anywhere.
_VERSION_ROW: Final = HelpRow(name = "--version", wording = "", default = "", required = False, doc = "Print the version.")


#* `--version` on a plugin's path, when its distribution has a version: kremy's, typed alone, anywhere on the path.
_PLUGIN_VERSION_ROW: Final = HelpRow(
    name = "--version",
    wording = "",
    default = "",
    required = False,
    doc = "Print the plugin's version.",
    )


def _flags_by_owner(spec: Node) -> tuple[tuple[Flag, ...], list[tuple[str, tuple[Flag, ...]]]]:
    """
    A path's flags split by owner: the command's own (a group's own for a group), then each class's along the path,
    the innermost first, as (heading, flags): `Global flags` for the app's, `deploy flags` for a group's.
    """
    if isinstance(spec, AppSpec):
        return (), [("Global flags", spec.flags)]
    if not spec.layers:
        return spec.flags, []                           # a function app: every flag is its own
    from ._classes import is_command_class
    app_class, inner = spec.layers[0].cls, spec.layers[-1].cls
    own_class = inner if isinstance(spec, GroupSpec) or is_command_class(inner) else None
    own = tuple(flag for flag in spec.flags if flag.of_class is None or flag.of_class is own_class)
    groups: list[tuple[str, tuple[Flag, ...]]] = []
    for layer in reversed(spec.layers):
        if layer.cls is own_class:
            continue
        #* By the name the user types (`ship flags` for name = "ship"), never a Python name: the group is the path's
        #* first word.
        heading = "Global flags" if layer.cls is app_class else f"{spec.command_sequence[0]} flags"
        groups.append((heading, layer.flags))
    return own, groups


def _command_rows(spec: Node) -> tuple[HelpRow, ...]:
    """What can be typed after the app or a group: each command and group, with its summary. None for a command."""
    if isinstance(spec, CommandSpec):
        return ()
    plugins = spec.plugins if isinstance(spec, AppSpec) else {}
    found: list[HelpRow] = []
    for name, entry in spec.commands.items():
        found.append(HelpRow(
            name = name,
            wording = "",
            default = "",
            required = False,
            doc = _docstring_parts(entry.doc)[0],
            plugin = plugins.get(name, ""),
            ))
    if isinstance(spec, AppSpec):
        #* A disabled plugin is listed too, with why: the user installed it and expects to see it.
        found.extend(
            HelpRow(
                #* With its package, which is what the user acts on (update, uninstall), and what tells it from a command of
                #* the same name.
                name = f"{plugin.name} ({plugin.distribution})" if plugin.distribution else plugin.name,
                wording = "",
                default = "",
                required = False,
                doc = "",
                plugin = plugin.distribution or plugin.name,    # any non-empty text: the row is in Plugins
                broken = plugin.reason,
                )
            for plugin in spec.broken
            )
    return tuple(found)


#* Named Annotated types the help can call by their name, as (name, the Annotated object), in the order looked up.
type Aliases = tuple[tuple[str, object], ...]


def named_aliases(spec: Node) -> Aliases:
    """
    The names an `Annotated` type of the command may go by (`PositiveInt`, an app's `Count = Annotated[int, ...]`):
    an `Annotated` object doesn't hold its name, so it is looked up in the command's own module first (and the
    modules of the classes along its path), then in `enforced.data_types`. A private name is never one.
    """
    target = spec.target
    scopes = [
        _module_names(target) if isinstance(target, type) else getattr(inspect.unwrap(target), "__globals__", {}),
        *(_module_names(layer.cls) for layer in spec.layers),
        vars(enforced.data_types),
        ]
    return tuple(
        (name, value)
        for scope in scopes
        for name, value in scope.items()
        if not name.startswith("_") and get_origin(value) is Annotated
        )


def _module_names(cls: type) -> dict[str, Any]:
    """The names of the module a class is defined in; none when it isn't in `sys.modules` (run by `runpy`, say)."""
    module = sys.modules.get(cls.__module__)
    return vars(module) if module is not None else {}


def usage_line(spec: Node, program: str, *, every_flag: bool, aliases: Aliases = ()) -> str:
    """
    The usage line after `usage: `: no dash means a value goes there, a dash is typed as shown, brackets are what can
    be left out (`mycli deploy run <tag: text> --token <text> [--loud] [--tag <text>]...`). The app or a group is
    followed by `<command>`.

    Args:
        spec (Node): The command, the group or the app.
        program (str): The program's name.
        every_flag (bool): List every flag, or the required ones and `[flags]`.
        aliases (Aliases): The names its `Annotated` types go by (`named_aliases`).
    """
    words = [program, *spec.command_sequence]
    if not isinstance(spec, CommandSpec):
        words.append("<command>")
    for positional in spec.positionals:
        wording = type_wording(positional.annotation, short = True, aliases = aliases)
        token = f"<{without_trailing_underscore(positional.name)}: {wording}>"
        if positional.variadic:
            words.append(f"[{token}...]")
        elif positional.default is REQUIRED:
            words.append(token)
        else:
            words.append(f"[{token}]")
    left_out = False
    for flag in spec.flags:
        if flag.default is not REQUIRED and not every_flag:
            left_out = True
            continue
        words.append(_flag_usage(flag, aliases = aliases))
    if left_out:
        words.append("[flags]")
    return " ".join(words)


def _flag_usage(flag: Flag, *, aliases: Aliases = ()) -> str:
    """A flag in the usage line: `[--loud]`, `--token <text>`, `[--times <int>]`, `[--tag <text>]...` for a list."""
    if flag.kind in ("switch", "count"):
        return f"[{flag.form}]"
    typed = f"{flag.form} <{type_wording(flag.annotation, short = True, aliases = aliases)}>"
    repeated = "..." if flag.kind in ("list", "dict") else ""
    return f"{typed}{repeated}" if flag.default is REQUIRED else f"[{typed}]{repeated}"


def _docstring_parts(doc: str) -> tuple[str, str, tuple[HelpSection, ...]]:
    """
    The help's parts of a docstring, all of it but `Args:`: the summary (its first paragraph), the description (the
    paragraphs up to the first section) and the sections, each empty when there is none.

    A section starts at a Google heading at the margin (`Returns:`; "Run it like this:" stays text) and runs to the
    next line at the margin; text at the margin after a section is a section with no title. A paragraph at the margin
    is joined into one line (rich wraps it); one with indented lines is kept as written.
    """
    head: list[str] = []
    parts: list[tuple[str, list[str]]] = []
    for line in doc.splitlines():
        heading = line.rstrip()[:-1] if line.rstrip().endswith(":") and indent_of(line) == 0 else ""
        if heading in _SECTION_HEADINGS:
            parts.append((heading, []))
        elif not parts:
            head.append(line)
        else:
            #* Back at the margin after a section: text of its own, shown in its place with no heading.
            if line.strip() and indent_of(line) == 0 and parts[-1][0]:
                parts.append(("", []))
            parts[-1][1].append(line)
    paragraphs = _paragraphs(head)
    sections: list[HelpSection] = []
    for title, lines in parts:
        if title in ARG_HEADINGS:
            continue                                        # its entries are the rows' docs
        verbatim = title in _VERBATIM_HEADINGS
        body = textwrap.dedent("\n".join(lines)).strip("\n")
        text = body.rstrip() if verbatim else "\n\n".join(_paragraphs(body.splitlines()))
        if text:
            sections.append(HelpSection(title = title, text = text, verbatim = verbatim))
    return (
        paragraphs[0] if paragraphs else "",
        "\n\n".join(paragraphs[1:]),
        tuple(sections),
        )


#* A space rich never wraps at, made a space again once a display is drawn: one cell, not whitespace (rich wraps at a
#* no-break space too), from Unicode's private use, never in a display's own text.
KEPT_SPACE: Final = ""
_STYLE_HEADING: Final = "bold magenta"
#* A docstring section's title (`Returns`, `Examples`): bold, quieter than the boxes' magenta titles.
_STYLE_SECTION: Final = "bold"
_STYLE_TYPED: Final = "bold cyan"
_STYLE_VALUE: Final = "green"
_STYLE_WORDING: Final = "yellow"
_STYLE_NOTE: Final = "dim"
_STYLE_BORDER: Final = "bold"
_STYLE_COMMAND: Final = "bold"
_STYLE_BROKEN: Final = "bold red"
#* A doctest's prompt: dim, quieter than what follows it (magenta is the headings').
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


#* Google style's section headings (a line at the margin ending in `:`); any other such line is text.
_SECTION_HEADINGS: Final = frozenset({
    *ARG_HEADINGS, "Attributes", "Example", "Examples", "Keyword Args", "Keyword Arguments", "Methods", "Note",
    "Notes", "Other Parameters", "Raises", "References", "Return", "Returns", "See Also", "Todo", "Warning",
    "Warnings", "Warns", "Yield", "Yields",
    })
#* Shown as written: a command line in an example must stay copyable.
_VERBATIM_HEADINGS: Final = frozenset({"Example", "Examples"})


def _paragraphs(lines: Iterable[str]) -> list[str]:
    """
    Lines split at blank ones into paragraphs: one whose lines are all at the margin joined into one line (rich
    wraps it), one with an indented line kept as written (a list, a code block).
    """
    paragraphs: list[list[str]] = [[]]
    for line in lines:
        if line.strip():
            paragraphs[-1].append(line.rstrip())
        elif paragraphs[-1]:
            paragraphs.append([])
    return [
        " ".join(part.strip() for part in paragraph) if all(indent_of(part) == 0 for part in paragraph)
        else "\n".join(paragraph)
        for paragraph in paragraphs if paragraph
        ]


def _positional_row(positional: Positional, *, aliases: Aliases = ()) -> HelpRow:
    """A positional's row: `<name>, --name` (`<name>` by place only, `<extra>...` for `*args`)."""
    shown = f"<{without_trailing_underscore(positional.name)}>" + ("..." if positional.variadic else "")
    return HelpRow(
        name = ", ".join((shown, *reversed(forms_of(positional)))) if positional.form else shown,
        wording = type_wording(positional.annotation, aliases = aliases),
        default = default_wording(positional.annotation, positional.default),
        required = positional.default is REQUIRED and not positional.variadic,
        doc = positional.doc,
        )


def _flag_row(flag: Flag, *, aliases: Aliases = ()) -> HelpRow:
    """A flag's row: its form (`--dry-run`), its wording (none for a switch, `repeatable ...` for a list)."""
    wording = "" if flag.kind in ("switch", "count") else type_wording(flag.annotation, aliases = aliases)
    return HelpRow(
        name = ", ".join(reversed(forms_of(flag))),
        wording = f"repeatable {wording}" if flag.kind in ("list", "dict") else wording,
        #* A switch is off until typed: its False says nothing. Any other False is a value (an unannotated one's).
        default = "" if flag.kind in ("switch", "count") else default_wording(flag.annotation, flag.default),
        required = flag.default is REQUIRED,
        doc = flag.doc,
        )


def type_wording(annotation: object, *, short: bool = False, aliases: Aliases = ()) -> str:
    """
    A type as the user meets it: kremy's table for the common ones (`text`, `a duration (30s, 5m, 1h30m)`), the
    values of a `Literal` or an `Enum` (`json | toml`), and for a type with a check its name and what is typed
    (`PositiveInt[int]`, `Email[text]`); any other class by its name, anything else `value`.

    Args:
        annotation (object): The annotation, or `UNANNOTATED`.
        short (bool): The usage line's form: one word where the table's is long (`duration`), values joined by `|`
            alone.
        aliases (Aliases): The names an `Annotated` type may go by (`named_aliases`).
    """
    def inner_wording(inner: object) -> str:
        return type_wording(inner, short = short, aliases = aliases)

    join = "|" if short else " | "
    if annotation is UNANNOTATED or annotation is Any:
        return "text"
    if isinstance(annotation, TypeAliasType):
        value = annotation.__value__
        if get_origin(value) is Annotated:
            return f"{annotation.__name__}[{inner_wording(get_args(value)[0])}]"
        return inner_wording(value)
    origin = get_origin(annotation)
    if origin is Annotated:
        if (words := next((item for item in get_args(annotation)[1:] if isinstance(item, Words)), None)) is not None:
            return words[0 if short else 1]                     # its own wording, written in its metadata
        #* By identity first: the alias the app wrote; an equal one (the same type and checks) after.
        name = next((name for name, value in aliases if value is annotation), None)
        name = name or next((name for name, value in aliases if value == annotation), None)
        inner = inner_wording(get_args(annotation)[0])
        return f"{name}[{inner}]" if name else inner
    if origin in (Union, UnionType):
        words = [inner_wording(member) for member in get_args(annotation) if member is not type(None)]
        return join.join(dict.fromkeys(words))                   # once each, in order
    if origin is Literal:
        return join.join(str(value) for value in get_args(annotation))
    if origin is dict or annotation is dict:
        #* A dict flag is typed as pairs: KEY=VALUE for text, else the value's own wording (KEY=int).
        value = inner_wording(dict_types(annotation)[1])
        return f"KEY={'VALUE' if value == 'text' else value}"
    if origin in _COLLECTIONS:
        items = get_args(annotation)
        return inner_wording(items[0] if items else str)
    if isinstance(annotation, type) and annotation in _COLLECTIONS:
        return "text"                                           # a bare one: its items are text
    if annotation in _TYPE_WORDS:
        return _TYPE_WORDS[annotation][0 if short else 1]
    if isinstance(annotation, type):
        return _class_wording(annotation, short = short, inner_wording = inner_wording)
    #* Something that is no class (a generic alias kremy doesn't know): never its repr.
    return "value"


def _class_wording(cls: type, *, short: bool, inner_wording: Callable[[object], str]) -> str:
    """A class the table doesn't word: an `Enum`'s values, a secret, a `TypeModel` or a `Transform` by what is typed."""
    if isinstance(cls, EnumType):
        return ("|" if short else " | ").join(value_wording_maker(member) for member in cls)
    if is_secret(cls):
        return _TYPE_WORDS[SecretStr][0 if short else 1]
    if (words := words_of(cls)) is not None:
        return words[0 if short else 1]                         # its own wording (`Worded`)
    if is_type_model(cls):
        base = typemodel_base(cls)
        return f"{cls.__name__}[{inner_wording(base)}]" if base is not None else cls.__name__
    if is_transform(cls):
        taken = transform_input(cls)
        return f"{cls.__name__}[{inner_wording(taken)}]" if taken is not None else cls.__name__
    return cls.__name__


#* The collections a flag gathers into: worded by their items.
_COLLECTIONS: Final[tuple[type, ...]] = (list, set, frozenset, tuple)
#* kremy's table of types as the user meets them: (the usage line's, the rows').
_TYPE_WORDS: Final[dict[object, tuple[str, str]]] = {
    str: ("text", "text"),
    int: ("int", "int"),
    float: ("number", "number"),
    bool: ("True|False|yes|no", "True | False | yes | no"),       # both ways it is typed
    Path: ("path", "a path"),
    Port: ("port", "a port (1-65535)"),
    timedelta: ("duration", "a duration (30s, 5m, 1h30m)"),
    date: ("date", "a date (2026-10-17)"),
    datetime: ("datetime", "a date and time (2026-10-17T09:30)"),
    SecretStr: ("secret", "secret text"),
    }


def default_wording(annotation: object, default: object) -> str:
    """
    A default as the user would type it (`5m`, never `timedelta(seconds=300)`), or empty when there is nothing to
    show (no default, `None`, a secret).
    """
    if is_secret(annotation) or isinstance(default, SecretStr):
        return ""
    return value_wording_maker(default)
