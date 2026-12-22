"""
`kremy._run.main`: `Main` builds a function app and runs one command line.

End to end through `cli([...])`, stdout and stderr captured. For a wrong command line, only its exit code and that
something was written are checked here; what is written is `errors/test_errors_usage.py`'s and
`errors/test_errors_values.py`'s.
"""
import copy
import functools
import pickle
from collections.abc import Callable
from typing import Any
import os
import shlex
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest
from enforced import InvalidDataError

import kremy
from kremy import Main
from kremy._run.program import (
    EXIT_FAILED,
    EXIT_INTERRUPTED,
    EXIT_OK,
    EXIT_USAGE,
    path_parts,
    program_as_typed,
    program_file_name,
    )
from kremy._spec import KremyDefinitionError


def greet(name: str, times: int = 1, /, *, loud: bool = False) -> str:
    """Say hello to NAME."""
    return " ".join([f"HELLO {name.upper()}!" if loud else f"Hello {name}"] * times)


# ── building ──────────────────────────────────────────────────────────────────────────────────

def test_what_isnt_a_function_is_refused() -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        Main(print)
    assert str(caught.value) == (
        "Main takes a function written with def or async def, got the builtin print: write a def that calls it"
        )


def test_a_bad_default_is_found_when_main_builds() -> None:
    #* Before anything runs: not when a user first runs the command.
    def command(*, n: int = "many") -> None: ...  # type: ignore[assignment]

    with pytest.raises(KremyDefinitionError) as caught:
        Main(command)
    assert str(caught.value) == (
        "command: the default of n doesn't fit its annotation: expected type: 'int', got type 'str'. Fix the default"
        )


def test_required_parameters_dont_stop_the_build() -> None:
    def deploy(tag: str, /, *, token: str) -> None: ...

    Main(deploy)


def test_building_reads_no_argv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["prog", "--nonsense"])
    Main(greet)


# ── running: the result printed ───────────────────────────────────────────────────────────────

def test_result_printed(capsys: pytest.CaptureFixture[str]) -> None:
    cli = Main(greet)
    assert cli(["Ana", "2", "--loud"]) == EXIT_OK
    assert capsys.readouterr().out == "HELLO ANA! HELLO ANA!\n"


def test_none_prints_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    def quiet() -> None:
        return None

    assert Main(quiet)([]) == EXIT_OK
    assert capsys.readouterr() == ("", "")


def test_a_str_result_is_printed_as_it_is(capsys: pytest.CaptureFixture[str]) -> None:
    def data() -> str:
        return "{'a': [1, 2]}\n  indented"

    assert Main(data)([]) == EXIT_OK
    assert capsys.readouterr().out == "{'a': [1, 2]}\n  indented\n"


def test_the_result_is_never_an_exit_code(capsys: pytest.CaptureFixture[str]) -> None:
    def three() -> int:
        return 3

    assert Main(three)([]) == EXIT_OK
    assert capsys.readouterr().out == "3\n"


def test_what_the_command_prints_itself(capsys: pytest.CaptureFixture[str]) -> None:
    def talk(name: str, /) -> None:
        print(f"hi {name}")

    assert Main(talk)(["Ana"]) == EXIT_OK
    assert capsys.readouterr().out == "hi Ana\n"


def test_async_def_is_run(capsys: pytest.CaptureFixture[str]) -> None:
    async def ping(host: str, /, *, count: int = 3) -> str:
        return f"{host} x{count}"

    assert Main(ping)(["example.org", "--count", "2"]) == EXIT_OK
    assert capsys.readouterr().out == "example.org x2\n"


def test_wrapped_async_def_is_run(capsys: pytest.CaptureFixture[str]) -> None:
    async def ping(host: str, /) -> str:
        return f"pong {host}"

    @functools.wraps(ping)
    def wrapper(*args: object, **kwargs: object) -> object:
        return ping(*args, **kwargs)  # type: ignore[arg-type]

    assert Main(wrapper)(["h"]) == EXIT_OK
    assert capsys.readouterr().out == "pong h\n"


def test_each_call_is_its_own_run(capsys: pytest.CaptureFixture[str]) -> None:
    cli = Main(greet)
    assert cli(["Ana"]) == EXIT_OK
    assert cli(["Bob", "--loud"]) == EXIT_OK
    assert capsys.readouterr().out == "Hello Ana\nHELLO BOB!\n"


# ── a wrong command line: 2, something on stderr ──────────────────────────────────────────────

@pytest.mark.parametrize(
    "argv",
    [
        [],                         # too few
        ["Ana", "1", "extra"],      # too many
        ["Ana", "--lound"],         # unknown flag
        ["Ana", "--loud=yes"],      # a switch with a value
        ["Ana", "two"],             # a value enforced refuses
        ],
    )
def test_a_wrong_line_gives_2(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    calls: list[object] = []

    def recorded(name: str, times: int = 1, /, *, loud: bool = False) -> None:
        calls.append(name)

    assert Main(recorded)(argv) == EXIT_USAGE
    out, err = capsys.readouterr()
    assert out == ""
    assert err.strip()
    assert calls == []                                  # the command never ran


# ── the app's own exception: its traceback, from its function down ────────────────────────────

def test_the_apps_exception_is_its_traceback(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ) -> None:
    monkeypatch.delenv("KREMY_DEBUG", raising = False)

    def broken(n: int, /) -> None:
        raise RuntimeError(f"broke on {n}")

    assert Main(broken)(["5"]) == 1
    out, err = capsys.readouterr()
    lines = err.splitlines()
    assert out == ""
    assert lines[0] == "Traceback (most recent call last):"
    #* the first frame is the app's: kremy's above it left out
    assert lines[1].startswith('  File "') and lines[1].endswith(", in broken")
    assert lines[-1] == "RuntimeError: broke on 5"
    #* No frame from kremy's own files; read by the package's folder, as the checkout's path may hold "kremy" too.
    package = str(Path(kremy.__file__).parent) + os.sep
    assert not [line for line in lines if line.startswith('  File "') and package in line], err


def test_an_invalid_data_error_from_the_app_is_not_a_usage_error() -> None:
    #* The check never calls the command: an InvalidDataError from inside it is the app's own.
    from enforced import InvalidDataError, validate

    @validate
    def strict(x: int) -> int:
        return x

    def command(n: int, /) -> None:
        strict("not an int")  # type: ignore[arg-type]

    assert Main(command)(["5"]) == 1                  # the app's: a traceback, never 2 and an ErrorDisplay


def test_str_raising_is_the_apps_bug(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.delenv("KREMY_DEBUG", raising = False)

    class Unprintable:
        def __str__(self) -> str:
            raise ValueError("no text")

    def command() -> Unprintable:
        return Unprintable()

    assert Main(command)([]) == 1
    lines = capsys.readouterr().err.splitlines()
    #* the app's function has no frame here (kremy called __str__ to print): from the first frame that isn't kremy's
    assert lines[1].endswith(", in __str__")
    assert lines[-1] == "ValueError: no text"


# ── Ctrl-C ────────────────────────────────────────────────────────────────────────────────────

def test_ctrl_c_gives_130_and_no_traceback(capsys: pytest.CaptureFixture[str]) -> None:
    def waits() -> None:
        raise KeyboardInterrupt

    assert Main(waits)([]) == EXIT_INTERRUPTED
    assert capsys.readouterr() == ("", "\n")


# ── cli(): sys.argv, and sys.exit with the code ───────────────────────────────────────────────

def test_cli_reads_sys_argv_and_exits(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["greet.py", "Ana", "--loud"])
    with pytest.raises(SystemExit) as caught:
        Main(greet)()
    assert caught.value.code == EXIT_OK
    assert capsys.readouterr().out == "HELLO ANA!\n"


def test_cli_exits_with_2_for_a_wrong_line(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["greet.py"])
    with pytest.raises(SystemExit) as caught:
        Main(greet)()
    assert caught.value.code == EXIT_USAGE


def test_cli_exits_with_130_for_ctrl_c(monkeypatch: pytest.MonkeyPatch) -> None:
    def waits() -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(sys, "argv", ["waits.py"])
    with pytest.raises(SystemExit) as caught:
        Main(waits)()
    assert caught.value.code == EXIT_INTERRUPTED


def test_a_list_given_is_not_sys_argv(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["greet.py", "Zed"])
    assert Main(greet)(["Ana"]) == EXIT_OK
    assert capsys.readouterr().out == "Hello Ana\n"


# ── the program's name, and the help's stand-in ───────────────────────────────────────────────

@pytest.mark.parametrize(
    ("argv0", "name"),
    [
        ("app.py", "python3 app.py"),
        ("tools/app.py", "python3 tools/app.py"),
        ("/home/me/mytool/__main__.py", "python3 -m mytool"),
        ("/home/me/venvs/tools/bin/mycli", "mycli"),
        ("mycli", "mycli"),
        #* sys can't tell: "" (the caller falls back to the function's name)
        ("-c", ""),
        ("", ""),
        ("-", ""),
        ],
    )
def test_program_name(argv0: str, name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    #* never the interpreter's full path (2026-11-29)
    monkeypatch.setattr(sys, "argv", [argv0])
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys, "executable", "/venv/bin/python")
    assert program_as_typed() == name


def test_program_name_with_no_argv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", [])
    assert program_as_typed() == ""


@pytest.mark.parametrize(
    ("platform", "argv0", "name"),
    [
        ("win32", "app.py", "python app.py"),
        ("win32", "C:\\tools\\mytool\\__main__.py", "python -m mytool"),
        ("darwin", "app.py", "python3 app.py"),
        ("linux", "app.py", "python3 app.py"),
        ],
    )
def test_program_name_on_each_platform(platform: str, argv0: str, name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", [argv0])
    monkeypatch.setattr(sys, "platform", platform)
    assert program_as_typed() == name


_PATHS = [
    "app.py", "tools/app.py", "./app.py", "tools//app.py", "tools/./app.py", "tools/../app.py", "tools/", "/", "//x/y",
    "/home/me/mytool/__main__.py", "__main__.py", ".py", "..", "a/..", "mycli", ".hidden",
    "C:\\tools\\mytool\\__main__.py", "C:app.py", "C:", "C:\\", "\\\\server\\share", "\\\\server\\share\\a\\b.py",
    "tools\\app.py", "a\\b/c", "\\x\\",
    ]


@pytest.mark.parametrize("path", _PATHS)
def test_a_path_s_parts_are_pathlib_s(path: str) -> None:
    #* The program's name is read without pathlib (a module more to start): its parts must be pathlib's, on each.
    posix, windows = PurePosixPath(path), PureWindowsPath(path)
    assert path_parts(path, windows = False) == [part for part in posix.parts if part != posix.anchor]
    assert path_parts(path, windows = True) == [part for part in windows.parts if part != windows.anchor]


@pytest.mark.parametrize(("platform", "argv0", "name", "word"), [
    ("linux", "my dir/app.py", "python3 'my dir/app.py'", "app.py"),
    ("linux", "dir/my app.py", "python3 'dir/my app.py'", "my app.py"),
    ("linux", "it's/it's.py", "python3 'it'\"'\"'s/it'\"'\"'s.py'", "it's.py"),
    ("linux", "/bin/my cli", "'my cli'", "my cli"),
    ("win32", "C:\\my dir\\app.py", 'python "C:\\my dir\\app.py"', "app.py"),
    ("win32", "C:\\dir\\my app.py", 'python "C:\\dir\\my app.py"', "my app.py"),
    ])
def test_a_program_a_shell_would_split_is_quoted(
    platform: str,
    argv0: str,
    name: str,
    word: str,
    monkeypatch: pytest.MonkeyPatch,
    ) -> None:
    monkeypatch.setattr(sys, "argv", [argv0])
    monkeypatch.setattr(sys, "platform", platform)
    assert (program_as_typed(), program_file_name(name)) == (name, word)


def test_a_fix_line_quotes_the_program(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["my dir/my app.py"])
    monkeypatch.setattr(sys, "platform", "linux")
    assert Main(greet)(["Ana", "--lod"]) == 2
    assert capsys.readouterr().err == (
        "error: --lod is not a flag of my app.py\n"
        "write: python3 'my dir/my app.py' Ana --loud\n"
        "usage: python3 'my dir/my app.py' <name: text> [<times: int>] [--loud]\n"
        "see: python3 'my dir/my app.py' --help\n"
        )


@pytest.mark.parametrize("platform", ["win32", "linux"])
@pytest.mark.parametrize("path", _PATHS)
def test_the_program_s_name_is_pathlib_s(platform: str, path: str, monkeypatch: pytest.MonkeyPatch) -> None:
    pure = PureWindowsPath(path) if platform == "win32" else PurePosixPath(path)
    interpreter = "python" if platform == "win32" else "python3"
    if pure.name == "__main__.py":
        expected = f"{interpreter} -m {pure.parent.name}"
    elif pure.suffix == ".py":
        expected = f"{interpreter} {path if platform == 'win32' else shlex.quote(path)}"
    else:
        expected = pure.name if platform == "win32" or not pure.name else shlex.quote(pure.name)
    monkeypatch.setattr(sys, "argv", [path])
    monkeypatch.setattr(sys, "platform", platform)
    assert program_as_typed() == expected
    assert program_file_name(f"python3 {path}") == (pure.name or path)


@pytest.fixture
def plain_stdout(monkeypatch: pytest.MonkeyPatch) -> None:
    #* The help as rich draws it for a pipe: no colour, 100 wide, whatever the terminal running the tests is.
    monkeypatch.setenv("COLUMNS", "100")
    monkeypatch.delenv("FORCE_COLOR", raising = False)
    monkeypatch.delenv("TTY_COMPATIBLE", raising = False)


_GREET_HELP = """\
usage: {program} <name: text> [<times: int>] [--loud]

Say hello to NAME.

Arguments
  <name>   text  (required)
  <times>  int   (default: 1)

Flags
  --loud
"""


@pytest.mark.parametrize(
    ("argv0", "program"),
    [
        ("/home/me/venvs/tools/bin/mycli", "mycli"),
        ("app.py", "python3 app.py"),
        ("-c", "greet"),
        ],
    )
@pytest.mark.usefixtures("plain_stdout")
def test_help(argv0: str, program: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", [argv0])
    monkeypatch.setattr(sys, "platform", "linux")
    assert Main(greet)(["--help"]) == EXIT_OK
    assert capsys.readouterr() == (_GREET_HELP.format(program = program), "")


@pytest.mark.usefixtures("plain_stdout")
def test_help_for_a_variadic_and_no_flags(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def show(*services: str) -> None: ...

    monkeypatch.setattr(sys, "argv", ["mycli"])
    assert Main(show)(["-h"]) == EXIT_OK
    assert capsys.readouterr().out == "usage: mycli [<services: text>...]\n\nArguments\n  <services>...  text\n"


def test_help_never_runs_the_command(capsys: pytest.CaptureFixture[str]) -> None:
    calls: list[object] = []

    def command(name: str, /) -> None:
        calls.append(name)

    assert Main(command)(["Ana", "--help"]) == EXIT_OK
    assert calls == []




# ── run(): build and run at once, for a script ────────────────────────────────────────────────

def test_run_builds_runs_and_exits(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from kremy import run

    monkeypatch.setattr(sys, "argv", ["greet.py", "Ana", "--loud"])
    with pytest.raises(SystemExit) as caught:
        run(greet)
    assert caught.value.code == EXIT_OK
    assert capsys.readouterr().out == "HELLO ANA!\n"


def test_run_exits_with_2_for_a_wrong_line(monkeypatch: pytest.MonkeyPatch) -> None:
    from kremy import run

    monkeypatch.setattr(sys, "argv", ["greet.py"])
    with pytest.raises(SystemExit) as caught:
        run(greet)
    assert caught.value.code == EXIT_USAGE


def test_run_prints_a_refusal_without_a_traceback(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ) -> None:
    #* The developer's mistake (RefusalDisplay): the message and where the function is, no traceback, exit 1.
    from kremy import run

    monkeypatch.delenv("KREMY_DEBUG", raising = False)

    def main_app(name: str, cache: bool = True) -> None: ...

    with pytest.raises(SystemExit) as caught:
        run(main_app)
    assert caught.value.code == EXIT_FAILED
    here = Path(__file__).resolve().relative_to(Path.cwd().resolve()).as_posix()
    place = f"{here}:{main_app.__code__.co_firstlineno}"
    assert capsys.readouterr() == (
        "",
        "KremyDefinitionError: main_app: cache is a switch, and a switch's default must be False (typing it always "
        f"sets True): no_cache: bool = False\n  at {place}, in {main_app.__qualname__}\n",
        )


def test_main_called_directly_raises_with_the_public_name(tmp_path: Path) -> None:
    #* Main(...) raises as Python raises: the traceback names the class by kremy's public path, not kremy._spec.
    import subprocess

    script = tmp_path / "app.py"
    script.write_text("from kremy import Main\n\ndef main_app(cache: bool = True): ...\n\nMain(main_app)\n")
    done = subprocess.run([sys.executable, str(script)], capture_output = True, text = True)
    assert done.returncode == 1
    assert done.stderr.splitlines()[-1] == (
        "kremy.KremyDefinitionError: main_app: cache is a switch, and a switch's default must be False (typing it "
        "always sets True): no_cache: bool = False"
        )


def test_the_error_is_exported_from_kremy() -> None:
    import kremy

    assert kremy.KremyDefinitionError is KremyDefinitionError
    assert KremyDefinitionError.__module__ == "kremy"


def test_a_required_bool_positional_end_to_end(capsys: pytest.CaptureFixture[str]) -> None:
    #* Required: a switch can't make the user choose; each of enforced's eight spellings is read.
    def deploy(tag: str, force: bool, /) -> str:
        return f"{tag} force={force}"

    cli = Main(deploy)
    assert cli(["v1", "yes"]) == EXIT_OK
    assert cli(["v1", "off"]) == EXIT_OK
    assert capsys.readouterr().out == "v1 force=True\nv1 force=False\n"
    assert cli(["v1", "maybe"]) == EXIT_USAGE
    assert cli(["v1"]) == EXIT_USAGE


# ── a plain bool with a default is a switch, end to end (2026-11-29) ──────────────────────────

def test_a_plain_switch_end_to_end(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def main_app(x: str, switch: bool = False, times: int = 1) -> str:
        return f"{x} switch={switch} times={times}"

    cli = Main(main_app)
    assert cli(["a"]) == EXIT_OK
    assert cli(["a", "2", "--switch"]) == EXIT_OK
    assert cli(["--switch", "a"]) == EXIT_OK
    assert capsys.readouterr().out == "a switch=False times=1\na switch=True times=2\na switch=True times=1\n"
    assert cli(["a", "--switch=yes"]) == EXIT_USAGE
    monkeypatch.setattr(sys, "argv", ["mycli"])
    capsys.readouterr()
    assert cli(["--help"]) == EXIT_OK
    assert capsys.readouterr().out.splitlines()[0] == "usage: mycli <x: text> [<times: int>] [--switch]"


def test_a_positional_typed_by_name_end_to_end(capsys: pytest.CaptureFixture[str]) -> None:
    def hello(name: str, times: int = 1, *, loud: bool = False) -> str:
        return " ".join([f"HELLO {name.upper()}!" if loud else f"Hello {name}"] * times)

    cli = Main(hello)
    assert cli(["--times", "2", "--name", "Ana", "--loud"]) == EXIT_OK
    assert cli(["--name", "Ana", "2"]) == EXIT_OK
    assert capsys.readouterr().out == "HELLO ANA! HELLO ANA!\nHello Ana Hello Ana\n"


# ── a mutable default is never shared between runs ────────────────────────────────────────────

def test_a_function_s_mutable_default_is_fresh_each_run(capsys: pytest.CaptureFixture[str]) -> None:
    def f(*, tags: list[str] = []) -> object:
        tags.append("x")
        return repr(tags)                               # the list as Python writes it: each run's own

    cli = Main(f)
    assert (cli([]), cli([]), cli(["--tags", "a"])) == (0, 0, 0)
    assert capsys.readouterr().out == "['x']\n['x']\n['a', 'x']\n"


def test_a_positional_s_mutable_default_is_fresh_and_keeps_its_place(capsys: pytest.CaptureFixture[str]) -> None:
    def f(first: str = "one", seen: list[str] = [], /) -> object:
        seen.append(first)
        return repr(seen)

    cli = Main(f)
    assert (cli([]), cli([]), cli(["two"])) == (0, 0, 0)
    assert capsys.readouterr().out == "['one']\n['one']\n['two']\n"


def test_a_method_s_mutable_default_is_fresh(capsys: pytest.CaptureFixture[str]) -> None:
    from kremy import BaseApp

    class App(BaseApp):
        def add(self, *, seen: list[str] = []) -> object:
            seen.append("m")
            return repr(seen)

    cli = Main(App)
    assert (cli(["add"]), cli(["add"])) == (0, 0)
    assert capsys.readouterr().out == "['m']\n['m']\n"


def test_what_a_mutable_default_holds_is_fresh_too(capsys: pytest.CaptureFixture[str]) -> None:
    def f(*, rows: list = [[1]]) -> object:             # type: ignore[type-arg]
        rows[0].append(2)
        return repr(rows)

    cli = Main(f)
    assert (cli([]), cli([])) == (0, 0)
    assert capsys.readouterr().out == "[[1, 2]]\n[[1, 2]]\n"


def test_a_bytearray_default_is_fresh_each_run(capsys: pytest.CaptureFixture[str]) -> None:
    def f(*, data: Any = bytearray(b"a")) -> str:
        data.extend(b"b")
        return data.decode()

    cli = Main(f)
    assert (cli([]), cli([])) == (0, 0)
    assert capsys.readouterr().out == "ab\nab\n"


def test_a_private_default_is_handed_as_it_is(capsys: pytest.CaptureFixture[str]) -> None:
    #* The app's own (a sentinel, a cache): never copied, so `is` still finds it.
    missing = object()
    cache: dict[str, int] = {}

    def f(name: str, /, *, _token: object = missing, _cache: dict[str, int] = cache) -> str:
        _cache[name] = len(_cache)
        return f"{_token is missing} {_cache is cache}"

    cli = Main(f)
    assert (cli(["a"]), cli(["b"])) == (0, 0)
    assert capsys.readouterr().out == "True True\nTrue True\n"
    assert cache == {"a": 0, "b": 1}


def test_an_app_with_kremys_flags_can_be_sent_to_another_process(capsys: pytest.CaptureFixture[str]) -> None:
    """A pool of processes pickles what it is given to run: `pool.submit(cli, ["Ana"])`."""
    cli = Main(greet, version = "1.0", verbosity = True, log = True)
    assert pickle.loads(pickle.dumps(cli))(["Ana", "-v"]) == EXIT_OK
    assert capsys.readouterr().out == "Hello Ana\n"


@pytest.mark.parametrize("again", [copy.deepcopy, lambda cli: pickle.loads(pickle.dumps(cli))])
def test_a_copied_app_still_asks_for_what_is_required(
    again: Callable[[Main], Main],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    ) -> None:
    monkeypatch.setattr(sys, "argv", ["app"])
    assert again(Main(greet))([]) == EXIT_USAGE
    assert capsys.readouterr().err == (
        "error: app needs <name>\n"
        "write: app <name>\n"
        "usage: app <name: text> [<times: int>] [--loud]\n"
        "see: app --help\n"
        )


# ── what code passes in: enforced checks the arguments of an entry point ───────────────────────────────

@pytest.mark.parametrize("argv", ["Ana", ("Ana",), ["Ana", 3], [None], 3, {"a": 1}])
def test_a_call_with_the_wrong_argv_is_refused_by_enforced(argv: Any) -> None:
    with pytest.raises(InvalidDataError) as caught:
        Main(greet)(argv)
    assert "argv" in str(caught.value) and "Main.__call__" in str(caught.value)
