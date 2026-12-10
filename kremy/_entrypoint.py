"""
`Main`: puts an app together, then runs it from a command line.

Building is separate from running: `Main(greet)` or `Main(App, [Deploy])` describes and checks the app (nothing
reads argv), and calling the result runs one command line: scan, bind, call, print.
"""
from ._bind import BoundCall, ValueProblems, bind_parameters, check_layer_defaults
from ._classes import BaseApp, Command, CommandGroup, attach
from ._failures import Fail, UsageError
from ._returns import check_return
from ._scan import ScannedCommand, UsageProblem, plugin_on_path, scan_app, scan_commandspec
from ._verbosity import (
    check_flags_verbosity_free,
    check_node_verbosity_free,
    check_verbosity_free,
    restore,
    set_level,
    with_verbosity_flag,
    )
from ._spec import (
    AppSpec,
    GroupSpec,
    LayerSpec,
    Positional,
    CommandSpec,
    Flag,
    KremyDefinitionError,
    describe_object,
    every_command,
    function_label,
    get_function_spec,
    )
from collections.abc import Callable, Iterator
from contextlib import AbstractAsyncContextManager, AbstractContextManager
from dataclasses import dataclass, replace
from pathlib import PurePosixPath, PureWindowsPath
from typing import Final, NoReturn, cast
from enforced import validate
from enforced.data_types import NonEmptyStr
import inspect
import sys


__all__ = ["FromDistribution", "Main", "from_distribution", "run"]


#* The exit codes: what ran, the app refused (the developer's mistake), a wrong command line, the shell's for Ctrl-C.
EXIT_OK: Final[int] = 0
EXIT_DEFINITION: Final[int] = 1
EXIT_USAGE: Final[int] = 2
EXIT_INTERRUPTED: Final[int] = 130


@dataclass(frozen = True, slots = True)
class FromDistribution:
    """
    A version read from an installed distribution's metadata, only when `--version` is typed: a run never pays for
    reading it. Made by `from_distribution`.

    Args:
        name (str): The distribution's name, as `pip` knows it (`mycli`).
    """
    name: str


@validate
def from_distribution(name: NonEmptyStr) -> FromDistribution:
    """
    The version of an installed distribution, for `Main(..., version = from_distribution("mycli"))`: read from its
    metadata when `--version` is typed, so the version is written once, in `pyproject.toml`.

    Args:
        name (NonEmptyStr): The distribution's name (`mycli`).

    Returns:
        FromDistribution: What `Main` reads the version from.

    Raises:
        InvalidDataError: A name that isn't text, or is empty or only whitespace (enforced checks it).
    """
    return FromDistribution(name)


#* `--version` is kremy's when an app gives a version: typed alone, anywhere before `--`.
_VERSION: Final = "--version"


class Main:
    """
    An app put together, ready to run: a function, or a `BaseApp` class with its groups and command classes.

    `cli = Main(greet)` or `cli = Main(App, [Deploy, Status, Build])` describes and checks everything, every default
    against its annotation included, so a mistake is found here, not when a user runs a command. Nothing reads argv
    while building. `cli()` reads `sys.argv[1:]` and exits with the code; `cli([...])` returns the code (tests).

    Args:
        app (Callable | type): A `def` or `async def` function, or a `BaseApp` subclass.
        commands (list | None): For a class app, its `CommandGroup` and `Command` classes, or factories (callables
            with no arguments) returning one, each called once. Refused with a function.
        version (str | FromDistribution | None): The app's version (`"1.4.0"`, or `from_distribution("mycli")`):
            `--version` typed anywhere before `--` prints `mycli 1.4.0` and exits 0, and no flag may be typed
            `--version`. `None`: no `--version`.
        verbosity (bool): The app takes `-v`, `-vv`, `-vvv` and `--verbose`, kremy's: the level of the run, 0 to 3,
            is read by `echo` and on `self.kremy.verbose`. Then no flag or positional may be typed `--verbose` or
            `-v` or be named `v` or `verbose`, and no command or group may be named `verbose`. `False`: none of it.

    Raises:
        KremyDefinitionError: The app is refused, a list is given with a function, a default doesn't fit its
            annotation, the version is neither text nor `from_distribution`, a flag would be typed `--version`, or
            with verbosity a name clashes with `--verbose` or `-v`.
        InvalidDataError: `commands` isn't a list (enforced checks it, as it checks `cli(argv)`'s list of text).
    """

    def __init__(
        self,
        app: Callable[..., object] | type[BaseApp],
        commands: list[object] | None = None,
        *,
        version: str | FromDistribution | None = None,
        verbosity: bool = False,
        ) -> None:
        self._check_commands(commands, verbosity)
        self._verbosity: bool = verbosity
        self._app: AppSpec | None = None
        self._plain_app: AppSpec | None = None
        self._version: str | FromDistribution | None = _checked_version(version)
        if isinstance(app, type) and issubclass(app, BaseApp):
            from ._app import build_app_spec            # only for a class app: a function app never loads it
            #* The app's own class is checked before any plugin, so its fault is never blamed on a plugin; a plugin must
            #* pass everything the app does, on its own: one that doesn't is disabled, never the app.
            self._app = build_app_spec(
                app,
                commands,
                check_app = self._app_checker(verbosity),
                check = self._checker(verbosity),
                )
            checked: set[type] = {app}
            for name, node in self._app.commands.items():
                if name not in self._app.plugins:       # a plugin's were checked when it was added
                    for command in every_command({name: node}):
                        self._check_command(command, checked)
            self._plain_app = self._app
            if verbosity:
                check_verbosity_free(self._app)
                scanning = with_verbosity_flag(self._app)
                assert isinstance(scanning, AppSpec)
                self._app = scanning
            return
        if isinstance(app, type) and issubclass(app, (CommandGroup, Command)):
            kind = "group" if issubclass(app, CommandGroup) else "Command class"
            raise KremyDefinitionError(
                f"Main({app.__name__}): {app.__name__} is a {kind}, which goes in Main's list, under an app: "
                f"Main(App, [{app.__name__}])"
                )
        function = cast(Callable[..., object], app)
        if commands is not None:
            raise KremyDefinitionError(
                f"Main({function_label(function)}, [...]): a list of groups and commands is for a class app; a "
                "function is a single command. Remove the list, or make the app a class"
                )
        self._spec: CommandSpec = get_function_spec(function)
        _check_defaults(self._spec)
        check_return(self._spec.target)
        if self._version is not None:
            _check_version_free(self._spec)
        self._plain_spec: CommandSpec = self._spec
        if verbosity:
            check_verbosity_free(self._spec)
            scanning = with_verbosity_flag(self._spec)
            assert isinstance(scanning, CommandSpec)
            self._spec = scanning

        return

    def _check_command(self, command: CommandSpec, checked: set[type]) -> None:
        """What every command must pass: its defaults and its classes', its names free of kremy's, its return."""
        #* Each class's defaults once, then each command's own: not every class again for every command.
        for layer in command.layers:
            if layer.cls not in checked:
                checked.add(layer.cls)
                check_layer_defaults(layer)
        _check_defaults(replace(command, layers = (), flags = tuple(f for f in command.flags if f.of_class is None)))
        if self._version is not None:
            _check_version_free(command)
        check_return(command.target)
        return

    def _app_checker(self, verbosity: bool) -> Callable[[LayerSpec], None]:
        """What the app's own class must pass (its flags' defaults, `--version`, verbosity), before any plugin."""
        def check_app(layer: LayerSpec) -> None:
            check_layer_defaults(layer)
            if self._version is not None:
                _ensure_no_version_entries(layer.flags, layer.cls.__name__)
            if verbosity:
                check_flags_verbosity_free(layer.flags, layer.cls.__name__)
        return check_app

    def _checker(self, verbosity: bool) -> Callable[[str, CommandSpec | GroupSpec], None]:
        """Everything `_check_command` and verbosity check, for a plugin's command or group by its name."""
        def check(name: str, node: CommandSpec | GroupSpec) -> None:
            #* `--version` is kept on a plugin's path whatever its metadata says: a plugin that works without a version
            #* must not break the day it is installed with one.
            for command in every_command({name: node}):
                own = (*(f for f in command.flags if f.of_class is not command.layers[0].cls), *command.positionals)
                _ensure_no_version_entries(own, function_label(command.target), "a plugin's version")
            checked: set[type] = {node.layers[0].cls}     # the app's class: checked before any plugin
            for command in every_command({name: node}):
                self._check_command(command, checked)
            if verbosity:
                check_node_verbosity_free(name, node)
        return check

    @staticmethod
    @validate
    def _check_commands(commands: list[object] | None, verbosity: bool) -> None:
        """`Main`'s list and verbosity, checked by enforced (the classes in the list are checked by `Main` itself)."""
        return

    @validate(deep = True)
    def __call__(self, argv: list[str] | None = None) -> int:
        """
        Run one command line.

        Args:
            argv (list[str] | None): The words after the program's name; `None` reads `sys.argv[1:]` and ends with
                `sys.exit` of the code.

        Returns:
            int: 0 when the command ran (its result printed), 2 for a wrong command line, 1 for the app's own
                exception (its traceback on stderr), 130 for Ctrl-C. `sys.exit` in the app exits as anywhere.
        """
        words = sys.argv[1:] if argv is None else list(argv)
        previous = set_level(0)
        try:
            code = self._run(words)
        except KeyboardInterrupt:
            #* Ctrl-C: no traceback, the shell's code.
            sys.stderr.write("\n")
            code = EXIT_INTERRUPTED
        finally:
            restore(previous)
        if argv is None:
            sys.exit(code)
        return code

    def _run(self, argv: list[str]) -> int:
        """Scan, bind, call and print for one command line, and the exit code: the part of `__call__` that never exits."""
        #* Only kremy's own steps are inside the try: an exception from the app's code is never taken for a usage one.
        scanned: ScannedCommand | None = None
        spec: CommandSpec | None = None if self._app is not None else self._spec
        program = program_name() or self._fallback_name()
        #* `--version` on a plugin's path is the plugin's (the scanner reads it), never the app's.
        on_plugin = self._app is not None and plugin_on_path(self._app, argv) != ""
        if self._version is not None and _asks_for_version(argv) and not on_plugin:
            return self._show_version(argv, program)
        try:
            if self._version is not None and not on_plugin:
                _refuse_version_value(argv, self._app if self._app is not None else self._spec)
            if self._app is not None:
                scanned = scan_app(self._app, argv)
                node = self._app.node(scanned.command_sequence)
            else:
                assert spec is not None
                scanned = scan_commandspec(spec, argv)
                node = spec
            if scanned.version:
                print(scanned.version)
                return EXIT_OK
            if scanned.help:
                from ._help import get_help_display     # only for the help: a command that runs never loads it
                #* On a plugin's path `--version` is the plugin's: the app's is not listed there, it isn't valid there.
                plugin_version = self._plugin_has_version(scanned.command_sequence)
                display = get_help_display(
                    node,
                    program = program,
                    version = self._version is not None and not plugin_version,
                    plugin_version = plugin_version,
                    )
                print(display.render(), end = "")
                return display.exit_code
            assert isinstance(node, CommandSpec), "a scan that isn't for help ends at a command"
            spec = node
            #* The verbosity flag is kremy's: its level is set for the run, and the command is bound without it.
            set_level(cast(int, scanned.flags.pop("verbose", 0)) if self._verbosity else 0)
            if self._plain_app is not None:
                spec = cast(CommandSpec, self._plain_app.node(scanned.command_sequence))
            else:
                spec = self._plain_spec
            bound = bind_parameters(spec, scanned)
        except (UsageProblem, ValueProblems, KremyDefinitionError) as problem:
            #* Only when something went wrong: a command that runs never loads the error displays (nor rich). A
            #* KremyDefinitionError here is a TextTransform's transform returning what isn't its type.
            from ._errors import RunContext, error_renderer
            from ._kremy_env import KremyEnv, env_flag
            context = RunContext(
                argv = tuple(argv),
                program = program,
                target = spec.target if spec is not None else self._target(),
                spec = spec,
                scanned = scanned,
                rescan = self._rescan(),
                debug = env_flag(KremyEnv.DEBUG),
                )
            display = error_renderer(problem, context)
            print(display.render(), end = "", file = sys.stderr)
            return display.exit_code
        try:
            _call(spec, bound)
        except Exception as error:
            #* The app's own exception (an InvalidDataError from its code too): its traceback from its function
            #* down, exit 1; Fail and UsageError, raised on purpose, their message. KeyboardInterrupt and SystemExit
            #* are no Exception: Ctrl-C gives 130, sys.exit its code.
            from ._errors import RunContext, error_renderer, traceback_display
            from ._kremy_env import KremyEnv, env_flag
            context = RunContext(
                argv = tuple(argv),
                program = program,
                target = spec.target,
                spec = spec,
                scanned = scanned,
                debug = env_flag(KremyEnv.DEBUG),
                )
            #* A result that can't be printed is a refusal (KremyDefinitionError), at the command's definition.
            on_purpose = isinstance(error, (Fail, UsageError, KremyDefinitionError))
            display = error_renderer(error, context) if on_purpose else traceback_display(error, context)
            print(display.render(), end = "", file = sys.stderr)
            return display.exit_code
        return EXIT_OK

    def _rescan(self) -> Callable[[list[str]], object]:
        """How a fix line is read again before it is shown: as this app reads a line, `--version` first."""
        app, has_version = self._app, self._version is not None
        scan: Callable[[list[str]], object]
        if app is not None:
            scan = lambda words: scan_app(app, words)
        else:
            spec = self._spec
            scan = lambda words: scan_commandspec(spec, words)

        def rescan(words: list[str]) -> object:
            return None if has_version and _asks_for_version(words) else scan(words)

        return rescan

    def _show_version(self, argv: list[str], program: str) -> int:
        """
        Print the version (`mycli 1.4.0`) and give 0; a distribution that isn't installed is the developer's to fix:
        a refusal, 1.
        """
        version = self._version
        if isinstance(version, FromDistribution):
            from importlib.metadata import PackageNotFoundError, version as installed
            try:
                text = installed(version.name)
            except PackageNotFoundError:
                from ._errors import RunContext, error_renderer
                refusal = KremyDefinitionError(
                    f'Main(version = from_distribution("{version.name}")): the distribution {version.name} isn\'t '
                    "installed, so its version can't be read. Install it (pip install -e .), or give the version as text"
                    )
                display = error_renderer(refusal, RunContext(argv = tuple(argv), program = program, target = self._target()))
                print(display.render(), end = "", file = sys.stderr)
                return display.exit_code
        else:
            assert version is not None
            text = version
        print(f"{program_word(program)} {text}")
        return EXIT_OK

    def _plugin_has_version(self, path: tuple[str, ...]) -> bool:
        """Whether a path is a plugin's, whose distribution has a version: its help lists `--version`."""
        return self._app is not None and bool(path) and path[0] in self._app.plugin_versions

    def _target(self) -> Callable[..., object]:
        """What the app is: its function, or its class (a refusal's place)."""
        return self._app.target if self._app is not None else self._spec.target

    def _fallback_name(self) -> str:
        """The program's name when `sys` can't tell: the function's name, or the app class's in lower case."""
        if self._app is not None:
            return self._app.target.__name__.lower()
        return function_label(self._spec.target)


def run(
    app: Callable[..., object] | type[BaseApp],
    commands: list[object] | None = None,
    *,
    version: str | FromDistribution | None = None,
    verbosity: bool = False,
    ) -> NoReturn:
    """
    Build the app and run it on `sys.argv` at once, then exit with the code: the way for a script.

    `run(greet)` is `Main(greet)()`. `Main` stays the object for what needs the app without running it: an entry
    point (`[project.scripts] mycli = "mycli.app:cli"`, with `cli = Main(greet)`) and tests.

    Args:
        app (Callable | type): A `def` or `async def` function, or a `BaseApp` subclass.
        commands (list | None): Groups and command classes, for a class app only.
        version (str | FromDistribution | None): The app's version, as for `Main`.
        verbosity (bool): The app takes `-v`, `-vv`, `-vvv` and `--verbose`, as for `Main`.

    Raises:
        SystemExit: Always: with the exit code of the run, or 1 when the app is refused (the refusal and where the
            definition is shown on stderr, its traceback only with `KREMY_DEBUG`).
    """
    try:
        cli = Main(app, commands, version = version, verbosity = verbosity)
    except KremyDefinitionError as error:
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
    cli()
    raise AssertionError("unreachable: Main()() exits")    # for a type checker: Main.__call__ returns when given argv


def program_name() -> str:
    """
    How the program was started, as the user would type it again: a script as `python3 app.py` (`python app.py` on
    Windows), a package's `__main__.py` as `python3 -m mytool`, an installed script by its file name (`mycli`).
    Never the interpreter's full path: a venv's path is noise, and made every usage line long. Read when the app is
    called, never when `Main` builds.

    Returns:
        str: The name, or `""` when `sys` can't tell (`python -c`, an empty `sys.argv[0]`).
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


def program_word(program: str) -> str:
    """The program as a sentence names it: its last word's file name (`mycli`, `app.py`, `mytool` of `-m mytool`)."""
    last = program.split()[-1] if program.split() else program
    return (PureWindowsPath(last) if sys.platform == "win32" else PurePosixPath(last)).name or last


def _checked_version(version: object) -> str | FromDistribution | None:
    """
    `Main`'s `version`, checked: text that says something, `from_distribution(...)`, or `None`.

    Raises:
        KremyDefinitionError: Anything else, or empty text.
    """
    if version is None or isinstance(version, FromDistribution) or (isinstance(version, str) and version.strip()):
        return version
    given = "empty text" if isinstance(version, str) else describe_object(version)
    raise KremyDefinitionError(
        'Main(version = ...) takes the version as text ("1.4.0"), or from_distribution("mycli") to read it from the '
        f"installed package; got {given}"
        )


def _check_version_free(spec: CommandSpec) -> None:
    """
    Refuse a flag, or a positional typed by name, that would be typed `--version` while the app has a version.

    Raises:
        KremyDefinitionError: Naming it, with the fix.
    """
    _ensure_no_version_entries((*spec.flags, *spec.positionals), function_label(spec.target))
    return


def _ensure_no_version_entries(
    entries: tuple[Flag | Positional, ...],
    label: str,
    kept_for: str = "the app's version (Main(..., version = ...))",
    ) -> None:
    """`_check_version_free` for flags and positionals; `label` names a positional's owner."""
    for entry in entries:
        if entry.form == _VERSION:
            owner = entry.owner if isinstance(entry, Flag) else label
            raise KremyDefinitionError(
                f"{owner}: {entry.name} would be typed --version, which kremy keeps for {kept_for}. Rename it"
                )
    return


def _asks_for_version(argv: list[str]) -> bool:
    """Whether `--version` is typed before `--`, ahead of any help word (the first of them wins)."""
    end = argv.index("--") if "--" in argv else len(argv)
    asked = next((word for word in argv[:end] if word in (_VERSION, "--help", "-h")), None)
    return asked == _VERSION


def _refuse_version_value(argv: list[str], spec: CommandSpec | AppSpec) -> None:
    """
    `--version=x` before `--`, refused as `--help=x` is: it takes no value.

    Raises:
        UsageProblem: For the first one.
    """
    end = argv.index("--") if "--" in argv else len(argv)
    for word in argv[:end]:
        if word.startswith(f"{_VERSION}="):
            raise UsageProblem("help_value", word, spec, fix = _VERSION)
    return


def _check_defaults(spec: CommandSpec) -> None:
    """
    Check every default against its annotation once, when `Main` builds.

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


def _call(spec: CommandSpec, bound: BoundCall) -> None:
    """
    Run the command and print what it returns. For a class app, the objects along the path are made first, the app
    first, each with its flags; one that is a context manager is entered as it is made, and left, in reverse, once
    the result is printed (a generator's lines may still need what it opened). An `async def` runs through
    `asyncio.run`, a fresh event loop each time; with an async context manager on the path, the whole run is one.
    """
    if not spec.layers:
        args, kwargs = _with_fresh_defaults(spec, bound.args, bound.kwargs)
        _print_result(_awaited(spec.target(*args, **kwargs)), spec.target)
        return
    if any(_is_async_context(layer.cls) for layer in spec.layers):
        import asyncio
        asyncio.run(_call_async(spec, bound))
        return

    #* The ExitStack holds each synchronous context manager on the path open until the command has run and its result is
    #* printed, then exits them in reverse order (last entered, first left), even when the command raises. Entering is
    #* done as each object is made, so a manager that fails to enter stops the layers after it from being made.
    from contextlib import ExitStack
    with ExitStack() as stack:
        last: object = None
        for made in _layers_made(spec, bound):
            if _is_context(type(made)):
                stack.enter_context(cast(AbstractContextManager[object], made))
            last = made
        args, kwargs = _with_fresh_defaults(spec, (last, *bound.args), bound.kwargs)
        _print_result(_awaited(spec.target(*args, **kwargs)), spec.target)

    return


async def _call_async(spec: CommandSpec, bound: BoundCall) -> None:
    """`_call` for a path with an async context manager on it: one event loop enters, runs, prints and leaves."""
    from contextlib import AsyncExitStack
    async with AsyncExitStack() as stack:
        last: object = None
        for made in _layers_made(spec, bound):
            if _is_async_context(type(made)):
                await stack.enter_async_context(cast(AbstractAsyncContextManager[object], made))
            elif _is_context(type(made)):
                stack.enter_context(cast(AbstractContextManager[object], made))
            last = made
        args, kwargs = _with_fresh_defaults(spec, (last, *bound.args), bound.kwargs)
        result = spec.target(*args, **kwargs)
        if inspect.iscoroutine(result):
            result = await result
        _print_result(result, spec.target)
    return


def _layers_made(spec: CommandSpec, bound: BoundCall) -> Iterator[object]:
    """
    The objects along a class app's path, made one at a time, the app first, each with its flags (those typed,
    checked; the class's defaults for the rest) and its `self.kremy`: yielded as made, so each is entered before the
    next is made.
    """
    app: object | None = None
    for layer, values in zip(spec.layers, bound.layers):
        made = layer.cls(**values)
        app = app if app is not None else made
        attach(made, app)
        yield made


def _awaited(result: object) -> object:
    """What a command gave, run to its end when it is a coroutine (an `async def`, a wrapped one too)."""
    if inspect.iscoroutine(result):
        import asyncio                                  # only for an async command: a CLI starts for every command
        return asyncio.run(result)
    return result


def _is_context(cls: type) -> bool:
    """Whether a class is a context manager (`__enter__` and `__exit__`)."""
    return hasattr(cls, "__enter__") and hasattr(cls, "__exit__")


def _is_async_context(cls: type) -> bool:
    """Whether a class is an async context manager (`__aenter__` and `__aexit__`)."""
    return hasattr(cls, "__aenter__") and hasattr(cls, "__aexit__")


def _with_fresh_defaults(
    spec: CommandSpec,
    args: tuple[object, ...],
    kwargs: dict[str, object],
    ) -> tuple[tuple[object, ...], dict[str, object]]:
    """
    The arguments of a call with a copy of each mutable default not typed: left out, Python hands every run of one
    `Main` the same object, so `tags: list[str] = []` appended to in one run held it in the next.

    Only a `list`, `dict`, `set` or `bytearray` default is copied, and only a positional's or a flag's: a private
    parameter's default (a sentinel, a client) is the app's own. An optional positional before a copied one is given
    its own default, so the copy keeps its place. A class's flags need none of this: dataclasses refuse such a default.
    """
    public = {entry.name for entry in (*spec.positionals, *spec.flags)}
    try:
        bound = inspect.signature(spec.target).bind_partial(*args, **kwargs)
    except (TypeError, ValueError):
        return args, kwargs                             # no signature to read: called as typed
    parameters = list(bound.signature.parameters.values())
    fresh = {
        parameter.name for parameter in parameters
        if parameter.name in public and parameter.name not in bound.arguments
        and type(parameter.default) in _MUTABLE_DEFAULTS
        }
    if not fresh:
        return args, kwargs
    import copy

    by_place = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    last_placed = max((index for index, p in enumerate(parameters) if p.name in fresh and p.kind in by_place), default = -1)
    for index, parameter in enumerate(parameters):
        if parameter.name in bound.arguments or parameter.default is parameter.empty:
            continue
        if parameter.name in fresh:
            bound.arguments[parameter.name] = copy.deepcopy(parameter.default)
        elif parameter.kind in by_place and index < last_placed:
            bound.arguments[parameter.name] = parameter.default     # before a copied positional: its own default

    return bound.args, bound.kwargs


#* The defaults copied for each run: Python's mutable containers, the ones a command appends to.
_MUTABLE_DEFAULTS: Final = frozenset({list, dict, set, bytearray})


def _print_result(result: object, target: Callable[..., object]) -> None:
    """
    Print what a command returned: nothing for `None`, a `str` as it is, anything else by `_wording`'s rules, a line
    at a time (a generator's as it yields).

    Raises:
        KremyDefinitionError: A result whose text would be its repr, or a collection holding a collection.
    """
    if result is None:
        return
    if isinstance(result, str):
        print(result)
        return
    from ._wording import printed_lines

    for line in printed_lines(result, target):
        print(line, flush = True)
    return
