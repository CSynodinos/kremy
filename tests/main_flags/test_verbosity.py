"""
`Main(..., verbosity = True)`: `-v`, `-vv`, `-vvv` and `--verbose` are kremy's, the level is set for a run and put back
after it, and what would clash with them is refused when the app is built.
"""
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from typing import Annotated
import sys

import pytest

from kremy import BaseApp, CommandGroup, KremyDefinitionError, Main, flag
from kremy import echo, verbosity_level
from kremy._main_flags.verbosity import restore_verbosity, set_verbosity
from kremy.testing import Runner
from cases.app_cases import app_with


def greet(name: str = "world", *, loud: Annotated[bool, flag(short = "l")] = False) -> str:
    return f"{name} {loud} {verbosity_level()}"


class App(BaseApp):
    loud: bool = flag(default = False, short = "l")

    def ping(self) -> str:
        return f"{self.kremy.verbose} {verbosity_level()}"


class Deploy(CommandGroup[App]):
    def run(self) -> str:
        return f"run {self.kremy.verbose}"


function_app = Runner(Main(greet, verbosity = True), program = "app")
class_app = Runner(Main(app_with(App, [Deploy]), verbosity = True), program = "app")


def _out(runner: Runner, argv: str) -> str:
    result = runner.invoke(argv)
    assert (result.exit_code, result.stderr) == (0, "")
    return result.stdout


@pytest.mark.parametrize(("argv", "printed"), [
    ("", "world False 0\n"),
    ("-v", "world False 1\n"),
    ("--verbose", "world False 1\n"),
    ("-vv", "world False 2\n"),
    ("Ana -vvv", "Ana False 3\n"),
    ("-lvv", "world True 2\n"),
    ])
def test_a_function_app_reads_the_level(argv: str, printed: str) -> None:
    assert _out(function_app, argv) == printed


@pytest.mark.parametrize(("argv", "printed"), [
    ("ping", "0 0\n"),
    ("-vv ping", "2 2\n"),                              # before the command
    ("ping -vvv", "3 3\n"),                             # after it
    ("-lv ping", "1 1\n"),
    ("deploy run --verbose", "run 1\n"),                # under a group
    ])
def test_a_class_app_reads_the_level(argv: str, printed: str) -> None:
    assert _out(class_app, argv) == printed


def test_the_level_is_put_back_when_the_run_ends() -> None:
    assert verbosity_level() == 0
    _out(function_app, "-vvv")
    assert verbosity_level() == 0
    assert function_app.invoke("-vvv --nope").exit_code == 2
    assert verbosity_level() == 0


def test_the_level_is_put_back_when_the_command_raises() -> None:
    def boom() -> None:
        raise RuntimeError("no")

    assert Runner(Main(boom, verbosity = True), program = "app").invoke("-vv").exit_code == 1
    assert verbosity_level() == 0


def test_a_run_gives_back_the_level_it_found() -> None:
    previous = set_verbosity(2)
    try:
        _out(function_app, "-vvv")
        assert verbosity_level() == 2
    finally:
        restore_verbosity(previous)


def test_without_verbosity_the_flags_are_not_kremy_s() -> None:
    result = Runner(Main(greet), program = "app").invoke("-v")
    assert result.exit_code == 2
    assert result.stderr.splitlines()[0] == "error: -v is not a flag of app"


def test_the_help_lists_the_flag_when_verbosity_is_on_only() -> None:
    row = "-v, --verbose    Print more: -v, -vv, -vvv or --verbose, each one more."
    for runner in (function_app, class_app):
        assert row in runner.invoke("--help").stdout
    assert "--verbose" not in Runner(Main(greet), program = "app").invoke("--help").stdout


def test_a_command_is_never_given_the_flag() -> None:
    def takes(*, loud: bool = False) -> str:
        return "ok"

    assert _out(Runner(Main(takes, verbosity = True), program = "app"), "-vv --loud") == "ok\n"


def test_a_counted_flag_typed_twice_is_refused() -> None:
    result = function_app.invoke("-v -v")
    assert result.exit_code == 2
    assert result.stderr.splitlines()[0] == "error: -v is typed twice: type it once, as -vv to count two"


# ── what clashes ──────────────────────────────────────────────────────────────────────────────

def _refused(app: object, groups: list[object] | None = None) -> str:
    with pytest.raises(KremyDefinitionError) as caught:
        made = app_with(app, groups) if isinstance(app, type) and groups is not None else app
        Main(made, verbosity = True)  # type: ignore[arg-type]
    return str(caught.value)


def test_a_flag_named_verbose_is_refused() -> None:
    def tool(*, verbose: bool = False) -> None: ...

    assert _refused(tool) == (
        "tool: verbose would be typed --verbose or -v, which kremy keeps for verbosity "
        "(Main(..., verbosity = True)). Rename it, or leave verbosity off"
        )


def test_a_short_name_v_is_refused() -> None:
    def tool(*, value: Annotated[int, flag(short = "v")] = 1) -> None: ...

    assert _refused(tool) == (
        "tool: value takes the short name -v, which kremy keeps for verbosity "
        "(Main(..., verbosity = True)). Give it another short name, or leave verbosity off"
        )


def test_a_positional_named_v_is_refused() -> None:
    def tool(v: int) -> None: ...

    assert _refused(tool) == (
        "tool: v would be typed --verbose or -v, which kremy keeps for verbosity (Main(..., verbosity = True)). "
        "Rename it, or leave verbosity off"
        )


def test_the_apps_own_verbose_flag_is_refused() -> None:
    class Loud(BaseApp):
        verbose: bool = flag(default = False)

        def ping(self) -> None: ...

    assert _refused(Loud) == (
        "Loud: verbose would be typed --verbose or -v, which kremy keeps for verbosity (Main(..., verbosity = True)). "
        "Rename it, or leave verbosity off"
        )


def test_a_group_s_flag_named_verbose_is_refused() -> None:
    class Tidy(CommandGroup[App]):
        verbose: bool = flag(default = False)

        def run(self) -> None: ...

    assert _refused(App, [Tidy]) == (
        "Tidy: verbose would be typed --verbose or -v, which kremy keeps for verbosity (Main(..., verbosity = True)). "
        "Rename it, or leave verbosity off"
        )


def test_a_command_named_verbose_is_refused() -> None:
    class Chatty(BaseApp):
        def verbose(self) -> None: ...

    assert _refused(Chatty) == (
        "Chatty: a command named verbose clashes with --verbose, which kremy keeps for verbosity "
        "(Main(..., verbosity = True)). Rename it, or leave verbosity off"
        )


def test_a_group_named_verbose_is_refused() -> None:
    class Verbose(CommandGroup[App]):
        def run(self) -> None: ...

    assert _refused(App, [Verbose]) == (
        "Verbose: a group named verbose clashes with --verbose, which kremy keeps for verbosity "
        "(Main(..., verbosity = True)). Rename it, or leave verbosity off"
        )


def test_with_verbosity_off_nothing_is_reserved() -> None:
    def tool(*, verbose: bool = False) -> str:
        return str(verbose)

    assert Runner(Main(tool), program = "app").invoke("--verbose").stdout == "True\n"


def test_a_flag_typed_again_and_again_is_one_mistake() -> None:
    result = function_app.invoke("-v -v -v -v")
    errors = [line for line in result.stderr.splitlines() if line.startswith("error:")]
    assert (result.exit_code, errors) == (2, ["error: -v is typed twice: type it once, as -vv to count two"])


def test_runs_in_threads_each_have_their_own_level() -> None:
    import threading

    seen: dict[str, int] = {}
    gate = threading.Barrier(2)

    def show(*, name: str = "") -> None:
        gate.wait(timeout = 10)                     # both runs have set their level before either reads it
        seen[name] = verbosity_level()

    def run_one(argv: list[str], name: str) -> None:
        Main(show, verbosity = True)([*argv, "--name", name])

    threads = [
        threading.Thread(target = run_one, args = (["-vvv"], "loud")),
        threading.Thread(target = run_one, args = ([], "quiet")),
        ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert seen == {"loud": 3, "quiet": 0}


def test_a_thread_the_command_starts_reads_the_run_s_level() -> None:
    printed: list[int] = []

    def work() -> None:
        with ThreadPoolExecutor(1) as pool:
            printed.append(pool.submit(verbosity_level).result())
            pool.submit(echo, "from a worker", verbose = 2).result()

    runner = Runner(Main(work, verbosity = True), program = "app")
    assert (runner.invoke("-vv").stderr, printed) == ("from a worker\n", [2])
    assert (runner.invoke("-v").stderr, printed) == ("", [2, 1])
    with ThreadPoolExecutor(1) as pool:                 # and none once the run has ended
        assert pool.submit(verbosity_level).result() == 0


def test_a_thread_started_while_two_runs_are_in_progress_reads_no_level_but_with_its_context() -> None:
    read: list[int] = []

    def inner() -> None:
        with ThreadPoolExecutor(1) as pool:
            read.append(pool.submit(verbosity_level).result())
            read.append(pool.submit(copy_context().run, verbosity_level).result())

    def outer() -> None:
        assert Main(inner, verbosity = True)(["-v"]) == 0

    assert Main(outer, verbosity = True)(["-vvv"]) == 0
    assert read == ([1, 1] if getattr(sys.flags, "thread_inherit_context", 0) else [0, 1])


def test_a_spec_with_no_layers_gets_no_global_flag() -> None:
    from kremy._main_flags.kept import _in_app_layer  # pyright: ignore[reportPrivateUsage]

    assert _in_app_layer((), None) == ()                # type: ignore[arg-type]  # pyright: ignore[reportArgumentType]
