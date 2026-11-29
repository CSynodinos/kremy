"""
The help of a command: what can be typed, and nothing about how the app is written.

`get_help_display` reads a `CommandSpec` into a `HelpDisplay`, every part already worded as the user meets it (the
usage line, the description, a row per positional and per flag). The display holds text, not the spec: tests assert
on its fields without rendering it, and `render()` only lays it out. rich is imported in `render()`, never before, so
a command that runs never loads it (`PLAN_cli.md`, "Dependencies").
A blueprint for now (`PLAN_function_app.md`, M5; `PLAN_cli.md`, "The help message", "Displays").
"""
from ._spec import CommandSpec, Flag, Positional
from dataclasses import dataclass, field


__all__ = [
    "HelpDisplay",
    "HelpRow",
    "get_help_display",
    ]


@dataclass(frozen = True, slots = True)
class HelpRow:
    """
    One positional or flag of the help, worded as the user meets it.

    Args:
        name (str): As it is typed: `NAME` for a positional (`EXTRA...` for a variadic one), the flag's form for a
            flag (`--times`, `-v`).
        wording (str): Its type as the user meets it (`int`, `text`, `a port (1-65535)`, `json | toml | yaml`,
            `repeatable int`); empty for a switch, which takes no value.
        default (str): Its default as it would be typed (`1`, `5m`); empty when there is nothing to show: a required
            one, a switch (always off until typed), a list flag not typed, a variadic positional, a `SecretStr`.
        required (bool): It must be typed: a positional with no default, a keyword-only parameter with no default.
        doc (str): Its entry in the docstring's `Args:` section, or empty.
    """
    name: str
    wording: str
    default: str
    required: bool
    doc: str


@dataclass(frozen = True, slots = True)
class HelpDisplay:
    """
    The help of a command, shown on `--help` or `-h` anywhere before `--`, to stdout, exit 0.

    Every field is text already worded: nothing here is a Python object, so nothing Python can leak into the help
    (a `repr`, a class path, a module, a file name; `PLAN_cli.md`, "What the help never shows").

    Args:
        usage (str): The usage line after `usage: `: the program, the positionals in order (`NAME [TIMES]
            [EXTRA...]`), each required flag by name, then `[flags]` when any flag is left.
        summary (str): The docstring's first paragraph, or empty.
        description (str): The docstring's other paragraphs before its first section (`Args:`, `Returns:`, ...), or
            empty. Nothing after the sections is help: a developer's note there stays in the code.
        positionals (tuple[HelpRow, ...]): In the order they are typed.
        flags (tuple[HelpRow, ...]): In the order they are declared (a class app groups them by owner, later).
        exit_code (int): 0, the run asked for help and got it.
    """
    usage: str
    summary: str
    description: str
    positionals: tuple[HelpRow, ...]
    flags: tuple[HelpRow, ...]
    exit_code: int = field(default = 0, init = False)

    def render(self, /, *, width: int | None = None, colour: bool | None = None) -> str:
        """
        The help as text to print, laid out by rich: the usage line, the summary and description, then a table of
        the positionals and one of the flags (name, wording, default or `required`, doc). rich is imported here.

        Args:
            width (int | None): The width to wrap at; `None` for the terminal's (rich's own reading of it).
            colour (bool | None): `None` for rich's choice for stdout (a terminal or not, `NO_COLOR`,
                `FORCE_COLOR`); `False` for plain text (the tests); `True` to force it.

        Returns:
            str: The help, ending in a newline, ready for `print(..., end = "")`.
        """
        raise NotImplementedError("PLAN_function_app.md, M5")


def get_help_display(spec: CommandSpec, /, *, program: str) -> HelpDisplay:
    """
    Word a command's help from its spec.

    Args:
        spec (CommandSpec): The command, as `Main` built it.
        program (str): The program's name as the user types it (`program_name()`, or the function's name when `sys`
            can't tell).

    Returns:
        HelpDisplay: The help, every part worded.
    """
    raise NotImplementedError("PLAN_function_app.md, M5")


def _usage_line(spec: CommandSpec, program: str, /) -> str:
    """
    The usage line after `usage: `: `mycli NAME [TIMES] [EXTRA...] --token TOKEN [flags]`.

    Outside brackets is what must be typed, inside what can be left out: a required positional by name in capitals,
    an optional one in brackets, a variadic one as `[EXTRA...]`, each required flag by its form and its value's name,
    then `[flags]` for the flags left, if any.

    Args:
        spec (CommandSpec): The command.
        program (str): The program's name.

    Returns:
        str: The usage line.
    """
    raise NotImplementedError("PLAN_function_app.md, M5")


def _description_parts(doc: str, /) -> tuple[str, str]:
    """
    The help's part of a docstring: its first paragraph (the summary) and the paragraphs after it, up to the first
    section header (`Args:`, `Returns:`, `Raises:`, `Example:`, ... : a line ending in `:` at the docstring's own
    indent). Nothing after the first section is help.

    Args:
        doc (str): A cleaned docstring (`CommandSpec.doc`), or empty.

    Returns:
        tuple[str, str]: The summary and the description, each empty when there is none.
    """
    raise NotImplementedError("PLAN_function_app.md, M5")


def _positional_row(positional: Positional, /) -> HelpRow:
    """
    A positional's row: its name in capitals (`EXTRA...` for a variadic one), its wording, its default, its doc.

    Args:
        positional (Positional): From the spec.

    Returns:
        HelpRow: The row.
    """
    raise NotImplementedError("PLAN_function_app.md, M5")


def _flag_row(flag: Flag, /) -> HelpRow:
    """
    A flag's row: its form (`--dry-run`; the `--dry_run` spelling is accepted, not shown), its wording (empty for a
    switch, `repeatable ...` for a list), its default, its doc.

    Args:
        flag (Flag): From the spec.

    Returns:
        HelpRow: The row.
    """
    raise NotImplementedError("PLAN_function_app.md, M5")


def _type_wording(annotation: object, /) -> str:
    """
    A type as the user meets it, from kremy's one table (`PLAN_cli.md`, "The help message"): `str` and no
    annotation -> `text`, `int` -> `int`, `float` -> `number`, `bool` -> `yes | no`, `Path` -> `a path`, `Port` ->
    `a port (1-65535)`, `timedelta` -> `a duration (30s, 5m, 1h30m)`, `date` -> `a date (2026-10-17)`, a `Literal`'s or
    an `Enum`'s values listed (`json | toml | yaml`), `X | None` as `X`, `Annotated[X, ...]` as `X`, a list, set or
    tuple of `X` as `X` (the row adds `repeatable`), a bare `list` as `text`. A class it doesn't know: its name, never
    its module.

    Args:
        annotation (object): The parameter's annotation, or `UNANNOTATED`.

    Returns:
        str: The wording.
    """
    raise NotImplementedError("PLAN_function_app.md, M5")


def _default_wording(annotation: object, default: object, /) -> str:
    """
    A default as it would be typed: `str()` for the common types (`1`, `0.5`, `eu`), an `Enum` member's value, a
    duration or a date in the form the parser takes (`5m`, not `datetime.timedelta(seconds=300)`); empty for
    `REQUIRED`, `None`, a switch's `False`, and anything holding a `SecretStr` (its value is never shown).

    Args:
        annotation (object): The parameter's annotation (what decides how the default is written).
        default (object): Its default, or `REQUIRED`.

    Returns:
        str: The default as typed, or empty.
    """
    raise NotImplementedError("PLAN_function_app.md, M5")
