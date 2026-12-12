from ._run.main import Main, disabled_plugins
from ._run.strict import STRICT_FAILURES
from ._classes import BaseApp
from contextlib import redirect_stdout, redirect_stderr
from enforced import enforce, dataclass, validate
from enforced.data_types import PositiveInt
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any, TextIO, Self, cast
import io
import os
import re
import shlex
import sys


#* A colour or style code (`ESC [ ... m`, and any other CSI sequence), and a link (`ESC ] ... ESC \\`, rich's).
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_DEFAULT_TERMINAL_STATE = False
_DEFAULT_TERMINAL_WIDTH = 80
_DEFAULT_APP_NAME = "app"

if TYPE_CHECKING:
    from ._app import Plugin


@dataclass(frozen = True)
class Result:
    """
    App invocation result.

    Attributes:
        exit_code (int): 0 when the command ran, 1 for the app's own error, 2 for a wrong command line, 130 for `Ctrl-C`,
            or what the app gave `sys.exit`.
        stdout (str): What was written to standard output.
        stderr (str): What was written to standard error.
        output (str): Both, in the order they were written.
    """
    exit_code: int
    stdout: str
    stderr: str
    output: str


@dataclass(frozen = True)
class Broken:
    """
    A plugin the app disabled, and why: the app runs without it, and its help lists it as broken.

    Attributes:
        name (str): The word it would be typed as: its class's command word (`name = ...`, else its class name), or
            its entry point's name when its class was never reached.
        distribution (str): The distribution it comes from; empty for a plugin given to `plugin_runner`.
        reason (str): What is wrong with it, ending with the fix.
    """
    name: str
    distribution: str
    reason: str


@enforce(deep = True)                                               # each word of a list too: `[None]` isn't "None"
class Runner:
    r"""
    Runs an app's command lines in this process, and captures what they write.

    The app is called as a user would call it. For the length of a run, `stdout`, `stderr`, `stdin`, the environment
    and `sys.argv[0]` are the run's own, and are put back afterwards. The arguments are checked by enforced: a wrong
    one is an `InvalidDataError`. Not thread-safe: the streams and the environment belong to the process.

        >>> from kremy import Main
        >>> from kremy.testing import Runner
        >>> def add(x: int, y: int) -> int:
        ...     return x + y
        >>> runner = Runner(Main(add))
        >>> result = runner.invoke(["2", 3])
        >>> result.exit_code, result.stdout
        (0, '5\n')
        >>> result = runner.invoke("2 three")
        >>> result.exit_code
        2
        >>> print(result.stderr, end = "")
        error: <y>: "three" is not an int
        usage: app <x: int> <y: int>
        see: app --help

    With `strict = True`, what each command returns is also checked against its return annotation, after the call
    (a generator's items as they are printed): a command returning `"5"` for `-> int` makes `invoke` raise enforced's
    `InvalidDataError`, so the test fails. Only a run in the runner checks; the app run from a terminal never does.
    A fixture parametrised on it runs every test both ways.

    Args:
        cli (Main): The app, as `Main(...)` built it.
        program (str): What the app is started as, which its messages name (`app`, never the path of the test runner).
        strict (bool): Check what each command returns against its return annotation.
    """

    def __init__(self, cli: Main, program: str = _DEFAULT_APP_NAME, strict: bool = False) -> None:
        self.__cli = cli
        self.__program = program
        self.__strict = strict
        return

    @property
    def broken_plugs(self) -> tuple[Broken, ...]:
        """The plugins the app disabled, each with its reason; empty when every plugin loaded (or the app has none)."""
        return tuple(
            Broken(name = plugin.typed, distribution = plugin.distribution, reason = plugin.reason)
            for plugin in disabled_plugins(self.__cli)
            )

    def invoke(
        self,
        argv: Sequence[str | int | float] | str,
        *,
        stdin: str = "",
        env: dict[str, Any] | None = None,
        terminal: bool = _DEFAULT_TERMINAL_STATE,
        width: PositiveInt = _DEFAULT_TERMINAL_WIDTH
        ) -> Result:
        """
        Run one command line, and return what happened.

        Args:
            argv (Sequence[str | int | float] | str): The words after the program's name: a list (numbers are written as
                text), or one text split as a shell splits it (`"deploy run v1.4"`).
            stdin (str): What the app reads from standard input.
            env (dict[str, Any] | None): Environment variables set for the run, put back afterwards; a value of `None`
                removes the variable.
            terminal (bool): Run as in a terminal: the displays are boxed and coloured, and the output keeps its colour
                codes (`plain_text` takes them out). `False` is a pipe: plain text, as a log shows it.
            width (PositiveInt): The width in columns that the displays are drawn for.

        Returns:
            Result: The exit code and what was written. `sys.exit(n)` in the app is the code `n`.

        Raises:
            InvalidDataError: An argument of the wrong type; with `strict`, a command's result its annotation doesn't
                allow (raised once the run is over: the run itself shows it as the app's error, exit code 1).
        """
        passed_argv = shlex.split(argv) if isinstance(argv, str) else [str(i) for i in argv]
        sandbox_cfg: dict[str, Any] = {
            "env": env,
            "program": self.__program,
            "terminal": terminal,
            "width": width,
            "stdin": stdin,
            }
        failures: list[BaseException] | None = [] if self.__strict else None
        token = STRICT_FAILURES.set(failures)
        try:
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
                    output = sandbox.get_output(),
                    )
        finally:
            STRICT_FAILURES.reset(token)
        if failures:
            raise failures[0]
        return result


@validate(deep = True)
def plugin_runner(
    app: type[BaseApp],
    plugins: Sequence[type | Callable[[], object] | tuple[str, object]],
    *,
    version: str | None = None,
    verbosity: bool = False,
    log: bool = False,
    depth: int | None = None,
    program: str = _DEFAULT_APP_NAME,
    strict: bool = False,
    ) -> Runner:
    r"""
    A `Runner` for an app with the given plugins added, as their entry points would add them, with nothing installed:
    a plugin's own tests need no packaging. Each plugin is checked exactly as `Main` checks an installed one, so a test
    sees what a user would; one it disables is in the runner's `broken_plugs`, with its reason.

        >>> from kremy import BaseApp
        >>> from kremy.plugins import PluginCommand
        >>> from kremy.testing import plugin_runner
        >>> class Shop(BaseApp):
        ...     def status(self) -> str:
        ...         return "up"
        >>> class Ping(PluginCommand[Shop]):
        ...     "Answer."
        ...     def __call__(self) -> str:
        ...         return "pong"
        >>> runner = plugin_runner(Shop, [Ping])
        >>> runner.broken_plugs
        ()
        >>> runner.invoke("ping").stdout
        'pong\n'

    Args:
        app (type[BaseApp]): The app the plugins go into.
        plugins (Sequence[type | Callable[[], object] | tuple[str, object]]): Each plugin as an entry point names it:
            the class, or a factory that returns one; `(name, plugin)` when the entry point's name matters (it names
            the plugin in a message: `plugin "cache"`). Without one, the name is the class's (or the factory's) in
            lower case.
        version (str | None): The app's version, as `Main(..., version = ...)` takes it.
        verbosity (bool): As `Main(..., verbosity = ...)`.
        log (bool): As `Main(..., log = ...)`.
        depth (int | None): As `Main(..., depth = ...)`.
        program (str): What the app is started as, which its messages name.
        strict (bool): As `Runner(..., strict = ...)`.

    Returns:
        Runner: The app with the plugins, ready to `invoke`.

    Raises:
        InvalidDataError: An argument of the wrong type.
        KremyDefinitionError: The app itself is refused (a plugin never is: it is disabled).
    """
    from ._app import Plugin

    given: list[Plugin] = []
    for item in plugins:
        if isinstance(item, tuple):
            name, loaded = cast("tuple[str, object]", item)
            given.append(Plugin(name = name, distribution = "", loaded = loaded))
        else:
            given.append(Plugin(name = _plugin_name(item), distribution = "", loaded = item))
    cli = _MainWithPlugins(
        app,
        tuple(given),
        version = version,
        verbosity = verbosity,
        log = log,
        depth = depth,
        )
    return Runner(cli, program = program, strict = strict)


def _plugin_name(loaded: object) -> str:
    """The name an entry point would have for a plugin: its class's or factory's name, in lower case."""
    return str(getattr(loaded, "__name__", "plugin")).lower()


class _MainWithPlugins(Main):
    """`Main` with the plugins given in place of the entry points'."""

    def __init__(
        self,
        app: type[BaseApp],
        plugins: "tuple[Plugin, ...]",
        *,
        version: str | None,
        verbosity: bool,
        log: bool,
        depth: int | None,
        ) -> None:
        self.__plugins = plugins
        super().__init__(app, version = version, verbosity = verbosity, log = log, depth = depth)
        return

    def _given_plugins(self) -> "tuple[Plugin, ...]":
        return self.__plugins


@validate
def plain_text(t: str) -> str:
    """The text without its colour, style and link codes, every other character as it was (a terminal run's output)."""
    return _ANSI.sub("", t)


class _TestRunnerSandbox:
    """Context sandbox for capturing raw output from an instance of `Main`.

    Args:
        env (dict[str, Any] | None): Environment variables to set for the CLI command. If None, the current environment is used.
        program (str): The name of the program as it should appear in `sys.argv[0]`. Defaults to `app`.
        terminal (bool): Whether to simulate a terminal environment. Defaults to `False`.
        width (int): The terminal width if terminal is True. Defaults to `80`.
        stdin (str): The input to provide to the CLI command via stdin. Defaults to an empty string.

    Context:
        * Environemnt
        * Standard streams (stdin, stdout, stderr)
        * Terminal simulation switch
        * Terminal width (if terminal simulation is enabled)
        * Program name as it should appear in `sys.argv[0]`

    Methods:
        * `get_stdout()`: Returns the captured standard output.
        * `get_stderr()`: Returns the captured standard error.
        * `get_output()`: Returns the combined output of stdout and stderr.

    Not threadsafe, touches global os.environ with no lock
    """

    def __init__(
        self,
        env: dict[str, Any] | None = None,
        program: str = _DEFAULT_APP_NAME,
        terminal: bool = _DEFAULT_TERMINAL_STATE,
        width: int = _DEFAULT_TERMINAL_WIDTH,
        stdin: str = "",
        ) -> None:
        assert env is None or isinstance(env, dict), "env must be a dictionary or None"
        self.__program = program
        self.__terminal = terminal
        self.__width = width
        self.__env = env
        self.__env_bak = {}
        self.__argv_bak: list[str] = sys.argv
        self.__stdin_bak: TextIO | Any = sys.stdin
        self.__output = io.StringIO()                       # both streams, in the order they were written
        self.__stdin = _Stream(terminal, stdin)
        self.__stdout = _Stream(terminal, shared = self.__output)
        self.__stderr = _Stream(terminal, shared = self.__output)
        return

    def __enter__(self) -> Self:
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
        self.__stdin_bak = sys.stdin
        sys.stdin = self.__stdin
        self._stdout_sink = redirect_stdout(self.__stdout)
        self._stderr_sink = redirect_stderr(self.__stderr)
        self._stdout_sink.__enter__()
        self._stderr_sink.__enter__()
        return self

    def __exit__(self, exc_type: type | None, exc_val: BaseException | None, exc_tb: Any) -> None:
        sys.argv = self.__argv_bak
        os.environ.clear()
        os.environ.update(self.__env_bak)
        self._stderr_sink.__exit__(exc_type, exc_val, exc_tb)
        self._stdout_sink.__exit__(exc_type, exc_val, exc_tb)
        sys.stdin = self.__stdin_bak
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
        return

    def get_stdout(self) -> str: return self.__stdout.getvalue()
    def get_stderr(self) -> str: return self.__stderr.getvalue()
    def get_output(self) -> str: return self.__output.getvalue()


class _Stream(io.StringIO):
    """
    A stream in memory that answers `isatty()` as the test asked (a terminal, or a pipe). It holds `text` to be read
    (stdin), or, given `shared`, also writes everything to it, so two streams keep the order they were written in.
    """

    def __init__(self, terminal: bool, text: str = "", shared: io.StringIO | None = None) -> None:
        super().__init__(text)
        self.__terminal = terminal
        self.__shared = shared
        return

    def write(self, text: str) -> int:
        if self.__shared is not None:
            self.__shared.write(text)
        return super().write(text)

    def isatty(self) -> bool:
        """Return whether this stream is a terminal."""
        return self.__terminal
