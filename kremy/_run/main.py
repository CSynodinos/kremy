"""
`Main`: puts an app together, then runs it from a command line.

Building is separate from running: `Main(greet)` or `Main(App)` describes and checks the app (nothing
reads argv), and calling the result runs one command line: scan, bind, call, print.
"""
from .call import call
from .program import program_name, program_word
from .._values.bind import ValueProblems, bind_parameters, check_layer_defaults
from .._classes import BaseApp, CommandGroup
from .._errors import Fail, UsageError
from .._printing.returns import check_return
from .._scan import ScannedCommand, UsageProblem, plugin_on_path, scan_app, scan_commandspec
from .._main_flags.version import (
    FromDistribution,
    asks_for_version,
    check_version_free,
    checked_version,
    distribution_of,
    ensure_no_version_entries,
    refuse_version_value,
    )
from .._main_flags.verbosity import (
    check_flags_verbosity_free,
    check_node_verbosity_free,
    check_verbosity_free,
    restore,
    set_level,
    with_verbosity_flag,
    )
from .._spec import (
    DEEPEST,
    AppSpec,
    BrokenPlugin,
    GroupSpec,
    LayerSpec,
    CommandSpec,
    KremyDefinitionError,
    every_command,
    function_label,
    get_function_spec,
    )
from collections.abc import Callable
from dataclasses import replace
from typing import TYPE_CHECKING, Final, NoReturn, cast
from enforced import validate
import sys

if TYPE_CHECKING:
    from .._app import Plugin


__all__ = ["Main", "disabled_plugins", "run"]


#* The exit codes: what ran, the app refused (the developer's mistake), a wrong command line, the shell's for Ctrl-C.
EXIT_OK: Final[int] = 0
EXIT_DEFINITION: Final[int] = 1
EXIT_USAGE: Final[int] = 2
EXIT_INTERRUPTED: Final[int] = 130


class Main:
    """
    An app put together, ready to run: a function, or a `BaseApp` class with its groups (`groups = [...]` on the class).

    `cli = Main(greet)` or `cli = Main(App)` describes and checks everything, every default
    against its annotation included, so a mistake is found here, not when a user runs a command. Nothing reads argv
    while building. `cli()` reads `sys.argv[1:]` and exits with the code; `cli([...])` returns the code (tests).

    Args:
        app (Callable | type): A `def` or `async def` function, or a `BaseApp` subclass.
        version (str | FromDistribution | None): The app's version (`"1.4.0"`, `from_distribution("mycli")`, or
            `from_distribution()` for the distribution that holds the app):
            `--version` typed anywhere before `--` prints `mycli 1.4.0` and exits 0, and no flag may be typed
            `--version`. `None`: no `--version`.
        verbosity (bool): The app takes `-v`, `-vv`, `-vvv` and `--verbose`, kremy's: the level of the run, 0 to 3,
            is read by `echo` and on `self.kremy.verbose`. Then no flag or positional may be typed `--verbose` or
            `-v` or be named `v` or `verbose`, and no command or group may be named `verbose`. `False`: none of it.
        depth (int | None): For a class app, how many command words a command may be reached by (`shop deploy
            canary start` is 3): 1 to 8; `None` for 3. A group nested deeper is refused, with its path. Refused with a
            function.

    Raises:
        KremyDefinitionError: The app is refused, a group given as the app, a default doesn't fit its annotation,
            the version is neither text nor `from_distribution`, a flag would be typed `--version`, with verbosity a
            name clashes with `--verbose` or `-v`, or a depth out of 1 to 8 (or given with a function).
        InvalidDataError: `verbosity` isn't a `bool`, or `depth` isn't an `int` (enforced checks them, as it checks
            `cli(argv)`'s list of text).
    """

    def __init__(
        self,
        app: Callable[..., object] | type[BaseApp],
        *,
        version: str | FromDistribution | None = None,
        verbosity: bool = False,
        depth: int | None = None,
        ) -> None:
        self._check_options(verbosity, depth)
        if depth is not None:
            _validate_depth_range(depth)
        self._verbosity: bool = verbosity
        self._app: AppSpec | None = None
        self._plain_app: AppSpec | None = None
        self._version: str | FromDistribution | None = checked_version(version)
        if isinstance(app, type) and issubclass(app, BaseApp):
            from .._app import build_app_spec            # only for a class app: a function app never loads it
            #* The app's own class is checked before any plugin, so its fault is never blamed on a plugin; a plugin must
            #* pass everything the app does, on its own: one that doesn't is disabled, never the app.
            self._app = build_app_spec(
                app,
                plugins = self._given_plugins(),
                check_app = self._app_checker(verbosity),
                check = self._checker(verbosity),
                depth = depth if depth is not None else 3,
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
        if isinstance(app, type) and issubclass(app, CommandGroup):
            raise KremyDefinitionError(
                f"Main({app.__name__}): {app.__name__} is a group, which goes under an app: list it in the app's "
                f"groups = [...] (class App(BaseApp, groups = [{app.__name__}])), and give Main the app"
                )
        function = cast(Callable[..., object], app)
        if depth is not None:
            raise KremyDefinitionError(
                f"Main({function_label(function)}, depth = {depth}): the depth is for a class app's nested groups; a "
                "function is a single command. Remove it"
                )
        self._spec: CommandSpec = get_function_spec(function)
        _check_defaults(self._spec)
        check_return(self._spec.target)
        if self._version is not None:
            check_version_free(self._spec)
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
            check_version_free(command)
        check_return(command.target)
        return

    def _given_plugins(self) -> "tuple[Plugin, ...] | None":
        """
        The plugins to add instead of the entry points' (`kremy.testing.plugin_runner` gives them, so a plugin is tested
        with nothing installed); `None` reads the entry points.
        """
        return None

    def _app_checker(self, verbosity: bool) -> Callable[[LayerSpec], None]:
        """What the app's own class must pass (its flags' defaults, `--version`, verbosity), before any plugin."""
        def check_app(layer: LayerSpec) -> None:
            check_layer_defaults(layer)
            if self._version is not None:
                ensure_no_version_entries(layer.flags, layer.cls.__name__)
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
                ensure_no_version_entries(own, function_label(command.target), "a plugin's version")
            checked: set[type] = {node.layers[0].cls}     # the app's class: checked before any plugin
            for command in every_command({name: node}):
                self._check_command(command, checked)
            if verbosity:
                check_node_verbosity_free(name, node)
        return check

    @staticmethod
    @validate
    def _check_options(verbosity: bool, depth: int | None) -> None:
        """`Main`'s verbosity and depth, checked by enforced."""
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
        if self._version is not None and asks_for_version(argv) and not on_plugin:
            return self._show_version(argv, program)
        try:
            if self._version is not None and not on_plugin:
                refuse_version_value(argv, self._app if self._app is not None else self._spec)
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
                from .._help import get_help_display     # only for the help: a command that runs never loads it
                #* On a plugin's path `--version` is the plugin's: the app's is not listed there, it isn't valid there.
                plugin_version = self._plugin_has_version(scanned.command_sequence)
                display = get_help_display(
                    node,
                    program = program,
                    version = self._version is not None and not plugin_version,
                    plugin_version = plugin_version,
                    show_hidden = scanned.help_all,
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
            from .._errors import RunContext, error_renderer
            from .._kremy_env import KremyEnv, env_flag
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
            call(spec, bound)
        except Exception as error:
            #* The app's own exception (an InvalidDataError from its code too): its traceback from its function
            #* down, exit 1; Fail and UsageError, raised on purpose, their message. KeyboardInterrupt and SystemExit
            #* are no Exception: Ctrl-C gives 130, sys.exit its code.
            from .._errors import RunContext, error_renderer, traceback_display
            from .._kremy_env import KremyEnv, env_flag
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
            return None if has_version and asks_for_version(words) else scan(words)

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
                name = version.name if version.name is not None else distribution_of(self._target())
                try:
                    text = installed(name)
                except PackageNotFoundError:
                    written = f'"{name}"' if version.name is not None else ""
                    raise KremyDefinitionError(
                        f"Main(version = from_distribution({written})): the distribution {name} isn't installed, so its "
                        "version can't be read. Install it (pip install -e .), or give the version as text"
                        ) from None
            except KremyDefinitionError as refusal:
                from .._errors import RunContext, error_renderer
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
    *,
    version: str | FromDistribution | None = None,
    verbosity: bool = False,
    depth: int | None = None,
    ) -> NoReturn:
    """
    Build the app and run it on `sys.argv` at once, then exit with the code: the way for a script.

    `run(greet)` is `Main(greet)()`. `Main` stays the object for what needs the app without running it: an entry
    point (`[project.scripts] mycli = "mycli.app:cli"`, with `cli = Main(greet)`) and tests.

    Args:
        app (Callable | type): A `def` or `async def` function, or a `BaseApp` subclass.
        version (str | FromDistribution | None): The app's version, as for `Main`.
        verbosity (bool): The app takes `-v`, `-vv`, `-vvv` and `--verbose`, as for `Main`.
        depth (int | None): How many command words a command may be reached by, as for `Main`.

    Raises:
        SystemExit: Always: with the exit code of the run, or 1 when the app is refused (the refusal and where the
            definition is shown on stderr, its traceback only with `KREMY_DEBUG`).
    """
    try:
        cli = Main(app, version = version, verbosity = verbosity, depth = depth)
    except KremyDefinitionError as error:
        from .._errors import RunContext, error_renderer
        from .._kremy_env import KremyEnv, env_flag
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


def disabled_plugins(cli: "Main") -> tuple[BrokenPlugin, ...]:
    """The plugins `Main` disabled, each with its reason; none for a function app."""
    return cli._app.broken if cli._app is not None else ()      # pyright: ignore[reportPrivateUsage]


def _validate_depth_range(depth: int) -> None:
    """
    Refuse a depth no app can have: a command is at least one word, and kremy reads 8 at most.

    Raises:
        KremyDefinitionError: Out of 1 to 8.
    """
    if not 1 <= depth <= DEEPEST:
        raise KremyDefinitionError(
            f"Main(..., depth = {depth}): the depth counts a command's words, from 1 to {DEEPEST}. Give one in that "
            "range"
            )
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
