"""
`Main(..., log = True)` and `--log PATH`: what `echo` prints, the command's errors, and the log records that reach the
root logger, appended to the file. `print` stays Python's and is never logged; a command's result is data and isn't
either. A stdout message at INFO, a stderr one at ERROR (or `kremy.log.set_stderr_level`), a verbose one at INFO,
colour codes stripped; kremy changes no logger's level; a log that can't be written never stops the app.
"""
from collections.abc import Iterator
from pathlib import Path
from typing import Any
import asyncio
import contextvars
import logging
import os
import sys
import threading
import time

import pytest
from enforced import InvalidDataError

from kremy import BaseApp, CommandGroup, Fail, Main, UsageError, echo, flag
from kremy.display import TableOut, progress, status
from kremy.models import SecretStr
from kremy.plugins import PluginCommand, PluginGroup
from kremy.testing import Runner, plugin_runner
import kremy.log
import kremy._main_flags.run_log as log_module
from helpers import fresh_python, outcome, refusal
from kremy._main_flags.run_log import _close_run_log, open_run_log


@pytest.fixture(autouse = True)
def _records_without_time(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Records without their time, so a log is asserted whole; the settings put back, and a folder of the test's own."""
    monkeypatch.chdir(tmp_path)
    kremy.log.set_format("%(levelname)s %(name)s: %(message)s")
    yield
    kremy.log.set_format(None)
    kremy.log.set_file_level(None)
    kremy.log.set_stderr_level("ERROR")


def _log_text(path: str = "app.log") -> str:
    return Path(path).read_text(encoding = "utf-8")


def greet(name: str) -> str:
    """Greet someone."""
    echo(f"greeting {name}")
    echo("a note on stderr", err = True)
    print("printed, and never logged")
    return f"Hello {name}"


app = Runner(Main(greet, log = True), program = "app")


# ── what is logged ───────────────────────────────────────────────────────────

def test_what_echo_prints_is_logged_and_print_and_the_result_are_not() -> None:
    assert outcome(app, "Ana --log app.log") == (
        0, "greeting Ana\nprinted, and never logged\nHello Ana\n", "a note on stderr\n",
        )
    assert _log_text() == "INFO kremy.log.stdout: greeting Ana\nERROR kremy.log.stderr: a note on stderr\n"


def test_the_file_is_appended_to_and_never_cleared() -> None:
    app.invoke("Ana --log app.log")
    app.invoke("Bo --log=app.log")
    assert _log_text().count("greeting") == 2
    assert _log_text().endswith("ERROR kremy.log.stderr: a note on stderr\n")


def test_without_log_typed_nothing_is_written() -> None:
    assert app.invoke("Ana").exit_code == 0
    assert not Path("app.log").exists()


def test_its_folders_are_made() -> None:
    assert app.invoke("Ana --log logs/today/app.log").exit_code == 0
    assert _log_text("logs/today/app.log") == (
        "INFO kremy.log.stdout: greeting Ana\nERROR kremy.log.stderr: a note on stderr\n"
        )


def test_the_root_s_records_are_logged_as_the_app_configured_logging() -> None:
    root = logging.getLogger()
    before = root.level
    root.setLevel(logging.WARNING)    # Python's default; pytest's --log-level lowers it
    def work() -> None:
        logging.getLogger("shop").warning("stock is low")
        logging.getLogger("shop").info("left out: the root lets WARNING and above through, as Python does")
        kremy.log.logger.info("only in the log")

    try:
        result = Runner(Main(work, log = True), program = "app").invoke("--log app.log")
    finally:
        root.setLevel(before)
    assert (result.exit_code, result.output) == (0, "")
    assert _log_text() == "WARNING shop: stock is low\nINFO kremy.log: only in the log\n"


def test_a_logger_the_app_set_lower_is_logged_at_its_level() -> None:
    def work() -> None:
        logging.getLogger("shop").info("restocked")

    shop = logging.getLogger("shop")
    shop.setLevel(logging.INFO)
    try:
        Runner(Main(work, log = True), program = "app").invoke("--log app.log")
    finally:
        shop.setLevel(logging.NOTSET)
    assert _log_text() == "INFO shop: restocked\n"


def test_a_logger_that_keeps_its_records_to_itself_stays_out_of_the_log() -> None:
    def work() -> None:
        audit = logging.getLogger("audit")
        audit.propagate = False
        try:
            audit.warning("its own business")
        finally:
            audit.propagate = True

    Runner(Main(work, log = True), program = "app").invoke("--log app.log")
    assert _log_text() == ""


def test_colour_codes_and_markup_are_shown_and_never_logged() -> None:
    def work() -> None:
        echo("\x1b[32mdone\x1b[0m")
        echo("[bold]bold[/] text", markup = True)

    result = Runner(Main(work, log = True), program = "app").invoke("--log app.log", terminal = True)
    assert (result.exit_code, result.stdout) == (0, "\x1b[32mdone\x1b[0m\n\x1b[1mbold\x1b[0m text\n")
    assert _log_text() == "INFO kremy.log.stdout: done\nINFO kremy.log.stdout: bold text\n"


def test_a_message_of_several_lines_is_a_record_a_line_and_a_line_left_open_is_its_own() -> None:
    def work() -> None:
        echo("one\ntwo")
        echo("checking... ", nl = False)
        echo("ok")

    result = Runner(Main(work, log = True), program = "app").invoke("--log app.log")
    assert result.stdout == "one\ntwo\nchecking... ok\n"
    assert _log_text() == (
        "INFO kremy.log.stdout: one\n"
        "INFO kremy.log.stdout: two\n"
        "INFO kremy.log.stdout: checking... \n"
        "INFO kremy.log.stdout: ok\n"
        )


def test_the_level_of_the_file_and_of_the_standard_error_and_the_format() -> None:
    kremy.log.set_stderr_level("WARNING")
    kremy.log.set_file_level("WARNING")
    app.invoke("Ana --log app.log")
    kremy.log.set_format("%(message)s")
    kremy.log.set_file_level(None)
    app.invoke("Bo --log app.log")
    assert _log_text() == "WARNING kremy.log.stderr: a note on stderr\ngreeting Bo\na note on stderr\n"


def test_the_message_alone_is_written_as_it_is_and_the_level_of_the_file_still_holds() -> None:
    kremy.log.set_format("%(message)s")
    kremy.log.set_file_level("ERROR")
    app.invoke("Ana --log app.log")
    assert _log_text() == "a note on stderr\n"


@pytest.mark.parametrize(("setting", "value"), [
    (kremy.log.set_file_level, "LOUD"), (kremy.log.set_stderr_level, None), (kremy.log.set_format, 3),
    ])
def test_a_setting_that_is_no_level_or_format_is_enforced_s_to_refuse(setting: object, value: object) -> None:
    with pytest.raises(InvalidDataError, match = "level|format"):
        setting(value)                                          # type: ignore[operator]


def test_a_format_with_no_field_is_refused_where_it_is_set() -> None:
    with pytest.raises(ValueError, match = "Invalid format"):
        kremy.log.set_format("plain text")


def test_an_error_is_on_disk_at_once_while_the_run_goes_on() -> None:
    seen: list[str] = []

    def work() -> None:
        echo("it broke", err = True)
        seen.append(_log_text())                        # read while the run, and its file, are still open

    Runner(Main(work, log = True), program = "app").invoke("--log app.log")
    assert seen == ["ERROR kremy.log.stderr: it broke\n"]


# ── echo ─────────────────────────────────────────────────────────────────────

def told() -> None:
    echo("always")
    echo("with -v", verbose = 1)
    echo("with -vv", verbose = 2)
    echo("an error", err = True)
    echo("in the log only, with -v", verbose = 1, log_only = True)
    echo("[red]in the log only[/]", log_only = True, markup = True)


telling = Runner(Main(told, verbosity = True, log = True), program = "app")


def test_a_verbose_message_is_logged_at_info_and_log_only_is_not_printed() -> None:
    assert outcome(telling, "-v --log app.log") == (0, "always\n", "with -v\nan error\n")
    assert _log_text() == (
        "INFO kremy.log.stdout: always\n"
        "INFO kremy.log.stderr: with -v\n"
        "ERROR kremy.log.stderr: an error\n"
        "INFO kremy.log: in the log only, with -v\n"
        "INFO kremy.log: in the log only\n"
        )


def test_a_message_whose_level_is_not_reached_is_neither_printed_nor_logged() -> None:
    assert outcome(telling, "--log app.log") == (0, "always\n", "an error\n")
    assert _log_text() == (
        "INFO kremy.log.stdout: always\n"
        "ERROR kremy.log.stderr: an error\n"
        "INFO kremy.log: in the log only\n"
        )


def test_log_only_without_a_log_does_nothing() -> None:
    assert outcome(telling, "-v") == (0, "always\n", "with -v\nan error\n")


# ── errors and exits ─────────────────────────────────────────────────────────

def test_a_failure_s_message_is_logged() -> None:
    def deploy() -> None:
        echo("starting")
        raise Fail("the server said no")

    result = Runner(Main(deploy, log = True), program = "app").invoke("--log app.log")
    assert (result.exit_code, result.stderr) == (1, "error: the server said no\n")
    assert _log_text() == "INFO kremy.log.stdout: starting\nERROR kremy.log.stderr: error: the server said no\n"


def test_a_crash_s_traceback_is_logged() -> None:
    def deploy() -> None:
        raise RuntimeError("boom")

    result = Runner(Main(deploy, log = True), program = "app").invoke("--log app.log")
    assert result.exit_code == 1
    logged = _log_text().splitlines()
    assert logged[0].startswith("ERROR kremy.log.stderr: ")
    assert logged[-1] == "ERROR kremy.log.stderr: RuntimeError: boom"


def test_sys_exit_in_a_command_leaves_the_log_closed() -> None:
    def leave() -> None:
        echo("leaving")
        sys.exit(3)

    result = Runner(Main(leave, log = True), program = "app").invoke("--log app.log")
    assert (result.exit_code, _log_text()) == (
        3, "INFO kremy.log.stdout: leaving\nERROR kremy.log.stderr: stopped by sys.exit(3)\n",
        )


def test_a_wrong_line_is_shown_never_logged_and_makes_no_folder() -> None:
    def take(count: int) -> None: ...

    result = Runner(Main(take, log = True), program = "app").invoke("two --log logs/app.log")
    assert (result.exit_code, result.stderr.splitlines()) == (2, [
        'error: <count>: "two" is not an int',
        "usage: app <count: int> [--log <file>]",
        "see: app --help",
        ])
    assert not Path("logs").exists()


# ── the path ─────────────────────────────────────────────────────────────────

def test_a_folder_is_refused_as_the_log() -> None:
    Path("d").mkdir()
    result = app.invoke("Ana --log d")
    assert (result.exit_code, result.stderr) == (2, (
        'error: --log: "d" is not a file: it is a folder\n'
        "usage: app <name: text> [--log <file>]\n"
        "see: app --help\n"
        ))


def test_every_value_problem_of_the_line_is_shown_with_the_log_s() -> None:
    def take(count: int) -> None: ...

    Path("d").mkdir()
    result = Runner(Main(take, log = True), program = "app").invoke("two --log d")
    assert (result.exit_code, result.stderr.splitlines()) == (2, [
        'error: <count>: "two" is not an int',
        'error: --log: "d" is not a file: it is a folder',
        "usage: app <count: int> [--log <file>]",
        "see: app --help",
        ])


class Vault(BaseApp):
    def put(self, token: SecretStr, items: list[int]) -> str:
        """Store the items."""
        return "stored"


@pytest.mark.parametrize(("argv", "form", "written"), [
    (["put", "--log", "x.txt", "hunter2", "--items=1,,2"], "--items", "put --log x.txt <secret> '--items=[1,2]'"),
    (["put", "--log=x.txt", "hunter2", "1,,2"], "<items>", "put --log=x.txt <secret> '[1,2]'"),
    (["put", "hunter2", "--log", "x.txt", "1,,2"], "<items>", "put <secret> --log x.txt '[1,2]'"),
    ])
def test_a_secret_typed_by_place_beside_the_log_is_hidden_and_the_path_is_not(
    argv: list[str],
    form: str,
    written: str,
    monkeypatch: pytest.MonkeyPatch,
    ) -> None:
    with monkeypatch.context() as patch:                # quoted as on Linux and macOS; put back before pytest reads it
        patch.setattr(sys, "platform", "linux")
        result = Runner(Main(Vault, log = True), program = "app").invoke(argv, width = 100)
    assert result.exit_code == 2
    assert result.stderr == (
        f"error: {form}: {'the value typed' if form == '<items>' else '\"1,,2\"'} is not a list: "
        "write it in brackets, items split by commas\n"
        f"error: {form} (the second) is empty: write a value there, or remove its comma\n"
        f"write: app {written}\n"
        "usage: app put <token: secret> <items: [int,...]> [--log <file>]\n"
        "see: app put --help\n"
        )


@pytest.mark.parametrize(("argv", "errors"), [
    (["--nope"], "error: --nope is not a flag of {of}\n"),
    (["z"], 'error: <x>: "z" is not an int\n'),
    (["z", "--log", "."], 'error: <x>: "z" is not an int\nerror: --log: "." is not a file: it is a folder\n'),
    (["7"], "error: 7 is unlucky\n"),
    ])
@pytest.mark.parametrize("kind", ["function", "class"])
def test_every_error_s_usage_line_lists_kremy_s_flags(kind: str, argv: list[str], errors: str) -> None:
    def go(x: int = 1) -> None:
        raise UsageError(f"{x} is unlucky")

    class App(BaseApp):
        def go(self, x: int = 1) -> None:
            go(x)

    cli = Main(go if kind == "function" else App, log = True, verbosity = True)
    path = [] if kind == "function" else ["go"]
    started = " ".join(("app", *path))
    result = Runner(cli, program = "app").invoke([*path, *argv])
    assert result.exit_code == 2
    assert result.stderr == (
        f"{errors.format(of = started if kind == "function" else f'"{started}"')}"
        f"usage: {started} [<x: int>] [--verbose] [--log <file>]\n"
        f"see: {started} --help\n"
        )


@pytest.mark.skipif(sys.platform == "win32", reason = "the reason is the system's own, in its words")
def test_a_log_that_can_t_be_made_is_refused_before_the_command_runs() -> None:
    Path("a.txt").write_text("a file, where a folder would be")
    result = app.invoke("Ana --log a.txt/app.log", width = 1000)
    assert (result.exit_code, result.stdout, result.stderr.splitlines()) == (2, "", [
        'error: --log: "a.txt/app.log" can\'t be written (File exists): give a file you may write, in a folder '
        "that can be made",
        "usage: app <name: text> [--log <file>]",
        "see: app --help",
        ])


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason = "finds the log's descriptor in /proc")
def test_a_log_that_fails_to_write_is_ignored_and_the_run_goes_on() -> None:
    def work() -> str:
        log = str(Path("app.log").resolve())
        for descriptor in os.listdir("/proc/self/fd"):
            try:
                if os.readlink(f"/proc/self/fd/{descriptor}") == log:
                    os.close(int(descriptor))           # every write to the log fails from here
            except OSError:
                pass
        echo("still running", err = True)
        return "done"

    assert outcome(Main(work, log = True), "--log app.log") == (0, "done\n", "still running\n")


@pytest.mark.skipif(sys.platform == "win32", reason = "a file open can't be deleted on Windows")
def test_a_log_deleted_during_the_run_is_ignored() -> None:
    def work() -> str:
        os.remove("app.log")
        echo("still running")
        return "done"

    assert outcome(Main(work, log = True), "--log app.log") == (0, "still running\ndone\n", "")


def test_the_help_lists_the_flag() -> None:
    assert app.invoke("--help").stdout == (
        "usage: app <name: text> [--log <file>]\n"
        "\n"
        "Greet someone.\n"
        "\n"
        "Arguments\n"
        "  <name>, --name  text  (required)\n"
        "\n"
        "Flags\n"
        "  --log  a file  Append what echo prints, errors and log records to this file.\n"
        )


# ── names kremy keeps ────────────────────────────────────────────────────────

def test_a_flag_named_log_is_refused_with_the_fix() -> None:
    def work(*, log: bool = False) -> None: ...

    assert refusal(lambda: Main(work, log = True)) == (
        "work: log would be typed --log, which kremy keeps for the log (Main(..., log = True)). Rename it, or leave "
        "the log off"
        )


def test_an_app_s_flag_named_log_is_refused() -> None:
    class Shop(BaseApp):
        log: str = flag(default = "")

        def status(self) -> None: ...

    assert refusal(lambda: Main(Shop, log = True)) == (
        "Shop: log would be typed --log, which kremy keeps for the log (Main(..., log = True)). Rename it, or leave "
        "the log off"
        )


def test_a_command_or_a_group_may_be_named_log() -> None:
    class History(CommandGroup):
        def show(self) -> str:
            return "shown"

    class Shop(BaseApp, groups = [History]):
        def log(self) -> str:
            echo("the shop's log")
            return "listed"

    runner = Runner(Main(Shop, log = True), program = "shop")
    assert runner.invoke("log --log app.log").stdout == "the shop's log\nlisted\n"
    assert runner.invoke("history show").stdout == "shown\n"
    assert _log_text() == "INFO kremy.log.stdout: the shop's log\n"


def test_a_class_app_takes_it_as_a_global_flag_before_or_after_the_command() -> None:
    class Stock(CommandGroup):
        def count(self) -> None:
            echo("3")

    class Shop(BaseApp, groups = [Stock]):
        pass

    runner = Runner(Main(Shop, log = True), program = "shop")
    assert runner.invoke("--log app.log stock count").stdout == "3\n"
    assert runner.invoke("stock count --log app.log").stdout == "3\n"
    assert _log_text() == "INFO kremy.log.stdout: 3\nINFO kremy.log.stdout: 3\n"


def test_a_plugin_with_a_flag_named_log_is_disabled_never_the_app() -> None:
    class Shop(BaseApp):
        def status(self) -> str:
            return "open"

    class Export(PluginCommand):
        """Export the stock."""

        def __call__(self, *, log: str = "") -> None: ...

    class Reports(PluginGroup):
        def daily(self) -> str:
            return "daily"

        def weekly(self) -> str:
            return "weekly"

    runner = plugin_runner(Shop, [Export, Reports], log = True)
    assert runner.invoke("reports weekly").stdout == "weekly\n"
    assert [broken.name for broken in runner.disabled_plugins] == ["export"]
    assert runner.disabled_plugins[0].reason == (
        "Export.__call__: log would be typed --log, which kremy keeps for the log (Main(..., log = True)). Rename it, "
        "or leave the log off"
        )


def test_log_that_is_no_bool_is_enforced_s_to_refuse() -> None:
    with pytest.raises(InvalidDataError, match = "log"):
        Main(greet, log = "yes")                                # type: ignore[arg-type]


# ── threads and async ────────────────────────────────────────────────────────

def test_what_a_thread_of_the_command_echoes_is_logged() -> None:
    def work() -> None:
        thread = threading.Thread(target = lambda: echo("from a thread"))
        thread.start()
        thread.join()

    result = Runner(Main(work, log = True), program = "app").invoke("--log app.log")
    assert (result.exit_code, result.stdout) == (0, "from a thread\n")
    assert _log_text() == "INFO kremy.log.stdout: from a thread\n"


def test_an_async_command_is_logged_also_inside_a_running_loop() -> None:
    async def work() -> None:
        await asyncio.sleep(0)
        echo("awaited")

    cli = Main(work, log = True)
    assert Runner(cli, program = "app").invoke("--log app.log").exit_code == 0

    async def from_a_loop() -> int:
        return Runner(cli, program = "app").invoke("--log app.log").exit_code

    assert asyncio.run(from_a_loop()) == 0
    assert _log_text() == "INFO kremy.log.stdout: awaited\n" * 2


def test_two_runs_at_once_each_log_their_own_lines(capsys: pytest.CaptureFixture[str]) -> None:
    both_echoing = threading.Barrier(2)

    def work(name: str) -> None:
        echo(f"{name} first")
        both_echoing.wait(timeout = 10)
        echo(f"{name} second")
        logging.getLogger("shop").warning(f"{name} warned")

    cli = Main(work, log = True)
    threads = [threading.Thread(target = cli, args = ([name, "--log", f"{name}.log"],)) for name in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    capsys.readouterr()
    for name in ("a", "b"):
        assert _log_text(f"{name}.log") == (
            f"INFO kremy.log.stdout: {name} first\n"
            f"INFO kremy.log.stdout: {name} second\n"
            f"WARNING shop: {name} warned\n"
            )


def test_a_run_inside_a_command_writes_its_own_log() -> None:
    def inner() -> None:
        echo("inner said")

    def outer() -> None:
        echo("outer before")
        Runner(Main(inner, log = True), program = "inner").invoke("--log inner.log")
        echo("outer after")

    Runner(Main(outer, log = True), program = "outer").invoke("--log outer.log")
    assert _log_text("inner.log") == "INFO kremy.log.stdout: inner said\n"
    assert _log_text("outer.log") == "INFO kremy.log.stdout: outer before\nINFO kremy.log.stdout: outer after\n"


# ── the app's own logging, as without --log ──────────────────────────────────

_LOGGING_SCRIPT = """
import logging, logging.config, sys
from kremy import echo, run
import kremy.log
kremy.log.set_format("%(levelname)s %(name)s: %(message)s")

def work(how: str) -> None:
    if how == "basic":
        logging.basicConfig(level = logging.INFO, format = "CONSOLE %(message)s")
        logging.getLogger("shop").info("restocked")
    elif how == "dict":
        echo("before")
        logging.config.dictConfig({"version": 1, "root": {"level": "INFO"}})
        echo("after")
        logging.getLogger("shop").warning("a warning")
    else:
        logging.getLogger("shop").warning("stock is low")

run(work, log = True)
"""


def _run_logging_script(tmp_path: Path, *argv: str) -> tuple[int, str, str]:
    script = tmp_path / "app.py"
    script.write_text(_LOGGING_SCRIPT)
    done = fresh_python(str(script), *argv)
    return done.returncode, done.stdout, done.stderr


def test_python_s_last_resort_still_shows_a_warning_on_the_terminal(tmp_path: Path) -> None:
    assert _run_logging_script(tmp_path, "plain", "--log", "app.log") == (0, "", "stock is low\n")
    assert _log_text() == "WARNING shop: stock is low\n"


def test_basic_config_in_a_command_still_prints_and_its_records_are_logged_once(tmp_path: Path) -> None:
    assert _run_logging_script(tmp_path, "basic", "--log", "app.log") == (0, "", "CONSOLE restocked\n")
    assert _log_text() == "INFO shop: restocked\n"


def test_dict_config_in_a_command_never_stops_the_log(tmp_path: Path) -> None:
    code, out, _ = _run_logging_script(tmp_path, "dict", "--log", "app.log")
    assert (code, out) == (0, "before\nafter\n")
    assert _log_text() == (
        "INFO kremy.log.stdout: before\n"
        "INFO kremy.log.stdout: after\n"
        "WARNING shop: a warning\n"
        )


def test_an_app_without_a_log_never_imports_logging(tmp_path: Path) -> None:
    script = tmp_path / "plain.py"
    script.write_text(
        "import sys\n"
        "from kremy import Main, echo\n"
        "def work() -> None:\n"
        "    echo('hi')\n"
        "Main(work)([])\n"
        "print('logging' in sys.modules, 'kremy._main_flags.run_log' in sys.modules)\n"
        )
    done = fresh_python(str(script))
    assert (done.returncode, done.stdout) == (0, "hi\nFalse False\n")


# ── kremy.display ────────────────────────────────────────────────────────────

def test_a_progress_loop_and_a_status_log_when_they_start_and_end() -> None:
    def work() -> None:
        for name in progress(["a", "b"], label = "Copying"):
            echo(f"copied {name}")
        with status("Checking"):
            pass

    for terminal in (False, True):
        result = Runner(Main(work, log = True), program = "app").invoke("--log app.log", terminal = terminal)
        assert result.exit_code == 0
    assert _log_text() == (
        "INFO kremy.log: Copying: started\n"
        "INFO kremy.log.stdout: copied a\n"
        "INFO kremy.log.stdout: copied b\n"
        "INFO kremy.log: Copying: done, 2 of 2\n"
        "INFO kremy.log: Checking: started\n"
        "INFO kremy.log: Checking: done\n"
        ) * 2


def test_a_loop_left_early_and_a_status_left_by_an_error_say_so() -> None:
    def work() -> None:
        for _ in progress(iter([1, 2, 3])):
            break
        with status("Deploying"):
            raise Fail("refused")

    Runner(Main(work, log = True), program = "app").invoke("--log app.log")
    assert _log_text() == (
        "INFO kremy.log: progress: started\n"
        "INFO kremy.log: progress: stopped, 1\n"
        "INFO kremy.log: Deploying: started\n"
        "INFO kremy.log: Deploying: stopped by Fail\n"
        "ERROR kremy.log.stderr: error: refused\n"
        )


def test_items_that_fail_in_a_loop_stop_its_log_line_and_raise() -> None:
    def failing() -> Iterator[int]:
        yield 1
        raise ValueError("no more items")

    def work() -> None:
        try:
            for _ in progress(failing(), label = "Reading"):
                pass
        except ValueError as error:
            echo(f"caught {error}")

    Runner(Main(work, log = True), program = "app").invoke("--log app.log")
    assert _log_text() == (
        "INFO kremy.log: Reading: started\n"
        "INFO kremy.log: Reading: stopped, 1\n"
        "INFO kremy.log.stdout: caught no more items\n"
        )


def test_a_table_is_a_result_and_never_logged() -> None:
    def servers() -> TableOut:
        return TableOut([["web", 3]], columns = ["name", "count"])

    for terminal in (False, True):
        result = Runner(Main(servers, log = True), program = "app").invoke("--log app.log", terminal = terminal)
        assert (result.exit_code, "web" in result.stdout) == (0, True)
    assert _log_text() == ""


def test_the_file_of_the_run_s_log_and_none_without_one() -> None:
    def work() -> None:
        echo(f"[{kremy.log.current_path()}]")

    runner = Runner(Main(work, log = True), program = "app")
    assert runner.invoke("--log logs/app.log").stdout == f"[{Path('logs/app.log').resolve()}]\n"
    assert runner.invoke("").stdout == "[]\n"
    assert kremy.log.current_path() == ""


def test_a_hook_another_library_put_on_logging_during_the_run_is_kept() -> None:
    hooks: list[object] = []

    def work() -> None:
        if not hooks:                                               # a library hooks logging once, over what is there
            under = logging.Logger.callHandlers

            def their_hook(self: logging.Logger, record: logging.LogRecord) -> None:
                under(self, record)

            hooks.append(their_hook)
            logging.Logger.callHandlers = their_hook                # type: ignore[method-assign]
        logging.getLogger("shop").warning("first")

    before = logging.Logger.callHandlers
    try:
        Runner(Main(work, log = True), program = "app").invoke("--log app.log")
        assert logging.Logger.callHandlers is hooks[0]
        Runner(Main(work, log = True), program = "app").invoke("--log app.log")
    finally:
        logging.Logger.callHandlers = before                        # type: ignore[method-assign]
    assert _log_text() == "WARNING shop: first\nWARNING shop: first\n"     # once a run: never copied twice


def test_a_hook_made_with_functools_wraps_is_kept_and_called() -> None:
    import functools

    called: list[str] = []
    hooks: list[object] = []

    def work() -> None:
        if not hooks:                                               # wraps copies the wrapped function's attributes
            under = logging.Logger.callHandlers

            @functools.wraps(under)
            def their_hook(self: logging.Logger, record: logging.LogRecord) -> None:
                called.append(record.getMessage())
                under(self, record)

            hooks.append(their_hook)
            logging.Logger.callHandlers = their_hook                # type: ignore[method-assign]
        logging.getLogger("shop").warning("in the run")

    before = logging.Logger.callHandlers
    try:
        Runner(Main(work, log = True), program = "app").invoke("--log app.log")
        assert logging.Logger.callHandlers is hooks[0]
        logging.getLogger("shop").warning("after the run")
        Runner(Main(work, log = True), program = "app").invoke("--log app.log")
    finally:
        logging.Logger.callHandlers = before                        # type: ignore[method-assign]
    assert called == ["in the run", "after the run", "in the run"]
    assert _log_text() == "WARNING shop: in the run\nWARNING shop: in the run\n"     # once a run: never copied twice


def test_a_quiet_stretch_never_holds_a_line_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(log_module, "_FLUSH_EVERY", 0.2)
    seen: list[str] = []

    def work() -> None:
        echo("first")
        deadline = time.monotonic() + 10                # nothing more is written: only the timer can write the line
        while not _log_text() and time.monotonic() < deadline:
            time.sleep(0.02)
        seen.append(_log_text())

    Runner(Main(work, log = True), program = "app").invoke("--log app.log")
    assert seen == ["INFO kremy.log.stdout: first\n"]


def test_the_error_of_a_run_without_a_log_of_its_own_goes_to_the_log_open() -> None:
    def inner() -> None:
        raise Fail("inner failed")

    def outer() -> None:
        Runner(Main(inner), program = "inner").invoke("")

    Runner(Main(outer, log = True), program = "outer").invoke("--log app.log")
    assert _log_text() == "ERROR kremy.log.stderr: error: inner failed\n"


def test_ctrl_c_and_sys_exit_say_so_in_the_log() -> None:
    def interrupted() -> None:
        raise KeyboardInterrupt

    def leaving() -> None:
        sys.exit(4)

    Runner(Main(interrupted, log = True), program = "app").invoke("--log app.log")
    Runner(Main(leaving, log = True), program = "app").invoke("--log app.log")
    assert _log_text() == (
        "ERROR kremy.log.stderr: stopped by Ctrl-C (KeyboardInterrupt)\n"
        "ERROR kremy.log.stderr: stopped by sys.exit(4)\n"
        )


@pytest.mark.parametrize("code", [0, None])
def test_an_app_that_leaves_with_nothing_wrong_says_nothing_in_the_log(code: int | None) -> None:
    def leaving() -> None:
        sys.exit(code)

    assert Runner(Main(leaving, log = True), program = "app").invoke("--log app.log").exit_code == 0
    assert _log_text() == ""


def test_a_logger_that_only_starts_as_kremy_s_is_the_app_s_own() -> None:
    def work() -> None:
        kept = logging.getLogger("kremy.logbook")
        kept.propagate = False
        kept.addHandler(logging.NullHandler())
        kept.warning("kept to itself")

    Runner(Main(work, log = True), program = "app").invoke("--log app.log")
    assert _log_text() == ""


def test_with_two_logs_open_a_thread_of_no_run_has_no_path() -> None:
    first = contextvars.copy_context().run(open_run_log, Path("a.log"))
    try:
        assert kremy.log.current_path() == str(Path("a.log").absolute())
        second = contextvars.copy_context().run(open_run_log, Path("b.log"))
        try:
            assert kremy.log.current_path() == ""       # which of the two isn't known
        finally:
            _close_run_log(second)
    finally:
        _close_run_log(first)


def test_a_thread_whose_run_has_ended_writes_to_no_other_run_s_log() -> None:
    leftovers: list[contextvars.Context] = []

    def first() -> None:
        leftovers.append(contextvars.copy_context())

    def second() -> None:
        leftovers[0].run(echo, "from the first run's context")

    Runner(Main(first, log = True), program = "app").invoke("--log first.log")
    Runner(Main(second, log = True), program = "app").invoke("--log second.log")
    assert (_log_text("first.log"), _log_text("second.log")) == ("", "")


# ── the log's parts, where no command reaches them ───────────────────────────

def test_a_log_closed_from_another_context_and_twice_is_closed() -> None:
    from kremy._main_flags.run_log import _close_run_log, any_run_has_a_log, open_run_log

    run = contextvars.copy_context().run(open_run_log, Path("app.log"))
    _close_run_log(run)
    _close_run_log(run)
    run.token = None                                    # never marked a context
    _close_run_log(run)
    assert not any_run_has_a_log()


def test_a_line_from_no_run_goes_to_every_open_log_as_one_record() -> None:
    from kremy._main_flags.run_log import _close_run_log, log_echo, log_kremy_note, open_run_log

    log_kremy_note("no log open")
    log_echo("no log open", to_stderr = False, verbose = False, printed = True)
    runs = [contextvars.copy_context().run(open_run_log, Path(name)) for name in ("a.log", "b.log")]
    try:
        log_kremy_note("to both")
    finally:
        for run in runs:
            _close_run_log(run)
    assert (_log_text("a.log"), _log_text("b.log")) == ("INFO kremy.log: to both\n", "INFO kremy.log: to both\n")


def test_a_root_record_below_the_file_s_level_is_left_out() -> None:
    def work() -> None:
        logging.getLogger("shop").warning("left out")
        logging.getLogger("shop").error("kept")

    kremy.log.set_file_level("ERROR")
    Runner(Main(work, log = True), program = "app").invoke("--log app.log")
    assert _log_text() == "ERROR shop: kept\n"


def test_kremy_s_logger_is_set_up_once() -> None:
    from kremy._main_flags.run_log import kremy_logger

    assert kremy_logger() is kremy_logger() is kremy.log.logger
    assert len(kremy.log.logger.handlers) == len(kremy_logger().handlers)


def test_the_file_handler_ignores_what_it_can_t_write() -> None:
    from kremy._main_flags.run_log import _make_quiet_file_handler

    handler: Any = _make_quiet_file_handler(Path("app.log"))    # kremy's FileHandler, made at run time
    handler.setFormatter(logging.Formatter("%(message)s"))
    handler.emit(logging.LogRecord("shop", logging.ERROR, __file__, 0, "%d", ("x",), None))  # can't be formatted
    handler.handleError(logging.LogRecord("shop", logging.ERROR, __file__, 0, "x", None, None))
    handler.write_line("kept", logging.ERROR)
    handler.close()                                     # dictConfig's close: flushed, still open
    handler.write_line("still kept", logging.ERROR)
    assert handler.stream is not None
    handler.stream.close()                              # its file closed under it
    handler.write_line("lost", logging.ERROR)
    handler.close_for_good()
    handler.write_line("after the end", logging.ERROR)  # no stream left
    assert _log_text() == "kept\nstill kept\n"
