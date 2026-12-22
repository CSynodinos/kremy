"""
`kremy._errors.tracebacks`: the app's own traceback, from its function down; a refused definition's place; both
through a real run.
"""
from collections.abc import Callable
from pathlib import Path
import asyncio
import functools
import os
import subprocess
import sys

import pytest

from kremy import Main
from kremy._errors import RefusalDisplay, RunContext, TracebackDisplay, display_for
from kremy._errors.tracebacks import app_traceback, definition_place
from kremy._spec import KremyDefinitionError, build_function_spec
from cases.errors_cases import PROGRAM
from helpers import fresh_python


def _raised(fn: Callable[..., object], *args: object) -> BaseException:
    try:
        Main(fn)  # built as the app is
        from kremy._run.call import run_command
        from kremy._values.bind import BoundCall
        run_command(build_function_spec(fn), BoundCall(args = args, kwargs = {}))
    except Exception as error:
        return error
    raise AssertionError("no exception")


def test_the_traceback_starts_at_the_app_s_function() -> None:
    def deep(n: int) -> None:
        raise RuntimeError(f"no {n}")

    def command(n: int) -> None:
        deep(n)

    text = app_traceback(_raised(command, 3), command, debug = False)
    frames = [line for line in text.splitlines() if line.startswith('  File "')]
    assert [frame.rsplit(", in ", 1)[1] for frame in frames] == ["command", "deep"]
    assert text.splitlines()[-1] == "RuntimeError: no 3"


def test_with_debug_the_whole_traceback() -> None:
    def command() -> None:
        raise RuntimeError("x")

    text = app_traceback(_raised(command), command, debug = True)
    assert "in run_command\n" in text


def test_an_async_app_s_traceback_starts_at_its_coroutine() -> None:
    async def command() -> None:
        await asyncio.sleep(0)
        raise RuntimeError("async")

    text = app_traceback(_raised(command), command, debug = False)
    frames = [line for line in text.splitlines() if line.startswith('  File "')]
    assert [frame.rsplit(", in ", 1)[1] for frame in frames] == ["command"]


def test_a_wrapped_app_s_traceback_starts_at_its_wrapper() -> None:
    def inner(n: int) -> None:
        raise RuntimeError("wrapped")

    @functools.wraps(inner)
    def command(*args: object) -> None:
        return inner(*args)  # type: ignore[arg-type]

    text = app_traceback(_raised(command, 1), command, debug = False)
    frames = [line for line in text.splitlines() if line.startswith('  File "')]
    assert [frame.rsplit(", in ", 1)[1] for frame in frames] == ["command", "inner"]


def test_a_chained_exception_is_kept() -> None:
    def command() -> None:
        try:
            {}["key"]
        except KeyError as error:
            raise RuntimeError("lookup failed") from error

    text = app_traceback(_raised(command), command, debug = False)
    assert "KeyError: 'key'" in text
    assert "The above exception was the direct cause of the following exception:" in text
    assert text.splitlines()[-1] == "RuntimeError: lookup failed"


def test_a_traceback_display_renders_its_text() -> None:
    assert TracebackDisplay("Traceback\nX: y").render() == "Traceback\nX: y\n"
    assert TracebackDisplay("Traceback\nX: y\n").exit_code == 1


def test_the_place_of_a_definition() -> None:
    def wait() -> None: ...

    here = Path(__file__).resolve().relative_to(Path.cwd().resolve()).as_posix()
    assert definition_place(wait) == f"{here}:{wait.__code__.co_firstlineno}, in {wait.__qualname__}"
    #* nothing to name: a builtin, a partial, a callable object
    assert definition_place(print) == ""
    assert definition_place(functools.partial(wait)) == ""

    class Callable_:
        def __call__(self) -> None: ...

    assert definition_place(Callable_()) == ""
    #* nor to show: a class made with no source
    assert definition_place(type("Made", (), {})) == ""


def test_a_place_outside_the_working_directory_is_its_full_path(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    ) -> None:
    def wait() -> None: ...

    monkeypatch.chdir(tmp_path)
    line = wait.__code__.co_firstlineno
    assert definition_place(wait) == f"{Path(__file__).resolve()}:{line}, in {wait.__qualname__}"


def test_a_refusal_rendered() -> None:
    display = RefusalDisplay(message = "wait: the default is wrong. Fix it", place = "app.py:5, in wait")
    assert display.exit_code == 1
    assert display.render(width = 30, colour = False) == (
        #* never wrapped: copied into an editor or a search
        "KremyDefinitionError: wait: the default is wrong. Fix it\n"
        "  at app.py:5, in wait\n"
        )
    assert display.render(width = 80, colour = True).startswith("\x1b[1;31mKremyDefinitionError:\x1b[0m wait:")


def test_a_refusal_with_no_place_is_its_message_alone() -> None:
    display = RefusalDisplay(message = "wait: the default is wrong. Fix it", place = "")
    assert display.render(width = 80, colour = False) == "KremyDefinitionError: wait: the default is wrong. Fix it\n"


def test_a_refusal_with_debug_has_its_traceback() -> None:

    def wait(*, seconds: int = "ten") -> None: ...  # type: ignore[assignment]

    with pytest.raises(KremyDefinitionError) as caught:
        Main(wait)
    context = RunContext(argv = (), program = PROGRAM, target = wait, debug = True)
    display = display_for(caught.value, context)
    assert isinstance(display, RefusalDisplay)
    assert display.traceback.startswith("Traceback (most recent call last):")
    assert display.traceback.rstrip().endswith(str(caught.value))
    plain = display_for(caught.value, RunContext(argv = (), program = PROGRAM, target = wait))
    assert isinstance(plain, RefusalDisplay) and plain.traceback == ""


_CRASH = """
import sys
from kremy import Main

def command(n: int, /) -> None:
    raise RuntimeError(f"broke on {n}")

Main(command)()
"""

_REFUSED = """
from kremy import run

def wait(*, seconds: int = "ten") -> None: ...

run(wait)
"""


def _python(tmp_path: Path, source: str, *argv: str, debug: str | None = None) -> subprocess.CompletedProcess[str]:
    script = tmp_path / "app.py"
    script.write_text(source)
    return fresh_python(str(script), *argv, cwd = tmp_path, env = None if debug is None else {"KREMY_DEBUG": debug})


def test_a_crash_s_first_frame_is_the_app_s(tmp_path: Path) -> None:
    done = _python(tmp_path, _CRASH, "5")
    lines = done.stderr.splitlines()
    assert (done.returncode, done.stdout) == (1, "")
    assert lines[:2] == ["Traceback (most recent call last):", f'  File "{tmp_path / "app.py"}", line 6, in command']
    assert lines[-1] == "RuntimeError: broke on 5"


def test_a_crash_with_kremy_debug_shows_kremy_s_frames(tmp_path: Path) -> None:
    done = _python(tmp_path, _CRASH, "5", debug = "1")
    assert done.returncode == 1
    assert f"_run{os.sep}main.py" in done.stderr
    assert done.stderr.splitlines()[-1] == "RuntimeError: broke on 5"


def test_a_refusal_names_its_file_and_line(tmp_path: Path) -> None:
    done = _python(tmp_path, _REFUSED)
    assert (done.returncode, done.stdout) == (1, "")
    assert done.stderr.splitlines() == [
        "KremyDefinitionError: wait: the default of seconds doesn't fit its annotation: expected type: 'int', got "
        "type 'str'. Fix the default",
        "  at app.py:4, in wait",
        ]


def test_a_refusal_with_kremy_debug_has_its_traceback(tmp_path: Path) -> None:
    done = _python(tmp_path, _REFUSED, debug = "yes")
    assert done.returncode == 1
    assert "Traceback (most recent call last):" in done.stderr


def _traceback_of(argv: list[str], capsys: pytest.CaptureFixture[str], *, debug: bool = False) -> list[str]:
    from kremy import BaseApp, flag

    class Boom(BaseApp):
        verbose: bool = flag(default = False)

        def boom(self) -> None:
            raise RuntimeError("boom")

        async def later(self) -> None:
            raise RuntimeError("async boom")

        def assign(self) -> None:
            self.verbose = "yes"                    # type: ignore[assignment]

    sys.argv = ["app"]
    if debug:
        os.environ["KREMY_DEBUG"] = "1"
    try:
        assert Main(Boom)(argv) == 1
    finally:
        os.environ.pop("KREMY_DEBUG", None)
    return capsys.readouterr().err.splitlines()


@pytest.mark.parametrize(("argv", "line"), [
    (["boom"], 'raise RuntimeError("boom")'),
    (["later"], 'raise RuntimeError("async boom")'),
    (["assign"], 'self.verbose = "yes"                    # type: ignore[assignment]'),
    ])
def test_a_class_app_s_traceback_starts_at_its_own_line(argv: list[str], line: str, capsys: pytest.CaptureFixture[str]) -> None:
    lines = _traceback_of(argv, capsys)
    assert lines[0] == "Traceback (most recent call last):"
    assert lines[1].startswith('  File "') and lines[1].endswith(f", in {argv[0]}") and __file__ in lines[1], lines
    assert lines[2].strip() == line
    assert "enforced wrapper" not in "\n".join(lines)


def test_kremy_debug_still_shows_every_frame(capsys: pytest.CaptureFixture[str]) -> None:
    text = "\n".join(_traceback_of(["boom"], capsys, debug = True))
    assert "<enforced wrapper>" in text and f"_run{os.sep}main.py" in text


def test_a_decorator_of_the_app_s_own_still_starts_the_traceback(capsys: pytest.CaptureFixture[str]) -> None:
    def logged(fn: Callable[..., object]) -> Callable[..., object]:
        @functools.wraps(fn)
        def wrapper(*args: object, **kwargs: object) -> object:
            return fn(*args, **kwargs)
        return wrapper

    @logged
    def crash(n: int, /) -> None:
        raise RuntimeError(f"broke on {n}")

    sys.argv = ["app"]
    assert Main(crash)(["5"]) == 1
    lines = capsys.readouterr().err.splitlines()
    assert lines[1].endswith(", in wrapper") and lines[-1] == "RuntimeError: broke on 5"
