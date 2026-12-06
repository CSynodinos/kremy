"""
`Main`: puts an app together, then runs it from a command line.

Building is separate from running: `Main(greet)` describes and checks the app (nothing reads argv), and calling the
result runs one command line: scan, bind, call, print. `PLAN_function_app.md`, M4: the minimum, for a function app.
"""
from ._bind import BoundCall, ValueProblems, bind_parameters
from ._scan import ScannedCommand, UsageProblem, scan_commandspec
from ._spec import CommandSpec, KremyDefinitionError, _get_function_label, get_function_spec
from collections.abc import Callable
from pathlib import PurePosixPath, PureWindowsPath
from typing import Final, NoReturn
import inspect
import sys


__all__ = ["Main", "run"]


#* The exit codes (`PLAN_cli.md`, "Displays"): what ran, the app refused (the developer's mistake), a wrong command
#* line, the shell's code for Ctrl-C.
EXIT_OK: Final[int] = 0
EXIT_DEFINITION: Final[int] = 1
EXIT_USAGE: Final[int] = 2
EXIT_INTERRUPTED: Final[int] = 130


class Main:
    """
    An app put together from a function (later a `BaseApp` class), ready to run.

    `cli = Main(greet)` builds: the spec is described and checked (`get_function_spec`), and the defaults are checked
    once against their annotations, so a bad default is found here, not when a user runs the command. `cli()` reads
    `sys.argv[1:]` and exits with the code; `cli([...])` returns the code (tests).

    Args:
        app (Callable): A `def` or `async def` function (decision 7).
        commands (list | None): Groups and command classes, for a class app only: given with a function, refused
            (an app with subcommands is a class).

    Raises:
        KremyDefinitionError: The function is refused (`get_function_spec`), a list is given with it, or a default
            doesn't fit its annotation.
    """

    def __init__(self, app: Callable[..., object], commands: list[object] | None = None, /) -> None:
        if commands is not None:
            raise KremyDefinitionError(
                f"Main({_get_function_label(app)}, [...]): a list of groups and commands is for a class app; a "
                "function is a single command. Remove the list, or make the app a class"
                )
        self._spec: CommandSpec = get_function_spec(app)
        _check_defaults(self._spec)
        return

    def __call__(self, argv: list[str] | None = None, /) -> int:
        """
        Run one command line.

        Args:
            argv (list[str] | None): The words after the program's name; `None` reads `sys.argv[1:]` and ends with
                `sys.exit` of the code.

        Returns:
            int: 0 when the command ran (its result printed), 2 for a wrong command line (`ErrorDisplay` on
                stderr), 1 for the app's own exception (`TracebackDisplay` on stderr, from the app's function down;
                whole with `KREMY_DEBUG`), 130 for Ctrl-C (a newline on stderr, no traceback). `sys.exit` in the app
                exits as it does anywhere.
        """
        words = sys.argv[1:] if argv is None else list(argv)
        try:
            code = self._run(words)
        except KeyboardInterrupt:
            #* Ctrl-C: no traceback, the shell's code (decision 8).
            sys.stderr.write("\n")
            code = EXIT_INTERRUPTED
        if argv is None:
            sys.exit(code)
        return code

    def _run(self, argv: list[str], /) -> int:
        """
        Scan, bind, call and print for one command line, and the exit code: the part of `__call__` that never exits.

        `--help` shows the help on stdout (`HelpDisplay`) and gives its code, 0.

        Args:
            argv (list[str]): The words after the program's name.
        """
        #* Only kremy's own steps are inside the try: an exception from the app's code is never taken for a usage one.
        scanned: ScannedCommand | None = None
        try:
            scanned = scan_commandspec(self._spec, argv)
            if scanned.help:
                from ._help import get_help_display     # only for the help: a command that runs never loads it
                display = get_help_display(self._spec, program = program_name() or _get_function_label(self._spec.target))
                print(display.render(), end = "")
                return display.exit_code
            bound = bind_parameters(self._spec, scanned)
        except (UsageProblem, ValueProblems) as problem:
            #* Only when something went wrong: a command that runs never loads the error displays (nor rich).
            from ._errors import RunContext, error_renderer
            context = RunContext(
                argv = tuple(argv),
                program = program_name() or _get_function_label(self._spec.target),
                target = self._spec.target,
                spec = self._spec,
                scanned = scanned,
                )
            display = error_renderer(problem, context)
            print(display.render(), end = "", file = sys.stderr)
            return display.exit_code
        try:
            _print_result(_call(self._spec, bound))
        except Exception as error:
            #* The app's own exception (an InvalidDataError from its code too): its traceback from its function
            #* down, exit 1. KeyboardInterrupt and SystemExit are no Exception: Ctrl-C gives 130, sys.exit its code.
            from ._errors import RunContext, traceback_display
            from ._kremy_env import KremyEnv, env_flag
            context = RunContext(
                argv = tuple(argv),
                program = program_name() or _get_function_label(self._spec.target),
                target = self._spec.target,
                spec = self._spec,
                scanned = scanned,
                debug = env_flag(KremyEnv.DEBUG),
                )
            display = traceback_display(error, context)
            print(display.render(), end = "", file = sys.stderr)
            return display.exit_code
        return EXIT_OK


def run(app: Callable[..., object], commands: list[object] | None = None, /) -> NoReturn:
    """
    Build the app and run it on `sys.argv` at once, then exit with the code: the way for a script.

    `run(greet)` is `Main(greet)()`. `Main` stays the object for what needs the app without running it: an entry
    point (`[project.scripts] mycli = "mycli.app:cli"`, with `cli = Main(greet)`), tests (`cli([...])` returns the
    code), and a class app's plugins (the owner, 2026-11-29).

    Args:
        app (Callable): A `def` or `async def` function (later a `BaseApp` class).
        commands (list | None): Groups and command classes, for a class app only (refused with a function).

    Raises:
        SystemExit: Always: with the exit code of the run, or 1 when the app is refused. A refusal is shown on
            stderr by `LibTracebackDisplay`: `KremyDefinitionError: <message>` and where the function is defined, no
            traceback unless `KREMY_DEBUG` is set.
    """
    try:
        cli = Main(app, commands)
    except KremyDefinitionError as error:
        #* The developer's mistake, shown for the developer: the message, where the definition is (LibTracebackDisplay).
        from ._errors import RunContext, error_renderer
        from ._kremy_env import KremyEnv, env_flag
        context = RunContext(
            argv = tuple(sys.argv[1:]),
            program = program_name(),
            target = app,
            debug = env_flag(KremyEnv.DEBUG),
            )
        display = error_renderer(error, context)
        print(display.render(), end = "", file = sys.stderr)
        sys.exit(display.exit_code)
    cli()   # call cli app
    raise AssertionError("unreachable: Main()() exits")    # for a type checker: Main.__call__ returns when given argv


def program_name() -> str:
    """
    How the program was started, as the user would type it again (decision 2, `PLAN_cli.md`, "The program's name").

    A script: the interpreter's usual command, then the script as given (`python3 app.py`; `python app.py` on
    Windows); a package's `__main__.py`: `python3 -m mytool`; an installed script: its file name (`mycli`). Never the
    interpreter's full path (the owner, 2026-11-29: it replaces `sys.executable`, "so users see which Python they
    call": the path made every usage line long, and a venv's path is noise to the user). Read when the app is
    called, never when `Main` builds.

    Returns:
        str: The name, or `""` when `sys` can't tell (`python -c`, an embedded interpreter, an empty
            `sys.argv[0]`): the caller falls back to the function's name.
    """
    started_as = sys.argv[0] if sys.argv else ""
    if started_as in ("", "-c", "-"):
        return ""
    #* Python's own command on each: python3 where python may be Python 2 or missing, python on Windows (the launcher).
    interpreter = "python" if sys.platform == "win32" else "python3"
    #* Read as the platform's own path (the same as Path there), so that each can be tested on the other.
    path = PureWindowsPath(started_as) if sys.platform == "win32" else PurePosixPath(started_as)
    if path.name == "__main__.py":
        return f"{interpreter} -m {path.parent.name}"
    if path.suffix == ".py":
        return f"{interpreter} {started_as}"
    return path.name


def _check_defaults(spec: CommandSpec, /) -> None:
    """
    Check every default against its annotation once, when `Main` builds (M3 found them only when the command ran).

    Args:
        spec (CommandSpec): The command.

    Raises:
        KremyDefinitionError: As `bind_parameters` raises it, for the first default its annotation refuses.
    """
    #* Nothing typed: enforced checks every default first and stops at a bad one; past them, only what is required
    #* and missing is left, which a build doesn't care about.
    try:
        bind_parameters(spec, ScannedCommand(command_sequence = spec.command_sequence))
    except ValueProblems:
        pass
    return


def _call(spec: CommandSpec, bound: BoundCall, /) -> object:
    """
    Call the command with its bound arguments: an `async def` through `asyncio.run`, a fresh event loop each time
    (called from inside a running loop, `asyncio.run` refuses it, and so does kremy).

    Args:
        spec (CommandSpec): The command; its `target` is called.
        bound (BoundCall): The arguments, from `bind_parameters`.

    Returns:
        object: What the command returned.
    """
    result = spec.target(*bound.args, **bound.kwargs)
    #* An async def gives a coroutine, a wrapped one too (functools.wraps around an async def): run it to its end.
    if inspect.iscoroutine(result):
        import asyncio                                  # only for an async command: a CLI starts for every command
        result = asyncio.run(result)
    return result


def _print_result(result: object, /) -> None:
    """
    Print what a command returned, Fire's way but never formatted: `print(str(result))`, nothing for `None`. If
    `str()` raises, that is the app's bug: `Main` shows its traceback (`TracebackDisplay`), exit 1.

    Args:
        result (object): What the command returned.
    """
    if result is not None:
        print(str(result))
    return
