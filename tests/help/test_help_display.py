"""
`kremy._help.help_display`: the help as drawn: colours off at a fixed width, the usage line's two forms, the width with
no terminal, an example's Python coloured, the boxes on a terminal.
"""
from datetime import timedelta
from pathlib import Path
from typing import Literal
import io
import sys

import pytest
from enforced.data_types import SecretStr
from kremy import Main
from kremy.testing import Runner, plain_text
from cases.help_cases import display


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
        "from kremy._help import build_help_display\n"
        "from kremy._spec import build_function_spec\n"
        "def f():\n"
        "    'Run.\\n\\nExample:\\n    >>> f()'\n"
        "help = build_help_display(build_function_spec(f), program = 'mycli')\n"
        "plain = help.render(width = 80, colour = False)\n"
        "print('>>> f()' in plain, 'pygments' in sys.modules)\n"
        )
    done = subprocess.run([sys.executable, "-c", code], capture_output = True, text = True, timeout = 60)
    assert (done.returncode, done.stdout) == (0, "True False\n"), done.stderr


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


def backup(
    *,
    output_folder: Path = Path("/srv/backups/production/nightly/customers/2026-10-17/region-eu"),
    max_connections: int = 100,
    quiet: bool = False,
    ) -> None:
    """
    Back it up.

    Args:
        output_folder (Path): Where to.
        max_connections (int): How many are open at once.
        quiet (bool): Say less.
    """


@pytest.mark.parametrize(("width", "flags"), [
    #* A default longer than its column is folded, whole, at the width of a pipe too.
    (80, (
        "Flags\n"
        "  --output-folder    a path  Where to. (default:\n"
        "                             /srv/backups/production/nightly/customers/2026-10-1\n"
        "                             7/region-eu)\n"
        "  --max-connections  int     How many are open at once. (default: 100)\n"
        "  --quiet                    Say less.\n"
        )),
    #* Too narrow for the docs beside the names: under them.
    (40, (
        "Flags\n"
        "  --output-folder  a path\n"
        "      Where to. (default:\n"
        "      /srv/backups/production/nightly/cu\n"
        "      stomers/2026-10-17/region-eu)\n"
        "  --max-connections  int\n"
        "      How many are open at once.\n"
        "      (default: 100)\n"
        "  --quiet\n"
        "      Say less.\n"
        )),
    #* Too narrow for a name and its type on one line.
    (20, (
        "Flags\n"
        "  --output-folder\n"
        "      a path\n"
        "      Where to.\n"
        "      (default:\n"
        "      /srv/backups/p\n"
        "      roduction/nigh\n"
        "      tly/customers/\n"
        "      2026-10-17/reg\n"
        "      ion-eu)\n"
        "  --max-connections\n"
        "      int\n"
        "      How many are\n"
        "      open at once.\n"
        "      (default: 100)\n"
        "  --quiet\n"
        "      Say less.\n"
        )),
    ])
def test_nothing_of_the_help_is_cropped(width: int, flags: str) -> None:
    help_text = Runner(Main(backup), program = "app").invoke("--help", width = width).stdout
    assert help_text[help_text.index("Flags\n"):] == flags


@pytest.mark.parametrize("width", [12, 16, 20, 24, 28, 32, 36, 40, 44, 48, 60, 80])
@pytest.mark.parametrize("terminal", [False, True])
def test_the_help_holds_every_word_at_any_width(width: int, terminal: bool) -> None:
    help_text = plain_text(Runner(Main(backup), program = "app").invoke("--help", width = width, terminal = terminal).stdout)
    assert "\N{HORIZONTAL ELLIPSIS}" not in help_text
    letters = "".join(char for char in help_text if char.isalnum() or char in "-/")
    for word in ("--output-folder", "--max-connections", "--quiet", "/customers/2026-10-17/region-eu", "Sayless"):
        assert word in letters


@pytest.mark.parametrize("width", [40, 41, 42, 43])
def test_the_usage_line_that_would_wrap_is_shortened(width: int) -> None:
    #* `usage: app [--first <int>] [--last <int>]` is 42 columns, and the onion before it on a terminal three more.
    def pick(*, first: int = 1, last: int = 2) -> None: ...

    runner = Runner(Main(pick), program = "app")
    whole = "usage: app [--first <int>] [--last <int>]"
    assert runner.invoke("--help", width = width).stdout.splitlines()[0] == (
        whole if width >= len(whole) else "usage: app [flags]"
        )
    drawn = plain_text(runner.invoke("--help", width = width + 2, terminal = True).stdout).splitlines()[0]
    assert drawn == ("\N{ONION} " + (whole if width + 2 >= len(whole) + 3 else "usage: app [flags]"))


def test_the_help_is_written_whatever_the_encoding(monkeypatch: pytest.MonkeyPatch) -> None:
    def greet() -> None:
        """Gr\u00fc\u00dfe."""

    written = io.TextIOWrapper(io.BytesIO(), encoding = "ascii")
    monkeypatch.setattr(sys, "stdout", written)
    assert Main(greet)(["--help"]) == 0
    written.flush()
    assert b"Gr\\xfc\\xdfe." in written.buffer.getvalue()              # type: ignore[attr-defined]


@pytest.mark.parametrize("width", [46, 60])
def test_a_long_choice_of_wide_characters_is_wrapped_never_cut(width: int) -> None:
    colours = ("\u8d64\u3044\u8272", "\u9752\u3044\u8272", "\u7dd1\u306e\u8272", "\u9ec4\u8272\u3044", "\u9ed2", "\u767d", "\u7070")

    def paint(*, colour: Literal[colours] = "\u9ed2") -> None:                 # type: ignore[valid-type]
        """
        Paint it.

        Args:
            colour: Which colour to paint it, described at some length here.
        """

    shown = Runner(Main(paint), program = "app").invoke("--help", width = width).stdout
    assert "\N{HORIZONTAL ELLIPSIS}" not in shown
    assert all(colour in shown.partition("Flags")[2] for colour in (*colours[:2], colours[-1]))
