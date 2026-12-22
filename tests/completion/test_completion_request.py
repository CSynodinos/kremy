"""
The answer to `KREMY_COMPLETE`: a shell's script, a request's candidates (a line each), an unknown shell or a program
started through Python refused, an exception swallowed; and the app itself never run, entered or levelled.
"""
from collections.abc import Sequence
from typing import Literal
import sys

import pytest

from kremy import BaseApp, CommandGroup, Main, run
from kremy._completion import engine
from kremy._completion.engine import Candidate
from kremy._completion.request import SHELLS, WORDS_VARIABLE
from kremy._completion.scripts import script_for
from kremy._main_flags.verbosity import restore_verbosity, set_verbosity, verbosity_level
from kremy._spec import AppSpec, CommandSpec
from kremy.testing import Result, Runner


def greet(name: str, /, *, loud: bool = False, colour: Literal["red", "blue"] = "red") -> str:
    """Say hello to NAME."""
    return name


class Deploy(CommandGroup["Shop"]):
    """Deploy the shop."""

    def run(self, tag: str, /) -> str:
        """Deploy a tag."""
        return tag


class Shop(BaseApp, groups = [Deploy]):
    """The shop."""


#* Wide enough that no message is wrapped: each is asserted whole, on one line.
_WIDE = 400


def _script(shell: str, command: str) -> str:
    """What a script request prints: the shell's script, ending in a newline."""
    script = script_for(shell, command)
    return script if script.endswith("\n") else f"{script}\n"


def _request(words: str | None) -> dict[str, str | None]:
    """The environment of a bash request with these words (one a line; `None` leaves them unset)."""
    return {"KREMY_COMPLETE": "bash_complete", WORDS_VARIABLE: words}


type Calls = list[tuple[AppSpec | CommandSpec, list[str], str, bool]]


@pytest.fixture
def answered(monkeypatch: pytest.MonkeyPatch) -> tuple[Calls, list[Candidate]]:
    """The engine replaced: each call recorded, and the candidates it gives (the list, filled by the test)."""
    calls: Calls = []
    given: list[Candidate] = []

    def complete(app: AppSpec | CommandSpec, words: Sequence[str], current: str, *, has_version: bool) -> list[Candidate]:
        calls.append((app, list(words), current, has_version))
        return given

    monkeypatch.setattr(engine, "complete", complete)
    return calls, given


# ── the script ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("shell", SHELLS)
def test_a_script_request_prints_the_shell_s_script_for_the_program(shell: str) -> None:
    result = Runner(Main(greet), program = "mycli").invoke([], env = {"KREMY_COMPLETE": shell})
    assert result == Result(exit_code = 0, stdout = _script(shell, "mycli"), stderr = "", output = _script(shell, "mycli"))


def test_a_class_app_s_script_is_for_its_program() -> None:
    result = Runner(Main(Shop), program = "shop").invoke([], env = {"KREMY_COMPLETE": "zsh"})
    assert (result.exit_code, result.stdout, result.stderr) == (0, _script("zsh", "shop"), "")


def test_the_words_typed_after_the_program_are_ignored_by_a_script_request() -> None:
    result = Runner(Main(greet), program = "mycli").invoke(["--bogus", "x"], env = {"KREMY_COMPLETE": "fish"})
    assert (result.exit_code, result.stdout, result.stderr) == (0, _script("fish", "mycli"), "")


def test_on_windows_the_command_is_named_without_its_exe(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "argv", ["C:\\venv\\Scripts\\mycli.exe"])
    monkeypatch.setenv("KREMY_COMPLETE", "bash")
    assert Main(greet)([]) == 0
    assert capsys.readouterr() == (_script("bash", "mycli"), "")


def test_off_windows_an_exe_suffix_is_part_of_the_name(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys, "argv", ["/opt/bin/mycli.exe"])
    monkeypatch.setenv("KREMY_COMPLETE", "bash")
    assert Main(greet)([]) == 0
    assert capsys.readouterr() == (_script("bash", "mycli.exe"), "")


def test_cli_with_no_argv_exits_with_the_code(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["mycli"])
    monkeypatch.setenv("KREMY_COMPLETE", "bash")
    with pytest.raises(SystemExit) as leaving:
        Main(greet)()
    assert (leaving.value.code, capsys.readouterr()) == (0, (_script("bash", "mycli"), ""))


def test_run_answers_as_main_does(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["shop"])
    monkeypatch.setenv("KREMY_COMPLETE", "bash")
    with pytest.raises(SystemExit) as leaving:
        run(Shop)
    assert (leaving.value.code, capsys.readouterr()) == (0, (_script("bash", "shop"), ""))


def test_an_empty_variable_is_a_normal_run() -> None:
    result = Runner(Main(greet), program = "mycli").invoke(["Ana"], env = {"KREMY_COMPLETE": ""})
    assert (result.exit_code, result.stdout, result.stderr) == (0, "Ana\n", "")


def test_an_answer_is_utf_8_whatever_the_locale() -> None:
    #* A locale (or a code page) that can't write a choice: the answer is the scripts', never the terminal's.
    import os
    import subprocess

    code = (
        "from typing import Literal\n"
        "from kremy import Main\n"
        "def pick(word: Literal['\u00fcn\u00ef', 'plain'], /) -> None: ...\n"
        "Main(pick)()\n"
        )
    env = {**os.environ, "PYTHONIOENCODING": "ascii", "KREMY_DEBUG": "1", **_request("")}
    done = subprocess.run([sys.executable, "-c", code], env = env, capture_output = True, timeout = 60)
    assert (done.returncode, done.stdout.decode("utf-8"), done.stderr) == (
        0, "plain\t\u00fcn\u00ef\t\nplain\tplain\t\n", b"",
        )


# ── refused ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("shell", ["tcsh", "cmd", "Bash", "tcsh_complete", "_complete"])
def test_an_unknown_shell_is_a_usage_error(shell: str) -> None:
    result = Runner(Main(greet), program = "mycli").invoke([], env = {"KREMY_COMPLETE": shell}, width = _WIDE)
    assert (result.exit_code, result.stdout, result.stderr) == (
        2,
        "",
        f"error: KREMY_COMPLETE={shell}: kremy completes for bash, zsh or fish, not {shell}\n"
        "write: KREMY_COMPLETE=bash mycli\n"
        "usage: mycli <name: text> [--loud] [--colour <red|blue>]\n"
        "see: mycli --help\n",
        )


def test_an_unknown_shell_of_a_class_app_shows_the_app_s_usage() -> None:
    result = Runner(Main(Shop), program = "shop").invoke([], env = {"KREMY_COMPLETE": "tcsh"}, width = _WIDE)
    assert (result.exit_code, result.stdout, result.stderr) == (
        2,
        "",
        "error: KREMY_COMPLETE=tcsh: kremy completes for bash, zsh or fish, not tcsh\n"
        "write: KREMY_COMPLETE=bash shop\n"
        "usage: shop <command>\n"
        "see: shop --help\n",
        )


@pytest.mark.parametrize(
    ("program", "started", "command"),
    [("app.py", "python3 app.py", "app"), ("mytool/__main__.py", "python3 -m mytool", "mytool")],
    ids = ["script", "module"],
    )
def test_a_script_for_a_program_started_through_python_is_refused(program: str, started: str, command: str) -> None:
    result = Runner(Main(greet), program = program).invoke([], env = {"KREMY_COMPLETE": "zsh"}, width = _WIDE)
    assert (result.exit_code, result.stdout, result.stderr) == (
        2,
        "",
        f"error: {started} can't be completed: a shell completes a command by its first word, here "
        "python3. Install the app as a command (pyproject.toml's [project.scripts]: "
        f'{command} = "<module>:cli", where cli = Main(...)), then ask for its script\n'
        f"write: KREMY_COMPLETE=zsh {command}\n"
        f"usage: {started} <name: text> [--loud] [--colour <red|blue>]\n"
        f"see: {started} --help\n",
        )


def test_an_unknown_shell_from_python_says_both_with_one_fix() -> None:
    result = Runner(Main(greet), program = "app.py").invoke([], env = {"KREMY_COMPLETE": "tcsh"}, width = _WIDE)
    assert (result.exit_code, result.stdout, result.stderr) == (
        2,
        "",
        "error: KREMY_COMPLETE=tcsh: kremy completes for bash, zsh or fish, not tcsh\n"
        "error: python3 app.py can't be completed: a shell completes a command by its first word, here "
        "python3. Install the app as a command (pyproject.toml's [project.scripts]: "
        'app = "<module>:cli", where cli = Main(...)), then ask for its script\n'
        "write: KREMY_COMPLETE=bash app\n"
        "usage: python3 app.py <name: text> [--loud] [--colour <red|blue>]\n"
        "see: python3 app.py --help\n",
        )


def test_a_request_from_a_program_started_through_python_is_answered(answered: tuple[Calls, list[Candidate]]) -> None:
    #* Only the script is refused: a request comes from a script, and has no one to read a refusal.
    answered[1].append(Candidate("plain", "--loud"))
    result = Runner(Main(greet), program = "app.py").invoke([], env = _request("-"))
    assert (result.exit_code, result.stdout, result.stderr) == (0, "plain\t--loud\t\n", "")


def test_a_refusal_through_cli_exits_2(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["mycli"])
    monkeypatch.setenv("KREMY_COMPLETE", "tcsh")
    monkeypatch.setenv("COLUMNS", str(_WIDE))
    with pytest.raises(SystemExit) as leaving:
        Main(greet)()
    out, err = capsys.readouterr()
    assert (leaving.value.code, out, err.splitlines()[0]) == (
        2,
        "",
        "error: KREMY_COMPLETE=tcsh: kremy completes for bash, zsh or fish, not tcsh",
        )


# ── a request: its words ─────────────────────────────────────────────────────

@pytest.mark.parametrize(
    ("words", "before", "current"),
    [
        (None, [], ""),
        ("", [], ""),
        ("de", [], "de"),
        ("deploy\n", ["deploy"], ""),
        ("deploy\nr", ["deploy"], "r"),
        ("--name\nAna Maria\n", ["--name", "Ana Maria"], ""),
        ],
    ids = ["unset", "empty", "a word begun", "after a space", "the second word", "a word with a space"],
    )
def test_a_request_s_words_are_read_from_its_variable(
    answered: tuple[Calls, list[Candidate]],
    words: str | None,
    before: list[str],
    current: str,
    ) -> None:
    calls, _ = answered
    cli = Main(Shop)
    result = Runner(cli, program = "shop").invoke(["ignored"], env = _request(words))
    assert (result.exit_code, result.stdout, result.stderr) == (0, "", "")
    assert [(words, current, version) for _, words, current, version in calls] == [(before, current, False)]
    assert isinstance(calls[0][0], AppSpec)


def test_a_function_app_s_request_gives_the_engine_its_command_and_its_version(
    answered: tuple[Calls, list[Candidate]],
    ) -> None:
    calls, _ = answered
    Runner(Main(greet, version = "1.0"), program = "mycli").invoke([], env = _request("-"))
    assert [(type(app), words, current, version) for app, words, current, version in calls] == [
        (CommandSpec, [], "-", True),
        ]


# ── a request: its lines ─────────────────────────────────────────────────────

def test_a_candidate_is_a_line_of_kind_value_and_description(answered: tuple[Calls, list[Candidate]]) -> None:
    answered[1].extend([
        Candidate("plain", "deploy", "Deploy the shop"),
        Candidate("plain", "--loud"),
        Candidate("file", ""),
        Candidate("dir", ""),
        Candidate("plain", "Ana Maria", "a name with a space"),
        ])
    result = Runner(Main(Shop), program = "shop").invoke([], env = _request(""))
    assert (result.exit_code, result.stdout, result.stderr) == (
        0,
        "plain\tdeploy\tDeploy the shop\n"
        "plain\t--loud\t\n"
        "file\t\t\n"
        "dir\t\t\n"
        "plain\tAna Maria\ta name with a space\n",
        "",
        )


def test_a_value_holding_a_separator_is_dropped_and_a_description_s_become_spaces(
    answered: tuple[Calls, list[Candidate]],
    ) -> None:
    answered[1].extend([
        Candidate("plain", "two\nlines"),
        Candidate("plain", "a\ttab"),
        Candidate("plain", "a\rreturn"),
        Candidate("plain", "kept", "first\tsecond\nthird\r\nfourth"),
        ])
    result = Runner(Main(Shop), program = "shop").invoke([], env = _request(""))
    assert (result.exit_code, result.stdout, result.stderr) == (0, "plain\tkept\tfirst second third  fourth\n", "")


def test_nothing_offered_is_no_line_and_exit_0(answered: tuple[Calls, list[Candidate]]) -> None:
    result = Runner(Main(Shop), program = "shop").invoke([], env = _request("nothing\n"))
    assert (result.exit_code, result.stdout, result.stderr) == (0, "", "")


@pytest.mark.parametrize("shell", SHELLS)
def test_every_shell_s_request_is_answered_alike(answered: tuple[Calls, list[Candidate]], shell: str) -> None:
    answered[1].append(Candidate("plain", "deploy", "Deploy the shop"))
    env = {"KREMY_COMPLETE": f"{shell}_complete", WORDS_VARIABLE: ""}
    result = Runner(Main(Shop), program = "shop").invoke([], env = env)
    assert (result.exit_code, result.stdout, result.stderr) == (0, "plain\tdeploy\tDeploy the shop\n", "")


# ── a request: what goes wrong is swallowed ──────────────────────────────────

def _breaking(monkeypatch: pytest.MonkeyPatch) -> None:
    def complete(app: AppSpec | CommandSpec, words: Sequence[str], current: str, *, has_version: bool) -> list[Candidate]:
        raise RuntimeError("the engine broke")

    monkeypatch.setattr(engine, "complete", complete)


def test_an_exception_in_the_engine_offers_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _breaking(monkeypatch)
    result = Runner(Main(Shop), program = "shop").invoke([], env = {**_request("de"), "KREMY_DEBUG": None})
    assert (result.exit_code, result.stdout, result.stderr) == (0, "", "")


def test_an_exception_while_writing_the_lines_offers_nothing(answered: tuple[Calls, list[Candidate]]) -> None:
    #* A first candidate written, then one that can't be: nothing at all, never half an answer.
    answered[1].extend([Candidate("plain", "deploy"), Candidate("plain", None)])  # pyright: ignore[reportArgumentType]
    result = Runner(Main(Shop), program = "shop").invoke([], env = {**_request(""), "KREMY_DEBUG": None})
    assert (result.exit_code, result.stdout, result.stderr) == (0, "", "")


def test_with_kremy_debug_the_swallowed_exception_s_traceback_is_on_stderr(monkeypatch: pytest.MonkeyPatch) -> None:
    _breaking(monkeypatch)
    result = Runner(Main(Shop), program = "shop").invoke([], env = {**_request("de"), "KREMY_DEBUG": "1"})
    assert (result.exit_code, result.stdout) == (0, "")
    assert result.stderr.startswith("Traceback (most recent call last):\n")
    assert result.stderr.endswith("RuntimeError: the engine broke\n")


# ── the app is never run ─────────────────────────────────────────────────────

def test_a_request_never_runs_enters_or_levels_the_app(
    answered: tuple[Calls, list[Candidate]],
    monkeypatch: pytest.MonkeyPatch,
    ) -> None:
    happened: list[str] = []

    class Loud(CommandGroup):
        def __enter__(self) -> "Loud":
            happened.append("group entered")
            return self

        def __exit__(self, *exc: object) -> None:
            happened.append("group left")

        def boom(self) -> str:
            happened.append("command ran")
            raise RuntimeError("a command ran")

    class Watched(BaseApp, groups = [Loud]):
        def __enter__(self) -> "Watched":
            happened.append("app entered")
            return self

        def __exit__(self, *exc: object) -> None:
            happened.append("app left")

    seen: list[int] = []
    original = engine.complete

    def complete(app: AppSpec | CommandSpec, words: Sequence[str], current: str, *, has_version: bool) -> list[Candidate]:
        seen.append(verbosity_level())
        return original(app, words, current, has_version = has_version)

    monkeypatch.setattr(engine, "complete", complete)
    runner = Runner(Main(Watched, verbosity = True), program = "watched")
    previous = set_verbosity(2)
    try:
        for env in (_request("loud\nboom\n"), {"KREMY_COMPLETE": "bash"}, {"KREMY_COMPLETE": "tcsh"}):
            result = runner.invoke(["loud", "boom", "-vv"], env = env)
            assert "a command ran" not in result.output
        level = verbosity_level()
    finally:
        restore_verbosity(previous)
    #* A run would set the level (0, or the -vv typed) for the call; a request leaves it as it was.
    assert (happened, seen, level) == ([], [2], 2)


def test_a_function_app_s_body_never_runs(answered: tuple[Calls, list[Candidate]]) -> None:
    ran: list[str] = []

    def shout(name: str, /) -> str:
        ran.append(name)
        print("ran")
        return name

    result = Runner(Main(shout), program = "shout").invoke(["Ana"], env = _request("Ana\n"))
    assert (result.exit_code, result.stdout, result.stderr, ran) == (0, "", "", [])


# ── with the engine ──────────────────────────────────────────────────────────

def test_a_function_app_s_choices_after_their_flag() -> None:
    result = Runner(Main(greet), program = "mycli").invoke([], env = _request("Ana\n--colour\n"))
    assert (result.exit_code, result.stdout, result.stderr) == (0, "plain\tred\t\nplain\tblue\t\n", "")


def test_a_class_app_s_group_offers_its_commands() -> None:
    result = Runner(Main(Shop), program = "shop").invoke([], env = _request("deploy\n"))
    assert (result.exit_code, result.stdout, result.stderr) == (0, "plain\trun\tDeploy a tag.\n", "")
