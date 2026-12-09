from ._entrypoint import Main
from contextlib import redirect_stdout, redirect_stderr
from enforced import enforce, dataclass
from enforced.data_types import PositiveInt
from typing import Any
import io
import os
import shlex
import sys


@dataclass
class Result:
    exit_code: int
    stdout: str
    stderr: str
    output: str


@enforce
class Runner:

    def __init__(self, cli: Main, program: str = "app") -> None:
        self.__cli = cli
        self.__program = program
        return

    def invoke(
        self,
        argv: list[str | int | float] | str,
        *,
        stdin: str = "",
        env: dict[str, Any] | None = None,
        terminal: bool = False,
        width: PositiveInt = 80
        ) -> Result:
        passed_argv = shlex.split(argv) if isinstance(argv, str) else [str(i) for i in argv]
        sandbox_cfg: dict[str, Any] = {
            "env": env,
            "program": self.__program,
            "terminal": terminal,
            "width": width
            }
        with _TestRunnerSandbox(**sandbox_cfg) as sandbox:
            try:
                exit_code: int = self.__cli(passed_argv) 
            except SystemExit as exit_event:    # sys.exit()
                if exit_event.code is None:
                    exit_code = 0
                elif isinstance(exit_event.code, int):
                    exit_code = exit_event.code
                else:
                    print(exit_event.code, file = sys.stderr)
                    exit_code = 1
            result = Result(
                exit_code = exit_code,
                stdout = sandbox.get_stdout(),
                stderr = sandbox.get_stderr(),
                output = "",
                )
        return result


def plain(text: str) -> str:
    """Remove all formatting from the text."""
    return text


class _TestRunnerSandbox:
    """Context manager to suppress and capture stdout and stderr. Not threadsafe, touches global os.environ with no lock"""

    def __init__(self, env: dict[str, Any] | None = None, program: str = "app", terminal: bool = False, width: int = 80):
        assert env is None or isinstance(env, dict), "env must be a dictionary or None"
        self.__program = program
        self.__terminal = terminal
        self.__width = width
        self.__env = env
        self.__env_bak = {}
        self.__argv_bak: list[str] = sys.argv
        self.__stdout = _Stream(terminal)
        self.__stderr = _Stream(terminal)
        return

    def __enter__(self):
        #* What kremy names the program by: `app` reads as `app`, never `python3 /path/to/app.py`.
        self.__argv_bak = sys.argv
        sys.argv = [self.__program]
        self.__env_bak = dict(os.environ)
        self.__set_terminal_env()
        if self.__env is not None:
            for k, v in self.__env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = str(v)
        self._stdout_sink = redirect_stdout(self.__stdout)
        self._stderr_sink = redirect_stderr(self.__stderr)
        self._stdout_sink.__enter__()
        self._stderr_sink.__enter__()
        return self

    def __exit__(self, exc_type: type | None, exc_val: BaseException | None, exc_tb: Any) -> None:
        sys.argv = self.__argv_bak
        os.environ.clear()
        os.environ.update(self.__env_bak)
        self._stdout_sink.__exit__(exc_type, exc_val, exc_tb)
        self._stderr_sink.__exit__(exc_type, exc_val, exc_tb)
        return

    def __set_terminal_env(self) -> None:
        """
        What rich reads to tell a terminal from a pipe, set as the test says, whatever the shell it runs from has set.
        A test's own `env` is applied after, so it can still ask for `NO_COLOR`.
        """
        for name in ("FORCE_COLOR", "TTY_COMPATIBLE", "TTY_INTERACTIVE"):
            os.environ.pop(name, None)                      # only the stream's isatty() decides
        if self.__terminal:
            for name in ("NO_COLOR", "COLORTERM"):
                os.environ.pop(name, None)
            os.environ["TERM"] = "xterm"                    # a terminal that has colours (rich takes "dumb" for none)
        os.environ["COLUMNS"] = str(self.__width)

    def get_stdout(self) -> str: return self.__stdout.getvalue()
    def get_stderr(self) -> str: return self.__stderr.getvalue()


class _Stream(io.StringIO):
    """A stream that writes to memory and answers `isatty()` as the test asked: a terminal, or a pipe."""

    def __init__(self, terminal: bool) -> None:
        super().__init__()
        self.__terminal = terminal

    def isatty(self) -> bool:
        return self.__terminal
