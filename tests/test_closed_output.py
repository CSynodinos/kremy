"""
Output whose reader has gone (`mycli | head`): the run ends without a word, with the exit code a shell gives `cat` and
`grep` there (141). A broken pipe of the app's own (a socket, a subprocess) keeps its traceback.
"""
from pathlib import Path
import os
import subprocess
import sys

import pytest

from kremy import Main
from kremy.testing import Runner


pytestmark = pytest.mark.skipif(sys.platform == "win32", reason = "the shell lines are POSIX's")

_APP = '''
from collections.abc import Iterator
import socket
import sys
from kremy import BaseApp, echo, run


class App(BaseApp):
    def items(self) -> Iterator[int]:
        yield from range(50_000)

    def text(self) -> str:
        return "x" * 200_000

    def small(self) -> str:
        return "small"

    def prints(self) -> None:
        for number in range(50_000):
            print(number)

    async def later(self) -> None:
        self.prints()

    def diagnostics(self) -> None:
        for number in range(50_000):
            echo(number, err = True)

    def leaves(self, code: int) -> None:
        print("leaving")
        sys.exit(code)

    def fails(self) -> None:
        raise RuntimeError("a fault")

    def sends(self) -> None:
        print("sending")
        ours, theirs = socket.socketpair()
        theirs.close()
        ours.send(b"x")


run(App, version = "1.0", log = True)
'''


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    (tmp_path / "app.py").write_text(_APP, encoding = "utf-8")
    return tmp_path


def _shell(line: str, folder: Path, **env: str) -> tuple[str, str]:
    """What a shell line prints and what it says on stderr, `$app` the app and `$python` the interpreter."""
    found = subprocess.run(
        ["bash", "-c", line],
        cwd = folder,
        env = {**os.environ, "app": f"{sys.executable} app.py", "python": sys.executable, **env},
        capture_output = True,
        text = True,
        timeout = 60,
        )
    return found.stdout, found.stderr


#* The app's exit code, not its reader's.
_CODE = 'echo "${PIPESTATUS[0]}"'


@pytest.mark.parametrize("line", [
    "items", "text", "small", "prints", "later", "leaves 0", "--help", "items --help", "--version",
    ])
@pytest.mark.parametrize("python", ["$python", "$python -u"])
def test_a_run_whose_output_is_read_by_nobody_ends_quietly(python: str, line: str, folder: Path) -> None:
    #* The reader is gone before the app starts to write: `true` reads nothing, and the app waits for it.
    assert _shell(f"(sleep 0.2; exec {python} app.py {line}) | true; {_CODE}", folder) == ("141\n", "")


def test_the_lines_read_before_the_reader_left_are_printed(folder: Path) -> None:
    assert _shell(f"$app items | head -2; {_CODE}", folder) == ("0\n1\n141\n", "")


def test_the_app_s_own_exit_code_is_kept(folder: Path) -> None:
    assert _shell(f"(sleep 0.2; exec $app leaves 3) | true; {_CODE}", folder) == ("3\n", "")


def test_a_wrong_line_and_a_fault_are_still_said_on_stderr(folder: Path) -> None:
    assert _shell(f"(sleep 0.2; exec $app small extra) | true; {_CODE}", folder) == ("2\n", (
        "error: \"app.py small\" takes no arguments: \"extra\" is one too many\n"
        "usage: python3 app.py small [--log <file>]\n"
        "see: python3 app.py small --help\n"
        ))
    code, said = _shell(f"(sleep 0.2; exec $app fails) | true; {_CODE}", folder)
    assert code == "1\n" and said.endswith("RuntimeError: a fault\n")


def test_a_broken_socket_of_the_app_s_keeps_its_traceback(folder: Path) -> None:
    #* Alone, and with the output's reader gone too.
    for line in (f"$app sends > /dev/null; {_CODE}", f"(sleep 0.2; exec $app sends) | true; {_CODE}"):
        code, said = _shell(line, folder)
        assert code == "1\n"
        assert said.startswith("Traceback (most recent call last):\n")
        assert said.endswith("BrokenPipeError: [Errno 32] Broken pipe\n") and "ours.send(b\"x\")" in said
        assert "Exception ignored" not in said


def test_the_standard_error_s_reader_gone_is_the_same(folder: Path) -> None:
    assert _shell(f"$app diagnostics 2>&1 | head -1; {_CODE}", folder) == ("0\n141\n", "")
    #* A wrong line keeps its exit code, said to nobody: a reader that left, and a standard error closed.
    assert _shell(f"{{ sleep 0.2; $app nope; }} 2>&1 >/dev/null | true; {_CODE}", folder) == ("2\n", "")
    assert _shell(f"$app nope 2>&-; {_CODE}", folder) == ("2\n", "")


def test_a_closed_standard_output_is_no_error(folder: Path) -> None:
    assert _shell(f"$app small >&-; {_CODE}", folder) == ("0\n", "")


def test_debug_shows_where_the_output_broke(folder: Path) -> None:
    code, said = _shell(f"$app prints | head -1 >/dev/null; {_CODE}", folder, KREMY_DEBUG = "1")
    assert code == "141\n"
    assert "    print(number)\n" in said and said.endswith("BrokenPipeError: [Errno 32] Broken pipe\n")


def test_the_log_says_why_the_run_stopped(folder: Path) -> None:
    assert _shell(f"$app prints --log run.log | head -1; {_CODE}", folder) == ("0\n141\n", "")
    assert (folder / "run.log").read_text(encoding = "utf-8").endswith(
        " ERROR kremy.log.stderr: stopped: what read the output closed it\n"
        )


def test_in_the_runner_a_broken_pipe_is_the_app_s_own() -> None:
    def send() -> None:
        raise BrokenPipeError(32, "Broken pipe")

    result = Runner(Main(send)).invoke("")
    assert result.exit_code == 1
    assert result.stderr.endswith("BrokenPipeError: [Errno 32] Broken pipe\n")


class _OnlyWrites:
    """A stream of the developer's own: `write` is all `print` asks of one."""

    def __init__(self) -> None:
        self.text = ""

    def write(self, text: str) -> int:
        self.text += text
        return len(text)


def test_a_stream_that_only_writes_is_enough(monkeypatch: pytest.MonkeyPatch) -> None:
    def greet(name: str) -> str:
        return f"hello {name}"

    out, err = _OnlyWrites(), _OnlyWrites()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    cli = Main(greet)
    assert cli(["Ana"]) == 0
    assert cli([]) == 2
    assert out.text == "hello Ana\n"
    assert err.text == (
        "error: app needs <name>\nwrite: app <name>\nusage: app <name: text>\nsee: app --help\n"
        )
