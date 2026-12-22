"""
`kremy.testing`: `Runner` runs an app's command line in this process with its own streams, environment and program
name, and puts them back; `plain_text` takes the colour, style and link codes out of a terminal run's output, and nothing
else.
"""
from typing import Any
import os
import sys

import pytest
from enforced import InvalidDataError

from kremy import Fail, Main
from kremy.testing import Result, Runner, plain_text


def greet(name: str, /, *, times: int = 1, loud: bool = False) -> str:
    """Say hello."""
    words = " ".join([f"Hello, {name}!"] * times)
    return words.upper() if loud else words


@pytest.fixture
def runner() -> Runner:
    return Runner(Main(greet), program = "greet")


# ── a run ────────────────────────────────────────────────────────────────────

def test_a_run_s_output_and_code(runner: Runner) -> None:
    assert runner.invoke(["Ana", "--times", "2"]) == Result(
        exit_code = 0,
        stdout = "Hello, Ana! Hello, Ana!\n",
        stderr = "",
        output = "Hello, Ana! Hello, Ana!\n",
        )


def test_a_result_is_frozen(runner: Runner) -> None:
    result = runner.invoke(["Ana"])
    with pytest.raises(AttributeError):
        result.exit_code = 1                                        # type: ignore[misc]


def test_a_text_is_split_as_a_shell_splits_it() -> None:
    def echo(*words: str) -> list[str]:
        return list(words)

    assert Runner(Main(echo)).invoke("a 'b c' \"d e\"").stdout == "a\nb c\nd e\n"


def test_numbers_in_the_list_are_typed_as_text(runner: Runner) -> None:
    assert runner.invoke(["Ana", "--times", 2]).stdout == "Hello, Ana! Hello, Ana!\n"


def test_a_usage_problem_on_stderr_with_exit_2(runner: Runner) -> None:
    result = runner.invoke("Ana --lod")
    assert (result.exit_code, result.stdout) == (2, "")
    assert result.stderr == (
        "error: --lod is not a flag of greet\n"
        "write: greet Ana --loud\n"
        "usage: greet <name: text> [--times <int>] [--loud]\n"
        "see: greet --help\n"
        )


def test_the_program_is_app_by_default() -> None:
    usage = Runner(Main(greet)).invoke("--help").stdout.splitlines()[0]
    assert usage == "usage: app <name: text> [--times <int>] [--loud]"


def test_the_help_has_exit_0(runner: Runner) -> None:
    result = runner.invoke(["--help"])
    assert (result.exit_code, result.stderr) == (0, "")
    assert result.stdout == (
        "usage: greet <name: text> [--times <int>] [--loud]\n"
        "\n"
        "Say hello.\n"
        "\n"
        "Arguments\n"
        "  <name>  text  (required)\n"
        "\n"
        "Flags\n"
        "  --times  int  (default: 1)\n"
        "  --loud\n"
        )


def test_the_app_s_own_error_is_exit_1() -> None:
    def deploy() -> None:
        raise Fail("no token")

    result = Runner(Main(deploy)).invoke([])
    assert (result.exit_code, result.stdout, result.stderr) == (1, "", "error: no token\n")


def test_a_crash_is_exit_1_with_its_traceback() -> None:
    def crash() -> None:
        raise RuntimeError("bad")

    result = Runner(Main(crash)).invoke([])
    assert result.exit_code == 1
    assert result.stderr.startswith("Traceback (most recent call last):\n")
    assert result.stderr.endswith('    raise RuntimeError("bad")\nRuntimeError: bad\n')


def test_ctrl_c_is_exit_130() -> None:
    def interrupted() -> None:
        raise KeyboardInterrupt

    assert Runner(Main(interrupted)).invoke([]).exit_code == 130


@pytest.mark.parametrize(("code", "exit_code", "stderr"), [
    (None, 0, ""),
    (0, 0, ""),
    (3, 3, ""),
    (True, 1, ""),                                                  # an int, and a Result holds one
    ("gone wrong", 1, "gone wrong\n"),                              # as Python prints it, and exits 1
    ])
def test_sys_exit_in_the_app(code: int | str | None, exit_code: int, stderr: str) -> None:
    def leave() -> None:
        sys.exit(code)

    result = Runner(Main(leave)).invoke([])
    assert (result.exit_code, result.stdout, result.stderr) == (exit_code, "", stderr)


def test_output_keeps_the_order_written() -> None:
    def chatty() -> str:
        print("one")
        print("two", file = sys.stderr)
        print("three")
        return "four"

    result = Runner(Main(chatty)).invoke([])
    assert (result.stdout, result.stderr) == ("one\nthree\nfour\n", "two\n")
    assert result.output == "one\ntwo\nthree\nfour\n"


def test_stdin_is_what_the_app_reads() -> None:
    def ask() -> str:
        name = input("name? ")
        return f"{name}|{sys.stdin.read()}"

    assert Runner(Main(ask)).invoke([], stdin = "Ana\nthe rest\n").stdout == "name? Ana|the rest\n\n"


def test_without_stdin_the_app_reads_nothing() -> None:
    def read_all() -> str:
        return f"[{sys.stdin.read()}]"

    assert Runner(Main(read_all)).invoke([]).stdout == "[]\n"


def test_the_program_name_is_sys_argv_0_for_the_run() -> None:
    def program() -> list[str]:
        return sys.argv

    assert Runner(Main(program), program = "tool").invoke([]).stdout == "tool\n"


# ── the environment ──────────────────────────────────────────────────────────

def _variable(name: str) -> str:
    return os.environ.get(name, "<unset>")


def test_env_sets_a_variable_as_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KREMY_TEST_VALUE", raising = False)
    assert Runner(Main(_variable)).invoke(["KREMY_TEST_VALUE"], env = {"KREMY_TEST_VALUE": 5}).stdout == "5\n"
    assert "KREMY_TEST_VALUE" not in os.environ


def test_env_none_removes_a_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KREMY_TEST_VALUE", "set")
    assert Runner(Main(_variable)).invoke(["KREMY_TEST_VALUE"], env = {"KREMY_TEST_VALUE": None}).stdout == "<unset>\n"
    assert os.environ["KREMY_TEST_VALUE"] == "set"


def test_kremy_debug_through_env() -> None:
    def crash() -> None:
        raise RuntimeError("bad")

    quiet = Runner(Main(crash)).invoke([], env = {"KREMY_DEBUG": None}).stderr
    debug = Runner(Main(crash)).invoke([], env = {"KREMY_DEBUG": "1"}).stderr
    assert f"kremy{os.sep}_run{os.sep}main.py" not in quiet
    assert f"kremy{os.sep}_run{os.sep}main.py" in debug                  # kremy's frames, which a run hides


def test_the_width_is_columns_for_the_run() -> None:
    assert Runner(Main(_variable)).invoke(["COLUMNS"], width = 33).stdout == "33\n"


# ── a terminal ───────────────────────────────────────────────────────────────

def test_on_a_terminal_the_box_the_colours_and_the_onion(runner: Runner) -> None:
    result = runner.invoke("Ana --lod", terminal = True, width = 60)
    assert result.exit_code == 2
    assert "\x1b[" in result.stderr
    assert plain_text(result.stderr) == (
        "╭─ Error ──────────────────────────────────────────────────╮\n"
        "│ --lod is not a flag of greet                             │\n"
        "│ write: greet Ana --loud                                  │\n"
        "╰──────────────────────────────────────────────────────────╯\n"
        "\N{ONION} usage: greet <name: text> [--times <int>] [--loud]\n"
        "\N{ONION} see: greet --help\n"
        )


def test_the_help_on_a_narrow_terminal(runner: Runner) -> None:
    assert plain_text(runner.invoke("--help", terminal = True, width = 50).stdout) == (
        "\N{ONION} usage: greet <name: text> [--times <int>]\n"
        "          [--loud]\n"
        "\n"
        "Say hello.\n"
        "\n"
        "╭─ Arguments ────────────────────────────────────╮\n"
        "│ <name>  text  (required)                       │\n"
        "╰────────────────────────────────────────────────╯\n"
        "\n"
        "╭─ Flags ────────────────────────────────────────╮\n"
        "│ --times  int  (default: 1)                     │\n"
        "│ --loud                                         │\n"
        "╰────────────────────────────────────────────────╯\n"
        )


@pytest.mark.parametrize("variable", ["FORCE_COLOR", "TTY_COMPATIBLE", "TTY_INTERACTIVE"])
def test_a_pipe_is_plain_whatever_the_shell_set(runner: Runner, variable: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(variable, "1")
    assert runner.invoke("Ana --lod").stderr.startswith("error: --lod is not a flag of greet\n")
    assert os.environ[variable] == "1"


def test_a_terminal_is_coloured_whatever_the_shell_set(runner: Runner, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("TERM", "dumb")
    assert "\x1b[" in runner.invoke("Ana --lod", terminal = True).stderr
    assert (os.environ["NO_COLOR"], os.environ["TERM"]) == ("1", "dumb")


def test_a_terminal_s_env_can_still_ask_for_no_colour(runner: Runner) -> None:
    stderr = runner.invoke("Ana --lod", terminal = True, width = 60, env = {"NO_COLOR": "1"}).stderr
    assert "\x1b[1;31m" not in stderr                                # no red: rich keeps only the bold
    assert "\x1b[1m" in stderr
    assert plain_text(stderr).startswith("╭─ Error ─")


# ── put back afterwards ──────────────────────────────────────────────────────

def _state() -> tuple[object, ...]:
    return sys.stdin, sys.stdout, sys.stderr, list(sys.argv), dict(os.environ)


def test_everything_is_put_back_after_a_run(runner: Runner) -> None:
    before = _state()
    runner.invoke("Ana --lod", terminal = True, width = 40, stdin = "x", env = {"KREMY_TEST_VALUE": "1", "HOME": None})
    assert _state() == before


class _Escapes(BaseException):
    """Nothing `Main` catches: it leaves the run."""


def test_everything_is_put_back_when_a_run_raises() -> None:
    def escape() -> None:
        print("written")
        raise _Escapes

    before = _state()
    with pytest.raises(_Escapes):
        Runner(Main(escape)).invoke([], stdin = "x", env = {"KREMY_TEST_VALUE": "1"}, terminal = True)
    assert _state() == before


def test_everything_is_put_back_when_a_variable_can_t_be_set(runner: Runner) -> None:
    before = (sys.argv, sys.stdin, sys.stdout, sys.stderr, dict(os.environ))
    with pytest.raises(ValueError):                     # Python's: no variable may have a "=" in its name
        runner.invoke("Ana", env = {"KREMY_TEST_SET_FIRST": "1", "A=B": "x"}, width = 33)
    assert (sys.argv, sys.stdin, sys.stdout, sys.stderr, dict(os.environ)) == before


# ── wrong arguments: enforced's ──────────────────────────────────────────────

@pytest.mark.parametrize(("arguments", "parameter"), [
    ({"cli": greet}, "cli"),                                        # the function, not Main(greet)
    ({"cli": Main(greet), "program": 3}, "program"),
    ])
def test_a_wrong_runner_is_refused(arguments: dict[str, Any], parameter: str) -> None:
    with pytest.raises(InvalidDataError) as caught:
        Runner(**arguments)
    assert f"parameter {parameter} of <Class Runner>" in str(caught.value)


@pytest.mark.parametrize(("arguments", "parameter"), [
    ({"argv": 3}, "argv"),
    ({"argv": ["Ana", None]}, "argv"),                              # an item too: never the text "None"
    ({"argv": [], "stdin": None}, "stdin"),
    ({"argv": [], "env": ["KREMY_DEBUG"]}, "env"),
    ({"argv": [], "env": {3: "x"}}, "env"),
    ({"argv": [], "terminal": "yes"}, "terminal"),
    ({"argv": [], "width": 0}, "width"),
    ({"argv": [], "width": "80"}, "width"),
    ])
def test_a_wrong_invoke_is_refused(runner: Runner, arguments: dict[str, Any], parameter: str) -> None:
    with pytest.raises(InvalidDataError) as caught:
        runner.invoke(**arguments)
    #* an item is named by its place as well: "parameter argv at index [1] of <Method Runner.invoke>"
    assert f"parameter {parameter} " in str(caught.value) and "<Method Runner.invoke>" in str(caught.value)


# ── plain_text ────────────────────────────────────────────────────────────────────

def test_plain_text_removes_the_codes_and_keeps_every_other_character() -> None:
    coloured = "\x1b[1;31mError\x1b[0m: x\n\x1b[32mok\x1b[0m\n\n  indented\r\ntabs\there\n"
    assert plain_text(coloured) == "Error: x\nok\n\n  indented\r\ntabs\there\n"


def test_plain_text_removes_a_link() -> None:
    assert plain_text("\x1b]8;;https://x.io\x1b\\link\x1b]8;;\x1b\\ end") == "link end"


@pytest.mark.parametrize("text", ["", "no codes", "\N{ONION} onion"])
def test_plain_text_leaves_text_without_codes_as_it_is(text: str) -> None:
    assert plain_text(text) == text


@pytest.mark.parametrize("text", [3, None, b"bytes", ["a"]])
def test_plain_text_takes_text_only(text: object) -> None:
    with pytest.raises(InvalidDataError) as caught:
        plain_text(text)                                                # type: ignore[arg-type]
    assert "parameter t " in str(caught.value) and "<Function plain_text>" in str(caught.value)
