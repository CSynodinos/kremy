"""
`Main`: puts an app together, then runs it from a command line.

Building is separate from running: `Main(greet)` or `Main(App)` describes and checks the app (nothing
reads argv), and calling the result runs one command line: scan, bind, call, print.
"""
from .call import run_command
from .program import (
    EXIT_INTERRUPTED,
    EXIT_OK,
    EXIT_READER_GONE,
    program_as_typed,
    program_file_name,
    )
from .._values.bind import (
    BoundCall,
    ValueProblem,
    ValueProblems,
    bind_parameters,
    check_command_defaults,
    check_layer_defaults,
    )
from .._errors import Fail, UsageError
from .._printing.returns import check_return_annotation
from .._scan import ScannedCommand, UsageProblem, plugin_on_path, scan_app, scan_commandspec
from .._main_flags.version import (
    FromDistribution,
    asks_for_version,
    check_version_option,
    kept_version,
    refuse_version_value,
    version_text,
    )
from .._main_flags.verbosity import change_verbosity, restore_verbosity, set_verbosity
from .._spec import (
    DEEPEST,
    AppSpec,
    CommandSpec,
    DisabledPlugin,
    Entry,
    GroupSpec,
    KremyDefinitionError,
    LayerSpec,
    Node,
    build_function_spec,
    every_command,
    function_label,
    )
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from typing import TYPE_CHECKING, ClassVar, Literal, NoReturn, cast
from enforced import validate
import os
import sys

if TYPE_CHECKING:
    from pathlib import Path
    from .._app import Plugin
    from .._classes import BaseApp
    from .._errors import RunContext
    from .._main_flags.kept import KeptFlag


__all__ = ["Main", "disabled_plugins", "run"]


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
        log (bool): The app takes `--log PATH`, kremy's: a run with it appends what it prints, and the log records
            that reach the root logger, to that file (`kremy.log` sets the levels and the format). Then no flag or
            positional may be typed `--log` or be named `log`. `False`: no `--log`.
        depth (int | None): For a class app, how many command words a command may be reached by (`shop deploy
            canary start` is 3): 1 to 8; `None` for 3. A group nested deeper is refused, with its path. Refused with a
            function.

    Raises:
        KremyDefinitionError: The app is refused, a group given as the app, a default doesn't fit its annotation,
            the version is neither text nor `from_distribution`, a flag would be typed `--version`, with verbosity a
            name clashes with `--verbose` or `-v`, with the log a name clashes with `--log`, or a depth out of 1 to 8
            (or given with a function).
        InvalidDataError: `verbosity` or `log` isn't a `bool`, or `depth` isn't an `int` (enforced checks them, as
            it checks `cli(argv)`'s list of text).
    """

    #* The plugins to add instead of the entry points' (`kremy.testing.plugin_runner` gives them, so a plugin is tested
    #* with nothing installed); `None` reads the entry points.
    _plugins: "ClassVar[tuple[Plugin, ...] | None]" = None

    def __init__(
        self,
        app: "Callable[..., object] | type[BaseApp]",
        *,
        version: str | FromDistribution | None = None,
        verbosity: bool = False,
        log: bool = False,
        depth: int | None = None,
        ) -> None:
        self._check_options(verbosity, log, depth)
        if depth is not None:
            _validate_depth_range(depth)
        check_version_option(version)
        self._version: str | FromDistribution | None = version
        self._kept: dict[str, KeptFlag] = {}
        if verbosity:
            from .._main_flags.verbosity import kept_verbosity
            self._kept["verbose"] = kept_verbosity()
        if log:
            from .._main_flags.log import kept_log      # only for an app with a log
            self._kept["log"] = kept_log()
        kind = _class_kind(app)
        if kind == "group":
            name = cast(type, app).__name__
            raise KremyDefinitionError(
                f"Main({name}): {name} is a group, which goes under an app: list it in the app's "
                f"groups = [...] (class App(BaseApp, groups = [{name}])), and give Main the app"
                )
        root = self._build_class_app(cast("type[BaseApp]", app), depth) if kind == "app" else self._build_function(app, depth)
        #* What the scanner, the help and completion read: kremy's flags are taken off the one command a run binds.
        self._root: AppSpec | CommandSpec = root
        if self._kept:
            from .._main_flags.kept import with_kept_flags
            self._root = with_kept_flags(root, self._kept.values())
        return

    def _build_function(self, function: Callable[..., object], depth: int | None) -> CommandSpec:
        """A function app's command, checked."""
        if depth is not None:
            raise KremyDefinitionError(
                f"Main({function_label(function)}, depth = {depth}): the depth is for a class app's nested groups; a "
                "function is a single command. Remove it"
                )
        spec = build_function_spec(function)
        self._check_command(spec, set())
        for kept in self._kept.values():
            kept.check_entries_free((*spec.flags, *spec.positionals), function_label(spec.target))
        return spec

    def _build_class_app(self, app: "type[BaseApp]", depth: int | None) -> AppSpec:
        """
        A class app's spec, checked. The app's own class is checked before any plugin, so its fault is never blamed on a
        plugin; a plugin must pass everything the app does, on its own: one that doesn't is disabled, never the app.
        """
        from .._app import build_app_spec                # only for a class app: a function app never loads it

        spec = build_app_spec(
            app,
            plugins = self._plugins,
            check_app = self._check_app_layer,
            check = self._check_plugin,
            depth = depth if depth is not None else 3,
            )
        own = {name: node for name, node in spec.children.items() if name not in spec.plugins}
        checked: set[type] = {app}
        for command in every_command(own):
            self._check_command(command, checked)
        for kept in self._kept.values():
            for node in own.values():
                kept.check_node_free(node)
        return spec

    def _check_command(self, command: CommandSpec, checked: set[type]) -> None:
        """What every command must pass: its defaults and its classes', `--version` free, its return."""
        #* Each class's defaults once, then each command's own: not every class again for every command.
        for layer in command.layers:
            if layer.cls not in checked:
                checked.add(layer.cls)
                check_layer_defaults(layer)
        check_command_defaults(command)
        if self._version is not None:
            kept_version().check_entries_free((*command.flags, *command.positionals), function_label(command.target))
        check_return_annotation(command.target)
        return

    def _check_app_layer(self, layer: LayerSpec) -> None:
        """What the app's own class must pass (its flags' defaults, their names free of kremy's), before any plugin."""
        check_layer_defaults(layer)
        version = () if self._version is None else (kept_version(),)
        for kept in (*version, *self._kept.values()):
            kept.check_entries_free(layer.flags, layer.cls.__name__)
        return

    def _check_plugin(self, _name: str, node: CommandSpec | GroupSpec) -> None:
        """Everything the app's own commands pass, for a plugin's command or group."""
        app = node.layers[0].cls
        commands = every_command({"": node})
        #* `--version` is kept on a plugin's path whatever its metadata says: a plugin that works without a version
        #* must not break the day it is installed with one.
        for command in commands:
            own = (*(flag for flag in command.flags if flag.layer_class is not app), *command.positionals)
            kept_version("a plugin's version").check_entries_free(own, function_label(command.target))
        checked: set[type] = {app}                      # checked before any plugin
        for command in commands:
            self._check_command(command, checked)
        for kept in self._kept.values():
            kept.check_node_free(node)
        return

    @staticmethod
    @validate
    def _check_options(verbosity: bool, log: bool, depth: int | None) -> None:
        """`Main`'s verbosity, log and depth, checked by enforced."""
        return

    @validate(deep = True)
    def __call__(self, argv: list[str] | None = None) -> int:
        """
        Run one command line; or, with `KREMY_COMPLETE` set in the environment, answer that completion request instead
        (a shell's script, or what TAB offers) and run nothing.

        Args:
            argv (list[str] | None): The words after the program's name; `None` reads `sys.argv[1:]` and ends with
                `sys.exit` of the code.

        Returns:
            int: 0 when the command ran (its result printed), 2 for a wrong command line, 1 for the app's own
                exception (its traceback on stderr), 130 for Ctrl-C, 141 when what reads the output closed it
                (`mycli | head`), with nothing said. `sys.exit` in the app exits as anywhere.
        """
        words = sys.argv[1:] if argv is None else list(argv)
        try:
            code = self._run_or_complete(words)
        except KeyboardInterrupt:
            #* Ctrl-C: no traceback, the shell's code.
            from .streams import write_to_stderr
            write_to_stderr("\n")
            code = EXIT_INTERRUPTED
        except SystemExit as leaving:
            if _output_has_lost_its_reader() and leaving.code in (None, EXIT_OK):
                raise SystemExit(EXIT_READER_GONE) from None
            raise
        except OSError as error:                        # kremy's own printing (the help): the command's is caught before
            if not _is_the_reader_gone(error):
                raise
            code = EXIT_READER_GONE
        #* What is still in the buffer is written here, not by Python at exit, which would complain and exit 120.
        if _output_has_lost_its_reader() and code == EXIT_OK:
            code = EXIT_READER_GONE
        if argv is None:
            sys.exit(code)
        return code

    def _run_or_complete(self, argv: list[str]) -> int:
        """The exit code of a run at its own verbosity level, or of the completion request the environment holds."""
        #* A completion request (`KremyEnv.COMPLETE`, read by its name: a run never loads `_kremy_env`) is answered
        #* from the spec: the app is never run, no layer entered, no level set.
        if request := os.environ.get("KREMY_COMPLETE"):
            from .._completion.request import answer
            return answer(request, self._root, has_version = self._version is not None, program = self._program())
        previous = set_verbosity(0)
        try:
            return self._run(argv)
        finally:
            restore_verbosity(previous)

    def _run(self, argv: list[str]) -> int:
        """Scan, bind, call and print for one command line, and the exit code: the part of `__call__` that never exits."""
        program = self._program()
        scanned: ScannedCommand | None = None
        command: CommandSpec | None = None
        #* `--version` on a plugin's path is the plugin's (the scanner reads it), never the app's.
        has_version = self._version is not None and not (isinstance(self._root, AppSpec) and plugin_on_path(self._root, argv))
        #* Only kremy's own steps are inside the try: an exception from the app's code is never taken for a usage one.
        try:
            if has_version and asks_for_version(argv):
                assert self._version is not None
                print(f"{program_file_name(program)} {version_text(self._version, self._root.target)}")
                return EXIT_OK
            if has_version:
                refuse_version_value(argv, self._root)
            scanned = self._scan(argv)
            if scanned.version:
                print(scanned.version)
                return EXIT_OK
            node = self._node_at(scanned)
            if scanned.help:
                return self._show_help(node, scanned, program)
            assert isinstance(node, CommandSpec), "a scan that isn't for help ends at a command"
            command = node
            bound, log_path = self._read_values(command, scanned)
            run_log = _open_the_run_log(log_path, scanned, command) if log_path is not None else nullcontext()
        except (UsageProblem, ValueProblems, KremyDefinitionError) as problem:
            #* A KremyDefinitionError here is a version that can't be read, or a TextTransform's transform returning what
            #* isn't its type.
            return _show_error(problem, self._error_context(argv, program, scanned, command))
        with run_log:
            try:
                return self._call_and_print(
                    command = command,
                    bound = bound,
                    scanned = scanned,
                    argv = argv,
                    program = program,
                    )
            except KeyboardInterrupt:
                _log_kremy_error_if_a_log_is_open("stopped by Ctrl-C (KeyboardInterrupt)")
                raise
            except SystemExit as leaving:
                if leaving.code not in (None, 0):
                    _log_kremy_error_if_a_log_is_open(f"stopped by sys.exit({leaving.code!r})")
                raise

    def _scan(self, argv: list[str]) -> ScannedCommand:
        """The words read by the app's spec."""
        return scan_app(self._root, argv) if isinstance(self._root, AppSpec) else scan_commandspec(self._root, argv)

    def _node_at(self, scanned: ScannedCommand) -> Node:
        """What a line reaches: the command, or for help the group or the app it stops at."""
        return self._root.node(scanned.path) if isinstance(self._root, AppSpec) else self._root

    def _show_help(self, node: Node, scanned: ScannedCommand, program: str) -> int:
        """Print the help of what the line reaches, and its exit code."""
        from .._help import build_help_display             # only for the help: a command that runs never loads it

        #* On a plugin's path `--version` is the plugin's: the app's is not listed there, it isn't valid there.
        path, root = scanned.path, self._root
        plugin_version = isinstance(root, AppSpec) and bool(path) and path[0] in root.plugin_versions
        display = build_help_display(
            node,
            program = program,
            has_version = self._version is not None and not plugin_version,
            has_plugin_version = plugin_version,
            show_hidden = scanned.help_all,
            )
        print(display.render(), end = "")
        return display.exit_code

    def _read_values(self, command: CommandSpec, scanned: ScannedCommand) -> "tuple[BoundCall, Path | None]":
        """
        The run's verbosity level set, then what the command is called with, and the path typed for `--log`, checked: the
        file is opened once every value is read (a wrong line makes no folder).

        Raises:
            ValueProblems: Every value problem of the line at once, the log's among them, and always with the command as
                it was scanned: read without kremy's flags, `--log x.txt` would give its path the place of a
                positional, and a secret typed by place would be shown.
        """
        if "verbose" in self._kept:
            change_verbosity(cast(int, scanned.flags.pop("verbose", 0)))
        log_path: Path | None = None
        log_problems: tuple[ValueProblem, ...] = ()
        if "log" in self._kept:
            try:
                log_path = _path_typed_for_log(scanned, command)
            except ValueProblems as refused:
                log_problems = refused.problems
        to_bind = command
        if self._kept:
            from .._main_flags.kept import without_kept_flags
            to_bind = without_kept_flags(command, self._kept.values())
        try:
            bound = bind_parameters(to_bind, scanned)
        except ValueProblems as refused:
            raise ValueProblems((*refused.problems, *log_problems), command) from None
        if log_problems:
            raise ValueProblems(log_problems, command)
        return bound, log_path

    def _error_context(
        self,
        argv: list[str],
        program: str,
        scanned: ScannedCommand | None,
        command: CommandSpec | None,
        ) -> "RunContext":
        """What an error is shown with: the line, as far as it was read, and the command as it was scanned."""
        from .._errors import RunContext                 # only when something went wrong: no display, nor rich, in a run
        from .._kremy_env import KremyEnv, is_env_on

        reached = command if command is not None else self._root
        return RunContext(
            argv = tuple(argv),
            program = program,
            target = reached.target,
            spec = reached if isinstance(reached, CommandSpec) else None,
            scanned = scanned,
            rescan = self._rescan,
            secret_flags = self._secret_flags(),
            debug = is_env_on(KremyEnv.DEBUG),
            )

    def _call_and_print(
        self,
        command: CommandSpec,
        bound: BoundCall,
        scanned: ScannedCommand,
        argv: list[str],
        program: str,
        ) -> int:
        """Call the command and print its result, or the app's error: the run's last step, inside its log."""
        try:
            run_command(command, bound)
        except Exception as error:
            #* The app's own exception (an InvalidDataError from its code too): its traceback from its function
            #* down, exit 1; Fail and UsageError, raised on purpose, their message. KeyboardInterrupt and SystemExit
            #* are no Exception: Ctrl-C gives 130, sys.exit its code.
            from .._errors import display_for, traceback_display

            context = self._error_context(argv, program, scanned, command)
            #* The output's reader gone (`mycli | head`) is no error of the app's: nothing said, but with KREMY_DEBUG.
            if isinstance(error, OSError) and _is_the_reader_gone(error):
                _log_kremy_error_if_a_log_is_open("stopped: what read the output closed it")
                if context.debug:
                    _show_on_stderr(traceback_display(error, context).render())
                return EXIT_READER_GONE
            #* A result that can't be printed is a refusal (KremyDefinitionError), at the command's definition.
            on_purpose = isinstance(error, (Fail, UsageError, KremyDefinitionError))
            display = display_for(error, context) if on_purpose else traceback_display(error, context)
            rendered = display.render()
            _show_on_stderr(rendered)
            _log_kremy_error_if_a_log_is_open(rendered)  # the command's error is in the log, as echo's messages are
            return display.exit_code
        return EXIT_OK

    def _secret_flags(self) -> dict[str, Entry]:
        """What the app takes a secret by, at any layer, by form: what an error hides wherever it is typed."""
        from .._scan import flag_table
        from .._values.bind import is_secret

        commands = every_command(self._root.children) if isinstance(self._root, AppSpec) else [self._root]
        return {
            form: entry
            for command in commands
            for form, entry in flag_table(command).items()
            if is_secret(entry.annotation)
            }

    def _rescan(self, words: list[str]) -> object:
        """
        A fix line read again before it is shown: as this app reads a line, `--version` first. It gives what the line
        reaches (the command, or the group where it stops), so the fix line is written by that one's flags.
        """
        if self._version is not None and asks_for_version(words):
            return None
        return self._node_at(self._scan(words))

    def _program(self) -> str:
        """How the program was started; when `sys` can't tell, the function's name, or the app class's in lower case."""
        root = self._root
        return program_as_typed() or (
            root.target.__name__.lower() if isinstance(root, AppSpec) else function_label(root.target)
            )


def run(
    app: "Callable[..., object] | type[BaseApp]",
    *,
    version: str | FromDistribution | None = None,
    verbosity: bool = False,
    log: bool = False,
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
        log (bool): The app takes `--log PATH`, as for `Main`.
        depth (int | None): How many command words a command may be reached by, as for `Main`.

    Raises:
        SystemExit: Always: with the exit code of the run, or 1 when the app is refused (the refusal and where the
            definition is shown on stderr, its traceback only with `KREMY_DEBUG`).
    """
    try:
        cli = Main(app, version = version, verbosity = verbosity, log = log, depth = depth)
    except KremyDefinitionError as error:
        from .._errors import RunContext
        from .._kremy_env import KremyEnv, is_env_on
        context = RunContext(
            argv = tuple(sys.argv[1:]),
            program = program_as_typed(),
            target = app,
            debug = is_env_on(KremyEnv.DEBUG),
            )
        sys.exit(_show_error(error, context))
    cli()
    raise AssertionError("unreachable: Main()() exits")    # for a type checker: Main.__call__ returns when given argv


def _class_kind(app: object) -> Literal["app", "group"] | None:
    """Whether what `Main` is given is a `BaseApp` or a `CommandGroup` class; `None` for anything else (a function)."""
    if not isinstance(app, type):
        return None                                     # a function app never loads the classes
    from .._classes import BaseApp, CommandGroup
    return "app" if issubclass(app, BaseApp) else "group" if issubclass(app, CommandGroup) else None


def _show_error(problem: BaseException, context: "RunContext") -> int:
    """A refusal or a problem of the line, displayed; its exit code."""
    from .._errors import display_for                # only when something went wrong

    display = display_for(problem, context)
    _show_on_stderr(display.render())
    return display.exit_code


def _show_on_stderr(text: str) -> None:
    """An error's display, on the standard error."""
    from .streams import write_to_stderr                # only when something is shown there
    write_to_stderr(text)
    return


def _is_the_reader_gone(error: OSError) -> bool:
    """Whether a write failed because what reads kremy's output closed it, and not a pipe or a socket of the app's."""
    from .streams import reader_has_gone                # only when a write failed
    return reader_has_gone(error)


def _output_has_lost_its_reader() -> bool:
    """Flush what was printed: whether that failed because nothing reads it any more."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None:                      # pyright: ignore[reportUnnecessaryComparison]
                stream.flush()
        except (OSError, ValueError, AttributeError):   # AttributeError: a stream of the app's own that only writes
            from .streams import flush_standard_streams     # only when a flush failed
            return flush_standard_streams()
    return False


def _log_kremy_error_if_a_log_is_open(text: str) -> None:
    """An error kremy showed, in the log open now (any run's, nested or not); nothing, and nothing imported, without one."""
    if "kremy._main_flags.log" in sys.modules:
        from .._main_flags.log import log_kremy_error
        log_kremy_error(text)
    return


def _path_typed_for_log(scanned: ScannedCommand, node: CommandSpec) -> "Path | None":
    """
    The path typed for `--log`, checked (a folder is refused), or `None` when it wasn't typed.

    Raises:
        ValueProblems: The path is refused, worded as any value of the line.
    """
    text = scanned.flags.pop("log", None)
    if text is None:
        return None
    from ..models import File
    from pathlib import Path                            # only for --log: a run without it never loads pathlib

    assert isinstance(text, str)
    try:
        return Path(File(text))
    except ValueError as refusal:
        raise _log_path_problem(text, str(refusal), scanned, node) from None


def _open_the_run_log(path: "Path", scanned: ScannedCommand, node: CommandSpec) -> AbstractContextManager[object]:
    """
    The run's log, opened: its folders made, the file opened to append.

    Raises:
        ValueProblems: The file can't be made or opened (no permission, a file where a folder should be).
    """
    from .._main_flags.log import open_run_log

    try:
        return open_run_log(path)
    except OSError as error:
        reason = (
            f'"{path}" can\'t be written ({error.strerror or error}): give a file you may write, in a folder that can '
            "be made"
            )
        raise _log_path_problem(str(path), reason, scanned, node, kind = "unwritable") from None


def _log_path_problem(
    text: str,
    reason: str,
    scanned: ScannedCommand,
    node: CommandSpec,
    *,
    kind: str = "invalid",
    ) -> ValueProblems:
    """
    A refusal of the path typed for `--log`, as a value problem of the line: `invalid` worded as any path refused (`is
    not a file: it is a folder`), any other kind as its reason alone.
    """
    forms = scanned.flag_forms.get("log", [])
    problem = ValueProblem(
        name = "log",
        typed_as = forms[0] if forms else "--log",
        item = None,
        kind = kind,
        text = text,
        expected = "File",
        reason = reason,
        )
    return ValueProblems((problem,), node)


def disabled_plugins(cli: "Main") -> tuple[DisabledPlugin, ...]:
    """The plugins `Main` disabled, each with its reason; none for a function app."""
    root = cli._root                                    # pyright: ignore[reportPrivateUsage]
    return root.disabled_plugins if isinstance(root, AppSpec) else ()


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
