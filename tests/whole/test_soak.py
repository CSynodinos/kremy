"""
Many runs in one process leave nothing behind: no memory kept, no thread, no open file, no handler or hook on Python's
logging, no run's log left open; and runs at the same time, each with its `--log`, never write into each other's files.
The rounds are `--soak`'s (a few hundred by default; `pytest --soak 20000 -m soak` to go hard).
"""
from collections.abc import Callable
from pathlib import Path
import functools
import gc
import logging
import os
import re
import sys
import threading
import time
import tracemalloc

import pytest

import kremy.log
from kremy import Fail, Main, echo
from kremy._main_flags import run_log as log_module
from kremy.display import progress, status
from kremy.testing import Runner


def work(times: int = 1, words: list[str] = [], *, fail: bool = False) -> None:
    """
    Echo, log, draw a progress bar and a status, and fail when asked.

    Args:
        times: How many lines.
        words: Words to echo, in brackets.
        fail: Fail at the end.
    """
    for word in words:
        echo(word)
    for index in progress(range(times), label = "lines"):
        echo(f"line {index}")
        echo(f"detail {index}", verbose = 1)
        logging.getLogger("soak").warning("warned %d", index)
    with status("finishing"):
        kremy.log.logger.info("finished")
    if fail:
        raise Fail("asked to fail")
    return


#* Each kind of run, in turn: with a log and without, ending well, failing, or a wrong line (a value, a word not in
#* brackets, an empty item, a bracketed word the shell split).
LINES = [
    ["2", "--log", "soak.log", "-v"],
    ["1", "[a, b]"],
    ["1", "--fail", "--log", "soak.log"],
    ["x", "--log", "soak.log"],
    ["3", "--log", "other/soak.log"],
    ["1", "a,,b", "--log", "soak.log"],
    ["1", "[a,", "b]"],
    ]


def _open_files() -> set[str]:
    """What this process has open (Linux): each descriptor and what it points at; empty where it can't be told."""
    if not sys.platform.startswith("linux"):
        return set()
    found: set[str] = set()
    for descriptor in os.listdir("/proc/self/fd"):
        try:
            found.add(f"{descriptor} -> {os.readlink(f'/proc/self/fd/{descriptor}')}")
        except OSError:
            pass                                        # closed while listed (the listing's own)
    return found


def _new_threads(before: set[threading.Thread]) -> list[str]:
    """
    The threads started since, once those ending have ended: a log's flush timer is cancelled when its run ends, so
    one alive after its flush period and more is kept by something.
    """
    deadline = time.monotonic() + log_module._FLUSH_EVERY + 2                # pyright: ignore[reportPrivateUsage]
    for thread in set(threading.enumerate()) - before:
        thread.join(timeout = max(deadline - time.monotonic(), 0))
    return sorted(thread.name for thread in set(threading.enumerate()) - before if thread.is_alive())


@pytest.mark.soak
@pytest.mark.filterwarnings("error::ResourceWarning", "error::pytest.PytestUnraisableExceptionWarning")
def test_many_runs_leave_nothing_behind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, soak_rounds: int) -> None:
    monkeypatch.chdir(tmp_path)
    #* pytest's capture keeps every record logged, on the root and on every logger that doesn't pass records up (kremy's
    #* own): off for this test, which counts what is kept.
    monkeypatch.setattr(logging.getLogger(), "handlers", [])
    kept = [handler for handler in kremy.log.logger.handlers if type(handler) is logging.NullHandler]
    monkeypatch.setattr(kremy.log.logger, "handlers", kept)
    runner = Runner(Main(work, verbosity = True, log = True), program = "app")
    call_handlers = logging.Logger.callHandlers
    root_handlers = list(logging.getLogger().handlers)
    kremy_handlers = list(kremy.log.logger.handlers)
    for round_number in range(200):                                 # warmed up: modules loaded, caches and tiers full
        runner.invoke(LINES[round_number % len(LINES)])
    gc.collect()
    threads, files = set(threading.enumerate()), _open_files()
    tracemalloc.start()
    half = max(soak_rounds // 2, len(LINES))
    for round_number in range(half):
        assert runner.invoke(LINES[round_number % len(LINES)]).exit_code in (0, 1, 2)
    gc.collect()
    re.purge()                                          # Python's own cache: how full it is depends on the tests before
    #* Not what a coverage run's tracer keeps (on 3.12 one for each thread started, as a log's flush timer is): its own.
    not_coverage = [tracemalloc.Filter(False, f"*{os.sep}coverage{os.sep}*", all_frames = True)]
    middle = tracemalloc.take_snapshot().filter_traces(not_coverage)
    for round_number in range(half):
        assert runner.invoke(LINES[round_number % len(LINES)]).exit_code in (0, 1, 2)
    gc.collect()
    re.purge()
    #* What the second half kept: the caches are full by then, so anything that grows with the runs shows here.
    grown = tracemalloc.take_snapshot().filter_traces(not_coverage).compare_to(middle, "traceback")
    tracemalloc.stop()
    kept_bytes = sum(stat.size_diff for stat in grown)
    assert kept_bytes < 32 * 1024, f"{kept_bytes} bytes kept by {half} runs; the most:\n" + "\n".join(
        f"{stat.size_diff} B, {stat.count_diff} objects:\n" + "\n".join(stat.traceback.format()[-6:])
        for stat in grown[:5]
        )
    assert _new_threads(threads) == []
    assert _open_files() - files == set()
    assert logging.Logger.callHandlers is call_handlers
    assert logging.getLogger().handlers == root_handlers
    assert kremy.log.logger.handlers == kremy_handlers
    assert not log_module.any_run_has_a_log()
    assert kremy.log.current_path() == ""
    log_lines = Path("soak.log").read_text(encoding = "utf-8").splitlines()
    assert len(log_lines) > soak_rounds // len(LINES)               # every run with a log wrote to it
    assert not [line for line in log_lines if "Traceback" in line]


def _say(times: int, *, who: str) -> None:
    """
    Say who it is, a line at a time.

    Args:
        times: How many lines.
        who: Who says it.
    """
    for index in range(times):
        echo(f"{who} {index}")
        logging.getLogger("soak").warning("%s warned %d", who, index)
    return


@pytest.mark.soak
@pytest.mark.filterwarnings("error::ResourceWarning", "error::pytest.PytestUnraisableExceptionWarning")
def test_runs_at_the_same_time_keep_their_logs_apart(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    soak_rounds: int,
    ) -> None:
    monkeypatch.chdir(tmp_path)
    kremy.log.set_format("%(message)s")
    cli = Main(_say, log = True)
    threads = 8
    lines = max(soak_rounds // threads, 10)
    errors: list[BaseException] = []
    start = threading.Barrier(threads)

    def run(who: str) -> None:
        try:
            for _ in range(3):
                start.wait()                                        # every run starts with the others
                assert cli([str(lines), "--who", who, "--log", f"{who}.log"]) == 0
        except BaseException as error:                              # reported by the test, never lost in a thread
            errors.append(error)

    try:
        workers = [threading.Thread(target = run, args = (f"t{number}",)) for number in range(threads)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout = 120)
    finally:
        kremy.log.set_format(None)
    assert errors == []
    for number in range(threads):
        who = f"t{number}"
        expected = [f"{who} {index}" for index in range(lines)]
        logged = Path(f"{who}.log").read_text(encoding = "utf-8").splitlines()
        echoed = [line for line in logged if not line.startswith(who + " warned")]
        warned = [line for line in logged if line.startswith(who + " warned")]
        assert echoed == expected * 3, f"{who}.log holds another run's lines"
        assert len(warned) == lines * 3
    assert not log_module.any_run_has_a_log()


@pytest.mark.soak
@pytest.mark.filterwarnings("error::ResourceWarning", "error::pytest.PytestUnraisableExceptionWarning")
def test_another_library_s_logging_hook_is_kept_through_many_runs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    soak_rounds: int,
    ) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(logging.getLogger(), "handlers", [])
    monkeypatch.setattr(logging.Logger, "callHandlers", logging.Logger.callHandlers)       # put back after the test
    seen: list[str] = []
    installed: list[Callable[[logging.Logger, logging.LogRecord], None]] = []

    def hooked() -> None:
        """Log a line; the first run, with its log open, installs another library's hook, as an app's import may."""
        if not installed:
            wrapped = logging.Logger.callHandlers

            @functools.wraps(wrapped)
            def hook(self: logging.Logger, record: logging.LogRecord) -> None:
                seen.append(record.getMessage())
                wrapped(self, record)

            logging.Logger.callHandlers = hook                  # type: ignore[method-assign]
            installed.append(hook)
        logging.getLogger("soak").warning("hooked")
        return

    runner = Runner(Main(hooked, log = True), program = "app")
    rounds = max(soak_rounds // 4, 20)
    for round_number in range(rounds):
        argv = ["--log", "soak.log"] if round_number % 2 == 0 else []
        assert runner.invoke(argv).exit_code == 0
    #* The hook is still there and called once a record, and each run with a log wrote its line once, never twice.
    assert logging.Logger.callHandlers is installed[0]
    assert seen == ["hooked"] * rounds
    logged = [line for line in Path("soak.log").read_text(encoding = "utf-8").splitlines() if "hooked" in line]
    assert len(logged) == (rounds + 1) // 2
    assert not log_module.any_run_has_a_log()
