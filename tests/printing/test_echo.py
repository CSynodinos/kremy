"""
`echo`: level 0 always prints, on stdout; a verbose message (1 to 3) prints on stderr when the run's verbosity reaches
it. The level is the running `Main`'s, so outside a run, and in an app without verbosity, only level 0 prints.
"""
import io
import sys

import pytest
from enforced import InvalidDataError

from kremy import Main, echo
from kremy.testing import Runner


def tell() -> None:
    echo("always")
    echo("one", verbose = 1)
    echo("two", verbose = 2)
    echo("three", verbose = 3)


with_verbosity = Runner(Main(tell, verbosity = True), program = "app")
without = Runner(Main(tell), program = "app")


@pytest.mark.parametrize(("argv", "err"), [
    ("", ""),
    ("-v", "one\n"),
    ("--verbose", "one\n"),
    ("-vv", "one\ntwo\n"),
    ("-vvv", "one\ntwo\nthree\n"),
    ])
def test_a_verbose_message_shows_at_its_level_and_above_on_stderr(argv: str, err: str) -> None:
    result = with_verbosity.invoke(argv)
    assert (result.exit_code, result.stdout, result.stderr) == (0, "always\n", err)


def test_without_verbosity_only_level_0_prints() -> None:
    result = without.invoke("")
    assert (result.exit_code, result.stdout, result.stderr) == (0, "always\n", "")


def test_outside_a_run_only_level_0_prints(capsys: pytest.CaptureFixture[str]) -> None:
    tell()
    assert capsys.readouterr() == ("always\n", "")


def test_the_message_is_printed_as_text(capsys: pytest.CaptureFixture[str]) -> None:
    echo(42)
    echo()
    assert capsys.readouterr().out == "42\n\n"


# ── err, nl, color ──────────────────────────────────────────────────────────────────────

def test_nl_false_leaves_the_line_open(capsys: pytest.CaptureFixture[str]) -> None:
    echo("a", nl = False)
    echo("b")
    assert capsys.readouterr().out == "ab\n"


def test_err_chooses_the_stream(capsys: pytest.CaptureFixture[str]) -> None:
    echo("to err", err = True)
    echo("to out", err = False)
    assert capsys.readouterr() == ("to out\n", "to err\n")


def test_err_false_puts_a_verbose_message_on_stdout() -> None:
    def app() -> None:
        echo("detail", verbose = 1, err = False)

    result = Runner(Main(app, verbosity = True), program = "app").invoke("-v")
    assert (result.stdout, result.stderr) == ("detail\n", "")


def test_a_wrapper_forwarding_its_own_err_works(capsys: pytest.CaptureFixture[str]) -> None:
    def log(message: str, err: bool = False) -> None:
        echo(message, err = err)

    log("to stdout")
    log("to stderr", err = True)
    assert capsys.readouterr() == ("to stdout\n", "to stderr\n")


RED = "\x1b[31mred\x1b[0m"


@pytest.mark.parametrize(("color", "expected"), [
    (None, "red\n"),                                       # a StringIO is no terminal: plain
    (False, "red\n"),
    (True, RED + "\n"),
    ])
def test_color_keeps_or_strips_the_escape_sequences(
    monkeypatch: pytest.MonkeyPatch,
    color: bool | None,
    expected: str,
    ) -> None:
    sink = io.StringIO()
    monkeypatch.setattr(sys, "stdout", sink)
    echo(RED, color = color)
    assert sink.getvalue() == expected


def test_a_terminal_keeps_its_colour_unless_told_not_to(monkeypatch: pytest.MonkeyPatch) -> None:
    class Terminal(io.StringIO):
        def isatty(self) -> bool:
            return True

    kept, stripped = Terminal(), Terminal()
    monkeypatch.setattr(sys, "stdout", kept)
    echo(RED)
    monkeypatch.setattr(sys, "stdout", stripped)
    echo(RED, color = False)
    assert (kept.getvalue(), stripped.getvalue()) == (RED + "\n", "red\n")


def test_links_and_cursor_codes_are_stripped_too(monkeypatch: pytest.MonkeyPatch) -> None:
    sink = io.StringIO()
    monkeypatch.setattr(sys, "stdout", sink)
    echo("\x1b]8;;http://x\x07link\x1b]8;;\x07 \x1b[2K\x1b[1Gdone")
    assert sink.getvalue() == "link done\n"


def test_echo_takes_no_file() -> None:
    with pytest.raises(TypeError):
        echo("x", file = io.StringIO())  # type: ignore[call-arg]


# ── markup ───────────────────────────────────────────────────────────────────

def _run_echo_with_markup(message: str, *, terminal: bool, **options: object) -> tuple[int, str, str]:
    def work() -> None:
        echo(message, markup = True, **options)                 # type: ignore[arg-type]

    result = Runner(Main(work), program = "app").invoke([], terminal = terminal)
    return result.exit_code, result.stdout, result.stderr


def test_markup_is_colour_on_a_terminal_and_plain_in_a_pipe() -> None:
    assert _run_echo_with_markup("[bold green]done[/] 3 files", terminal = True) == (0, "\x1b[1;32mdone\x1b[0m 3 files\n", "")
    assert _run_echo_with_markup("[bold green]done[/] 3 files", terminal = False) == (0, "done 3 files\n", "")


def test_color_chooses_for_markup_as_for_escape_sequences() -> None:
    assert _run_echo_with_markup("[red]x[/]", terminal = False, color = True) == (0, "\x1b[31mx\x1b[0m\n", "")
    assert _run_echo_with_markup("[red]x[/]", terminal = True, color = False) == (0, "x\n", "")


def test_without_markup_brackets_are_printed_as_they_are() -> None:
    def work() -> None:
        echo("[bold green]done[/] [draft].txt")

    for terminal in (False, True):
        assert Runner(Main(work), program = "app").invoke([], terminal = terminal).stdout == (
            "[bold green]done[/] [draft].txt\n"
            )


def test_a_backslash_writes_a_bracket_that_is_no_tag_and_an_emoji_code_is_left_alone() -> None:
    assert _run_echo_with_markup("\\[draft].txt :smile:", terminal = True) == (0, "[draft].txt :smile:\n", "")


def test_markup_on_stderr_and_with_a_level(capsys: pytest.CaptureFixture[str]) -> None:
    echo("[red]failed[/]", err = True, markup = True)
    assert capsys.readouterr() == ("", "failed\n")


def test_a_closing_tag_that_matches_nothing_raises_naming_it() -> None:
    from rich.errors import MarkupError

    with pytest.raises(MarkupError, match = r"closing tag '\[/oops\]' at position 0 doesn't match any open tag"):
        echo("[/oops]", markup = True)


def test_markup_that_is_no_bool_is_enforced_s_to_refuse() -> None:
    with pytest.raises(InvalidDataError, match = "markup"):
        echo("x", markup = "yes")                               # type: ignore[arg-type]


def test_without_the_log_s_module_loaded_nothing_is_logged(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ) -> None:
    monkeypatch.delitem(sys.modules, "kremy._main_flags.log", raising = False)
    echo("printed only")
    echo("dropped", log_only = True)
    assert capsys.readouterr() == ("printed only\n", "")
    assert "kremy._main_flags.log" not in sys.modules


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_a_program_with_no_console_says_nothing(stream: str, monkeypatch: pytest.MonkeyPatch) -> None:
    #* `pythonw` starts a program with no streams: print does nothing there, and so does echo.
    monkeypatch.setattr(sys, stream, None)
    echo("hello", err = stream == "stderr")
    echo("[bold]hello[/]", err = stream == "stderr", markup = True)
