"""
`kremy._errors.error_displays`: what a display of an error holds and how it is drawn (plain, boxed, narrow); nothing
Python ever shown; `KREMY_DEBUG` and the environment variables kremy reads.
"""
from collections.abc import Callable
import sys

import pytest

from kremy import Main
from kremy.testing import Runner, plain_text
from kremy._errors import ErrorDisplay, WordedProblem
from kremy._kremy_env import KremyEnv, _WARNED, is_env_on
from cases.app_cases import app_with
from cases.errors_cases import PROGRAM, greet, USAGE_CASES, deploy, display_of


def test_a_usage_problem_s_display() -> None:
    assert display_of(greet, ["Ana", "--lod"]) == ErrorDisplay(
        problems = (WordedProblem("--lod is not a flag of app.py", "python3 app.py Ana --loud"),),
        usage = "python3 app.py <name: text> [<times: int>] [--loud] [--region <eu|us>] [--dry-run] [-n <int>] "
                "[--from <text>]",
        usage_short = "python3 app.py <name: text> [<times: int>] [flags]",
        program = PROGRAM,
        )
    assert display_of(greet, ["Ana", "--lod"]).exit_code == 2


def test_every_value_problem_in_one_display() -> None:
    display = display_of(greet, ["Ana", "two", "--region", "mars", "-n", "x"])
    assert display.problems == (
        WordedProblem('<times>: "two" is not an int'),
        WordedProblem('--region: "mars" is not one of eu | us'),
        WordedProblem('-n: "x" is not an int'),
        )


def test_rendered_plain() -> None:
    assert display_of(greet, ["Ana", "--lod"]).render(width = 100, colour = False) == (
        "error: --lod is not a flag of app.py\n"
        "write: python3 app.py Ana --loud\n"
        #* too long for 100 with every flag: [flags], as in the help
        "usage: python3 app.py <name: text> [<times: int>] [flags]\n"
        "see: python3 app.py --help\n"
        )
    assert display_of(greet, ["Ana", "--lod"]).render(width = 120, colour = False).splitlines()[2] == (
        "usage: python3 app.py <name: text> [<times: int>] [--loud] [--region <eu|us>] [--dry-run] [-n <int>] "
        "[--from <text>]"
        )


def test_rendered_narrow_the_usage_line_has_flags() -> None:
    rendered = display_of(greet, ["Ana", "two"]).render(width = 60, colour = False)
    assert rendered == (
        'error: <times>: "two" is not an int\n'
        "usage: python3 app.py <name: text> [<times: int>] [flags]\n"
        "see: python3 app.py --help\n"
        )


def test_a_fix_line_is_never_wrapped() -> None:
    #* copied whole, by a person or a log tool
    long_value = "x" * 70
    rendered = display_of(greet, ["Ana", f"--regoin={long_value}"]).render(width = 40, colour = False)
    assert f"write: python3 app.py Ana --region={long_value}\n" in rendered


def test_rendered_boxed_on_a_terminal() -> None:
    coloured = display_of(greet, ["Ana", "--lod"]).render(width = 70, colour = True)
    assert plain_text(coloured) == (
        "╭─ Error ────────────────────────────────────────────────────────────╮\n"
        "│ --lod is not a flag of app.py                                      │\n"
        "│ write: python3 app.py Ana --loud                                   │\n"
        "╰────────────────────────────────────────────────────────────────────╯\n"
        "\N{ONION} usage: python3 app.py <name: text> [<times: int>] [flags]\n"       # kremy's onion: a terminal's
        "\N{ONION} see: python3 app.py --help\n"
        )


def test_a_fix_line_wider_than_the_box_goes_under_it_whole() -> None:
    #* inside, rich would wrap it; under the box the terminal does, and a copy keeps it one line
    coloured = display_of(greet, ["Ana", "--regoin=eu-west-1-long"]).render(width = 40, colour = True)
    assert plain_text(coloured) == (
        "╭─ Error ──────────────────────────────╮\n"
        "│ --regoin is not a flag of app.py     │\n"
        "╰──────────────────────────────────────╯\n"
        "write: python3 app.py Ana --region=eu-west-1-long\n"
        "\N{ONION} usage: python3 app.py <name: text>\n"
        "          [<times: int>] [flags]\n"
        "\N{ONION} see: python3 app.py --help\n"
        )


def test_through_main_on_stderr_with_exit_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    result = Runner(Main(greet), program = "app.py").invoke(["Ana", "--lod"], width = 200)
    assert (result.exit_code, result.stdout) == (2, "")
    assert result.stderr.splitlines() == [
        "error: --lod is not a flag of app.py",
        "write: python3 app.py Ana --loud",
        "usage: python3 app.py <name: text> [<times: int>] [--loud] [--region <eu|us>] [--dry-run] [-n <int>] "
        "[--from <text>]",
        "see: python3 app.py --help",
        ]


def test_through_main_boxed_on_a_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    result = Runner(Main(greet), program = "app.py").invoke(["Ana", "--lod"], terminal = True, width = 70)
    assert (result.exit_code, result.stdout) == (2, "")
    assert plain_text(result.stderr) == (
        "╭─ Error ────────────────────────────────────────────────────────────╮\n"
        "│ --lod is not a flag of app.py                                      │\n"
        "│ write: python3 app.py Ana --loud                                   │\n"
        "╰────────────────────────────────────────────────────────────────────╯\n"
        "\N{ONION} usage: python3 app.py <name: text> [<times: int>] [flags]\n"
        "\N{ONION} see: python3 app.py --help\n"
        )


#* Nothing of the stand-ins: no kind's code name, no Python type, no capitals for a positional.
_ERROR_LEAKS = (
    "unknown_flag", "dash_count", "too_few", "too_many", "given_twice", "positional_as_flag", "missing_value",
    "expected type", "got type", "__main__", "Literal[", "NoneType", "datetime.", "<class", "TIMES", "NAME",
    )


@pytest.mark.parametrize("case", USAGE_CASES, ids = [f"{c[2]}:{' '.join(c[1]) or '(nothing)'}" for c in USAGE_CASES])
def test_no_usage_error_shows_anything_python(case: tuple[Callable[..., object], list[str], str, str, str]) -> None:
    rendered = display_of(case[0], case[1]).render(width = 100, colour = False)
    assert [leak for leak in _ERROR_LEAKS if leak in rendered] == []


def test_no_value_error_shows_anything_python() -> None:
    argv = [
        "v1", "two", "--token", "t", "--region", "mars", "--port", "99999", "-n", "0", "--mail", "x",
        "--when", "17/10", "--wait", "5", "--tags", "1", "--tags", "x", "--style", "c",
        ]
    rendered = display_of(deploy, argv).render(width = 100, colour = False)
    assert [leak for leak in _ERROR_LEAKS if leak in rendered] == []


@pytest.mark.parametrize(
    ("value", "on"),
    [("1", True), ("true", True), ("True", True), ("yes", True), ("0", False), ("false", False), ("no", False),
     ("", False), ("  ", False)],
    )
def test_is_env_on_reads_enforced_s_spellings(value: str, on: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KREMY_DEBUG", value)
    assert is_env_on(KremyEnv.DEBUG) is on


def test_is_env_on_is_off_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KREMY_DEBUG", raising = False)
    assert is_env_on(KremyEnv.DEBUG) is False


def test_an_unreadable_flag_is_said_once_and_off(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ) -> None:
    monkeypatch.setenv("KREMY_DEBUG", "maybe")
    _WARNED.discard(KremyEnv.DEBUG)
    assert (is_env_on(KremyEnv.DEBUG), is_env_on(KremyEnv.DEBUG)) == (False, False)
    assert capsys.readouterr().err == (
        "kremy: KREMY_DEBUG=maybe is neither on nor off (write 1 or 0, true or false, yes or no): taken as off\n"
        )


def test_the_environment_variables_kremy_reads() -> None:
    #* one place lists them all
    assert {member.value for member in KremyEnv} == {"KREMY_DEBUG", "KREMY_COMPLETE"}


def test_the_words_a_fix_corrects_are_bold_on_a_terminal() -> None:
    from kremy import BaseApp, CommandGroup

    class App(BaseApp):
        pass

    class Report(CommandGroup[App]):
        def write(self, *, loud: bool = False) -> str:
            return "x"

    runner = Runner(Main(app_with(App, [Report])), program = "app")
    drawn = runner.invoke("reprt --help", terminal = True).stderr
    assert "app \x1b[1mreport\x1b[0m \x1b[1;36m--help\x1b[0m" in drawn                  # the command bold, --help as ever
    assert "│ write: app report --help " in plain_text(drawn)
    drawn = runner.invoke("report write --lod", terminal = True).stderr
    assert "\x1b[1;36m--loud\x1b[0m" in drawn and "\x1b[1m--loud" not in drawn.replace("\x1b[1;36m", "")
    assert runner.invoke("reprt --help").stderr == (                                    # a pipe: plain
        'error: "reprt" is not a command of app\n'
        "write: app report --help\n"
        "usage: app <command>\n"
        "see: app --help\n"
        )


@pytest.mark.parametrize(("typed", "fix", "changed"), [
    ("app reprt --help", "app report --help", ["report"]),
    ("app greet --lod 3", "app greet --loud 3", ["--loud"]),
    ("app --env REGION", "app --env REGION=<VALUE>", ["REGION=<VALUE>"]),
    ("app deploy", "app deploy <run|rollback>", ["<run|rollback>"]),
    ("app --region eu deploy run", "app deploy run --region eu", ["deploy", "run"]),     # a move: one side bold
    ("app", "app", []),
    ("", "app go", []),
    ])
def test_which_words_a_fix_changed(typed: str, fix: str, changed: list[str]) -> None:
    from kremy._errors import changed_words

    assert [fix[start:end] for start, end in changed_words(typed, fix)] == changed


@pytest.mark.parametrize(("word", "columns"), [("--times", 28), ("--\u57df\u540d", 27)])
def test_a_fix_line_is_in_the_box_only_when_it_fits_whole(word: str, columns: int) -> None:
    #* `write: ` and the line, two columns for a wide character, beside the box's four.
    line = WordedProblem("wrong", f"app {word} 1234 5678")
    display = ErrorDisplay(problems = (line,), usage = "app", usage_short = "app", program = "app")
    for width in (columns + 3, columns + 4, columns + 5):
        drawn = plain_text(display.render(width = width, colour = True)).splitlines()
        whole = next(text for text in drawn if text.lstrip("\u2502 ").startswith("write: "))
        assert f"write: app {word} 1234 5678" in whole
        assert whole.startswith("\u2502") == (width >= columns + 4)
