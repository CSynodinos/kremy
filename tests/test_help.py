"""
`kremy._help`: the help of a command.

The display's fields, each asserted whole, without rendering: the type table, defaults as typed, the docstring's
parts, the usage lines, the rows. Then the help as rendered, colours off and at a fixed width.
"""
from collections.abc import Callable
from datetime import date, datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Annotated, Any, Literal, Optional

import pytest
from enforced import Check, Transform, TypeModel, validate_record
from enforced.data_types import Email, Percentage, Port, PositiveInt, SecretStr
import enforced.data_types as dt

from kremy._help import (
    HelpDisplay,
    HelpRow,
    HelpSection,
    default_wording,
    _docstring_parts,
    type_wording,
    get_help_display,
    )
from kremy._spec import REQUIRED, UNANNOTATED, get_function_spec
from kremy._wording import duration_wording


def display(fn: Callable[..., object], program: str = "mycli") -> HelpDisplay:
    return get_help_display(get_function_spec(fn), program = program)


class Colour(Enum):
    RED = "red"
    BLUE = "blue"


class Seconds(Transform[int, int]):
    @classmethod
    def transform(cls, raw: int) -> int:
        return raw * 1000


class Plain:
    """A class with no __str__ of its own: its repr would leak."""


type Region = Literal["eu", "us"]


# ── the type table ────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    ("annotation", "wording", "short"),
    [
        (str, "text", "text"),
        (UNANNOTATED, "text", "text"),
        (Any, "text", "text"),
        (int, "int", "int"),
        (float, "number", "number"),
        (bool, "True | False | yes | no", "True|False|yes|no"),
        (Path, "a path", "path"),
        (Port, "a port (1-65535)", "port"),
        (timedelta, "a duration (30s, 5m, 1h30m)", "duration"),
        (date, "a date (2026-10-17)", "date"),
        (datetime, "a date and time (2026-10-17T09:30)", "datetime"),
        (SecretStr, "secret text", "secret"),
        (Literal["json", "toml", "yaml"], "json | toml | yaml", "json|toml|yaml"),
        (Colour, "red | blue", "red|blue"),
        (Region, "eu | us", "eu|us"),
        #* what wraps a type is the type, to the user
        (int | None, "int", "int"),
        (Optional[Port], "a port (1-65535)", "port"),
        (Annotated[int, "a note"], "int", "int"),
        (int | float, "int | number", "int|number"),
        (list[int], "int", "int"),
        (set[Colour], "red | blue", "red|blue"),
        (tuple[float, ...], "number", "number"),
        (Optional[list[str]], "text", "text"),
        (list, "text", "text"),
        #* a class it doesn't know: its name, never its module
        (Seconds, "Seconds[int]", "Seconds[int]"),
        (Plain, "Plain", "Plain"),
        ],
    )
def test_type_wording(annotation: object, wording: str, short: str) -> None:
    assert (type_wording(annotation), type_wording(annotation, short = True)) == (wording, short)


# ── defaults as typed ─────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    ("annotation", "default", "wording"),
    [
        (int, 1, "1"),
        (int, 0, "0"),
        #* a TypeModel's str() is its repr: written by its base type
        (Port, Port(8080), "8080"),
        (float, 0.5, "0.5"),
        (str, "eu", "eu"),
        (Path, Path("out/report.txt"), "out/report.txt"),
        (Colour, Colour.BLUE, "blue"),
        (Literal["json", "toml"], "toml", "toml"),
        (timedelta, timedelta(minutes = 5), "5m"),
        (date, date(2026, 10, 17), "2026-10-17"),
        (datetime, datetime(2026, 10, 17, 9, 30), "2026-10-17T09:30:00"),
        (list[str], ["a", "b"], "a, b"),
        (set[str], {"b", "a"}, "a, b"),
        (tuple[int, ...], (1, 2), "1, 2"),
        (list[bool], [True, False], "True, False"),
        #* nothing to show
        (int, REQUIRED, ""),
        (int | None, None, ""),
        #* False is a value: only a switch's row leaves it out (below)
        (bool, False, "False"),
        (UNANNOTATED, False, "False"),
        (str, "", ""),
        (list[str], [], ""),
        (SecretStr, SecretStr("hunter2"), ""),
        (Optional[SecretStr], None, ""),
        (Any, Plain(), ""),
        ],
    )
def test_default_wording(annotation: object, default: object, wording: str) -> None:
    assert default_wording(annotation, default) == wording


@pytest.mark.parametrize(
    ("duration", "wording"),
    [
        (timedelta(0), "0s"),
        (timedelta(seconds = 30), "30s"),
        (timedelta(seconds = 90), "1m30s"),
        (timedelta(hours = 1, minutes = 30), "1h30m"),
        (timedelta(days = 1, hours = 2, seconds = 15), "1d2h15s"),
        (timedelta(milliseconds = 1500), "1.5s"),
        (timedelta(microseconds = 500), "0.0005s"),
        (timedelta(days = 7), "7d"),
        (timedelta(minutes = -5), "-5m"),
        ],
    )
def test_a_duration_default_is_written_as_enforced_reads_it(duration: timedelta, wording: str) -> None:
    assert duration_wording(duration) == wording
    #* the help can't show a default the user couldn't type back
    def command(d: timedelta) -> None: ...

    (read,), _ = validate_record({"object_name": command, "record": {"d": timedelta}, "args": [wording], "kwargs": {}, "coerce": True})
    assert read == duration


# ── the docstring's parts: all of it but Args: (2026-11-29) ──────────────────────────────────

_FULL = """Say hello to NAME.

Greets someone, as many times
as asked.

Args:
    name: Who to greet.
    times: How many times.

Returns:
    The greeting, printed.

Examples:
    greet Ana --loud
    greet Bo -t 3      # three times

Note:
    Loud greetings
    are rude.

Run it like this: greet Ana."""


@pytest.mark.parametrize(
    ("doc", "parts"),
    [
        ("", ("", "", ())),
        ("Say hello.", ("Say hello.", "", ())),
        #* a summary over two lines is one paragraph
        ("Say hello\nto NAME.", ("Say hello to NAME.", "", ())),
        ("Say hello.\n\nOne.\n\nTwo.", ("Say hello.", "One.\n\nTwo.", ())),
        #* a paragraph with indented lines is kept as written
        ("Say hello.\n\nTwo ways:\n  greet a\n  greet b", ("Say hello.", "Two ways:\n  greet a\n  greet b", ())),
        #* a line ending in : that is no Google heading is text
        ("Say hello.\n\nRun it like this:\n\ngreet Ana", ("Say hello.", "Run it like this:\n\ngreet Ana", ())),
        (
            _FULL,
            (
                "Say hello to NAME.",
                "Greets someone, as many times as asked.",
                (
                    HelpSection(title = "Returns", text = "The greeting, printed.", verbatim = False),
                    HelpSection(
                        title = "Examples",
                        text = "greet Ana --loud\ngreet Bo -t 3      # three times",
                        verbatim = True,
                        ),
                    HelpSection(title = "Note", text = "Loud greetings are rude.", verbatim = False),
                    HelpSection(title = "", text = "Run it like this: greet Ana.", verbatim = False),
                    ),
                ),
            ),
        #* the other names of Args: are left out too; an empty section is nothing
        ("Run.\n\nArguments:\n    a: A.\n\nParameters:\n    b: B.\n\nRaises:\n", ("Run.", "", ())),
        #* an example keeps its own indent below the section's
        (
            "Run.\n\nExample:\n    mycli a \\\n        --long\n",
            ("Run.", "", (HelpSection(title = "Example", text = "mycli a \\\n    --long", verbatim = True),)),
            ),
        #* an indented Args: is inside the text, not a section
        ("Run.\n\nWrite:\n    Args:\n        x: y", ("Run.", "Write:\n    Args:\n        x: y", ())),
        ],
    )
def test_docstring_parts(doc: str, parts: tuple[str, str, tuple[HelpSection, ...]]) -> None:
    assert _docstring_parts(doc) == parts


# ── the usage lines and the rows ──────────────────────────────────────────────────────────────

def test_a_whole_display() -> None:
    def greet(
        name: str,
        times: int = 1,
        /,
        *extra: str,
        loud: bool = False,
        token: SecretStr,
        tags: list[str] = [],
        region: Literal["eu", "us"] = "eu",
        ) -> None:
        """
        Say hello to NAME.

        Args:
            name: Who to greet.
            extra: More names.
            loud: Shout it.
            token (SecretStr): The API token.
        """

    assert display(greet) == HelpDisplay(
        usage = "mycli <name: text> [<times: int>] [<extra: text>...] [--loud] --token <secret> [--tags <text>]... "
                "[--region <eu|us>]",
        usage_short = "mycli <name: text> [<times: int>] [<extra: text>...] --token <secret> [flags]",
        summary = "Say hello to NAME.",
        description = "",
        positionals = (
            HelpRow(name = "<name>", wording = "text", default = "", required = True, doc = "Who to greet."),
            HelpRow(name = "<times>", wording = "int", default = "1", required = False, doc = ""),
            HelpRow(name = "<extra>...", wording = "text", default = "", required = False, doc = "More names."),
            ),
        flags = (
            HelpRow(name = "--loud", wording = "", default = "", required = False, doc = "Shout it."),
            HelpRow(name = "--token", wording = "secret text", default = "", required = True, doc = "The API token."),
            HelpRow(name = "--tags", wording = "repeatable text", default = "", required = False, doc = ""),
            HelpRow(name = "--region", wording = "eu | us", default = "eu", required = False, doc = ""),
            ),
        )


def test_a_positional_typed_by_name_shows_its_form() -> None:
    def copy(src: Path, dest: Path = Path("."), *, force: bool = False) -> None: ...

    help = display(copy)
    assert help.usage == "mycli <src: path> [<dest: path>] [--force]"
    assert help.positionals == (
        HelpRow(name = "<src>, --src", wording = "a path", default = "", required = True, doc = ""),
        HelpRow(name = "<dest>, --dest", wording = "a path", default = ".", required = False, doc = ""),
        )


@pytest.mark.parametrize(
    ("source", "usage", "usage_short"),
    [
        ("def f() -> None: ...", "mycli", "mycli"),
        #* nothing optional: the short line is the same
        ("def f(name: str, *, token: str) -> None: ...", "mycli <name: text> --token <text>", "mycli <name: text> --token <text>"),
        ("def f(verbose: bool = False) -> None: ...", "mycli [--verbose]", "mycli [flags]"),
        ("def f(*, n: int = 1) -> None: ...", "mycli [-n <int>]", "mycli [flags]"),
        ("def f(*, tag: list[str]) -> None: ...", "mycli --tag <text>...", "mycli --tag <text>..."),
        ("def f(*, tag: set[Port] | None = None) -> None: ...", "mycli [--tag <port>]...", "mycli [flags]"),
        #* one trailing _ dropped, as in the form
        ("def f(from_: str, *, type_: str = '') -> None: ...", "mycli <from: text> [--type <text>]", "mycli <from: text> [flags]"),
        ("def f(when: timedelta = timedelta(0), /) -> None: ...", "mycli [<when: duration>]", "mycli [<when: duration>]"),
        ],
    )
def test_usage_lines(source: str, usage: str, usage_short: str) -> None:
    namespace: dict[str, object] = {"Port": Port, "timedelta": timedelta}
    exec(source, namespace)
    help = display(namespace["f"])  # type: ignore[arg-type]
    assert (help.usage, help.usage_short) == (usage, usage_short)


def test_a_switch_shows_no_wording_and_no_default() -> None:
    def tool(*, dry_run: bool = False) -> None: ...

    assert display(tool).flags == (HelpRow(name = "--dry-run", wording = "", default = "", required = False, doc = ""),)


def test_the_display_holds_its_exit_code() -> None:
    def tool() -> None: ...

    assert display(tool).exit_code == 0


# ── the help as rendered: colours off, a fixed width ──────────────────────────────────────────

def deploy(
    tag: str,
    /,
    *services: str,
    region: Literal["eu", "us"] = "eu",
    timeout: timedelta = timedelta(minutes = 5),
    token: SecretStr,
    dry_run: bool = False,
    ) -> None:
    """
    Deploy the release TAG.

    Rolls the release out to every service named, or to all of them, one region at a time.

    Args:
        tag: The tag of the release.
        services: Which services; all of them when none is named.
        region: Where to deploy.
        timeout: How long to wait for each service to come up before giving up on it.
        token: The API token.
        dry_run: Simulate it.

    Examples:
        mycli v1.2 web api --region us --token "$TOKEN"
        mycli v1.2 --dry-run --token "$TOKEN"

    Note:
        A dry run still checks the token.
    """


_DEPLOY_WIDE = """\
usage: mycli <tag: text> [<services: text>...] [--region <eu|us>] [--timeout <duration>] --token <secret> [--dry-run]

Deploy the release TAG.

Rolls the release out to every service named, or to all of them, one region at a time.

Arguments
  <tag>          text  The tag of the release. (required)
  <services>...  text  Which services; all of them when none is named.

Flags
  --region   eu | us                      Where to deploy. (default: eu)
  --timeout  a duration (30s, 5m, 1h30m)  How long to wait for each service to come up before giving up on it.
                                          (default: 5m)
  --token    secret text                  The API token. (required)
  --dry-run                               Simulate it.

Examples
  mycli v1.2 web api --region us --token "$TOKEN"
  mycli v1.2 --dry-run --token "$TOKEN"

Note
  A dry run still checks the token.
"""


_DEPLOY_NARROW = """\
usage: mycli <tag: text> [<services: text>...] --token
       <secret> [flags]

Deploy the release TAG.

Rolls the release out to every service named, or to all of
them, one region at a time.

Arguments
  <tag>          text  The tag of the release. (required)
  <services>...  text  Which services; all of them when
                       none is named.

Flags
  --region   eu | us                      Where to deploy.
                                          (default: eu)
  --timeout  a duration (30s, 5m, 1h30m)  How long to wait
                                          for each service
                                          to come up
                                          before giving up
                                          on it.
                                          (default: 5m)
  --token    secret text                  The API token.
                                          (required)
  --dry-run                               Simulate it.

Examples
  mycli v1.2 web api --region us --token "$TOKEN"
  mycli v1.2 --dry-run --token "$TOKEN"

Note
  A dry run still checks the token.
"""


def test_rendered_wide_every_flag_is_on_the_usage_line() -> None:
    assert display(deploy).render(width = 120, colour = False) == _DEPLOY_WIDE


def test_rendered_narrow_the_usage_line_has_flags_and_wraps_under_itself() -> None:
    #* The width decides: too narrow for every flag, the optional ones are [flags].
    assert display(deploy).render(width = 58, colour = False) == _DEPLOY_NARROW


def test_an_example_is_never_wrapped_or_cut() -> None:
    rendered = display(deploy).render(width = 30, colour = False)
    assert '  mycli v1.2 web api --region us --token "$TOKEN"\n' in rendered


def test_the_usage_line_switches_at_its_own_length() -> None:
    def tool(name: str, *, verbose: bool = False) -> None: ...

    line = "usage: mycli <name: text> [--verbose]"
    assert display(tool).render(width = len(line), colour = False).splitlines()[0] == line
    assert display(tool).render(width = len(line) - 1, colour = False).splitlines()[0] == "usage: mycli <name: text> [flags]"


def test_rendered_with_nothing_but_a_name() -> None:
    def tool() -> None: ...

    assert display(tool).render(width = 80, colour = False) == "usage: mycli\n"


def test_no_line_ends_in_spaces() -> None:
    for width in (40, 80, 120):
        assert all(line == line.rstrip() for line in display(deploy).render(width = width, colour = False).splitlines())


def test_colour_marks_what_is_typed_and_what_is_replaced() -> None:
    def tool(name: str, *, verbose: bool = False) -> None: ...

    first = display(tool).render(width = 80, colour = True).splitlines()[0]
    assert first == (
        #* headings bold magenta, an onion's colour
        "\N{ONION} \x1b[1;35musage:\x1b[0m mycli \x1b[32m<name: text>\x1b[0m [\x1b[1;36m--verbose\x1b[0m]"
        )


def test_colour_none_follows_stdout(monkeypatch: pytest.MonkeyPatch) -> None:
    #* Not a terminal (the tests' stdout): plain, at rich's width for it.
    monkeypatch.setenv("COLUMNS", "120")
    monkeypatch.delenv("FORCE_COLOR", raising = False)
    monkeypatch.delenv("TTY_COMPATIBLE", raising = False)
    assert display(deploy).render() == _DEPLOY_WIDE


def test_a_value_to_put_in_place_is_never_split() -> None:
    #* kept whole by the wrap, and written with plain spaces
    rendered = display(deploy).render(width = 40, colour = False)
    assert rendered.split("\n\n")[0] == (
        "usage: mycli <tag: text>\n"
        "       [<services: text>...] --token\n"
        "       <secret> [flags]"
        )
    assert "\ue000" not in display(deploy).render(width = 40, colour = True)


# ── nothing Python in any help: no repr, class path, module or file name ──────────────────────

def _every_kind(
    plain: str,
    unannotated,
    /,
    when: date = date(2026, 1, 2),
    *extra: Path,
    port: Port = Port(8080),
    secret: SecretStr = SecretStr("hunter2"),
    maybe_secret: Optional[SecretStr] = None,
    colour: Colour = Colour.RED,
    colours: set[Colour] = {Colour.RED, Colour.BLUE},
    region: Region = "eu",
    note: Annotated[str, "kept for the code"] = "x",
    wait: timedelta = timedelta(seconds = 90),
    at: datetime = datetime(2026, 1, 2, 3, 4),
    out: Path = Path("/tmp/out"),
    seconds: Seconds | None = None,
    thing: Any = Plain(),
    numbers: tuple[float, ...] = (0.5, 1.0),
    maybe: int | None = None,
    flags: list[bool] = [True],
    required_list: list[int],
    ) -> None:
    """
    Every kind of parameter.

    Args:
        plain: Text.
    """


_LEAKS = (
    "<class", " at 0x", "enforced", "typing", "datetime.", "timedelta(", "pathlib", "PosixPath", "kremy", "test_help",
    ".py", "Literal", "Optional", "Annotated", "NoneType", "None", "SecretStr", "hunter2", "*****", "REQUIRED",
    "UNANNOTATED", "Colour.", "Plain", "__", "Any", "Port(",
    )


@pytest.mark.parametrize("width", [40, 80, 200])
@pytest.mark.parametrize("colour", [False, True])
def test_no_help_shows_anything_python(width: int, colour: bool) -> None:
    rendered = display(_every_kind).render(width = width, colour = colour)
    assert [leak for leak in _LEAKS if leak in rendered] == []


def test_every_kind_worded() -> None:
    #* the rows, whole: what the leak test above renders
    help = display(_every_kind)
    assert [(row.name, row.wording, row.default, row.required) for row in (*help.positionals, *help.flags)] == [
        ("<plain>", "text", "", True),
        ("<unannotated>", "text", "", True),
        ("<when>, --when", "a date (2026-10-17)", "2026-01-02", False),
        ("<extra>...", "a path", "", False),
        ("--port", "a port (1-65535)", "8080", False),
        ("--secret", "secret text", "", False),
        ("--maybe-secret", "secret text", "", False),
        ("--colour", "red | blue", "red", False),
        ("--colours", "repeatable red | blue", "blue, red", False),
        ("--region", "eu | us", "eu", False),
        ("--note", "text", "x", False),
        ("--wait", "a duration (30s, 5m, 1h30m)", "1m30s", False),
        ("--at", "a date and time (2026-10-17T09:30)", "2026-01-02T03:04:00", False),
        ("--out", "a path", "/tmp/out", False),
        ("--seconds", "Seconds[int]", "", False),
        ("--thing", "text", "", False),
        ("--numbers", "repeatable number", "0.5, 1.0", False),
        ("--maybe", "int", "", False),
        ("--flags", "repeatable True | False | yes | no", "True", False),
        ("--required-list", "repeatable int", "", True),
        ]


# ── the real type: a check's name, a TypeModel's, a Transform's (2026-11-29) ───────────────────

class Even(TypeModel[int]):
    """An app's own TypeModel."""
    @classmethod
    def clean(cls, value: int) -> int:
        return value


class WorkEmail(Email):
    """A subclass of one of enforced's."""


Count = Annotated[int, Check(lambda value: value < 10)]
type Small = Annotated[int, Check(lambda value: value < 5)]
_Hidden = Annotated[str, Check(lambda value: value != "")]


def checked(
    n: PositiveInt,
    /,
    *,
    share: Percentage | None = None,
    count: Count = 1,
    small: Small = 1,
    inline: Annotated[int, Check(lambda value: value > 1)] = 2,
    hidden: _Hidden = "x",
    name: dt.NonEmptyStr = "a",
    sizes: list[PositiveInt] = [],
    email: Email = Email("a@b.co"),
    work: WorkEmail | None = None,
    even: Even = Even(2),
    seconds: Seconds | None = None,
    ) -> None: ...


def test_the_real_type_is_shown() -> None:
    help = display(checked)
    assert help.usage == (
        "mycli <n: PositiveInt[int]> [--share <Percentage[number]>] [--count <Count[int]>] [--small <Small[int]>] "
        "[--inline <int>] [--hidden <text>] [--name <NonEmptyStr[text]>] [--sizes <PositiveInt[int]>]... "
        "[--email <Email[text]>] [--work <WorkEmail[text]>] [--even <Even[int]>] [--seconds <Seconds[int]>]"
        )
    assert [(row.name, row.wording, row.default) for row in (*help.positionals, *help.flags)] == [
        ("<n>", "PositiveInt[int]", ""),
        #* enforced's, imported under its own name
        ("--share", "Percentage[number]", ""),
        #* the app's own, named by assignment or by a type statement
        ("--count", "Count[int]", "1"),
        ("--small", "Small[int]", "1"),
        #* no name to give: the type it checks; a private name is never one
        ("--inline", "int", "2"),
        ("--hidden", "text", "x"),
        #* reached through the module, found in enforced.data_types
        ("--name", "NonEmptyStr[text]", "a"),
        ("--sizes", "repeatable PositiveInt[int]", ""),
        #* any TypeModel, enforced's or the app's, by the builtin it is made from
        ("--email", "Email[text]", "a@b.co"),
        ("--work", "WorkEmail[text]", ""),
        ("--even", "Even[int]", "2"),
        #* a Transform by what it takes
        ("--seconds", "Seconds[int]", ""),
        ]


def test_the_table_words_its_own_models() -> None:
    #* Port and SecretStr are TypeModels too: the table's wording wins
    assert (type_wording(Port), type_wording(SecretStr)) == ("a port (1-65535)", "secret text")


def test_a_named_check_found_by_value_without_the_app_s_module() -> None:
    assert type_wording(PositiveInt, aliases = (("PositiveInt", PositiveInt),)) == "PositiveInt[int]"
    assert type_wording(PositiveInt) == "int"


# ── the width when stdout is no terminal: COLUMNS, else 80 (2026-11-29) ───────────────────────

def test_not_a_terminal_without_columns_is_80_wide(monkeypatch: pytest.MonkeyPatch) -> None:
    #* never the width of a terminal that stdin or stderr may be: a log is the same from any window
    monkeypatch.delenv("COLUMNS", raising = False)
    monkeypatch.delenv("FORCE_COLOR", raising = False)
    monkeypatch.delenv("TTY_COMPATIBLE", raising = False)
    monkeypatch.setattr("os.get_terminal_size", lambda *_: __import__("os").terminal_size((50, 20)))
    assert display(deploy).render() == display(deploy).render(width = 80, colour = False)


@pytest.mark.parametrize(("columns", "width"), [("120", 120), ("", 80), ("wide", 80), ("0", 80)])
def test_not_a_terminal_follows_columns(columns: str, width: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLUMNS", columns)
    monkeypatch.delenv("FORCE_COLOR", raising = False)
    monkeypatch.delenv("TTY_COMPATIBLE", raising = False)
    assert display(deploy).render() == display(deploy).render(width = width, colour = False)


# ── an example's Python: prompts dim, the code highlighted (2026-11-29; dim from 2026-12-06) ──

def doctested() -> None:
    """
    Run it.

    Example:
        >>> doctested(42, flag=True)
        'done'
        >>> for i in range(2):
        ...     print(i)
        0
        ...
        >>>x
        mycli run --dry-run
    """


def test_an_example_s_python_is_coloured() -> None:
    rendered = display(doctested).render(width = 80, colour = True)
    example = rendered.split("Example\x1b[0m\n")[1].splitlines()
    assert example == [
        "  \x1b[2m>>>\x1b[0m doctested(\x1b[94m42\x1b[0m, flag=\x1b[94mTrue\x1b[0m)",
        "  'done'",
        "  \x1b[2m>>>\x1b[0m \x1b[94mfor\x1b[0m i \x1b[95min\x1b[0m \x1b[96mrange\x1b[0m(\x1b[94m2\x1b[0m):",
        "  \x1b[2m...\x1b[0m     \x1b[96mprint\x1b[0m(i)",
        "  0",
        #* after output, ... is doctest's "anything", not a prompt; >>>x is no prompt either
        "  ...",
        "  >>>x",
        "  mycli run --dry-run",
        ]


def test_an_example_s_text_is_unchanged_by_its_colour() -> None:
    import re

    plain = display(doctested).render(width = 80, colour = False)
    coloured = display(doctested).render(width = 80, colour = True)
    assert re.sub(r"\x1b\[[0-9;]*m", "", coloured) == f"\N{ONION} {plain}"        # the onion: a terminal's only
    assert plain.endswith(
        "Example\n  >>> doctested(42, flag=True)\n  'done'\n  >>> for i in range(2):\n  ...     print(i)\n  0\n  ...\n"
        "  >>>x\n  mycli run --dry-run\n"
        )


def test_no_colour_never_loads_pygments() -> None:
    import subprocess
    import sys

    #* Not through this module: pytest itself loads pygments.
    code = (
        "import sys\n"
        "from kremy._help import get_help_display\n"
        "from kremy._spec import get_function_spec\n"
        "def f():\n"
        "    'Run.\\n\\nExample:\\n    >>> f()'\n"
        "help = get_help_display(get_function_spec(f), program = 'mycli')\n"
        "plain = help.render(width = 80, colour = False)\n"
        "print('>>> f()' in plain, 'pygments' in sys.modules)\n"
        )
    done = subprocess.run([sys.executable, "-c", code], capture_output = True, text = True, timeout = 60)
    assert (done.returncode, done.stdout) == (0, "True False\n"), done.stderr


def test_an_unannotated_false_is_a_default_not_a_switch() -> None:
    def echo(word, *, loud = False) -> None: ...

    assert display(echo).flags == (HelpRow(name = "--loud", wording = "text", default = "False", required = False, doc = ""),)


# ── boxes, on a terminal only ──────────────────────────────────────────────────────────────

def _boxed_tool(name: str, *, loud: bool = False, times: int = 1) -> None:
    """
    Say hello.

    Args:
        name: Who to greet.
        loud: Shout it.
    """


_BOXED = """\
\N{ONION} usage: mycli <name: text> [--loud] [--times <int>]

Say hello.

╭─ Arguments ──────────────────────────────────────────╮
│ <name>, --name  text  Who to greet. (required)       │
╰──────────────────────────────────────────────────────╯

╭─ Flags ──────────────────────────────────────────────╮
│ --loud        Shout it.                              │
│ --times  int  (default: 1)                           │
╰──────────────────────────────────────────────────────╯
"""


def test_on_a_terminal_the_tables_are_boxed() -> None:
    import re

    coloured = display(_boxed_tool).render(width = 56, colour = True)
    assert re.sub(r"\x1b\[[0-9;]*m", "", coloured) == _BOXED


def test_anywhere_else_no_box() -> None:
    #* a log, a pipe, a pasted help: plain headings, no box characters
    plain = display(deploy).render(width = 80, colour = False)
    assert [char for char in "╭╮╰╯│─" if char in plain] == []
    assert "\nArguments\n  <tag>" in plain


def test_colour_none_boxes_when_stdout_counts_as_a_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    #* FORCE_COLOR makes rich take stdout for a terminal: the boxes come with the colour
    import re

    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setenv("COLUMNS", "56")
    monkeypatch.delenv("NO_COLOR", raising = False)
    assert re.sub(r"\x1b\[[0-9;]*m", "", display(_boxed_tool).render()) == _BOXED


def test_the_boxes_and_their_titles_are_bold() -> None:
    #* bold borders, and titles bold magenta, as every heading (a dim border made them dim)
    top = display(_boxed_tool).render(width = 56, colour = True).splitlines()[4]
    assert top.startswith("\x1b[1m╭─\x1b[0m\x1b[1;35m Arguments \x1b[0m")
    assert "\x1b[2m" not in top and "\x1b[1;2m" not in top


def test_a_docstring_section_s_title_is_bold_not_a_box_s_magenta() -> None:
    def tool(name: str, /) -> str:
        """
        Greet.

        Returns:
            The greeting.

        Examples:
            tool Ana
        """
        return name

    lines = display(tool).render(width = 60, colour = True).splitlines()
    assert "\x1b[1mReturns\x1b[0m" in lines
    assert "\x1b[1mExamples\x1b[0m" in lines


def test_the_version_row_of_an_app_with_no_global_flags_of_its_own() -> None:
    from kremy import BaseApp, CommandGroup, Main
    from kremy.testing import Runner

    class Bare(BaseApp):
        def go(self) -> str:
            return "x"

    class Shelf(CommandGroup[Bare]):
        def run(self) -> str:
            return "y"

    cli = Runner(Main(Bare, [Shelf], version = "1.0"), program = "app")
    assert cli.invoke("--help").stdout == (
        "usage: app <command>\n\nCommands\n  go\n  shelf\n\nGlobal flags\n  --version    Print the version.\n"
        )
    assert cli.invoke("shelf --help").stdout == (
        "usage: app shelf <command>\n\nCommands\n  run\n\nGlobal flags\n  --version    Print the version.\n"
        )


def test_a_secret_of_its_own_is_worded_as_a_secret() -> None:
    class Token(SecretStr):
        pass

    assert (type_wording(Token), type_wording(Token, short = True)) == ("secret text", "secret")
