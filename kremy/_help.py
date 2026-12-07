"""
The help of a command: what can be typed, and nothing about how the app is written.

`get_help_display` reads a `CommandSpec` into a `HelpDisplay`, every part already worded as the user meets it (the
usage line, the description, a row per positional and per flag, the docstring's sections). The display holds text,
not the spec: tests assert on its fields without rendering it, and `render()` only lays it out. rich is imported in
`render()`, never before, so a command that runs never loads it (`PLAN_cli.md`, "Dependencies").
`PLAN_function_app.md`, M5; `PLAN_cli.md`, "The help message", "Displays".
"""
from ._bind import _is_secret
from ._spec import ARG_HEADINGS, REQUIRED, UNANNOTATED, AppSpec, CommandSpec, Flag, GroupSpec, Node, Positional, _indent
from typing import (
    Annotated,
    Any,
    Final,
    Literal,
    TypeAliasType,
    Union,
    get_args,
    get_origin,
    )
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from datetime import date, datetime, timedelta
from enum import Enum
from pathlib import Path
from types import UnionType
from enforced import Transform, TypeModel, dispatch
from enforced.data_types import Port, SecretStr
import enforced.data_types
import inspect
import re
import sys
import textwrap

if TYPE_CHECKING:
    from io import StringIO
    from rich.console import Console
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
    One positional or flag of the help, worded as the user meets it.

    Args:
        name (str): As it is typed: `<name>, --name` for a positional that can be typed by name, `<name>` for one
            by place only (`<extra>...` for `*args`), the flag's form for a flag (`--times`, `-v`).
        wording (str): Its type as the user meets it (`int`, `text`, `a port (1-65535)`, `json | toml | yaml`,
            `repeatable int`); empty for a switch, which takes no value.
        default (str): Its default as it would be typed (`1`, `5m`); empty when there is nothing to show: a required
            one, `None`, a switch (always off until typed), an empty text or list, a `SecretStr`.
        required (bool): It must be typed: a positional with no default, a keyword-only parameter with no default.
        doc (str): Its entry in the docstring's `Args:` section, or empty.
        plugin (str): For a command or group that is a plugin, its distribution (`mycli_cache`; such a row is in
            the `Plugins` table, `HelpDisplay.plugins`); empty otherwise. Not shown for now.
    """
    name: str
    wording: str
    default: str
    required: bool
    doc: str
    plugin: str = ""


@dataclass(frozen = True, slots = True)
class HelpSection:
    """
    A section of the docstring other than `Args:` (whose entries are the rows' docs), shown under its heading.

    Args:
        title (str): The heading as written, without its `:` (`Examples`, `Note`); empty for text at the margin
            after a section, shown in its place with no heading.
        text (str): Its text, its own indent removed.
        verbatim (bool): Shown exactly as written, never rewrapped: an example (`Example:`, `Examples:`), so a
            command line in it stays copyable.
    """
    title: str
    text: str
    verbatim: bool


@dataclass(frozen = True, slots = True)
class HelpDisplay:
    """
    The help of a command, shown on `--help` or `-h` anywhere before `--`, to stdout, exit 0.

    Every field is text already worded: nothing here is a Python object, so nothing Python can leak into the help
    (a `repr`, a class path, a module, a file name; `PLAN_cli.md`, "What the help never shows").

    Args:
        usage (str): The usage line after `usage: `, every flag in it: `mycli <name: text> [<times: int>] [--loud]`.
        usage_short (str): The same with the optional flags as `[flags]`, for a terminal too narrow for `usage`
            (the owner, 2026-11-29: the width decides). The same as `usage` when there is no optional flag.
        summary (str): The docstring's first paragraph, or empty.
        description (str): The docstring's other paragraphs before its first section, or empty.
        positionals (tuple[HelpRow, ...]): In the order they are typed.
        flags (tuple[HelpRow, ...]): The command's own flags (or a group's), in the order they are declared.
        sections (tuple[HelpSection, ...]): Every other part of the docstring, in its order, `Args:` left out.
        commands (tuple[HelpRow, ...]): For the app or a group, what can be typed next: each command and group, its
            name and its summary (`Commands`), the plugins' left out.
        plugins (tuple[HelpRow, ...]): For the app, the commands and groups its plugins add, in a table of their own
            after `Commands` (`Plugins`; the owner, 2026-12-07: it replaces a `{plugin}` mark on each row).
        flag_groups (tuple[tuple[str, tuple[HelpRow, ...]], ...]): For a class app, the flags of the classes along the
            path after the command's own, the innermost first, each under its heading (`deploy flags`, `Global
            flags`; PLAN_classes.md, question 6).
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

    def render(self, /, *, width: int | None = None, colour: bool | None = None) -> str:
        """
        The help as text to print, laid out by rich: the usage line (`usage` if it fits the width, else
        `usage_short`), the summary and description, a table of the positionals (`Arguments`) and one of the flags
        (name, wording, doc, then the default or `required`), each in a box on a terminal and under a plain heading
        anywhere else, then the sections. rich is imported here.

        Args:
            width (int | None): The width to lay out at; `None` for the terminal's when stdout is one, else `COLUMNS`
                if it is set, else 80 (the owner, 2026-11-29: a log is the same whatever window it was started
                from; rich would read the width from stdin or stderr too).
            colour (bool | None): `None` for rich's choice for stdout (a terminal or not, `NO_COLOR`,
                `FORCE_COLOR`); `False` for plain text (the tests); `True` to force it. The boxes go with it: drawn
                for a terminal (`True`, or `None` on one), never for plain text.

        Returns:
            str: The help, ending in a newline, ready for `print(..., end = "")`.
        """
        #* rich only here: a command that runs never pays for it (PLAN_cli.md, "Dependencies").
        from rich.box import ROUNDED
        from rich.padding import Padding
        from rich.panel import Panel
        from rich.table import Table
        from rich.text import Text

        console, terminal, buffer = _drawing_console(width, colour, stderr = False)
        styled = _styled

        def rows(entries: tuple[HelpRow, ...], /) -> Table:
            table = Table.grid(padding = (0, 2))
            table.add_column(no_wrap = True)
            table.add_column(no_wrap = True)
            table.add_column(ratio = 1)
            for row in entries:
                about = Text(row.doc)
                if row.required:
                    about.append((" " if row.doc else "") + "(required)", style = _STYLE_NOTE)
                elif row.default:
                    about.append((" " if row.doc else "") + f"(default:{_KEEP}{row.default})", style = _STYLE_NOTE)
                #* A command's name bold (the owner, 2026-12-06); a flag's or an argument's as typed.
                commands = entries is self.commands or entries is self.plugins
                name = Text(row.name, style = _STYLE_COMMAND) if commands else styled(row.name)
                table.add_row(name, Text(row.wording, style = _STYLE_WORDING), about)
            return table

        #* The width decides (the owner, 2026-11-29): every flag on the line while it fits, else [flags].
        usage = self.usage if len(f"usage: {self.usage}") <= console.width else self.usage_short
        console.print(_usage_grid(usage))
        for paragraph in (self.summary, self.description):
            if paragraph:
                console.print()
                console.print(Text(paragraph))
        tables = (
            ("Arguments", self.positionals),
            ("Commands", self.commands),
            ("Plugins", self.plugins),
            ("Flags", self.flags),
            *self.flag_groups,
            )
        for heading, entries in tables:
            if not entries:
                continue
            console.print()
            if terminal:
                #* Boxed on a terminal only (the owner, 2026-11-29): in a log, a pipe or a pasted help, the box's
                #* characters are noise, so there the heading stands alone, as colour is off there too.
                console.print(
                    Panel(
                        rows(entries),
                        title = Text(heading, style = _STYLE_HEADING),
                        title_align = "left",
                        box = ROUNDED,
                        border_style = _STYLE_BORDER,
                        padding = (0, 1),
                        )
                    )
            else:
                console.print(Text(heading, style = _STYLE_HEADING))
                console.print(Padding(rows(entries), (0, 0, 0, 2)))
        for section in self.sections:
            console.print()
            if section.title:
                console.print(Text(section.title, style = _STYLE_HEADING))
            indent = "  " if section.title else ""
            if section.verbatim:
                #* Never wrapped nor cut, however narrow: a command line in an example stays copyable.
                for text_line in _example_lines(section.text, coloured = console.color_system is not None):
                    console.print(Text(indent) + text_line, soft_wrap = True)
            else:
                console.print(Padding(Text(section.text), (0, 0, 0, len(indent))))
        return _drawn(buffer)


def _drawing_console(width: int | None, colour: bool | None, /, *, stderr: bool) -> "tuple[Console, bool, StringIO]":
    """
    A rich console drawing into a buffer, as the stream a display is written to would show it: its colour (rich's
    reading of it: a terminal or not, `NO_COLOR`, `FORCE_COLOR`) and its width (the terminal's when it is one, else
    `COLUMNS` if set, else 80: a log is the same whatever window it was started from; the owner, 2026-11-29). Shared
    by every display: the help reads stdout, the error displays stderr.

    Args:
        width (int | None): The width; `None` for the stream's.
        colour (bool | None): `None` for the stream's; `False` plain; `True` forced.
        stderr (bool): The display is written to stderr, not stdout.

    Returns:
        tuple[Console, bool, StringIO]: The console, whether it draws for a terminal (the boxes go with it), and the
            buffer it writes into (`_drawn` reads it).
    """
    from io import StringIO
    import os
    from rich.console import Console

    probe = Console(stderr = stderr) if width is None or colour is None else None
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


def _styled(text: str, /) -> "Text":
    """
    A line of what can be typed, styled: a flag (typed as shown) in one style, a value to put in its place (`<...>`)
    in another. A `<...>` is never split by a wrap (its spaces kept as `_KEEP` until `_drawn`).

    Args:
        text (str): A usage line, a row's name, a fix line.
    """
    from rich.text import Text

    result = Text(re.sub(r"<[^>]*>", lambda match: match.group().replace(" ", _KEEP), text))
    result.highlight_regex(r"<[^>]*>", _STYLE_VALUE)
    result.highlight_regex(r"(?<![\w<-])--?[A-Za-z][\w-]*", _STYLE_TYPED)
    return result


def _usage_grid(usage: str, /) -> "Table":
    """
    `usage:` and the line, in two columns: a line too long for the width wraps under itself, not under `usage:`.

    Args:
        usage (str): The usage line after `usage: `.
    """
    from rich.table import Table
    from rich.text import Text

    line = Table.grid(padding = (0, 1))
    line.add_column(no_wrap = True)
    line.add_column(ratio = 1)
    line.add_row(Text("usage:", style = _STYLE_HEADING), _styled(usage))
    return line


def _drawn(buffer: "StringIO", /) -> str:
    """
    What a display drew, as text to print: no line ends in spaces (a table pads its cells), the kept spaces are
    spaces again, a newline at the end of each line.

    Args:
        buffer (StringIO): The buffer `_drawing_console` gave.
    """
    return "".join(line.rstrip(" ").replace(_KEEP, " ") + "\n" for line in buffer.getvalue().splitlines())


def get_help_display(spec: Node, /, *, program: str, version: bool = False) -> HelpDisplay:
    """
    Word the help of what a line reached: a command, or for a class app the app or a group.

    A command's flags are grouped by owner, its own first (`Flags`), then each class's along its path, the innermost
    first (`deploy flags`, `Global flags`); the app's and a group's help list what can be typed next (`Commands`).

    Args:
        spec (Node): The command, the group or the app, as `Main` built it.
        program (str): The program's name as the user types it (`program_name()`, or the function's name when `sys`
            can't tell).
        version (bool): The app has a version: `--version` is listed with the flags typed anywhere (a function
            app's `Flags`, a class app's `Global flags`).

    Returns:
        HelpDisplay: The help, every part worded.
    """
    summary, description, sections = _docstring_parts(spec.doc)
    aliases = _named_aliases(spec)
    own, groups = _flags_by_owner(spec)

    def rows(flags: Iterable[Flag], /) -> tuple[HelpRow, ...]:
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
    next_rows = _command_rows(spec)
    return HelpDisplay(
        usage = _usage_line(spec, program, every_flag = True, aliases = aliases),
        usage_short = _usage_line(spec, program, every_flag = False, aliases = aliases),
        summary = summary,
        description = description,
        positionals = tuple(_positional_row(positional, aliases = aliases) for positional in spec.positionals),
        flags = own_rows,
        sections = sections,
        commands = tuple(row for row in next_rows if not row.plugin),
        plugins = tuple(row for row in next_rows if row.plugin),
        flag_groups = tuple((heading, entries) for heading, entries in group_rows if entries),
        )


#* `--version`, when the app has one (`Main(..., version = ...)`): kremy's, typed alone, anywhere.
_VERSION_ROW: Final = HelpRow(name = "--version", wording = "", default = "", required = False, doc = "Print the version.")


def _flags_by_owner(spec: Node, /) -> tuple[tuple[Flag, ...], list[tuple[str, tuple[Flag, ...]]]]:
    """
    A path's flags split by owner (`PLAN_classes.md`, question 6): the command's own (its parameters, a command
    class's attributes; a group's own for a group), then each class's along the path, the innermost first, under its
    heading: `Global flags` for the app's, `deploy flags` for a group's (its name as typed).

    Args:
        spec (Node): The command, the group or the app.

    Returns:
        tuple: The own flags, and the other groups as (heading, flags).
    """
    if isinstance(spec, AppSpec):
        return (), [("Global flags", spec.flags)]
    if not spec.layers:
        return spec.flags, []                           # a function app: every flag is its own
    from ._classes import Command
    app_class, inner = spec.layers[0].cls, spec.layers[-1].cls
    own_class = inner if isinstance(spec, GroupSpec) or issubclass(inner, Command) else None
    own = tuple(flag for flag in spec.flags if flag.of_class is None or flag.of_class is own_class)
    groups: list[tuple[str, tuple[Flag, ...]]] = []
    for layer in reversed(spec.layers):
        if layer.cls is own_class:
            continue
        #* By the name the user types (`deploy flags`, `ship flags` for name = "ship"), never a Python name: the group
        #* is the first word of the path.
        heading = "Global flags" if layer.cls is app_class else f"{spec.command_sequence[0]} flags"
        groups.append((heading, layer.flags))
    return own, groups


def _command_rows(spec: Node, /) -> tuple[HelpRow, ...]:
    """
    What can be typed after the app or a group: each command and group by name, with its docstring's summary; a
    plugin's with its distribution (`HelpRow.plugin`), which puts it in the `Plugins` table. None for a command.

    Args:
        spec (Node): The app, a group, or a command.
    """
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
    return tuple(found)


#* Named Annotated types the help can call by their name, as (name, the Annotated object), in the order looked up.
type Aliases = tuple[tuple[str, object], ...]


def _named_aliases(spec: Node, /) -> Aliases:
    """
    The names an `Annotated` type of the command may go by (`PositiveInt`, an app's own `Count = Annotated[int,
    Check(...)]`): an `Annotated` object doesn't hold the name it was given, so it is looked up where it can be
    named, the command's own module first (an alias it defines or imports, under the name it uses), then
    `enforced.data_types`. A private name is never one.

    Args:
        spec (Node): The command (for a class app, the modules of the classes along its path too), the group or the
            app.

    Returns:
        Aliases: Every public name bound to an `Annotated` object there.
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


def _module_names(cls: type, /) -> dict[str, Any]:
    """The names of the module a class is defined in; none when it isn't in `sys.modules` (run by `runpy`, say)."""
    module = sys.modules.get(cls.__module__)
    return vars(module) if module is not None else {}


def _usage_line(spec: Node, program: str, /, *, every_flag: bool, aliases: Aliases = ()) -> str:
    """
    The usage line after `usage: `, in kremy's own form (the owner, 2026-11-29): no dash means a value goes there,
    a dash is typed as shown, brackets are what can be left out.

    A positional keeps its place: `<name: text>`, `[<times: int>]`, `[<extra: text>...]`. A flag as typed:
    `--token <text>`, `[--times <int>]`, `[--loud]`, `[--tag <text>]...`. With `every_flag` False, only the
    required flags are listed, and `[flags]` stands for the others. For a class app, the path follows the program
    (`mycli deploy run <tag: text> ...`); the app or a group is followed by `<command>`, then the flags of its path.

    Args:
        spec (Node): The command, the group or the app.
        program (str): The program's name.
        every_flag (bool): List every flag, or the required ones and `[flags]`.
        aliases (Aliases): The names its `Annotated` types go by (`_named_aliases`).

    Returns:
        str: The usage line.
    """
    words = [program, *spec.command_sequence]
    if not isinstance(spec, CommandSpec):
        words.append("<command>")
    for positional in spec.positionals:
        wording = _generate_type_repr(positional.annotation, short = True, aliases = aliases)
        token = f"<{_shown_name(positional.name)}: {wording}>"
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


def _flag_usage(flag: Flag, /, *, aliases: Aliases = ()) -> str:
    """
    A flag in the usage line, as typed: `[--loud]`, `--token <text>`, `[--times <int>]`, `[--tag <text>]...` (a list
    is repeated), `--tag <text>...` for a required list.

    Args:
        flag (Flag): From the spec.
        aliases (Aliases): The names its `Annotated` types go by.
    """
    if flag.kind == "switch":
        return f"[{flag.form}]"
    typed = f"{flag.form} <{_generate_type_repr(flag.annotation, short = True, aliases = aliases)}>"
    repeated = "..." if flag.kind == "list" else ""
    return f"{typed}{repeated}" if flag.default is REQUIRED else f"[{typed}]{repeated}"


def _shown_name(name: str, /) -> str:
    """A parameter's name as the help shows it: one trailing `_` dropped, as in its form (`from_` is `from`)."""
    return name[:-1] if name.endswith("_") and len(name) > 1 else name


def _docstring_parts(doc: str, /) -> tuple[str, str, tuple[HelpSection, ...]]:
    """
    The help's parts of a docstring: all of it but `Args:` (the owner, 2026-11-29).

    The first paragraph is the summary; the paragraphs after it, up to the first section, the description. A section
    starts at a known Google heading at the margin (`Returns:`, `Example:`, ...: "Run it like this:" stays text) and
    runs to the next line at the margin; text at the margin after a section is a section with no title. A paragraph
    at the margin is joined into one line (rich wraps it to the width); one with indented lines is kept as written.

    Args:
        doc (str): A cleaned docstring (`CommandSpec.doc`), or empty.

    Returns:
        tuple[str, str, tuple[HelpSection, ...]]: The summary, the description, the sections; each empty when
            there is none.
    """
    head: list[str] = []
    parts: list[tuple[str, list[str]]] = []
    for line in doc.splitlines():
        heading = line.rstrip()[:-1] if line.rstrip().endswith(":") and _indent(line) == 0 else ""
        if heading in _SECTION_HEADINGS:
            parts.append((heading, []))
        elif not parts:
            head.append(line)
        else:
            #* Back at the margin after a section: text of its own, shown in its place with no heading.
            if line.strip() and _indent(line) == 0 and parts[-1][0]:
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


#* A space rich never wraps at, turned back into a space once the help is drawn: a character of one cell that isn't
#* whitespace (rich wraps at a no-break space too), from Unicode's private use, never in a help's own text.
_KEEP: Final = "\ue000"
_STYLE_HEADING: Final = "bold magenta"
_STYLE_TYPED: Final = "bold cyan"
_STYLE_VALUE: Final = "green"
_STYLE_WORDING: Final = "yellow"
_STYLE_NOTE: Final = "dim"
_STYLE_BORDER: Final = "bold"
_STYLE_COMMAND: Final = "bold"
#* A doctest's prompt: dim, quieter than what follows it; magenta is the headings' (the owner, 2026-12-06).
_STYLE_PROMPT: Final = "dim"
#* A doctest prompt: >>> or ..., alone or followed by a space and code (">>>x" is text).
_PROMPT: Final = re.compile(r"(\s*)(>>>|\.\.\.)(?: (.*))?")


def _example_lines(text: str, /, *, coloured: bool) -> "list[Text]":     # quoted: 3.13 reads it at once, and rich waits
    """
    An example's lines, as written, with Python's prompts dim and the code after them highlighted as Python
    (the owner, 2026-11-29); any other line as it is. Only the colour changes: the text is the same, so it stays
    copyable. `...` is a prompt only after a prompt (`>>>` or `...`): in a doctest's output it stands for "anything".

    Args:
        text (str): The example section's text.
        coloured (bool): Colour is on; off, no line is highlighted (nor is pygments imported).

    Returns:
        list[Text]: One rich `Text` per line.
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


def _paragraphs(lines: Iterable[str], /) -> list[str]:
    """
    Lines split at blank ones into paragraphs: one whose lines are all at the margin joined into one line (rich
    wraps it), one with an indented line kept as written (a list, a code block).

    Args:
        lines (Iterable[str]): Lines at their own margin.
    """
    paragraphs: list[list[str]] = [[]]
    for line in lines:
        if line.strip():
            paragraphs[-1].append(line.rstrip())
        elif paragraphs[-1]:
            paragraphs.append([])
    return [
        " ".join(part.strip() for part in paragraph) if all(_indent(part) == 0 for part in paragraph)
        else "\n".join(paragraph)
        for paragraph in paragraphs if paragraph
        ]


def _positional_row(positional: Positional, /, *, aliases: Aliases = ()) -> HelpRow:
    """
    A positional's row: `<name>, --name` (or `<name>` by place only, `<extra>...` for `*args`), its wording, its
    default, its doc.

    Args:
        positional (Positional): From the spec.
        aliases (Aliases): The names its `Annotated` types go by.

    Returns:
        HelpRow: The row.
    """
    shown = f"<{_shown_name(positional.name)}>" + ("..." if positional.variadic else "")
    return HelpRow(
        name = f"{shown}, {positional.form}" if positional.form else shown,
        wording = _generate_type_repr(positional.annotation, aliases = aliases),
        default = _default_type_repr(positional.annotation, positional.default),
        required = positional.default is REQUIRED and not positional.variadic,
        doc = positional.doc,
        )


def _flag_row(flag: Flag, /, *, aliases: Aliases = ()) -> HelpRow:
    """
    A flag's row: its form (`--dry-run`; the `--dry_run` spelling is accepted, not shown), its wording (empty for a
    switch, `repeatable ...` for a list), its default, its doc.

    Args:
        flag (Flag): From the spec.
        aliases (Aliases): The names its `Annotated` types go by.

    Returns:
        HelpRow: The row.
    """
    wording = "" if flag.kind == "switch" else _generate_type_repr(flag.annotation, aliases = aliases)
    return HelpRow(
        name = flag.form,
        wording = f"repeatable {wording}" if flag.kind == "list" else wording,
        #* A switch is off until typed: its False says nothing. Any other False is a value (an unannotated one's).
        default = "" if flag.kind == "switch" else _default_type_repr(flag.annotation, flag.default),
        required = flag.default is REQUIRED,
        doc = flag.doc,
        )


def _generate_type_repr(annotation: object, /, *, short: bool = False, aliases: Aliases = ()) -> str:
    """
    The wording for a type, as the user sees it.

    Type Table:
        * `str` and no annotation -> `text`
        * `int` -> `int`
        * `float` -> `any number`
        * `bool` -> `True | False | yes | no`
        * `Path` -> `a path`
        * `timedelta` -> `a duration (30s, 5m, 1h30m)`,
        * `date` -> `a date (2026-10-17)`,
        * `enforced.data_types.SecretStr` -> `any text`
        * `enforced.data_types.Port` -> `a port (1-65535)`
        * `Literal`'s or an `Enum`'s values listed (`json | toml | yaml`)

    **The real type is shown**: a type with a check, by its name and what it is typed as. A
    named `Annotated` (`PositiveInt`, an app's `type Count = Annotated[int, ...]` or `Count = Annotated[...]`) is
    `PositiveInt[int]`; an `Annotated` with no name is its type (`Annotated[str, "a note"]` is `text`). A `TypeModel`
    the table doesn't word, enforced's or the app's own, is `Email[text]`, by the builtin it is made from; a
    `Transform` is `Seconds[int]`, by what it takes. Any other class: its name, never its module.

    Args:
        annotation (object): The parameter's annotation, or `UNANNOTATED`.
        short (bool): The usage line's form: one word where the table's is long (`port`, `duration`), values
            joined with `|` alone (`json|toml`).
        aliases (Aliases): The names an `Annotated` type may go by (`_named_aliases`).

    Returns:
        str: The human-readable representation of the type.
            Will return `value` for any type kremy doesn't have a specific wording for that is not a class.
    """

    def format_annotation(inner: object, /) -> str:
        return _generate_type_repr(inner, short = short, aliases = aliases)

    #* Handle unannotated and Any types first. Handle aliases as well.
    join = "|" if short else " | "
    if annotation is UNANNOTATED or annotation is Any:
        return "text"
    if isinstance(annotation, TypeAliasType):
        value = annotation.__value__
        if get_origin(value) is Annotated:
            return f"{annotation.__name__}[{format_annotation(get_args(value)[0])}]"
        return format_annotation(value)

    #* Handle generic aliases and special typing constructs.
    origin = get_origin(annotation)
    if origin is Annotated:
        #* By identity first: the alias the app wrote; an equal one (the same type and checks) after.
        name = next((name for name, value in aliases if value is annotation), None)
        name = name or next((name for name, value in aliases if value == annotation), None)
        inner = format_annotation(get_args(annotation)[0])
        return f"{name}[{inner}]" if name else inner
    if origin in (Union, UnionType):
        words = [format_annotation(member) for member in get_args(annotation) if member is not type(None)]
        return join.join(dict.fromkeys(words))                   # once each, in order
    if origin is Literal:
        return join.join(str(value) for value in get_args(annotation))
    if origin in (list, set, frozenset, tuple):
        items = get_args(annotation)
        return format_annotation(items[0] if items else str)
    if annotation in (list, set, frozenset, tuple):
        return "text"
    if annotation in _TYPE_WORDS:
        return _TYPE_WORDS[annotation][0 if short else 1]
    if isinstance(annotation, type):
        if issubclass(annotation, Enum):
            return join.join(_default_wording_strategy(member) for member in annotation)
        if issubclass(annotation, SecretStr):
            return _TYPE_WORDS[SecretStr][0 if short else 1]
        if issubclass(annotation, _TYPE_MODEL):
            base = _typemodel_base(annotation)
            return f"{annotation.__name__}[{format_annotation(base)}]" if base is not None else annotation.__name__
        if issubclass(annotation, Transform):
            taken = _transform_input(annotation)
            return f"{annotation.__name__}[{format_annotation(taken)}]" if taken is not None else annotation.__name__
        return annotation.__name__

    #* Something that is no class (a generic alias kremy doesn't know): never its repr.
    return "value"


#* TypeModel as a class to test against: a type checker reads enforced's name as the model's type variable.
_TYPE_MODEL: Final[type] = TypeModel  # type: ignore[assignment]


def _typemodel_base(model: type, /) -> type | None:
    """
    The builtin a `TypeModel` is made from, what the user types (`str` for `Email` and for a subclass of it, `int`
    for `Port`): the first class of its MRO that is no `TypeModel` and no part of `typing`'s machinery.

    Args:
        model (type): A `TypeModel` subclass.
    """
    return next(
        (
            base for base in model.__mro__
            if not issubclass(base, _TYPE_MODEL) and base.__module__ != "typing" and base is not object
            ),
        None,
        )


def _transform_input(transform: type, /) -> object | None:
    """
    What a `Transform[In, Out]` takes, what the user types (`int` for `Seconds(Transform[int, int])`), from the first
    class of its MRO that names `Transform[...]` as a base.

    Args:
        transform (type): A `Transform` subclass.
    """
    for klass in transform.__mro__:
        for base in getattr(klass, "__orig_bases__", ()):
            if get_origin(base) is Transform and get_args(base):
                return get_args(base)[0]
    return None


#* kremy's table of types as the user meets them (the owner, 2026-11-29): (the usage line's, the rows').
_TYPE_WORDS: Final[dict[object, tuple[str, str]]] = {
    str: ("text", "text"),
    int: ("int", "int"),
    float: ("number", "number"),
    bool: ("True|False|yes|no", "True | False | yes | no"),       # the owner, 2026-11-29: both ways it is typed
    Path: ("path", "a path"),
    Port: ("port", "a port (1-65535)"),
    timedelta: ("duration", "a duration (30s, 5m, 1h30m)"),
    date: ("date", "a date (2026-10-17)"),
    datetime: ("datetime", "a date and time (2026-10-17T09:30)"),
    SecretStr: ("secret", "secret text"),
    }


def _default_type_repr(annotation: object, default: object, /) -> str:
    """
    A default as it would be typed: `str()` for the common types (`1`, `0.5`, `eu`), an `Enum` member's value, a
    duration in the form the parser takes (`5m`, `1h30m`, never `datetime.timedelta(seconds=300)`), a date in ISO
    form, a list's items joined with `, `; empty for `REQUIRED`, `None`, the empty text or list, anything
    holding a `SecretStr`, and an object with no `__str__` of its own (its `repr` would leak).

    Args:
        annotation (object): The parameter's annotation (a secret's default is never shown).
        default (object): Its default, or `REQUIRED`.

    Returns:
        str: The default as typed, or empty.
    """
    if _is_secret(annotation) or isinstance(default, SecretStr):  # secrets are never shown
        return ""
    else:
        return _default_wording_strategy(default)


@dispatch
def _default_wording_strategy(default: Any) -> str:     # Base case
    """
    A default as it would be typed, by its type: one version per type, chosen by `enforced.dispatch`.

    The versions registered below write a default by its base type's own writer, since a subclass's `str()` may be
    its repr (a `TypeModel`'s: `Port(8080)`): `str` and `int` and `float` as their builtins do, a `bool` as
    `True` / `False`, an `Enum` by its value as typed (what enforced reads), a duration as enforced reads one
    (`1m30s`), a date or a datetime in ISO form, `bytes` as their UTF-8 text, a `Path` with `/`, a list, tuple or
    set by its items joined with `, ` (a set's sorted). dispatch matches strictly, by enforced's rules: a `bool` is
    no `int` and a `datetime` no `date`, so each is named where it is meant.

    This one, the base, takes whatever no version above fits: its `str()`, or nothing for an object with no
    `__str__` of its own, whose `str()` would be its repr (a dataclass's too): nothing is better than a Python object
    in the help. `REQUIRED`, `None`, the empty text and secrets never reach here (`_default_wording`).

    Args:
        default (Any): The parameter's default.

    Returns:
        str: The default as typed, or empty.
    """
    if type(default).__str__ is object.__str__ \
        or default is REQUIRED \
        or default is None \
        or default == "":
        return ""
    else:
        return str(default)

@_default_wording_strategy.register
def _(default: str) -> str:
    return str.__str__(default)

@_default_wording_strategy.register
def _(default: int) -> str:
    return int.__repr__(default)

@_default_wording_strategy.register
def _(default: float) -> str:
    return float.__repr__(default)

@_default_wording_strategy.register
def _(default: bool) -> str:
    return str(default)

@_default_wording_strategy.register
def _(default: Enum) -> str:
    #* Its value as typed (enforced 0.2.2 reads a member from that text, whatever the value's type): 1m30s, never 0:01:30.
    return _default_wording_strategy(default.value)

@_default_wording_strategy.register
def _(default: bytes) -> str:
    #* enforced reads text as UTF-8 bytes, so they are shown as that text: ab, never b'ab'.
    return default.decode("utf-8", errors = "backslashreplace")

@_default_wording_strategy.register
def _(default: timedelta) -> str:
    return _duration_wording(default)

@_default_wording_strategy.register
def _(default: date | datetime) -> str:
    #* Both named: to enforced a datetime is no date (strict, as a bool is no int), so date alone would miss it.
    return default.isoformat()

@_default_wording_strategy.register
def _(default: Path) -> str:
    return default.as_posix()

@_default_wording_strategy.register
def _(default: list | tuple | set | frozenset) -> str:
    items = sorted(default, key = str) if isinstance(default, (set, frozenset)) else list(default)
    return ", ".join(word for item in items if (word := _default_type_repr(Any, item)))


def _duration_wording(duration: timedelta, /) -> str:
    """
    A duration as enforced reads one: `1d2h30m`, `90s` is `1m30s`, `1.5s`, `0s`; a negative one with its `-`.

    Args:
        duration (timedelta): The default.
    """
    sign = "-" if duration < timedelta(0) else ""
    duration = abs(duration)
    hours, rest = divmod(duration.seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    second_text = f"{seconds}.{duration.microseconds:06d}".rstrip("0") if duration.microseconds else str(seconds)
    parts = [
        f"{duration.days}d" if duration.days else "",
        f"{hours}h" if hours else "",
        f"{minutes}m" if minutes else "",
        f"{second_text}s" if seconds or duration.microseconds else "",
        ]
    return sign + ("".join(parts) or "0s")
