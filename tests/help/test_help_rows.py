"""
`kremy._help`: the help of a command, what a spec shows (`spec_to_rows`) and a docstring's parts (`doc`).

The usage lines and the rows, a whole display, the version row. The type and default wording:
`help/test_help_wording.py`; the help as drawn: `help/test_help_display.py`.
"""
from datetime import timedelta
from pathlib import Path
from typing import Literal

import pytest
from enforced.data_types import Port, SecretStr

from kremy._help import HelpDisplay, HelpRow, HelpSection, type_wording
from kremy._help.doc import docstring_parts
from cases.help_cases import display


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
    assert docstring_parts(doc) == parts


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


def test_an_unannotated_false_is_a_default_not_a_switch() -> None:
    def echo(word, *, loud = False) -> None: ...

    assert display(echo).flags == (HelpRow(name = "--loud", wording = "text", default = "False", required = False, doc = ""),)


def test_the_version_row_of_an_app_with_no_global_flags_of_its_own() -> None:
    from kremy import BaseApp, CommandGroup, Main
    from kremy.testing import Runner

    class Shelf(CommandGroup):
        def run(self) -> str:
            return "y"

    class Bare(BaseApp, groups = [Shelf]):
        def go(self) -> str:
            return "x"

    cli = Runner(Main(Bare, version = "1.0"), program = "app")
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
